"""
M10 OB5 (acabamento antes do teste do Samuel; decisões do Samuel e do analista, 09/12/2026). Offline, LLM falso,
relógio fixo, duas lojas (a B nunca é afetada pela A).
 0. vendedor ativo no horário da equipe: o Léo espera (o caso do cenário c da JORNADA, reproduzido);
 1. modelos de mensagem sem artigo fixo antes do nome do assistente;
 2. fotos: singular/plural pela quantidade que SAIU;
 3. redator do relógio: o 1º toque não repete a oferta nem a estrutura da cutucada (1 nova tentativa; senão reserva);
 4. simulação: a frase pronta da ferramenta e a guarda que garante a taxa;
 5. ficha técnica só oferecida se o carro tiver ficha (a ferramenta diz);
 6. Meta falsa no formato da Meta real; resposta sem id = uma linha de aviso;
 7. uma experiência por loja;
 8. Visão geral: Encerrada fora dos cartões; sem comando de terminal;
 9. níveis da configuração.
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from pathlib import Path

import pytest
from langchain_core.messages import ToolMessage

from app import config_tela, lojas
from app import experiencia as ex
from app import vendedor_sumido as sumido
from app.lojas import criar_loja, salvar_config
from banco import conectar
from tests.test_etapa2_bloco3 import AGORA, EnviadorFalso, RedatorFalso, _conversa, _envios, _ligar, _rodar
from tests.test_m7b_ajustes import R, U, Grafo, _assumido, _fala, _turno, relogio_em, telegram  # noqa: F401
from tests.test_op5_experiencia import DIA_1, _no_ar

RAIZ = Path(__file__).resolve().parent.parent


def _sql(sql, args=()):
    c = conectar()
    try:
        cur = c.execute(sql, args)
        c.commit()
        return cur
    finally:
        c.close()


def _carro(loja_id, modelo="Onix", ficha=None):
    c = conectar()
    try:
        cur = c.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status, ficha) "
                        "VALUES (?, 'Chevrolet', ?, 2021, 45000, 'Prata', 'Manual', 72900, 'disponivel', ?)",
                        (loja_id, modelo, json.dumps(ficha) if ficha else None))
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


# ================================================================== 0. o caso do cenário c (JORNADA)
def test_cenario_c_vendedor_falou_ha_9_segundos_no_horario_o_leo_espera_e_volta_aos_30_min(relogio_em):
    """JORNADA (09/12): Bruno escreveu 11:45:51 (Recife), a cliente perguntou 11:46:00. Loja com a equipe o dia todo.
    No turno o Léo fica em silêncio; ele só responde o básico quando o relógio passa dos 30 min. A fala das 14:46:06 UTC
    da transcrição foi o ciclo de +31 min que o teste roda com o relógio SIMULADO (gravada com a hora real)."""
    from datetime import datetime, timezone
    recife = timezone(timedelta(hours=-3))
    salvar_config(1, {"atendimento.horario_humano": "00:00-23:59", "atendimento.dias_humano": [0, 1, 2, 3, 4, 5, 6]},
                  "teste")
    lojas.limpar_cache()
    b = criar_loja("Loja B OB5 c")
    lead = "5581955550901"
    _assumido(1, datetime(2026, 12, 9, 11, 45, 40, tzinfo=recife), lead=lead)
    _fala("vendedor", datetime(2026, 12, 9, 11, 45, 51, tzinfo=recife), "Oi Carla, aqui é o Bruno.", autor="Bruno",
          lead=lead)
    relogio_em(datetime(2026, 12, 9, 11, 46, 0, tzinfo=recife))
    grafo = Grafo("não devia sair")
    assert _turno("E aí, qual seria o valor?", grafo, lead=lead).silenciado and grafo.estados == []
    # a fala ficou gravada às 11:46 (relógio fixo do teste); o relógio cobre depois
    _sql("UPDATE mensagens SET criado_em = ? WHERE lead_id = ? AND direcao = 'cliente'",
         (U(datetime(2026, 12, 9, 11, 46, 0, tzinfo=recife)).strftime("%Y-%m-%d %H:%M:%S"), lead))
    chamadas = []
    loja = lojas.carregar_loja(1)
    inicio = U(datetime(2026, 12, 9, 11, 46, 0, tzinfo=recife))
    for minutos, esperado in ((5, 0), (11, 0), (21, 0), (29, 0), (31, 1)):
        r = sumido.cuidar_da_loja(loja, inicio + timedelta(minutes=minutos),
                                  responder=lambda *a: chamadas.append(a) or True)
        assert r["leo"] == esperado, (minutos, r)
    assert chamadas == [(1, "telegram", lead, "E aí, qual seria o valor?")]
    assert sumido.cuidar_da_loja(lojas.carregar_loja(b), inicio + timedelta(minutes=31),
                                 responder=lambda *a: pytest.fail("a loja B não tem nada"))["leo"] == 0


# ================================================================== 1. modelos sem artigo fixo
def test_nenhum_modelo_tem_artigo_fixo_antes_do_nome():
    arquivos = sorted((RAIZ / "segmentos").glob("*/modelos.json"))
    assert arquivos
    for arquivo in arquivos:
        for m in json.loads(arquivo.read_text(encoding="utf-8"))["modelos"]:
            assert "é o {" not in m["texto"] and "é a {" not in m["texto"], (arquivo.name, m["nome"])
    textos = [m["texto"] for m in json.loads((RAIZ / "segmentos/veiculos/modelos.json").read_text(encoding="utf-8"))["modelos"]]
    assert any(t.startswith("Oi! Aqui é {agente}, da {loja}.") for t in textos)        # os *_sem_nome também


# ================================================================== 2. fotos: singular/plural
def test_frase_da_foto_segue_a_quantidade_que_saiu():
    from app.envio_fotos import ajustar_numero_das_fotos as ajustar
    assert ajustar("Pronto, acabei de enviar as fotos do Corolla para você.", 1) == \
        "Pronto, acabei de enviar a foto do Corolla para você."
    assert ajustar("Seguem as fotos do Onix.", 1) == "Segue a foto do Onix."
    assert ajustar("Mandei algumas fotos do carro.", 1) == "Mandei uma foto do carro."
    assert ajustar("Pronto, enviei a foto do Onix.", 3) == "Pronto, enviei as fotos do Onix."
    # frase que não confirma envio fica como está
    assert ajustar("Enviei a foto. Quer ver mais fotos de outro carro?", 1) == \
        "Enviei a foto. Quer ver mais fotos de outro carro?"


def test_envio_de_1_foto_corrige_o_texto_e_o_historico():
    from app.envio_fotos import enviar_fotos_e_texto
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo) VALUES ('lf1', 1, 'telegram', 'leo', ?)",
         ("Pronto, acabei de enviar as fotos do Corolla para você.",))
    saiu = []

    async def foto(ref):
        return True

    async def texto(t):
        saiu.append(t)
    asyncio.run(enviar_fotos_e_texto(loja_id=1, lead_id="lf1", texto="Pronto, acabei de enviar as fotos do Corolla "
                                     "para você.", refs=["r1"], enviar_foto=foto, enviar_texto=texto))
    assert saiu == ["Pronto, acabei de enviar a foto do Corolla para você."]
    c = conectar()
    try:
        gravada = c.execute("SELECT conteudo FROM mensagens WHERE lead_id = 'lf1' AND direcao = 'leo'").fetchone()[0]
    finally:
        c.close()
    assert gravada == saiu[0]


def test_ferramenta_das_fotos_diz_a_quantidade_e_a_ficha(monkeypatch):
    import importlib
    ef = importlib.import_module("tools.enviar_fotos")      # o módulo (tools.enviar_fotos é também a ferramenta)
    from app.catalogo import Item
    sem = Item(id=1, nome="Chevrolet Onix 2021", dados={"id": 1, "ficha": None})
    com = Item(id=2, nome="Chevrolet Onix 2021", dados={"id": 2, "ficha": json.dumps({"versao": "LT"})})
    monkeypatch.setattr(ef, "_urls", lambda carro, loja_id: ["a"])
    texto, _ = ef._enviar(sem, 1)
    assert "Enviando 1 foto do" in texto and '"a foto"' in texto and "não ofereça ficha técnica" in texto
    monkeypatch.setattr(ef, "_urls", lambda carro, loja_id: ["a", "b"])
    texto, _ = ef._enviar(com, 1)
    assert "Enviando 2 fotos do" in texto and "ficha técnica" not in texto


# ================================================================== 3. redator do relógio x cutucada
CUTUCADA = "Quer que eu te envie as fotos do Onix ou prefere agendar uma visita para conhecer o carro de perto?"
PARECIDO = ("Olá Mário, tudo bem? Gostaria de ver as fotos do Onix ou prefere agendar uma visita para conhecer o carro "
            "aqui na loja?")
DIFERENTE = "Oi, Mário! O Onix prata continua disponível aqui na loja. Se quiser, dá para fazer um test-drive."


def test_semelhanca_com_a_cutucada():
    from app.filtro_remarketing import parecido_com_a_cutucada as parecido
    assert parecido(PARECIDO, CUTUCADA)                                   # o caso da JORNADA
    assert not parecido(DIFERENTE, CUTUCADA)
    assert not parecido("Oi, Mário! Ficou alguma dúvida sobre o Onix, como o consumo?", CUTUCADA)
    assert not parecido(PARECIDO, "")


class RedatorEmSequencia(RedatorFalso):
    def __init__(self, textos):
        super().__init__()
        self.textos, self.dados = list(textos), []

    def __call__(self, loja, lead_id, canal, toque, dados, historico):
        self.dados.append(dados)
        self.texto = self.textos[min(len(self.dados), len(self.textos)) - 1]
        return super().__call__(loja, lead_id, canal, toque, dados, historico)


def _cutucada(lead_id, loja_id=1, texto=CUTUCADA):
    _sql("INSERT INTO remarketing_cutucadas (loja_id, lead_id, canal, silencio_de, estado, texto, origem, criado_em) "
         "VALUES (?, ?, 'telegram', ?, 'enviado', ?, 'ia', ?)",
         (loja_id, lead_id, (AGORA - timedelta(hours=71)).strftime("%Y-%m-%d %H:%M:%S"), texto,
          (AGORA - timedelta(hours=71, minutes=-30)).strftime("%Y-%m-%d %H:%M:%S")))


def test_primeiro_toque_parecido_com_a_cutucada_escreve_de_novo_uma_vez():
    from app.jobs import remarketing as rmk
    _ligar()
    _conversa("901")
    _cutucada("901")
    red = RedatorEmSequencia([PARECIDO, DIFERENTE])
    _rodar(redator=red, enviador=EnviadorFalso())
    assert len(red.dados) == 2
    assert red.dados[0]["cutucada"] == CUTUCADA and "cutucada_parecida" not in red.dados[0]
    assert red.dados[1]["cutucada_parecida"] == PARECIDO
    assert json.loads(_envios()[0]["contexto"])["texto"] == DIFERENTE
    prompt = rmk._prompt_redator(lojas.carregar_loja(1), 1, {**red.dados[1], "nome": "", "interesse": "",
                                                            "carro": None}, [])
    assert CUTUCADA in prompt and "NÃO repita a oferta" in prompt and "parecida demais" in prompt


def test_primeiro_toque_ainda_parecido_usa_o_texto_reserva():
    _ligar()
    _conversa("902")
    _cutucada("902")
    red = RedatorEmSequencia([PARECIDO, PARECIDO])
    _rodar(redator=red, enviador=EnviadorFalso())
    assert len(red.dados) == 2
    e = _envios()[0]
    assert e["origem"] == "reserva" if "origem" in e else True
    assert json.loads(e["contexto"])["texto"] != PARECIDO


def test_sem_cutucada_o_redator_escreve_uma_vez_e_a_loja_b_nao_ve_a_da_a():
    b = criar_loja("Loja B OB5 cutucada")
    _ligar()
    _ligar(b)
    _conversa("903")
    _conversa("903", loja_id=b)
    _cutucada("903")                                     # só na loja A
    red = RedatorEmSequencia([DIFERENTE])
    _rodar(redator=red, enviador=EnviadorFalso())
    por_loja = {d.get("cutucada", "") for d in red.dados}
    assert CUTUCADA in por_loja and "" in por_loja       # a B escreveu sem a cutucada da A


# ================================================================== 4. simulação: frase pronta e taxa
def test_simulacao_devolve_a_frase_pronta_e_a_guarda_poe_a_taxa():
    from app.core.pos_processamento import Contexto, taxa_da_simulacao
    from tools.simular_financiamento import MARCA_FRASE_PRONTA, frase_pronta_do_turno, simular_financiamento
    b = criar_loja("Loja B OB5 taxa")
    salvar_config(1, {"financiamento.taxa_mensal": 0.0199}, "teste")
    lojas.limpar_cache()
    saida = simular_financiamento.func(94900, 20000, 48, loja_id=1)
    assert MARCA_FRASE_PRONTA in saida
    frase, taxa = frase_pronta_do_turno([saida])
    assert taxa == "1,99%"
    assert "R$ 74.900,00" in frase and "48 parcelas" in frase and "1,99% ao mês" in frase and "estimativa" in frase
    assert "R$ 2.436,91" in frase                                         # Tabela Price, como antes
    assert "taxa cadastrada" in simular_financiamento.func(94900, 20000, 48, loja_id=b) or \
        MARCA_FRASE_PRONTA not in simular_financiamento.func(94900, 20000, 48, loja_id=b)   # B sem taxa: não simula

    def contexto(resposta):
        return Contexto(loja_id=1, canal="telegram", lead_id="x", texto="simula", mensagens=[], rotulo="[t]",
                        resposta=resposta, midias=[], handoff=False, ferramentas=[],
                        do_turno=[ToolMessage(content=saida, name="simular_financiamento", tool_call_id="s1")])
    c = contexto("A parcela fica em torno de R$ 2.436,91.\n\nQuer agendar uma visita?")
    taxa_da_simulacao(c)
    partes = c.resposta.split("\n\n")
    assert partes[1] == frase and partes[-1] == "Quer agendar uma visita?" and "guarda_taxa" in c.ferramentas
    c = contexto("Com a taxa de 1,99% ao mês, a parcela fica em torno de R$ 2.436,91.")
    taxa_da_simulacao(c)
    assert c.resposta == "Com a taxa de 1,99% ao mês, a parcela fica em torno de R$ 2.436,91." and not c.ferramentas


# ================================================================== 5. ficha técnica só com ficha
def test_ferramentas_dizem_quando_o_carro_nao_tem_ficha():
    from segmentos.veiculos.consultar_estoque import consultar_estoque
    from segmentos.veiculos.detalhes_veiculo import detalhes_veiculo
    b = criar_loja("Loja B OB5 ficha")
    sem = _carro(1, "Onix")
    com = _carro(b, "Onix", ficha={"versao": "LT 1.0", "ipva_pago": True})
    assert "não ofereça ficha técnica" in consultar_estoque.func(modelo="Onix", loja_id=1)
    assert "não ofereça ficha técnica" in detalhes_veiculo.func(id_veiculo=sem, loja_id=1)
    texto_b = consultar_estoque.func(modelo="Onix", loja_id=b)
    assert "não ofereça ficha técnica" not in texto_b and "Versão: LT 1.0" in texto_b
    assert "não ofereça ficha técnica" not in detalhes_veiculo.func(id_veiculo=com, loja_id=b)


# ================================================================== 6. Meta falsa e resposta sem id
def test_meta_falsa_responde_no_formato_da_meta_real():
    from fastapi.testclient import TestClient
    from tests.meta_falsa import MetaFalsa
    meta = MetaFalsa()
    cliente = TestClient(meta.app)
    wa = cliente.post("/v21.0/123/messages", json={"messaging_product": "whatsapp", "to": "5581999990000",
                                                   "type": "text", "text": {"body": "oi"}}).json()
    assert wa["messages"][0]["id"].startswith("wamid.") and wa["contacts"][0]["wa_id"] == "5581999990000"
    ig = cliente.post("/v21.0/456/messages", json={"recipient": {"id": "999"}, "message": {"text": "oi"}}).json()
    assert ig["message_id"] and ig["recipient_id"] == "999"                  # Instagram: o formato dele


def test_whatsapp_guarda_o_id_e_sem_id_da_uma_linha_de_aviso(caplog):
    from app.api.enviar_whatsapp import _id_da_mensagem

    class Resposta:
        def __init__(self, corpo):
            self.corpo = corpo

        def json(self):
            return self.corpo
    assert _id_da_mensagem(Resposta({"messages": [{"id": "wamid.X"}]})) == "wamid.X"
    with caplog.at_level(logging.WARNING):
        assert _id_da_mensagem(Resposta({"message_id": "y"})) == ""
    avisos = [r for r in caplog.records if "sem o id" in r.getMessage()]
    assert len(avisos) == 1 and avisos[0].exc_info is None and "\n" not in avisos[0].getMessage()


# ================================================================== 7. uma experiência por loja
@pytest.mark.parametrize("fim", ["converter", "encerrar"])
def test_nao_comeca_segunda_experiencia(fim):
    a, b = criar_loja("Loja Exp OB5 A"), criar_loja("Loja Exp OB5 B")
    for l in (a, b):
        _no_ar(l)
    lojas.limpar_cache()
    ex.iniciar(a, agora=DIA_1)
    if fim == "converter":
        ex.converter(a, agora=DIA_1 + timedelta(days=3))
    else:
        ex.encerrar(a, DIA_1 + timedelta(days=4), agora=DIA_1 + timedelta(days=3))
    with pytest.raises(ex.ExperienciaInvalida, match="já teve o período de experiência"):
        ex.iniciar(a, agora=DIA_1 + timedelta(days=5))
    assert ex.iniciar(b, agora=DIA_1 + timedelta(days=5))["estado"] == "em_andamento"      # a B começa normal


# ================================================================== 8. Visão geral
def test_cartoes_nao_contam_loja_encerrada_e_alerta_sem_comando():
    from app import visao_geral as vg
    from app import visao_operador
    a, b = criar_loja("Loja Vg OB5 A"), criar_loja("Loja Vg OB5 B")
    for l in (a, b):
        _no_ar(l)
    lojas.limpar_cache()
    antes = visao_operador.visao_geral(agora=DIA_1 + timedelta(days=3))["numeros"]
    ex.iniciar(a, agora=DIA_1)
    ex.encerrar(a, DIA_1 + timedelta(days=4), agora=DIA_1 + timedelta(days=3))
    depois = visao_operador.visao_geral(agora=DIA_1 + timedelta(days=3))["numeros"]
    assert depois["lojas"] == antes["lojas"] - 1 and depois["no_ar"] == antes["no_ar"] - 1
    [alerta] = vg.alertas([], {"relogio": {"nivel": vg.VERMELHO}})
    assert alerta["texto"].startswith("Relógio parado. Reinicie a peça 'relogio' no servidor.")
    assert "python" not in alerta["texto"] and "-m" not in alerta["texto"]


# ================================================================== 9. níveis
def test_niveis_avancados_do_item_9():
    for chave in ("handoff.reaviso_min", "handoff.gestor_min", "custos.teto_diario_llm", "dados.retencao_dias"):
        assert config_tela.NIVEL_DO_CAMPO[chave] == config_tela.AVANCADO, chave
    assert config_tela.texto_confirmar("Atendimento") == config_tela.texto_confirmar(config_tela.PLANO_E_LIMITES) \
        == "Confirmado com a loja"
