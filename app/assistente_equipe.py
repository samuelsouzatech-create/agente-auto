"""
Assistente da equipe (Correções 1, Parte A; decisão do Samuel, 12/12/2026).

Quem é da Equipe da loja (dono, gerente ou vendedor) e escreve para o robô da loja conversa com um assistente
próprio, como um colega: português natural, sem emoji, chamando a pessoa pelo nome. Ele responde nome, endereço e
horário da loja, data e hora (fuso da loja), regras da loja (Conhecimento) e estoque (e fotos, se pedirem). Recado
para os clientes continua só de dono ou gerente, do mesmo jeito de antes (app/recados.py).

Limites (o código garante, não só o prompt):
- números do negócio ficam no painel: nenhuma ferramenta do assistente lê vendas, conversas, clientes ou gasto, e um
  número da resposta que não veio de uma ferramenta, dos dados da loja ou da própria pergunta troca a resposta por um
  texto fixo (`conferir_resposta`);
- nunca lista de clientes, telefone ou conversa de cliente (nenhuma ferramenta lê isso; telefone sem origem cai na
  mesma conferência);
- o texto de quem escreve é mensagem da conversa, nunca prompt de sistema (SE6);
- prompt próprio (prompts/equipe.md), separado do prompt do Léo, que não muda;
- custo em `uso_custos` da loja (tipo "equipe"), contado no teto diário da loja; limite por pessoa por dia
  (`custos.respostas_equipe_dia`, padrão 50, Avançado), no Redis, com o mesmo mecanismo do limite por cliente do SE6;
- IA que falha, limite da pessoa ou teto da loja: texto fixo humano, sem IA.
Toda função recebe loja_id: a loja A nunca enxerga a equipe da B.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from app import relogio
from app.chaves import chave_redis, exigir_loja

POR_DIA_PADRAO = 50
PAPEIS_COM_RESULTADO = ("dono", "gestor")       # o vendedor não vê a tela Resultado (app/api_painel/eu.py)


def primeiro_nome(membro: dict | None) -> str:
    nome = " ".join(str((membro or {}).get("nome") or "").split())
    return nome.split(" ")[0] if nome else ""


def _oi(membro: dict | None) -> str:
    nome = primeiro_nome(membro)
    return f"Oi, {nome}!" if nome else "Oi!"


# ------------------------------------------------------------------ textos fixos (sem IA)

def texto_falha(membro: dict | None) -> str:
    return f"{_oi(membro)} Tive um problema aqui agora, tenta de novo daqui a um minuto."


def texto_limite_pessoa(membro: dict | None) -> str:
    return (f"{_oi(membro)} Por hoje eu já respondi bastante por aqui e vou dar uma pausa até amanhã. "
            "O que precisar, está no painel da loja.")


def texto_teto_loja(membro: dict | None) -> str:
    return (f"{_oi(membro)} Por hoje eu parei de responder por aqui, porque a loja chegou no limite diário de uso "
            "do assistente. Amanhã eu volto; o que precisar está no painel da loja.")


def texto_so_texto(membro: dict | None) -> str:
    return f"{_oi(membro)} Por aqui eu consigo ler só mensagem de texto. Me escreve o que você precisa?"


def onde_ficam_os_numeros(membro: dict | None) -> str:
    """Onde a pessoa acha os números do negócio, pelo papel dela (vendedor não tem a tela Resultado)."""
    if (membro or {}).get("papel") in PAPEIS_COM_RESULTADO:
        return "no painel da loja, na tela Resultado"
    return "com o gerente ou o dono da loja, no painel deles"


def texto_sem_origem(membro: dict | None) -> str:
    nome = primeiro_nome(membro)
    inicio = f"{nome}, essa" if nome else "Essa"
    return (f"{inicio} informação eu não tenho por aqui. Números do negócio ficam {onde_ficam_os_numeros(membro)}, "
            "e dados de clientes ficam na conversa de cada cliente, no painel.")


# ------------------------------------------------------------------ número sem origem
_NUMERO = re.compile(r"\d+(?:[.,:/]\d+)*")


def _tokens(texto: str):
    """(algarismos sem separador, é data/hora, vem seguido de "h") de cada número do texto."""
    texto = str(texto or "")
    for m in _NUMERO.finditer(texto):
        bruto = m.group(0)
        depois = texto[m.end():m.end() + 1].lower()
        yield re.sub(r"[.,:/]", "", bruto), (":" in bruto or "/" in bruto), depois == "h"


def numeros_sem_origem(resposta: str, fontes: list[str]) -> list[str]:
    """Números (2 algarismos ou mais) da resposta que não vieram de nenhuma fonte. Um algarismo só passa ("3
    carros"). Data e hora ("12/12", "14:32", "18h") só batem com data e hora das fontes; os outros números só com
    números das fontes, iguais ou com zeros a menos no fim ("R$ 69,9 mil" bate com "69.900,00", "45 mil" com
    "45000"). Assim o "12" do mês de dezembro não serve de origem para "vendemos 12 carros"."""
    tempos, partes_de_tempo, valores = [], set(), []
    for fonte in fontes:
        for algarismos, e_tempo, _ in _tokens(fonte):
            if e_tempo:
                tempos.append(algarismos)
            else:
                valores.append(algarismos)
        for m in _NUMERO.finditer(str(fonte or "")):
            if ":" in m.group(0) or "/" in m.group(0):
                partes_de_tempo.update(re.split(r"[:/]", m.group(0)))

    def tem_origem(numero: str, e_tempo: bool, hora: bool) -> bool:
        if len(numero) < 2:
            return True
        if e_tempo:
            return any(t.startswith(numero) for t in tempos)
        if hora:
            return numero in partes_de_tempo or numero.zfill(2) in partes_de_tempo
        return any(v == numero or (v.startswith(numero) and set(v[len(numero):]) <= {"0"}) for v in valores)

    return [n for n, e_tempo, hora in _tokens(resposta) if not tem_origem(n, e_tempo, hora)]


def conferir_resposta(resposta: str, membro: dict | None, fontes: list[str]) -> tuple[str, list[str]]:
    """(resposta final, números sem origem). Com número sem origem, a resposta vira o texto fixo do painel."""
    faltam = numeros_sem_origem(resposta, fontes)
    if faltam:
        return texto_sem_origem(membro), faltam
    return resposta, []


# ------------------------------------------------------------------ limite por pessoa (Redis, SE6)

def limite_por_dia(loja) -> int:
    valor = loja.get("custos.respostas_equipe_dia")
    return POR_DIA_PADRAO if valor in (None, "") else int(valor)


def _janela_do_dia(loja, agora: datetime) -> tuple[str, int]:
    local = relogio.hora_local(loja, agora)
    fim = (local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)) - local
    return local.strftime("%Y%m%d"), max(int(fim.total_seconds()), 1)


def _chave(loja, membro: dict, dia: str) -> str:
    return chave_redis("ia_equipe_dia", loja.id, f"usuario{int(membro['id'])}") + ":" + dia


def antes_da_ia(loja_id, membro: dict, agora: datetime | None = None) -> str | None:
    """None = segue para a IA. Texto = não chama a IA e responde este texto fixo (teto da loja ou limite da
    pessoa). Erro ao ler o limite nunca derruba: segue (com aviso no log)."""
    from app import limites_ia
    from app.lojas import carregar_loja
    loja = carregar_loja(exigir_loja(loja_id))
    agora = agora or relogio.agora_utc()
    if limites_ia.motivo_da_parada(loja, agora):
        print(f"[Equipe] Loja {loja.id}: teto diário de IA atingido; a equipe recebe o texto fixo.")
        return texto_teto_loja(membro)
    dia, _ = _janela_do_dia(loja, agora)
    try:
        usadas = int(limites_ia._redis().get(_chave(loja, membro, dia)) or 0)
    except Exception as erro:
        print(f"[Equipe] Aviso: sem Redis para o limite da equipe ({type(erro).__name__}); seguindo sem ele.")
        return None
    if usadas >= limite_por_dia(loja):
        print(f"[Equipe] Loja {loja.id}: a pessoa {int(membro['id'])} passou do limite diário de respostas.")
        return texto_limite_pessoa(membro)
    return None


def contar(loja_id, membro: dict, agora: datetime | None = None) -> None:
    """Uma resposta da IA para esta pessoa (depois que a IA respondeu). Nunca derruba o turno."""
    from app import limites_ia
    from app.lojas import carregar_loja
    try:
        loja = carregar_loja(exigir_loja(loja_id))
        dia, falta = _janela_do_dia(loja, agora or relogio.agora_utc())
        r = limites_ia._redis()
        chave = _chave(loja, membro, dia)
        r.incr(chave)
        r.expire(chave, falta + 60)
    except Exception as erro:
        print(f"[Equipe] Aviso: não contei a resposta da equipe ({type(erro).__name__}).")
