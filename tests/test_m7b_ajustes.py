"""
M7b (02/12/2026, decisões do Samuel e do analista). OFFLINE, LLM falso, relógio fixo, duas lojas.

1. Vendedor ativo à noite não é atropelado: fora do horário da equipe, com vendedor na conversa e a última
   mensagem do cliente, o Léo responde na hora SÓ se o vendedor falou há mais de 30 min; senão espera completar
   30 min da primeira fala do cliente sem resposta (o relógio cobre). Dentro do horário, nada muda.
2. Nome entre canais: o mesmo cliente no Instagram e no WhatsApp (clientes_vinculados): o nome conhecido e o
   "já perguntou o nome" valem nos dois canais. A loja B não enxerga nada da loja A.
Terça 01/12/2026; horário da equipe 09:00-18:00.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app import avisos, config, lojas, relogio
from app import vendedor_sumido as sumido
from app.lojas import criar_loja
from app.relogio import para_banco
from banco import conectar

RECIFE = timezone(timedelta(hours=-3))
LEAD = "5581955550401"
IG = "ig:9100000000000401"
WA = "5581999998401"


def _sql(sql, args=()):
    c = conectar()
    c.execute(sql, args)
    c.commit()
    c.close()


def R(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=RECIFE)


def U(dt):
    return dt.astimezone(timezone.utc)


@pytest.fixture(autouse=True)
def telegram(monkeypatch):
    enviados = []
    monkeypatch.setattr(avisos, "_enviar", lambda chat, texto: (enviados.append((chat, texto)) or (True, None)))
    monkeypatch.setattr(config, "TELEGRAM_AVISOS_OPERADOR_CHAT_ID", "99999")
    return enviados


@pytest.fixture
def relogio_em(monkeypatch):
    def fixar(quando):
        monkeypatch.setattr(relogio, "agora_utc", lambda: U(quando))
    return fixar


def _fala(direcao, quando, texto="x", lead=LEAD, loja_id=1, canal="telegram", autor=None):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, autor, criado_em) "
         "VALUES (?, ?, ?, ?, ?, ?, ?)", (lead, loja_id, canal, direcao, texto, autor, para_banco(U(quando))))


def _assumido(loja_id, quando, lead=LEAD):
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, resumo, estado, criado_em, assumido_em, vendedor, avisado_em) "
         "VALUES (?, ?, 'desconto', 'x', 'humano_assumiu', ?, ?, 'Carlos', ?)",
         (loja_id, lead, para_banco(U(quando)), para_banco(U(quando)), para_banco(U(quando))))


class Grafo:
    def __init__(self, resposta):
        self.resposta, self.estados = resposta, []

    def invoke(self, entrada, config=None):
        self.estados.append(entrada)
        return {"messages": [HumanMessage(content=entrada["messages"][0].content), AIMessage(content=self.resposta)]}


def _turno(texto, grafo, loja_id=1, lead=LEAD, canal="telegram"):
    from app.core.turno import executar_turno
    return asyncio.run(executar_turno(loja_id, canal, lead, texto, grafo=grafo))


# ================================================================== 1. vendedor ativo à noite
def test_vendedor_falou_as_21h_cliente_as_21h05_o_leo_espera_ate_21h35(relogio_em):
    loja = lojas.carregar_loja(1)
    # o turno das 21:05 (cliente de conferência: o turno grava a fala com a hora real do banco)
    _assumido(1, R(1, 20, 30), lead="5581955550499")
    _fala("vendedor", R(1, 21, 0), "Vou te mandar já.", autor="Carlos", lead="5581955550499")
    relogio_em(R(1, 21, 5))
    grafo = Grafo("não devia sair")
    assert _turno("ok, fico no aguardo", grafo, lead="5581955550499").silenciado and grafo.estados == []
    _sql("UPDATE handoffs SET estado = 'encerrado' WHERE lead_id = '5581955550499'")   # sai da conta do relógio
    # o relógio (as falas com a hora fixa)
    _assumido(1, R(1, 20, 30))
    _fala("cliente", R(1, 20, 55), "e a proposta?")
    _fala("vendedor", R(1, 21, 0), "Vou te mandar já, estou vendo com o gerente.", autor="Carlos")
    _fala("cliente", R(1, 21, 5), "ok, fico no aguardo")
    chamadas = []
    responder = lambda *a: chamadas.append(a) or True
    assert sumido.cuidar_da_loja(loja, U(R(1, 21, 30)), responder=responder)["leo"] == 0   # 30 min do vendedor, não basta
    assert sumido.cuidar_da_loja(loja, U(R(1, 21, 34)), responder=responder)["leo"] == 0
    assert sumido.cuidar_da_loja(loja, U(R(1, 21, 35)), responder=responder)["leo"] == 1   # 30 min da fala do cliente
    assert chamadas == [(1, "telegram", LEAD, "ok, fico no aguardo")]


def test_vendedor_responde_as_21h20_o_leo_nao_fala(relogio_em):
    loja = lojas.carregar_loja(1)
    _assumido(1, R(1, 20, 30))
    _fala("vendedor", R(1, 21, 0), "Vou te mandar já.", autor="Carlos")
    relogio_em(R(1, 21, 5))
    assert _turno("ok", Grafo("não devia sair")).silenciado
    _fala("vendedor", R(1, 21, 20), "Pronto, te mandei a proposta.", autor="Carlos")
    chamadas = []
    for minuto in (35, 50):
        sumido.cuidar_da_loja(loja, U(R(1, 21, minuto)), responder=lambda *a: chamadas.append(a) or True)
    assert chamadas == []


def test_vendedor_falou_as_17h_cliente_as_22h_o_leo_responde_na_hora_e_loja_b_independente(relogio_em):
    b = criar_loja("Loja B M7b")
    _assumido(1, R(1, 16))
    _assumido(b, R(1, 16))
    _fala("vendedor", R(1, 17), "Qualquer dúvida me chama.", autor="Carlos")
    _fala("vendedor", R(1, 21, 50), "Estou aqui ainda.", autor="Bia", loja_id=b)      # na loja B, ativo
    relogio_em(R(1, 22))
    grafo = Grafo("O Civic 2019 continua disponível.")
    r = _turno("ainda tem o Civic?", grafo)
    assert not r.silenciado and grafo.estados[0]["vendedor_sumido"] is True       # como hoje: na hora
    assert _turno("ainda tem o Civic?", Grafo("não devia sair"), loja_id=b).silenciado


def test_dentro_do_horario_nada_muda(relogio_em):
    loja = lojas.carregar_loja(1)
    _assumido(1, R(1, 14), lead="5581955550498")
    relogio_em(R(1, 15))
    assert _turno("e aí?", Grafo("não devia sair"), lead="5581955550498").silenciado
    _sql("UPDATE handoffs SET estado = 'encerrado' WHERE lead_id = '5581955550498'")
    _assumido(1, R(1, 14))
    _fala("vendedor", R(1, 14, 50), "Já te respondo.", autor="Carlos")
    _fala("cliente", R(1, 15), "e aí?")
    chamadas = []
    sumido.cuidar_da_loja(loja, U(R(1, 15, 29)), responder=lambda *a: chamadas.append(a) or True)
    assert chamadas == []
    sumido.cuidar_da_loja(loja, U(R(1, 15, 30)), responder=lambda *a: chamadas.append(a) or True)
    assert len(chamadas) == 1                                                      # 30 min no horário, como na V3


# ================================================================== 2. nome entre canais
def _vincular(loja_id, principal=IG, vinculado=WA):
    _sql("INSERT INTO clientes_vinculados (loja_id, lead_principal, lead_vinculado, canal_vinculado) "
         "VALUES (?, ?, ?, 'whatsapp')", (loja_id, principal, vinculado))


def test_nome_dado_no_instagram_vale_no_whatsapp_e_loja_b_nao_ve():
    from app.core.agent import _nome_do_cliente
    b = criar_loja("Loja B Nome")
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, 1, 'Ana')", (IG,))
    _vincular(1)
    _fala("leo", R(1, 10), "Oi! Com quem eu falo?", lead=IG, canal="instagram")
    assert _nome_do_cliente({"lead_id": WA}, 1) == {"nome": "Ana", "ja_perguntou": True}
    assert _nome_do_cliente({"lead_id": WA}, b) == {"nome": "", "ja_perguntou": False}
    # sem a ligação, a conversa do WhatsApp não sabe de nada
    assert _nome_do_cliente({"lead_id": "5581999990000"}, 1) == {"nome": "", "ja_perguntou": False}


def test_ja_perguntou_no_instagram_nao_pergunta_de_novo_no_whatsapp():
    from app.core.agent import _nome_do_cliente
    _vincular(1)
    _fala("leo", R(1, 10), "Oi! Aqui é Léo. Com quem eu falo?", lead=IG, canal="instagram")
    assert _nome_do_cliente({"lead_id": WA}, 1) == {"nome": "", "ja_perguntou": True}


def test_proximo_passo_no_whatsapp_usa_o_que_o_instagram_sabe():
    """O passo "com quem eu falo?" não é oferecido no WhatsApp se o nome já veio pelo Instagram."""
    from app.guarda_politica import PROXIMO_PASSO_NOME
    from app.core.turno import proximo_passo_do_cliente
    b = criar_loja("Loja B Passo")
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, 1, 'Ana')", (IG,))
    _vincular(1)
    assert proximo_passo_do_cliente(1, WA, "o IPVA tá pago?") != PROXIMO_PASSO_NOME
    assert proximo_passo_do_cliente(b, WA, "o IPVA tá pago?") == PROXIMO_PASSO_NOME
