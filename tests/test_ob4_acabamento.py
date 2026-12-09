"""
M10 OB4 (pendências e acabamento): "voltou" em 48 h; renomear loja vai ao Registro; ajuda do Conhecimento;
"Veio do Léo" na venda (migração 34), no Registro e no relatório da experiência; "1 segundo". Duas lojas.
"""
from datetime import timedelta

import banco
from app import lojas_admin, vendas as _vendas
from app.ator import como
from app.estoque import adicionar_carro
from app.estoque_conhecimento import NOTA_CONHECIMENTO
from app.experiencia_relatorio import _plural, relatorio
from app.registro_leitura import ROTULOS
from app.registro_tela import _por_acao
from tests.test_op5_experiencia import _msg, _sql, _um, dia, duas, em_exp  # noqa: F401  (fixtures)


# ------------------------------------------------------------ migração 34

def test_migracao_34_cria_a_coluna():
    assert banco.VERSAO_SCHEMA >= 34
    assert _um("SELECT nome FROM migracoes_aplicadas WHERE versao = 34") == "venda_veio_do_leo"
    assert "veio_do_leo" in banco.colunas("vendas")


def test_migracao_34_sobe_da_33_sem_perder_dado():
    import psycopg
    sql = (banco.PASTA_MIGRACOES / "034_venda_veio_do_leo.sql").read_text(encoding="utf-8")
    with psycopg.connect(banco.url_do_dono()) as bruta:
        try:
            bruta.execute("ALTER TABLE vendas DROP COLUMN veio_do_leo")
            bruta.execute("INSERT INTO vendas (loja_id, lead_id, veiculo_id, data_venda, forma_pagamento) "
                          "VALUES (1, 'antiga', 1, '2026-11-01', 'avista')")
            bruta.execute("SET CONSTRAINTS ALL IMMEDIATE")              # resolve a checagem adiada antes do ALTER
            antes = bruta.execute("SELECT COUNT(*) FROM vendas").fetchone()[0]
            bruta.execute(sql)
            assert bruta.execute("SELECT COUNT(*) FROM vendas").fetchone()[0] == antes
            assert bruta.execute("SELECT veio_do_leo FROM vendas WHERE lead_id = 'antiga'").fetchone() == (None,)
            bruta.execute(sql)                                            # rodar de novo não quebra
        finally:
            bruta.rollback()


# ------------------------------------------------------------ "Veio do Léo"

class vendas:                     # a venda é da equipe da loja (loja no ar: o operador só vê)
    sugestao_veio_do_leo = staticmethod(_vendas.sugestao_veio_do_leo)

    @staticmethod
    def registrar_venda(loja, *args, **kwargs):
        with como("Vera", "cliente", "painel", loja_id=loja):
            return _vendas.registrar_venda(loja, *args, **kwargs)


def _carro(loja):
    return adicionar_carro("Fiat", "Argo", 2022, 30000, "Prata", "Manual", 70000.0, loja_id=loja)


def test_veio_do_leo_sugerido_gravado_e_no_registro(duas):
    a, b = duas
    _msg(a, "C1", "cliente", dia(1))
    _msg(a, "C1", "leo", dia(1) + timedelta(seconds=30))
    _msg(a, "C2", "cliente", dia(1))                       # o Léo nunca respondeu o C2
    assert vendas.sugestao_veio_do_leo(a, "C1") is True
    assert vendas.sugestao_veio_do_leo(a, "C2") is False
    assert vendas.sugestao_veio_do_leo(b, "C1") is False   # a loja B não enxerga a conversa da A
    r1 = vendas.registrar_venda(a, "C1", _carro(a), "2026-12-01", "avista")          # sem dizer: vale a sugestão
    r2 = vendas.registrar_venda(a, "C2", _carro(a), "2026-12-01", "avista", veio_do_leo=True)
    assert (r1["veio_do_leo"], r2["veio_do_leo"]) == (True, True)
    r3 = vendas.registrar_venda(a, "C1", _carro(a), "2026-12-01", "avista", veio_do_leo=False)
    assert r3["veio_do_leo"] is False
    gravados = [l["veio_do_leo"] for l in banco_linhas("SELECT veio_do_leo FROM vendas WHERE loja_id = ? ORDER BY id", (a,))]
    assert gravados == [True, True, False]
    depois = banco_linhas("SELECT depois FROM registro_acoes WHERE acao = 'registrar_venda' AND loja_id = ? "
                          "ORDER BY id", (a,))
    textos = [_por_acao({"acao": "registrar_venda", "antes": None, "depois": _json(l["depois"])}) for l in depois]
    assert textos[0].endswith("veio do Léo") and textos[2].endswith("não veio do Léo")


def banco_linhas(sql, args=()):
    from banco import conectar
    c = conectar()
    try:
        return [dict(l) for l in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def _json(v):
    import json
    return json.loads(v) if isinstance(v, str) else v


def test_relatorio_conta_vendas_do_leo_e_a_janela_de_48_horas(em_exp):
    a, b = em_exp
    vendas.registrar_venda(a, "V1", _carro(a), dia(2).date().isoformat(), "avista", veio_do_leo=True, agora=dia(5))
    vendas.registrar_venda(a, "V2", _carro(a), dia(3).date().isoformat(), "avista", veio_do_leo=False, agora=dia(5))
    vendas.registrar_venda(b, "VB", _carro(b), dia(2).date().isoformat(), "avista", veio_do_leo=True, agora=dia(5))
    # "voltou": cutucada às dia(2); L1 escreve 47 h depois (conta), L2 escreve 49 h depois (não conta)
    for lead, horas in (("L1", 47), ("L2", 49)):
        _sql("INSERT INTO remarketing_cutucadas (loja_id, lead_id, canal, silencio_de, estado, criado_em) "
             "VALUES (?, ?, 'whatsapp', 'x', 'enviado', ?)", (a, lead, banco_para(dia(2))))
        _msg(a, lead, "cliente", dia(2) + timedelta(hours=horas))
    n = {x["rotulo"]: x for x in relatorio(a, dia(6))["numeros"]}
    assert n["Vendas que vieram do Léo"]["valor"] == 1
    assert n["Vendas que vieram do Léo"]["texto"] == "1 de 2 venda(s) registrada(s)"
    assert n["Voltaram depois da cutucada"]["texto"] == "1 de 2 cliente(s)"
    assert "48 horas" in n["Voltaram depois da cutucada"]["fonte"]


def banco_para(quando):
    from app.relogio import para_banco
    return para_banco(quando)


def test_um_segundo_no_singular():
    assert _plural(1, "segundo") == "1 segundo" and _plural(2, "segundo") == "2 segundos"
    assert _plural(1, "minuto") == "1 minuto"


# ------------------------------------------------------------ renomear e Conhecimento

def test_renomear_loja_vai_ao_registro(duas):
    a, b = duas
    assert lojas_admin.renomear_loja(a, "Loja Nova A") is True
    [linha] = banco_linhas("SELECT antes, depois, loja_id FROM registro_acoes WHERE acao = 'renomear_loja'")
    assert linha["loja_id"] == a
    texto = _por_acao({"acao": "renomear_loja", "antes": _json(linha["antes"]), "depois": _json(linha["depois"])})
    assert texto == "Loja Experiência A → Loja Nova A"
    assert ROTULOS["renomear_loja"] == "Trocou o nome da loja"
    assert lojas_admin.renomear_loja(99999, "X") is False


def test_ajuda_do_conhecimento_nao_manda_por_horario():
    assert "Não ponha horário" in NOTA_CONHECIMENTO
    assert len(NOTA_CONHECIMENTO) < 400


# ------------------------------------------------------------ revisão como usuário

def test_toda_acao_gravada_no_registro_tem_nome_em_portugues():
    """M10 OB4: na revisão, o Registro mostrava "token_guardado_no_cofre", "vendido_na_loja"... Toda ação que o
    código grava precisa de rótulo (registrar("x", ...) e as da experiência)."""
    import pathlib
    import re
    from app.registro import ACOES_RELEVANTES
    gravadas = set(ACOES_RELEVANTES)
    for p in pathlib.Path("app").rglob("*.py"):
        if p.parts[:2] == ("app", "jobs"):                     # lá "registrar" é outra função (envios)
            continue
        texto = p.read_text(encoding="utf-8")
        gravadas |= set(re.findall(r'(?<![\w.])registrar\(\s*"([a-z_0-9]+)"', texto))
    assert sorted(gravadas - set(ROTULOS)) == []


def test_detalhes_legiveis_da_revisao():
    assert _por_acao({"acao": "token_guardado_no_cofre", "antes": None, "depois": {"canal": "instagram"}}) == "Canal: Instagram"
    assert _por_acao({"acao": "experiencia_prorrogar", "antes": {"dias": 14}, "depois": {"dias": 19, "mais": 5}}) == \
        "Mais 5 dia(s); agora são 19 dias"
    assert "_" not in _por_acao({"acao": "experiencia_iniciar", "antes": None,
                                 "depois": {"inicio": "2026-12-09", "dias": 14, "situacao": "em_andamento"}})
