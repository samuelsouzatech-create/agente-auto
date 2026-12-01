"""
Maratona 7, V3: vendedor sumido, chamado respondido e visita com data. OFFLINE, LLM falso, relógio
fixo, duas lojas (a loja B nunca enxerga a A). Terça 01/12/2026 (horário da equipe 09:00-18:00).

1. O Léo decide pela CONVERSA: a 1ª resposta pelo painel assume sozinha; cliente sem resposta de humano
   -> re-aviso 10, gestor 20, Léo com o básico em 30 (na hora fora do horário); vendedor fala por último
   -> cutucada e toques normais, citando a fala dele; vendedor escreve de novo -> silêncio e régua nova.
2. Visita com data: carência até o dia da visita; no dia seguinte às 10:00, "Conseguiu vir? Quer remarcar?".
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app import avisos, config, lojas, relogio
from app import vendedor_sumido as sumido
from app.custos import Uso
from app.elegibilidade import avaliar
from app.estado_loja import colocar_no_ar
from app.jobs import cutucada as cut
from app.jobs import remarketing as rmk
from app.lojas import criar_loja
from app.relogio import para_banco
from app.resultado_envio import ResultadoEnvio
from app.usuarios import criar_usuario
from banco import conectar

RECIFE = timezone(timedelta(hours=-3))
LEAD = "5581955550301"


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
    return datetime(2026, 12, dia, hora, minuto, tzinfo=RECIFE)


def U(dt):
    return dt.astimezone(timezone.utc)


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


@pytest.fixture
def relogio_em(monkeypatch):
    def fixar(quando):
        monkeypatch.setattr(relogio, "agora_utc", lambda: U(quando))
    return fixar


def _fala(direcao, quando, texto="x", lead=LEAD, loja_id=1, canal="telegram", autor=None):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, autor, criado_em) "
         "VALUES (?, ?, ?, ?, ?, ?, ?)", (lead, loja_id, canal, direcao, texto, autor, para_banco(U(quando))))


def _chamado(loja_id, estado, quando, vendedor="Carlos", lead=LEAD):
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, resumo, estado, criado_em, assumido_em, vendedor, avisado_em) "
         "VALUES (?, ?, 'desconto', 'quer desconto', ?, ?, ?, ?, ?)",
         (loja_id, lead, estado, para_banco(U(quando)),
          para_banco(U(quando)) if estado == "humano_assumiu" else None,
          vendedor if estado == "humano_assumiu" else None, para_banco(U(quando))))


def _equipe(loja_id=1):
    criar_usuario(loja_id, "Carlos", "vendedor", "11111")
    criar_usuario(loja_id, "Gerente", "gestor", "22222")


def _ligar(loja_id=1):
    colocar_no_ar(loja_id)
    lojas.salvar_config(loja_id, {"modulos.remarketing": True, "remarketing.limite_mensal": 1000,
                                  "remarketing.max_por_dia": 1000}, "teste", papel="operador")


class Grafo:
    def __init__(self, resposta):
        self.resposta, self.estados = resposta, []

    def invoke(self, entrada, config=None):
        self.estados.append(entrada)
        return {"messages": [HumanMessage(content=entrada["messages"][0].content), AIMessage(content=self.resposta)]}


def _turno(texto, grafo, loja_id=1, lead=LEAD):
    from app.core.turno import executar_turno
    return asyncio.run(executar_turno(loja_id, "telegram", lead, texto, grafo=grafo))


# ================================================================== 1a. resposta pelo painel assume sozinha
def test_primeira_resposta_pelo_painel_assume_sozinha_com_o_nome(monkeypatch):
    from app import envio_painel
    from app.api_painel.atender import AGUARDANDO
    from app.api_painel.conversa import fatos, motivo_para_nao_responder
    from app.handoff import estado_do_handoff, quem_assumiu

    async def falso(loja_id, canal, lead_id, texto):
        return True
    monkeypatch.setattr(envio_painel, "_despachar", falso)
    b = criar_loja("Loja B Painel V3")
    _fala("cliente", R(1, 10), "Faz um desconto?")
    _chamado(1, "aguardando_humano", R(1, 10, 1))
    _chamado(b, "aguardando_humano", R(1, 10, 1))
    f = fatos(1, LEAD)
    assert f["estado"] == AGUARDANDO
    janela = {"aberta": True, "explicacao": ""}
    assert motivo_para_nao_responder(f, janela, "Carlos", demo=False) is None   # ninguém precisa clicar
    from app.ator import como
    with como("Carlos", "cliente", "painel", 1):                         # a equipe da loja (papel "cliente" do ator)
        envio_painel.enviar_pelo_painel(1, "telegram", LEAD, "Oi, aqui é o Carlos. Vamos ver o desconto.", "Carlos")
    assert estado_do_handoff(LEAD, 1) == "humano_assumiu" and quem_assumiu(LEAD, 1) == "Carlos"
    depois = fatos(1, LEAD)
    assert depois["assumido_por"] == "Carlos"                           # aparece no painel
    assert estado_do_handoff(LEAD, b) == "aguardando_humano"            # a loja B não mudou
    with pytest.raises(envio_painel.EnvioRecusado), como("Ana", "cliente", "painel", 1):   # outro vendedor não
        envio_painel.enviar_pelo_painel(1, "telegram", LEAD, "oi", "Ana")


# ================================================================== 1b. cliente sem resposta de humano
def test_cliente_as_22h_o_leo_responde_na_hora_o_basico_sem_negociar(relogio_em, telegram):
    _equipe()
    relogio_em(R(1, 22))
    _fala("cliente", R(1, 17), "quanto vocês pagam no meu Gol na troca?")
    _chamado(1, "humano_assumiu", R(1, 17, 1))
    _fala("vendedor", R(1, 17, 30), "Vou ver a avaliação com o gerente.", autor="Carlos")
    grafo = Grafo("O Civic 2019 continua disponível.")
    r = _turno("e aí, quanto fica a troca? tem fotos do Civic?", grafo)
    assert not r.silenciado and r.texto
    assert grafo.estados[0]["vendedor_sumido"] is True                  # só o básico
    assert sumido.FRASE_PASSAR in r.texto                               # passa para quem está cuidando
    assert "sumiu" not in r.texto.lower() and "não respondeu" not in r.texto.lower()
    assert any(chat == "11111" and "respondeu o básico" in texto for chat, texto in telegram.enviados)
    assert _ler("SELECT estado, vendedor FROM handoffs WHERE loja_id = 1")[0] == \
        {"estado": "humano_assumiu", "vendedor": "Carlos"}             # o chamado continua com o vendedor


def test_modo_basico_sem_chamado_novo_e_sem_negociar():
    from app.core.agent import _so_o_basico
    from app.core.montagem import TEXTO_VENDEDOR_SUMIDO, ferramentas_da_loja, montar_prompt
    loja = lojas.carregar_loja(1)
    ferr = ferramentas_da_loja(loja)
    assert "acionar_handoff" not in [f.name for f in _so_o_basico({"vendedor_sumido": True}, ferr)]
    assert "acionar_handoff" in [f.name for f in _so_o_basico({}, ferr)]
    prompt = montar_prompt(loja, ferr, R(1, 22), vendedor_sumido=True)
    assert TEXTO_VENDEDOR_SUMIDO in prompt and "valor de troca" in TEXTO_VENDEDOR_SUMIDO
    assert "sumiu" in TEXTO_VENDEDOR_SUMIDO                              # a regra proíbe dizer isso
    assert TEXTO_VENDEDOR_SUMIDO not in montar_prompt(loja, ferr, R(1, 22))


def test_mesma_situacao_as_15h_reaviso_10_gestor_20_leo_30(relogio_em, telegram):
    _equipe()
    loja = lojas.carregar_loja(1)
    _fala("cliente", R(1, 14), "quero fechar o Civic")
    _chamado(1, "humano_assumiu", R(1, 14, 1))
    _fala("vendedor", R(1, 14, 30), "Te mando a proposta.", autor="Carlos")
    _fala("cliente", R(1, 15), "e a proposta?")
    respostas = []

    def responder(loja_id, canal, lead_id, texto):
        respostas.append(texto)
        _fala("leo", R(1, 15, 30), "Vou passar isso para quem está cuidando do seu atendimento.")
        return True

    assert sumido.cuidar_da_loja(loja, U(R(1, 15, 9)), responder=responder) == {"lembretes": 0, "gestor": 0, "leo": 0}
    assert sumido.cuidar_da_loja(loja, U(R(1, 15, 10)), responder=responder)["lembretes"] == 1
    assert [c for c, _ in telegram.enviados] == ["11111"]               # o vendedor que está cuidando
    assert sumido.cuidar_da_loja(loja, U(R(1, 15, 20)), responder=responder)["gestor"] == 1
    assert sumido.cuidar_da_loja(loja, U(R(1, 15, 29)), responder=responder)["leo"] == 0
    assert sumido.cuidar_da_loja(loja, U(R(1, 15, 30)), responder=responder)["leo"] == 1
    assert respostas == ["e a proposta?"]
    assert sumido.cuidar_da_loja(loja, U(R(1, 15, 40)), responder=responder) == {"lembretes": 0, "gestor": 0, "leo": 0}
    assert len([c for c, _ in telegram.enviados]) == 2                  # lembrete e gestor, uma vez cada


def test_vendedor_responde_dentro_dos_30_min_o_leo_nao_fala(relogio_em):
    _equipe()
    loja = lojas.carregar_loja(1)
    _fala("cliente", R(1, 15), "e a proposta?")
    _chamado(1, "humano_assumiu", R(1, 14))
    _fala("vendedor", R(1, 15, 20), "Te mando já a proposta pelo painel.", autor="Carlos")
    chamou = []
    r = sumido.cuidar_da_loja(loja, U(R(1, 15, 31)), responder=lambda *a: chamou.append(a) or True)
    assert chamou == [] and r["leo"] == 0
    assert sumido.vendedor_escreveu_depois_do_cliente(1, LEAD)
    relogio_em(R(1, 15, 21))
    grafo = Grafo("não deveria sair")
    assert _turno("ok, obrigado", grafo).silenciado                      # no horário: silêncio


def test_vendedor_assumiu_e_sumiu_o_leo_volta_com_o_basico(relogio_em):
    _equipe()
    loja = lojas.carregar_loja(1)
    b = criar_loja("Loja B Sumido")
    _chamado(1, "humano_assumiu", R(1, 9))                               # assumiu e nunca escreveu
    _chamado(b, "humano_assumiu", R(1, 9))
    _fala("cliente", R(1, 10), "tem fotos do Civic?")
    _fala("cliente", R(1, 10), "tem fotos do Civic?", loja_id=b)
    chamadas = []
    r = sumido.cuidar_da_loja(loja, U(R(1, 10, 30)), responder=lambda *a: chamadas.append(a) or True)
    assert r["leo"] == 1 and chamadas == [(1, "telegram", LEAD, "tem fotos do Civic?")]
    relogio_em(R(1, 10, 30))
    grafo = Grafo("Tenho sim. Quer que eu mande?")
    from app.core.turno import _turno as turno_sincrono
    res = turno_sincrono(1, "telegram", LEAD, "tem fotos do Civic?", grafo=grafo, vendedor_sumido=True, ja_gravada=True)
    assert res.texto and sumido.FRASE_PASSAR in res.texto and res.texto.endswith("?")
    assert len(_ler("SELECT id FROM mensagens WHERE loja_id = 1 AND direcao = 'cliente'")) == 1   # não regravou


def test_frase_de_passar_entra_antes_da_pergunta_final():
    assert sumido.com_a_frase_de_passar("Tenho sim. Quer ver as fotos?") == \
        f"Tenho sim. {sumido.FRASE_PASSAR} Quer ver as fotos?"
    assert sumido.com_a_frase_de_passar("O pessoal da equipe confirma.") == "O pessoal da equipe confirma."


# ================================================================== 1c. vendedor fala por último
def test_vendedor_fala_por_ultimo_cutucada_e_1o_toque_citando_a_fala(relogio_em):
    _ligar()
    loja = lojas.carregar_loja(1)
    _fala("cliente", R(1, 14), "quanto fica o Civic à vista?")
    _chamado(1, "humano_assumiu", R(1, 14, 1), vendedor="João")
    _fala("vendedor", R(1, 14, 10), "Consigo fazer por 95 mil à vista.", autor="João")
    assert not cut.avaliar_cutucada(loja, LEAD, "telegram", U(R(1, 14, 14))).pode          # cedo
    d = cut.avaliar_cutucada(loja, LEAD, "telegram", U(R(1, 14, 15)))
    assert d.pode and d.vendedor == "João"
    dados = {**rmk._dados_do_lead(1, LEAD), "vendedor_por_ultimo": "João"}
    assert "a proposta que João te passou" in cut._prompt_cutucada(loja, dados, rmk._historico(1, LEAD, "telegram"))
    # o Léo não repete o valor que só o vendedor deu
    texto = cut.processar(loja, d, U(R(1, 14, 15)), real=False,
                          redator=lambda *a: ("Quer fechar nos R$ 95.000 que o João te passou?", Uso()), enviador=None)
    assert texto == "simulado"
    gravada = _ler("SELECT texto, origem FROM remarketing_cutucadas WHERE loja_id = 1")[0]
    assert "95" not in gravada["texto"] and gravada["origem"] == "reserva"
    # 1º toque: 2 h depois (da fala do vendedor ou da cutucada), sem carência e sem "com_vendedor"
    assert avaliar(1, LEAD, "telegram", U(R(1, 16, 0))).motivo == "aguardando_intervalo"
    d1 = avaliar(1, LEAD, "telegram", U(R(1, 16, 16)))
    assert d1.elegivel and d1.toque == 1
    prompt = rmk._prompt_redator(loja, 1, rmk._dados_do_lead(1, LEAD), rmk._historico(1, LEAD, "telegram"))
    assert "a proposta que João te passou" in prompt and "NUNCA repita valor" in prompt


def test_vendedor_escreve_de_novo_o_leo_volta_ao_silencio_e_a_regua_recomeca():
    _ligar()
    loja = lojas.carregar_loja(1)
    _fala("cliente", R(1, 14), "quanto fica?")
    _chamado(1, "humano_assumiu", R(1, 14, 1), vendedor="João")
    _fala("vendedor", R(1, 14, 10), "Te passo já.", autor="João")
    _fala("cliente", R(1, 14, 12), "ok")
    assert cut.avaliar_cutucada(loja, LEAD, "telegram", U(R(1, 14, 13))).motivo == "cliente_falou_por_ultimo"
    assert avaliar(1, LEAD, "telegram", U(R(1, 14, 13))).motivo == "com_vendedor"
    _fala("vendedor", R(1, 14, 20), "Fica 98 mil.", autor="João")
    assert cut.avaliar_cutucada(loja, LEAD, "telegram", U(R(1, 14, 22))).motivo == "cedo"      # conta de 14:20
    assert cut.avaliar_cutucada(loja, LEAD, "telegram", U(R(1, 14, 25))).pode
    assert avaliar(1, LEAD, "telegram", U(R(1, 16, 15))).motivo == "aguardando_intervalo"     # 2 h de 14:20


def test_leo_por_ultimo_com_chamado_aberto_continua_parado():
    _ligar()
    loja = lojas.carregar_loja(1)
    _fala("cliente", R(1, 14), "faz desconto?")
    _chamado(1, "aguardando_humano", R(1, 14, 1))
    _fala("leo", R(1, 14, 1), "O pessoal da equipe vai falar com você por aqui.")
    assert cut.avaliar_cutucada(loja, LEAD, "telegram", U(R(1, 14, 7))).motivo == "vendedor_na_conversa"
    assert avaliar(1, LEAD, "telegram", U(R(1, 17))).motivo == "com_vendedor"


# ================================================================== 2. visita com data
def test_agendar_visita_grava_a_data_de_verdade(relogio_em):
    from tools.agendar_visita import agendar_visita
    relogio_em(R(1, 11))                                                 # terça
    b = criar_loja("Loja B Visita")
    texto = agendar_visita.func(nome_cliente="Ana", tipo="visita", data_hora="sábado às 10h",
                                lead_id=LEAD, loja_id=1)
    assert texto.startswith("Agendamento confirmado")
    linha = _ler("SELECT data_hora, data_marcada, remarcar_em FROM agendamentos WHERE loja_id = 1")[0]
    assert linha["data_marcada"] == "2026-12-05 13:00:00" and linha["remarcar_em"] is None
    assert "05/12" in linha["data_hora"]
    agendar_visita.func(nome_cliente="Ana", tipo="visita", data_hora="sexta às 15h", lead_id=LEAD, loja_id=1)
    assert _ler("SELECT data_marcada FROM agendamentos WHERE loja_id = 1")[0]["data_marcada"] == "2026-12-04 18:00:00"
    assert _ler("SELECT id FROM agendamentos WHERE loja_id = ?", (b,)) == []


def _visita(dia, hora, loja_id=1, lead=LEAD):
    _sql("INSERT INTO agendamentos (loja_id, lead_id, nome_cliente, tipo, data_hora, data_marcada, criado_em) "
         "VALUES (?, ?, 'Ana', 'visita', ?, ?, ?)",
         (loja_id, lead, f"{dia:02d}/12 às {hora}:00", para_banco(U(R(dia, hora))), para_banco(U(R(1, 11)))))


def test_visita_daqui_a_10_dias_nenhuma_retomada_antes_dela():
    _ligar()
    _fala("cliente", R(1, 10), "quero ver o Civic dia 11")
    _fala("leo", R(1, 10, 1), "Agendado para 11/12 às 10:00.")
    _visita(11, 10)
    for dia in range(1, 12):
        for hora in (9, 12, 19):
            d = avaliar(1, LEAD, "telegram", U(R(dia, hora)))
            assert not d.elegivel and d.motivo == "visita_marcada", (dia, hora, d.motivo)
    d = avaliar(1, LEAD, "telegram", U(R(12, 9, 59)))
    assert d.motivo == "visita_marcada" and d.proximo_em == U(R(12, 10))
    d = avaliar(1, LEAD, "telegram", U(R(12, 10)))
    assert d.elegivel and d.motivo == "visita_remarcar" and d.visita_id


class Enviador:
    def __init__(self):
        self.textos, self.modelos = [], []

    async def texto(self, loja_id, canal, lead_id, texto):
        self.textos.append(texto)
        return ResultadoEnvio(ok=True, id_externo="x")

    async def modelo(self, loja_id, lead_id, modelo, valores):
        self.modelos.append(modelo.nome)
        return ResultadoEnvio(ok=True, id_externo="y")


def test_dia_seguinte_a_visita_conseguiu_vir_quer_remarcar_pelo_redator_uma_vez():
    _ligar()
    _fala("cliente", R(5, 9), "vou passar aí hoje às 10h")
    _fala("leo", R(5, 9, 1), "Combinado, te espero às 10:00.")
    _visita(5, 10)
    vistos = []

    def redator(loja, lead_id, canal, toque, dados, historico):
        vistos.append(rmk._prompt_redator(loja, toque, dados, historico))
        return "Bom dia! Conseguiu vir? Quer remarcar?", Uso(10, 5, 0)     # RG3b: 1º toque da manhã

    env = Enviador()
    rmk.rodar_remarketing(U(R(6, 10)), envio_real=True, redator=redator, enviador=env, lojas=[1], pausa_s=0)
    assert env.textos == ["Bom dia! Conseguiu vir? Quer remarcar?"]
    assert "Conseguiu vir? Quer remarcar?" in vistos[0] and "05/12" in vistos[0]
    assert _ler("SELECT remarcar_em FROM agendamentos WHERE loja_id = 1")[0]["remarcar_em"]
    env2 = Enviador()
    rmk.rodar_remarketing(U(R(6, 12)), envio_real=True, redator=redator, enviador=env2, lojas=[1], pausa_s=0)
    assert env2.textos == []                                              # uma vez por visita


def test_visita_fora_da_janela_usa_o_modelo_visita_remarcar_sem_nome():
    _ligar()
    _fala("cliente", R(1, 9), "marca pra mim sábado 10h", canal="whatsapp")
    _fala("leo", R(1, 9, 1), "Agendado.", canal="whatsapp")
    _visita(5, 10)
    rmk.rodar_remarketing(U(R(6, 10)), envio_real=False, redator=lambda *a: ("x", Uso()), enviador=Enviador(),
                          lojas=[1], pausa_s=0)
    e = _ler("SELECT estado, modelo FROM remarketing_envios WHERE loja_id = 1")[0]
    assert (e["estado"], e["modelo"]) == ("simulado", "visita_remarcar_sem_nome")


def test_visita_com_venda_registrada_nao_pergunta():
    _ligar()
    _fala("cliente", R(1, 9), "sábado eu vou")
    _fala("leo", R(1, 9, 1), "Agendado.")
    _visita(5, 10)
    _sql("INSERT INTO resultados (loja_id, lead_id, resultado) VALUES (1, ?, 'comprou')", (LEAD,))
    assert avaliar(1, LEAD, "telegram", U(R(6, 10))).motivo == "ja_comprou"


def test_texto_reserva_e_modelo_da_visita():
    from app.templates import carregar_modelos
    loja = lojas.carregar_loja(1)
    texto = rmk._texto_reserva(loja, {"nome": "", "carro": "", "carro_disponivel": False, "alternativa": "",
                                      "visita_remarcar": "sábado, 05/12, às 10:00"}, 1)
    assert "Conseguiu vir" in texto and "remarcar" in texto
    modelos = carregar_modelos("veiculos")
    assert "{nome}" in modelos["visita_remarcar"].texto and "{nome}" not in modelos["visita_remarcar_sem_nome"].texto
