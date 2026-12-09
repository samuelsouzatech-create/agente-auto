"""Cenário (c): o cliente pede desconto -> o Léo abre o chamado (sem prometer prazo) -> a equipe é avisada -> o
vendedor responde PELO PAINEL DO CLIENTE (tela de verdade) -> a mensagem sai pelo canal (Meta falsa) -> o chamado
fica "em atendimento" com o nome do vendedor. Depois o cliente escreve e o vendedor some: 10 min lembrete ao
vendedor, 20 min aviso ao gestor, 30 min o Léo responde o básico (relógio controlado pelo teste)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from tests_e2e.ajuda import configurar, criar_pessoa_da_loja, entrar_lojista
from tests_e2e.ambiente import agora_utc, como_o_relogio
from tests_e2e.test_a_implantacao import ESTADO, NUMERO_DA_LOJA

CLIENTE = "5581988880202"
PALAVRAS_DE_PRAZO = ("já já", "em breve", "logo mais", "daqui a pouco")


def test_c_chamado_vendedor_responde_e_some(sistema, pagina):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    # equipe o dia todo, todos os dias: o teste não depende da hora em que roda
    configurar(loja, {"atendimento.horario_humano": "00:00-23:59", "atendimento.dias_humano": [0, 1, 2, 3, 4, 5, 6]})
    vendedor = criar_pessoa_da_loja(loja, "Bruno Vendedor", "vendedor", "bruno@exemplo.com", "700000201")
    criar_pessoa_da_loja(loja, "Gina Gestora", "gestor", "gina@exemplo.com", "700000202")

    s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, "Oi, vocês têm Compass?", nome="Carla Cliente")
    avisos_antes = len(s.avisos)
    r = s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, "Faz um desconto no Compass?", nome="Carla Cliente")
    print("\n[c] desconto ->", r)
    texto = " ".join(r).lower()
    assert r and not any(p in texto for p in PALAVRAS_DE_PRAZO), r
    chamado = s.consulta("SELECT id, estado FROM handoffs WHERE loja_id = ? AND lead_id = ?", (loja, CLIENTE))
    assert chamado, "o desconto não abriu chamado"
    from app.jobs import alertas
    import banco
    with banco.como_sistema("e2e: relógio"):
        alertas.verificar_handoffs(agora_utc())                     # a volta do relógio que avisa a equipe
    novos = s.avisos[avisos_antes:]
    assert any(a["chat"] in ("700000101", "700000201", "700000202") for a in novos), novos
    print("[c] aviso à equipe ->", [a["texto"][:80] for a in novos])

    # o vendedor responde pelo painel do cliente
    entrar_lojista(pagina, s, vendedor)
    pagina.goto(f"{s.lojista.url}/conversas/{CLIENTE}")
    caixa = pagina.get_by_label("Sua mensagem")
    caixa.fill("Oi Carla, aqui é o Bruno. Consigo ver uma condição especial para você no Compass.")
    pagina.get_by_role("button", name="Enviar").click()
    pagina.get_by_text("aqui é o Bruno").first.wait_for()
    s.esperar(lambda: any("aqui é o Bruno" in m for m in s.enviados_whatsapp(CLIENTE)), timeout=30,
              descricao="a mensagem do vendedor sair pelo canal (Meta falsa)")
    h = s.consulta("SELECT estado, vendedor FROM handoffs WHERE loja_id = ? AND lead_id = ? ORDER BY id DESC",
                   (loja, CLIENTE))[0]
    assert h["estado"] == "humano_assumiu" and h["vendedor"] == "Bruno Vendedor", h
    pagina.reload()
    pagina.get_by_text("Bruno Vendedor").first.wait_for()            # a tela mostra quem está atendendo

    # o cliente escreve e o vendedor some.
    # M10 OB1: os minutos do "vendedor sumido" contam só no expediente de HOJE (regra do produto, H13: a espera
    # que atravessa a meia-noite recomeça na abertura). Os ciclos vão até +31 min: perto da meia-noite, espera virar o dia.
    from zoneinfo import ZoneInfo
    local = agora_utc().astimezone(ZoneInfo("America/Recife"))
    if local.hour == 23 and local.minute >= 25:
        meia_noite = (local + timedelta(days=1)).replace(hour=0, minute=0, second=20, microsecond=0)
        print(f"[c] perto da meia-noite: esperando {int((meia_noite - local).total_seconds())} s para o dia virar")
        import time as _espera
        _espera.sleep((meia_noite - local).total_seconds())
    leo_antes = len(s.enviados_whatsapp(CLIENTE))
    s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, "E aí, qual seria o valor?", nome="Carla Cliente", esperar=False)
    import time as _t
    _t.sleep(12)                                                     # passa o tempo de juntar mensagens
    assert len(s.enviados_whatsapp(CLIENTE)) == leo_antes, "o Léo não pode responder por cima do vendedor"

    from app import vendedor_sumido
    from app.lojas import carregar_loja
    inicio = agora_utc()

    def ciclo(minutos):
        return como_o_relogio(lambda: vendedor_sumido.cuidar_da_loja(
            carregar_loja(loja), inicio + timedelta(minutes=minutos), responder=vendedor_sumido.responder_de_verdade))

    def avisos_para(chat):
        return [a for a in s.avisos if a["chat"] == chat]

    r5 = ciclo(5)
    assert r5 == {"lembretes": 0, "gestor": 0, "leo": 0}, r5
    r10 = ciclo(11)
    assert r10["lembretes"] == 1 and r10["gestor"] == 0 and r10["leo"] == 0, r10
    assert avisos_para("700000201"), "o vendedor não recebeu o lembrete"
    r20 = ciclo(21)
    assert r20["gestor"] == 1 and r20["lembretes"] == 0 and r20["leo"] == 0, r20
    assert avisos_para("700000202"), "o gestor não foi avisado"
    r30 = ciclo(31)
    assert r30["leo"] == 1, r30
    depois = s.enviados_whatsapp(CLIENTE)[leo_antes:]
    print("[c] Léo voltou ->", depois)
    assert depois, "o Léo não respondeu o básico aos 30 min"
    assert not any("sumiu" in m.lower() for m in depois), depois
    ESTADO["cliente_c"] = CLIENTE
