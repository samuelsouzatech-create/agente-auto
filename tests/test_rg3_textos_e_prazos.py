"""
RG3 (Maratona 5): textos dos modelos, 1º toque em 20 h, revisão desligada, reativação x pós-venda.
OFFLINE: redator falso, envio falso, relógio fixo, duas lojas.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import lojas, regua
from app.custos import Uso
from app.elegibilidade import avaliar
from app.estado_loja import colocar_no_ar
from app.filtro_remarketing import acao_inventada, fato_inventado, preco_fora
from app.guarda_politica import contar_emojis
from app.jobs import remarketing as rmk
from app.lojas import criar_loja
from app.relogio import para_banco
from app.resultado_envio import ResultadoEnvio
from banco import conectar

RAIZ = Path(__file__).resolve().parent.parent
RECIFE = timezone(timedelta(hours=-3))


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


# ================================================================== 1. textos dos modelos
NOVOS = {
    "retomada_alternativa": "Oi, {nome}! Aqui é o {agente}, da {loja}. Aquele carro que você viu já foi vendido, mas temos um {carro} bem parecido. Quer dar uma olhada?",
    "retomada_geral": "Oi, {nome}! Aqui é o {agente}, da {loja}. Passando para saber se você ainda está procurando carro. Se quiser, te ajudo a encontrar uma opção no nosso estoque.",
    "reativacao_contato": "Oi, {nome}! Aqui é o {agente}, da {loja}. Faz um tempo que a gente não conversa. Se estiver pensando em comprar ou trocar de carro, posso te mostrar as opções que temos hoje.",
    "pos_venda_troca": "Oi, {nome}! Aqui é o {agente}, da {loja}. Já pensou em trocar o {carro}? Se quiser, te mostro algumas opções do nosso estoque.",
    "reativacao_cliente": "Oi, {nome}! Aqui é o {agente}, da {loja}. Faz um tempo desde a compra do {carro}. Como ele está? Se pensar em trocar, é só me chamar.",
}


def _todos_os_modelos():
    for arquivo in sorted((RAIZ / "segmentos").glob("*/modelos.json")):
        dados = json.loads(arquivo.read_text(encoding="utf-8"))
        exemplos = dados.get("exemplos") or {}
        for m in dados["modelos"]:
            texto = re.sub(r"\{(\w+)\}", lambda x: str(exemplos.get(x.group(1), "Fulano")), m["texto"])
            yield f"{arquivo.parent.name}/{m['nome']}", texto


def _problemas_do_redator(texto: str) -> list[str]:
    """As MESMAS checagens que barram o texto do redator (app/jobs/remarketing._limpar_texto)."""
    problemas = []
    if fato_inventado(texto):
        problemas.append("fato_inventado")
    if acao_inventada(texto):
        problemas.append("acao_inventada")
    if rmk._PROMESSA.search(texto):
        problemas.append("promessa")
    if preco_fora(texto, set()):
        problemas.append("preço")
    if contar_emojis(texto):
        problemas.append("emoji")
    return problemas


def test_textos_novos_exatamente_como_pedido():
    dados = json.loads((RAIZ / "segmentos/veiculos/modelos.json").read_text(encoding="utf-8"))
    textos = {m["nome"]: m["texto"] for m in dados["modelos"]}
    for nome, texto in NOVOS.items():
        assert textos[nome] == texto, nome


@pytest.mark.parametrize("nome, texto", list(_todos_os_modelos()))
def test_todo_modelo_de_todo_segmento_passa_nas_checagens_do_redator(nome, texto):
    assert _problemas_do_redator(texto) == [], f"{nome}: {texto}"


def test_as_checagens_pegam_os_textos_antigos():
    """Os textos antigos tinham "chegou/chegaram" (fato que ninguém informou)."""
    for antigo in ("Aquele carro que você viu já foi vendido, mas chegou um Civic bem parecido.",
                   "Chegaram opções novas por aqui, quer que eu te mostre?",
                   "Chegaram carros novos por aqui"):
        assert "fato_inventado" in _problemas_do_redator(antigo)


@pytest.mark.parametrize("dados", [
    {"nome": "Ana Souza", "carro": "Honda Civic 2019", "carro_disponivel": True, "alternativa": ""},
    {"nome": "", "carro": "Honda Civic 2019", "carro_disponivel": False, "alternativa": "Toyota Corolla 2021"},
    {"nome": "Bia", "carro": "", "carro_disponivel": False, "alternativa": ""},
])
def test_texto_reserva_tambem_passa(dados):
    loja = lojas.carregar_loja(1)
    for toque in (1, 2, 3):
        texto = rmk._texto_reserva(loja, dados, toque)
        assert _problemas_do_redator(texto) == [], texto


def test_modelos_loja_nao_guarda_texto():
    """O texto vem sempre do modelos.json: a tabela modelos_loja só guarda status e categoria."""
    colunas = {l["column_name"] for l in _ler(
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'modelos_loja'")}
    assert "texto" not in colunas


# ================================================================== 2. 1º toque em 20 h
class Enviador:
    def __init__(self):
        self.textos, self.modelos = [], []

    async def texto(self, loja_id, canal, lead_id, texto):
        self.textos.append(lead_id)
        return ResultadoEnvio(ok=True, id_externo="x")

    async def modelo(self, loja_id, lead_id, modelo, valores):
        self.modelos.append(lead_id)
        return ResultadoEnvio(ok=True, id_externo="y")


def _redator(*a):
    return "Oi! Conseguiu pensar no carro? Se quiser, separo um horário para você ver de perto.", Uso(100, 20, 0)


def _preparar_wa(lead, conversa_local: datetime):
    colocar_no_ar(1)
    lojas.salvar_config(1, {"modulos.remarketing": True, "remarketing.limite_mensal": 100}, "teste")
    quando = conversa_local.astimezone(timezone.utc)
    for direcao, desloca in (("cliente", -1), ("leo", 0)):        # a conversa termina na hora "conversa"
        _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) VALUES (?, 1, 'whatsapp', ?, 'x', ?)",
             (lead, direcao, para_banco(quando + timedelta(minutes=desloca))))
    _sql("INSERT INTO leads (lead_id, loja_id, nome) VALUES (?, 1, 'Ana')", (lead,))   # o modelo precisa do nome
    from app.templates import registrar_status
    for nome in ("retomada_geral", "retomada_interesse", "retomada_alternativa"):
        registrar_status(1, nome, "aprovado")


def _quando_sai(lead, de: datetime, ate: datetime):
    """O 1º momento (de hora em hora, no fuso da loja) em que o toque fica elegível, e se vai pela janela."""
    t = de
    while t <= ate:
        d = avaliar(1, lead, "whatsapp", t.astimezone(timezone.utc))
        if d.elegivel:
            return t, d.janela_aberta
        t += timedelta(minutes=30)
    return None, None


def test_padrao_e_20_horas():
    loja = lojas.carregar_loja(1)
    assert loja.get("remarketing.primeiro_toque_h") == 20
    assert lojas.MIN_HORAS_SEM_RESPOSTA == 20


def test_conversa_as_15h_sai_no_dia_seguinte_as_11h_pelo_redator():
    lead = "5581933330001"
    conversa = datetime(2026, 11, 3, 15, 0, tzinfo=RECIFE)                # terça 15h
    _preparar_wa(lead, conversa)
    quando, janela = _quando_sai(lead, conversa, conversa + timedelta(days=3))
    assert quando == datetime(2026, 11, 4, 11, 0, tzinfo=RECIFE) and janela is True
    env = Enviador()
    rmk.rodar_remarketing(quando.astimezone(timezone.utc), envio_real=True, redator=_redator, enviador=env,
                          lojas=[1], pausa_s=0)
    assert env.textos == [lead] and env.modelos == []                     # texto livre, sem modelo


def test_conversa_as_23h_tem_alvo_as_19h_e_como_19h_ja_e_fora_do_horario_sai_as_9h_por_modelo():
    """O alvo é 19:00 do dia seguinte (23h + 20 h). O horário de envio padrão é 09:00-19:00 e às 19:00
    já está FECHADO (o fim não entra). Então sai às 09:00 do outro dia, com a janela de 24 h fechada:
    por modelo. (Divergência do pedido, que esperava 19h: decisão para o analista no diário.)"""
    lead = "5581933330002"
    conversa = datetime(2026, 11, 3, 23, 0, tzinfo=RECIFE)                # terça 23h
    _preparar_wa(lead, conversa)
    d = avaliar(1, lead, "whatsapp", datetime(2026, 11, 4, 18, 59, tzinfo=RECIFE).astimezone(timezone.utc))
    assert d.motivo == "aguardando_intervalo"
    quando, janela = _quando_sai(lead, conversa, conversa + timedelta(days=3))
    assert quando == datetime(2026, 11, 5, 9, 0, tzinfo=RECIFE) and janela is False
    env = Enviador()
    rmk.rodar_remarketing(quando.astimezone(timezone.utc), envio_real=True, redator=_redator, enviador=env,
                          lojas=[1], pausa_s=0)
    assert env.modelos == [lead] and env.textos == []


def test_conversa_as_21h59_sai_as_17h59_pelo_redator():
    """O horário de envio de cada dia é o de envio (09:00-19:00) CORTADO pela abertura da loja (H13; a loja
    1 abre até 18:00). Conversa às 21:59 -> 17:59 do dia seguinte: dentro do horário e da janela."""
    lead = "5581933330004"
    conversa = datetime(2026, 11, 3, 21, 59, tzinfo=RECIFE)
    _preparar_wa(lead, conversa)
    d = avaliar(1, lead, "whatsapp", datetime(2026, 11, 4, 17, 59, tzinfo=RECIFE).astimezone(timezone.utc))
    assert d.elegivel and d.janela_aberta is True


def test_conversa_sabado_22h_sai_segunda_9h_por_modelo():
    lead = "5581933330003"
    conversa = datetime(2026, 11, 7, 22, 0, tzinfo=RECIFE)                # sábado 22h
    _preparar_wa(lead, conversa)
    quando, janela = _quando_sai(lead, conversa, conversa + timedelta(days=4))
    assert quando == datetime(2026, 11, 9, 9, 0, tzinfo=RECIFE) and janela is False
    env = Enviador()
    rmk.rodar_remarketing(quando.astimezone(timezone.utc), envio_real=True, redator=_redator, enviador=env,
                          lojas=[1], pausa_s=0)
    assert env.modelos == [lead]


def test_segundo_e_terceiro_toques_nao_mudam():
    loja = lojas.carregar_loja(1)
    assert list(loja.get("remarketing.intervalos_h")) == [48, 120, 288]


# ================================================================== 3. revisão desligada por padrão
def test_revisao_vem_desligada_na_regua_de_veiculos():
    proxima = {p["nome"]: p for p in regua.modelos_de_regua(lojas.carregar_loja(1))["proxima"]["passos"]}
    assert proxima["revisao"]["ativo"] is False
    assert all(p["ativo"] for nome, p in proxima.items() if nome != "revisao")


def test_revisao_desligada_nao_e_agendada_e_ligar_passa_a_agendar():
    from app import vendas
    from app.ator import como
    lojas.salvar_config(1, {"modulos.pos_venda": True}, "teste")
    _sql("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status) VALUES "
         "(1, 'Honda', 'Civic', 2019, 50000, 'Prata', 'Automático', 98000, 'disponivel')")
    carro = _ler("SELECT id FROM estoque WHERE loja_id = 1")[0]["id"]
    with como("Teste", "cliente", "painel", 1):
        vendas.registrar_venda(1, "5581922220009", carro, date(2026, 11, 2), "avista", vendedor="V",
                               agora=datetime(2026, 11, 2, 15, 0, tzinfo=timezone.utc))
    passos = {l["passo"] for l in _ler(
        "SELECT p.nome AS passo FROM regua_execucoes e JOIN regua_passos p ON p.id = e.passo_id WHERE e.lead_id = '5581922220009'")}
    assert "revisao" not in passos and "agradecimento" in passos
    revisao = next(p for p in regua.regua_ativa(1)["passos"] if p["nome"] == "revisao")
    regua.ligar_passo(1, revisao["id"], True)
    assert next(p for p in regua.regua_ativa(1)["passos"] if p["nome"] == "revisao")["ativo"]


# ================================================================== 4. reativação x pós-venda recente
def _contato(loja_id, fone):
    _sql("INSERT INTO contatos (loja_id, telefone, nome, consentimento) VALUES (?, ?, 'Ana', 1)", (loja_id, fone))


def _execucao(loja_id, fone, estado, executado_em):
    regua.garantir_regua(loja_id)
    atual = regua.regua_ativa(loja_id)
    passo = atual["passos"][0]
    _sql("INSERT INTO regua_execucoes (loja_id, regua_id, passo_id, lead_id, evento_tipo, evento_id, agendado_para, "
         "estado, executado_em) VALUES (?, ?, ?, ?, 'venda', 1, ?, ?, ?)",
         (loja_id, atual["id"], passo["id"], fone, para_banco(executado_em), estado, para_banco(executado_em)))


def _motivo(loja_id, fone, agora):
    from app import reativacao as rv
    contato = {"telefone": fone, "consentimento": 1}
    return rv.motivo_para_nao_reativar(rv.fotografia(loja_id, agora), contato, agora, 3)


AGORA = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)


def test_pos_venda_enviado_nos_ultimos_30_dias_pula_a_reativacao():
    _execucao(1, "5581911110001", "enviado", AGORA - timedelta(days=10))
    assert _motivo(1, "5581911110001", AGORA) == "pos_venda_recente"


def test_pos_venda_enviado_ha_mais_de_30_dias_nao_pula():
    _execucao(1, "5581911110002", "enviado", AGORA - timedelta(days=40))
    assert _motivo(1, "5581911110002", AGORA) is None


def test_pos_venda_agendado_continua_pulando():
    _execucao(1, "5581911110003", "agendado", AGORA + timedelta(days=10))
    assert _motivo(1, "5581911110003", AGORA) == "tem_pos_venda"


def test_pos_venda_de_outra_loja_nao_conta():
    b = criar_loja("Loja B Reativação")
    _execucao(b, "5581911110004", "enviado", AGORA - timedelta(days=5))
    assert _motivo(1, "5581911110004", AGORA) is None
    assert _motivo(b, "5581911110004", AGORA) == "pos_venda_recente"
