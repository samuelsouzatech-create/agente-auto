"""Bateria de ponta a ponta (Maratona 10, E2E). Só roda por `python scripts/e2e.py` (ambiente limpo e isolado).

Antes de qualquer import do Léo:
1. o .env NUNCA é lido (load_dotenv vira nada): só valem as variáveis falsas que o scripts/e2e.py põe;
2. a rede para fora do computador fica BLOQUEADA (só 127.0.0.1/localhost): nada sai para a Meta, o Telegram ou
   o Gemini de verdade, nem por engano.
Depois: banco próprio da bateria migrado (com o usuário do app leo_app: a tranca por loja vale como no Docker),
Redis próprio, as APIs REAIS (operador, painel do cliente, webhook do WhatsApp e do Instagram) ligadas em linhas
deste processo, atrás de "porteiros de teste" que servem as telas compiladas, a Meta falsa, o modelo falso e o
navegador (Chromium, Playwright).
"""
from __future__ import annotations

import ipaddress
import os
import socket
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if os.environ.get("LEO_E2E") != "1":
    pytest.exit("A bateria de ponta a ponta só roda pelo comando: python scripts/e2e.py", returncode=2)
sys.path.insert(0, str(RAIZ))

# 1) nada do .env -----------------------------------------------------------------------------------------
import dotenv  # noqa: E402
import dotenv.main  # noqa: E402


def _sem_dotenv(*a, **k):
    return False


dotenv.load_dotenv = _sem_dotenv
dotenv.main.load_dotenv = _sem_dotenv

# 2) rede só local ----------------------------------------------------------------------------------------
_LOCAIS = {"localhost", "127.0.0.1", "::1", None, ""}
_getaddrinfo_original = socket.getaddrinfo
REDE_PERMITIDA_EXTRA: set[str] = set()       # a parte JORNADA (IA real) libera só o endereço do Gemini


def _e_local(host) -> bool:
    if host in _LOCAIS:
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


class RedeBloqueada(OSError):
    pass


if os.environ.get("LEO_E2E_IA_REAL") == "1":                 # M10 JORNADA: só o Gemini
    REDE_PERMITIDA_EXTRA.add("generativelanguage.googleapis.com")


def _getaddrinfo(host, *a, **k):
    if not _e_local(host) and str(host) not in REDE_PERMITIDA_EXTRA:
        raise RedeBloqueada(f"[e2e] rede para fora bloqueada: {host}")
    resultado = _getaddrinfo_original(host, *a, **k)
    if not _e_local(host):                                    # libera só os endereços deste nome permitido
        REDE_PERMITIDA_EXTRA.update(str(r[4][0]) for r in resultado)
    return resultado


socket.getaddrinfo = _getaddrinfo
TENTATIVAS_BLOQUEADAS: list[str] = []
_connect_original = socket.socket.connect


def _connect(self, endereco):
    if isinstance(endereco, tuple) and not _e_local(endereco[0]) and str(endereco[0]) not in REDE_PERMITIDA_EXTRA:
        TENTATIVAS_BLOQUEADAS.append(str(endereco[0]))
        raise RedeBloqueada(f"[e2e] rede para fora bloqueada: {endereco[0]}")
    return _connect_original(self, endereco)


socket.socket.connect = _connect

# 3) o resto ----------------------------------------------------------------------------------------------
from tests_e2e import ambiente  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "e2e: bateria de ponta a ponta")


@pytest.fixture(scope="session")
def sistema():
    """Tudo ligado uma vez por rodada (banco migrado, APIs, Meta falsa, modelo falso)."""
    s = ambiente.Sistema()
    s.ligar()
    yield s
    if getattr(s, "contador", None) is not None:              # M10 JORNADA: conversas e gasto, antes de desligar
        from tests_e2e.ia_real import gravar_conversas
        gravar_conversas(s.contador)
    s.desligar()


@pytest.fixture(scope="session")
def navegador(sistema):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=os.environ.get("E2E_VER") != "1")
        yield b
        b.close()


@pytest.fixture
def pagina(navegador, request):
    """Uma aba nova por cenário (cookies separados), 1280 px. Erro de JavaScript na tela reprova o cenário."""
    contexto = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR",
                                     timezone_id="America/Recife")
    contexto.set_default_timeout(15000)
    p = contexto.new_page()
    erros: list[str] = []
    p.on("pageerror", lambda e: erros.append(str(e)))
    yield p
    contexto.close()
    assert not erros, f"Erro de JavaScript na tela: {erros}"


@pytest.fixture(autouse=True)
def _sem_rede_vazada():
    antes = len(TENTATIVAS_BLOQUEADAS)
    yield
    novas = TENTATIVAS_BLOQUEADAS[antes:]
    assert not novas, f"O sistema tentou sair do computador: {novas}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Cenário que falhou: guarda a captura da tela em logs/e2e/falhas/ (para ver onde parou)."""
    saida = yield
    relatorio = saida.get_result()
    if relatorio.when == "call" and relatorio.failed:
        p = item.funcargs.get("pagina")
        if p is not None:
            try:
                pasta = ambiente.SAIDA / "falhas"
                pasta.mkdir(parents=True, exist_ok=True)
                p.screenshot(path=str(pasta / f"{item.name}.png"), full_page=True)
            except Exception:
                pass
