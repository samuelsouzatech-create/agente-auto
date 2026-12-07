"""
OC3 (Maratona 8): campos sem uso, fila durável e custo do embedding. OFFLINE, IA falsa, duas lojas.

1. Campos: a espera de juntar mensagens é a da loja (2 a 20 s); "Posts que valem" vale; a revisão por
   km saiu; o prazo de guarda dos dados apaga (o mesmo caminho da exclusão da Meta, SE0) e começa
   desligado; e uma catraca: campo da tela que nenhum código lê faz o teste falhar.
2. Fila durável: a mensagem fica no Redis antes do "200"; o processo que morre na espera ou no meio do
   turno é retomado e o cliente recebe EXATAMENTE uma resposta.
3. Custo do embedding (indexar e cada busca) em uso_custos, na loja certa.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import pathlib
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import banco
from app import lojas
from app.estado_loja import colocar_no_ar
from app.lojas import criar_loja
from app.relogio import para_banco
from banco import conectar

RAIZ = pathlib.Path(__file__).resolve().parents[1]
AGORA = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)          # segunda, 12:00 em Recife
SEGREDO = "segredo-falso-oc3"


def _exec(sql, args=()):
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


def _msg(loja, lead, direcao, texto, quando, canal="whatsapp"):
    _exec("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) VALUES (?, ?, ?, ?, ?, ?)",
          (lead, loja, canal, direcao, texto, para_banco(quando)))


@pytest.fixture
def loja_b():
    loja = criar_loja("Loja B OC3")
    colocar_no_ar(loja)
    return loja


# ================================================================== 1. campos
def test_espera_de_juntar_mensagens_e_a_da_loja(loja_b, monkeypatch):
    from app import redis_debounce as rd
    monkeypatch.setattr(rd, "DEBOUNCE_SEGUNDOS", None)
    lojas.salvar_config(1, {"atendimento.debounce_s": 3}, "teste")
    assert rd.espera_da_loja(1) == 3
    assert rd.espera_da_loja(loja_b) == 8                   # a outra loja continua no padrão
    lojas.salvar_config(loja_b, {"atendimento.debounce_s": 20}, "teste")
    assert rd.espera_da_loja(loja_b) == 20 and rd.espera_da_loja(1) == 3
    monkeypatch.setattr(rd, "DEBOUNCE_SEGUNDOS", 0.1)        # os testes e a bancada ainda fixam
    assert rd.espera_da_loja(1) == 0.1


@pytest.mark.parametrize("valor", [1, 1.9, 21, 60])
def test_espera_fora_de_2_a_20_segundos_nao_grava(valor):
    with pytest.raises(Exception):
        lojas.salvar_config(1, {"atendimento.debounce_s": valor}, "teste")


def test_a_rajada_espera_o_tempo_da_loja(monkeypatch):
    """Com a loja em 2 s, a execução dona da rajada dorme 2 s (não os 8 fixos de antes)."""
    import fakeredis
    from app import redis_debounce as rd
    falso = fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer(), decode_responses=True)
    monkeypatch.setattr(rd, "redis_cliente", falso)
    monkeypatch.setattr(rd, "DEBOUNCE_SEGUNDOS", None)
    lojas.salvar_config(1, {"atendimento.debounce_s": 2}, "teste")
    dormiu = []

    async def dormir(s):
        dormiu.append(s)
    monkeypatch.setattr(rd.asyncio, "sleep", dormir)
    assert asyncio.run(rd.acumular_e_esperar("5581900000001", "oi", loja_id=1)) == "oi"
    assert dormiu == [2.0]


def _comentario(media_id="", ad_id=""):
    return SimpleNamespace(media_id=media_id, ad_id=ad_id)


def test_posts_que_valem(loja_b):
    from app.comentarios_instagram import post_vale
    lojas.salvar_config(1, {"instagram.posts_comentario": ["1790001", "ad-77"]}, "teste")
    loja = lojas.carregar_loja(1)
    assert post_vale(loja, _comentario("1790001"))
    assert post_vale(loja, _comentario("999", ad_id="ad-77"))           # anúncio escolhido
    assert not post_vale(loja, _comentario("1790002"))                  # outro post: não responde
    outra = lojas.carregar_loja(loja_b)                                  # padrão: todos
    assert post_vale(outra, _comentario("1790002"))
    lojas.salvar_config(1, {"instagram.posts_comentario": "todos"}, "teste")
    assert post_vale(lojas.carregar_loja(1), _comentario("qualquer"))


def test_comentario_de_outro_post_nao_recebe_mensagem(monkeypatch):
    from app import comentarios_instagram as ci
    lojas.salvar_config(1, {"modulos.instagram": True, "instagram.responder_comentarios": True,
                            "instagram.palavras_comentario": ["quanto"],
                            "instagram.posts_comentario": ["1790001"]}, "teste")
    monkeypatch.setattr("app.estado_loja.pode_responder", lambda *a, **k: True)

    def nao_pode_chamar_o_canal(loja_id):
        raise AssertionError("não devia chegar ao canal")
    monkeypatch.setattr(ci, "FABRICA_DO_CANAL", nao_pode_chamar_o_canal)
    from app.channels.instagram import Comentario
    c = Comentario(id_conta="conta-loja-oc3", comment_id=f"c-{uuid.uuid4().hex[:8]}", autor_id="5550001",
                   texto="quanto custa?", media_id="1790999", hora=int(AGORA.timestamp()))
    assert asyncio.run(ci.tratar_comentario(1, c, agora=AGORA)) == "outro_post"


def test_revisao_por_km_saiu_da_tela_e_da_configuracao():
    from app.config_tela import CAMPOS
    assert "pos_venda.revisao_km" not in {c.chave for c in CAMPOS}
    assert "revisao_km" not in (lojas.PADROES.get("pos_venda") or {})
    with pytest.raises(Exception):
        lojas.salvar_config(1, {"pos_venda.revisao_km": 10000}, "teste")


def test_prazo_de_guarda_comeca_desligado_e_a_tela_diz_por_que():
    from app.config_tela import CAMPOS
    from app.retencao import prazo_da_loja
    campo = next(c for c in CAMPOS if c.chave == "dados.retencao_dias")
    assert "Desligado até o prazo ser definido em contrato" in campo.ajuda
    assert prazo_da_loja(lojas.carregar_loja(1)) is None


# ------------------------------------------------ a catraca: campo de tela que nenhum código lê
_LEITURA_DINAMICA = {
    # chave da tela -> como o código lê (f-string com o nome)
    "modulos.": re.compile(r"modulo_(?:ativo|ligado)\([^)]*\"{nome}\"|_modulo\([^)]*\"{nome}\"|\"{nome}\": \["),
    "envio_real.": re.compile(r"f\"envio_real\.\{tipo\}\""),
}


def _fontes() -> dict[str, str]:
    fontes = {}
    for pasta in ("app", "segmentos", "tools"):
        for p in (RAIZ / pasta).rglob("*"):
            if p.suffix not in (".py", ".json") or "__pycache__" in p.parts:
                continue
            rel = p.relative_to(RAIZ).as_posix()
            if rel in ("app/config_tela.py", "app/lojas.py"):     # a tela e a validação não contam
                continue
            fontes[rel] = p.read_text(encoding="utf-8")
    return fontes


def _lido(chave: str, texto_todo: str) -> bool:
    if f'"{chave}"' in texto_todo or f"'{chave}'" in texto_todo:
        return True
    for prefixo, padrao in _LEITURA_DINAMICA.items():
        if chave.startswith(prefixo):
            nome = chave[len(prefixo):]
            if prefixo == "modulos.":
                padrao = re.compile(padrao.pattern.replace("{nome}", re.escape(nome)))
            if padrao.search(texto_todo):
                return True
    return False


def test_todo_campo_da_tela_e_lido_por_algum_codigo():
    """OC3: um campo na tela que nenhum código lê engana o lojista (ele muda e nada acontece)."""
    from app.config_tela import CAMPOS
    texto_todo = "\n".join(_fontes().values())
    sem_uso = [c.chave for c in CAMPOS if not _lido(c.chave, texto_todo)]
    assert sem_uso == [], f"Campos na tela que nenhum código lê: {sem_uso}"


def test_a_catraca_pega_campo_sem_uso():
    assert not _lido("atendimento.campo_inventado_oc3", "\n".join(_fontes().values()))


# ------------------------------------------------ o prazo de guarda apaga (duas lojas)
LEAD_VELHO = "5581955550001"
LEAD_NOVO = "5581955550002"


def _cliente_com_venda(loja, lead, quando):
    _msg(loja, lead, "cliente", "quero o civic, sou a Fulana", quando)
    _msg(loja, lead, "leo", "Oi Fulana! Temos o Civic.", quando + timedelta(minutes=1))
    _exec("INSERT INTO leads (lead_id, loja_id, nome, interesse) VALUES (?, ?, 'Fulana Retencao', 'Civic')",
          (lead, loja))
    c = conectar()
    carro = c.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status) "
                      "VALUES (?, 'Honda', 'Civic', 2019, 50000, 'Prata', 'Automático', 98000, 'vendido') "
                      "RETURNING id", (loja,)).fetchone()["id"]
    c.commit()
    c.close()
    _exec("INSERT INTO vendas (loja_id, lead_id, veiculo_id, data_venda, forma_pagamento, vendedor) "
          "VALUES (?, ?, ?, ?, 'avista', 'Vendedor')", (loja, lead, carro, quando.date().isoformat()))
    _exec("INSERT INTO uso_custos (loja_id, lead_id, canal, execucao_id, custo_llm) VALUES (?, ?, 'whatsapp', ?, 0.02)",
          (loja, lead, f"exec-{uuid.uuid4().hex[:6]}"))


def test_prazo_de_guarda_apaga_so_o_cliente_vencido_e_so_na_loja_com_prazo(loja_b):
    from app.retencao import rodar_retencao
    velho = AGORA - timedelta(days=45)
    for loja in (1, loja_b):
        _cliente_com_venda(loja, LEAD_VELHO, velho)
        _cliente_com_venda(loja, LEAD_NOVO, AGORA - timedelta(days=2))
    lojas.salvar_config(1, {"dados.retencao_dias": 30}, "teste")      # só a loja 1 tem prazo

    total = rodar_retencao(AGORA, lojas=[1, loja_b])
    assert total == {"lojas": 1, "clientes": 1}

    # loja 1: o velho saiu (mensagens e ficha); a venda e o custo ficaram, anônimos
    assert _ler("SELECT 1 FROM mensagens WHERE loja_id = 1 AND lead_id = ?", (LEAD_VELHO,)) == []
    assert _ler("SELECT 1 FROM leads WHERE loja_id = 1 AND lead_id = ?", (LEAD_VELHO,)) == []
    vendas = _ler("SELECT lead_id FROM vendas WHERE loja_id = 1 ORDER BY id")
    assert len(vendas) == 2 and sum(v["lead_id"].startswith("excluido:") for v in vendas) == 1
    custos = _ler("SELECT lead_id FROM uso_custos WHERE loja_id = 1 AND execucao_id LIKE 'exec-%'")
    assert len(custos) == 2 and sum((c["lead_id"] or "").startswith("excluido:") for c in custos) == 1
    assert len(_ler("SELECT 1 FROM mensagens WHERE loja_id = 1 AND lead_id = ?", (LEAD_NOVO,))) == 2
    # loja B (sem prazo): nada mudou, nem o MESMO número vencido
    assert len(_ler("SELECT 1 FROM mensagens WHERE loja_id = ? AND lead_id = ?", (loja_b, LEAD_VELHO))) == 2
    assert _ler("SELECT lead_id FROM vendas WHERE loja_id = ? AND lead_id = ?", (loja_b, LEAD_VELHO))
    # a rodada fica registrada só com a contagem
    pedidos = _ler("SELECT loja_id, origem FROM pedidos_exclusao WHERE origem = 'retencao'")
    assert pedidos == [{"loja_id": 1, "origem": "retencao"}]
    assert rodar_retencao(AGORA, lojas=[1, loja_b]) == {"lojas": 0, "clientes": 0}     # nada mais


def test_prazo_de_guarda_respeita_o_dia_exato(loja_b):
    from app.retencao import rodar_retencao
    _msg(loja_b, LEAD_VELHO, "cliente", "oi", AGORA - timedelta(days=30, hours=-1))   # 29 dias e 23 h
    lojas.salvar_config(loja_b, {"dados.retencao_dias": 30}, "teste")
    assert rodar_retencao(AGORA, lojas=[loja_b])["clientes"] == 0
    assert rodar_retencao(AGORA + timedelta(hours=2), lojas=[loja_b])["clientes"] == 1


def test_o_relogio_roda_a_retencao_a_cada_6_horas(monkeypatch):
    from app.jobs import runner
    chamadas = []
    monkeypatch.setattr(runner, "rodar_ciclo", lambda **k: {})
    monkeypatch.setattr(runner, "rodar_cutucadas", lambda **k: {})
    monkeypatch.setattr(runner, "rodar_retencao", lambda **k: chamadas.append(1) or {})
    args = argparse.Namespace(sem_remarketing=True, sem_pos_venda=True, sem_reativacao=True)
    vezes = {"remarketing": None, "pos_venda": None, "reativacao": None, "retencao": None}
    runner._rodar_trabalhos(args, vezes, None)
    runner._rodar_trabalhos(args, vezes, None)
    assert chamadas == [1]
    assert runner.INTERVALO_RETENCAO_S == 6 * 3600


# ================================================================== 2. fila durável
@pytest.fixture
def fila_falsa(monkeypatch):
    """Redis em memória para a fila, o debounce, a trava e o atraso; webhook com envio falso."""
    import fakeredis
    import app.redis_atraso as ra
    import app.redis_cliente as rc
    import app.redis_debounce as rd
    import app.redis_lock as rl
    from dotenv import load_dotenv
    load_dotenv()
    os.environ.setdefault("GOOGLE_API_KEY", "chave-falsa-so-para-importar")
    from app import fila
    from app.api import webhook as wh
    falso = fakeredis.FakeAsyncRedis(server=fakeredis.FakeServer(), decode_responses=True)
    for modulo in (rc, rd, rl, ra):
        monkeypatch.setattr(modulo, "redis_cliente", falso)
    monkeypatch.setattr(rd, "DEBOUNCE_SEGUNDOS", 0)
    enviados = []

    async def enviar(numero, texto, atraso=0, *, loja_id):
        enviados.append((loja_id, numero, texto))

    async def nada(*a, **k):
        return None

    async def zero(*a, **k):
        return 0
    monkeypatch.setattr(wh, "enviar_resposta_humanizada", enviar)
    monkeypatch.setattr(wh, "sinalizar_leitura", nada)
    monkeypatch.setattr(wh, "calcular_atraso", zero)
    return SimpleNamespace(fila=fila, wh=wh, redis=falso, enviados=enviados)


def _turno_falso(resposta="Oi! Temos o Civic, sim.", gravar=True):
    """Executar_turno falso que grava a fala do cliente e a do Léo (como o de verdade)."""
    from app.core.turno import ResultadoTurno
    from app.mensagens import salvar_mensagem
    chamadas = []

    async def executar(loja_id, canal, lead_id, texto, **k):
        chamadas.append((loja_id, lead_id, texto))
        if gravar:
            salvar_mensagem(lead_id, "cliente", texto, canal=canal, loja_id=loja_id)
            salvar_mensagem(lead_id, "leo", resposta, canal=canal, loja_id=loja_id)
        return ResultadoTurno(texto=resposta)
    executar.chamadas = chamadas
    return executar


def _pendentes(f) -> int:
    return asyncio.run(f.redis.zcard(f.fila.PENDENTES))


def _registrar(f, loja, numero, texto, *, processo=None):
    async def _r():
        chave = await f.fila.registrar("whatsapp", loja, f"wamid.{uuid.uuid4().hex}",
                                       {"tipo": "texto", "lead_id": numero, "texto": texto,
                                        "id_midia": None, "tipo_original": "text"})
        if processo:
            await f.redis.hset(f.fila.PREFIXO + chave, "processo", processo)
        return chave
    return asyncio.run(_r())


def test_mensagem_normal_entra_e_sai_da_fila(fila_falsa, monkeypatch):
    f = fila_falsa
    executar = _turno_falso()
    monkeypatch.setattr(f.wh, "executar_turno", executar)
    chave = _registrar(f, 1, "5581966660001", "tem civic?")
    assert _pendentes(f) == 1
    asyncio.run(f.fila.trabalhar(chave, f.wh.processar_mensagem, "5581966660001", "tem civic?", None, 1))
    assert f.enviados == [(1, "5581966660001", "Oi! Temos o Civic, sim.")]
    assert _pendentes(f) == 0


def test_rajada_junta_as_chaves_e_a_dona_confirma_todas(fila_falsa, monkeypatch):
    f = fila_falsa
    import app.redis_debounce as rd
    monkeypatch.setattr(rd, "DEBOUNCE_SEGUNDOS", 0.2)
    executar = _turno_falso()
    monkeypatch.setattr(f.wh, "executar_turno", executar)

    async def rajada():
        c1 = await f.fila.registrar("whatsapp", 1, "wamid.r1", {"tipo": "texto", "lead_id": "5581966660002",
                                                                 "texto": "oi"})
        c2 = await f.fila.registrar("whatsapp", 1, "wamid.r2", {"tipo": "texto", "lead_id": "5581966660002",
                                                                 "texto": "tem civic?"})
        t1 = asyncio.create_task(f.fila.trabalhar(c1, f.wh.processar_mensagem, "5581966660002", "oi", None, 1))
        await asyncio.sleep(0.05)
        t2 = asyncio.create_task(f.fila.trabalhar(c2, f.wh.processar_mensagem, "5581966660002", "tem civic?",
                                                  None, 1))
        await asyncio.gather(t1, t2)
    asyncio.run(rajada())
    assert executar.chamadas == [(1, "5581966660002", "oi tem civic?")]
    assert len(f.enviados) == 1
    assert _pendentes(f) == 0


def test_processo_morreu_na_espera_a_retomada_responde_uma_vez(fila_falsa, monkeypatch):
    f = fila_falsa
    executar = _turno_falso()
    monkeypatch.setattr(f.wh, "executar_turno", executar)
    _registrar(f, 1, "5581966660003", "ainda tem o civic?", processo="processo-que-morreu")
    totais = asyncio.run(f.wh.retomar_pendentes())
    assert totais == {"refeita": 1}
    assert f.enviados == [(1, "5581966660003", "Oi! Temos o Civic, sim.")]
    assert asyncio.run(f.wh.retomar_pendentes()) == {}               # de novo: nada
    assert len(f.enviados) == 1 and _pendentes(f) == 0


def test_processo_morreu_no_meio_do_turno_responde_uma_vez_sem_gravar_duas_vezes(fila_falsa, monkeypatch):
    f = fila_falsa
    from app.mensagens import salvar_mensagem
    numero = "5581966660004"

    async def morre_no_meio(loja_id, canal, lead_id, texto, **k):
        salvar_mensagem(lead_id, "cliente", texto, canal=canal, loja_id=loja_id)   # já gravou a fala
        raise asyncio.CancelledError                                             # o Docker parou
    monkeypatch.setattr(f.wh, "executar_turno", morre_no_meio)
    chave = _registrar(f, 1, numero, "quero o civic")
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(f.fila.trabalhar(chave, f.wh.processar_mensagem, numero, "quero o civic", None, 1))
    assert _pendentes(f) == 1                                        # interrompido: NÃO confirmou
    assert asyncio.run(f.fila.ler(chave))["etapa"] == "no_turno"
    assert f.enviados == []

    monkeypatch.setattr(f.fila, "PROCESSO", "processo-novo")          # o webhook religou
    do_turno = []

    def turno_de_verdade(loja_id, canal, lead_id, texto, **k):
        from app.core.turno import ResultadoTurno
        do_turno.append((texto, k.get("ja_gravada")))
        salvar_mensagem(lead_id, "leo", "Temos sim! Quer ver fotos?", canal=canal, loja_id=loja_id)
        return ResultadoTurno(texto="Temos sim! Quer ver fotos?")
    monkeypatch.setattr("app.core.turno._turno", turno_de_verdade)
    assert asyncio.run(f.wh.retomar_pendentes()) == {"turno_refeito": 1}
    assert do_turno == [("quero o civic", True)]                     # a fala não é gravada de novo
    assert f.enviados == [(1, numero, "Temos sim! Quer ver fotos?")]
    assert len(_ler("SELECT 1 FROM mensagens WHERE loja_id = 1 AND lead_id = ? AND direcao = 'cliente'",
                    (numero,))) == 1
    assert asyncio.run(f.wh.retomar_pendentes()) == {} and len(f.enviados) == 1


def test_morreu_depois_do_turno_envia_a_resposta_do_banco_sem_rodar_o_turno(fila_falsa, monkeypatch):
    f = fila_falsa
    numero = "5581966660005"
    chave = _registrar(f, 1, numero, "oi", processo="morto")
    _msg(1, numero, "cliente", "oi", AGORA)
    _msg(1, numero, "leo", "Oi! Em que posso ajudar?", AGORA + timedelta(seconds=5))
    asyncio.run(f.redis.hset(f.fila.PREFIXO + chave, mapping={"etapa": "no_turno", "ultimo_id": "0",
                                                               "texto_juntado": "oi"}))

    def nao_pode(*a, **k):
        raise AssertionError("o turno não pode rodar de novo")
    monkeypatch.setattr("app.core.turno._turno", nao_pode)
    assert asyncio.run(f.wh.retomar_pendentes()) == {"enviada_do_banco": 1}
    assert f.enviados == [(1, numero, "Oi! Em que posso ajudar?")]


def test_resposta_guardada_e_enviada_e_envio_comecado_nao_repete(fila_falsa, loja_b):
    f = fila_falsa
    c1 = _registrar(f, 1, "5581966660006", "oi", processo="morto")
    c2 = _registrar(f, loja_b, "5581966660006", "oi", processo="morto")          # mesmo número, loja B
    asyncio.run(f.redis.hset(f.fila.PREFIXO + c1, mapping={"etapa": "respondida",
                                                            "resposta": "Olá! Aqui é da loja A.",
                                                            "midias": "[]"}))
    asyncio.run(f.redis.hset(f.fila.PREFIXO + c2, mapping={"etapa": "enviando", "resposta": "Olá da B"}))
    totais = asyncio.run(f.wh.retomar_pendentes())
    assert totais == {"enviada_guardada": 1, "enviando_sem_reenvio": 1}
    assert f.enviados == [(1, "5581966660006", "Olá! Aqui é da loja A.")]      # a B não reenvia
    assert _pendentes(f) == 0


def test_mensagem_vai_para_a_fila_antes_do_200(fila_falsa, monkeypatch):
    from fastapi.testclient import TestClient
    from app.canais import cadastrar_canal
    f = fila_falsa
    vistos = []

    async def so_anota(numero, texto, id_audio=None, loja_id=None):
        vistos.append(await f.redis.zcard(f.fila.PENDENTES))          # já estava na fila
    async def nunca_duplicada(canal, mid):
        return False
    monkeypatch.setattr(f.wh, "processar_mensagem", so_anota)
    monkeypatch.setattr(f.wh, "ja_processada", nunca_duplicada)
    monkeypatch.setattr(f.wh, "WHATSAPP_APP_SECRET", SEGREDO)
    cadastrar_canal(1, "whatsapp", "PNID_OC3")
    valor = {"metadata": {"phone_number_id": "PNID_OC3"},
             "messages": [{"id": "wamid.oc3", "from": "5581966660007", "type": "text", "text": {"body": "oi"}}]}
    corpo = json.dumps({"entry": [{"changes": [{"value": valor}]}]}).encode()
    assinatura = "sha256=" + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()
    r = TestClient(f.wh.app).post("/webhook", content=corpo, headers={
        "Content-Type": "application/json", "X-Hub-Signature-256": assinatura})
    assert r.status_code == 200
    assert vistos == [1]
    assert _pendentes(f) == 0                                          # terminou: confirmada


# ================================================================== 3. custo do embedding
class IndiceFalso:
    def __init__(self):
        self.textos = []

    def get(self, where=None):
        return {"ids": []}

    def delete(self, ids=None):
        pass

    def add_texts(self, textos, metadatas=None, ids=None):
        self.textos += textos

    def similarity_search(self, pergunta, k=3, filter=None):
        return []


def _embeddings(loja):
    return _ler("SELECT tokens_entrada, ferramentas, modelo FROM uso_custos WHERE loja_id = ? AND tipo = 'embedding' "
                "ORDER BY id", (loja,))


def test_custo_de_indexar_e_de_buscar_vai_para_a_loja_certa(loja_b, monkeypatch):
    from app import conhecimento
    import importlib
    bc = importlib.import_module("tools.buscar_conhecimento")   # o pacote tools exporta a ferramenta com o mesmo nome
    indice = IndiceFalso()
    monkeypatch.setattr(conhecimento, "_indice", lambda: indice)
    monkeypatch.setattr(bc, "_get_banco_conhecimento", lambda: indice)
    texto = "Aceitamos troca. " * 40                                    # 680 caracteres
    conhecimento.indexar(loja_b, 991, "Troca", texto)
    linhas = _embeddings(loja_b)
    assert len(linhas) == 1 and linhas[0]["modelo"] == "gemini-embedding-001"
    assert "indexar_conhecimento" in linhas[0]["ferramentas"]
    assert linhas[0]["tokens_entrada"] == sum(-(-len(p) // 4) for p in indice.textos)
    assert _embeddings(1) == []                                         # a outra loja não paga

    bc.buscar_conhecimento.invoke({"pergunta": "aceita troca?", "loja_id": 1})
    assert [l["tokens_entrada"] for l in _embeddings(1)] == [4]         # 13 caracteres = 4 tokens
    assert "buscar_conhecimento" in _embeddings(1)[0]["ferramentas"]
    assert len(_embeddings(loja_b)) == 1


def test_estimativa_de_tokens():
    from app.custos import tokens_estimados
    assert tokens_estimados(["", "abcd", "abcde"]) == 0 + 1 + 2
