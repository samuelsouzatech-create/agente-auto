"""
Formato único de erro da API do operador: {codigo, mensagem, campos?} (o mesmo da API do lojista).

- recusado: uma regra de app/ disse não (loja no ar, checklist incompleto, valor inválido...). A mensagem é a
  que a própria função de app/ escreveu, a mesma que o Streamlit mostrava.
- Nunca devolve o que a pessoa digitou (pode ser uma senha).
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api_painel.erros import CODIGOS as _CODIGOS_DO_PAINEL

CODIGOS = {
    **{c: _CODIGOS_DO_PAINEL[c] for c in ("nao_autenticado", "sem_permissao", "csrf_invalido", "invalido",
                                         "muitas_tentativas", "nao_encontrado", "conflito", "erro_interno")},
    "credenciais_invalidas": (401, "E-mail ou senha não conferem."),
    "recusado": (422, "Não foi possível fazer isto."),
}
_PARTES_TECNICAS = {"body", "query", "path", "header", "cookie"}


class ErroApi(Exception):
    def __init__(self, codigo: str, campos: dict | None = None, mensagem: str | None = None):
        status, padrao = CODIGOS[codigo]
        super().__init__(codigo)
        self.status, self.codigo = status, codigo
        self.mensagem = mensagem or padrao
        self.campos = dict(campos) if campos else None

    def corpo(self) -> dict:
        corpo = {"codigo": self.codigo, "mensagem": self.mensagem}
        if self.campos:
            corpo["campos"] = self.campos
        return corpo


def recusado(erro: Exception) -> ErroApi:
    """Erro de regra de app/ -> 422 com a mensagem da própria função."""
    return ErroApi("recusado", mensagem=str(erro) or None)


def _json(codigo: str, status: int | None = None, campos: dict | None = None) -> JSONResponse:
    erro = ErroApi(codigo, campos)
    return JSONResponse(erro.corpo(), status_code=status or erro.status)


def instalar(app: FastAPI) -> None:
    @app.exception_handler(ErroApi)
    async def _erro_api(request: Request, erro: ErroApi):
        return JSONResponse(erro.corpo(), status_code=erro.status)

    @app.exception_handler(RequestValidationError)
    async def _entrada_invalida(request: Request, erro: RequestValidationError):
        campos = {}
        for item in erro.errors():
            nome = ".".join(str(p) for p in item.get("loc", ()) if p not in _PARTES_TECNICAS)
            campos[nome or "corpo"] = "Valor inválido."
        return _json("invalido", campos=campos)

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, erro: StarletteHTTPException):
        if erro.status_code in (404, 405):
            return _json("nao_encontrado", status=erro.status_code)
        return _json("invalido", status=erro.status_code)

    @app.exception_handler(Exception)
    async def _inesperado(request: Request, erro: Exception):
        from app import erros as _servico_de_erros      # sem texto do pedido, só tipo e rastro
        _servico_de_erros.capturar(erro, onde="api-operador")
        return _json("erro_interno")
