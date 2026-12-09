"""
M10 (OB2, decisão do Samuel e do analista, 08/12/2026): a situação da loja numa linha só, para as telas.

    Em teste -> Experiência (dia X de 14) -> Cliente        ou        Pausada / Encerrada

A regra interna NÃO muda: esta função só lê os estados que já existem e diz em que ponto da linha a loja está.
A lista de lojas, a ficha e a Visão geral do operador usam esta mesma função. Mapeamento (o primeiro que valer):

    loja desligada (lojas.ativo = falso)                         -> Encerrada
    experiência encerrada (app/experiencia.py)                  -> Encerrada
    em teste (app/estado_loja.py)                                -> Em teste
    envios pausados (app/pausa.py), loja no ar                   -> Pausada (o assistente continua respondendo)
    no ar e experiência em andamento                             -> Experiência (dia X de N)
    no ar e experiência vencida (sem escolha ainda)              -> Experiência (venceu; escolher)
    no ar e experiência convertida, ou sem experiência           -> Cliente
"""
from __future__ import annotations

from datetime import datetime

from app.chaves import exigir_loja

EM_TESTE, EXPERIENCIA, CLIENTE, PAUSADA, ENCERRADA = "em_teste", "experiencia", "cliente", "pausada", "encerrada"
ETAPAS = (EM_TESTE, EXPERIENCIA, CLIENTE, PAUSADA, ENCERRADA)
ROTULOS = {EM_TESTE: "Em teste", EXPERIENCIA: "Experiência", CLIENTE: "Cliente", PAUSADA: "Pausada",
           ENCERRADA: "Encerrada"}


def linha_da_loja(loja, agora: datetime | None = None) -> dict:
    """{"etapa", "rotulo", "texto", "passos": [3 textos], "atual": índice do passo (0..2) ou None, "detalhe"}.
    'atual' None = fora da linha (Pausada ou Encerrada): a tela mostra só o rótulo."""
    from app import experiencia, pausa
    from app.estado_loja import EM_TESTE as ESTADO_EM_TESTE, estado_da_loja
    loja_id = exigir_loja(loja.id)
    exp = experiencia.situacao(loja_id, agora)
    estado = exp["estado"] if exp else None
    dias = int(exp["dias"]) if exp else int(loja.get("experiencia.dias_padrao") or 14)
    passo_exp = f"Experiência (dia {max(exp['dia'], 1)} de {dias})" if estado == experiencia.EM_ANDAMENTO else \
        "Experiência (venceu; escolher)" if estado == experiencia.VENCIDA else f"Experiência ({dias} dias)"
    passos = [ROTULOS[EM_TESTE], passo_exp, ROTULOS[CLIENTE]]
    detalhe = ""
    if not loja.ativo:
        etapa, detalhe = ENCERRADA, "Loja desligada."
    elif estado == experiencia.ENCERRADA:
        etapa, detalhe = ENCERRADA, "Experiência encerrada sem virar cliente."
    elif estado_da_loja(loja_id) == ESTADO_EM_TESTE:
        etapa = EM_TESTE
    elif pausa.pausado(loja_id):
        etapa, detalhe = PAUSADA, "Envios automáticos pausados. O assistente continua respondendo."
    elif estado in (experiencia.EM_ANDAMENTO, experiencia.VENCIDA):
        etapa = EXPERIENCIA
    else:
        etapa = CLIENTE
    atual = {EM_TESTE: 0, EXPERIENCIA: 1, CLIENTE: 2}.get(etapa)
    texto = passos[atual] if atual is not None else ROTULOS[etapa]
    return {"etapa": etapa, "rotulo": ROTULOS[etapa], "texto": texto, "passos": passos, "atual": atual,
            "detalhe": detalhe}
