"""
O "cérebro" do Léo - Etapa 1, Blocos 2 e 7A.

Um grafo só, mas a cada mensagem ele lê a LOJA da conversa (estado["loja_id"])
e monta prompt + ferramentas daquela loja (ver app/core/montagem.py).
loja_id, lead_id e canal são injetados nas ferramentas pelo código, nunca
pelo modelo: mesmo que o modelo tente passar outros, são sobrescritos.

Bloco 7A: o prompt também conhece o MOMENTO da conversa (primeiro contato,
vendedor a caminho), lido do banco a cada mensagem.

L3/L4: estado["equipe"] preenchido (alguém da equipe cadastrada escrevendo) =
MODO EQUIPE: outro prompt (prompts/equipe.md) e as ferramentas do assistente da equipe
(Correções 1: estoque, conhecimento, fotos; registrar_recado só para dono/gerente).
Cliente recebe os recados ativos da loja no prompt.
"""
import contextlib
import re
import threading
import time
from datetime import datetime
from typing import Annotated, TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.prebuilt import tools_condition
from langchain_core.messages import ToolMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from app.config import MODELO_LLM, TEMPERATURA, TIMEOUT, MAX_RETRIES
from app.chaves import exigir_loja
from app.cliente_da_casa import compras_do_cliente
from app.handoff import estado_do_handoff
from app.lojas import carregar_loja
from app.mensagens import ja_respondeu
from app.recados import recados_ativos
from app.segmentos import NomesDoMotorEDosRamos
from app.sombra import FERRAMENTAS_QUE_GRAVAM, RESPOSTA_DA_FERRAMENTA as RESPOSTA_DA_FERRAMENTA_SOMBRA
from app.relogio import dia_local
from app.retomada import retomada_recente
from app.core.montagem import (
    FERRAMENTAS_EQUIPE, TODAS_AS_FERRAMENTAS, ferramentas_da_loja, montar_prompt,
    montar_prompt_equipe, ferramentas_da_equipe, fuso_da_loja,
)


# --- O modelo (sem ferramentas amarradas: cada loja amarra as suas) ---
llm = ChatGoogleGenerativeAI(
    model=MODELO_LLM,
    temperature=TEMPERATURA,
    timeout=TIMEOUT,
    max_retries=MAX_RETRIES,
    thinking_budget=0,
)

# Compatibilidade com código antigo que importava esta lista.
ferramentas = TODAS_AS_FERRAMENTAS

# SG1: os nomes do motor + os que o pacote do ramo declara (só de ramo já carregado).
TOOLS_COM_LEAD_ID = NomesDoMotorEDosRamos({"agendar_visita", "registrar_lead", "acionar_handoff",
                                           "registrar_interesse"}, "FERRAMENTAS_COM_LEAD_ID")
TOOLS_COM_LOJA_ID = NomesDoMotorEDosRamos({f.name for f in TODAS_AS_FERRAMENTAS + FERRAMENTAS_EQUIPE},
                                          "TODAS")
TOOLS_COM_CANAL = {"registrar_interesse"}
TOOLS_COM_AUTOR = {"registrar_recado"}     # L3/L4: autor vem do cadastro, nunca do modelo

# Bloco S6: ferramenta fora desta loja (ou deste momento): o cliente não fica sabendo.
FERRAMENTA_FORA = ("NÃO conte isso ao cliente: nada de 'não consegui consultar', 'não consegui "
                   "buscar', erro, sistema ou falha. Responda com naturalidade, sem essa "
                   "informação (ex.: 'vou confirmar isso com o pessoal da equipe').")

# Cache do modelo já amarrado, por conjunto de ferramentas.
_modelos_amarrados: dict = {}


class EstadoConversa(TypedDict):
    messages: Annotated[list, add_messages]
    lead_id: str
    loja_id: int
    canal: str
    equipe: dict      # L3/L4: vazio = cliente; preenchido = pessoa da equipe (modo equipe)
    sombra: bool      # L9: loja em modo sombra (ferramenta que grava não executa)
    vendedor_sumido: bool   # M7 V3: o vendedor não respondeu; o Léo responde só o básico


def _loja_do_estado(estado):
    loja_id = exigir_loja(estado.get("loja_id"))   # sem loja: erro, nunca loja 1
    return loja_id, carregar_loja(loja_id)


def _momento_da_conversa(estado, loja_id) -> dict:
    """Primeiro contato? Vendedor a caminho? Se o banco falhar, segue normal."""
    lead_id = estado.get("lead_id") or ""
    if not lead_id:
        return {"em_espera": False, "primeiro_contato": False}
    try:
        return {
            "em_espera": estado_do_handoff(lead_id, loja_id) == "aguardando_humano",
            "primeiro_contato": not ja_respondeu(lead_id, loja_id),
        }
    except Exception as erro:
        print(f"[Agente] Aviso: não consegui ler o momento da conversa ({erro!r}).")
        return {"em_espera": False, "primeiro_contato": False}

def _retomada_da_conversa(estado, loja_id, agora):
    """Etapa 2, Bloco 4: mandei retomada para este cliente? Se o banco falhar, segue normal."""
    lead_id = estado.get("lead_id") or ""
    if not lead_id:
        return None
    try:
        return retomada_recente(loja_id, lead_id, estado.get("canal") or "", agora)
    except Exception as erro:
        print(f"[Agente] Aviso: não consegui ler a retomada ({erro!r}).")
        return None


def _modelo_com(ferramentas_loja):
    # O LLM falso dos testes não tem bind_tools: usamos ele direto.
    if not hasattr(llm, "bind_tools"):
        return llm
    chave = (id(llm), tuple(f.name for f in ferramentas_loja))
    if chave not in _modelos_amarrados:
        _modelos_amarrados[chave] = llm.bind_tools(ferramentas_loja)
    return _modelos_amarrados[chave]


def _recados_da_loja(loja_id, loja, agora) -> list:
    """L3/L4: recados ativos para o prompt do cliente. Se o banco falhar, segue sem."""
    try:
        return recados_ativos(loja_id, dia_local(loja, agora))
    except Exception as erro:
        print(f"[Agente] Aviso: não consegui ler os recados ({erro!r}).")
        return []


_PERGUNTOU_O_NOME = re.compile(r"(?i)com quem eu falo|seu (primeiro )?nome|como (você|voce) se chama")


def _nome_do_cliente(estado, loja_id):
    """M7 V2 (A8): {"nome", "ja_perguntou"} deste cliente nesta loja. Se o banco falhar, None (sem camada)."""
    lead_id = estado.get("lead_id") or ""
    if not lead_id:
        return None
    try:                            # M7b: vale nos dois canais quando é o mesmo cliente (Instagram e WhatsApp)
        from app.instagram_whatsapp import nome_e_falas_do_cliente
        dados = nome_e_falas_do_cliente(loja_id, lead_id)
    except Exception as erro:
        print(f"[Agente] Aviso: não consegui ler o nome do cliente ({erro!r}).")
        return None
    return {"nome": dados["nome"],
            "ja_perguntou": any(_PERGUNTOU_O_NOME.search(f) for f in dados["falas_do_leo"])}


FORA_DO_BASICO = {"acionar_handoff"}     # M7 V3: o chamado continua com o vendedor


def _so_o_basico(estado, ferramentas: list) -> list:
    """M7 V3: vendedor sumido = sem abrir outro chamado (o resto é o básico do Léo)."""
    if not estado.get("vendedor_sumido"):
        return ferramentas
    return [f for f in ferramentas if f.name not in FORA_DO_BASICO]


def no_agente(estado: EstadoConversa):
    loja_id, loja = _loja_do_estado(estado)
    if estado.get("equipe"):
        agora = datetime.now(fuso_da_loja(loja))
        ferramentas_equipe = ferramentas_da_equipe(loja, estado["equipe"])        # Correções 1 (A2)
        prompt = montar_prompt_equipe(loja, estado["equipe"], agora, ferramentas_equipe)
        resposta = _modelo_com(ferramentas_equipe).invoke([("system", prompt)] + estado["messages"])
        return {"messages": [resposta]}
    momento = _momento_da_conversa(estado, loja_id)
    ferramentas_loja = _so_o_basico(estado, ferramentas_da_loja(loja, em_espera=momento["em_espera"]))
    agora = datetime.now(fuso_da_loja(loja))
    retomada = _retomada_da_conversa(estado, loja_id, agora)
    # Etapa 2, Bloco 5B: já comprou aqui? (falhou: segue como lead normal)
    compras = compras_do_cliente(loja, estado.get("lead_id") or "", estado.get("canal") or "")
    prompt = montar_prompt(loja, ferramentas_loja, agora, retomada=retomada,
                           compras=compras, recados=_recados_da_loja(loja_id, loja, agora),
                           cliente=_nome_do_cliente(estado, loja_id),
                           vendedor_sumido=bool(estado.get("vendedor_sumido")), **momento)
    resposta = _modelo_com(ferramentas_loja).invoke([("system", prompt)] + estado["messages"])
    return {"messages": [resposta]}


def no_ferramentas(estado: EstadoConversa):
    """Executa as tools pedidas pelo modelo, injetando lead_id, loja_id e canal.
    Só aceita tools LIGADAS na loja (e permitidas no momento). Erro vira ToolMessage."""
    ultima = estado["messages"][-1]
    lead_id = estado.get("lead_id", "")
    canal = estado.get("canal", "") or ""
    loja_id, loja = _loja_do_estado(estado)
    equipe = estado.get("equipe") or {}
    if equipe:      # Correções 1 (A2): as ferramentas do assistente da equipe (pelo papel)
        permitidas = {f.name: f for f in ferramentas_da_equipe(loja, equipe)}
    else:
        momento = _momento_da_conversa(estado, loja_id)
        permitidas = {f.name: f for f in _so_o_basico(estado, ferramentas_da_loja(
            loja, em_espera=momento["em_espera"]))}
    saidas = []

    for chamada in ultima.tool_calls:
        nome = chamada["name"]
        try:
            tool = permitidas.get(nome)
            if tool is None:
                if nome not in TOOLS_COM_LOJA_ID:
                    motivo = f"Erro: a ferramenta '{nome}' não existe."
                else:
                    motivo = f"Erro: a ferramenta '{nome}' não está disponível nesta loja agora. " + FERRAMENTA_FORA
                saidas.append(ToolMessage(
                    content=motivo,
                    tool_call_id=chamada["id"],
                    name=nome,
                ))
                continue

            if estado.get("sombra") and nome in FERRAMENTAS_QUE_GRAVAM:      # L9
                saidas.append(ToolMessage(content=RESPOSTA_DA_FERRAMENTA_SOMBRA,
                                          tool_call_id=chamada["id"], name=nome))
                continue

            chamada_ajustada = dict(chamada)
            chamada_ajustada["args"] = dict(chamada.get("args") or {})
            if "loja_id" in (getattr(tool, "args", None) or {}) or nome in TOOLS_COM_LOJA_ID:
                chamada_ajustada["args"]["loja_id"] = loja_id   # sempre sobrescreve
            if nome in TOOLS_COM_LEAD_ID:
                chamada_ajustada["args"]["lead_id"] = lead_id
            if nome in TOOLS_COM_CANAL:
                chamada_ajustada["args"]["canal"] = canal
            if nome in TOOLS_COM_AUTOR:
                chamada_ajustada["args"]["autor"] = equipe.get("nome") or ""

            mensagem = tool.invoke(chamada_ajustada)
            mensagem.name = nome
            saidas.append(mensagem)

        except Exception as e:
            saidas.append(ToolMessage(
                content=f"Erro ao executar a ferramenta '{nome}': {e}",
                tool_call_id=chamada["id"],
                name=nome,
            ))

    return {"messages": saidas}


construtor = StateGraph(EstadoConversa)
construtor.add_node("agente", no_agente)
construtor.add_node("ferramentas", no_ferramentas)
construtor.add_edge(START, "agente")
construtor.add_conditional_edges("agente", tools_condition, {
    "tools": "ferramentas",
    END: END,
})
construtor.add_edge("ferramentas", "agente")

class MemoriaLimitada(PostgresSaver):
    """Memória das conversas no PostgreSQL (PG2, Maratona Postgres): a conversa continua depois
    de reiniciar o processo. L12: a memória não cresce para sempre. Conversa parada há mais de
    HORAS_SEM_USO sai; acima de MAX_CONVERSAS, saem as mais antigas. Sem perda: com a memória
    vazia, o turno manda o histórico do banco (Bloco 4B). A poda roda no máximo a cada
    PODAR_A_CADA_S segundos (ela consulta o banco). Apagar uma conversa: delete_thread(thread).
    A conexão vem do banco.py (pool da memória), sempre o banco da BANCO_URL em uso."""

    HORAS_SEM_USO = 24
    MAX_CONVERSAS = 2000
    PODAR_A_CADA_S = 300

    def __init__(self, *, relogio=time.time):
        super().__init__(None)
        # DK3: o PostgresSaver põe UMA trava em volta de toda leitura e gravação, pensada para
        # quem usa UMA conexão. Aqui cada operação pega a sua conexão do pool (banco.py), então a
        # trava só fazia os turnos de TODAS as lojas passarem um de cada vez pela memória. Duas
        # operações da MESMA conversa nunca correm juntas (a trava por cliente no Redis garante).
        # A poda continua sozinha (trava própria).
        self.lock = contextlib.nullcontext()
        self._trava_da_poda = threading.Lock()
        self._relogio = relogio
        self._ultima_poda: float | None = None

    @property
    def conn(self):
        import banco
        return banco.pool_da_memoria()

    @conn.setter
    def conn(self, _valor):            # o PostgresSaver tenta guardar a conexão: ela vem do banco.py
        pass

    def put(self, config, checkpoint, metadata, new_versions):
        salvo = super().put(config, checkpoint, metadata, new_versions)
        agora = self._relogio()
        if self._ultima_poda is None or agora - self._ultima_poda >= self.PODAR_A_CADA_S:
            self._ultima_poda = agora
            self.podar()
        return salvo

    def ultimos_usos(self) -> dict[str, float]:
        """Conversa -> último uso (segundos desde 1970), pela data da última fotografia salva."""
        with self._cursor() as cur:
            cur.execute("SELECT thread_id, MAX(checkpoint->>'ts') AS ts FROM checkpoints "
                        "WHERE checkpoint_ns = '' GROUP BY thread_id")
            linhas = cur.fetchall()
        return {l["thread_id"]: datetime.fromisoformat(l["ts"]).timestamp() for l in linhas if l["ts"]}

    def podar(self) -> int:
        """Tira da memória as conversas paradas e o excesso. Devolve quantas saíram.
        DK3: uma poda por vez (se outra linha já está podando, esta não faz nada)."""
        if not self._trava_da_poda.acquire(blocking=False):
            return 0
        try:
            return self._podar()
        finally:
            self._trava_da_poda.release()

    def _podar(self) -> int:
        agora = self._relogio()
        usos = self.ultimos_usos()
        sair = {t for t, quando in usos.items() if agora - quando > self.HORAS_SEM_USO * 3600}
        ficam = sorted((q, t) for t, q in usos.items() if t not in sair)
        excesso = len(ficam) - self.MAX_CONVERSAS
        if excesso > 0:
            sair |= {t for _, t in ficam[:excesso]}
        for thread in sair:
            self.delete_thread(thread)
        return len(sair)


# Memória das conversas no PostgreSQL (PG2). L12: com limite.
memoria = MemoriaLimitada()
agente_grafo = construtor.compile(checkpointer=memoria)
