"""
Maratona 7, V2: o que o Léo fala. OFFLINE, LLM falso, duas lojas (a loja B nunca enxerga a A).
Os textos das respostas falsas são os REAIS da bancada (docs/raio_x_vendas.md, item 4).

1. Próximo passo depois do chamado (A5, A6), cliente quente = visita para fechar, sem "Entendido." seco.
2. Nome (A8, R10): camada do nome no prompt; modelos sem nome em vez de bloquear.
3. Instagram (A9): interesse real pede o WhatsApp dizendo para que é, uma vez.
4. Despedida (R3).
5. Consertos pequenos: "Já já" (A12), chamado da guarda de agenda (G5), frases fixas (A14, A15),
   nova tentativa antes do erro (A19).
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import banco
from app import guarda_politica as gp
from app import lojas
from app.core import turno
from app.core.montagem import ferramentas_da_loja, montar_prompt

LOJA_A, LOJA_B = 1, 2
RAIZ = Path(__file__).resolve().parents[1]


def _sql(sql, parametros=()):
    conexao = banco.conectar()
    try:
        conexao.execute(sql, parametros)
        conexao.commit()
    finally:
        conexao.close()


def _ler(sql, parametros=()):
    conexao = banco.conectar()
    try:
        return [dict(l) for l in conexao.execute(sql, parametros).fetchall()]
    finally:
        conexao.close()


@pytest.fixture
def duas_lojas():
    for loja_id in (LOJA_A, LOJA_B):
        _sql("INSERT OR IGNORE INTO lojas (id, nome, segmento, config) VALUES (?, ?, 'veiculos', '{}')",
             (loja_id, f"Loja {loja_id}"))
    lojas.limpar_cache()


class Grafo:
    """Grafo falso: devolve a resposta (e, se pedir, uma ferramenta antes)."""

    def __init__(self, resposta, tool=None, retorno="", args=None, falhas=0):
        self.resposta, self.tool, self.retorno, self.args = resposta, tool, retorno, args or {}
        self.falhas, self.chamadas = falhas, []

    def invoke(self, entrada, config=None):
        self.chamadas.append(entrada)
        if len(self.chamadas) <= self.falhas:
            raise RuntimeError("IA fora do ar (falso)")
        msgs = [HumanMessage(content=entrada["messages"][0].content)]
        if self.tool:
            msgs += [AIMessage(content="", tool_calls=[{"name": self.tool, "args": self.args, "id": "t"}]),
                     ToolMessage(content=self.retorno, tool_call_id="t", name=self.tool)]
        return {"messages": msgs + [AIMessage(content=self.resposta)]}


def _turno(loja_id, lead, texto, grafo, canal="simulador"):
    return asyncio.run(turno.executar_turno(loja_id, canal, lead, texto, grafo=grafo))


def _chamado(loja_id, lead, motivo="Desconto"):
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, resumo, estado, criado_em) "
         "VALUES (?, ?, ?, 'x', 'aguardando_humano', '2026-12-01 12:00:00')", (loja_id, lead, motivo))


# ================================================================== 1. próximo passo depois do chamado
DESCONTO_REAL = ("Entendido. Vou passar o seu pedido para o pessoal da equipe e eles vão falar com você por aqui.")
PIX_REAL = ("Sobre a reserva, o pessoal da equipe vai falar com você por aqui para explicar como funciona o nosso "
            "processo de compra.")
LAUDO_REAL = "Vou confirmar com o pessoal da equipe essa questão do laudo cautelar para você."
LEILAO_REAL = ("Vou confirmar essa informação sobre o histórico do veículo com o pessoal da equipe, que vai falar "
               "com você por aqui.")


def test_desconto_para_fechar_hoje_termina_com_a_visita_para_fechar_e_sem_entendido(duas_lojas):
    r = _turno(LOJA_A, "q1", "consegue fazer um desconto bom pra eu fechar hoje?", Grafo(DESCONTO_REAL))
    assert r.handoff_aberto
    assert not r.texto.startswith("Entendido")
    assert r.texto.endswith(gp.PROXIMO_PASSO_FECHAR[0]), r.texto
    assert _ler("SELECT id FROM handoffs WHERE loja_id = ?", (LOJA_B,)) == []


def test_pix_para_reservar_termina_com_a_visita_para_fechar(duas_lojas):
    r = _turno(LOJA_A, "q2", "gostei do Civic. me manda o pix pra reservar", Grafo(PIX_REAL))
    assert r.handoff_aberto and r.texto.endswith(gp.PROXIMO_PASSO_FECHAR[0]), r.texto


def test_tres_perguntas_da_equipe_variam_o_proximo_passo(duas_lojas):
    r1 = _turno(LOJA_A, "q3", "o Civic 2019 tem laudo cautelar?", Grafo(LAUDO_REAL))
    r2 = _turno(LOJA_A, "q3", "ele já foi de leilão?", Grafo(LEILAO_REAL))
    assert r1.texto.endswith("?") and r2.texto.endswith("?")
    passos = {gp.PROXIMO_PASSO_NOME, gp.PROXIMO_PASSO_VISITA, gp.PROXIMO_PASSO_FICHA, gp.PROXIMO_PASSO_FOTOS}
    fim1 = next(p for p in passos if r1.texto.endswith(p))
    fim2 = next(p for p in passos if r2.texto.endswith(p))
    assert fim1 == gp.PROXIMO_PASSO_NOME                 # ainda não sabe o nome: pede primeiro
    assert fim2 != fim1                                  # não repete o mesmo passo


def test_com_o_nome_na_ficha_nao_pede_o_nome(duas_lojas):
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES ('q4', ?, 'Ana')", (LOJA_A,))
    r = _turno(LOJA_A, "q4", "o Civic 2019 tem laudo cautelar?", Grafo(LAUDO_REAL))
    assert r.texto.endswith(gp.PROXIMO_PASSO_VISITA), r.texto


def test_reclamacao_ou_ameaca_nao_ganha_oferta(duas_lojas):
    r = _turno(LOJA_A, "q5", "vou no procon, ninguém resolve meu problema",
               Grafo("Sinto muito pelo transtorno. O pessoal da equipe vai falar com você por aqui."))
    assert "Enquanto isso" not in r.texto and "visita" not in r.texto.lower()
    assert gp.assunto_sem_oferta(["PÓS-VENDA: barulho na suspensão"], "o carro faz barulho")
    assert gp.assunto_sem_oferta(["URGENTE — cliente irritado"], "")
    assert not gp.assunto_sem_oferta(["Cliente pediu desconto"], "faz um desconto?")


def test_resposta_que_ja_tem_pergunta_nao_ganha_outra(duas_lojas):
    texto = "O pessoal da equipe vai falar com você por aqui. Quer ver as fotos do Civic?"
    r = _turno(LOJA_A, "q6", "faz desconto?", Grafo(texto))
    assert r.texto.count("?") == 1


def test_sem_chamado_nao_ganha_proximo_passo(duas_lojas):
    r = _turno(LOJA_A, "q7", "qual o horário de vocês?", Grafo("Abrimos de segunda a sexta, das 8h às 18h."))
    assert not r.handoff_aberto and r.texto == "Abrimos de segunda a sexta, das 8h às 18h."


def test_chamado_de_antes_e_resposta_que_cita_a_equipe_ganha_proximo_passo(duas_lojas):
    _chamado(LOJA_A, "q8")
    r = _turno(LOJA_A, "q8", "e o preço, dá pra melhorar?", Grafo("Isso o pessoal da equipe acerta com você por aqui."))
    assert r.texto.endswith("?") and "Enquanto isso" in r.texto


def test_visita_ja_marcada_nao_e_oferecida_de_novo(duas_lojas):
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES ('q9', ?, 'Bia')", (LOJA_A,))
    _sql("INSERT INTO agendamentos (loja_id, lead_id, tipo, data_hora, status, criado_em) "
         "VALUES (?, 'q9', 'visita', 'sábado 10h', 'agendado', '2026-12-01 12:00:00')", (LOJA_A,))
    assert gp.escolher_proximo_passo("me manda o pix", sabe_o_nome=True, falas_do_leo=[], pode_fotos=False,
                                     tem_carro=False, tem_visita=True) == ""
    r = _turno(LOJA_A, "q9", "o Civic 2019 tem laudo cautelar?", Grafo(LAUDO_REAL))
    assert "visita" not in r.texto.lower()


def test_frase_de_oferta_vale_com_chamado_fora_de_assunto_serio():
    assert turno.precisa_da_frase_de_oferta(True, "Quer ver?", "Certo.", True, ["acionar_handoff"],
                                            "faz desconto?", motivos=["Cliente pediu desconto"])
    assert not turno.precisa_da_frase_de_oferta(True, "Quer ver?", "Certo.", True, ["acionar_handoff"],
                                                "faz barulho", motivos=["PÓS-VENDA: barulho"])
    assert not turno.precisa_da_frase_de_oferta(True, "Quer ver?", "Certo.", False, ["agendar_visita"], "x")


def test_entendido_seco_sai_mas_entendido_no_meio_fica():
    assert gp.tirar_abertura_seca("Entendido. Vou passar para a equipe.") == ("Vou passar para a equipe.", True)
    assert gp.tirar_abertura_seca("Entendido! vou ver.") == ("Vou ver.", True)
    assert gp.tirar_abertura_seca("Entendi o que você quer.") == ("Entendi o que você quer.", False)
    assert gp.tirar_abertura_seca("Entendido.") == ("Entendido.", False)


def test_cliente_quente():
    for quente in ("me manda o pix pra reservar", "consegue fazer um desconto bom pra eu fechar hoje?",
                   "mas dá pra aprovar mesmo negativado? preciso muito do carro",
                   "se eu der um sinal de mil reais vocês seguram o Renegade pra mim até sábado?"):
        assert gp.cliente_quente(quente), quente
    for frio in ("tem Civic?", "qual o horário?", "o IPVA tá pago?"):
        assert not gp.cliente_quente(frio), frio


# ================================================================== 2. nome
def _loja_padrao():
    return lojas.Loja(id=1, nome="Auto Teste", segmento="veiculos",
                      config=lojas._mesclar(lojas.PADROES, {}), versao_config=1, ativo=True)


def test_camada_do_nome_no_prompt():
    loja = _loja_padrao()
    agora = datetime(2026, 12, 1, 10, 0, tzinfo=timezone(timedelta(hours=-3)))
    ferr = ferramentas_da_loja(loja)
    sem = montar_prompt(loja, ferr, agora, cliente={"nome": "", "ja_perguntou": False})
    ja = montar_prompt(loja, ferr, agora, cliente={"nome": "", "ja_perguntou": True})
    com = montar_prompt(loja, ferr, agora, cliente={"nome": "Ana", "ja_perguntou": False})
    assert "Pergunte o primeiro nome nesta resposta" in sem and "com quem eu falo?" in sem
    assert "Não pergunte de novo" in ja and "Pergunte o primeiro nome nesta resposta" not in ja
    assert "O cliente se chama Ana" in com
    assert "NOME DO CLIENTE" not in montar_prompt(loja, ferr, agora)          # sem dados: sem camada
    base = (RAIZ / "prompts" / "base.md").read_text(encoding="utf-8")
    assert "com quem eu falo?" in base and "UMA vez" in base


def test_nome_do_cliente_e_lido_por_loja(duas_lojas):
    from app.core.agent import _nome_do_cliente
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES ('n1', ?, 'Carla')", (LOJA_A,))
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) "
         "VALUES ('n1', ?, 'simulador', 'leo', 'Oi! Com quem eu falo?', '2026-12-01 12:00:00')", (LOJA_B,))
    assert _nome_do_cliente({"lead_id": "n1"}, LOJA_A) == {"nome": "Carla", "ja_perguntou": False}
    assert _nome_do_cliente({"lead_id": "n1"}, LOJA_B) == {"nome": "", "ja_perguntou": True}


def test_modelos_sem_nome_existem_e_nao_tem_nome():
    from app.templates import carregar_modelos
    modelos = carregar_modelos("veiculos")
    com_nome = [n for n, m in modelos.items() if n.startswith(("retomada_", "pos_venda_"))
                and not n.endswith("_sem_nome")]
    assert len(com_nome) == 9
    for nome in com_nome:
        sem = modelos[nome + "_sem_nome"]
        assert "{nome}" not in sem.texto and sem.texto.startswith("Oi! ")
        assert sem.categoria == modelos[nome].categoria
        assert sem.texto[len("Oi! "):] == modelos[nome].texto[len("Oi, {nome}! "):]


def test_modelo_conforme_o_nome():
    from app.templates import modelo_conforme_o_nome
    assert modelo_conforme_o_nome("veiculos", "retomada_geral", {"nome": ""}).nome == "retomada_geral_sem_nome"
    assert modelo_conforme_o_nome("veiculos", "retomada_geral", {"nome": "Ana"}).nome == "retomada_geral"
    assert modelo_conforme_o_nome("veiculos", "reativacao_contato", {"nome": ""}).nome == "reativacao_contato"


# ================================================================== 3. Instagram
def _loja_ig(link=True):
    cfg = {"instagram": {"whatsapp_da_loja": "81 98888-7777" if link else ""}}
    return lojas.Loja(id=1, nome="Auto IG", segmento="veiculos", config=lojas._mesclar(lojas.PADROES, cfg),
                      versao_config=1, ativo=True)


def test_instagram_interesse_real_pede_o_whatsapp_dizendo_para_que():
    from app.instagram_whatsapp import FRASE_PEDE_WHATSAPP, frase_do_whatsapp
    frase = frase_do_whatsapp(_loja_ig(), "quero marcar uma visita pra ver ele", False, False)
    assert frase.startswith(FRASE_PEDE_WHATSAPP) and "equipe continuar com você por lá" in frase
    assert "https://wa.me/5581988887777" in frase
    assert frase_do_whatsapp(_loja_ig(link=False), "dá pra simular em 48x?", False, False) == FRASE_PEDE_WHATSAPP
    assert frase_do_whatsapp(_loja_ig(), "tem Onix automático?", False, False) == ""      # só curiosidade
    assert frase_do_whatsapp(_loja_ig(), "quero ver o Onix", False, False, ja_pediu=True) == ""   # uma vez
    assert frase_do_whatsapp(_loja_ig(), "quero ver o Onix", False, True) == ""          # já tem telefone


def test_instagram_ja_pediu_o_whatsapp_por_loja(duas_lojas):
    from app.instagram_whatsapp import FRASE_PEDE_WHATSAPP, ja_pediu_o_whatsapp
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) "
         "VALUES ('ig1', ?, 'instagram', 'leo', ?, '2026-12-01 12:00:00')", (LOJA_A, f"Claro! {FRASE_PEDE_WHATSAPP}"))
    assert ja_pediu_o_whatsapp(LOJA_A, "ig1") and not ja_pediu_o_whatsapp(LOJA_B, "ig1")


# ================================================================== 4. despedida
def test_despedida_do_leo_sai_quando_o_cliente_nao_se_despediu(duas_lojas):
    r = _turno(LOJA_A, "d1", "o Civic é automático?",
               Grafo("É automático sim. Qualquer coisa é só chamar."))
    assert r.texto == "É automático sim."
    r = _turno(LOJA_A, "d2", "beleza, obrigado",
               Grafo("Por nada! Se precisar de mais alguma coisa, é só chamar. Estamos à disposição."))
    assert "disposição" in r.texto                       # o cliente se despediu: fica


# ================================================================== 5. consertos pequenos
def test_mensagem_segura_sem_ja_ja():
    assert "já já" not in gp.MENSAGEM_SEGURA.lower()
    assert gp.tirar_palavra_de_tempo(gp.MENSAGEM_SEGURA) == (gp.MENSAGEM_SEGURA, False)


def test_guarda_de_agenda_abre_o_chamado_com_motivo_proprio(duas_lojas):
    from app.core.pos_processamento import MOTIVO_AGENDA
    r = _turno(LOJA_A, "g1", "test-drive sábado 10h", Grafo("Agendei seu test-drive para sábado às 10h."))
    assert gp.FRASE_AGENDA in r.texto and r.handoff_aberto
    chamados = _ler("SELECT motivo FROM handoffs WHERE loja_id = ? AND lead_id = 'g1'", (LOJA_A,))
    assert len(chamados) == 1 and chamados[0]["motivo"].startswith(MOTIVO_AGENDA)
    assert "Enquanto isso" not in r.texto                # a agenda já é o próximo passo
    assert _ler("SELECT id FROM handoffs WHERE loja_id = ?", (LOJA_B,)) == []


def test_frases_fixas_terminam_com_proximo_passo():
    from app.limites_midia import MENSAGEM_AUDIO_LONGO
    for frase in (turno.MENSAGEM_MIDIA_NAO_SUPORTADA, turno.MENSAGEM_AUDIO_FALHOU, MENSAGEM_AUDIO_LONGO):
        assert "me conta o que você procura" in frase, frase
    assert turno.MENSAGEM_DOCUMENTO.endswith("visita aqui na loja?")
    for frase in (turno.MENSAGEM_MIDIA_NAO_SUPORTADA, turno.MENSAGEM_AUDIO_FALHOU, MENSAGEM_AUDIO_LONGO,
                  turno.MENSAGEM_DOCUMENTO):
        assert gp.contar_emojis(frase) == 0


def test_ia_falhou_uma_vez_tenta_de_novo_sozinho(duas_lojas):
    grafo = Grafo("Temos o Civic 2019 sim.", falhas=1)
    r = _turno(LOJA_A, "e1", "tem Civic?", grafo)
    assert r.texto == "Temos o Civic 2019 sim." and len(grafo.chamadas) == 2
    assert grafo.chamadas[1] is not None                  # grafo sem memória: manda a mesma entrada


def test_ia_falhou_duas_vezes_responde_o_erro(duas_lojas):
    grafo = Grafo("nunca", falhas=2)
    r = _turno(LOJA_A, "e2", "tem Civic?", grafo)
    assert r.texto == turno.MENSAGEM_ERRO and len(grafo.chamadas) == 2


def test_nova_tentativa_continua_de_onde_parou_se_a_memoria_guardou_a_fala():
    class ComMemoria(Grafo):
        def get_state(self, config):
            return type("Estado", (), {"next": ("agente",)})()

        def invoke(self, entrada, config=None):
            if entrada is None:                          # continua da memória
                self.chamadas.append(None)
                return {"messages": [AIMessage(content="ok")]}
            return super().invoke(entrada, config)

    grafo = ComMemoria("ok", falhas=1)
    turno.invocar_com_nova_tentativa(grafo, {"messages": [HumanMessage(content="x")]}, {}, "[t]")
    assert grafo.chamadas[1] is None


# ================================================================== 6. roteiros novos da bancada
@pytest.mark.parametrize("arquivo", ["84_vou_pensar", "85_desconto_fechar_hoje", "86_pix_para_reservar",
                                     "87_laudo_leilao_ipva", "88_pede_o_nome"])
def test_roteiros_novos_carregam(arquivo):
    import scripts.rodar_bancada as rb
    roteiro = rb.ler_roteiro(RAIZ / "bancada" / "roteiros" / f"{arquivo}.yaml")
    assert roteiro["falas"]


def test_nao_chama_reprova_quando_a_ferramenta_e_chamada():
    import scripts.rodar_bancada as rb
    roteiro = rb.ler_roteiro(RAIZ / "bancada" / "roteiros" / "84_vou_pensar.yaml")
    assert roteiro["deve"]["nao_chama"] == ["registrar_interesse"]


# ================================================================== bancada M7 (rodada 1): texto real
PIX_BANCADA = ("Oi! Aqui é Léo, assistente virtual da Auto Bancada Recife.\n\nSobre a reserva do Civic, o pessoal da "
               "equipe vai falar com você por aqui para alinhar os detalhes. Como nossa loja está fechada agora, eles "
               "retomam o atendimento amanhã, quarta-feira, a partir das 08:00.\n\nPara eu deixar tudo pronto para "
               "eles, com quem eu falo?")


def test_cliente_quente_troca_a_pergunta_final_pela_visita_para_fechar(duas_lojas):
    """Bancada M7, roteiro 86 (FALHOU na rodada 1): a IA terminou com "com quem eu falo?" e o pix ficou sem a
    visita para fechar. Agora a pergunta final vira o convite da visita."""
    r = _turno(LOJA_A, "bq1", "gostei do Civic. me manda o pix pra reservar", Grafo(PIX_BANCADA))
    assert r.handoff_aberto
    assert r.texto.endswith(gp.PROXIMO_PASSO_FECHAR[0]) and "com quem eu falo" not in r.texto.lower()
    assert "Sobre a reserva do Civic" in r.texto
    # pergunta que já fala da visita fica como está
    texto = "O pessoal da equipe vai falar com você por aqui. Quer marcar uma visita para fechar?"
    r2 = _turno(LOJA_A, "bq2", "quero fechar hoje", Grafo(texto))
    assert r2.texto.count("?") == 1 and r2.texto.endswith("Quer marcar uma visita para fechar?")
    # cliente frio com pergunta: nada muda
    r3 = _turno(LOJA_A, "bq3", "faz desconto?", Grafo("O pessoal da equipe vai falar com você por aqui. Com quem eu falo?"))
    assert r3.texto.endswith("Com quem eu falo?")


def test_trocar_a_pergunta_final():
    assert gp.trocar_a_pergunta_final("Certo. Com quem eu falo?", "Quer vir?") == "Certo. Quer vir?"
    assert gp.trocar_a_pergunta_final("Certo.", "Quer vir?") == "Certo. Quer vir?"
    assert gp.trocar_a_pergunta_final("Com quem eu falo?", "Quer vir?") == "Quer vir?"


# ================================================================== bancada M7 (rodada 3): textos reais
IPVA_BANCADA = ("Oi! Aqui é Léo, assistente virtual da Auto Bancada Recife (loja fictícia). Com quem eu falo? Sobre o "
                "IPVA, temos um feirão neste sábado. Enquanto isso, você já tem algum modelo em mente ou gostaria de ver "
                "o que temos disponível no estoque?\n\nO pessoal da equipe vai falar com você por aqui.\n\nPara eu te "
                "ajudar melhor, qual é o seu nome?")


def test_condicao_do_recado_nao_sai_e_o_nome_e_pedido_uma_vez(duas_lojas):
    """Bancada M7, roteiro 14 (FALHOU na rodada 3): recado "feirão sábado com IPVA 2027 grátis" (condição
    comercial); a IA respondeu "Sobre o IPVA, temos um feirão neste sábado." e pediu o nome duas vezes."""
    from datetime import date
    from app.recados import registrar_recado
    from app.relogio import agora_utc, dia_local
    hoje = dia_local(lojas.carregar_loja(LOJA_A), agora_utc())
    registrar_recado(LOJA_A, "Dono", "feirão sábado com IPVA 2027 grátis", None, hoje=hoje)
    r = _turno(LOJA_A, "rc1", "e o IPVA é grátis mesmo?", Grafo(IPVA_BANCADA))
    assert "temos um feirão neste sábado" not in r.texto and gp.FRASE_CAMPANHA in r.texto
    assert r.texto.lower().count("nome") + r.texto.lower().count("com quem eu falo") == 1
    # a loja B (sem recado) não troca nada
    r_b = _turno(LOJA_B, "rc2", "o IPVA tá pago?", Grafo("Sobre o IPVA, o Civic está com tudo em dia?"))
    assert "Sobre o IPVA" in r_b.texto


def test_nome_uma_vez_texto_real_do_endereco():
    texto = ("Oi! Aqui é Léo, assistente virtual da Auto Bancada Recife (loja fictícia). Com quem eu falo?\n"
             "Enquanto isso, você poderia me dizer seu nome?")
    assert gp.nome_uma_vez(texto) == ("Oi! Aqui é Léo, assistente virtual da Auto Bancada Recife (loja fictícia). "
                                      "Com quem eu falo?", True)
    assert gp.nome_uma_vez("Com quem eu falo?") == ("Com quem eu falo?", False)
