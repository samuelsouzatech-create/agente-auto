"""
Fila durável das mensagens recebidas (Maratona 8, OC3; A4/V5 do raio-x).

Antes: o webhook respondia "200" à Meta e fazia o trabalho (juntar mensagens, turno, envio) dentro do
próprio processo. Se o webhook reiniciasse nos 8 s de espera ou no meio do turno, a mensagem se perdia
(a Meta já tinha o "200" e não reenviava).

Agora: ANTES do "200", cada mensagem vira uma entrada no Redis (hash fila:msg:<canal>:<id> + o índice
fila:pendentes). O trabalho anota a ETAPA em que está e só CONFIRMA (apaga a entrada) no fim:
  recebida   -> ainda esperando/juntando (nada gravado no banco)
  no_turno   -> o turno começou (a fala do cliente pode já estar no banco; a resposta talvez)
  respondida -> o turno terminou; a resposta (texto + fotos) está guardada na entrada
  enviando   -> o envio começou
Ao ligar (e a cada minuto), o webhook RETOMA o que ficou pendente de um processo que morreu
(app/api/webhook.retomar_pendentes): recebida -> refaz do começo; no_turno -> se o Léo já respondeu
no banco, só envia aquela resposta; se não, roda o turno com a fala já gravada (sem gravar de novo);
respondida -> envia a resposta guardada; enviando -> NÃO reenvia (podia sair em dobro): confirma e
deixa no log. Nunca responde duas vezes: a deduplicação da Meta continua, e cada retomada pega uma
trava própria (fila:retomando:<chave>) antes de mexer.

Sem Redis: a entrada não é criada e o webhook segue como antes (nunca deixa de responder por causa da fila).
"""
from __future__ import annotations

import contextvars
import json
import time
import uuid

from app import redis_cliente as rc

PENDENTES = "fila:pendentes"
PREFIXO = "fila:msg:"
RETOMANDO = "fila:retomando:"
TTL_S = 3 * 24 * 3600
PARADA_S = 300               # sem mudar de etapa há 5 min (no mesmo processo) = travou: retoma
TRAVA_RETOMADA_S = 600
ETAPAS = ("recebida", "no_turno", "respondida", "enviando")
PROCESSO = uuid.uuid4().hex   # este processo do webhook (a retomada pega o que é de OUTRO)
# A chave da mensagem que o trabalho em segundo plano está fazendo (o webhook põe; o trabalho lê).
CHAVE_ATUAL: contextvars.ContextVar[str | None] = contextvars.ContextVar("fila_chave_atual", default=None)
# O trabalho devolve isto quando a mensagem dele foi juntada numa rajada de OUTRA execução (a dona da
# rajada confirma) ou ficou esperando a trava: aqui ela NÃO é confirmada.
PASSOU_ADIANTE = "fila:passou_adiante"


async def trabalhar(chave: str | None, funcao, *args, **kwargs):
    """Roda o trabalho de UMA mensagem com a chave dela no contexto. Terminou (ou deu erro comum, que o
    turno já trata e avisa): confirma. Interrompido (Docker parando, tarefa cancelada): NÃO confirma, e
    o próximo processo retoma."""
    marca = CHAVE_ATUAL.set(chave)
    try:
        devolveu = await funcao(*args, **kwargs)
    except Exception:
        await confirmar(chave)
        raise
    else:
        if devolveu != PASSOU_ADIANTE:
            await confirmar(chave)
    finally:
        CHAVE_ATUAL.reset(marca)


def chave_da_mensagem(canal: str, id_externo: str) -> str:
    return f"{canal}:{id_externo}"


async def registrar(canal: str, loja_id: int, id_externo: str, dados: dict, *, agora: float | None = None) -> str | None:
    """Guarda a mensagem antes do "200". Devolve a chave (ou None sem Redis / sem id)."""
    if not id_externo:
        return None
    chave = chave_da_mensagem(canal, id_externo)
    agora = time.time() if agora is None else agora
    entrada = {"canal": canal, "loja_id": str(int(loja_id)), "etapa": "recebida", "processo": PROCESSO,
               "registrada": repr(agora), "mudou": repr(agora),
               "dados": json.dumps(dados, ensure_ascii=False)}
    try:
        async with rc.redis_cliente.pipeline(transaction=True) as passo:
            passo.hset(PREFIXO + chave, mapping=entrada)
            passo.expire(PREFIXO + chave, TTL_S)
            passo.zadd(PENDENTES, {chave: agora})
            await passo.execute()
        return chave
    except Exception as erro:
        print(f"[Fila] Redis indisponível ao guardar a mensagem ({type(erro).__name__}). Seguindo sem a fila.")
        return None


async def marcar(chaves, etapa: str, **extra) -> None:
    """Anota a etapa (e o que mais precisar para retomar). Nunca derruba o trabalho."""
    if etapa not in ETAPAS:
        raise ValueError(f"etapa desconhecida: {etapa}")
    campos = {"etapa": etapa, "mudou": repr(time.time()), "processo": PROCESSO}
    for nome, valor in extra.items():
        campos[nome] = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
    for chave in _lista(chaves):
        try:
            if await rc.redis_cliente.exists(PREFIXO + chave):
                await rc.redis_cliente.hset(PREFIXO + chave, mapping=campos)
        except Exception as erro:
            print(f"[Fila] Não consegui anotar a etapa ({type(erro).__name__}).")


async def confirmar(chaves) -> None:
    """O trabalho terminou: a entrada sai da fila."""
    for chave in _lista(chaves):
        try:
            async with rc.redis_cliente.pipeline(transaction=True) as passo:
                passo.delete(PREFIXO + chave)
                passo.zrem(PENDENTES, chave)
                passo.delete(RETOMANDO + chave)
                await passo.execute()
        except Exception as erro:
            print(f"[Fila] Não consegui confirmar a mensagem ({type(erro).__name__}).")


async def ler(chave: str) -> dict | None:
    bruto = await rc.redis_cliente.hgetall(PREFIXO + chave)
    if not bruto:
        return None
    entrada = dict(bruto)
    entrada["chave"] = chave
    entrada["loja_id"] = int(entrada.get("loja_id") or 0)
    entrada["dados"] = json.loads(entrada.get("dados") or "{}")
    for campo in ("registrada", "mudou"):
        entrada[campo] = float(entrada.get(campo) or 0)
    for campo in ("midias",):
        if campo in entrada:
            entrada[campo] = json.loads(entrada[campo])
    return entrada


async def para_retomar(*, agora: float | None = None, parada_s: float = PARADA_S) -> list[dict]:
    """As entradas que um processo morto deixou (de OUTRO processo) ou que travaram (sem mudar de etapa
    há parada_s). Na ordem em que chegaram."""
    agora = time.time() if agora is None else agora
    saida = []
    for chave in await rc.redis_cliente.zrange(PENDENTES, 0, -1):
        entrada = await ler(chave)
        if entrada is None:                      # expirou: tira do índice
            await rc.redis_cliente.zrem(PENDENTES, chave)
            continue
        if entrada.get("processo") != PROCESSO or agora - entrada["mudou"] >= parada_s:
            saida.append(entrada)
    return saida


async def pegar_para_retomar(chave: str) -> bool:
    """Só UMA retomada por mensagem (dois processos ligando juntos não respondem em dobro)."""
    return bool(await rc.redis_cliente.set(RETOMANDO + chave, PROCESSO, nx=True, ex=TRAVA_RETOMADA_S))


def _lista(chaves) -> list[str]:
    if not chaves:
        return []
    if isinstance(chaves, str):
        return [chaves]
    return [c for c in chaves if c]


# ------------------------------------------------------------ o texto juntado carrega as chaves

_MARCA = "\x00fila:"


def com_marca(texto: str, chave: str | None) -> str:
    """O pedaço que vai para o buffer do debounce leva a chave da fila (a execução dona da rajada
    confirma todas as mensagens que juntou)."""
    return f"{_MARCA}{chave}\x00{texto}" if chave else texto


def tirar_marca(pedaco: str) -> tuple[str, str | None]:
    if pedaco and pedaco.startswith(_MARCA):
        chave, _, texto = pedaco[len(_MARCA):].partition("\x00")
        return texto, chave or None
    return pedaco, None
