"""
M10 OB2 (decisão do Samuel e do analista, 08/12/2026): a situação da loja numa linha só.
Em teste -> Experiência (dia X de 14) -> Cliente; ou Pausada / Encerrada. A regra interna não muda: a linha só lê
os estados que existem (tabela do mapeamento em app/linha_da_loja.py e no diário da Maratona 10).
"Colocar no ar" pergunta: começar a experiência ou já como cliente (com Registro). Duas lojas.
"""
from datetime import datetime, timedelta, timezone

import pytest

from banco import conectar
from app import experiencia, implantacao, pausa
from app.lojas import carregar_loja, limpar_cache, salvar_config
from app.linha_da_loja import linha_da_loja
from tests.test_s2_implantacao import _nova, _preparar, _um


def _linha(loja, agora=None):
    return linha_da_loja(carregar_loja(loja), agora)


def test_loja_nova_em_teste_no_primeiro_passo():
    a, b = _nova("Loja A"), _nova("Loja B")
    l = _linha(a)
    assert (l["etapa"], l["atual"], l["texto"]) == ("em_teste", 0, "Em teste")
    assert l["passos"] == ["Em teste", "Experiência (14 dias)", "Cliente"]
    assert _linha(b)["etapa"] == "em_teste"


def test_no_ar_como_cliente(monkeypatch):
    a, b = _nova("Loja A"), _nova("Loja B")
    _preparar(a, monkeypatch, bot="111111")
    assert implantacao.colocar_no_ar(a, "Loja A", como="cliente") is True
    l = _linha(a)
    assert (l["etapa"], l["atual"], l["texto"]) == ("cliente", 2, "Cliente")
    assert experiencia.situacao(a) is None
    assert _linha(b)["etapa"] == "em_teste"                                     # a B não mudou
    depois = _um("SELECT depois FROM registro_acoes WHERE acao = 'colocar_no_ar' AND loja_id = ?", (a,))
    assert '"como": "cliente"' in depois


def test_no_ar_com_experiencia_mostra_o_dia(monkeypatch):
    a = _nova("Loja A")
    _preparar(a, monkeypatch, bot="222222")
    assert implantacao.colocar_no_ar(a, "Loja A", como="experiencia") is True
    l = _linha(a)
    assert (l["etapa"], l["atual"], l["texto"]) == ("experiencia", 1, "Experiência (dia 1 de 14)")
    assert _um("SELECT COUNT(*) FROM registro_acoes WHERE acao = 'experiencia_iniciar' AND loja_id = ?", (a,)) == 1
    depois = _um("SELECT depois FROM registro_acoes WHERE acao = 'colocar_no_ar' AND loja_id = ?", (a,))
    assert '"como": "experiencia"' in depois
    em_5_dias = datetime.now(timezone.utc) + timedelta(days=4)
    assert _linha(a, em_5_dias)["texto"] == "Experiência (dia 5 de 14)"
    vencida = datetime.now(timezone.utc) + timedelta(days=16)
    assert (_linha(a, vencida)["etapa"], _linha(a, vencida)["texto"]) == ("experiencia", "Experiência (venceu; escolher)")
    experiencia.converter(a)
    assert _linha(a)["etapa"] == "cliente"


def test_experiencia_encerrada_e_pausada(monkeypatch):
    a, b = _nova("Loja A"), _nova("Loja B")
    _preparar(a, monkeypatch, bot="333333")
    _preparar(b, monkeypatch, bot="444444")
    implantacao.colocar_no_ar(a, "Loja A", como="experiencia")
    implantacao.colocar_no_ar(b, "Loja B", como="cliente")
    pausa.pausar(b, usuario="Samuel", papel="operador", motivo="teste")
    l = _linha(b)
    assert (l["etapa"], l["atual"], l["rotulo"]) == ("pausada", None, "Pausada")
    assert "continua respondendo" in l["detalhe"]
    assert _linha(a)["etapa"] == "experiencia"                                 # a pausa da B não muda a A
    experiencia.encerrar(a, datetime.now(timezone.utc) + timedelta(days=1))
    l = _linha(a)
    assert (l["etapa"], l["atual"], l["texto"]) == ("encerrada", None, "Encerrada")


def test_loja_desligada_e_encerrada():
    a = _nova("Loja A")
    conexao = conectar()
    try:
        conexao.execute("UPDATE lojas SET ativo = 0 WHERE id = ?", (a,))
        conexao.commit()
    finally:
        conexao.close()
    limpar_cache()
    assert _linha(a)["etapa"] == "encerrada"


def test_experiencia_recusada_nao_deixa_a_loja_no_ar_pela_metade(monkeypatch):
    from app.estado_loja import esta_no_ar
    a = _nova("Loja A")
    _preparar(a, monkeypatch, bot="555555")
    salvar_config(a, {"modo_sombra": True}, "Samuel", papel="operador")
    with pytest.raises(experiencia.ExperienciaInvalida):
        implantacao.colocar_no_ar(a, "Loja A", como="experiencia")
    assert not esta_no_ar(a)
    with pytest.raises(implantacao.ConfirmacaoErrada):
        implantacao.colocar_no_ar(a, "Loja A", como="outro")
    assert not esta_no_ar(a)


def test_opcoes_do_no_ar_usam_os_dias_da_loja():
    a = _nova("Loja A")
    salvar_config(a, {"experiencia.dias_padrao": 21}, "Samuel", papel="operador")
    opcoes = implantacao.opcoes_no_ar(carregar_loja(a))
    assert [o["rotulo"] for o in opcoes] == ["Começar a experiência de 21 dias", "Já como cliente"]
    assert _linha(a)["passos"][1] == "Experiência (21 dias)"


# ------------------------------------------------------------ API: a mesma linha nas três telas

from tests.test_op2_api_operador import NOME_OP, _L, lojas, op  # noqa: E402,F401  (fixtures)
from app.api_operador.main import PREFIXO  # noqa: E402


def test_lista_ficha_resumo_e_visao_geral_mandam_a_mesma_linha(op, lojas):
    a, b = lojas
    lista = {l["loja_id"]: l["linha"] for l in op.get(PREFIXO + "/lojas").json()["lojas"]}
    visao = {l["loja_id"]: l["linha"] for l in op.get(PREFIXO + "/visao-geral").json()["lojas"]}
    for loja in (a, b):
        ficha = op.get(_L(loja)).json()["linha"]
        resumo = op.get(_L(loja) + "/resumo").json()["linha"]
        assert lista[loja] == visao[loja] == ficha == resumo, loja


def test_api_colocar_no_ar_pede_a_escolha(op, lojas):
    a, _ = lojas
    impl = op.get(_L(a) + "/implantacao").json()
    assert [o["valor"] for o in impl["opcoes_no_ar"]] == ["experiencia", "cliente"]
    r = op.post(_L(a) + "/no-ar", json={"nome_digitado": "x", "como": "outro"})
    assert r.status_code == 422
