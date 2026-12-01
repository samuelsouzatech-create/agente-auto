"""
RG3c (Maratona 6): decisões do analista sobre o RG3b. OFFLINE: redatores falsos, envio falso, relógio
fixo, duas lojas.
  1. o cliente que responde reabre o ciclo inteiro; freio de 6 toques por cliente em 30 dias;
  3. cutucada e toques só oferecem o que o Léo faz (simulação só com a taxa CADASTRADA pela loja);
  4. troca: o Léo nunca avalia ("para adiantar para a equipe fazer a avaliação");
  5. madrugada: "Mais cedo você perguntou...", nunca "De madrugada";
  6. botão da régua: ligar e desligar passos (desligar cancela os agendados).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app import config_tela, lojas, regua
from app.custos import Uso
from app.elegibilidade import avaliar
from app.estado_loja import colocar_no_ar
from app.jobs import cutucada as cut
from app.jobs import remarketing as rmk
from app.lojas import criar_loja
from app.ofertas import oferta_proibida, orientacao_das_ofertas, tem_simulacao
from app.relogio import para_banco
from app.resultado_envio import ResultadoEnvio
from banco import conectar

RECIFE = timezone(timedelta(hours=-3))
LEAD = "5581966660001"
SIMULACAO_REAL = "Quer que eu faça uma simulação de parcelas para você ver como ficaria o financiamento desse HB20?"
AVALIACAO_REAL = "Pode me passar o modelo e a quilometragem do seu carro para eu fazer uma avaliação?"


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


class Enviador:
    def __init__(self):
        self.textos = []

    async def texto(self, loja_id, canal, lead_id, texto):
        self.textos.append((loja_id, lead_id, texto))
        return ResultadoEnvio(ok=True, id_externo="x")

    async def modelo(self, loja_id, lead_id, modelo, valores):
        self.textos.append((loja_id, lead_id, modelo.nome))
        return ResultadoEnvio(ok=True, id_externo="y")


def redator(loja, lead_id, canal, toque, dados, historico):
    return f"Conseguiu pensar no Civic? Quer marcar uma visita para ver de perto? ({toque})", Uso(10, 5, 0)


def _ligar(loja_id=1, **extra):
    colocar_no_ar(loja_id)
    lojas.salvar_config(loja_id, {"modulos.remarketing": True, "remarketing.limite_mensal": 1000,
                                  "remarketing.max_por_dia": 1000, **extra}, "teste")


def _fala(direcao, quando, texto="x", lead=LEAD, loja_id=1):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) VALUES (?, ?, 'telegram', ?, ?, ?)",
         (lead, loja_id, direcao, texto, para_banco(quando.astimezone(timezone.utc))))


def _rodar(quando, loja_id=1):
    env = Enviador()
    rmk.rodar_remarketing(quando.astimezone(timezone.utc), envio_real=True, redator=redator, enviador=env,
                          lojas=[loja_id], pausa_s=0)
    return [t for l, lead, t in env.textos]


def _d(quando, lead=LEAD, loja_id=1):
    return avaliar(loja_id, lead, "telegram", quando.astimezone(timezone.utc))


def _enviados(lead=LEAD):
    return _ler("SELECT toque, ciclo FROM remarketing_envios WHERE lead_id = ? AND estado = 'enviado' "
                "ORDER BY enviado_em", (lead,))


# ================================================================== 1. ciclo reaberto e freio de 30 dias
def test_responde_depois_do_2o_toque_e_some_ganha_nova_cutucada_e_novo_1o_toque():
    _ligar()
    _fala("cliente", R(4, 9, 59), "Tem o Civic?")
    _fala("leo", R(4, 10), "Tem sim! Quer marcar uma visita?")
    assert len(_rodar(R(4, 12))) == 1                                    # 1º toque (2 h)
    assert len(_rodar(R(9, 12))) == 1                                    # 2º toque (120 h)
    assert [e["toque"] for e in _enviados()] == [1, 2]
    _fala("cliente", R(9, 15), "Ainda tem? Aceita troca?")               # o cliente volta
    _fala("leo", R(9, 15, 1), "Aceita sim! Qual o seu carro?")
    d = _d(R(9, 15, 2))
    assert (d.toque, d.motivo) == (1, "aguardando_intervalo")            # ciclo novo: volta ao 1º toque
    env = Enviador()
    cut.rodar_cutucadas(R(9, 15, 6).astimezone(timezone.utc), envio_real=True,
                        redator=lambda *a: ("Qual o ano do seu carro?", Uso(1, 1, 0)), enviador=env, lojas=[1])
    assert len(env.textos) == 1                                          # nova cutucada
    assert len(_rodar(R(9, 17, 6))) == 1                                 # novo 1º toque, 2 h depois dela
    toques = _enviados()
    assert [e["toque"] for e in toques] == [1, 2, 1]
    assert toques[0]["ciclo"] == toques[1]["ciclo"] != toques[2]["ciclo"]
    assert _d(R(9, 17, 10)).toque == 2                                   # e o ciclo novo segue (2º, 3º)


def test_seis_toques_em_30_dias_e_o_7o_nao_sai():
    _ligar()
    inicio = R(1, 10)
    for ciclo in range(3):                                               # 3 ciclos de 2 toques = 6 toques
        volta = inicio + timedelta(days=ciclo * 7)
        _fala("cliente", volta - timedelta(minutes=1), "oi")
        _fala("leo", volta, "Oi! Quer marcar uma visita?")
        assert len(_rodar(volta + timedelta(hours=2))) == 1
        assert len(_rodar(volta + timedelta(hours=122))) == 1
    assert len(_enviados()) == 6
    volta = inicio + timedelta(days=21)
    _fala("cliente", volta - timedelta(minutes=1), "oi de novo")
    _fala("leo", volta, "Oi! Quer marcar uma visita?")
    d = _d(volta + timedelta(hours=2))
    assert d.motivo == "limite_30d" and d.rotulo == "Já recebeu o máximo de retomadas em 30 dias"
    assert _rodar(volta + timedelta(hours=2)) == []                      # o 7º não sai
    primeiro = R(1, 12)                                                   # o 1º dos 6 saiu dia 1, 12h
    assert d.proximo_em >= (primeiro + timedelta(days=30)).astimezone(timezone.utc)


def test_freio_e_por_loja_e_configuravel():
    b = criar_loja("Loja B Freio")
    _ligar(1, **{"remarketing.max_toques_30d": 1})
    _ligar(b)
    for loja_id in (1, b):
        _fala("cliente", R(4, 9, 59), "oi", loja_id=loja_id)
        _fala("leo", R(4, 10), "Oi! Quer marcar uma visita?", loja_id=loja_id)
        _rodar(R(4, 12), loja_id)
    assert _d(R(9, 12)).motivo == "limite_30d"                           # loja 1: freio 1
    assert _d(R(9, 12), loja_id=b).elegivel                              # loja B: o padrão 6


def test_nao_tenho_interesse_nada_mais_sai():
    from app.interesse import registrar_situacao
    _ligar()
    _fala("cliente", R(2, 9, 59), "Tem o Civic?")
    _fala("leo", R(2, 10), "Tem sim! Quer marcar uma visita?")
    _rodar(R(2, 12))
    _fala("cliente", R(3, 9), "não tenho interesse")
    registrar_situacao(1, LEAD, "sem_interesse", motivo="teste")
    assert _d(R(3, 12)).motivo == "sem_interesse"
    assert _rodar(R(3, 12)) == [] and _rodar(R(8, 12)) == []


def test_ja_comprou_e_vendedor_continuam_excluindo():
    _ligar()
    _fala("cliente", R(2, 9, 59), "Tem o Civic?")
    _fala("leo", R(2, 10), "Tem sim!")
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, estado) VALUES (1, ?, 'x', 'aguardando_humano')", (LEAD,))
    assert _d(R(2, 12)).motivo == "com_vendedor"


def test_chave_do_freio_so_do_operador_em_plano_e_limites():
    assert lojas.carregar_loja(1).get("remarketing.max_toques_30d") == 6
    assert "remarketing.max_toques_30d" in lojas.CHAVES_DO_OPERADOR
    assert "remarketing.max_toques_30d" in config_tela.CAMPOS_AVULSOS_DO_ASSUNTO[config_tela.PLANO_E_LIMITES]


# ================================================================== 3 e 4. ofertas e troca
def _com_taxa(loja_id):
    lojas.salvar_config(loja_id, {"financiamento.taxa_mensal": 0.0179}, "teste")


def test_simulacao_passa_na_loja_com_taxa_e_e_barrada_sem_taxa():
    b = criar_loja("Loja B Sem Taxa")
    _com_taxa(1)
    com, sem = lojas.carregar_loja(1), lojas.carregar_loja(b)
    assert tem_simulacao(com) and not tem_simulacao(sem)
    assert rmk._limpar_texto(SIMULACAO_REAL, set(), com) == SIMULACAO_REAL
    assert rmk._limpar_texto(SIMULACAO_REAL, set(), sem) == ""
    assert rmk._limpar_texto(SIMULACAO_REAL, set()) == ""                # sem loja: barra
    assert cut.limpar_cutucada(SIMULACAO_REAL, set(), "", com) == SIMULACAO_REAL
    assert cut.limpar_cutucada(SIMULACAO_REAL, set(), "", sem) == ""


def test_taxa_padrao_do_produto_nao_conta_como_dado_da_loja():
    loja = lojas.carregar_loja(1)
    assert loja.get("financiamento.taxa_mensal") == 0.019                # o padrão existe...
    assert not tem_simulacao(loja)                                       # ...mas não é dado da loja


def test_avaliacao_pelo_leo_e_barrada_e_a_forma_certa_passa():
    loja = lojas.carregar_loja(1)
    assert rmk._limpar_texto(AVALIACAO_REAL, set(), loja) == ""
    assert cut.limpar_cutucada(AVALIACAO_REAL, set(), "", loja) == ""
    certo = "Pode me passar o modelo e a quilometragem do seu carro para adiantar para a equipe fazer a avaliação?"
    assert rmk._limpar_texto(certo, set(), loja) == certo
    assert cut.limpar_cutucada(certo, set(), "", loja) == certo


@pytest.mark.parametrize("texto", [
    "Quanto vale o seu carro? Posso te dizer.",
    "Te passo o valor do seu carro na troca, quer?",
    "Quer que eu avalie o seu Gol?",
    "Posso avaliar o seu carro agora mesmo.",
    "Quer que eu deixe ele reservado para você?",
    "Posso reservar o Civic para você?",
    "Quer que eu te mande um vídeo do Civic?",
])
def test_ofertas_sem_ferramenta_sao_barradas(texto):
    assert oferta_proibida(texto, lojas.carregar_loja(1))
    assert rmk._limpar_texto(texto, set(), lojas.carregar_loja(1)) == ""


@pytest.mark.parametrize("texto", [
    "Quer que eu te mande mais fotos do Civic?",
    "Quer marcar uma visita para ver o Civic de perto?",
    "Ficou alguma dúvida sobre o Civic?",
    "Quer que eu passe para a equipe o seu pedido de financiamento?",
])
def test_ofertas_que_existem_passam(texto):
    assert oferta_proibida(texto, lojas.carregar_loja(1)) == ""


def test_fotos_e_visita_sem_o_modulo_sao_barradas():
    lojas.salvar_config(1, {"modulos.fotos": False, "modulos.agendamento": False}, "teste")
    loja = lojas.carregar_loja(1)
    assert oferta_proibida("Quer que eu te mande mais fotos do Civic?", loja)
    assert oferta_proibida("Quer marcar uma visita para ver o Civic?", loja)
    assert "mandar fotos" not in orientacao_das_ofertas(loja)[0]


def test_orientacao_do_redator_e_da_cutucada():
    b = criar_loja("Loja B Orientacao")
    _com_taxa(1)
    com, sem = lojas.carregar_loja(1), lojas.carregar_loja(b)
    dados = {"nome": "Ana", "interesse": "", "carro": "Honda Civic 2019", "carro_disponivel": True,
             "alternativa": ""}
    prompt_com = rmk._prompt_redator(com, 1, dados, [])
    prompt_sem = cut._prompt_cutucada(sem, dados, [])
    assert "simulação de parcelas (sempre como estimativa" in prompt_com
    assert "Nunca ofereça: valor de avaliação do carro do cliente, reserva do carro, vídeo, simulação de parcelas" in prompt_sem
    assert "para adiantar para a equipe fazer a avaliação" in prompt_com and "para adiantar" in prompt_sem


def test_cutucada_barrada_sai_o_reserva():
    _ligar()
    _fala("cliente", R(2, 9, 59), "Aceita troca?")
    _fala("leo", R(2, 10), "Aceita sim! Qual o seu carro?")
    env = Enviador()
    cut.rodar_cutucadas(R(2, 10, 5).astimezone(timezone.utc), envio_real=True,
                        redator=lambda *a: (AVALIACAO_REAL, Uso(1, 1, 0)), enviador=env, lojas=[1])
    assert env.textos[0][2] == "Posso te ajudar com mais alguma informação?"


# ================================================================== 5. madrugada: "Mais cedo"
def test_madrugada_vira_mais_cedo_e_de_madrugada_e_barrado():
    loja = lojas.carregar_loja(1)
    utc = lambda x: x.astimezone(timezone.utc)
    for hora in (0, 2, 5):
        ctx = rmk.contexto_do_dia(loja, utc(R(5, hora, 30)), 1, utc(R(5, 9)))
        assert ctx == {"bom_dia": True, "quando_foi": "mais cedo", "pode_ontem": False}
    dados = {"bom_dia": True, "quando_foi": "mais cedo", "pode_ontem": False}
    assert rmk.respeita_o_dia("Bom dia, Ana! Mais cedo você perguntou do Civic. Quer ver de perto?", dados, 9)
    assert not rmk.respeita_o_dia("Bom dia, Ana! De madrugada você perguntou do Civic.", dados, 9)
    assert "Nunca escreva \"de madrugada\"" in rmk._bloco_do_dia(dados)


# ================================================================== 6. botão da régua
def _venda(loja_id=1, lead="5581944440001"):
    from app import vendas
    from app.ator import como
    c = conectar()
    carro = c.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status) VALUES "
                      "(?, 'Honda', 'Civic', 2019, 50000, 'Prata', 'Automático', 98000, 'disponivel') RETURNING id",
                      (loja_id,)).fetchone()[0]
    c.commit()
    c.close()
    with como("Teste", "cliente", "painel", loja_id):
        vendas.registrar_venda(loja_id, lead, carro, date(2026, 11, 2), "avista", vendedor="V",
                               agora=datetime(2026, 11, 2, 15, 0, tzinfo=timezone.utc))


def test_tela_lista_os_passos_com_nome_prazo_e_situacao():
    passos = {p["nome"]: p for p in regua.passos_para_tela(1)}
    assert passos["Agradecimento"]["prazo"] == "1 dia depois da venda" and passos["Agradecimento"]["ligado"]
    assert passos["Lembrete de revisão"]["ligado"] is False
    assert passos["Oferta de troca (financiado)"]["prazo"].endswith("antes do fim do financiamento")
    assert passos["Conferir a transferência (aviso ao vendedor)"]["acao"] == "Aviso ao vendedor"


def test_desligar_cancela_os_agendados_do_passo_e_so_dele():
    b = criar_loja("Loja B Regua")
    for loja_id in (1, b):
        lojas.salvar_config(loja_id, {"modulos.pos_venda": True}, "teste")
        _venda(loja_id, f"55819444{loja_id:05d}")
    passos = {p["nome"]: p for p in regua.passos_para_tela(1)}
    acomp = passos["Acompanhamento"]
    assert acomp["agendados"] == 1
    assert regua.ligar_passo(1, acomp["id"], False) == 1
    linhas = _ler("SELECT e.estado, e.motivo FROM regua_execucoes e WHERE e.loja_id = 1 AND e.passo_id = ?", (acomp["id"],))
    assert linhas == [{"estado": "cancelado", "motivo": "passo_desligado"}]
    assert _ler("SELECT COUNT(*) AS n FROM regua_execucoes WHERE loja_id = 1 AND estado = 'agendado'")[0]["n"] > 0
    assert _ler("SELECT COUNT(*) AS n FROM regua_execucoes WHERE loja_id = ? AND estado = 'agendado' "
                "AND motivo IS NULL", (b,))[0]["n"] > 0                   # a loja B não mudou
    novo = {p["nome"]: p for p in regua.passos_para_tela(1)}["Acompanhamento"]
    assert novo["ligado"] is False and novo["agendados"] == 0
    assert regua.ligar_passo(1, acomp["id"], True) == 0                  # ligar de novo: nada cancelado


def test_ligar_a_revisao_pela_tela_passa_a_agendar():
    lojas.salvar_config(1, {"modulos.pos_venda": True}, "teste")
    revisao = {p["nome"]: p for p in regua.passos_para_tela(1)}["Lembrete de revisão"]
    regua.ligar_passo(1, revisao["id"], True)
    _venda(1)
    assert {p["nome"]: p for p in regua.passos_para_tela(1)}["Lembrete de revisão"]["agendados"] == 1


def test_passo_de_outra_loja_nao_e_alterado():
    b = criar_loja("Loja B Passo")
    passo_b = regua.passos_para_tela(b)[0]
    with pytest.raises(regua.ReguaInexistente):
        regua.ligar_passo(1, passo_b["id"], False)
    assert regua.passos_para_tela(b)[0]["ligado"] is True


def test_tela_sem_texto_tecnico():
    for p in regua.passos_para_tela(1):
        assert "_" not in p["nome"] and "_" not in p["prazo"]
