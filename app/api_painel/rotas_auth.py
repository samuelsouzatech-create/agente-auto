"""
Rotas de acesso (C2a): login, logout, eu e trocar-senha.

- login responde SEMPRE igual para qualquer falha (e-mail desconhecido, senha
  errada, operador, suporte, loja desligada). Erros demais: 429.
- O cookie leo_sessao é HttpOnly, Secure e SameSite=Lax, e vale 7 dias (12 h no link do vendedor, C3c).
- Nenhuma rota lê loja_id do pedido: a loja vem só da sessão.
- trocar-senha define o ator a partir da sessão antes de chamar app/.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from app.entrada_estrita import EntradaEstrita

import banco
from banco import conectar
from app import autenticacao, links_senha, sessoes
from app.ator import como
from app.api_painel.dependencias import COOKIE, exigir_csrf, exigir_papel, marcar_loja, token_do_pedido
from app.api_painel.erros import ErroApi
from app.api_painel.eu import montar_eu

MAX_EMAIL = 254
router = APIRouter(prefix="/auth", tags=["Acesso"])


class LoginEntrada(EntradaEstrita):
    email: str = ""
    senha: str = ""


class TrocarSenhaEntrada(EntradaEstrita):
    senha_atual: str = ""
    senha_nova: str = ""


def _gravar_cookie(resposta: Response, token: str, escopo=None) -> None:
    resposta.set_cookie(COOKIE, token, max_age=int(sessoes.duracao_do_escopo(escopo).total_seconds()), path="/",
                        secure=True, httponly=True, samesite="lax")


def _apagar_cookie(resposta: Response) -> None:
    resposta.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")


def _pessoa(usuario_id):
    conexao = conectar()
    try:
        return conexao.execute("SELECT id, loja_id, papel, ativo FROM usuarios WHERE id = ?",
                               (usuario_id,)).fetchone()
    finally:
        conexao.close()


@router.post("/login")
def login(entrada: LoginEntrada, resposta: Response, request: Request):
    email = entrada.email.strip().lower()[:MAX_EMAIL]
    origem = _origem(request)
    # SE3: antes do login não há loja; achar a pessoa pelo e-mail e abrir a sessão é modo sistema.
    with banco.como_sistema("painel: login (achar a pessoa pelo e-mail)"):
        if autenticacao.origem_bloqueada(origem):        # revisão geral #5: limite por origem
            raise ErroApi("muitas_tentativas")
        achado = autenticacao.autenticar(email, entrada.senha, origem=origem)
        if achado is None:
            autenticacao.anotar_login_errado_da_origem(origem)
            if autenticacao.bloqueado_por_tentativas(email, origem=origem):
                raise ErroApi("muitas_tentativas")
            raise ErroApi("credenciais_invalidas")
        pessoa = _pessoa(achado["id"])
        if pessoa is None or pessoa["papel"] not in sessoes.PAPEIS_COM_LOGIN or not pessoa["loja_id"]:
            raise ErroApi("credenciais_invalidas")
        try:
            token = sessoes.criar_sessao(pessoa["id"], pessoa["loja_id"], pessoa["papel"])
        except ValueError:
            raise ErroApi("credenciais_invalidas") from None
        sessao = sessoes.ler_sessao(token)
        if sessao is None:                      # loja desligada, por exemplo
            sessoes.revogar(token)
            raise ErroApi("credenciais_invalidas")
    marcar_loja(sessao["loja_id"])
    _gravar_cookie(resposta, token)
    return montar_eu(sessao, token)


@router.post("/logout", status_code=204)
def logout(request: Request, sessao: dict = Depends(exigir_csrf)):
    sessoes.revogar(token_do_pedido(request))
    resposta = Response(status_code=204)
    _apagar_cookie(resposta)
    return resposta


@router.get("/eu")
def eu(request: Request, sessao: dict = Depends(exigir_papel(*sessoes.PAPEIS_DA_SESSAO))):
    return montar_eu(sessao, token_do_pedido(request))


@router.post("/trocar-senha", status_code=204)
def trocar_senha(entrada: TrocarSenhaEntrada, request: Request,
                 sessao: dict = Depends(exigir_csrf)):
    if sessao["papel"] not in sessoes.PAPEIS_COM_LOGIN:      # o link não tem senha
        raise ErroApi("sem_permissao")
    with como(sessao["nome"], "cliente", "api", sessao["loja_id"]):
        try:
            autenticacao.trocar_senha(sessao["usuario_id"], entrada.senha_atual, entrada.senha_nova,
                                      manter_sessao=token_do_pedido(request), origem=_origem(request))
        except autenticacao.SenhaAtualErrada:
            raise ErroApi("invalido", {"senha_atual": "Senha atual incorreta."}) from None
        except autenticacao.MuitasTentativas:
            raise ErroApi("muitas_tentativas") from None
        except autenticacao.SenhaFraca as erro:
            raise ErroApi("senha_fraca", {"senha_nova": str(erro)}) from None
        except autenticacao.DadosInvalidos:
            raise ErroApi("invalido") from None
    return Response(status_code=204)


# ------------------------------------------------------------ C2f: criar e recuperar senha
# As duas rotas são públicas (sem sessão e sem CSRF), como o login.

class EsqueciSenhaEntrada(EntradaEstrita):
    email: str = ""


class CriarSenhaEntrada(EntradaEstrita):
    token: str = ""
    senha_nova: str = ""


def _origem(request: Request) -> str:
    return request.client.host if request.client else "desconhecida"


@router.post("/esqueci-senha", status_code=202)
def esqueci_senha(entrada: EsqueciSenhaEntrada, request: Request):
    # Sempre a mesma resposta, exista ou não o e-mail. SE2: limite também por endereço.
    try:
        with banco.como_sistema("painel: esqueci a senha (achar a pessoa pelo e-mail)"):
            links_senha.pedir_link(entrada.email, origem=_origem(request))
    except autenticacao.MuitasTentativas:
        raise ErroApi("muitas_tentativas") from None
    return {"mensagem": links_senha.MENSAGEM_PEDIDO}


@router.post("/criar-senha", status_code=204)
def criar_senha(entrada: CriarSenhaEntrada, request: Request):
    # O ator é a dona do link, definido antes de chamar app/ (P6).
    origem = _origem(request)
    with banco.como_sistema("painel: criar senha (achar a pessoa pelo link)"):
        if links_senha.link_errado_demais(origem):
            raise ErroApi("muitas_tentativas")
        pessoa = links_senha.pessoa_do_link(entrada.token)
        if pessoa is None:
            links_senha.anotar_link_errado(origem)
            raise ErroApi("link_invalido")
    marcar_loja(pessoa["loja_id"])                       # SE3: o resto só na loja da pessoa
    with como(pessoa["nome"], "cliente", "api", pessoa["loja_id"]):
        try:
            links_senha.criar_senha(entrada.token, entrada.senha_nova)
        except autenticacao.SenhaFraca as erro:
            raise ErroApi("senha_fraca", {"senha_nova": str(erro)}) from None
        except links_senha.LinkInvalido:
            with banco.como_sistema("painel: criar senha (anotar link errado)"):
                links_senha.anotar_link_errado(origem)
            raise ErroApi("link_invalido") from None
    return Response(status_code=204)
