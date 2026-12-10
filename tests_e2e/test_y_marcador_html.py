"""Cenário (y), SE5 item 5 (XSS): um cliente com NOME de perfil e MENSAGEM contendo um marcador HTML inofensivo
(uma imagem quebrada com onerror que só marcaria window.__se5). O texto entra pelo webhook REAL (assinado) e tem
que aparecer COMO TEXTO no painel do cliente (conversa) e no painel do operador (Ver como a loja): nada executa,
nenhum elemento novo é criado. O Streamlit não está na bateria: ver tests/test_se5_auditoria.py."""
from __future__ import annotations

import pytest

from tests_e2e.ajuda import Sistema_existe, criar_operador, criar_pessoa_da_loja, entrar_lojista, entrar_operador
from tests_e2e.test_a_implantacao import ESTADO, NUMERO_DA_LOJA

MARCADOR = '<img src=x onerror="window.__se5=1"><b>SE5</b>'
TELEFONE = "5581988880999"


def _nada_executou(pagina) -> None:
    assert pagina.evaluate("() => window.__se5 === undefined"), "o marcador EXECUTOU"
    assert pagina.evaluate("() => document.querySelector('img[src=\"x\"]') === null"), "o marcador virou elemento"


def test_y_marcador_html_aparece_como_texto(sistema, navegador):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    s.cliente_escreve(NUMERO_DA_LOJA, TELEFONE, MARCADOR, nome=MARCADOR)
    assert s.consulta("SELECT 1 FROM mensagens WHERE loja_id = ? AND lead_id = ? AND conteudo = ?",
                      (loja, TELEFONE, MARCADOR)), "a mensagem com o marcador não foi gravada"
    # SE5 (conserto do item 4): nome de perfil que não parece nome não entra na ficha (nem no prompt).
    assert not s.consulta("SELECT 1 FROM leads WHERE loja_id = ? AND lead_id = ? AND nome = ?",
                          (loja, TELEFONE, MARCADOR)), "o nome de perfil com HTML entrou na ficha"
    # O nome também pode vir de outro caminho (vendedor, IA): gravado direto, a tela tem de mostrar como texto.
    s.executar("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, ?, ?) ON CONFLICT (loja_id, lead_id) "
               "DO UPDATE SET nome = EXCLUDED.nome", (TELEFONE, loja, MARCADOR))

    ctx = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
    ctx.set_default_timeout(15000)
    p = ctx.new_page()
    if not Sistema_existe("marcador.dona@exemplo.com"):
        criar_pessoa_da_loja(loja, "Dona Marcador", "dono", "marcador.dona@exemplo.com")
    entrar_lojista(p, s, "marcador.dona@exemplo.com")
    p.goto(f"{s.lojista.url}/conversas/{TELEFONE}")
    p.get_by_text(MARCADOR, exact=True).first.wait_for()
    _nada_executou(p)
    ctx.close()

    ctx = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
    ctx.set_default_timeout(15000)
    p = ctx.new_page()
    entrar_operador(p, s, criar_operador("Operador Marcador", "marcador@exemplo.com"))
    p.goto(f"{s.operador.url}/lojas/{loja}/ver-como")
    p.get_by_role("button").filter(has_text=MARCADOR).first.click()
    p.get_by_role("list", name="Mensagens").get_by_text(MARCADOR, exact=True).first.wait_for()
    _nada_executou(p)
    ctx.close()
