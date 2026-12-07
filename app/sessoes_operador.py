"""
Sessões do painel do OPERADOR em React (Maratona 9, OP1, decisão D4; tabela da migração 32).

- Só quem tem papel "operador" (sem loja) ganha sessão aqui. Lojista, vendedor e suporte: nunca.
- O token vai só no cookie (leo_operador). No banco fica só o hash (SHA-256).
- O código contra pedido forjado (CSRF) é calculado a partir do token (não precisa de coluna).
- Vale 12 h. Deixa de valer quando vence, quando a pessoa sai, quando é desativada ou deixa de ser operador.
  ler_sessao devolve None, sem dizer o motivo.
- Nada aqui imprime ou grava o token em log.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from banco import conectar
from app.relogio import agora_utc, para_banco

DURACAO = timedelta(hours=12)
PAPEL = "operador"
MIN_TOKEN = 20
MAX_TOKEN = 128

_SQL_LER = (
    "SELECT s.id, s.usuario_id, s.criado_em, s.expira_em, u.nome, u.email, u.papel, u.ativo, u.loja_id "
    "FROM sessoes_operador s JOIN usuarios u ON u.id = s.usuario_id "
    "WHERE s.token_hash = ? AND s.revogada_em IS NULL AND s.expira_em > ?")


class SessaoInvalida(ValueError):
    """Pedido de sessão para quem não é operador."""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def csrf_do_token(token: str) -> str:
    """Código contra pedido forjado: derivado do token, diferente do token."""
    return hmac.new(token.encode("utf-8"), b"leo-operador-csrf", hashlib.sha256).hexdigest()


def _token_valido(token) -> bool:
    return isinstance(token, str) and MIN_TOKEN <= len(token) <= MAX_TOKEN


def criar_sessao(usuario_id: int, *, origem: str | None = None, agora=None) -> dict:
    """Cria a sessão e devolve {token, csrf, expira_em}. O token só existe aqui e no cookie."""
    agora = agora or agora_utc()
    conexao = conectar()
    try:
        u = conexao.execute("SELECT papel, ativo, loja_id FROM usuarios WHERE id = ?",
                            (int(usuario_id),)).fetchone()
        if u is None or u["papel"] != PAPEL or not u["ativo"] or u["loja_id"] is not None:
            raise SessaoInvalida("Só o operador entra neste painel.")
        token = secrets.token_urlsafe(32)
        expira = agora + DURACAO
        conexao.execute(
            "INSERT INTO sessoes_operador (token_hash, usuario_id, criado_em, expira_em, origem) "
            "VALUES (?, ?, ?, ?, ?)",
            (_hash(token), int(usuario_id), para_banco(agora), para_banco(expira), (origem or "")[:64]))
        conexao.commit()
    finally:
        conexao.close()
    return {"token": token, "csrf": csrf_do_token(token), "expira_em": expira}


def ler_sessao(token, *, agora=None) -> dict | None:
    """A sessão em dia do operador ativo; senão None (sem dizer o motivo)."""
    if not _token_valido(token):
        return None
    agora = agora or agora_utc()
    conexao = conectar()
    try:
        s = conexao.execute(_SQL_LER, (_hash(token), para_banco(agora))).fetchone()
    finally:
        conexao.close()
    if s is None or s["papel"] != PAPEL or not s["ativo"] or s["loja_id"] is not None:
        return None
    return {"id": s["id"], "usuario_id": s["usuario_id"], "nome": s["nome"], "email": s["email"],
            "papel": PAPEL, "expira_em": s["expira_em"], "csrf": csrf_do_token(token)}


def revogar(token, *, agora=None) -> None:
    """Sair: a sessão deixa de valer na hora."""
    if not _token_valido(token):
        return
    conexao = conectar()
    try:
        conexao.execute("UPDATE sessoes_operador SET revogada_em = ? WHERE token_hash = ? "
                        "AND revogada_em IS NULL", (para_banco(agora or agora_utc()), _hash(token)))
        conexao.commit()
    finally:
        conexao.close()


def revogar_todas(usuario_id: int, *, agora=None) -> int:
    """Todas as sessões de um operador (troca de senha pelo script)."""
    conexao = conectar()
    try:
        cursor = conexao.execute("UPDATE sessoes_operador SET revogada_em = ? WHERE usuario_id = ? "
                                 "AND revogada_em IS NULL", (para_banco(agora or agora_utc()), int(usuario_id)))
        conexao.commit()
        return cursor.rowcount
    finally:
        conexao.close()


def csrf_confere(sessao: dict, enviado) -> bool:
    return isinstance(enviado, str) and hmac.compare_digest(sessao["csrf"], enviado)
