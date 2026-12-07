"""
Aplicação FastAPI do painel do OPERADOR (Maratona 9, OP1, decisões D2 e D4).

Separada da API do lojista (app/api_painel não muda). Prefixo /api/operador/v1.
    uvicorn app.api_operador.main:app --host 127.0.0.1 --port 8003
- Sem /docs, /redoc e /openapi.json (o contrato está em docs/api/operador.yaml).
- Sem CORS: o painel do operador e a API saem do mesmo endereço (porteiro, porta 8503, só 127.0.0.1).
- Cada pedido começa SEM marca de loja; a sessão do operador libera o modo sistema (dependencias.py).
- /api/operador/v1/saude responde sem login e sem banco (saúde do Docker).
"""
from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI

import banco
from app.api_operador import (erros, rotas_auth, rotas_config, rotas_conteudo, rotas_custos, rotas_equipe,
                              rotas_estoque, rotas_experiencia, rotas_implantacao, rotas_instagram, rotas_lojas, rotas_mensagens, rotas_ver_como,
                              rotas_visao)

PREFIXO = "/api/operador/v1"


class MarcaDoPedido:
    """Todo pedido começa sem marca (o banco não mostra nada das tabelas com loja_id), mesmo que o
    processo tenha declarado o modo sistema."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        with banco.pedido_do_painel():
            return await self.app(scope, receive, send)


def criar_app() -> FastAPI:
    app = FastAPI(title="Léo — API do painel do operador", version="1.0.0",
                  docs_url=None, redoc_url=None, openapi_url=None)
    erros.instalar(app)
    app.add_middleware(MarcaDoPedido)

    @app.get(PREFIXO + "/saude", tags=["Saúde"])
    def saude():
        return {"ok": True}

    app.include_router(rotas_auth.router, prefix=PREFIXO)
    app.include_router(rotas_visao.router, prefix=PREFIXO)
    for modulo in (rotas_lojas, rotas_implantacao, rotas_config, rotas_equipe,      # OP2
                   rotas_estoque, rotas_conteudo, rotas_mensagens, rotas_custos, rotas_ver_como,   # OP3
                   rotas_instagram,    # OP4
                   rotas_experiencia):  # OP5
        app.include_router(modulo.router, prefix=PREFIXO)
    from app.api_painel import logs
    logs.instalar()
    return app


load_dotenv()
app = criar_app()
from app import erros as _erros  # noqa: E402
_erros.instalar("api-operador")
