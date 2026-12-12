"""
Equipe, canais e números de teste (OP2). As mesmas funções de paginas/operador/config_equipe.py e
config_canais.py: cadastrar e editar pessoa (com a proteção de conflito), ativar/desativar, link de senha
(mostrado uma vez), "Descobrir o número do Telegram", ligar canal, colar o token (só grava no cofre; nunca
volta), testar a conexão, desativar/reativar canal e os números de teste.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import codigos_telegram, equipe_canais, links_senha, servico_bots, usuarios
from app.api_operador.comum import loja_do_endereco
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.apresentacao import nome_do_canal
from app.autenticacao import DadosInvalidos
from app.canais import CanalDeOutraLoja, cadastrar_canal, desativar_canal_da_loja, reativar_canal_da_loja
from app.estado_loja import (TIPOS_DE_CANAL, NumeroInvalido, SoOperador, cadastrar_numero_de_teste,
                             desativar_numero_de_teste)

router = APIRouter(tags=["Equipe e canais"])
PAPEIS_DA_EQUIPE = usuarios.PAPEIS


class Pessoa(EntradaEstrita):
    nome: str = ""
    papel: str = "vendedor"
    telegram: str = ""
    whatsapp: str = ""
    email: str = ""          # Correções 1 (B2): e-mail de acesso ao painel da loja (vazio = não mexe)


class PessoaEditada(Pessoa):
    versao: dict


class Ativo(EntradaEstrita):
    ativo: bool


class CanalNovo(EntradaEstrita):
    tipo: str = ""
    identificador: str = ""
    nome_chave: str = ""


class Token(EntradaEstrita):
    token: str = ""


class NumeroDeTeste(EntradaEstrita):
    canal: str = ""
    numero: str = ""
    nome: str = ""


class NomeOpcional(EntradaEstrita):
    nome: str = ""


def _equipe(loja) -> dict:
    pessoas = equipe_canais.equipe_da_loja(loja.id)
    return {
        "pessoas": [{k: p[k] for k in ("id", "nome", "papel", "rotulo_papel", "telegram", "whatsapp", "ativo",
                                        "recebe_avisos", "versao", "email")} | {"whatsapp_texto": p["whatsapp_tela"]}
                    for p in pessoas],
        "resumo": equipe_canais.resumo_da_equipe(loja.id),
        "papeis": [{"valor": p, "rotulo": usuarios.rotulo_papel(p)} for p in PAPEIS_DA_EQUIPE],
        "ultima_alteracao": equipe_canais.ultima_alteracao(loja.id, "Equipe"),
    }


def _pessoa_da_loja(loja, pessoa_id: int) -> dict:
    achada = next((p for p in equipe_canais.equipe_da_loja(loja.id) if p["id"] == pessoa_id), None)
    if achada is None:
        raise ErroApi("nao_encontrado", mensagem="Pessoa não encontrada nesta loja.")
    return achada


def _erro_de_usuario(erro: usuarios.UsuarioInvalido) -> ErroApi:
    erros = getattr(erro, "erros", None) or [str(erro)]
    return ErroApi("recusado", mensagem=" ".join(str(e) for e in erros))


@router.get("/lojas/{loja_id}/equipe")
def equipe(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _equipe(loja_do_endereco(loja_id))


@router.post("/lojas/{loja_id}/equipe", status_code=201)
def cadastrar_pessoa(loja_id: int, entrada: Pessoa, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            equipe_canais.cadastrar_pessoa(loja.id, entrada.nome, entrada.papel, entrada.telegram, entrada.whatsapp,
                                           entrada.email)
        except usuarios.UsuarioInvalido as erro:
            raise _erro_de_usuario(erro) from None
        except DadosInvalidos as erro:
            raise ErroApi("recusado", mensagem=str(erro), campos={"email": str(erro)}) from None
    return {**_equipe(loja), "mensagem": "Pessoa cadastrada."}


@router.put("/lojas/{loja_id}/equipe/{pessoa_id}")
def editar_pessoa(loja_id: int, pessoa_id: int, entrada: PessoaEditada, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _pessoa_da_loja(loja, pessoa_id)
    with ator(sessao):
        try:
            equipe_canais.editar_pessoa(loja.id, pessoa_id, entrada.nome, entrada.papel, entrada.telegram,
                                        entrada.whatsapp, entrada.email, esperado=entrada.versao)
        except usuarios.PessoaMudou as erro:
            raise ErroApi("conflito", mensagem=str(erro)) from None
        except usuarios.UsuarioInvalido as erro:
            raise _erro_de_usuario(erro) from None
        except DadosInvalidos as erro:
            raise ErroApi("recusado", mensagem=str(erro), campos={"email": str(erro)}) from None
    return {**_equipe(loja), "mensagem": "Cadastro salvo."}


@router.put("/lojas/{loja_id}/equipe/{pessoa_id}/ativo")
def ativar_pessoa(loja_id: int, pessoa_id: int, entrada: Ativo, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _pessoa_da_loja(loja, pessoa_id)
    with ator(sessao):
        usuarios.definir_ativo(pessoa_id, loja.id, entrada.ativo)
    return {**_equipe(loja), "mensagem": "Pessoa reativada." if entrada.ativo else "Pessoa desativada."}


@router.post("/lojas/{loja_id}/equipe/{pessoa_id}/link-senha")
def link_de_senha(loja_id: int, pessoa_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _pessoa_da_loja(loja, pessoa_id)
    with ator(sessao):
        try:
            return equipe_canais.link_de_senha(loja.id, pessoa_id)                     # Correções 1 (B2)
        except (links_senha.SemAcesso, SoOperador) as erro:
            raise recusado(erro) from None


@router.post("/lojas/{loja_id}/equipe/{pessoa_id}/telegram")
def telegram_da_pessoa(loja_id: int, pessoa_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _pessoa_da_loja(loja, pessoa_id)
    with ator(sessao):
        try:
            link, _ = codigos_telegram.link_para(loja.id, "usuario", usuario_id=pessoa_id)
        except ValueError as erro:
            raise recusado(erro) from None
    return {"link": link, "texto": "Mande este link para a pessoa. Quando ela abrir e tocar em Começar, o "
                                   "número do Telegram dela entra no cadastro sozinho."}


def _canais(loja) -> dict:
    saida = []
    for c in equipe_canais.canais_da_loja(loja.id):
        ouvindo, texto = servico_bots.bot_ouvindo(loja.id, c["id"]) if c["tipo"] == "telegram" else (None, "")
        saida.append({k: c[k] for k in ("id", "tipo", "nome", "ativo", "situacao", "chave_texto", "ultima_mensagem")}
                     | {"ouvindo": ouvindo, "ouvindo_texto": texto})
    return {"canais": saida,
            "tipos": [{"valor": t, "rotulo": nome_do_canal(t)} for t in TIPOS_DE_CANAL],
            "numeros_de_teste": equipe_canais.numeros_de_teste_da_loja(loja.id)}


def _canal_da_loja(loja, canal_id: int) -> dict:
    achado = next((c for c in equipe_canais.canais_da_loja(loja.id) if c["id"] == canal_id), None)
    if achado is None:
        raise ErroApi("nao_encontrado", mensagem="Canal não encontrado nesta loja.")
    return achado


@router.get("/lojas/{loja_id}/canais")
def canais(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _canais(loja_do_endereco(loja_id))


@router.post("/lojas/{loja_id}/canais", status_code=201)
def ligar_canal(loja_id: int, entrada: CanalNovo, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    erros = equipe_canais.validar_canal_novo(entrada.tipo, entrada.identificador, entrada.nome_chave)
    if erros:
        raise ErroApi("recusado", mensagem=" ".join(erros))
    with ator(sessao):
        try:
            cadastrar_canal(loja.id, entrada.tipo, entrada.identificador.strip(), entrada.nome_chave.strip(),
                            permitir_mover=False)
        except (CanalDeOutraLoja, ValueError) as erro:
            raise recusado(erro) from None
    return {**_canais(loja), "mensagem": "Canal ligado. Agora cole a chave (token) dele."}


@router.put("/lojas/{loja_id}/canais/{canal_id}/token")
def colar_token(loja_id: int, canal_id: int, entrada: Token, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _canal_da_loja(loja, canal_id)
    with ator(sessao):
        try:
            texto = equipe_canais.guardar_token_do_canal(loja.id, canal_id, entrada.token)
        except equipe_canais.TokenRecusado as erro:
            raise recusado(erro) from None
    return {**_canais(loja), "mensagem": texto}


@router.post("/lojas/{loja_id}/canais/{canal_id}/testar")
def testar(loja_id: int, canal_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _canal_da_loja(loja, canal_id)
    ok, texto = equipe_canais.testar_conexao(loja.id, canal_id)
    return {"ok": ok, "texto": texto}


@router.put("/lojas/{loja_id}/canais/{canal_id}/ativo")
def ativar_canal(loja_id: int, canal_id: int, entrada: Ativo, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _canal_da_loja(loja, canal_id)
    with ator(sessao):
        try:
            if entrada.ativo:
                reativar_canal_da_loja(loja.id, canal_id)
            else:
                desativar_canal_da_loja(loja.id, canal_id)
        except (CanalDeOutraLoja, ValueError) as erro:
            raise recusado(erro) from None
    return {**_canais(loja), "mensagem": "Canal reativado." if entrada.ativo else "Canal desativado."}


@router.post("/lojas/{loja_id}/numeros-de-teste", status_code=201)
def novo_numero_de_teste(loja_id: int, entrada: NumeroDeTeste, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            cadastrar_numero_de_teste(loja.id, entrada.canal, entrada.numero, entrada.nome)
        except (NumeroInvalido, SoOperador) as erro:
            raise recusado(erro) from None
    return {**_canais(loja), "mensagem": "Número de teste cadastrado."}


@router.delete("/lojas/{loja_id}/numeros-de-teste/{numero_id}")
def desativar_numero(loja_id: int, numero_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    if numero_id not in {n["id"] for n in equipe_canais.numeros_de_teste_da_loja(loja.id)}:
        raise ErroApi("nao_encontrado", mensagem="Número de teste não encontrado nesta loja.")
    with ator(sessao):
        try:
            desativar_numero_de_teste(loja.id, numero_id)
        except SoOperador as erro:
            raise recusado(erro) from None
    return {**_canais(loja), "mensagem": "Número de teste desativado."}


class Ligado(EntradaEstrita):
    ligado: bool


@router.put("/lojas/{loja_id}/numeros-de-teste/{numero_id}/tratar-como-cliente")
def tratar_como_cliente(loja_id: int, numero_id: int, entrada: Ligado, sessao: dict = Depends(exigir_csrf)):
    """Correções 1 (A5): número de teste que é de alguém da equipe pode ser tratado como cliente por 24 h."""
    from app import tratar_como_cliente as tc
    loja = loja_do_endereco(loja_id)
    if numero_id not in {n["id"] for n in equipe_canais.numeros_de_teste_da_loja(loja.id)}:
        raise ErroApi("nao_encontrado", mensagem="Número de teste não encontrado nesta loja.")
    with ator(sessao):
        try:
            if entrada.ligado:
                tc.ligar(loja.id, numero_id)
                mensagem = ("Pronto: por 24 h esta pessoa conversa com o assistente como cliente. Os avisos da "
                            "equipe continuam chegando para ela.")
            else:
                tc.desligar(loja.id, numero_id)
                mensagem = "Pronto: esta pessoa volta a ser tratada como equipe."
        except (tc.NaoPode, SoOperador) as erro:
            raise recusado(erro) from None
    return {**_canais(loja), "mensagem": mensagem}


@router.post("/lojas/{loja_id}/numeros-de-teste/telegram")
def telegram_de_teste(loja_id: int, entrada: NomeOpcional, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            link, _ = codigos_telegram.link_para(loja.id, "numero_teste", nome=entrada.nome.strip())
        except ValueError as erro:
            raise recusado(erro) from None
    return {"link": link, "texto": "Mande este link para quem vai testar. Quando a pessoa abrir e tocar em "
                                   "Começar, o número dela vira número de teste desta loja."}
