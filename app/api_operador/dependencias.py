"""
Dependências da API do operador (Maratona 9, OP1, decisão D4).

- operador_logado: a sessão do cookie leo_operador. Sem sessão válida, 401. Cada pedido começa SEM marca de
  loja (não vê nada); depois da sessão conferida, o resto do pedido roda no modo sistema (vê todas as lojas,
  como o Streamlit do operador).
- exigir_csrf: toda rota que escreve exige X-CSRF-Token igual ao da sessão.
- ator(sessao): quem age é o operador que entrou (papel operador, origem painel). Vai para o Registro.
"""
from __future__ import annotations

from fastapi import Depends, Request

import banco
from app import sessoes_operador
from app.ator import como
from app.api_operador.erros import ErroApi

COOKIE = "leo_operador"
CAMINHO_DO_COOKIE = "/api/operador"
CABECALHO_CSRF = "X-CSRF-Token"


def token_do_pedido(request: Request):
    return request.cookies.get(COOKIE) or None


def operador_logado(request: Request) -> dict:
    token = token_do_pedido(request)
    with banco.como_sistema("operador: achar a sessão pelo token"):
        sessao = sessoes_operador.ler_sessao(token)
    if sessao is None:
        raise ErroApi("nao_autenticado")
    try:
        banco.marcar_sistema_do_pedido(f"operador: {sessao['nome']}")
    except RuntimeError:                 # fora de um pedido (alguns testes chamam direto)
        pass
    return sessao


def exigir_csrf(request: Request, sessao: dict = Depends(operador_logado)) -> dict:
    if not sessoes_operador.csrf_confere(sessao, request.headers.get(CABECALHO_CSRF)):
        raise ErroApi("csrf_invalido")
    return sessao


def ator(sessao: dict):
    """with ator(sessao): ... — as funções de app/ gravam no Registro quem foi."""
    return como(sessao["nome"], "operador", "painel")
