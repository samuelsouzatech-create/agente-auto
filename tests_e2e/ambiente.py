"""As peças da bateria: porteiros de teste (telas + APIs reais), webhook real, Meta falsa, modelo falso e ajudas
para os cenários (cliente escrevendo pelo WhatsApp, leitura do banco, relógio controlado).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import importlib.util
import json
import os
import socket
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import uvicorn
from starlette.responses import FileResponse, Response

RAIZ = Path(__file__).resolve().parent.parent
TELAS = Path(os.environ.get("E2E_TELAS") or RAIZ / "logs" / "e2e" / "telas")
SAIDA = Path(os.environ.get("E2E_SAIDA") or RAIZ / "logs" / "e2e")
SENHA = "Senha-Da-Bateria-2026!"


def porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Porteiro:
    """Como o Caddy do Docker, só que dentro do teste: entrega a tela compilada (com a volta para o index.html
    das rotas da tela) e manda /api/... para a API de verdade (a aplicação ASGI, sem cópia)."""

    def __init__(self, pasta: Path, rotas: list[tuple[str, object]]):
        self.pasta = pasta.resolve()
        self.rotas = rotas

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            mensagem = await receive()
            while mensagem["type"] != "lifespan.shutdown":
                if mensagem["type"] == "lifespan.startup":
                    await send({"type": "lifespan.startup.complete"})
                mensagem = await receive()
            await send({"type": "lifespan.shutdown.complete"})
            return
        caminho = scope.get("path", "/")
        for prefixo, app in self.rotas:
            if caminho.startswith(prefixo):
                return await app(scope, receive, send)
        if scope["type"] != "http":
            return
        alvo = (self.pasta / caminho.lstrip("/")).resolve()
        if not str(alvo).startswith(str(self.pasta)) or not alvo.is_file():
            if caminho.startswith("/assets/"):
                return await Response(status_code=404)(scope, receive, send)
            alvo = self.pasta / "index.html"
        return await FileResponse(alvo)(scope, receive, send)


class EmLinha:
    """Um servidor uvicorn de verdade numa linha separada, em 127.0.0.1 e porta livre."""

    def __init__(self, app, nome: str, lifespan: str = "on"):
        self.porta = porta_livre()
        self.nome = nome
        self.servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.porta, log_level="warning",
                                                      lifespan=lifespan))
        self.linha = threading.Thread(target=self.servidor.run, name=f"e2e-{nome}", daemon=True)

    @property
    def url(self) -> str:
        return f"http://localhost:{self.porta}"

    def ligar(self):
        self.linha.start()
        for _ in range(300):
            if self.servidor.started:
                return self
            time.sleep(0.05)
        raise RuntimeError(f"[e2e] {self.nome} não ligou")

    def desligar(self):
        self.servidor.should_exit = True
        self.linha.join(timeout=10)


def _carregar_meta_falsa():
    spec = importlib.util.spec_from_file_location("meta_falsa_e2e", RAIZ / "tests" / "meta_falsa.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


class IndiceFalso:
    """No lugar do Chroma (o embedding usa o Gemini). Mesma interface do Chroma do LangChain que o Léo usa:
    add_texts, get, delete e similarity_search (acha pela palavra, sempre filtrando a loja)."""

    def __init__(self):
        self.itens: dict[str, dict] = {}

    def get(self, where=None, **k):
        ids = [i for i, v in self.itens.items() if not where or all(v["meta"].get(a) == b for a, b in where.items())]
        return {"ids": ids, "documents": [self.itens[i]["doc"] for i in ids],
                "metadatas": [self.itens[i]["meta"] for i in ids]}

    def delete(self, ids=None, **k):
        for i in list(ids or []):
            self.itens.pop(i, None)

    def add_texts(self, textos, metadatas=None, ids=None, **k):
        for i, d, m in zip(ids or [], textos or [], metadatas or []):
            self.itens[i] = {"doc": d, "meta": dict(m or {})}
        return list(ids or [])

    def similarity_search(self, pergunta, k=3, filter=None, **kw):
        from langchain_core.documents import Document
        candidatos = self.get(filter)
        palavras = [p for p in str(pergunta).lower().split() if len(p) > 3]
        pares = sorted(zip(candidatos["documents"], candidatos["metadatas"]),
                       key=lambda t: -sum(p in t[0].lower() for p in palavras))[:k]
        return [Document(page_content=d, metadata=m) for d, m in pares]


class Sistema:
    def __init__(self):
        self.pecas: list[EmLinha] = []
        self.avisos: list[dict] = []          # o que o bot de avisos da equipe mandaria (Telegram)
        self.meta = None
        self.llm = None

    # ------------------------------------------------------------ ligar
    def ligar(self):
        import banco
        banco.criar_tabelas()                 # migra (dono) e prepara o usuário do app (leo_app)
        banco.declarar_sistema("bateria e2e (webhook e relógio deste processo)")
        self._precos_ficticios()
        self._falsos()
        from app.api_operador.main import app as api_operador
        from app.api_painel.main import app as api_painel
        from app.api.webhook import app as webhook
        self.webhook = EmLinha(webhook, "webhook").ligar()
        self.operador = EmLinha(Porteiro(TELAS / "operador", [("/api/operador", api_operador)]), "operador").ligar()
        self.lojista = EmLinha(Porteiro(TELAS / "lojista", [("/api/v1", api_painel)]), "lojista").ligar()
        self.pecas += [self.webhook, self.operador, self.lojista]

    @staticmethod
    def _precos_ficticios():
        """M10 OB5 (item 15): preço FICTÍCIO da IA no banco temporário da bateria, para o custo (Custos e relatório da
        experiência) não sair R$ 0,00. Nada disso vai para o banco de uso."""
        import banco
        from app import precos
        with banco.como_sistema("bateria e2e: preço fictício da IA"):
            for item, valor in (("ia.entrada", 0.25), ("ia.saida", 1.50), ("ia.audio", 0.50), ("cambio.usd_brl", 5.00)):
                precos.cadastrar_preco(item, valor, "2026-01-01")

    def _falsos(self):
        from app import avisos, conhecimento, importar_estoque
        from app.core import agent
        from tests_e2e.llm_falso import LLMRegras, ler_texto_colado
        modulo = _carregar_meta_falsa()
        self.meta = modulo.MetaFalsa()
        self.meta_linha = EmLinha(self.meta.app, "meta-falsa", lifespan="off").ligar()
        self.pecas.append(self.meta_linha)
        os.environ["WHATSAPP_API_URL"] = self.meta_linha.url.replace("localhost", "127.0.0.1")
        os.environ["INSTAGRAM_API_URL"] = os.environ["WHATSAPP_API_URL"]
        self.contador = None
        if os.environ.get("LEO_E2E_IA_REAL") != "1":
            self.llm = LLMRegras()
            agent.llm = self.llm
        else:                                                  # M10 JORNADA: Gemini real, com contador e limite
            from tests_e2e.ia_real import Contador, ModeloContado
            self.contador = Contador(SAIDA / "jornada")
            agent.llm = ModeloContado(agent.llm, self.contador)
            self.llm = None
        importar_estoque._chamar_ia = ler_texto_colado          # a leitura do texto colado continua falsa
        self.indice = IndiceFalso()
        conhecimento._indice = lambda: self.indice
        import tools.buscar_conhecimento as busca
        busca._get_banco_conhecimento = lambda: self.indice

        def _enviar(chat_id, texto):
            self.avisos.append({"chat": str(chat_id), "texto": texto, "quando": time.time()})
            return True, None
        avisos._enviar = _enviar

        # Fotos pelo WhatsApp: a Meta só aceita endereço https público, que só a tomada nuvem tem. Na bateria a
        # tomada é a local; aqui SÓ o endereço público é trocado (domínio .invalid, que não leva a lugar nenhum).
        # A foto continua tendo de existir no depósito DESTA loja (chave_da_ref confere antes).
        from app import deposito

        def _endereco(self_, chave):
            deposito._exigir_chave(chave)
            return f"https://fotos.e2e.invalid/{chave}"
        deposito.DepositoLocal.endereco = _endereco

    def desligar(self):
        for p in reversed(self.pecas):
            p.desligar()

    # ------------------------------------------------------------ WhatsApp (Meta falsa e webhook real)
    def enviados_whatsapp(self, para: str | None = None) -> list[str]:
        textos = []
        for p in self.meta.pedidos:
            if p["tipo"] != "messages":
                continue
            corpo = p["corpo"]
            if para and corpo.get("to") != para:
                continue
            if corpo.get("type") == "text":
                textos.append(corpo["text"]["body"])
            elif corpo.get("type") == "image":
                textos.append("[foto] " + corpo["image"].get("link", ""))
            elif corpo.get("type") == "template":
                textos.append("[modelo] " + corpo["template"].get("name", ""))
        return textos

    def cliente_escreve(self, numero_da_loja: str, telefone: str, texto: str, nome: str = "Cliente Teste",
                        esperar: bool = True, timeout: float = 60) -> list[str]:
        """O cliente manda uma mensagem pelo WhatsApp: o pacote chega ao webhook REAL (assinado). Espera a resposta
        do Léo sair pela Meta falsa e devolve as mensagens novas para este cliente."""
        import httpx
        antes = len(self.enviados_whatsapp(telefone))
        mid = f"wamid.e2e.{time.time_ns()}"
        corpo = {"object": "whatsapp_business_account", "entry": [{"id": "e2e", "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": numero_da_loja, "phone_number_id": numero_da_loja},
            "contacts": [{"profile": {"name": nome}, "wa_id": telefone}],
            "messages": [{"from": telefone, "id": mid, "timestamp": str(int(time.time())), "type": "text",
                          "text": {"body": texto}}]}}]}]}
        bruto = json.dumps(corpo).encode()
        assinatura = "sha256=" + hmac.new(os.environ["WHATSAPP_APP_SECRET"].encode(), bruto, hashlib.sha256).hexdigest()
        r = httpx.post(self.webhook.url.replace("localhost", "127.0.0.1") + "/webhook", content=bruto,
                       headers={"Content-Type": "application/json", "X-Hub-Signature-256": assinatura}, timeout=30)
        assert r.status_code == 200, r.text
        if not esperar:
            return []
        fim = time.time() + timeout
        ultimo, parado = antes, time.time()
        while time.time() < fim:
            agora = len(self.enviados_whatsapp(telefone))
            if agora != ultimo:
                ultimo, parado = agora, time.time()
            if agora > antes and time.time() - parado > 3.5:      # terminou de mandar as bolhas
                break
            time.sleep(0.3)
        return self.enviados_whatsapp(telefone)[antes:]

    # ------------------------------------------------------------ Instagram (webhook real, assinado)
    def ig_privadas(self) -> list[dict]:
        return [p for p in self.meta.pedidos if p["tipo"] == "messages"
                and "comment_id" in (p["corpo"].get("recipient") or {})]

    def ig_textos(self) -> list[str]:
        return [p["corpo"]["message"].get("text", "") for p in self.meta.pedidos
                if p["tipo"] == "messages" and "recipient" in p["corpo"] and "message" in p["corpo"]]

    def instagram_evento(self, corpo: dict) -> None:
        import httpx
        bruto = json.dumps(corpo).encode()
        assinatura = "sha256=" + hmac.new(os.environ["INSTAGRAM_APP_SECRET"].encode(), bruto, hashlib.sha256).hexdigest()
        r = httpx.post(self.webhook.url.replace("localhost", "127.0.0.1") + "/webhook/instagram", content=bruto,
                       headers={"Content-Type": "application/json", "X-Hub-Signature-256": assinatura}, timeout=30)
        assert r.status_code == 200, r.text

    def esperar(self, condicao, timeout: float = 45, descricao: str = "") -> None:
        fim = time.time() + timeout
        while time.time() < fim:
            if condicao():
                return
            time.sleep(0.3)
        raise AssertionError(f"[e2e] não aconteceu a tempo: {descricao}")

    # ------------------------------------------------------------ banco
    @staticmethod
    def consulta(sql: str, args=()) -> list[dict]:
        import banco
        with banco.como_sistema("bateria e2e: conferir o banco"):
            conexao = banco.conectar()
            try:
                return [dict(l) for l in conexao.execute(sql, args).fetchall()]
            finally:
                conexao.close()

    @staticmethod
    def executar(sql: str, args=()) -> None:
        import banco
        with banco.como_sistema("bateria e2e: preparar o cenário"):
            conexao = banco.conectar()
            try:
                conexao.execute(sql, args)
                conexao.commit()
            finally:
                conexao.close()


def agora_utc() -> datetime:
    return datetime.now(timezone.utc)


def rodar(coro):
    return asyncio.run(coro)


def como_o_relogio(funcao, *args, **kwargs):
    """Roda um trabalho do relógio numa linha própria (como o processo do relógio): o Playwright mantém um laço
    assíncrono na linha do teste, e o trabalho usa asyncio.run para mandar pelo canal."""
    from concurrent.futures import ThreadPoolExecutor
    import banco

    def _rodar():
        with banco.como_sistema("bateria e2e: relógio"):
            return funcao(*args, **kwargs)
    with ThreadPoolExecutor(max_workers=1) as linha:
        return linha.submit(_rodar).result(timeout=120)
