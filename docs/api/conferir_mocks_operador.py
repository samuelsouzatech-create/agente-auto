"""Confere o contrato da API do OPERADOR (Maratona 9): cada dado falso obedece ao operador.yaml.

Uso, na raiz do repositório:
    python docs/api/conferir_mocks_operador.py

Confere também que: o operador.yaml é um OpenAPI válido; todo dado falso está no índice; toda rota tem ao menos
um dado falso de sucesso; todo horário em ISO tem fuso; nenhum dado falso tem senha de verdade nem token.
Diferente da API do cliente, aqui loja_id é permitido (o operador vê todas as lojas). Sai com código 1 se falhar.
"""
import json
import os
import re
import sys

import yaml
from jsonschema import Draft202012Validator
from openapi_spec_validator import validate as validar_openapi

AQUI = os.path.dirname(os.path.abspath(__file__))
PASTA = os.path.join(AQUI, "mocks_operador")
_DATA_HORA = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d")


def carregar():
    with open(os.path.join(AQUI, "operador.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


def _resolver(doc, no):
    while isinstance(no, dict) and "$ref" in no and no["$ref"].startswith("#/components/responses/"):
        no = doc["components"]["responses"][no["$ref"].split("/")[-1]]
    return no


def esquema(doc, rota, metodo, status, tipo):
    op = doc["paths"][rota][metodo]
    if tipo == "pedido":
        return op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema")
    resp = _resolver(doc, op["responses"][status])
    return resp.get("content", {}).get("application/json", {}).get("schema")


def validador(doc, schema):
    return Draft202012Validator({**schema, "components": doc["components"]})


def horarios_sem_fuso(valor, caminho="$"):
    ruins = []
    if isinstance(valor, dict):
        for k, v in valor.items():
            ruins += horarios_sem_fuso(v, f"{caminho}.{k}")
    elif isinstance(valor, list):
        for i, v in enumerate(valor):
            ruins += horarios_sem_fuso(v, f"{caminho}[{i}]")
    elif isinstance(valor, str) and _DATA_HORA.match(valor) and not re.search(r"(Z|[+-]\d\d:\d\d)$", valor):
        ruins.append(caminho)
    return ruins


_CARA_DE_TOKEN = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}|\bEAA[A-Za-z0-9]{20,}")


def _tem_token(dado) -> bool:
    """Campo chamado token, ou valor com cara de token (Telegram ou Meta). A PALAVRA "token" num texto da tela
    ("Colar o token") pode: é o nome do botão que a especificação pede."""
    if isinstance(dado, dict):
        return any(str(k).lower() == "token" or _tem_token(v) for k, v in dado.items())
    if isinstance(dado, list):
        return any(_tem_token(v) for v in dado)
    return isinstance(dado, str) and bool(_CARA_DE_TOKEN.search(dado))


def conferir() -> list[str]:
    doc = carregar()
    erros = []
    try:
        validar_openapi(doc)
    except Exception as erro:                       # noqa: BLE001
        erros.append(f"operador.yaml não é um OpenAPI válido: {erro}")
    with open(os.path.join(PASTA, "_indice.json"), encoding="utf-8") as f:
        indice = json.load(f)
    arquivos = {n for n in os.listdir(PASTA) if n.endswith(".json") and n != "_indice.json"}
    for sobrando in sorted(arquivos - set(indice)):
        erros.append(f"{sobrando}: não está no _indice.json")
    com_sucesso = set()
    for nome, info in indice.items():
        caminho = os.path.join(PASTA, nome)
        if not os.path.exists(caminho):
            erros.append(f"{nome}: está no índice mas o arquivo não existe")
            continue
        with open(caminho, encoding="utf-8") as f:
            dado = json.load(f)
        try:
            schema = esquema(doc, info["rota"], info["metodo"], info["status"], info["tipo"])
        except KeyError:
            erros.append(f"{nome}: rota/método/status não existe no contrato")
            continue
        if schema is None:
            erros.append(f"{nome}: o contrato não tem corpo para isto")
            continue
        for e in validador(doc, schema).iter_errors(dado):
            erros.append(f"{nome}: {'/'.join(map(str, e.path)) or '$'}: {e.message}")
        erros += [f"{nome}: horário sem fuso em {c}" for c in horarios_sem_fuso(dado)]
        if _tem_token(dado):
            erros.append(f"{nome}: dado falso com token (o token nunca sai da API)")
        if info["tipo"] == "resposta" and info["status"].startswith("2"):
            com_sucesso.add((info["rota"], info["metodo"]))
    for rota, metodos in doc["paths"].items():
        for metodo, op in metodos.items():
            if metodo not in ("get", "post", "put", "patch", "delete"):
                continue
            sucesso_sem_corpo = all(s.startswith("2") is False or s == "204" for s in op["responses"])
            # arquivo (foto, planilha modelo): não cabe num dado falso em JSON; a tela usa o link direto
            arquivo = all("application/json" not in (r.get("content") or {}) for s, r in op["responses"].items()
                          if s.startswith("2") and "content" in r)
            sucesso_sem_corpo = sucesso_sem_corpo or arquivo
            if (rota, metodo) not in com_sucesso and not sucesso_sem_corpo:
                erros.append(f"{metodo.upper()} {rota}: sem dado falso de sucesso")
    return erros


if __name__ == "__main__":
    achados = conferir()
    for linha in achados:
        print("ERRO:", linha)
    print("Contrato do operador: " + ("tudo certo." if not achados else f"{len(achados)} problema(s)."))
    sys.exit(1 if achados else 0)
