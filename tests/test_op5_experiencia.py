"""
Maratona 9, OP5: período de experiência (D7) e o relatório (D8). Offline, relógio FIXO, duas lojas (a B nunca é
afetada pela A).
- contador e avisos nos dias 1, 11, 13 e 14; vencida no dia 15;
- o que sai durante a experiência (cutucada e 1º toque sim; 2º/3º toques, reativação e pós-venda não), por chave;
- prorrogar, converter e encerrar (pausa os envios; desliga o atendimento na hora escolhida sem cortar a conversa
  respondida nas últimas 2 horas); cada escolha no Registro; só o operador;
- avisos ao Telegram do operador uma vez por marco;
- relatório com números reais e "não medido".
"""
from datetime import datetime, timedelta, timezone

import pytest

from app import avisos, experiencia as ex, lojas, pausa
from app import elegibilidade as el
from app.ator import como
from app.estado_loja import pode_responder
from app.experiencia_relatorio import relatorio
from app.lojas import carregar_loja, criar_loja, salvar_config
from app.relogio import para_banco
from banco import conectar

# Recife = UTC-3. Dia 1 = 01/12/2026 (terça). 15h UTC = 12h na loja.
DIA_1 = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


def dia(n: int, hora_utc: int = 15) -> datetime:
    return DIA_1.replace(hour=hora_utc) + timedelta(days=n - 1)


def _sql(sql, args=()):
    c = conectar()
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def _um(sql, args=()):
    c = conectar()
    try:
        return c.execute(sql, args).fetchone()[0]
    finally:
        c.close()


def _no_ar(loja_id):
    _sql("INSERT INTO estado_lojas (loja_id, estado, no_ar_em) VALUES (?, 'no_ar', ?) "
         "ON CONFLICT (loja_id) DO UPDATE SET estado = 'no_ar'", (loja_id, para_banco(DIA_1 - timedelta(days=3))))


@pytest.fixture
def duas():
    a, b = criar_loja("Loja Experiência A"), criar_loja("Loja Experiência B")
    for l in (a, b):
        _no_ar(l)
    lojas.limpar_cache()
    return a, b


@pytest.fixture
def em_exp(duas):
    a, b = duas
    ex.iniciar(a, agora=DIA_1)
    return a, b


def _msg(loja, lead, direcao, quando):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) VALUES (?, ?, 'whatsapp', ?, "
         "'oi', ?)", (lead, loja, direcao, para_banco(quando)))


# ------------------------------------------------------------ contador e avisos

@pytest.mark.parametrize("n, faltam, aviso", [
    (1, 13, ""), (11, 3, "Faltam 3 dias"), (13, 1, "Falta 1 dia"), (14, 0, "Último dia")])
def test_contador_e_aviso_do_dia(em_exp, n, faltam, aviso):
    a, _ = em_exp
    s = ex.situacao(a, dia(n))
    assert (s["estado"], s["dia"], s["faltam"]) == (ex.EM_ANDAMENTO, n, faltam)
    assert s["texto"] == f"Experiência: dia {n} de 14"
    assert (aviso in s["aviso"]) if aviso else s["aviso"] == ""


def test_vencida_no_dia_15_e_a_outra_loja_nao_tem_nada(em_exp):
    a, b = em_exp
    s = ex.situacao(a, dia(15))
    assert s["estado"] == ex.VENCIDA and s["rotulo"] == "Experiência vencida"
    assert "converter" in s["aviso"] and s["em_experiencia"]
    assert ex.situacao(b, dia(15)) is None


def test_virada_do_dia_no_fuso_da_loja(em_exp):
    a, _ = em_exp
    # 14/12 às 23h na loja = 15/12 02h UTC: ainda é o último dia (dia 14), não vencida.
    assert ex.situacao(a, datetime(2026, 12, 15, 2, 0, tzinfo=timezone.utc))["estado"] == ex.EM_ANDAMENTO
    assert ex.situacao(a, datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc))["estado"] == ex.VENCIDA


# ------------------------------------------------------------ o que sai durante a experiência

def test_o_que_sai_durante_a_experiencia(em_exp):
    a, b = em_exp
    la, lb = carregar_loja(a), carregar_loja(b)
    assert ex.envio_liberado(la, "cutucada") and ex.envio_liberado(la, "remarketing", 1)
    assert not ex.envio_liberado(la, "remarketing", 2) and not ex.envio_liberado(la, "remarketing", 3)
    assert not ex.envio_liberado(la, "reativacao") and not ex.envio_liberado(la, "pos_venda")
    for tipo, toque in (("cutucada", None), ("remarketing", 2), ("reativacao", None), ("pos_venda", None)):
        assert ex.envio_liberado(lb, tipo, toque)          # loja sem experiência: nada muda
    salvar_config(a, {"experiencia.demais_toques": True, "experiencia.cutucada": False}, "teste")
    lojas.limpar_cache()
    la = carregar_loja(a)
    assert ex.envio_liberado(la, "remarketing", 2) and not ex.envio_liberado(la, "cutucada")


def test_so_o_operador_muda_as_chaves_da_experiencia():
    assert {"experiencia.dias_padrao", "experiencia.cutucada", "experiencia.primeiro_toque",
            "experiencia.demais_toques", "experiencia.reativacao", "experiencia.pos_venda"} <= set(lojas.CHAVES_DO_OPERADOR)


def test_elegibilidade_mostra_o_motivo(em_exp):
    a, _ = em_exp
    assert el.ROTULOS["experiencia"] == "Desligado durante o período de experiência"


# ------------------------------------------------------------ escolhas do operador

def test_iniciar_exige_loja_no_ar_e_sem_sombra_e_operador(duas):
    a, b = duas
    _sql("UPDATE estado_lojas SET estado = 'em_teste' WHERE loja_id = ?", (b,))
    with pytest.raises(ex.ExperienciaInvalida, match="no ar"):
        ex.iniciar(b, agora=DIA_1)
    salvar_config(a, {"modo_sombra": True}, "teste")
    lojas.limpar_cache()
    with pytest.raises(ex.ExperienciaInvalida, match="sombra"):
        ex.iniciar(a, agora=DIA_1)
    salvar_config(a, {"modo_sombra": False}, "teste")
    lojas.limpar_cache()
    with como("Dono", "cliente", "painel", loja_id=a), pytest.raises(ex.ExperienciaInvalida, match="operador"):
        ex.iniciar(a, agora=DIA_1)
    assert _um("SELECT COUNT(*) FROM experiencias") == 0
    s = ex.iniciar(a, dias=10, agora=DIA_1)
    assert s["dias"] == 10 and s["ultimo_dia"].isoformat() == "2026-12-10"
    with pytest.raises(ex.ExperienciaInvalida, match="já está"):
        ex.iniciar(a, agora=DIA_1)


def test_prorrogar_antes_e_depois_de_vencer(em_exp):
    a, _ = em_exp
    s = ex.prorrogar(a, 7, agora=dia(12))
    assert s["dias"] == 21 and s["ultimo_dia"].isoformat() == "2026-12-21"
    # vencida há 3 dias (dia 24): prorrogar 5 conta de hoje, sem "perder" os dias em que ficou vencida
    s = ex.prorrogar(a, 5, agora=dia(24))
    assert s["estado"] == ex.EM_ANDAMENTO and s["ultimo_dia"].isoformat() == "2026-12-28" and s["faltam"] == 4
    with pytest.raises(ex.ExperienciaInvalida):
        ex.prorrogar(a, 0, agora=dia(24))
    linhas = _um("SELECT COUNT(*) FROM registro_acoes WHERE acao = 'experiencia_prorrogar' AND loja_id = ?", (a,))
    assert linhas == 2


def test_converter_tira_as_restricoes(em_exp):
    a, _ = em_exp
    s = ex.converter(a, agora=dia(15))
    assert s["estado"] == ex.CONVERTIDA and not s["em_experiencia"]
    la = carregar_loja(a)
    assert ex.envio_liberado(la, "reativacao") and ex.envio_liberado(la, "remarketing", 3)
    assert not pausa.pausado(a)
    with pytest.raises(ex.ExperienciaInvalida):
        ex.prorrogar(a, 3, agora=dia(16))
    assert _um("SELECT COUNT(*) FROM registro_acoes WHERE acao = 'experiencia_converter'") == 1


def test_encerrar_pausa_e_desliga_sem_cortar_a_conversa_viva(em_exp, monkeypatch):
    a, b = em_exp
    agora = dia(15, 18)                            # 15h na loja
    desliga = agora + timedelta(hours=3)
    s = ex.encerrar(a, desliga, agora=agora)
    assert s["estado"] == ex.ENCERRADA and pausa.pausado(a) and not pausa.pausado(b)
    _msg(a, "5581999990001", "leo", desliga - timedelta(minutes=30))     # respondida há 30 min: segue
    _msg(a, "5581999990002", "leo", desliga - timedelta(hours=5))         # parada há 5 h: não
    _msg(a, "5581999990003", "vendedor", desliga - timedelta(hours=1))    # vendedor falou há 1 h: segue
    assert ex.atendimento_aberto(a, "5581999990002", agora)             # antes da hora: tudo aberto
    depois = desliga + timedelta(minutes=1)
    assert ex.atendimento_aberto(a, "5581999990001", depois)
    assert ex.atendimento_aberto(a, "5581999990003", depois)
    assert not ex.atendimento_aberto(a, "5581999990002", depois)
    assert not ex.atendimento_aberto(a, "5581999990009", depois)          # cliente novo: não
    assert ex.atendimento_aberto(b, "5581999990002", depois)              # a outra loja não muda
    assert ex.situacao(a, depois)["atendimento_desligado"]
    monkeypatch.setattr(ex, "agora_utc", lambda: depois)
    assert not pode_responder(a, "whatsapp", "5581999990002")
    assert pode_responder(a, "whatsapp", "5581999990001")
    assert pode_responder(a, "simulador", "qualquer")
    r = _um("SELECT depois FROM registro_acoes WHERE acao = 'experiencia_encerrar' AND loja_id = ?", (a,))
    assert para_banco(desliga) in r


def test_encerrar_recusa_hora_no_passado(em_exp):
    a, _ = em_exp
    with pytest.raises(ex.ExperienciaInvalida, match="agora em diante"):
        ex.encerrar(a, dia(15) - timedelta(hours=2), agora=dia(15))
    assert not pausa.pausado(a)


def test_hora_da_loja_para_utc(duas):
    a, _ = duas
    assert ex.hora_da_loja_para_utc(a, "2026-12-15", "18:00") == datetime(2026, 12, 15, 21, 0, tzinfo=timezone.utc)
    with pytest.raises(ex.ExperienciaInvalida):
        ex.hora_da_loja_para_utc(a, "", "18:00")


# ------------------------------------------------------------ avisos ao operador

def test_avisos_uma_vez_por_marco(em_exp, monkeypatch):
    a, _ = em_exp
    enviados = []
    monkeypatch.setattr(avisos, "chat_do_operador", lambda: "999")
    monkeypatch.setattr(avisos, "_enviar", lambda chat, texto: (enviados.append(texto), (True, None))[1])
    assert ex.verificar_alertas(dia(10)) == 0
    assert ex.verificar_alertas(dia(11)) == 1 and ex.verificar_alertas(dia(11, 20)) == 0    # não repete
    assert ex.verificar_alertas(dia(13)) == 1
    assert ex.verificar_alertas(dia(14)) == 1
    assert ex.verificar_alertas(dia(15)) == 1 and ex.verificar_alertas(dia(16)) == 0
    assert "Faltam 3 dias" in enviados[0] and "Último dia" in enviados[2] and "vencida" in enviados[3]
    assert all("Loja Experiência A" in t for t in enviados)
    assert not any(ord(ch) >= 0x1F300 for t in enviados for ch in t)
    ex.prorrogar(a, 7, agora=dia(16))                                       # novo prazo: avisos de novo
    assert ex.verificar_alertas(dia(19)) == 1


def test_visao_geral_mostra_contador_e_alerta(em_exp):
    from app import visao_operador
    a, b = em_exp
    v = visao_operador.visao_geral(agora=dia(13))
    loja_a = next(l for l in v["lojas"] if l["loja_id"] == a)
    loja_b = next(l for l in v["lojas"] if l["loja_id"] == b)
    assert loja_a["experiencia"]["texto"] == "Experiência: dia 13 de 14" and loja_b["experiencia"] is None
    [alerta] = [x for x in v["alertas"] if x["tipo"] == "experiencia"]
    assert alerta["loja_id"] == a and alerta["nivel"] == "amarelo" and "Falta 1 dia" in alerta["texto"]


# ------------------------------------------------------------ relatório (D8)

def test_relatorio_com_numeros_reais(em_exp):
    a, b = em_exp
    _msg(a, "L1", "cliente", dia(2, 14))
    _msg(a, "L1", "leo", dia(2, 14) + timedelta(seconds=40))
    _msg(a, "L2", "cliente", dia(3, 3))                     # meia-noite na loja: fora do horário
    _msg(a, "L2", "leo", dia(3, 3) + timedelta(seconds=80))
    _msg(b, "LB", "cliente", dia(2, 14))                    # outra loja: não conta
    _sql("INSERT INTO agendamentos (lead_id, loja_id, tipo, data_hora, criado_em) VALUES ('L1', ?, 'visita', "
         "'2026-12-05 10:00', ?)", (a, para_banco(dia(2))))
    _sql("INSERT INTO handoffs (lead_id, loja_id, motivo, criado_em, assumido_em) VALUES ('L1', ?, 'x', ?, ?)",
         (a, para_banco(dia(2)), para_banco(dia(2) + timedelta(minutes=5))))
    _sql("INSERT INTO handoffs (lead_id, loja_id, motivo, criado_em) VALUES ('L2', ?, 'x', ?)", (a, para_banco(dia(3))))
    _sql("INSERT INTO remarketing_cutucadas (loja_id, lead_id, canal, silencio_de, estado, criado_em) "
         "VALUES (?, 'L2', 'whatsapp', 'x', 'enviado', ?)", (a, para_banco(dia(3, 2))))
    _sql("INSERT INTO uso_custos (loja_id, lead_id, canal, execucao_id, custo_llm, custo_meta, criado_em) VALUES (?, 'L1', "
         "'whatsapp', 'e1', 0.5, 0, ?)", (a, para_banco(dia(2))))
    r = relatorio(a, dia(5))
    n = {x["rotulo"]: x for x in r["numeros"]}
    assert n["Conversas"]["valor"] == 2
    assert n["Fora do horário"]["valor"] == 1
    assert n["Tempo médio de resposta"]["valor"] == 60 and n["Tempo médio de resposta"]["texto"] == "60 segundos"
    assert n["Visitas marcadas"]["valor"] == 1
    assert n["Chamados para a equipe"]["texto"] == "2 aberto(s), 1 atendido(s) por vendedor"
    assert n["Voltaram depois da cutucada"]["texto"] == "1 de 1 cliente(s)"
    assert n["Custo de IA"]["valor"] == 0.5
    assert all(x["fonte"] for x in r["numeros"]) and r["nao_medido"]
    assert r["periodo"] == "01/12/2026 a 05/12/2026"


def test_relatorio_sem_dado_mostra_nao_medido(em_exp):
    a, b = em_exp
    n = {x["rotulo"]: x for x in relatorio(a, dia(2))["numeros"]}
    assert n["Tempo médio de resposta"] == {**n["Tempo médio de resposta"], "medido": False, "texto": "não medido"}
    assert n["Conversas"]["valor"] == 0
    assert relatorio(b, dia(2)) is None


# ------------------------------------------------------------ API do operador (contrato)

from app.api_operador.dependencias import CABECALHO_CSRF  # noqa: E402
from app.api_operador.main import PREFIXO  # noqa: E402
from tests.test_op1_api_operador import _cliente, _confere, _entrar, _operador  # noqa: E402


@pytest.fixture
def op():
    _operador(nome="Op Experiência")
    c = _cliente()
    c.headers[CABECALHO_CSRF] = _entrar(c).json()["csrf"]
    return c


def test_api_da_experiencia(op, duas):
    a, b = duas
    E = f"{PREFIXO}/lojas/{a}/experiencia"
    r = op.get(E)
    _confere(r, "/lojas/{loja_id}/experiencia")
    assert r.json()["situacao"] is None and r.json()["dias_padrao"] == 14
    r = op.post(E + "/iniciar", json={"dias": 10})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/experiencia/iniciar", "post")
    assert r.json()["situacao"]["texto"] == "Experiência: dia 1 de 10" and r.json()["situacao"]["pode_escolher"]
    assert op.post(E + "/iniciar", json={}).status_code == 422
    r = op.post(E + "/prorrogar", json={"dias": 4})
    _confere(r, "/lojas/{loja_id}/experiencia/prorrogar", "post")
    assert r.json()["situacao"]["dias"] == 14
    r = op.get(E + "/relatorio")
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/experiencia/relatorio")
    assert op.get(f"{PREFIXO}/lojas/{b}/experiencia/relatorio").status_code == 404
    assert op.get(f"{PREFIXO}/lojas/{b}/experiencia").json()["situacao"] is None
    r = op.post(E + "/encerrar", json={"dia": "2020-01-01", "hora": "10:00"})
    assert r.status_code == 422 and "agora em diante" in r.json()["mensagem"]
    r = op.post(E + "/converter")
    _confere(r, "/lojas/{loja_id}/experiencia/converter", "post")
    assert r.json()["situacao"]["estado"] == "convertida" and not r.json()["situacao"]["pode_escolher"]
    pessoas = {l for (l,) in conectar().execute(
        "SELECT pessoa FROM registro_acoes WHERE acao LIKE 'experiencia_%' AND loja_id = ?", (a,)).fetchall()}
    assert pessoas == {"Op Experiência"}


def test_api_sem_csrf_e_configuracao_da_experiencia(op, duas):
    a, _ = duas
    sem = _cliente()
    _entrar(sem)
    assert sem.post(f"{PREFIXO}/lojas/{a}/experiencia/iniciar", json={}).status_code == 403
    r = op.get(f"{PREFIXO}/lojas/{a}/configuracao/experiencia")
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/configuracao/{slug}")
    assert {c["chave"] for c in r.json()["campos"]} == {
        "experiencia.dias_padrao", "experiencia.cutucada", "experiencia.primeiro_toque", "experiencia.demais_toques",
        "experiencia.reativacao", "experiencia.pos_venda"}
    assert "experiencia" not in [x["slug"] for x in op.get(f"{PREFIXO}/lojas/{a}/configuracao").json()["assuntos"]]
