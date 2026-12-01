"""O vendedor responde  pelo painel, pelo MESMO número/bot da loja (Bloco 7A; revisão da Etapa 1).

Por que pelo painel: um número ligado à API da Meta não funciona ao mesmo
tempo no aplicativo comum do WhatsApp. Saindo daqui, o cliente continua na
mesma conversa e não percebe troca nenhuma.

Regras:
  - só responde quem ASSUMIU a conversa (assim o assistente fica em silêncio);
  - a mensagem é gravada como direcao='vendedor' (autor = nome);
  - o envio usa as credenciais DESTA loja (app/credenciais.py). Sem
    credencial, o envio é recusado: nada sai pelo número de outra loja.
  - simulador (Maratona Painel 2, Q2): só na loja de demonstração a resposta é aceita, e
    apenas GRAVADA no histórico (o simulador app.py mostra). Nunca sai para canal nenhum.
    Em qualquer outra loja, o simulador continua recusado.
"""
import asyncio
import logging

from app.credenciais import SemCredencial, credencial_whatsapp, token_telegram
from app.handoff import assumir_handoff, estado_do_handoff, quem_assumiu
from app.mensagens import salvar_mensagem
from app.permissoes import exigir_pode_agir

CANAIS_COM_ENVIO = ("whatsapp", "telegram")
CANAL_SIMULADOR = "simulador"
# Maratona Fotos, F2: frases da tela em linguagem de loja (o detalhe técnico vai só para o log).
SIMULADOR_RECUSADO = "Esta conversa é de teste e não recebe resposta pelo painel."
_log = logging.getLogger("leo.envio_painel")
LIMITE_CARACTERES = 4000


class EnvioRecusado(Exception):
    """O motivo vem pronto para mostrar na tela."""


async def _despachar(loja_id: int, canal: str, lead_id: str, texto: str) -> bool:
    if canal == "whatsapp":
        try:
            credencial_whatsapp(loja_id)
        except SemCredencial as erro:
            _log.warning(f"[Painel][loja {loja_id}] WhatsApp sem credencial: {erro}")
            raise EnvioRecusado("O WhatsApp da loja ainda não está ligado ao painel. Fale com quem cuida do Léo para a sua loja.")
        from app.api.enviar_whatsapp import enviar_texto_whatsapp
        return await enviar_texto_whatsapp(lead_id, texto, loja_id=loja_id)
    if canal == "telegram":
        try:
            token = token_telegram(loja_id)
        except SemCredencial as erro:
            _log.warning(f"[Painel][loja {loja_id}] Telegram sem credencial: {erro}")
            raise EnvioRecusado("O Telegram da loja ainda não está ligado ao painel. Fale com quem cuida do Léo para a sua loja.")
        from telegram import Bot
        async with Bot(token) as bot:
            await bot.send_message(chat_id=lead_id, text=texto)
        return True
    raise EnvioRecusado("Não dá para responder esta conversa pelo painel.")


def enviar_pelo_painel(loja_id: int, canal: str, lead_id: str, texto: str, vendedor: str) -> None:
    exigir_pode_agir(loja_id)        # S5: loja No ar, operador só vê
    texto = (texto or "").strip()
    if not texto:
        raise EnvioRecusado("Mensagem vazia.")
    if len(texto) > LIMITE_CARACTERES:
        raise EnvioRecusado(f"Mensagem longa demais (máximo {LIMITE_CARACTERES} caracteres).")
    simulado = False
    if canal not in CANAIS_COM_ENVIO:
        from app.demo import e_demo          # aqui dentro: evita import circular
        if canal == CANAL_SIMULADOR and e_demo(loja_id):
            simulado = True                  # Q2: na demo, só grava (o simulador mostra)
        else:
            raise EnvioRecusado(SIMULADOR_RECUSADO)
    estado = estado_do_handoff(lead_id, loja_id)
    # M7 V3: chamado esperando vendedor: a primeira resposta pelo painel assume a conversa sozinha, com o
    # nome de quem respondeu ("em atendimento"). Ninguém precisa clicar em "Assumir".
    em_atendimento = estado == "aguardando_humano"
    if estado != "humano_assumiu" and not em_atendimento:
        raise EnvioRecusado("Assuma a conversa antes de responder. Assim o assistente fica "
                            "em silêncio e vocês não falam ao mesmo tempo.")
    dono = quem_assumiu(lead_id, loja_id)
    if dono and dono != vendedor:
        raise EnvioRecusado(f"Esta conversa está com {dono}.")
    if em_atendimento:
        assumir_handoff(lead_id, vendedor, loja_id)
        dono = quem_assumiu(lead_id, loja_id)
        if dono != vendedor:                       # outra pessoa assumiu no mesmo instante
            raise EnvioRecusado(f"Esta conversa está com {dono or 'outra pessoa'}.")
    if simulado:
        salvar_mensagem(lead_id, "vendedor", texto, canal=canal, loja_id=loja_id, autor=vendedor)
        return
    try:
        ok = asyncio.run(_despachar(loja_id, canal, lead_id, texto))
    except EnvioRecusado:
        raise
    except Exception as erro:
        _log.warning(f"[Painel][loja {loja_id}] envio falhou: {type(erro).__name__}: {erro}")
        raise EnvioRecusado("Não consegui enviar a mensagem agora. Tente de novo em alguns minutos.") from erro
    if not ok:
        raise EnvioRecusado("A mensagem não foi entregue. Tente de novo em alguns minutos.")
    salvar_mensagem(lead_id, "vendedor", texto, canal=canal, loja_id=loja_id, autor=vendedor)
