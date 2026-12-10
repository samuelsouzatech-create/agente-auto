"""SE6, item 8: as entradas das APIs do painel e do operador recusam campo a mais (extra='forbid').

Catraca: toda rota com corpo, nas duas APIs, usa um modelo com extra='forbid'. Rota nova com modelo frouxo
(ou corpo como dict solto) fica vermelha.
"""
import pydantic
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

BASE = "https://testserver"


def _apps():
    from app.api_operador.main import criar_app as operador
    from app.api_painel.main import criar_app as painel
    return {"painel": painel(), "operador": operador()}


def _modelos_de_corpo(app):
    for rota in app.routes:
        if not isinstance(rota, APIRoute):
            continue
        for campo in rota.dependant.body_params:
            yield rota, getattr(campo, "type_", None) or campo.field_info.annotation


def test_catraca_todo_corpo_recusa_campo_a_mais():
    frouxos, vistos = [], 0
    for nome, app in _apps().items():
        for rota, tipo in _modelos_de_corpo(app):
            vistos += 1
            ok = isinstance(tipo, type) and issubclass(tipo, pydantic.BaseModel) \
                and tipo.model_config.get("extra") == "forbid"
            if not ok:
                frouxos.append(f"{nome} {sorted(rota.methods)} {rota.path}: {tipo}")
    assert vistos >= 40
    assert not frouxos, frouxos


def test_campo_a_mais_no_login_vira_422_nos_dois_paineis():
    from app.api_operador.main import PREFIXO
    apps = _apps()
    painel = TestClient(apps["painel"], base_url=BASE, raise_server_exceptions=False)
    r = painel.post("/api/v1/auth/login", json={"email": "x@exemplo.com", "senha": "y", "loja_id": 2})
    assert r.status_code == 422
    operador = TestClient(apps["operador"], base_url=BASE, raise_server_exceptions=False)
    r = operador.post(PREFIXO + "/auth/login", json={"email": "x@exemplo.com", "senha": "y", "papel": "operador"})
    assert r.status_code == 422


@pytest.mark.parametrize("corpo", [{"email": "x@exemplo.com", "senha": "y"}])
def test_sem_campo_a_mais_continua_igual(corpo):
    apps = _apps()
    painel = TestClient(apps["painel"], base_url=BASE, raise_server_exceptions=False)
    r = painel.post("/api/v1/auth/login", json=corpo)
    assert r.status_code in (401, 422, 429) and "extra" not in r.text.lower()
