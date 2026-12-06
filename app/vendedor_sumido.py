"""
Vendedor sumido (Maratona 7, V3): o Léo decide pela CONVERSA, não pelo status do chamado.

Conversa com um vendedor (chamado assumido, inclusive o "em atendimento": a primeira resposta do
vendedor pelo painel assume sozinha, com o nome dele) e a ÚLTIMA mensagem é do CLIENTE, sem nenhum
humano ter respondido depois:
  - no horário da equipe: lembrete ao vendedor em handoff.assumido_reaviso_min (10), aviso ao gestor em
    handoff.assumido_gestor_min (20) e, em handoff.assumido_leo_volta_min (30), o Léo responde SÓ o
    básico (estoque, ficha, fotos, agenda, simulação com a taxa cadastrada, base de conhecimento), sem
    negociar e sem dizer que o vendedor sumiu; diz que passa para quem está cuidando, re-avisa o vendedor
    e dá um próximo passo. Minutos contados só dentro do horário da equipe (app/relogio.py).
  - fora do horário da equipe: o Léo responde o básico NA HORA (no próprio turno; e o relógio cobre a
    fala que chegou no fim do expediente).
  - o chamado continua com o vendedor; quando ele escreve, o Léo volta ao silêncio (a última mensagem
    deixa de ser do cliente).
Quando a ÚLTIMA mensagem é do VENDEDOR e o cliente não respondeu, vale a régua normal (cutucada e toques,
app/jobs/cutucada.py e app/elegibilidade.py), mesmo com o chamado aberto.

A equipe responde PELO PAINEL: resposta pelo WhatsApp pessoal o sistema não vê (docs/raio_x_implantacao.md).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from banco import conectar
from app import avisos, relogio
from app.chaves import exigir_loja
from app.jobs.trava import TravaPerdida
from app.lojas import carregar_loja
from app.usuarios import contatos_para_aviso, listar_usuarios

FRASE_PASSAR = "Vou passar isso para quem está cuidando do seu atendimento."
_JA_PASSA = re.compile(r"(?i)quem est[aá] cuidando|pessoal da equipe|vendedor|equipe")
TIPO_REAVISO, TIPO_GESTOR, TIPO_LEO = "sumido_reaviso", "sumido_gestor", "sumido_leo_voltou"


def _minutos(loja, chave: str, padrao: int) -> int:
    valor = loja.get(chave)
    return padrao if valor is None else int(valor)


def leo_responde_na_hora(loja_id: int, agora: datetime | None = None) -> bool:
    """Fora do horário da equipe, o Léo não espera os 30 min."""
    loja = carregar_loja(exigir_loja(loja_id))
    return not relogio.no_horario(loja, agora or relogio.agora_utc())


def ultima_fala_do_vendedor(loja_id: int, lead_id: str) -> datetime | None:
    """Quando um humano da equipe escreveu por último nesta conversa (UTC), ou None."""
    linha = _ler("SELECT MAX(criado_em) AS quando FROM mensagens WHERE loja_id = ? AND lead_id = ? "
                 "AND direcao = 'vendedor'", (loja_id, lead_id))
    return relogio.do_banco(linha[0]["quando"]) if linha and linha[0]["quando"] else None


def vendedor_ativo(loja, lead_id: str, momento: datetime) -> bool:
    """M7b: o vendedor falou há MENOS de handoff.assumido_leo_volta_min (30) minutos de 'momento'?
    Fora do horário da equipe, vendedor ativo não é atropelado: o Léo espera."""
    ultima = ultima_fala_do_vendedor(loja.id, lead_id)
    if ultima is None:
        return False
    return momento - ultima < timedelta(minutes=_minutos(loja, "handoff.assumido_leo_volta_min", 30))


def leo_responde_agora_fora_do_horario(loja_id: int, lead_id: str, agora: datetime | None = None) -> bool:
    """M7b (turno): fora do horário da equipe, o Léo responde na hora SÓ se o vendedor não falou nos
    últimos 30 min. Se falou, espera completar 30 min da primeira fala do cliente sem resposta (o relógio)."""
    loja = carregar_loja(exigir_loja(loja_id))
    return not vendedor_ativo(loja, lead_id, agora or relogio.agora_utc())


def _ler(sql: str, args) -> list[dict]:
    conexao = conectar()
    try:
        return [dict(l) for l in conexao.execute(sql, args).fetchall()]
    finally:
        conexao.close()


def chamado_com_vendedor(loja_id: int, lead_id: str) -> dict | None:
    linhas = _ler("SELECT id, vendedor, assumido_em FROM handoffs WHERE loja_id = ? AND lead_id = ? "
                  "AND estado = 'humano_assumiu' ORDER BY id DESC LIMIT 1", (loja_id, lead_id))
    return linhas[0] if linhas else None


def pendente(loja_id: int, lead_id: str) -> dict | None:
    """As falas do cliente sem resposta de ninguém (as últimas da conversa), numa conversa com vendedor.
    None se não há vendedor na conversa ou se a última mensagem não é do cliente."""
    loja_id = exigir_loja(loja_id)
    chamado = chamado_com_vendedor(loja_id, lead_id)
    if chamado is None:
        return None
    ultimas = _ler("SELECT id, direcao, conteudo, canal, criado_em FROM mensagens WHERE loja_id = ? "
                   "AND lead_id = ? ORDER BY id DESC LIMIT 30", (loja_id, lead_id))
    falas = []
    for m in ultimas:
        if m["direcao"] != "cliente":
            break
        falas.append(m)
    if not falas:
        return None
    falas.reverse()
    return {"chamado": chamado, "falas": falas, "texto": "\n".join(str(f["conteudo"] or "") for f in falas),
            "canal": falas[-1]["canal"] or "", "desde": relogio.do_banco(falas[0]["criado_em"]),
            "primeira_id": falas[0]["id"]}


def vendedor_escreveu_depois_do_cliente(loja_id: int, lead_id: str) -> bool:
    """A IA estava pensando e o vendedor escreveu: o Léo volta ao silêncio (a resposta é descartada)."""
    ultima = _ler("SELECT direcao FROM mensagens WHERE loja_id = ? AND lead_id = ? ORDER BY id DESC LIMIT 1",
                  (loja_id, lead_id))
    return bool(ultima) and ultima[0]["direcao"] == "vendedor"


def com_a_frase_de_passar(resposta: str) -> str:
    """A resposta diz que passa para quem está cuidando (antes da pergunta final, se houver)."""
    texto = (resposta or "").strip()
    if not texto or _JA_PASSA.search(texto):
        return texto
    frases = re.split(r"(?<=[.!?])\s+", texto)
    if len(frases) > 1 and frases[-1].endswith("?"):
        return " ".join(frases[:-1] + [FRASE_PASSAR, frases[-1]])
    return f"{texto} {FRASE_PASSAR}"


def _chats_do_vendedor(loja_id: int, nome: str | None) -> list[str]:
    deste = [u["contato_telegram"] for u in listar_usuarios(loja_id)
             if nome and u["nome"] == nome and u["contato_telegram"]]
    if deste:
        return deste
    return ([u["contato_telegram"] for u in contatos_para_aviso(loja_id, "vendedor")]
            or [u["contato_telegram"] for u in contatos_para_aviso(loja_id, "gestor")])


def _texto_aviso(loja, nome_cliente: str, minutos: int | None, etapa: str, falas: str) -> str:
    quanto = f"há {minutos} min" if minutos is not None else "fora do horário da equipe"
    cabecalho = {
        TIPO_REAVISO: f"⏰ {loja.nome}: o cliente {nome_cliente} escreveu e está sem resposta {quanto}.",
        TIPO_GESTOR: f"🚨 {loja.nome}: o cliente {nome_cliente} está sem resposta do vendedor {quanto}.",
        TIPO_LEO: f"💬 {loja.nome}: o cliente {nome_cliente} escreveu e o assistente respondeu o básico "
                  f"(sem negociar). A conversa continua com você.",
    }[etapa]
    return f"{cabecalho}\n\nÚltima mensagem: {falas[:300]}\n\nPara responder: painel da loja > Atender."


def _nome(loja_id: int, lead_id: str) -> str:
    linha = _ler("SELECT nome FROM leads WHERE loja_id = ? AND lead_id = ?", (loja_id, lead_id))
    return (linha[0]["nome"] if linha and linha[0]["nome"] else "") or "sem nome"


def _avisar(loja, lead_id: str, p: dict, etapa: str, destinos, minutos) -> dict:
    referencia = f"sumido:{p['chamado']['id']}:{p['primeira_id']}"
    texto = _texto_aviso(loja, _nome(loja.id, lead_id), minutos, etapa, p["texto"])
    return avisos.avisar_uma_vez(loja.id, etapa, referencia, destinos, texto)


def reavisar_o_vendedor(loja_id: int, lead_id: str) -> None:
    """O Léo respondeu o básico: o vendedor fica sabendo (uma vez por fala pendente). Nunca derruba o turno."""
    try:
        loja = carregar_loja(exigir_loja(loja_id))
        chamado = chamado_com_vendedor(loja_id, lead_id)
        if chamado is None:
            return
        falas = _ler("SELECT id, conteudo FROM mensagens WHERE loja_id = ? AND lead_id = ? AND direcao = 'cliente' "
                     "ORDER BY id DESC LIMIT 1", (loja_id, lead_id))
        if not falas:
            return
        p = {"chamado": chamado, "primeira_id": falas[0]["id"], "texto": str(falas[0]["conteudo"] or "")}
        _avisar(loja, lead_id, p, TIPO_LEO, _chats_do_vendedor(loja_id, chamado["vendedor"]), None)
    except Exception as erro:
        print(f"[Vendedor sumido][loja {loja_id}] Não consegui re-avisar o vendedor: {erro!r}")


def _conversas_com_vendedor(loja_id: int) -> list[str]:
    return [l["lead_id"] for l in _ler("SELECT DISTINCT lead_id FROM handoffs WHERE loja_id = ? "
                                       "AND estado = 'humano_assumiu'", (loja_id,))]


def cuidar_da_loja(loja, agora: datetime, *, responder, vivo=None) -> dict:
    """Um ciclo do relógio para UMA loja. responder(loja_id, canal, lead_id, texto) -> bool faz o Léo
    responder o básico (o relógio passa a função de verdade; os testes, uma falsa)."""
    from app.jobs.batimento import avisar_que_esta_vivo
    saida = {"lembretes": 0, "gestor": 0, "leo": 0}
    reaviso = _minutos(loja, "handoff.assumido_reaviso_min", 10)
    gestor = _minutos(loja, "handoff.assumido_gestor_min", 20)
    volta = _minutos(loja, "handoff.assumido_leo_volta_min", 30)
    no_horario = relogio.no_horario(loja, agora)
    for lead_id in _conversas_com_vendedor(loja.id):
        p = pendente(loja.id, lead_id)
        if p is None:
            continue
        if no_horario:
            minutos = relogio.minutos_no_expediente(loja, p["desde"], agora)
            if minutos >= reaviso:
                r = _avisar(loja, lead_id, p, TIPO_REAVISO,
                            _chats_do_vendedor(loja.id, p["chamado"]["vendedor"]), minutos)
                saida["lembretes"] += r["enviados"]
            if minutos >= gestor:
                r = _avisar(loja, lead_id, p, TIPO_GESTOR,
                            [u["contato_telegram"] for u in contatos_para_aviso(loja.id, "gestor")], minutos)
                saida["gestor"] += r["enviados"]
            if minutos < volta:
                continue
        elif vendedor_ativo(loja, lead_id, p["desde"]) and agora < p["desde"] + timedelta(minutes=volta):
            continue                    # M7b: fora do horário, vendedor ativo: espera 30 min da fala do cliente
        if responder(loja.id, p["canal"], lead_id, p["texto"]):
            saida["leo"] += 1
        avisar_que_esta_vivo(vivo)
    return saida


def responder_de_verdade(loja_id: int, canal: str, lead_id: str, texto: str) -> bool:
    """O Léo responde o básico (turno com a fala já gravada) e manda pelo canal da loja.
    OC1 (Maratona 8): com a MESMA trava por cliente do turno (lock:{loja}:{cliente}): se o cliente está
    sendo atendido agora, não responde (fica para o próximo ciclo, e normalmente a fala já foi respondida).
    Com a trava, confere de novo se a última fala ainda é do cliente (ninguém respondeu nesse meio-tempo).
    As fotos que o Léo escolheu saem primeiro, pelo mesmo caminho do turno (app/envio_canal.py), com a
    guarda da foto falhada valendo."""
    import asyncio
    from app import envio_canal
    from app.core import turno
    from app.redis_lock import adquirir_lock_sincrono, liberar_lock_sincrono
    loja_id = exigir_loja(loja_id)
    token = adquirir_lock_sincrono(lead_id, loja_id=loja_id)
    if token is None:
        return False
    try:
        p = pendente(loja_id, lead_id)
        if p is None:
            return False

        async def _responder():
            resultado = await turno.em_linha_do_turno(turno._turno, loja_id, canal, lead_id, p["texto"],
                                                      vendedor_sumido=True, ja_gravada=True)
            if getattr(resultado, "silenciado", False) or not (resultado.texto or resultado.midias):
                return False
            return await envio_canal.enviar_resultado_pelo_canal(loja_id, canal, lead_id, resultado)
        return bool(asyncio.run(_responder()))
    finally:
        liberar_lock_sincrono(lead_id, token, loja_id=loja_id)


def cuidar_dos_sumidos(agora: datetime | None = None, *, responder=None, vivo=None) -> dict:
    """Ciclo do relógio (app/jobs/alertas.rodar_ciclo), todas as lojas ativas. OC1: 'vivo' renova a
    trava do relógio a cada conversa (a resposta do Léo chama a IA e pode demorar)."""
    from app.jobs.batimento import avisar_que_esta_vivo
    from app.lojas_admin import listar_lojas
    agora = agora or relogio.agora_utc()
    total = {"lembretes": 0, "gestor": 0, "leo": 0}
    for linha in listar_lojas():
        if not linha["ativo"]:
            continue
        try:
            r = cuidar_da_loja(carregar_loja(linha["id"]), agora, responder=responder or responder_de_verdade,
                               vivo=vivo)
        except TravaPerdida:
            raise
        except Exception as erro:          # uma loja com problema não trava as outras
            print(f"[Vendedor sumido] Erro na loja {linha['id']}: {type(erro).__name__}")
            continue
        for chave in total:
            total[chave] += r[chave]
    return total
