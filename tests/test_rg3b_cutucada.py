"""
RG3b (Maratona 5): cutucada e 1º toque com bom senso. OFFLINE: redatores falsos, envio falso, relógio
fixo, WhatsApp, duas lojas. Decisão do Samuel: "O Léo é um vendedor 24 h. Cliente que para de responder
recebe uma cutucada rápida a qualquer hora; mensagem nova nunca começa depois das 20 h."
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import config_tela, lojas
from app.custos import Uso
from app.elegibilidade import avaliar
from app.estado_loja import colocar_no_ar
from app.jobs import cutucada as cut
from app.jobs import remarketing as rmk
from app.lojas import criar_loja
from app.relogio import para_banco
from app.resultado_envio import ResultadoEnvio
from banco import conectar

RECIFE = timezone(timedelta(hours=-3))
LEAD = "5581955550001"


def _sql(sql, args=()):
    c = conectar()
    c.execute(sql, args)
    c.commit()
    c.close()


def _ler(sql, args=()):
    c = conectar()
    try:
        return [dict(l) for l in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def R(dia, hora, minuto=0):
    """Hora de Recife (novembro de 2026: dia 4 = quarta, 7 = sábado, 8 = domingo, 9 = segunda)."""
    return datetime(2026, 11, dia, hora, minuto, tzinfo=RECIFE)


class Enviador:
    def __init__(self):
        self.textos, self.modelos = [], []

    async def texto(self, loja_id, canal, lead_id, texto):
        self.textos.append((loja_id, lead_id, texto))
        return ResultadoEnvio(ok=True, id_externo="x")

    async def modelo(self, loja_id, lead_id, modelo, valores):
        self.modelos.append((loja_id, lead_id, modelo.nome))
        return ResultadoEnvio(ok=True, id_externo="y")


DADOS_VISTOS = []


def redator_toque(loja, lead_id, canal, toque, dados, historico):
    DADOS_VISTOS.append(dados)
    if dados.get("bom_dia"):
        quando = dados.get("quando_foi") or "mais cedo"
        return f"Bom dia, Ana! {quando.capitalize()} você perguntou do Civic. Quer marcar uma visita para ver de perto?", Uso(100, 20, 0)
    return "Conseguiu pensar no Civic? Se quiser, marco uma visita para você ver de perto.", Uso(100, 20, 0)


def redator_cutucada(loja, lead_id, canal, dados, historico):
    return "Quer que eu te mande mais fotos do Civic?", Uso(80, 10, 0)


def _ligar(loja_id=1, **extra):
    colocar_no_ar(loja_id)
    lojas.salvar_config(loja_id, {"modulos.remarketing": True, "remarketing.limite_mensal": 100, **extra}, "teste")
    from app.templates import registrar_status
    for nome in ("retomada_geral", "retomada_interesse", "retomada_alternativa"):
        registrar_status(loja_id, nome, "aprovado")


def _fala(direcao, quando, texto="x", lead=LEAD, loja_id=1, autor=None):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, autor, criado_em) "
         "VALUES (?, ?, 'whatsapp', ?, ?, ?, ?)", (lead, loja_id, direcao, texto, autor, para_banco(quando.astimezone(timezone.utc))))


def _conversa(fim, cliente="Tem o Civic 2019 ainda?", leo="Tem sim! Quer que eu te mande fotos?", lead=LEAD, loja_id=1):
    """A conversa termina em 'fim' com a fala do Léo (o cliente falou 1 min antes)."""
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, ?, 'Ana') ON CONFLICT DO NOTHING", (lead, loja_id))
    _fala("cliente", fim - timedelta(minutes=1), cliente, lead, loja_id)
    _fala("leo", fim, leo, lead, loja_id)


def _cutucar(quando, loja_id=1, redator=redator_cutucada, real=True):
    env = Enviador()
    t = cut.rodar_cutucadas(quando.astimezone(timezone.utc), envio_real=real, redator=redator, enviador=env,
                            lojas=[loja_id])
    return t, env


def _remarketing(quando, loja_id=1, redator=redator_toque):
    env = Enviador()
    rmk.rodar_remarketing(quando.astimezone(timezone.utc), envio_real=True, redator=redator, enviador=env,
                          lojas=[loja_id], pausa_s=0)
    return env


def _cutucadas(lead=LEAD):
    return _ler("SELECT estado, texto, origem FROM remarketing_cutucadas WHERE lead_id = ? ORDER BY id", (lead,))


def _proximo_toque(depois_de):
    d = avaliar(1, LEAD, "whatsapp", depois_de.astimezone(timezone.utc))
    assert d.motivo == "aguardando_intervalo", d
    return d.proximo_em.astimezone(RECIFE)


def _ciclo(conversa_fim, toque_esperado, *, janela=True, bom_dia=False, quando_foi=""):
    """Roda o ciclo inteiro: cutucada 5 min depois, 1º toque na hora esperada (nem 1 min antes)."""
    DADOS_VISTOS.clear()
    t, env = _cutucar(conversa_fim + timedelta(minutes=4))
    assert env.textos == []                                              # 4 min: cedo
    t, env = _cutucar(conversa_fim + timedelta(minutes=5))
    assert [x[2] for x in env.textos] == ["Quer que eu te mande mais fotos do Civic?"]
    assert _proximo_toque(conversa_fim + timedelta(minutes=6)) == toque_esperado
    assert _remarketing(toque_esperado - timedelta(minutes=1)).textos == []
    env = _remarketing(toque_esperado)
    if janela:
        assert len(env.textos) == 1 and env.modelos == []                # pelo redator
        texto = env.textos[0][2]
        assert texto.startswith("Bom dia") is bom_dia, texto
        assert DADOS_VISTOS[-1]["quando_foi"] == quando_foi
    else:
        assert env.modelos and env.textos == []
    return env


# ================================================================== os casos do pedido
def test_quarta_10h_cutucada_10h05_e_1o_toque_12h05_pelo_redator():
    _ligar()
    _conversa(R(4, 10))
    _ciclo(R(4, 10), R(4, 12, 5))


def test_sabado_13h_cutucada_13h05_e_1o_toque_15h05():
    _ligar()
    _conversa(R(7, 13))
    _ciclo(R(7, 13), R(7, 15, 5))


def test_sabado_19h_cutucada_19h05_e_1o_toque_domingo_9h_com_bom_dia():
    _ligar()
    _conversa(R(7, 19))
    _ciclo(R(7, 19), R(8, 9), bom_dia=True, quando_foi="ontem à noite")


def test_domingo_22h_cutucada_22h05_e_1o_toque_segunda_9h_com_bom_dia():
    _ligar()
    _conversa(R(8, 22))
    _ciclo(R(8, 22), R(9, 9), bom_dia=True, quando_foi="ontem à noite")


def test_madrugada_2h_cutucada_2h05_e_1o_toque_9h_com_bom_dia_sem_ontem():
    _ligar()
    _conversa(R(5, 2))
    _ciclo(R(5, 2), R(5, 9), bom_dia=True, quando_foi="mais cedo")         # RG3c: era "de madrugada"
    assert DADOS_VISTOS[-1]["pode_ontem"] is False


def test_cliente_volta_de_madrugada_o_1o_toque_antigo_cai_e_o_ciclo_recomeca():
    _ligar()
    _conversa(R(4, 21))
    _cutucar(R(4, 21, 5))
    assert _proximo_toque(R(4, 21, 6)) == R(5, 9)                       # o 1º toque de antes: quinta 9h
    _fala("cliente", R(5, 0, 30), "Ainda tem o Civic?")                    # o cliente volta 00:30
    assert avaliar(1, LEAD, "whatsapp", R(5, 0, 30).astimezone(timezone.utc)).elegivel is False
    _fala("leo", R(5, 0, 31), "Tem sim! Quer marcar uma visita?")         # o Léo atende normalmente
    t, env = _cutucar(R(5, 0, 36))                                         # silêncio novo: cutucada nova
    assert len(env.textos) == 1 and len(_cutucadas()) == 2
    assert _remarketing(R(5, 8, 59)).textos == []
    DADOS_VISTOS.clear()
    env = _remarketing(R(5, 9))                                            # o ciclo novo (base 00:36)
    assert len(env.textos) == 1 and DADOS_VISTOS[-1]["quando_foi"] == "mais cedo"
    assert "ontem" not in env.textos[0][2].lower()                        # a conversa agora é de hoje


def test_vou_pensar_nao_tem_cutucada_e_o_1o_toque_sai_em_2h():
    _ligar()
    _conversa(R(4, 10), cliente="Vou pensar e te falo", leo="Tranquilo, Ana. O Civic é uma ótima escolha.")
    t, env = _cutucar(R(4, 10, 5))
    assert env.textos == [] and _cutucadas() == []
    assert cut.avaliar_cutucada(lojas.carregar_loja(1), LEAD, "whatsapp", R(4, 10, 5)).motivo == "cliente_encerrou"
    assert _proximo_toque(R(4, 10, 6)) == R(4, 12)                       # 2 h da última fala do Léo
    assert len(_remarketing(R(4, 12)).textos) == 1


def test_vou_pensar_de_noite_respeita_a_faixa():
    _ligar()
    _conversa(R(4, 19, 30), cliente="obrigado, vou pensar", leo="Combinado, Ana.")
    assert _cutucar(R(4, 19, 35))[1].textos == []
    assert _proximo_toque(R(4, 19, 36)) == R(5, 9)                       # 21:30 já é fora: 09:00


@pytest.mark.parametrize("fala", ["valeu", "Obrigada!", "depois te falo", "vou ver com meu marido e te aviso",
                                  "Ok, até amanhã", "deixa eu pensar"])
def test_encerramentos_do_cliente(fala):
    assert cut.cliente_encerrou(fala)


@pytest.mark.parametrize("fala", ["Tem o Civic 2019?", "Qual o km?", "Aceita troca?", "quero ver fotos"])
def test_nao_e_encerramento(fala):
    assert not cut.cliente_encerrou(fala)


def test_despedida_do_leo_nao_tem_cutucada():
    _ligar()
    _conversa(R(4, 10), cliente="Qual o km do Civic?", leo="São 50 mil km. Qualquer coisa é só me chamar!")
    assert _cutucar(R(4, 10, 5))[1].textos == []
    assert cut.avaliar_cutucada(lojas.carregar_loja(1), LEAD, "whatsapp", R(4, 10, 5)).motivo == "leo_se_despediu"


def test_chamado_aberto_nada_sai():
    _ligar()
    _conversa(R(4, 10))
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, estado) VALUES (1, ?, 'visita', 'aguardando_humano')", (LEAD,))
    assert _cutucar(R(4, 10, 5))[1].textos == []
    env = _remarketing(R(4, 12, 5))
    assert env.textos == [] and env.modelos == []


def test_loja_em_sombra_nada_sai():
    _ligar(modo_sombra=True)
    _conversa(R(4, 10))
    t, env = _cutucar(R(4, 10, 5))
    assert env.textos == [] and _cutucadas() == []
    env = _remarketing(R(4, 12, 5))
    assert env.textos == [] and env.modelos == []


def test_loja_pausada_e_modulo_desligado_nada_sai():
    from app.pausa import pausar
    _ligar()
    _conversa(R(4, 10))
    lojas.salvar_config(1, {"modulos.remarketing": False}, "teste")
    assert _cutucar(R(4, 10, 5))[1].textos == []
    lojas.salvar_config(1, {"modulos.remarketing": True}, "teste")
    pausar(1, usuario="Teste", papel="operador", motivo="teste")
    assert _cutucar(R(4, 10, 6))[1].textos == []


def test_pediu_para_nao_ser_procurado_ou_sem_interesse():
    from app.interesse import registrar_situacao
    _ligar()
    _conversa(R(4, 10))
    registrar_situacao(1, LEAD, "sem_interesse", motivo="teste")
    assert _cutucar(R(4, 10, 5))[1].textos == []


def test_cutucada_nao_sai_duas_vezes_no_mesmo_silencio():
    _ligar()
    _conversa(R(4, 10))
    for minuto in (5, 6, 7, 30, 59):
        _cutucar(R(4, 10, minuto))
    assert len(_cutucadas()) == 1
    # nem depois do 1º toque (a última fala do Léo passa a ser uma retomada automática)
    _remarketing(R(4, 12, 5))
    _cutucar(R(4, 12, 10))
    assert len(_cutucadas()) == 1


def test_ontem_nunca_aparece_quando_a_conversa_foi_no_mesmo_dia():
    """O redator (falso) insiste em "ontem": no mesmo dia a guarda barra e sai o texto reserva."""
    def teimoso(loja, lead_id, canal, toque, dados, historico):
        return "Bom dia, Ana! Ontem você perguntou do Civic. Quer marcar uma visita?", Uso(1, 1, 0)
    _ligar()
    _conversa(R(5, 2))
    _cutucar(R(5, 2, 5))
    env = _remarketing(R(5, 9), redator=teimoso)
    texto = env.textos[0][2]
    assert "ontem" not in texto.lower() and texto.startswith("Bom dia, Ana!")
    _conversa(R(4, 10), lead="5581955550002")                         # e de tarde, nada de "Bom dia"
    env = _remarketing(R(4, 12, 5), redator=teimoso)
    assert [t for _, l, t in env.textos if l == "5581955550002"][0].startswith("Oi, Ana!")


def test_bom_dia_so_de_manha_e_ontem_so_se_foi_ontem():
    loja = lojas.carregar_loja(1)
    utc = lambda x: x.astimezone(timezone.utc)
    assert rmk.contexto_do_dia(loja, utc(R(7, 19, 5)), 1, utc(R(8, 9))) == \
        {"bom_dia": True, "quando_foi": "ontem à noite", "pode_ontem": True}
    assert rmk.contexto_do_dia(loja, utc(R(5, 2, 5)), 1, utc(R(5, 9))) == \
        {"bom_dia": True, "quando_foi": "mais cedo", "pode_ontem": False}
    assert rmk.contexto_do_dia(loja, utc(R(4, 10, 5)), 1, utc(R(4, 12, 5)))["bom_dia"] is False
    assert rmk.contexto_do_dia(loja, utc(R(7, 19, 5)), 2, utc(R(8, 9)))["bom_dia"] is False     # só o 1º toque
    assert rmk.contexto_do_dia(loja, utc(R(5, 19, 5)), 1, utc(R(7, 9)))["bom_dia"] is False     # só a manhã SEGUINTE
    dados = {"bom_dia": False, "pode_ontem": False}
    assert not rmk.respeita_o_dia("Bom dia! Tudo certo?", dados, 15)
    assert not rmk.respeita_o_dia("Oi! Ontem você viu o Civic.", dados, 15)
    assert rmk.respeita_o_dia("Oi! Conseguiu pensar no Civic?", dados, 15)


# ================================================================== regras da cutucada
def test_cutucada_de_madrugada_sai():
    _ligar()
    _conversa(R(5, 3, 10))
    assert len(_cutucar(R(5, 3, 15))[1].textos) == 1


def test_cutucada_nao_conta_nos_toques_nem_nos_limites():
    _ligar(**{"remarketing.max_por_dia": 0})
    _conversa(R(4, 10))
    assert len(_cutucar(R(4, 10, 5))[1].textos) == 1                     # limite do dia 0: a cutucada sai
    assert _ler("SELECT COUNT(*) AS n FROM remarketing_envios") == [{"n": 0}]
    d = avaliar(1, LEAD, "whatsapp", R(4, 12, 5).astimezone(timezone.utc))
    assert d.toque == 1                                                   # o próximo ainda é o 1º toque
    from app.elegibilidade import enviados_no_mes
    assert enviados_no_mes(1, R(4, 12, 5)) == 0


def test_cutucada_fica_na_conversa_e_no_custo():
    _ligar()
    _conversa(R(4, 10))
    _cutucar(R(4, 10, 5))
    assert _ler("SELECT autor, conteudo FROM mensagens WHERE lead_id = ? AND autor = 'cutucada'", (LEAD,)) == \
        [{"autor": "cutucada", "conteudo": "Quer que eu te mande mais fotos do Civic?"}]
    assert _ler("SELECT tipo FROM uso_custos WHERE lead_id = ?", (LEAD,)) == [{"tipo": "cutucada"}]


def test_simulacao_grava_simulado_e_nao_envia():
    _ligar()
    _conversa(R(4, 10))
    t, env = _cutucar(R(4, 10, 5), real=False)
    assert env.textos == [] and t["simulado"] == 1
    assert _cutucadas()[0]["estado"] == "simulado"
    assert _ler("SELECT COUNT(*) AS n FROM mensagens WHERE autor = 'cutucada'") == [{"n": 0}]
    assert _proximo_toque(R(4, 10, 6)) == R(4, 12, 5)                    # a simulada também conta


def test_janela_fechada_nunca_vai_por_modelo():
    _ligar()
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, 1, 'Ana')", (LEAD,))
    _fala("cliente", R(3, 9), "Tem o Civic?")
    _fala("leo", R(4, 10), "Tem sim! Quer ver fotos?")                   # 25 h depois da fala do cliente
    t, env = _cutucar(R(4, 10, 5))
    assert env.textos == [] and env.modelos == []


def test_atrasada_nao_sai():
    _ligar()
    _conversa(R(4, 10))
    assert _cutucar(R(4, 11, 10))[1].textos == []                        # 1 h 10 depois: não é mais rápida


def test_so_depois_de_fala_de_conversa_do_leo():
    _ligar()
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, 1, 'Ana')", (LEAD,))
    _fala("cliente", R(4, 9), "Oi")
    _fala("leo", R(4, 10), "Oi, Ana! Como está o carro?", autor="pos_venda")
    assert _cutucar(R(4, 10, 5))[1].textos == []


def test_cliente_escrevendo_trava_ocupada_nao_sai(monkeypatch):
    import app.redis_lock as trava
    _ligar()
    _conversa(R(4, 10))
    monkeypatch.setattr(trava, "adquirir_lock_sincrono", lambda *a, **k: None)
    t, env = _cutucar(R(4, 10, 5))
    assert env.textos == [] and t["pulado"] == 1 and _cutucadas() == []


@pytest.mark.parametrize("bruto", [
    "Você sumiu? Ainda tem interesse no Civic?",
    "Está aí? Posso te ajudar com o Civic?",
    "Vi que você não me respondeu, quer ver o Civic?",
    "Oi, Ana! Quer ver o Civic?",                                 # cumprimento de novo
    "Faço o Civic por R$ 50.000 para você, quer?",                # preço inventado
    "Chegou um Civic novinho, quer ver?",                         # fato inventado
    "Separei o Civic para você, quer ver?",                       # promessa
    "Quer ver o Civic? 🚗",                                       # emoji (sai sem ele)
    "Quer ver o Civic? Posso mandar fotos. Também marco visita.",  # mais de uma frase
    "Quer ver o Civic? " + "x" * 200,                             # longa
])
def test_guardas_da_cutucada(bruto):
    limpo = cut.limpar_cutucada(bruto, set())
    assert limpo == "" or limpo == "Quer ver o Civic?", limpo


def test_guarda_barrou_sai_o_reserva():
    _ligar()
    _conversa(R(4, 10))
    t, env = _cutucar(R(4, 10, 5), redator=lambda *a: ("Você sumiu?", Uso(1, 1, 0)))
    assert env.textos[0][2] == cut.texto_reserva_cutucada(rmk._dados_do_lead(1, LEAD))
    assert _cutucadas()[0]["origem"] == "reserva"


def test_reservas_da_cutucada_passam_nas_guardas():
    for dados in ({"carro": "Honda Civic 2019", "carro_disponivel": True, "alternativa": ""},
                  {"carro": "Honda Civic 2019", "carro_disponivel": False, "alternativa": "Toyota Corolla 2021"},
                  {"carro": "", "carro_disponivel": False, "alternativa": ""}):
        texto = cut.texto_reserva_cutucada(dados)
        assert cut.limpar_cutucada(texto, set()) == texto


def test_ia_falhou_sai_o_reserva():
    def quebrado(*a):
        raise RuntimeError("503")
    _ligar()
    _conversa(R(4, 10))
    t, env = _cutucar(R(4, 10, 5), redator=quebrado)
    assert len(env.textos) == 1 and _cutucadas()[0]["origem"] == "reserva"


def test_loja_b_nao_mexe_na_loja_a():
    b = criar_loja("Loja B Cutucada")
    _ligar(1)
    _ligar(b)
    _conversa(R(4, 10), lead="5581955550009", loja_id=b)
    assert _cutucar(R(4, 10, 5), loja_id=1)[1].textos == []
    assert len(_cutucar(R(4, 10, 5), loja_id=b)[1].textos) == 1


# ================================================================== configuração
def test_padroes_e_so_o_operador_mexe():
    loja = lojas.carregar_loja(1)
    assert (loja.get("remarketing.cutucada_min"), loja.get("remarketing.primeiro_toque_h"),
            loja.get("remarketing.faixa_inicio"), loja.get("remarketing.faixa_fim")) == (5, 2, 9, 20)
    chaves = {"remarketing.cutucada_min", "remarketing.primeiro_toque_h", "remarketing.faixa_inicio",
              "remarketing.faixa_fim"}
    assert chaves <= lojas.CHAVES_DO_OPERADOR
    assert chaves <= set(config_tela.CAMPOS_AVULSOS_DO_ASSUNTO[config_tela.PLANO_E_LIMITES])
    assert all(c.dono == "operador" for c in config_tela.CAMPOS if c.chave in chaves)


def test_faixa_e_prazos_configuraveis():
    _ligar(**{"remarketing.faixa_inicio": 8, "remarketing.faixa_fim": 22, "remarketing.cutucada_min": 10,
              "remarketing.primeiro_toque_h": 1})
    _conversa(R(4, 21))
    assert _cutucar(R(4, 21, 5))[1].textos == []
    assert len(_cutucar(R(4, 21, 10))[1].textos) == 1
    assert _proximo_toque(R(4, 21, 11)) == R(5, 8)                       # 22:10 já é fora da faixa 8-22


def test_segundo_e_terceiro_toques_nao_mudam():
    loja = lojas.carregar_loja(1)
    assert list(loja.get("remarketing.intervalos_h")) == [48, 48, 120]   # M7 (V1): 2º em 48 h, 3º em 120 h
    assert loja.get("remarketing.horario_envio") == "09:00-19:00"


def test_o_relogio_confere_a_cutucada_a_cada_ciclo():
    """A cutucada roda a cada volta do relógio (30 s), fora do 'a cada 5 min' do remarketing."""
    from app.jobs import runner
    fonte = Path(runner.__file__).read_text(encoding="utf-8")
    assert runner.INTERVALO_S == 30
    # OC1 (Maratona 8): a volta do relógio virou _rodar_trabalhos (um _um_trabalho por trabalho).
    antes = fonte.index('_um_trabalho("cutucada", rodar_cutucadas, vivo')
    assert antes < fonte.index('_na_vez(vezes["remarketing"], INTERVALO_REMARKETING_S)')
    inicio_da_linha = fonte.rindex("\n", 0, antes)
    linha_de_cima = fonte[fonte.rindex("\n", 0, inicio_da_linha):antes]
    assert "_na_vez" not in linha_de_cima
