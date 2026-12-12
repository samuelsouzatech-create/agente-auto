"""
Serviço único de bots do Telegram (Maratona 7, IM, item 3).

Antes: um processo por bot (python -m app.api.telegram_bot TELEGRAM_TOKEN_LOJAx) e o Docker só ligava o
bot do TELEGRAM_TOKEN padrão. Agora UM serviço liga TODOS os bots dos canais Telegram ATIVOS, de todas as
lojas ativas, com o token do cofre (ou da reserva do .env, como hoje: app/credenciais.py):
  - a cada INTERVALO_S (60 s) confere a lista: loja ou canal novo entra sozinho (sem reiniciar à mão);
    canal desativado ou token trocado sai/religa;
  - marca em bots_ouvindo (migração 29) cada bot que está ouvindo; a tela Canais mostra "ouvindo" quando o
    sinal tem menos de SINAL_VALE;
  - se o TELEGRAM_AVISOS_TOKEN existe, liga também o bot de AVISOS, só para receber os códigos do
    "Descobrir meu número" (app/codigos_telegram.py).
O atendimento em si é o mesmo de sempre (app/api/telegram_bot.ao_receber -> executar_turno).

Rodar: python -m app.servico_bots   (no Docker: serviço "bots", perfil "telegram").
Os testes usam bots falsos (fabrica=...): nada sai do computador.
"""
from __future__ import annotations

import asyncio
import hashlib
from datetime import timedelta

from banco import conectar
from app.log import logger as _logger
from app.relogio import agora_utc, do_banco, para_banco

_log = _logger("servico_bots")
INTERVALO_S = 60
SINAL_VALE = timedelta(minutes=3)


def _impressao(token: str) -> str:
    """Para saber se o token mudou sem guardar o token (nem em memória de comparação)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def bots_para_ligar() -> tuple[list[dict], dict]:
    """([{canal_id, loja_id, bot_id, token}], {canal_id: erro}) dos canais Telegram ativos de lojas ativas."""
    from app.credenciais import SemCredencial, _token_telegram_do_canal
    from app.lojas_admin import listar_lojas
    from app.canais import listar_canais
    ativas = {l["id"] for l in listar_lojas() if l["ativo"]}
    saida, erros = [], {}
    for c in listar_canais(None):
        if c["tipo"] != "telegram" or not c["ativo"] or c["loja_id"] not in ativas:
            continue
        try:
            token = _token_telegram_do_canal(c)
        except SemCredencial as erro:
            erros[c["id"]] = (c["loja_id"], c["id_externo"], "sem a chave do bot")
            _log.warning(f"[Bots] canal {c['id']} da loja {c['loja_id']}: {type(erro).__name__}")
            continue
        saida.append({"canal_id": c["id"], "loja_id": c["loja_id"], "bot_id": c["id_externo"], "token": token})
    return saida, erros


def _marcar(ligados: dict, erros: dict, agora) -> None:
    """Sinal de vida de cada bot ouvindo; erro de quem não ligou; some quem saiu."""
    conexao = conectar()
    try:
        conexao.execute("DELETE FROM bots_ouvindo WHERE canal_id NOT IN (SELECT id FROM canais WHERE ativo = 1 "
                        "AND tipo = 'telegram')")
        for canal_id, info in ligados.items():
            conexao.execute(
                "INSERT INTO bots_ouvindo (canal_id, loja_id, bot_id, ouvindo_em, erro) VALUES (?, ?, ?, ?, NULL) "
                "ON CONFLICT (canal_id) DO UPDATE SET loja_id = EXCLUDED.loja_id, bot_id = EXCLUDED.bot_id, "
                "ouvindo_em = EXCLUDED.ouvindo_em, erro = NULL",
                (canal_id, info["loja_id"], info["bot_id"], para_banco(agora)))
        for canal_id, (loja_id, bot_id, erro) in erros.items():
            conexao.execute(
                "INSERT INTO bots_ouvindo (canal_id, loja_id, bot_id, ouvindo_em, erro) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (canal_id) DO UPDATE SET erro = EXCLUDED.erro",
                (canal_id, loja_id, bot_id, "1970-01-01 00:00:00", erro))
        conexao.commit()
    finally:
        conexao.close()


class Gerente:
    """Liga, religa e desliga os bots. fabrica(token, loja_id, bot_id) -> objeto com iniciar()/parar() async."""

    def __init__(self, fabrica, fabrica_avisos=None, token_avisos: str = ""):
        self.fabrica, self.fabrica_avisos, self.token_avisos = fabrica, fabrica_avisos, token_avisos
        self.ligados: dict[int, dict] = {}
        self.avisos = None

    async def sincronizar(self, agora=None) -> dict:
        agora = agora or agora_utc()
        desejados, erros = bots_para_ligar()
        por_canal = {b["canal_id"]: b for b in desejados}
        parados = novos = 0
        for canal_id in list(self.ligados):
            b = por_canal.get(canal_id)
            if b is None or _impressao(b["token"]) != self.ligados[canal_id]["impressao"]:
                await self._parar(canal_id)
                parados += 1
        for canal_id, b in por_canal.items():
            if canal_id in self.ligados:
                continue
            bot = self.fabrica(b["token"], b["loja_id"], b["bot_id"])
            try:
                await bot.iniciar()
            except Exception as erro:
                erros[canal_id] = (b["loja_id"], b["bot_id"], "o bot não ligou (confira o token)")
                _log.warning(f"[Bots] canal {canal_id}: não ligou ({type(erro).__name__})")
                continue
            self.ligados[canal_id] = {"bot": bot, "loja_id": b["loja_id"], "bot_id": b["bot_id"],
                                      "impressao": _impressao(b["token"])}
            novos += 1
            _log.info(f"[Bots] bot {b['bot_id']} ligado (loja {b['loja_id']}).")
        if self.token_avisos and self.fabrica_avisos and self.avisos is None:
            try:
                self.avisos = self.fabrica_avisos(self.token_avisos)
                await self.avisos.iniciar()
            except Exception as erro:
                self.avisos = None
                _log.warning(f"[Bots] bot de avisos não ligou ({type(erro).__name__})")
        _marcar(self.ligados, erros, agora)
        return {"ligados": len(self.ligados), "novos": novos, "parados": parados, "com_erro": len(erros)}

    async def _parar(self, canal_id: int) -> None:
        info = self.ligados.pop(canal_id)
        try:
            await info["bot"].parar()
        except Exception:
            _log.exception(f"[Bots] erro ao parar o bot do canal {canal_id}")

    async def parar_todos(self) -> None:
        for canal_id in list(self.ligados):
            await self._parar(canal_id)
        if self.avisos is not None:
            await self.avisos.parar()
            self.avisos = None


# ------------------------------------------------------------ o que a tela mostra
def bot_ouvindo(loja_id, canal_id: int, agora=None) -> tuple[bool, str]:
    """(ouvindo?, texto para a tela Canais)."""
    from app.chaves import exigir_loja
    loja_id = exigir_loja(loja_id)
    agora = agora or agora_utc()
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT ouvindo_em, erro FROM bots_ouvindo WHERE loja_id = ? AND canal_id = ?",
                                (loja_id, canal_id)).fetchone()
    finally:
        conexao.close()
    if linha is None:
        return False, "Bot parado: o serviço de bots ainda não ligou este canal."
    if linha["erro"]:
        return False, f"Bot parado: {linha['erro']}."
    if agora - do_banco(linha["ouvindo_em"]) > SINAL_VALE:
        return False, "Bot parado: o serviço de bots não dá sinal há alguns minutos."
    return True, "Bot ouvindo as mensagens."


# ------------------------------------------------------------ os bots de verdade (python-telegram-bot)
class BotDoTelegram:
    """Um bot de loja: o mesmo atendimento do app/api/telegram_bot.py, com a loja no bot_data."""

    def __init__(self, token: str, loja_id: int, bot_id: str):
        from telegram.ext import Application, MessageHandler, filters
        from app.api import telegram_bot
        self.app = Application.builder().token(token).concurrent_updates(True).build()
        self.app.bot_data.update({"loja_id": loja_id, "bot_id": bot_id})
        self.app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & ~filters.COMMAND, telegram_bot.ao_receber))

    async def iniciar(self) -> None:
        await self.app.initialize()
        await self.app.start()
        await self.app.updater.start_polling()

    async def parar(self) -> None:
        await self.app.updater.stop()
        await self.app.stop()
        await self.app.shutdown()


async def responder_codigo(texto: str, chat_id) -> str:
    """O bot de avisos recebeu uma mensagem: tenta usar o código (no modo sistema, fora do laço)."""
    from app.ator import como_sistema
    from app.codigos_telegram import responder_no_bot_de_avisos

    def _usar():
        with como_sistema("Serviço de bots", "webhook"):
            return responder_no_bot_de_avisos(texto, chat_id)
    return await asyncio.to_thread(_usar)


class BotDeAvisos(BotDoTelegram):
    """O bot de avisos só escuta os códigos do "Descobrir meu número" (Correções 1: texto que não é código, de
    alguém da equipe, recebe uma resposta humana dizendo que ali só chegam avisos)."""

    def __init__(self, token: str):
        from telegram.ext import Application, MessageHandler, filters
        self.app = Application.builder().token(token).build()

        async def ao_receber(update, context):
            if update.message and update.effective_chat:
                resposta = await responder_codigo(update.message.text or "", update.effective_chat.id)
                await update.message.reply_text(resposta)
        self.app.add_handler(MessageHandler(filters.TEXT, ao_receber))


async def rodar(intervalo: int = INTERVALO_S) -> None:
    from app import config
    gerente = Gerente(BotDoTelegram, BotDeAvisos, (config.TELEGRAM_AVISOS_TOKEN or "").strip())
    _log.info("[Bots] serviço de bots no ar (confere os canais a cada minuto).")
    try:
        while True:
            try:
                r = await gerente.sincronizar()
                if r["novos"] or r["parados"]:
                    _log.info(f"[Bots] {r}")
            except Exception:
                _log.exception("[Bots] erro na volta do serviço")
            await asyncio.sleep(intervalo)
    finally:
        await gerente.parar_todos()


if __name__ == "__main__":
    import banco as _banco                  # o serviço vê todas as lojas (modo sistema)
    _banco.declarar_sistema("app/servico_bots.py")
    from app import erros as _erros
    _erros.instalar("telegram")             # OC2: serviço de erros (desligado sem LEO_ERROS_DSN)
    asyncio.run(rodar())
