"""
Maratona 9, OP1: API do painel do OPERADOR (decisões D2 e D4). Offline, banco de teste, Redis falso, duas lojas.
- migração 32 (sessões do operador): sobe da 31 sem apagar dado, sem loja_id;
- sessão: só operador; só o hash no banco; vence; sair; pessoa desativada; csrf;
- entrar: cookie HttpOnly + Secure + SameSite=Strict só no caminho /api/operador; lojista não entra (mesma
  resposta); bloqueio por tentativas; o token nunca em log;
- toda rota (menos saúde e entrar) exige login; escrita sem CSRF recusada;
- sem login o pedido não vê nada; com login vê as duas lojas (modo sistema, como o Streamlit);
- respostas reais e dados falsos obedecem ao docs/api/operador.yaml; as rotas da API são as do contrato;
- Visão geral: saúde com banco, Redis, relógio, canais, IA, vigia, backup e fila; números; lojas;
- script do primeiro operador: senha forte mostrada uma vez, nova senha derruba as sessões, Registro sem senha.
"""
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fakeredis
import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

import banco
from banco import conectar
from app import autenticacao, sessoes_operador, vigia
from app import visao_geral as vg
from app import visao_operador
from app.api_operador.dependencias import CABECALHO_CSRF, CAMINHO_DO_COOKIE, COOKIE
from app.api_operador.main import PREFIXO, criar_app
from app.lojas import criar_loja

RAIZ = Path(__file__).resolve().parent.parent
API = RAIZ / "docs" / "api"
DOC = yaml.safe_load((API / "operador.yaml").read_text(encoding="utf-8"))
sys.path.insert(0, str(API))
sys.path.insert(0, str(RAIZ / "scripts"))
import conferir_mocks_operador  # noqa: E402
import criar_operador  # noqa: E402

BASE = "https://testserver"
SENHA = "Operador-Forte-2026"
EMAIL = "op@leo.com"
ENTRAR, SAIR, EU = (PREFIXO + r for r in ("/auth/entrar", "/auth/sair", "/auth/eu"))
VISAO, LOJAS = PREFIXO + "/visao-geral", PREFIXO + "/lojas"
PUBLICAS = {PREFIXO + "/saude", ENTRAR}


# ------------------------------------------------------------ ajudantes

def _um(sql, p=()):
    c = conectar()
    try:
        return c.execute(sql, p).fetchone()[0]
    finally:
        c.close()


def _exec(sql, p=()):
    c = conectar()
    try:
        c.execute(sql, p)
        c.commit()
    finally:
        c.close()


def _operador(email=EMAIL, nome="Op Teste"):
    return autenticacao.criar_usuario_com_login(None, nome, "operador", email, SENHA)


def _cliente():
    return TestClient(criar_app(), base_url=BASE)


def _entrar(cliente, email=EMAIL, senha=SENHA):
    r = cliente.post(ENTRAR, json={"email": email, "senha": senha})
    assert r.status_code == 200, r.text
    return r


def _schema(rota, metodo, status):
    schema = conferir_mocks_operador.esquema(DOC, rota, metodo, status, "resposta")
    return Draft202012Validator({**schema, "components": DOC["components"]})


def _confere(resposta, rota, metodo="get"):
    erros = [e.message for e in _schema(rota, metodo, str(resposta.status_code)).iter_errors(resposta.json())]
    assert erros == [], erros


def _rotas_da_app():
    caminhos = criar_app().openapi()["paths"]
    return {(m.upper(), p) for p, ops in caminhos.items() for m in ops
            if m in ("get", "post", "put", "patch", "delete")}


@pytest.fixture
def redis_falso(monkeypatch):
    cliente = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(vg, "cliente_redis", lambda: cliente)
    return cliente


@pytest.fixture
def duas_lojas():
    b = criar_loja("Loja B Operador", "veiculos")
    return 1, b


# ------------------------------------------------------------ migração 32

def test_migracao_32_cria_a_tabela_sem_loja_id():
    assert banco.VERSAO_SCHEMA >= 32
    assert _um("SELECT nome FROM migracoes_aplicadas WHERE versao = 32") == "sessoes_operador"
    assert banco.colunas("sessoes_operador") == ["id", "token_hash", "usuario_id", "criado_em", "expira_em",
                                                 "revogada_em", "origem"]
    assert "loja_id" not in banco.colunas("sessoes_operador")


def test_migracao_32_sobe_da_31_sem_perder_dado():
    import psycopg
    sql = (banco.PASTA_MIGRACOES / "032_sessoes_operador.sql").read_text(encoding="utf-8")
    with psycopg.connect(banco.url_do_dono()) as bruta:
        try:
            bruta.execute("DROP TABLE sessoes_operador")
            antes = bruta.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
            bruta.execute(sql)
            assert bruta.execute("SELECT COUNT(*) FROM sessoes_operador").fetchone() == (0,)
            assert bruta.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == antes
            bruta.execute(sql)                                            # rodar de novo não quebra
        finally:
            bruta.rollback()


# ------------------------------------------------------------ sessão

def test_sessao_so_para_operador_e_so_o_hash_no_banco():
    op = _operador()
    gestor = autenticacao.criar_usuario_com_login(1, "Gestor", "gestor", "g@loja.com", SENHA)
    with pytest.raises(sessoes_operador.SessaoInvalida):
        sessoes_operador.criar_sessao(gestor)
    nova = sessoes_operador.criar_sessao(op)
    assert _um("SELECT COUNT(*) FROM sessoes_operador WHERE token_hash = ?", (nova["token"],)) == 0
    sessao = sessoes_operador.ler_sessao(nova["token"])
    assert sessao["usuario_id"] == op and sessao["papel"] == "operador"
    assert sessao["csrf"] != nova["token"] and sessoes_operador.csrf_confere(sessao, nova["csrf"])
    assert not sessoes_operador.csrf_confere(sessao, "outro") and not sessoes_operador.csrf_confere(sessao, None)


def test_sessao_vence_em_12h_e_cai_ao_sair_ou_desativar():
    op = _operador()
    agora = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
    nova = sessoes_operador.criar_sessao(op, agora=agora)
    assert sessoes_operador.ler_sessao(nova["token"], agora=agora + timedelta(hours=11, minutes=59))
    assert sessoes_operador.ler_sessao(nova["token"], agora=agora + timedelta(hours=12, minutes=1)) is None
    outra = sessoes_operador.criar_sessao(op)
    sessoes_operador.revogar(outra["token"])
    assert sessoes_operador.ler_sessao(outra["token"]) is None
    terceira = sessoes_operador.criar_sessao(op)
    _exec("UPDATE usuarios SET ativo = 0 WHERE id = ?", (op,))
    assert sessoes_operador.ler_sessao(terceira["token"]) is None
    assert sessoes_operador.ler_sessao("curto") is None and sessoes_operador.ler_sessao(None) is None


# ------------------------------------------------------------ entrar, sair, eu

def test_entrar_grava_cookie_seguro_e_responde_o_contrato():
    _operador()
    cliente = _cliente()
    r = _entrar(cliente)
    _confere(r, "/auth/entrar", "post")
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(COOKIE + "=")
    baixo = cookie.lower()
    assert "httponly" in baixo and "secure" in baixo and "samesite=strict" in baixo
    assert f"path={CAMINHO_DO_COOKIE}".lower() in baixo
    token = cookie.split(";")[0].split("=", 1)[1]
    assert token not in r.text                                         # o token nunca vai no corpo
    assert r.json()["expira_em"].endswith("+00:00")
    eu = cliente.get(EU)
    assert eu.status_code == 200 and eu.json()["nome"] == "Op Teste"
    _confere(eu, "/auth/eu")


def test_lojista_e_senha_errada_recebem_a_mesma_resposta():
    _operador()
    autenticacao.criar_usuario_com_login(1, "Dono", "dono", "dono@loja.com", SENHA)
    cliente = _cliente()
    dono = cliente.post(ENTRAR, json={"email": "dono@loja.com", "senha": SENHA})
    errada = cliente.post(ENTRAR, json={"email": EMAIL, "senha": "Errada-Demais-1"})
    ninguem = cliente.post(ENTRAR, json={"email": "nao@existe.com", "senha": SENHA})
    assert dono.status_code == errada.status_code == ninguem.status_code == 401
    assert dono.json() == errada.json() == ninguem.json() == {
        "codigo": "credenciais_invalidas", "mensagem": "E-mail ou senha não conferem."}
    assert "set-cookie" not in dono.headers
    assert _um("SELECT COUNT(*) FROM sessoes_operador") == 0


def test_bloqueio_por_tentativas():
    _operador()
    cliente = _cliente()
    for _ in range(autenticacao.MAX_TENTATIVAS):
        cliente.post(ENTRAR, json={"email": EMAIL, "senha": "Errada-Demais-1"})
    r = cliente.post(ENTRAR, json={"email": EMAIL, "senha": SENHA})     # nem a senha certa passa agora
    assert r.status_code == 429 and r.json()["codigo"] == "muitas_tentativas"


def test_sair_exige_csrf_e_derruba_a_sessao():
    _operador()
    cliente = _cliente()
    csrf = _entrar(cliente).json()["csrf"]
    sem = cliente.post(SAIR)
    assert sem.status_code == 403 and sem.json()["codigo"] == "csrf_invalido"
    errado = cliente.post(SAIR, headers={CABECALHO_CSRF: "x" * 64})
    assert errado.status_code == 403
    assert cliente.post(SAIR, headers={CABECALHO_CSRF: csrf}).status_code == 204
    r = cliente.get(EU)
    assert r.status_code == 401 and r.json()["codigo"] == "nao_autenticado"


def test_cookie_do_lojista_nao_abre_a_api_do_operador():
    from app import sessoes
    gestor = autenticacao.criar_usuario_com_login(1, "Gestor", "gestor", "g@loja.com", SENHA)
    token = sessoes.criar_sessao(gestor, 1, "gestor")
    cliente = _cliente()
    cliente.cookies.set(COOKIE, token)
    assert cliente.get(EU).status_code == 401
    cliente.cookies.set("leo_sessao", token)
    assert cliente.get(VISAO).status_code == 401


def test_token_e_senha_nunca_vao_para_o_log(caplog):
    _operador()
    caplog.set_level(logging.DEBUG)
    r = _entrar(_cliente())
    token = r.headers["set-cookie"].split(";")[0].split("=", 1)[1]
    assert token not in caplog.text and SENHA not in caplog.text


# ------------------------------------------------------------ rotas

def test_as_rotas_da_api_sao_as_do_contrato():
    contrato = {(m.upper(), "/api/operador/v1" + p) for p, ops in DOC["paths"].items() for m in ops
                if m in ("get", "post", "put", "patch", "delete")}
    assert _rotas_da_app() == contrato
    assert all(p.startswith(PREFIXO + "/") for _, p in _rotas_da_app())


def test_toda_rota_menos_saude_e_entrar_exige_login():
    cliente = _cliente()
    for metodo, caminho in sorted(_rotas_da_app()):
        if caminho in PUBLICAS:
            continue
        r = cliente.request(metodo, caminho.replace("{loja_id}", "1"))
        assert r.status_code == 401, (metodo, caminho, r.status_code)
        assert r.json()["codigo"] == "nao_autenticado"


def test_saude_responde_sem_login_e_sem_docs():
    cliente = _cliente()
    assert cliente.get(PREFIXO + "/saude").json() == {"ok": True}
    for caminho in ("/docs", "/redoc", "/openapi.json"):
        assert cliente.get(caminho).status_code == 404


def test_api_do_operador_nao_esta_dentro_da_api_do_lojista():
    from app.api_painel.main import criar_app as app_do_lojista
    caminhos = app_do_lojista().openapi()["paths"]
    assert not any("operador" in p for p in caminhos)


def test_api_do_operador_so_usa_o_modo_sistema_depois_da_sessao():
    """Modo sistema na API do operador: achar a sessão, achar a pessoa no entrar e marcar o pedido
    depois da sessão conferida. Nada de declarar o processo inteiro."""
    usos = []
    for arquivo in sorted((RAIZ / "app" / "api_operador").rglob("*.py")):
        texto = arquivo.read_text(encoding="utf-8")
        assert "declarar_sistema(" not in texto, arquivo.name
        for linha in texto.splitlines():
            for nome in ("como_sistema(", "marcar_sistema_do_pedido("):
                if "banco." + nome in linha:
                    usos.append((arquivo.name, nome, linha.split(nome, 1)[1].split('"')[1]))
    assert sorted(usos) == [
        ("dependencias.py", "como_sistema(", "operador: achar a sessão pelo token"),
        ("dependencias.py", "marcar_sistema_do_pedido(", "operador: {sessao['nome']}"),
        ("rotas_auth.py", "como_sistema(", "operador: entrar (achar a pessoa pelo e-mail)"),
    ]


# ------------------------------------------------------------ visão geral

def test_sem_login_o_pedido_nao_ve_nada_e_com_sessao_ve_todas(duas_lojas):
    """O pedido começa sem marca: mesmo com o processo em modo sistema, nada com loja_id aparece antes da
    sessão. Depois da sessão (marcar_sistema_do_pedido), vê as duas lojas."""
    a, b = duas_lojas
    for loja in (a, b):
        _exec("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status) "
              "VALUES (?, 'Fiat', 'Uno', 2010, 1, 'Branco', 'Manual', 1000, 'disponivel')", (loja,))
    with banco.pedido_do_painel():
        assert _um("SELECT COUNT(*) FROM estoque") == 0
        banco.marcar_sistema_do_pedido("operador: teste")
        assert _um("SELECT COUNT(DISTINCT loja_id) FROM estoque") == 2
    with pytest.raises(RuntimeError):
        banco.marcar_sistema_do_pedido("fora de pedido")


def test_visao_geral_mostra_as_duas_lojas_e_obedece_ao_contrato(duas_lojas, redis_falso):
    _operador()
    a, b = duas_lojas
    cliente = _cliente()
    _entrar(cliente)
    r = cliente.get(VISAO)
    assert r.status_code == 200, r.text
    _confere(r, "/visao-geral")
    corpo = r.json()
    assert {l["loja_id"] for l in corpo["lojas"]} >= {a, b}
    chaves = [i["chave"] for i in corpo["saude"]]
    assert chaves == ["banco", "redis", "relogio", "webhook", "ia", "vigia", "backup", "fila"]
    assert corpo["numeros"]["lojas"] == sum(1 for l in corpo["lojas"] if l["ativa"])
    lista = cliente.get(LOJAS)
    _confere(lista, "/lojas")
    assert {l["nome"] for l in lista.json()["lojas"]} >= {"Loja B Operador"}


def test_visao_geral_sem_redis_diz_desconhecido(monkeypatch):
    def _sem_redis():
        raise ConnectionError("sem redis")
    monkeypatch.setattr(vg, "cliente_redis", _sem_redis)
    itens = {i["chave"]: i for i in visao_operador.saude()}
    assert itens["banco"]["nivel"] == "verde" and itens["redis"]["nivel"] == "vermelho"
    assert itens["vigia"]["nivel"] == itens["backup"]["nivel"] == itens["fila"]["nivel"] == "desconhecido"


def test_vigia_e_fila_na_saude(redis_falso):
    itens = {i["chave"]: i for i in visao_operador.saude()}
    assert itens["vigia"]["nivel"] == "amarelo"                        # o vigia não conferiu ainda
    assert itens["fila"]["nivel"] == "verde"
    vigia.anunciar_rodada(redis_falso, {})
    redis_falso.zadd("fila:pendentes", {"a": 1, "b": 2})
    itens = {i["chave"]: i for i in visao_operador.saude()}
    assert itens["vigia"]["nivel"] == "verde"
    assert itens["fila"]["nivel"] == "amarelo" and "2 mensagem" in itens["fila"]["texto"]
    vigia.anunciar_rodada(redis_falso, {"banco": "x", "peca:webhook": "y"})
    itens = {i["chave"]: i for i in visao_operador.saude()}
    assert itens["vigia"]["nivel"] == "amarelo" and len(itens["vigia"]["detalhes"]) == 2
    assert redis_falso.ttl(vigia.CHAVE_RODADA) > 0                     # some sozinho se o vigia parar


def test_gasto_de_ia_do_dia_por_loja(duas_lojas, redis_falso):
    a, b = duas_lojas
    agora = datetime.now(timezone.utc)
    _exec("INSERT INTO uso_custos (loja_id, lead_id, canal, execucao_id, custo_llm, criado_em) VALUES (?, 'x', 'whatsapp', 'e1', 0.5, ?)",
          (b, banco_texto(agora)))
    _exec("INSERT INTO uso_custos (loja_id, lead_id, canal, execucao_id, custo_llm, criado_em) VALUES (?, 'x', 'whatsapp', 'e2', 9.0, ?)",
          (b, banco_texto(agora - timedelta(days=40))))
    lojas = {l["loja_id"]: l for l in visao_operador.visao_geral(agora)["lojas"]}
    assert lojas[b]["gasto_ia_hoje"] == 0.5 and lojas[a]["gasto_ia_hoje"] == 0.0


def banco_texto(dt):
    from app.relogio import para_banco
    return para_banco(dt)


def test_visao_geral_sem_emoji(duas_lojas, redis_falso):
    texto = json.dumps(visao_operador.visao_geral(), ensure_ascii=False)
    assert not any(ord(c) > 0x2600 for c in texto)


# ------------------------------------------------------------ contrato e script

def test_dados_falsos_obedecem_ao_contrato():
    assert conferir_mocks_operador.conferir() == []


def test_script_cria_operador_com_senha_forte_que_entra():
    novo, senha = criar_operador.criar("Primeiro Operador", "primeiro@leo.com")
    assert len(senha) == criar_operador.TAMANHO_SENHA
    assert any(c.isdigit() for c in senha) and any(c.isupper() for c in senha)
    assert _um("SELECT papel FROM usuarios WHERE id = ?", (novo,)) == "operador"
    assert _um("SELECT loja_id FROM usuarios WHERE id = ?", (novo,)) is None
    registro = _um("SELECT string_agg(COALESCE(antes, '') || COALESCE(depois, ''), ' ') FROM registro_acoes")
    assert senha not in (registro or "")
    cliente = _cliente()
    _entrar(cliente, "primeiro@leo.com", senha)
    nova = criar_operador.nova_senha("primeiro@leo.com")
    assert nova != senha
    assert cliente.get(EU).status_code == 401                          # a sessão aberta caiu
    _entrar(_cliente(), "primeiro@leo.com", nova)


def test_script_recusa_nova_senha_de_quem_nao_e_operador(capsys):
    autenticacao.criar_usuario_com_login(1, "Dono", "dono", "dono@loja.com", SENHA)
    assert criar_operador.main(["nova-senha", "dono@loja.com"]) == 1
    assert "Recusado" in capsys.readouterr().out


def test_script_mostra_a_senha_so_na_tela(capsys):
    assert criar_operador.main(["criar", "Outro Operador", "outro@leo.com"]) == 0
    saida = capsys.readouterr().out
    assert "aparece só agora" in saida
