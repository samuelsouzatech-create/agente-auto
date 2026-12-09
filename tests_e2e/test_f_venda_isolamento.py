"""Cenário (f): "vendido na loja" (balcão) e registro de venda pelo painel do cliente; isolamento entre lojas
(tela e API): quem é da loja A não vê nem mexe em nada da loja B, nem chutando o endereço."""
from __future__ import annotations

import re
from datetime import date

import pytest

from tests_e2e.ajuda import criar_pessoa_da_loja, entrar_lojista
from tests_e2e.test_a_implantacao import ESTADO, NUMERO_DA_LOJA


def test_f_vendido_na_loja_venda_e_isolamento(sistema, navegador):
    if not ESTADO.get("pronta") or not ESTADO.get("cliente_c"):
        pytest.skip("depende dos cenários (a) e (c)")
    s, loja = sistema, ESTADO["loja"]
    cliente_c = ESTADO["cliente_c"]

    def aba():
        c = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
        c.set_default_timeout(15000)
        return c, c.new_page()

    # --- vendido na loja (gestora, pela Ficha do carro)
    ctx, p = aba()
    entrar_lojista(p, s, "gina@exemplo.com")
    p.goto(f"{s.lojista.url}/estoque")
    p.get_by_role("list", name="Carros").get_by_role("button").filter(has_text="Kwid").first.click()
    p.get_by_label("Motivo").fill("Cliente veio direto à loja")
    p.get_by_role("button", name="Marcar como vendido na loja").click()
    p.get_by_role("note").filter(has_text="Vendido na loja").wait_for()
    ctx.close()
    kwid = s.consulta("SELECT id, status, vendido_na_loja_motivo, vendido_na_loja_por FROM estoque "
                      "WHERE loja_id = ? AND codigo_loja = 'E07'", (loja,))[0]
    # balcão: indisponível na hora, com motivo e quem; NÃO é venda (não entra em vendas)
    assert kwid["status"] == "indisponivel" and kwid["vendido_na_loja_motivo"] == "Cliente veio direto à loja", kwid
    assert kwid["vendido_na_loja_por"] == "Gina Gestora", kwid
    assert not s.consulta("SELECT 1 FROM vendas WHERE veiculo_id = ?", (kwid["id"],))
    assert s.consulta("SELECT 1 FROM registro_acoes WHERE loja_id = ? AND acao = 'vendido_na_loja'", (loja,))
    r = s.cliente_escreve(NUMERO_DA_LOJA, "5581988880601", "Oi, vocês têm Kwid?")
    print("\n[f] Kwid depois do balcão ->", r)
    assert not any("52.900" in m for m in r), "o Léo ofereceu o carro vendido no balcão"

    # --- registrar a venda (vendedor, pela conversa do cliente do cenário c)
    ctx, p = aba()
    entrar_lojista(p, s, "bruno@exemplo.com")
    p.goto(f"{s.lojista.url}/conversas/{cliente_c}")
    p.get_by_role("button", name="Registrar venda").first.click()
    j = p.get_by_role("dialog")
    j.get_by_role("radio", name=re.compile("Compass")).check()
    from zoneinfo import ZoneInfo
    from datetime import datetime
    j.get_by_label("Data da venda").fill(datetime.now(ZoneInfo("America/Recife")).strftime("%Y-%m-%d"))
    j.get_by_role("button", name="Financiado").click()
    j.get_by_role("button", name="48x").click()
    j.get_by_role("button", name="Registrar venda").click()
    p.get_by_role("dialog", name="Venda registrada").wait_for()
    venda = s.consulta("SELECT v.vendedor, v.forma_pagamento, e.modelo, e.status FROM vendas v "
                       "JOIN estoque e ON e.id = v.veiculo_id WHERE v.loja_id = ? AND v.lead_id = ?", (loja, cliente_c))
    assert venda and venda[0]["modelo"] == "Compass" and venda[0]["status"] == "vendido", venda
    assert venda[0]["vendedor"] == "Bruno Vendedor" and venda[0]["forma_pagamento"] == "financiado", venda

    # --- isolamento: a loja B (texto colado) tem um cliente; ninguém da loja A chega nele
    outra = s.consulta("SELECT id FROM lojas WHERE nome = 'Loja E2E Texto Colado'")[0]["id"]
    lead_b = "5581977770001"
    s.executar("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, ?, 'Cliente da Loja B') ON CONFLICT DO NOTHING",
               (lead_b, outra))
    s.executar("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, tipo, conteudo, criado_em) "
               "VALUES (?, ?, 'whatsapp', 'cliente', 'texto', 'Mensagem só da loja B', ?)",
               (lead_b, outra, date.today().isoformat() + " 12:00:00"))
    api = f"{s.lojista.url}/api/v1"
    assert p.request.get(f"{api}/conversas/{lead_b}").status == 404           # API, chutando o endereço
    p.goto(f"{s.lojista.url}/conversas/{lead_b}")
    p.wait_for_timeout(1500)
    assert "Mensagem só da loja B" not in p.locator("body").inner_text()      # tela
    ctx.close()

    dono_b = criar_pessoa_da_loja(outra, "Beto Dono B", "dono", "beto@exemplo.com")
    ctx, p = aba()
    entrar_lojista(p, s, dono_b)
    corolla_a = s.consulta("SELECT id FROM estoque WHERE loja_id = ? AND codigo_loja = 'E03'", (loja,))[0]["id"]
    assert p.request.get(f"{api}/estoque/{corolla_a}/ficha").status == 404
    tentativa = p.request.put(f"{api}/estoque/{corolla_a}", data={"preco": 1000},
                              headers={"X-CSRF-Token": _csrf(ctx)})
    assert tentativa.status in (403, 404), tentativa.status
    assert float(s.consulta("SELECT preco FROM estoque WHERE id = ?", (corolla_a,))[0]["preco"]) == 94900
    assert p.request.get(f"{api}/conversas/{cliente_c}").status == 404
    p.goto(f"{s.lojista.url}/estoque")
    cartoes = p.get_by_role("list", name="Carros").get_by_role("button")
    cartoes.first.wait_for()
    textos = " ".join(cartoes.all_inner_texts())
    assert cartoes.count() == 4 and "Kwid" not in textos and "Civic" not in textos, textos
    ctx.close()


def _csrf(contexto) -> str:
    for c in contexto.cookies():
        if "csrf" in c["name"].lower():
            return c["value"]
    return ""
