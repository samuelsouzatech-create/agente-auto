"""
"Descobrir meu número" do Telegram (Maratona 7, IM, item 2; migração 29).

Antes: cada pessoa mandava "oi" para o bot de avisos e o operador rodava scripts/pegar_chat_id.py no
terminal. Agora a tela gera um LINK do bot de avisos com um código de uso único:
  - Equipe: o link é de uma pessoa (usuario_id). Quem abre o link e toca em "Começar" manda o código ao
    bot; o serviço de bots (app/servico_bots.py) grava o número do chat no "Telegram de aviso" dela.
  - Números de teste: o link é da loja (com o nome de quem vai testar); o número do chat vira número de
    teste do Telegram da loja. (O número do chat de uma pessoa é o mesmo para qualquer bot.)
O código vale VALIDADE (24 h) e uma vez só. No banco fica só o hash (SHA-256), como nos links de senha.
Gerar o código é coisa da TELA (operador); usar o código é do serviço de bots (modo sistema).
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta

from banco import conectar
from app.chaves import exigir_loja
from app.relogio import agora_utc, do_banco, para_banco

VALIDADE = timedelta(hours=24)
ALVOS = ("usuario", "numero_teste")
_CODIGO = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
PREFIXO = "num_"                       # o /start do Telegram aceita letras, números, _ e -

RESPOSTA_OK_USUARIO = "Pronto! Este Telegram vai receber os avisos de clientes da loja."
RESPOSTA_OK_TESTE = "Pronto! Este Telegram agora é um número de teste da loja."
RESPOSTA_INVALIDO = "Este código não vale mais. Peça um link novo para quem cuida do Léo da sua loja."
RESPOSTA_SO_AVISOS = ("{oi} Por aqui chegam só os avisos de clientes da loja. Para conversar comigo, "
                      "escreva para o atendimento da loja, no mesmo número que os clientes usam.")


class CodigoInvalido(ValueError):
    pass


def _hash(codigo: str) -> str:
    return hashlib.sha256(codigo.encode("utf-8")).hexdigest()


def gerar_codigo(loja_id, alvo: str, *, usuario_id: int | None = None, nome: str = "", agora=None) -> str:
    """Um código novo (o texto vai só no link; no banco fica o hash). Só o operador gera (a tela confere)."""
    loja_id = exigir_loja(loja_id)
    if alvo not in ALVOS:
        raise ValueError("Alvo inválido.")
    agora = agora or agora_utc()
    conexao = conectar()
    try:
        if alvo == "usuario":
            if not conexao.execute("SELECT 1 FROM usuarios WHERE id = ? AND loja_id = ?",
                                   (usuario_id, loja_id)).fetchone():
                raise ValueError("Esta pessoa não é desta loja.")
        codigo = PREFIXO + secrets.token_urlsafe(18).replace("-", "_")
        conexao.execute(
            "INSERT INTO codigos_telegram (loja_id, codigo_hash, alvo, usuario_id, nome, criado_em, expira_em) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (loja_id, _hash(codigo), alvo, usuario_id if alvo == "usuario" else None,
             " ".join(str(nome or "").split())[:80] or None, para_banco(agora), para_banco(agora + VALIDADE)))
        conexao.commit()
    finally:
        conexao.close()
    return codigo


def link_do_bot(nome_do_bot: str, codigo: str) -> str:
    """O link que a pessoa abre no celular (t.me/<bot>?start=<código>)."""
    nome = str(nome_do_bot or "").strip().lstrip("@")
    if not nome:
        raise ValueError("O bot de avisos não está configurado no servidor.")
    return f"https://t.me/{nome}?start={codigo}"


def usar_codigo(texto: str, chat_id, agora=None) -> str:
    """O bot de avisos recebeu "/start <código>" (ou só o código) do chat_id: grava e devolve a resposta.
    Roda no serviço de bots (modo sistema: vê todas as lojas). Código ruim: RESPOSTA_INVALIDO."""
    from app.estado_loja import normalizar_id_externo
    agora = agora or agora_utc()
    partes = str(texto or "").strip().split()
    codigo = partes[-1] if partes else ""
    chat = str(chat_id or "").strip()
    if not _CODIGO.match(codigo) or not re.fullmatch(r"-?\d{1,20}", chat):
        return RESPOSTA_INVALIDO
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT * FROM codigos_telegram WHERE codigo_hash = ?", (_hash(codigo),)).fetchone()
        if linha is None or linha["usado_em"] or do_banco(linha["expira_em"]) <= agora:
            return RESPOSTA_INVALIDO
        usado = conexao.execute(
            "UPDATE codigos_telegram SET usado_em = ?, chat_id = ? WHERE id = ? AND usado_em IS NULL",
            (para_banco(agora), chat, linha["id"]))
        if getattr(usado, "rowcount", 1) == 0:
            return RESPOSTA_INVALIDO
        if linha["alvo"] == "usuario":
            conexao.execute("UPDATE usuarios SET contato_telegram = ? WHERE id = ? AND loja_id = ?",
                            (chat, linha["usuario_id"], linha["loja_id"]))
            resposta = RESPOSTA_OK_USUARIO
        else:
            numero = normalizar_id_externo("telegram", chat)
            conexao.execute(
                "INSERT INTO numeros_de_teste (loja_id, tipo_de_canal, id_externo, nome, ativo) VALUES (?, 'telegram', ?, ?, 1) "
                "ON CONFLICT (loja_id, tipo_de_canal, id_externo) DO UPDATE SET nome = excluded.nome, ativo = 1",
                (linha["loja_id"], numero, linha["nome"]))
            resposta = RESPOSTA_OK_TESTE
        from app.registro import registrar
        registrar("numero_telegram_descoberto", linha["loja_id"], None,
                  {"alvo": linha["alvo"], "usuario_id": linha["usuario_id"]}, conexao=conexao,
                  alvo=f"codigo:{linha['id']}")
        conexao.commit()
    finally:
        conexao.close()
    return resposta


def responder_no_bot_de_avisos(texto: str, chat_id, agora=None) -> str:
    """Correções 1 (A1): o bot de avisos recebeu um texto. Parece código (ou "/start ..."): usa o código, como
    antes. Senão, e o chat é de alguém ATIVO da equipe de alguma loja: resposta humana dizendo que ali só chegam
    avisos (o assistente da equipe fica no atendimento da loja). Senão: a resposta de código inválido de sempre.
    Roda no serviço de bots (modo sistema). Não usa IA."""
    partes = str(texto or "").strip().split()
    chat = str(chat_id or "").strip()
    parece_codigo = bool(partes) and (partes[0].lower().startswith("/start") or bool(_CODIGO.match(partes[-1])))
    if parece_codigo or not re.fullmatch(r"-?\d{1,20}", chat):
        return usar_codigo(texto, chat_id, agora)
    conexao = conectar()
    try:
        linha = conexao.execute(
            "SELECT nome FROM usuarios WHERE contato_telegram = ? AND ativo = 1 "
            "AND papel IN ('dono','gestor','vendedor') ORDER BY id LIMIT 1", (chat,)).fetchone()
    finally:
        conexao.close()
    if linha is None:
        return RESPOSTA_INVALIDO
    nome = " ".join(str(linha["nome"] or "").split()).split(" ")[0]
    return RESPOSTA_SO_AVISOS.format(oi=f"Oi, {nome}!" if nome else "Oi!")


def situacao_do_codigo(loja_id, codigo: str) -> str:
    """'esperando', 'usado' ou 'vencido' (a tela mostra depois de gerar)."""
    loja_id = exigir_loja(loja_id)
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT usado_em, expira_em FROM codigos_telegram WHERE loja_id = ? "
                                "AND codigo_hash = ?", (loja_id, _hash(codigo))).fetchone()
    finally:
        conexao.close()
    if linha is None:
        return "vencido"
    if linha["usado_em"]:
        return "usado"
    return "vencido" if do_banco(linha["expira_em"]) <= agora_utc() else "esperando"


_NOME_DO_BOT: dict[str, str] = {}


def nome_do_bot_de_avisos() -> str:
    """O @nome do bot de avisos (para o link). Vem do .env (TELEGRAM_AVISOS_BOT_NOME) ou, se não tiver,
    é perguntado ao Telegram uma vez (getMe). "" se o bot de avisos não está configurado."""
    import os
    from app import config
    nome = (os.getenv("TELEGRAM_AVISOS_BOT_NOME") or "").strip().lstrip("@")
    if nome:
        return nome
    token = (config.TELEGRAM_AVISOS_TOKEN or "").strip()
    if not token:
        return ""
    chave = hashlib.sha256(token.encode("utf-8")).hexdigest()
    if chave not in _NOME_DO_BOT:
        import httpx
        try:
            dados = httpx.get(f"https://api.telegram.org/bot{token}/getMe", timeout=10).json()
            _NOME_DO_BOT[chave] = str((dados.get("result") or {}).get("username") or "")
        except Exception:
            return ""                         # o erro nunca leva a URL (ela tem o token)
    return _NOME_DO_BOT[chave]


def link_para(loja_id, alvo: str, *, usuario_id: int | None = None, nome: str = "") -> tuple[str, str]:
    """(link, código) para a tela. Erro em palavras simples se o bot de avisos não está configurado."""
    bot = nome_do_bot_de_avisos()
    if not bot:
        raise ValueError("O bot de avisos não está configurado no servidor. Fale com quem cuida do servidor.")
    codigo = gerar_codigo(loja_id, alvo, usuario_id=usuario_id, nome=nome)
    return link_do_bot(bot, codigo), codigo
