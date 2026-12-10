"""
Acesso ao painel do operador (D4): entrar, sair e eu.

- Só papel "operador" (sem loja) entra. Qualquer falha responde igual ("E-mail ou senha não conferem").
- Bloqueio por tentativas por e-mail e por origem (as mesmas regras de app/autenticacao).
- Cookie leo_operador: HttpOnly, Secure, SameSite=Strict, só no caminho /api/operador, 12 h.
- O código CSRF vem no corpo (entrar e eu); o token nunca.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from app.entrada_estrita import EntradaEstrita

import banco
from app import autenticacao, sessoes_operador
from app.api_operador.dependencias import (CAMINHO_DO_COOKIE, COOKIE, exigir_csrf, operador_logado,
                                           token_do_pedido)
from app.api_operador.erros import ErroApi
from app.relogio import do_banco

MAX_EMAIL = 254
router = APIRouter(prefix="/auth", tags=["Acesso"])


class Entrada(EntradaEstrita):
    email: str = ""
    senha: str = ""


def _origem(request: Request) -> str:
    return request.client.host if request.client else "desconhecida"


def _eu(sessao: dict) -> dict:
    return {"nome": sessao["nome"], "email": sessao["email"], "papel": "operador", "csrf": sessao["csrf"],
            "expira_em": do_banco(sessao["expira_em"]).isoformat()}


@router.post("/entrar")
def entrar(entrada: Entrada, resposta: Response, request: Request):
    email = entrada.email.strip().lower()[:MAX_EMAIL]
    origem = _origem(request)
    with banco.como_sistema("operador: entrar (achar a pessoa pelo e-mail)"):
        if autenticacao.origem_bloqueada(origem):
            raise ErroApi("muitas_tentativas")
        achado = autenticacao.autenticar(email, entrada.senha, origem=origem)
        if achado is None or achado["papel"] != sessoes_operador.PAPEL or achado["loja_id"] is not None:
            autenticacao.anotar_login_errado_da_origem(origem)
            if achado is None and autenticacao.bloqueado_por_tentativas(email, origem=origem):
                raise ErroApi("muitas_tentativas")
            raise ErroApi("credenciais_invalidas")
        try:
            nova = sessoes_operador.criar_sessao(achado["id"], origem=origem)
        except sessoes_operador.SessaoInvalida:
            raise ErroApi("credenciais_invalidas") from None
        sessao = sessoes_operador.ler_sessao(nova["token"])
    if sessao is None:
        raise ErroApi("credenciais_invalidas")
    resposta.set_cookie(COOKIE, nova["token"], max_age=int(sessoes_operador.DURACAO.total_seconds()),
                        path=CAMINHO_DO_COOKIE, secure=True, httponly=True, samesite="strict")
    return _eu(sessao)


@router.post("/sair", status_code=204)
def sair(request: Request, sessao: dict = Depends(exigir_csrf)):
    sessoes_operador.revogar(token_do_pedido(request))
    resposta = Response(status_code=204)
    resposta.delete_cookie(COOKIE, path=CAMINHO_DO_COOKIE, secure=True, httponly=True, samesite="strict")
    return resposta


@router.get("/eu")
def eu(sessao: dict = Depends(operador_logado)):
    return _eu(sessao)
