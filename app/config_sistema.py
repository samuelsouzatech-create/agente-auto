"""
Configuração GERAL do sistema (SE6, decisão do Samuel e do analista, 10/12/2026; migração 35).

O que vale para TODAS as lojas e só o operador muda. Hoje uma chave só: o teto diário de IA somando todas as lojas
(US$ 15 por padrão). Sem linha na tabela = o padrão do produto.

Mudar vai ao Registro (sem loja, como os preços) e tem Desfazer (volta ao valor de antes da última mudança, que
também vai ao Registro). Quem lê (app/limites_ia.py) nunca falha por causa daqui: banco fora = o padrão.
"""
from __future__ import annotations

import json

from banco import conectar
from app.estado_loja import SoOperador

TETO_GERAL = "custos.teto_geral_diario_usd"
PADROES = {TETO_GERAL: 15.0}
LIMITES = {TETO_GERAL: (1.0, 10_000.0)}
ROTULOS = {TETO_GERAL: "Teto diário de IA de todas as lojas (US$)"}


class ValorInvalido(ValueError):
    pass


class SoOperadorSistema(SoOperador):
    """Só o operador muda a configuração geral."""


class NadaParaDesfazer(ValueError):
    pass


def ler(chave: str, conexao=None):
    """O valor gravado ou o padrão do produto."""
    propria = conexao is None
    con = conexao or conectar()
    try:
        linha = con.execute("SELECT valor FROM config_sistema WHERE chave = ?", (chave,)).fetchone()
    finally:
        if propria:
            con.close()
    return PADROES[chave] if linha is None else json.loads(linha["valor"])


def teto_geral_usd() -> float:
    try:
        return float(ler(TETO_GERAL))
    except Exception as erro:                      # banco fora: vale o padrão (nunca derruba o turno)
        print(f"[Limites] Aviso: não li o teto geral ({type(erro).__name__}); usando o padrão.")
        return PADROES[TETO_GERAL]


def _exigir_operador():
    from app.ator import exigir_ator
    ator = exigir_ator()                           # sem ator: SemAtor
    if ator.papel != "operador" or ator.loja_id is not None:
        raise SoOperadorSistema("Só o operador muda o teto geral.")
    return ator


def _validar(chave: str, valor) -> float:
    minimo, maximo = LIMITES[chave]
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValorInvalido("Escreva um número.")
    if not minimo <= float(valor) <= maximo:
        raise ValorInvalido(f"Use um valor entre {minimo:g} e {maximo:g}.")
    return round(float(valor), 2)


def _gravar(con, chave: str, valor, pessoa: str) -> None:
    con.execute("INSERT INTO config_sistema (chave, valor, atualizado_por) VALUES (?, ?, ?) "
                "ON CONFLICT (chave) DO UPDATE SET valor = EXCLUDED.valor, atualizado_em = agora_texto(), "
                "atualizado_por = EXCLUDED.atualizado_por", (chave, json.dumps(valor), pessoa))


def alterar_teto_geral(valor) -> dict:
    """Grava o teto geral e o Registro na mesma transação. Devolve {"antes", "depois"}."""
    from app.registro import registrar
    ator = _exigir_operador()
    novo = _validar(TETO_GERAL, valor)
    con = conectar()
    try:
        antes = float(ler(TETO_GERAL, con))
        _gravar(con, TETO_GERAL, novo, ator.pessoa)
        registrar("alterar_teto_geral", None, {"valor": antes}, {"valor": novo}, conexao=con, alvo=TETO_GERAL)
        con.commit()
    finally:
        con.close()
    return {"antes": antes, "depois": novo}


def o_que_desfazer() -> dict | None:
    """A última mudança do teto geral ainda não desfeita: {"quem", "quando", "agora", "volta_para"} ou None."""
    con = conectar()
    try:
        linhas = con.execute("SELECT acao, pessoa, quando, antes, depois FROM registro_acoes "
                             "WHERE acao IN ('alterar_teto_geral', 'desfazer_teto_geral') "
                             "ORDER BY id DESC LIMIT 1").fetchall()
    finally:
        con.close()
    if not linhas or linhas[0]["acao"] != "alterar_teto_geral":
        return None
    l = linhas[0]
    from app.apresentacao import horario_para_tela
    from app.limites_ia import FUSO_DO_TETO_GERAL
    quando = horario_para_tela({"fuso": FUSO_DO_TETO_GERAL}, l["quando"])     # horário de Recife, nunca UTC
    return {"quem": l["pessoa"], "quando": quando, "agora": json.loads(l["depois"])["valor"],
            "volta_para": json.loads(l["antes"])["valor"]}


def desfazer_teto_geral() -> dict:
    """Volta o teto geral ao valor de antes da última mudança (uma vez; desfazer de novo não volta mais)."""
    from app.registro import registrar
    ator = _exigir_operador()
    alvo = o_que_desfazer()
    if alvo is None:
        raise NadaParaDesfazer("Não há mudança do teto geral para desfazer.")
    con = conectar()
    try:
        antes = float(ler(TETO_GERAL, con))
        _gravar(con, TETO_GERAL, float(alvo["volta_para"]), ator.pessoa)
        registrar("desfazer_teto_geral", None, {"valor": antes}, {"valor": float(alvo["volta_para"])},
                  conexao=con, alvo=TETO_GERAL)
        con.commit()
    finally:
        con.close()
    return {"antes": antes, "depois": float(alvo["volta_para"])}
