"""SE6, item 9 (decisão do Samuel e do analista, 10/12/2026): foto e áudio do WhatsApp só são baixados de
domínio oficial da Meta. A Meta devolve o endereço do arquivo e o download leva o token DA LOJA no cabeçalho:
endereço fora da lista = recusa (o token não sai), uma linha de aviso no log e o Léo diz que não conseguiu abrir.

A lista será conferida no bloco da Meta real (anotado no diário SE6). O endereço da API configurado
(WHATSAPP_API_URL, a Meta falsa da bateria de ponta a ponta) também vale: vem do .env, não do cliente.
"""
from urllib.parse import urlsplit

from app.config import whatsapp_api_url
from app.log import logger as _logger

_log = _logger("midia_meta")

# Domínios da Meta que servem mídia do WhatsApp (o arquivo vem de lookaside.fbsbx.com; a API é graph.facebook.com).
DOMINIOS_DA_META = ("fbsbx.com", "facebook.com", "fbcdn.net", "whatsapp.net", "whatsapp.com")


def _do_dominio(host: str, dominio: str) -> bool:
    return host == dominio or host.endswith("." + dominio)


def endereco_de_midia_ok(url) -> bool:
    """True se o endereço é https de domínio oficial da Meta (ou o endereço da API configurado)."""
    try:
        partes = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    host = (partes.hostname or "").lower().rstrip(".")
    if not host or partes.username or partes.password:
        return False
    api = urlsplit(whatsapp_api_url())
    if partes.scheme == api.scheme and host == (api.hostname or "").lower() and partes.port == api.port:
        return True                                    # a API configurada (Meta de verdade ou a falsa da E2E)
    if partes.scheme != "https" or partes.port not in (None, 443):
        return False
    return any(_do_dominio(host, d) for d in DOMINIOS_DA_META)


def conferir_endereco_de_midia(url, *, loja_id: int, tipo: str) -> bool:
    """Confere e, se recusar, deixa UMA linha de aviso no log (sem o endereço inteiro: só o domínio)."""
    if endereco_de_midia_ok(url):
        return True
    try:
        host = urlsplit(str(url or "")).hostname or "?"
    except ValueError:
        host = "?"
    _log.warning(f"[WhatsApp][loja {loja_id}] {tipo} recusado: endereço fora dos domínios da Meta ({host[:60]}).")
    return False
