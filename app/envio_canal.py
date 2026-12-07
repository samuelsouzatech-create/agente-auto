"""
Envio do resultado de um turno pelo canal da loja, FORA do webhook (Maratona 8, OC1).

Quem usa: o relógio, quando o Léo responde o básico no "vendedor sumido" (app/vendedor_sumido.py).
Antes, o relógio mandava só o texto (EnviadorReal().texto) e ignorava as fotos que o Léo escolheu.
Agora é o MESMO caminho do turno (app/envio_fotos.enviar_fotos_e_texto): fotos primeiro, depois o
texto; se alguma foto falhar, o texto perde as frases sobre foto, ganha a frase fixa e o chamado abre.

Como cada canal manda UMA foto do depósito:
- WhatsApp e Instagram: só pelo endereço https público (só a tomada nuvem tem); sem ele, falha honesta;
- Telegram: os bytes do depósito (funciona com a tomada local).
"""
from __future__ import annotations

from typing import Awaitable, Callable

from app.chaves import exigir_loja


async def foto_pelo_canal(loja_id: int, canal: str, lead_id: str, ref: str) -> bool:
    """Manda UMA foto do depósito desta loja pelo canal. Nunca levanta exceção (falha = False)."""
    from app import fotos
    try:
        if canal == "whatsapp":
            from app.api.enviar_whatsapp import enviar_foto_whatsapp
            url = fotos.endereco_publico(loja_id, ref)
            if not url:
                return False
            return bool(await enviar_foto_whatsapp(lead_id, url, loja_id=loja_id))
        if canal == "instagram":
            from app.channels.instagram import CanalInstagram
            return bool(await CanalInstagram(loja_id).enviar_foto(lead_id, loja_id, ref))
        if canal == "telegram":
            from telegram import Bot
            from app.channels.telegram import CanalTelegram
            from app.credenciais import token_telegram
            async with Bot(token_telegram(loja_id)) as bot:
                return bool(await CanalTelegram(bot).enviar_foto(lead_id, loja_id, ref))
    except Exception as erro:
        print(f"[Envio][loja {loja_id}] A foto não saiu ({type(erro).__name__}).")
    return False


async def enviar_resultado_pelo_canal(loja_id: int, canal: str, lead_id: str, resultado, *,
                                      enviador=None,
                                      enviar_foto: Callable[[str], Awaitable[bool]] | None = None) -> bool:
    """Fotos primeiro, depois o texto (com a guarda da foto falhada). True = o texto saiu.
    'enviador' (com .texto(loja, canal, lead, texto) -> ResultadoEnvio) e 'enviar_foto' são trocados
    nos testes; o padrão é o envio de verdade pelo número/bot/conta DESTA loja."""
    loja_id = exigir_loja(loja_id)
    if getattr(resultado, "silenciado", False):
        return False
    if enviador is None:
        from app.jobs.remarketing import EnviadorReal
        enviador = EnviadorReal()
    if enviar_foto is None:
        async def enviar_foto(ref: str) -> bool:
            return await foto_pelo_canal(loja_id, canal, lead_id, ref)
    saiu = {"ok": False}

    async def _texto(texto: str) -> None:
        envio = await enviador.texto(loja_id, canal, lead_id, texto)
        saiu["ok"] = bool(envio.ok)
        if not envio.ok:
            print(f"[Envio][loja {loja_id}] A resposta não saiu: {envio.detalhe}")

    from app.envio_fotos import enviar_fotos_e_texto
    await enviar_fotos_e_texto(loja_id=loja_id, lead_id=lead_id, texto=resultado.texto,
                               refs=list(getattr(resultado, "midias", None) or []),
                               enviar_foto=enviar_foto, enviar_texto=_texto)
    return saiu["ok"]
