"""
Correções 1, A5: "Tratar como cliente durante o teste" (migração 36).

Número de teste que também é de alguém da Equipe: a tela avisa "Esta pessoa é da equipe e será tratada como equipe"
e oferece a opção. Ligada, a pessoa conversa com o robô da loja como cliente por 24 h (vence sozinha); ligar,
desligar e vencer vão para o Registro; os avisos da equipe não mudam e o item Equipe da implantação continua verde.
Offline, LLM falso, duas lojas.
"""
import asyncio
from datetime import timedelta

import pytest
from langchain_core.messages import AIMessage, HumanMessage

import banco
from app import ator, implantacao, lojas
from app import tratar_como_cliente as tc
from app.relogio import agora_utc

LOJA_A, LOJA_B = 1, 2
CHAT = "5550303"


def _sql(sql, parametros=()):
    conexao = banco.conectar()
    try:
        cursor = conexao.execute(sql, parametros)
        conexao.commit()
        return cursor
    finally:
        conexao.close()


def _ler(sql, parametros=()):
    conexao = banco.conectar()
    try:
        return [dict(l) for l in conexao.execute(sql, parametros).fetchall()]
    finally:
        conexao.close()


@pytest.fixture
def numero():
    for loja_id in (LOJA_A, LOJA_B):
        if not _ler("SELECT id FROM lojas WHERE id = ?", (loja_id,)):
            _sql("INSERT INTO lojas (id, nome, segmento, config) VALUES (?, ?, 'veiculos', '{}')",
                 (loja_id, f"Loja {loja_id}"))
    lojas.limpar_cache()
    _sql("INSERT INTO usuarios (loja_id, nome, papel, contato_telegram, ativo) VALUES (1, 'Juliana', 'gestor', ?, 1)",
         (CHAT,))
    _sql("INSERT INTO numeros_de_teste (loja_id, tipo_de_canal, id_externo, nome, ativo) VALUES (1, 'telegram', ?, "
         "'Samuel', 1)", (CHAT,))
    _sql("INSERT INTO numeros_de_teste (loja_id, tipo_de_canal, id_externo, nome, ativo) VALUES (1, 'telegram', "
         "'5559998', 'Cliente de teste', 1)")
    return _ler("SELECT id FROM numeros_de_teste WHERE id_externo = ?", (CHAT,))[0]["id"]


class GrafoFalso:
    def __init__(self):
        self.entradas = []

    def invoke(self, entrada, config=None):
        self.entradas.append(entrada)
        return {"messages": [HumanMessage(content=entrada["messages"][0].content), AIMessage(content="Oi!")]}


def _turno(texto="oi"):
    from app.core.turno import executar_turno
    grafo = GrafoFalso()
    asyncio.run(executar_turno(LOJA_A, "telegram", CHAT, texto, grafo=grafo))
    return grafo.entradas[0]["equipe"]


def _acoes():
    return [l["acao"] for l in _ler("SELECT acao FROM registro_acoes WHERE acao LIKE 'tratar_como_cliente%' "
                                    "ORDER BY id")]


# ------------------------------------------------------------------ migração 36

def test_migracao_36_cria_a_coluna():
    assert banco.VERSAO_SCHEMA >= 36
    assert _ler("SELECT nome FROM migracoes_aplicadas WHERE versao = 36") == [{"nome": "tratar_como_cliente"}]
    assert "cliente_ate" in banco.colunas("numeros_de_teste")


def test_migracao_36_sobe_da_35_sem_perder_dado():
    import psycopg
    sql = (banco.PASTA_MIGRACOES / "036_tratar_como_cliente.sql").read_text(encoding="utf-8")
    with psycopg.connect(banco.url_do_dono()) as bruta:
        try:
            bruta.execute("INSERT INTO lojas (id, nome, segmento, config) VALUES (77, 'Antiga', 'veiculos', '{}') "
                          "ON CONFLICT (id) DO NOTHING")
            bruta.execute("INSERT INTO numeros_de_teste (loja_id, tipo_de_canal, id_externo, ativo) "
                          "VALUES (77, 'telegram', '123', 1)")
            bruta.execute("SET CONSTRAINTS ALL IMMEDIATE")              # resolve a checagem adiada antes do ALTER
            bruta.execute("ALTER TABLE numeros_de_teste DROP COLUMN cliente_ate")
            antes = bruta.execute("SELECT COUNT(*) FROM numeros_de_teste").fetchone()[0]
            bruta.execute(sql)
            assert bruta.execute("SELECT COUNT(*) FROM numeros_de_teste").fetchone()[0] == antes
            assert bruta.execute("SELECT cliente_ate FROM numeros_de_teste WHERE id_externo = '123'").fetchone() \
                == (None,)
            bruta.execute(sql)                                            # rodar de novo não quebra
        finally:
            bruta.rollback()


# ------------------------------------------------------------------ a regra

def test_da_equipe_e_tratado_como_equipe_ate_ligar(numero):
    assert _turno()["papel"] == "gestor"
    tc.ligar(LOJA_A, numero)
    assert _turno() == {}                                               # agora é cliente
    tc.desligar(LOJA_A, numero)
    assert _turno()["papel"] == "gestor"
    assert _acoes() == ["tratar_como_cliente_ligar", "tratar_como_cliente_desligar"]


def test_vence_sozinho_em_24_horas_com_registro(numero):
    agora = agora_utc()
    tc.ligar(LOJA_A, numero, agora=agora)
    assert tc.ligado_para(LOJA_A, "telegram", CHAT, agora=agora + timedelta(hours=23, minutes=59))
    assert not tc.ligado_para(LOJA_A, "telegram", CHAT, agora=agora + timedelta(hours=24, minutes=1))
    assert tc.vencer_os_passados(agora=agora + timedelta(hours=23)) == {"vencidos": 0}
    assert tc.vencer_os_passados(agora=agora + timedelta(hours=25)) == {"vencidos": 1}
    assert tc.vencer_os_passados(agora=agora + timedelta(hours=26)) == {"vencidos": 0}
    assert _acoes() == ["tratar_como_cliente_ligar", "tratar_como_cliente_venceu"]
    assert _ler("SELECT cliente_ate FROM numeros_de_teste WHERE id = ?", (numero,)) == [{"cliente_ate": None}]


def test_numero_que_nao_e_da_equipe_nao_liga(numero):
    outro = _ler("SELECT id FROM numeros_de_teste WHERE id_externo = '5559998'")[0]["id"]
    with pytest.raises(tc.NaoPode, match="não é de ninguém da equipe"):
        tc.ligar(LOJA_A, outro)


def test_outra_loja_nao_liga_o_numero_da_a(numero):
    with pytest.raises(tc.NaoPode):
        tc.ligar(LOJA_B, numero)
    assert _acoes() == []


def test_so_o_operador_liga(numero):
    from app.estado_loja import SoOperador
    with ator.como("Dono", "cliente", "painel", LOJA_A):
        with pytest.raises(SoOperador):
            tc.ligar(LOJA_A, numero)


def test_item_equipe_continua_verde_e_avisos_nao_mudam(numero):
    antes = implantacao._automaticos(lojas.carregar_loja(LOJA_A))["equipe"]
    tc.ligar(LOJA_A, numero)
    depois = implantacao._automaticos(lojas.carregar_loja(LOJA_A))["equipe"]
    assert antes[0] is True and depois[0] is True
    assert _ler("SELECT contato_telegram FROM usuarios WHERE nome = 'Juliana'") == [{"contato_telegram": CHAT}]


def test_lista_de_numeros_mostra_o_aviso_e_a_situacao(numero):
    from app.equipe_canais import numeros_de_teste_da_loja
    item = next(n for n in numeros_de_teste_da_loja(LOJA_A) if n["id"] == numero)
    assert item["pessoa_da_equipe"] == "Juliana" and item["aviso_equipe"] == tc.TEXTO_AVISO
    assert item["tratar_como_cliente"] is False and "tratar_como_cliente_ate" not in item
    tc.ligar(LOJA_A, numero)
    item = next(n for n in numeros_de_teste_da_loja(LOJA_A) if n["id"] == numero)
    assert item["tratar_como_cliente"] is True and item["tratar_como_cliente_ate"].startswith("Tratada como cliente até")
    comum = next(n for n in numeros_de_teste_da_loja(LOJA_A) if n["id"] != numero)
    assert "pessoa_da_equipe" not in comum


# ------------------------------------------------------------------ API do operador

def test_api_liga_e_desliga(numero):
    from app.api_operador.dependencias import CABECALHO_CSRF
    from app.api_operador.main import PREFIXO
    from tests.test_op1_api_operador import _cliente, _confere, _entrar, _operador
    _operador(nome="Op Teste")
    c = _cliente()
    c.headers[CABECALHO_CSRF] = _entrar(c).json()["csrf"]
    rota = f"{PREFIXO}/lojas/{LOJA_A}/numeros-de-teste/{numero}/tratar-como-cliente"
    r = c.put(rota, json={"ligado": True})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/numeros-de-teste/{numero_id}/tratar-como-cliente", "put")
    item = next(n for n in r.json()["numeros_de_teste"] if n["id"] == numero)
    assert item["tratar_como_cliente"] is True
    r = c.put(rota, json={"ligado": False})
    assert r.status_code == 200 and "volta a ser tratada como equipe" in r.json()["mensagem"]
    r = c.put(f"{PREFIXO}/lojas/{LOJA_B}/numeros-de-teste/{numero}/tratar-como-cliente", json={"ligado": True})
    assert r.status_code == 404
