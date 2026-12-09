"""Cenário (h): segurança pelas portas de verdade.
- Quem é da loja (lojista) não entra no painel do operador: nem pela tela de login, nem com o cookie dele na API.
- Sessão vencida: a tela volta para o login (operador e lojista).
- Pedido que escreve sem o token CSRF (ou com um errado) é recusado (403), e nada muda no banco."""
from __future__ import annotations

import pytest

from tests_e2e.ajuda import criar_operador, entrar_lojista, entrar_operador
from tests_e2e.ambiente import SENHA
from tests_e2e.test_a_implantacao import ESTADO

OP = "/api/operador/v1"


def _contexto(navegador):
    c = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
    c.set_default_timeout(15000)
    return c, c.new_page()


def test_h_lojista_nao_entra_no_operador(sistema, navegador):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s = sistema
    ctx, p = _contexto(navegador)
    p.goto(s.operador.url + "/")
    p.get_by_label("E-mail").fill("gina@exemplo.com")
    p.get_by_label("Senha").fill(SENHA)
    p.get_by_role("button", name="Entrar").click()
    p.get_by_role("alert").first.wait_for()
    assert not p.get_by_role("heading", name="Visão geral").is_visible()
    assert p.request.get(f"{s.operador.url}{OP}/lojas").status == 401
    ctx.close()
    # com o cookie do painel da loja, a API do operador não reconhece ninguém
    ctx, p = _contexto(navegador)
    entrar_lojista(p, s, "gina@exemplo.com")
    sessao = next(c["value"] for c in ctx.cookies() if c["name"] == "leo_sessao")
    r = p.request.get(f"{s.operador.url}{OP}/lojas", headers={"Cookie": f"leo_operador={sessao}; leo_sessao={sessao}"})
    assert r.status == 401, r.status
    ctx.close()


def test_h_sessao_vencida_volta_ao_login(sistema, navegador):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s = sistema
    ctx, p = _contexto(navegador)
    entrar_operador(p, s, criar_operador("Operador Implantacao", "implantacao@exemplo.com"))
    s.executar("UPDATE sessoes_operador SET expira_em = '2000-01-01 00:00:00' WHERE revogada_em IS NULL")
    p.reload()
    p.get_by_label("E-mail").wait_for()
    assert p.request.get(f"{s.operador.url}{OP}/lojas").status == 401
    ctx.close()
    ctx, p = _contexto(navegador)
    entrar_lojista(p, s, "bruno@exemplo.com")
    s.executar("UPDATE sessoes SET expira_em = '2000-01-01 00:00:00' WHERE revogada_em IS NULL")
    p.reload()
    p.wait_for_url(lambda u: "/entrar" in u)
    assert p.request.get(f"{s.lojista.url}/api/v1/leads").status == 401
    ctx.close()


def test_h_sem_csrf_e_recusado(sistema, navegador):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    ctx, p = _contexto(navegador)
    entrar_operador(p, s, criar_operador("Operador Implantacao", "implantacao@exemplo.com"))
    versao = p.request.get(f"{s.operador.url}{OP}/lojas/{loja}/configuracao/identidade").json()
    nome_antes = s.consulta("SELECT nome FROM lojas WHERE id = ?", (loja,))[0]["nome"]
    for cabecalho in ({}, {"X-CSRF-Token": "token-errado"}):
        r = p.request.post(f"{s.operador.url}{OP}/lojas/{loja}/experiencia/prorrogar", data={"dias": 3},
                           headers=cabecalho)
        assert r.status == 403, (r.status, r.text)
    assert s.consulta("SELECT nome FROM lojas WHERE id = ?", (loja,))[0]["nome"] == nome_antes
    assert versao is not None
    ctx.close()
    ctx, p = _contexto(navegador)
    entrar_lojista(p, s, "bruno@exemplo.com")
    lead = ESTADO.get("cliente_c") or "5581988880202"
    for cabecalho in ({}, {"X-CSRF-Token": "token-errado"}):
        r = p.request.post(f"{s.lojista.url}/api/v1/conversas/{lead}/devolver", headers=cabecalho)
        assert r.status == 403, (r.status, r.text)
    ctx.close()
