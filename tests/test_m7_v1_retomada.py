"""
Maratona 7, V1 (decisões do Samuel e do analista, 01/12/2026): retomada e simulação.
OFFLINE: redator falso, envio falso, avisos falsos, relógio fixo, duas lojas.
  1. "vou pensar" sem prazo NÃO vira pediu_tempo (1º toque em 2 h); com prazo, nada até a data; o
     pediu_tempo cai sozinho quando o cliente volta a escrever;
  2. chamado parado 48 h (sem mensagem de ninguém) fecha sozinho, avisa o gestor e o cliente volta ao ciclo;
  3. carro vendido sem parecido: retomada geral (redator sem carro / modelo retomada_geral);
  4. 2º toque 48 h depois do 1º; 3º 120 h depois do 2º;
  5. simulação só com a taxa cadastrada pela loja; entrada mínima e prazo máximo; continua na espera;
  6. guarda da troca aceita "equipe" depois da palavra avaliação.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app import avisos, config, interesse, lojas
from app.core import montagem
from app.custos import Uso
from app.elegibilidade import avaliar
from app.estado_loja import colocar_no_ar
from app.jobs import alertas
from app.jobs import remarketing as rmk
from app.lojas import criar_loja
from app.mensagens import salvar_mensagem
from app.ofertas import oferta_proibida
from app.relogio import para_banco
from app.resultado_envio import ResultadoEnvio
from app.usuarios import criar_usuario
from banco import conectar
from tools.registrar_interesse import registrar_interesse
from tools.simular_financiamento import simular_financiamento

RECIFE = timezone(timedelta(hours=-3))
LEAD = "5581955550001"
GESTOR = "77777"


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
    return datetime(2026, 11, dia, hora, minuto, tzinfo=RECIFE)


def U(dt):
    return dt.astimezone(timezone.utc)


class Enviador:
    def __init__(self):
        self.textos, self.modelos = [], []

    async def texto(self, loja_id, canal, lead_id, texto):
        self.textos.append((loja_id, lead_id, texto))
        return ResultadoEnvio(ok=True, id_externo="x")

    async def modelo(self, loja_id, lead_id, modelo, valores):
        self.modelos.append((loja_id, lead_id, modelo.nome, dict(valores)))
        return ResultadoEnvio(ok=True, id_externo="y")


class Redator:
    def __init__(self):
        self.dados = None

    def __call__(self, loja, lead_id, canal, toque, dados, historico):
        self.dados = dict(dados)
        return f"Quer que eu te ajude a achar uma opção no estoque? ({toque})", Uso(10, 5, 0)


class TelegramFalso:
    def __init__(self):
        self.enviados = []

    def __call__(self, chat_id, texto):
        self.enviados.append((str(chat_id), texto))
        return True, None


@pytest.fixture(autouse=True)
def telegram(monkeypatch):
    falso = TelegramFalso()
    monkeypatch.setattr(avisos, "_enviar", falso)
    monkeypatch.setattr(config, "TELEGRAM_AVISOS_OPERADOR_CHAT_ID", "99999")
    return falso


def _ligar(loja_id=1, **extra):
    colocar_no_ar(loja_id)
    lojas.salvar_config(loja_id, {"modulos.remarketing": True, "remarketing.limite_mensal": 1000,
                                  "remarketing.max_por_dia": 1000, **extra}, "teste", papel="operador")


def _fala(direcao, quando, texto="x", lead=LEAD, loja_id=1, canal="telegram"):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
         (lead, loja_id, canal, direcao, texto, para_banco(U(quando))))


def _rodar(quando, loja_id=1, redator=None, enviador=None):
    env = enviador or Enviador()
    rmk.rodar_remarketing(U(quando), envio_real=True, redator=redator or Redator(), enviador=env,
                          lojas=[loja_id], pausa_s=0)
    return [t for l, lead, t in env.textos] + [m for l, lead, m, v in env.modelos]


def _d(quando, lead=LEAD, loja_id=1):
    return avaliar(loja_id, lead, "telegram", U(quando))


# ================================================================== 1. "vou pensar"
def test_vou_pensar_sem_prazo_nao_registra_e_o_1o_toque_sai_em_2h():
    _ligar()
    _fala("cliente", R(3, 10), "Tem o Civic 2019?")
    _fala("leo", R(3, 10, 1), "Tem sim! Quer marcar uma visita?")
    _fala("cliente", R(3, 10, 5), "vou pensar")
    resposta = registrar_interesse.func(situacao="pediu_tempo", motivo="vou pensar", retomar_em_dias=0,
                                        lead_id=LEAD, loja_id=1, canal="telegram")
    _fala("leo", R(3, 10, 6), "Tranquilo, sem pressa.")
    assert interesse.situacao_do_lead(1, LEAD) is None                   # nada registrado
    assert "não anotei" in resposta.lower() and "sem pressionar" in resposta.lower()
    assert _rodar(R(3, 12, 5)) == []                                     # ainda não deu 2 h
    assert len(_rodar(R(3, 12, 7))) == 1                                 # 1º toque, 2 h depois (leve)


def test_me_chama_mes_que_vem_nada_ate_a_data():
    _ligar()
    _fala("cliente", R(3, 10), "Tem o Civic 2019?")
    _fala("leo", R(3, 10, 1), "Tem sim!")
    _fala("cliente", R(3, 10, 5), "me chama mês que vem")
    registrar_interesse.func(situacao="pediu_tempo", motivo="mês que vem", retomar_em_dias=30,
                             lead_id=LEAD, loja_id=1, canal="telegram")
    _fala("leo", R(3, 10, 6), "Combinado, te chamo mês que vem.")
    situacao = interesse.situacao_do_lead(1, LEAD)
    assert situacao["situacao"] == "pediu_tempo"
    assert situacao["retomar_em"] == (date.today() + timedelta(days=30)).isoformat()   # a data dele
    _sql("UPDATE situacao_lead SET retomar_em = '2026-12-03' WHERE lead_id = ?", (LEAD,))  # relógio fixo
    for dia in (3, 4, 10, 20, 30):
        assert _rodar(R(dia, 15)) == []
    assert _d(R(30, 15)).motivo == "pediu_tempo"
    d = avaliar(1, LEAD, "telegram", U(datetime(2026, 12, 3, 10, tzinfo=RECIFE)))
    assert d.motivo != "pediu_tempo"                                     # na data, volta a valer


def test_pediu_tempo_cai_quando_o_cliente_volta_a_escrever_e_some_ciclo_novo():
    _ligar()
    _fala("cliente", R(3, 10), "Tem o Civic?")
    _fala("leo", R(3, 10, 1), "Tem sim!")
    interesse.registrar_situacao(1, LEAD, "pediu_tempo", motivo="mês que vem", dias=30)
    assert _d(R(5, 15)).motivo == "pediu_tempo"
    salvar_mensagem(LEAD, "cliente", "e aí, ainda tem o Civic?", canal="telegram", loja_id=1)
    assert interesse.situacao_do_lead(1, LEAD) is None                   # caiu sozinho
    # o cliente some depois da resposta do Léo: ciclo novo (1º toque em 2 h)
    _sql("UPDATE mensagens SET criado_em = ? WHERE lead_id = ? AND conteudo = 'e aí, ainda tem o Civic?'",
         (para_banco(U(R(5, 10))), LEAD))
    _fala("leo", R(5, 10, 1), "Tem sim! Quer marcar uma visita?")
    d = _d(R(5, 12, 2))
    assert d.elegivel and d.toque == 1
    assert len(_rodar(R(5, 12, 2))) == 1


def test_pediu_tempo_de_outra_loja_nao_cai():
    _ligar()
    b = criar_loja("Loja B Tempo")
    interesse.registrar_situacao(b, LEAD, "pediu_tempo", motivo="mês que vem", dias=30)
    salvar_mensagem(LEAD, "cliente", "oi", canal="telegram", loja_id=1)
    assert interesse.situacao_do_lead(b, LEAD)["situacao"] == "pediu_tempo"


def test_sem_interesse_e_nao_contatar_nao_caem_quando_o_cliente_escreve():
    interesse.registrar_situacao(1, LEAD, "sem_interesse", motivo="comprou em outro lugar")
    interesse.registrar_situacao(1, "outro", "nao_contatar", motivo="pare")
    salvar_mensagem(LEAD, "cliente", "oi", canal="telegram", loja_id=1)
    salvar_mensagem("outro", "cliente", "oi", canal="telegram", loja_id=1)
    assert interesse.situacao_do_lead(1, LEAD)["situacao"] == "sem_interesse"
    assert interesse.situacao_do_lead(1, "outro")["situacao"] == "nao_contatar"


def test_prompt_e_ferramenta_falam_de_prazo():
    base = open("prompts/base.md", encoding="utf-8").read()
    assert "sem dizer quando" in base and "NÃO use registrar_interesse" in base
    assert "mês que vem" in base and "depois do dia 10" in base and "daqui a 15 dias" in base
    assert "retomar_em_dias" in registrar_interesse.description


# ================================================================== 2. chamado esquecido
def _handoff(loja_id, lead, criado, estado="aguardando_humano"):
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, resumo, estado, criado_em, assumido_em, vendedor) "
         "VALUES (?, ?, 'desconto', 'quer desconto', ?, ?, ?, ?)",
         (loja_id, lead, estado, para_banco(U(criado)),
          para_banco(U(criado)) if estado == "humano_assumiu" else None,
          "Carlos" if estado == "humano_assumiu" else None))
    return _ler("SELECT id FROM handoffs WHERE loja_id = ? AND lead_id = ? ORDER BY id DESC", (loja_id, lead))[0]["id"]


def _linha(hid):
    return _ler("SELECT * FROM handoffs WHERE id = ?", (hid,))[0]


@pytest.mark.parametrize("estado", ["aguardando_humano", "humano_assumiu"])
def test_chamado_parado_48h_fecha_sozinho_avisa_o_gestor_e_o_cliente_volta_ao_ciclo(telegram, estado):
    _ligar()
    criar_usuario(1, "Gerente", "gestor", GESTOR)
    _fala("cliente", R(3, 10), "Faz um desconto?")
    _fala("leo", R(3, 10, 1), "Vou passar para o pessoal da equipe.")
    hid = _handoff(1, LEAD, R(3, 10, 1), estado)
    assert _d(R(4, 15)).motivo == "com_vendedor"
    alertas.fechar_parados(U(R(5, 10)))                                  # 47 h 59 min
    assert _linha(hid)["estado"] == estado
    alertas.fechar_parados(U(R(5, 10, 2)))                               # 48 h
    linha = _linha(hid)
    assert linha["estado"] == "encerrado" and linha["encerrado_motivo"] == alertas.MOTIVO_PARADO
    assert [c for c, _ in telegram.enviados] == [GESTOR]
    assert "48 h" in telegram.enviados[0][1] and "fechado" in telegram.enviados[0][1].lower()
    d = _d(R(5, 10, 3))
    assert d.motivo != "com_vendedor" and d.motivo != "carencia"         # volta ao ciclo
    alertas.fechar_parados(U(R(5, 11)))
    assert len(telegram.enviados) == 1                                   # o aviso sai uma vez


def test_mensagem_de_qualquer_lado_renova_o_prazo_do_chamado():
    _ligar()
    _fala("cliente", R(3, 10), "Faz um desconto?")
    hid = _handoff(1, LEAD, R(3, 10, 1), "humano_assumiu")
    _fala("vendedor", R(4, 20), "Consigo ver amanhã com o gerente.")
    alertas.fechar_parados(U(R(5, 10, 2)))
    assert _linha(hid)["estado"] == "humano_assumiu"
    alertas.fechar_parados(U(R(6, 20, 1)))
    assert _linha(hid)["estado"] == "encerrado"


def test_prazo_do_chamado_parado_e_da_loja_e_so_do_operador():
    b = criar_loja("Loja B Parado")
    lojas.salvar_config(b, {"handoff.fechar_parado_h": 72}, "teste", papel="operador")
    assert lojas.dono_da_chave("handoff.fechar_parado_h") == "operador"
    hid_a = _handoff(1, LEAD, R(3, 10))
    hid_b = _handoff(b, LEAD, R(3, 10))
    alertas.fechar_parados(U(R(5, 10, 1)))
    assert _linha(hid_a)["estado"] == "encerrado"
    assert _linha(hid_b)["estado"] == "aguardando_humano"                 # 72 h na loja B
    alertas.fechar_parados(U(R(6, 10, 1)))
    assert _linha(hid_b)["estado"] == "encerrado"


def test_chamado_parado_entra_no_ciclo_do_relogio():
    hid = _handoff(1, LEAD, R(3, 10))
    resultado = alertas.rodar_ciclo(U(R(5, 10, 2)))
    assert resultado["parados"] == 1 and _linha(hid)["estado"] == "encerrado"


def test_painel_do_dono_mostra_chamado_fechado_por_falta_de_resposta():
    """Retomada da V1: o cartão e a lista de clientes dizem que o chamado fechou por falta de resposta."""
    from app.painel_leitura import ROTULO_CHAMADO_PARADO, cartao_do_lead, etapas_dos_leads
    b = criar_loja("Loja B Painel Parado")
    _fala("cliente", R(3, 10), "Faz um desconto?")
    _fala("cliente", R(3, 10), "Faz um desconto?", loja_id=b)
    _handoff(1, LEAD, R(3, 10, 1))
    _handoff(b, LEAD, R(3, 10, 1))
    alertas.fechar_parados(U(R(5, 10, 2)))
    _sql("UPDATE handoffs SET estado = 'encerrado', encerrado_motivo = 'resolvido' WHERE loja_id = ?", (b,))
    agora = U(R(5, 10, 3))
    assert cartao_do_lead(1, LEAD, agora=agora)["etiqueta"] == ROTULO_CHAMADO_PARADO
    linha = [l for l in etapas_dos_leads(1, 30, agora=agora) if l["lead_id"] == LEAD][0]
    assert "falta de resposta da equipe" in linha["proximo_passo"]
    assert cartao_do_lead(b, LEAD, agora=agora)["etiqueta"] == ""           # loja B: fechado pela equipe
    _handoff(1, LEAD, R(5, 11))                                           # chamado novo: o rótulo sai
    assert cartao_do_lead(1, LEAD, agora=U(R(5, 11, 1)))["etiqueta"] == ""


# ================================================================== 3. carro vendido sem parecido
def _carro(marca, modelo, ano, preco, status="disponivel", loja_id=1):
    c = conectar()
    cur = c.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status) "
                    "VALUES (?, ?, ?, ?, 30000, 'Prata', 'Automático', ?, ?)",
                    (loja_id, marca, modelo, ano, preco, status))
    c.commit()
    c.close()
    return cur.lastrowid


def _interesse_vendido(lead, loja_id=1):
    carro = _carro("Toyota", "Corolla", 2021, 135000, "vendido", loja_id)
    _sql("INSERT INTO interesse_veiculo (loja_id, lead_id, veiculo_id) VALUES (?, ?, ?)", (loja_id, lead, carro))


def test_carro_vendido_sem_parecido_usa_a_retomada_geral_pelo_redator():
    _ligar()
    _fala("cliente", R(3, 10), "Tem o Corolla?")
    _fala("leo", R(3, 10, 1), "Tem sim!")
    _interesse_vendido(LEAD)
    red = Redator()
    textos = _rodar(R(3, 12, 2), redator=red)
    assert len(textos) == 1
    assert red.dados["carro"] == "" and red.dados["vendido_sem_parecido"] == "Toyota Corolla 2021"
    prompt = rmk._prompt_redator(lojas.carregar_loja(1), 1, red.dados, [])
    assert "já foi vendido" in prompt and "Toyota Corolla 2021" in prompt and "não ofereça" in prompt.lower()


def test_carro_vendido_sem_parecido_usa_o_modelo_retomada_geral_fora_da_janela():
    _ligar()
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, 1, 'Ana Souza')", (LEAD,))
    _fala("cliente", R(1, 10), "Tem o Corolla?", canal="whatsapp")
    _fala("leo", R(1, 10, 1), "Tem sim!", canal="whatsapp")
    _interesse_vendido(LEAD)
    env = Enviador()
    rmk.rodar_remarketing(U(R(3, 10)), envio_real=False, redator=Redator(), enviador=env, lojas=[1], pausa_s=0)
    e = _ler("SELECT estado, modelo, motivo_bloqueio FROM remarketing_envios WHERE lead_id = ?", (LEAD,))[0]
    assert (e["estado"], e["modelo"]) == ("simulado", "retomada_geral")


def test_texto_reserva_do_vendido_nao_oferece_o_carro_vendido():
    loja = lojas.carregar_loja(1)
    dados = {"nome": "", "carro": "", "carro_disponivel": False, "alternativa": "",
             "vendido_sem_parecido": "Toyota Corolla 2021"}
    for toque in (1, 2, 3):
        assert "Corolla" not in rmk._texto_reserva(loja, dados, toque)


# ================================================================== 4. 2º e 3º toques
def test_2o_toque_48h_depois_do_1o_e_3o_120h_depois_do_2o():
    _ligar()
    _fala("cliente", R(2, 9, 59), "Tem o Civic?")                         # segunda-feira
    _fala("leo", R(2, 10), "Tem sim! Quer marcar uma visita?")
    assert len(_rodar(R(2, 12))) == 1                                    # 1º (2 h)
    assert _rodar(R(4, 11, 59)) == []
    assert len(_rodar(R(4, 12))) == 1                                    # 2º: quarta, 48 h depois
    assert _rodar(R(9, 11, 59)) == []
    assert len(_rodar(R(9, 12))) == 1                                    # 3º: segunda, 120 h depois
    assert lojas.PADROES["remarketing"]["intervalos_h"] == [48, 48, 120]
    assert lojas.dono_da_chave("remarketing.intervalos_h") == "operador"


# ================================================================== 5. simulação
def _simular(loja_id, **kw):
    args = {"valor_carro": 80000, "entrada": 20000, "parcelas": 48, **kw}
    return simular_financiamento.func(loja_id=loja_id, **args)


def test_sem_taxa_cadastrada_nao_simula_e_orienta_a_passar_para_a_equipe():
    texto = _simular(1)
    assert "R$" not in texto and "1,9" not in texto and "x de" not in texto
    assert "acionar_handoff" in texto and "taxa" in texto.lower()


def test_com_taxa_cadastrada_simula_com_o_aviso_de_estimativa():
    b = criar_loja("Loja B Taxa")
    lojas.salvar_config(b, {"financiamento.taxa_mensal": 0.02}, "teste")
    texto = _simular(b)
    assert "Estimativa" in texto and "48x de aproximadamente" in texto
    assert "R$" not in _simular(1)                                       # a loja A continua sem taxa


def test_prazo_maior_que_o_maximo_e_recusado_e_entrada_abaixo_da_minima_avisa():
    lojas.salvar_config(1, {"financiamento.taxa_mensal": 0.02, "financiamento.prazo_maximo_meses": 48,
                            "financiamento.entrada_minima_pct": 30}, "teste")
    recusa = _simular(1, parcelas=60)
    assert "48" in recusa and "x de" not in recusa
    aviso = _simular(1, entrada=10000, parcelas=48)
    assert "30%" in aviso and "entrada mínima" in aviso.lower() and "x de aproximadamente" in aviso
    ok = _simular(1, entrada=30000, parcelas=36)
    assert "entrada mínima" not in ok.lower() and "36x de aproximadamente" in ok


def test_campos_novos_sao_opcionais_e_validados():
    loja = lojas.carregar_loja(1)
    assert loja.get("financiamento.entrada_minima_pct") is None
    assert loja.get("financiamento.prazo_maximo_meses") is None
    with pytest.raises(lojas.ConfigInvalida):
        lojas.salvar_config(1, {"financiamento.prazo_maximo_meses": 0}, "teste")
    with pytest.raises(lojas.ConfigInvalida):
        lojas.salvar_config(1, {"financiamento.entrada_minima_pct": 150}, "teste")
    from app import config_tela
    chaves = {c.chave for c in config_tela.CAMPOS if c.grupo == "Financiamento"}
    assert {"financiamento.entrada_minima_pct", "financiamento.prazo_maximo_meses"} <= chaves


def test_na_espera_do_vendedor_a_simulacao_continua_com_o_aviso_de_estimativa():
    assert "simular_financiamento" not in montagem.FERRAMENTAS_FORA_DA_ESPERA
    assert "simulação" in montagem.TEXTO_EM_ESPERA and "estimativa" in montagem.TEXTO_EM_ESPERA
    assert "Preço negociado, desconto, simulação" not in montagem.TEXTO_EM_ESPERA


def test_padrao_de_1_9_nao_e_mais_taxa():
    import tools.simular_financiamento as sf
    assert not hasattr(sf, "TAXA_PADRAO")


# ================================================================== 6. guarda da troca
@pytest.mark.parametrize("texto", [
    "Pode me passar também o modelo e a versão do seu Gol para eu adiantar a avaliação com a equipe?",
    "Pode me passar o modelo, ano e quilometragem dele para eu adiantar a avaliação com a equipe?",
    "Me passa o modelo e o ano do seu carro que eu adianto a avaliação para a equipe?",
    "Pode me passar o modelo, ano e quilometragem dele para eu adiantar para a equipe fazer a avaliação?",
])
def test_avaliacao_com_a_equipe_depois_passa(texto):
    assert oferta_proibida(texto) == ""


@pytest.mark.parametrize("texto", [
    "Pode me passar o modelo e a quilometragem do seu carro para eu fazer uma avaliação?",
    "Me manda o ano que eu avalio seu carro.",
    "Vou avaliar o seu carro e te passo com a equipe.",
    "Me passa o modelo que eu te digo quanto vale o seu carro.",
    "Faço a avaliação e já te dou o valor do seu carro com a equipe.",
])
def test_leo_avaliando_ou_dando_valor_continua_barrado(texto):
    assert oferta_proibida(texto) != ""
