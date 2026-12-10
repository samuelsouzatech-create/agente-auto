"""SE6, item 8: as entradas das APIs do painel e do operador recusam campo a mais (extra='forbid').

Catraca: toda rota com corpo, nas duas APIs, usa um modelo com extra='forbid'. Rota nova com modelo frouxo
(ou corpo como dict solto) fica vermelha.
"""
import pytest
from fastapi.testclient import TestClient

BASE = "https://testserver"


def _apps():
    from app.api_operador.main import criar_app as operador
    from app.api_painel.main import criar_app as painel
    return {"painel": painel(), "operador": operador()}


def _corpos_json(app):
    """Pelo OpenAPI (a forma que os outros testes de rota usam): cada corpo JSON e o esquema dele. Corpo de
    arquivo (multipart, envio de planilha e foto) não é modelo e fica de fora."""
    esquema = app.openapi()
    componentes = esquema.get("components", {}).get("schemas", {})
    for caminho, operacoes in esquema["paths"].items():
        for metodo, op in operacoes.items():
            corpo = (op.get("requestBody") or {}).get("content", {}).get("application/json")
            if corpo is None:
                continue
            schema = corpo["schema"]
            opcoes = [o for o in schema.get("anyOf", []) if o.get("type") != "null"]   # corpo opcional
            if len(opcoes) == 1:
                schema = opcoes[0]
            ref = schema.get("$ref", "")
            yield f"{metodo.upper()} {caminho}", componentes.get(ref.rsplit("/", 1)[-1]) if ref else schema


def test_catraca_todo_corpo_recusa_campo_a_mais():
    frouxos, vistos = [], 0
    for nome, app in _apps().items():
        for rota, esquema in _corpos_json(app):
            vistos += 1
            if not esquema or esquema.get("additionalProperties") is not False:
                frouxos.append(f"{nome} {rota}")
    assert vistos >= 40
    assert not frouxos, frouxos


def test_campo_a_mais_no_login_vira_422_nos_dois_paineis():
    from app.api_operador.main import PREFIXO
    apps = _apps()
    painel = TestClient(apps["painel"], base_url=BASE, raise_server_exceptions=False)
    r = painel.post("/api/v1/auth/login", json={"email": "x@exemplo.com", "senha": "y", "loja_id": 2})
    assert r.status_code == 422
    operador = TestClient(apps["operador"], base_url=BASE, raise_server_exceptions=False)
    r = operador.post(PREFIXO + "/auth/entrar", json={"email": "x@exemplo.com", "senha": "y", "papel": "operador"})
    assert r.status_code == 422


@pytest.mark.parametrize("corpo", [{"email": "x@exemplo.com", "senha": "y"}])
def test_sem_campo_a_mais_continua_igual(corpo):
    apps = _apps()
    painel = TestClient(apps["painel"], base_url=BASE, raise_server_exceptions=False)
    r = painel.post("/api/v1/auth/login", json=corpo)
    assert r.status_code in (401, 422, 429) and "extra" not in r.text.lower()
