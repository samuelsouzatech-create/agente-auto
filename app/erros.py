"""
Captura de erros (Maratona 8, OC2, V2 do raio-x): os erros de qualquer peça vão para um serviço de
erros compatível com o Sentry, DESLIGADO sem a variável LEO_ERROS_DSN.

O que vai no evento (e SÓ isso):
- o TIPO do erro (ex.: "KeyError") e a peça (webhook, relogio, api-painel...);
- o rastro: arquivo (caminho dentro do projeto), função e linha de cada passo.
O que NUNCA vai: a mensagem do erro (pode ter texto de cliente, telefone, token ou senha), as variáveis,
a linha de código, cabeçalhos, corpo de pedido, nome da máquina. Assim, nada de cliente sai do servidor.
Teste: tests/test_oc2_backup_erros_monitor.py confere o evento serializado.

Agrupamento: a "impressão digital" do evento é o tipo do erro + o passo mais fundo do NOSSO código
(arquivo e função); o mesmo erro repetido cai no mesmo grupo do serviço. Além disso, o mesmo erro só é
mandado uma vez a cada REPETIR_S (um laço que erra a cada 30 s não vira mil eventos).

O vigia continua avisando no Telegram (app/vigia.py); isto é a lista de erros com rastro para consertar.

Ligar: LEO_ERROS_DSN=https://<chave>@<servidor>/<projeto> (o "DSN" que o Sentry mostra ao criar o projeto).
Opcional: LEO_ERROS_AMBIENTE (padrão "producao").
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

REPETIR_S = 60
TEMPO_LIMITE_S = 5
_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_estado = {"peca": "", "instalado": False, "ultimos": {}}
_trava = threading.Lock()


# ------------------------------------------------------------ configuração

def dsn() -> str:
    return (os.environ.get("LEO_ERROS_DSN") or "").strip()


def ligado() -> bool:
    return bool(dsn())


def _partes_do_dsn(texto: str) -> dict | None:
    """https://chave@servidor/projeto -> endereço de envio e chave. None se o DSN não serve."""
    try:
        p = urlsplit(texto)
    except ValueError:
        return None
    projeto = p.path.strip("/").split("/")[-1] if p.path else ""
    if p.scheme not in ("https", "http") or not p.username or not p.hostname or not projeto:
        return None
    porta = f":{p.port}" if p.port else ""
    prefixo = "/".join(p.path.strip("/").split("/")[:-1])
    base = f"{p.scheme}://{p.hostname}{porta}" + (f"/{prefixo}" if prefixo else "")
    return {"endereco": f"{base}/api/{projeto}/envelope/", "chave": p.username}


# ------------------------------------------------------------ o evento (sem dado de cliente)

def _arquivo_relativo(caminho: str) -> str:
    caminho = os.path.abspath(caminho or "")
    if caminho.startswith(_RAIZ + os.sep):
        return os.path.relpath(caminho, _RAIZ).replace(os.sep, "/")
    partes = caminho.replace("\\", "/").split("/")
    if "site-packages" in partes:                      # biblioteca: só o caminho dentro dela
        return "/".join(partes[partes.index("site-packages") + 1:])
    return partes[-1]


def _do_projeto(arquivo: str) -> bool:
    return arquivo.split("/")[0] in ("app", "tools", "segmentos", "banco.py", "paginas", "scripts")


def _passos(tb) -> list[dict]:
    passos = []
    for quadro in traceback.extract_tb(tb):
        arquivo = _arquivo_relativo(quadro.filename)
        passos.append({"filename": arquivo, "function": quadro.name, "lineno": quadro.lineno,
                       "in_app": _do_projeto(arquivo)})
    return passos


def impressao_digital(tipo: str, passos: list[dict]) -> list[str]:
    nossos = [p for p in passos if p["in_app"]] or passos
    fundo = nossos[-1] if nossos else {"filename": "?", "function": "?"}
    return [tipo, f"{fundo['filename']}:{fundo['function']}"]


def montar_evento(tipo_erro, erro, tb, *, peca: str = "", onde: str = "") -> dict:
    """O evento do serviço de erros. Só tipo, peça, onde e o rastro (arquivo, função, linha)."""
    tipo = getattr(tipo_erro, "__name__", None) or type(erro).__name__
    passos = _passos(tb)
    evento = {
        "event_id": uuid.uuid4().hex,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "platform": "python",
        "level": "error",
        "logger": "leo",
        "environment": (os.environ.get("LEO_ERROS_AMBIENTE") or "producao").strip()[:40],
        "tags": {"peca": (peca or _estado["peca"] or "desconhecida")[:40]},
        "fingerprint": impressao_digital(tipo, passos),
        "exception": {"values": [{"type": tipo, "value": "",
                                  "stacktrace": {"frames": passos}}]},
    }
    if onde:
        evento["tags"]["onde"] = str(onde)[:60]
    return evento


# ------------------------------------------------------------ envio

def _envelope(evento: dict, chave_dsn: str) -> bytes:
    cabecalho = json.dumps({"event_id": evento["event_id"], "sent_at": evento["timestamp"]})
    corpo = json.dumps(evento, ensure_ascii=False)
    item = json.dumps({"type": "event", "content_type": "application/json",
                       "length": len(corpo.encode("utf-8"))})
    return f"{cabecalho}\n{item}\n{corpo}\n".encode("utf-8")


def enviar(evento: dict, *, transporte=None) -> bool:
    """Manda UM evento. Nunca levanta exceção (o serviço de erros fora do ar não derruba nada)."""
    partes = _partes_do_dsn(dsn())
    if partes is None:
        return False
    try:
        import httpx
        cabecalhos = {"content-type": "application/x-sentry-envelope",
                      "x-sentry-auth": f"Sentry sentry_version=7, sentry_key={partes['chave']}, "
                                       "sentry_client=leo/1.0"}
        with httpx.Client(transport=transporte, timeout=TEMPO_LIMITE_S) as cliente:
            r = cliente.post(partes["endereco"], content=_envelope(evento, partes["chave"]), headers=cabecalhos)
        return 200 <= r.status_code < 300
    except Exception:
        return False


def _ja_mandou(digital: list[str], agora: float) -> bool:
    chave = "|".join(digital)
    with _trava:
        ultimos = _estado["ultimos"]
        if len(ultimos) > 500:
            ultimos.clear()
        anterior = ultimos.get(chave)
        if anterior is not None and agora - anterior < REPETIR_S:
            return True
        ultimos[chave] = agora
    return False


def capturar(erro: BaseException | None = None, *, onde: str = "", transporte=None,
             em_segundo_plano: bool = True) -> dict | None:
    """Manda o erro (o atual, dentro de um except, se 'erro' for None). Desligado: não faz nada.
    Devolve o evento (para os testes) ou None se nada foi mandado."""
    if not ligado():
        return None
    if erro is None:
        tipo, erro, tb = sys.exc_info()
        if erro is None:
            return None
    else:
        tipo, tb = type(erro), erro.__traceback__
    if isinstance(erro, (KeyboardInterrupt, SystemExit)):
        return None
    evento = montar_evento(tipo, erro, tb, onde=onde)
    if _ja_mandou(evento["fingerprint"], time.monotonic()):
        return None
    if em_segundo_plano:
        threading.Thread(target=enviar, args=(evento,), kwargs={"transporte": transporte},
                         daemon=True, name="leo-erros").start()
    else:
        enviar(evento, transporte=transporte)
    return evento


class _GanchoDoRegistro(logging.Handler):
    """log.exception(...) / log.error(..., exc_info=True) em qualquer parte do 'leo' vira evento."""

    def __init__(self):
        super().__init__(level=logging.ERROR)

    def emit(self, registro):
        if registro.exc_info and registro.exc_info[1] is not None:
            try:
                capturar(registro.exc_info[1], onde=registro.name)
            except Exception:
                pass


def instalar(peca: str) -> bool:
    """Liga a captura nesta peça (uma vez por processo): erros não tratados, erros em linhas
    separadas e o registro técnico. Sem LEO_ERROS_DSN: só anota a peça e não faz nada."""
    _estado["peca"] = peca
    if _estado["instalado"] or not ligado():
        return False
    _estado["instalado"] = True
    anterior = sys.excepthook

    def _ao_quebrar(tipo, erro, tb):
        try:
            capturar(erro, onde="nao_tratado", em_segundo_plano=False)
        finally:
            anterior(tipo, erro, tb)
    sys.excepthook = _ao_quebrar

    anterior_linha = threading.excepthook

    def _ao_quebrar_linha(argumentos):
        try:
            if argumentos.exc_value is not None:
                capturar(argumentos.exc_value, onde="linha")
        finally:
            anterior_linha(argumentos)
    threading.excepthook = _ao_quebrar_linha
    logging.getLogger("leo").addHandler(_GanchoDoRegistro())
    return True
