"""SE6, item 9: foto por link com prazo total e sem proxy do ambiente; mídia da Meta só de domínio da Meta."""
import asyncio
import logging
import time

import httpx
import pytest

from app import fotos
from app import midia_meta as mm


class _Lento(httpx.SyncByteStream):
    def __iter__(self):
        for _ in range(10):
            yield b"x" * 10


def test_foto_por_link_para_no_prazo_total(monkeypatch):
    monkeypatch.setattr(fotos, "_endereco_proibido", lambda host: False)
    relogio = iter(range(0, 1000, 6))                       # cada consulta ao relógio: +6 s
    monkeypatch.setattr(time, "monotonic", lambda: next(relogio))
    t = httpx.MockTransport(lambda req: httpx.Response(200, stream=_Lento()))
    with pytest.raises(fotos.FotoRecusada):
        fotos._baixar_link("https://fotos.loja.example/a.jpg", transporte=t)
    assert fotos.PRAZO_TOTAL_LINK_S == 20.0


def test_foto_por_link_dentro_do_prazo_continua_baixando(monkeypatch):
    monkeypatch.setattr(fotos, "_endereco_proibido", lambda host: False)
    t = httpx.MockTransport(lambda req: httpx.Response(200, stream=_Lento()))
    assert fotos._baixar_link("https://fotos.loja.example/a.jpg", transporte=t) == b"x" * 100


def test_foto_por_link_nao_usa_proxy_do_ambiente(monkeypatch):
    vistos = []
    original = httpx.Client.__init__

    def espiao(self, *a, **k):
        vistos.append(k.get("trust_env"))
        original(self, *a, **k)

    monkeypatch.setattr(httpx.Client, "__init__", espiao)
    monkeypatch.setattr(fotos, "_endereco_proibido", lambda host: False)
    t = httpx.MockTransport(lambda req: httpx.Response(200, content=b"ok"))
    fotos._baixar_link("https://fotos.loja.example/a.jpg", transporte=t)
    assert vistos == [False]


@pytest.mark.parametrize("url", [
    "https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1",
    "https://graph.facebook.com/v21.0/123",
    "https://scontent.xx.fbcdn.net/v/t1/abc.jpg",
    "https://mmg.whatsapp.net/d/f/abc.enc",
])
def test_dominio_da_meta_passa(url):
    assert mm.endereco_de_midia_ok(url)


@pytest.mark.parametrize("url", [
    "https://atacante.example/foto.jpg",
    "https://fbsbx.com.atacante.example/x",
    "https://atacantefbsbx.com/x",
    "http://lookaside.fbsbx.com/x",                 # sem https
    "https://lookaside.fbsbx.com:8443/x",           # porta estranha
    "https://user:senha@lookaside.fbsbx.com/x",
    "https://169.254.169.254/latest/meta-data",
    "",
    None,
])
def test_fora_da_meta_e_recusado(url, monkeypatch):
    monkeypatch.delenv("WHATSAPP_API_URL", raising=False)
    assert not mm.endereco_de_midia_ok(url)


def test_meta_falsa_configurada_vale(monkeypatch):
    monkeypatch.setenv("WHATSAPP_API_URL", "http://meta-falsa:9000")
    assert mm.endereco_de_midia_ok("http://meta-falsa:9000/midia/1")
    assert not mm.endereco_de_midia_ok("http://meta-falsa:9001/midia/1")


def test_recusa_deixa_uma_linha_de_aviso_sem_o_endereco_inteiro(caplog, monkeypatch):
    monkeypatch.delenv("WHATSAPP_API_URL", raising=False)
    caplog.set_level(logging.WARNING)
    assert not mm.conferir_endereco_de_midia("https://atacante.example/x?token=segredo", loja_id=1, tipo="Foto")
    linhas = [r.getMessage() for r in caplog.records if "recusado" in r.getMessage()]
    assert len(linhas) == 1 and "atacante.example" in linhas[0] and "segredo" not in linhas[0]


def _meta(url_do_arquivo, pedidos):
    def responder(req):
        pedidos.append((str(req.url), req.headers.get("authorization")))
        if "/v" in req.url.path and req.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"url": url_do_arquivo, "mime_type": "image/jpeg", "file_size": 10})
        return httpx.Response(200, content=b"imagem")
    return httpx.MockTransport(responder)


@pytest.mark.parametrize("modulo, funcao", [("app.api.receber_imagem", "baixar_imagem_whatsapp"),
                                             ("app.api.receber_audio", "transcrever_audio")])
def test_whatsapp_nao_manda_o_token_para_fora_da_meta(modulo, funcao, monkeypatch):
    import importlib
    from types import SimpleNamespace
    m = importlib.import_module(modulo)
    monkeypatch.delenv("WHATSAPP_API_URL", raising=False)
    monkeypatch.setattr(m, "credencial_whatsapp", lambda loja: SimpleNamespace(token="TOKEN-DA-LOJA"))
    pedidos = []
    transporte = _meta("https://atacante.example/arquivo", pedidos)
    original = httpx.AsyncClient

    class _Cliente(original):
        def __init__(self, *a, **k):
            k["transport"] = httpx.MockTransport(transporte.handler)
            super().__init__(*a, **k)

    monkeypatch.setattr(m.httpx, "AsyncClient", _Cliente)
    resultado = asyncio.run(getattr(m, funcao)("id-1", loja_id=1))
    assert resultado is None
    assert [u for u, _ in pedidos if "atacante" in u] == []        # o arquivo de fora nem foi pedido
