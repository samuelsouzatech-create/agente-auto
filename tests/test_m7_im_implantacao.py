"""
Maratona 7, IM: implantação sem terminal. OFFLINE (bots falsos; nada sai do computador), duas lojas.

1. Token no cofre pela tela Canais (só grava, confere o id do bot).
2. "Descobrir meu número" do Telegram (link do bot de avisos com código de uso único).
3. Serviço único de bots (liga todos os bots dos canais Telegram ativos; loja nova entra sozinha;
   a tela mostra se o bot está ouvindo).
4. A chave geral de envio real do servidor aparece nas telas.
5. Checklist e ajudas.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from app import cofre, lojas
from app.ator import como_sistema
from app.canais import cadastrar_canal, listar_canais
from app.lojas import criar_loja
from app.relogio import para_banco
from app.usuarios import criar_usuario
from banco import conectar

RAIZ = Path(__file__).resolve().parents[1]
TOKEN_A = "111111:AAAA_falso_bot_loja_a"
TOKEN_B = "222222:BBBB_falso_bot_loja_b"


def _ler(sql, args=()):
    c = conectar()
    try:
        return [dict(l) for l in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def _sql(sql, args=()):
    c = conectar()
    c.execute(sql, args)
    c.commit()
    c.close()


@pytest.fixture
def chave(monkeypatch):
    monkeypatch.setenv("LEO_CHAVE_MESTRA", cofre.nova_chave())


def _canal(loja_id, bot_id):
    cadastrar_canal(loja_id, "telegram", bot_id, permitir_mover=False)
    return next(c["id"] for c in listar_canais(loja_id) if c["id_externo"] == bot_id)


# ================================================================== 1. token pela tela
def test_colar_o_token_grava_no_cofre_e_confere_o_robo(chave):
    from app.equipe_canais import TokenRecusado, guardar_token_do_canal
    b = criar_loja("Loja B Token")
    canal_a = _canal(1, "111111")
    canal_b = _canal(b, "222222")
    with pytest.raises(TokenRecusado, match="outro robô"):
        guardar_token_do_canal(1, canal_a, TOKEN_B)
    with pytest.raises(TokenRecusado, match="não parece"):
        guardar_token_do_canal(1, canal_a, "abc")
    with pytest.raises(TokenRecusado, match="não é desta loja"):
        guardar_token_do_canal(1, canal_b, TOKEN_B)                       # a loja A não mexe no canal da B
    with pytest.raises(TokenRecusado):
        guardar_token_do_canal(1, canal_a, "   ")
    texto = guardar_token_do_canal(1, canal_a, f"  {TOKEN_A}  ")
    assert TOKEN_A not in texto and "cofre" in texto                     # nunca mostra de volta
    assert cofre.ler_token(1, "telegram", "111111") == TOKEN_A
    assert cofre.ler_token(b, "telegram", "222222") is None
    guardado = _ler("SELECT token_cifrado FROM cofre_credenciais WHERE loja_id = 1")[0]["token_cifrado"]
    assert TOKEN_A not in guardado                                        # cifrado
    from app.equipe_canais import canais_da_loja
    assert [c["chave"] for c in canais_da_loja(1) if c["id"] == canal_a] == ["encontrada"]


def test_sem_cofre_ligado_o_token_e_recusado(monkeypatch):
    from app.equipe_canais import TokenRecusado, guardar_token_do_canal
    monkeypatch.delenv("LEO_CHAVE_MESTRA", raising=False)
    canal = _canal(1, "111111")
    with pytest.raises(TokenRecusado, match="cofre"):
        guardar_token_do_canal(1, canal, TOKEN_A)


def test_ajuda_do_nome_da_chave_fala_do_cofre():
    from app.equipe_canais import AJUDA_NOME_CHAVE, AJUDA_TOKEN
    assert "cofre" in AJUDA_NOME_CHAVE and "Deixe vazio" in AJUDA_NOME_CHAVE
    assert "nunca aparece" in AJUDA_TOKEN


# ================================================================== 2. descobrir meu número
def test_descobrir_o_numero_da_pessoa_da_equipe():
    from app import codigos_telegram as ct
    b = criar_loja("Loja B Codigo")
    carlos = criar_usuario(1, "Carlos", "vendedor")
    bia = criar_usuario(b, "Bia", "vendedor")
    with pytest.raises(ValueError):
        ct.gerar_codigo(1, "usuario", usuario_id=bia)                     # pessoa de outra loja
    codigo = ct.gerar_codigo(1, "usuario", usuario_id=carlos)
    assert ct.link_do_bot("@AvisosLeoBot", codigo) == f"https://t.me/AvisosLeoBot?start={codigo}"
    assert codigo not in str(_ler("SELECT * FROM codigos_telegram"))     # no banco, só o hash
    assert ct.situacao_do_codigo(1, codigo) == "esperando"
    with como_sistema("Serviço de bots", "webhook"):
        assert ct.usar_codigo(f"/start {codigo}", 5550001) == ct.RESPOSTA_OK_USUARIO
        assert ct.usar_codigo(f"/start {codigo}", 5550002) == ct.RESPOSTA_INVALIDO   # uma vez só
    assert _ler("SELECT contato_telegram FROM usuarios WHERE id = ?", (carlos,))[0]["contato_telegram"] == "5550001"
    assert _ler("SELECT contato_telegram FROM usuarios WHERE id = ?", (bia,))[0]["contato_telegram"] in (None, "")
    assert ct.situacao_do_codigo(1, codigo) == "usado"
    assert ct.situacao_do_codigo(b, codigo) == "vencido"                 # a loja B não vê o código da A


def test_descobrir_o_numero_de_teste_e_codigo_vencido():
    from app import codigos_telegram as ct
    from app.estado_loja import listar_numeros_de_teste
    codigo = ct.gerar_codigo(1, "numero_teste", nome="Samuel")
    with como_sistema("Serviço de bots", "webhook"):
        assert ct.usar_codigo(codigo, "7770001") == ct.RESPOSTA_OK_TESTE
    assert [(n["id_externo"], n["nome"]) for n in listar_numeros_de_teste(1)
            if n["tipo_de_canal"] == "telegram"] == [("7770001", "Samuel")]
    velho = ct.gerar_codigo(1, "numero_teste", agora=datetime.now(timezone.utc) - timedelta(hours=25))
    with como_sistema("Serviço de bots", "webhook"):
        assert ct.usar_codigo(velho, "7770002") == ct.RESPOSTA_INVALIDO
        assert ct.usar_codigo("/start", "7770003") == ct.RESPOSTA_INVALIDO
        assert ct.usar_codigo("oi", "7770003") == ct.RESPOSTA_INVALIDO


def test_link_sem_bot_de_avisos_explica(monkeypatch):
    from app import codigos_telegram as ct
    from app import config
    monkeypatch.delenv("TELEGRAM_AVISOS_BOT_NOME", raising=False)
    monkeypatch.setattr(config, "TELEGRAM_AVISOS_TOKEN", "")
    with pytest.raises(ValueError, match="bot de avisos"):
        ct.link_para(1, "numero_teste")
    monkeypatch.setenv("TELEGRAM_AVISOS_BOT_NOME", "@AvisosLeoBot")
    link, codigo = ct.link_para(1, "numero_teste", nome="Ana")
    assert link == f"https://t.me/AvisosLeoBot?start={codigo}"


def test_bot_de_avisos_responde_o_codigo_no_modo_sistema():
    from app import codigos_telegram as ct
    from app.servico_bots import responder_codigo
    carlos = criar_usuario(1, "Carlos", "vendedor")
    codigo = ct.gerar_codigo(1, "usuario", usuario_id=carlos)
    assert asyncio.run(responder_codigo(f"/start {codigo}", 4440001)) == ct.RESPOSTA_OK_USUARIO


# ================================================================== 3. serviço único de bots
class BotFalso:
    ligados: list = []

    def __init__(self, token, loja_id, bot_id, falha=False):
        self.token, self.loja_id, self.bot_id, self.falha = token, loja_id, bot_id, falha
        self.ouvindo = False

    async def iniciar(self):
        if self.falha:
            raise RuntimeError("token recusado (falso)")
        self.ouvindo = True

    async def parar(self):
        self.ouvindo = False


def test_servico_liga_todos_os_bots_e_loja_nova_entra_sozinha(chave):
    from app.servico_bots import Gerente, bot_ouvindo
    b = criar_loja("Loja B Bots")
    canal_a, canal_b = _canal(1, "111111"), _canal(b, "222222")
    cofre.guardar_token(1, "telegram", "111111", TOKEN_A)
    cofre.guardar_token(b, "telegram", "222222", TOKEN_B)
    criados = []

    def fabrica(token, loja_id, bot_id):
        bot = BotFalso(token, loja_id, bot_id)
        criados.append(bot)
        return bot

    g = Gerente(fabrica)
    agora = datetime.now(timezone.utc)
    r = asyncio.run(g.sincronizar(agora))
    assert r["ligados"] == 2 and r["novos"] == 2
    assert {(x.loja_id, x.bot_id) for x in criados} == {(1, "111111"), (b, "222222")}
    assert bot_ouvindo(1, canal_a, agora)[0] and bot_ouvindo(b, canal_b, agora)[0]
    assert not bot_ouvindo(1, canal_b, agora)[0]                          # a loja A não vê o bot da B
    # loja nova entra sem reiniciar
    c = criar_loja("Loja C Bots")
    canal_c = _canal(c, "333333")
    cofre.guardar_token(c, "telegram", "333333", "333333:CCCC_falso")
    r = asyncio.run(g.sincronizar(agora + timedelta(minutes=1)))
    assert r == {"ligados": 3, "novos": 1, "parados": 0, "com_erro": 0}
    assert bot_ouvindo(c, canal_c, agora + timedelta(minutes=1))[0]
    # canal desativado sai; token trocado religa
    _sql("UPDATE canais SET ativo = 0 WHERE id = ?", (canal_b,))
    cofre.guardar_token(1, "telegram", "111111", "111111:AAAA_token_novo")
    r = asyncio.run(g.sincronizar(agora + timedelta(minutes=2)))
    assert r["ligados"] == 2 and r["parados"] == 2 and r["novos"] == 1
    assert not [x for x in criados if x.bot_id == "222222" and x.ouvindo]
    assert [x.token for x in criados if x.bot_id == "111111" and x.ouvindo] == ["111111:AAAA_token_novo"]
    # sem sinal há mais de 3 min: a tela mostra parado
    ouvindo, texto = bot_ouvindo(1, canal_a, agora + timedelta(minutes=10))
    assert not ouvindo and "não dá sinal" in texto
    asyncio.run(g.parar_todos())
    assert not [x for x in criados if x.ouvindo]


def test_bot_que_nao_liga_e_canal_sem_token_aparecem_parados(chave):
    from app.servico_bots import Gerente, bot_ouvindo
    canal_a = _canal(1, "111111")
    b = criar_loja("Loja B Sem Token")
    canal_b = _canal(b, "222222")                                         # sem token nenhum
    cofre.guardar_token(1, "telegram", "111111", TOKEN_A)
    g = Gerente(lambda t, l, i: BotFalso(t, l, i, falha=True))
    r = asyncio.run(g.sincronizar())
    assert r["ligados"] == 0 and r["com_erro"] == 2
    assert bot_ouvindo(1, canal_a) == (False, "Bot parado: o bot não ligou (confira o token).")
    assert bot_ouvindo(b, canal_b) == (False, "Bot parado: sem a chave do bot.")


def test_bot_de_avisos_liga_junto_se_configurado(chave):
    from app.servico_bots import Gerente
    avisos = []

    def fabrica_avisos(token):
        bot = BotFalso(token, None, "avisos")
        avisos.append(bot)
        return bot
    g = Gerente(lambda t, l, i: BotFalso(t, l, i), fabrica_avisos, "999:avisos")
    asyncio.run(g.sincronizar())
    asyncio.run(g.sincronizar())
    assert len(avisos) == 1 and avisos[0].ouvindo                       # liga uma vez


def test_atendimento_usa_a_loja_do_bot_que_recebeu():
    from app.api import telegram_bot as tb
    tb.LOJA_DO_BOT = None
    with pytest.raises(Exception):
        tb._loja_do_bot()
    tb._LOJA_DO_UPDATE.set(2)
    assert tb._loja_do_bot() == 2
    tb._LOJA_DO_UPDATE.set(None)


def test_docker_liga_o_servico_unico_so_com_o_perfil():
    compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    servico = compose["services"]["telegram"]
    assert servico["command"] == ["python", "-m", "app.servico_bots"]
    assert servico["profiles"] == ["telegram"]


# ================================================================== 4. chave geral do servidor
def test_chave_geral_aparece_em_palavras(monkeypatch):
    from app.modo_envio import chave_geral_na_tela
    for v in ("REMARKETING_ENVIO_REAL", "POS_VENDA_ENVIO_REAL", "REATIVACAO_ENVIO_REAL"):
        monkeypatch.delenv(v, raising=False)
    t = chave_geral_na_tela()
    assert t["ligadas"] == [] and "DESLIGADO" in t["texto"] and "ENVIO_REAL" not in t["texto"]
    monkeypatch.setenv("REMARKETING_ENVIO_REAL", "1")
    t = chave_geral_na_tela()
    assert t["ligadas"] == ["Retomadas"] and "ligado para retomadas" in t["texto"]
    for v in ("POS_VENDA_ENVIO_REAL", "REATIVACAO_ENVIO_REAL"):
        monkeypatch.setenv(v, "1")
    assert chave_geral_na_tela()["desligadas"] == []


def test_telas_de_envios_e_resumo_mostram_a_chave_geral():
    for tela in ("mensagens_automaticas.py", "resumo.py"):
        assert "chave_geral_na_tela" in (RAIZ / "paginas" / "operador" / tela).read_text(encoding="utf-8")


# ================================================================== 5. checklist e ajudas
def test_checklist_sem_nomes_de_tela_velhos_e_com_limite_e_taxa():
    from app.implantacao import ITENS, OBRIGATORIO, ORDEM_DOS_PASSOS, RECOMENDADO, checklist
    textos = " ".join(i.ajuda for i in ITENS)
    assert "Usuários" not in textos and "Lojas e canais" not in textos
    niveis = {i.chave: i.nivel for i in ITENS}
    assert niveis["limite_mensal"] == OBRIGATORIO and niveis["taxa_financiamento"] == RECOMENDADO
    b = criar_loja("Loja B Checklist")
    lojas.salvar_config(1, {"remarketing.limite_mensal": 500, "financiamento.taxa_mensal": 0.0199},
                        "teste", papel="operador")
    a = {i["chave"]: i for i in checklist(1)}
    outra = {i["chave"]: i for i in checklist(b)}
    assert a["limite_mensal"]["feito"] and a["taxa_financiamento"]["feito"]
    assert not outra["limite_mensal"]["feito"] and not outra["taxa_financiamento"]["feito"]
    assert "1,99% ao mês" in a["taxa_financiamento"]["detalhe"]
    assert len(ORDEM_DOS_PASSOS) >= 8 and "Colar o token" in " ".join(ORDEM_DOS_PASSOS)


def test_campo_de_horario_explica_que_e_da_equipe():
    from app.config_tela import CAMPOS
    campo = next(c for c in CAMPOS if c.chave == "atendimento.horario_humano")
    assert "EQUIPE" in campo.ajuda and "24 h" in campo.ajuda
