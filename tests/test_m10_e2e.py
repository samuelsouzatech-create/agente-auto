"""M10 (E2E): o endereço da API da Meta para o WhatsApp é configurável (a bateria aponta para a Meta falsa) e a
bateria de ponta a ponta nunca entra na suíte padrão nem roda fora do comando dela."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def test_whatsapp_api_url_padrao_e_meta_de_verdade(monkeypatch):
    from app.config import whatsapp_api_url
    monkeypatch.delenv("WHATSAPP_API_URL", raising=False)
    assert whatsapp_api_url() == "https://graph.facebook.com"


def test_whatsapp_api_url_aceita_outro_endereco(monkeypatch):
    from app.config import whatsapp_api_url
    monkeypatch.setenv("WHATSAPP_API_URL", "http://127.0.0.1:9999/")
    assert whatsapp_api_url() == "http://127.0.0.1:9999"


def test_envios_do_whatsapp_usam_o_endereco_configuravel():
    for arquivo in ("app/api/enviar_whatsapp.py", "app/api/receber_audio.py", "app/api/receber_imagem.py"):
        texto = (RAIZ / arquivo).read_text(encoding="utf-8")
        assert "whatsapp_api_url()" in texto, arquivo
        assert "https://graph.facebook.com" not in texto, arquivo


def test_suite_padrao_nao_coleta_a_bateria():
    ini = (RAIZ / "pytest.ini").read_text(encoding="utf-8")
    assert "testpaths = tests" in ini


def test_bateria_recusa_rodar_fora_do_comando(tmp_path):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-c", "tests_e2e/pytest.ini", "-p", "no:cacheprovider",
                        "tests_e2e/test_00_fumaca.py"], cwd=RAIZ, capture_output=True, text=True,
                       env={k: v for k, v in __import__("os").environ.items() if k != "LEO_E2E"}, timeout=120)
    assert r.returncode != 0 and "scripts/e2e.py" in (r.stdout + r.stderr) and " passed" not in r.stdout
