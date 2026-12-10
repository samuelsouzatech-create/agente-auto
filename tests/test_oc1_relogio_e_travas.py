"""
Maratona 8, OC1: relógio e travas. OFFLINE, LLM falso, Redis falso (fakeredis), relógio fixo, duas lojas.

1. Relógio (A3/V4): renova a trava ENTRE os trabalhos e dentro deles; trava vencida e livre (o computador
   suspendeu) -> retoma sozinho; outro relógio com a trava -> para com código 3; Redis fora -> código 4;
   erro inesperado -> código 5; Ctrl+C/SIGTERM -> 0. O motivo fica no Redis e o vigia avisa o operador.
2. Vendedor sumido (A2): trava por cliente (cliente sendo atendido -> não responde em dobro) e as fotos que
   o Léo escolheu saem primeiro, com a guarda da foto valendo.
3. Pós-venda e reativação pegam a trava por cliente antes de enviar (ocupada -> fica para a próxima).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import fakeredis
import pytest

from app import avisos, config, lojas, relogio
from app import vendedor_sumido as sumido
from app.chaves import chave_redis
from app.jobs import batimento, runner
from app.jobs.trava import TravaRunner
from app.relogio import para_banco
from app.resultado_envio import ResultadoEnvio
from app.usuarios import criar_usuario
from banco import conectar
from tests.conftest import garantir_lojas

RECIFE = timezone(timedelta(hours=-3))
LEAD = "5581955550801"


def R(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=RECIFE)


def U(dt):
    return dt.astimezone(timezone.utc)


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


# ================================================================== 1. o relógio
@pytest.fixture
def relogio_falso(monkeypatch):
    """Redis falso, trabalhos falsos que anotam a ordem, sem dormir de verdade."""
    servidor = fakeredis.FakeServer()
    cliente = fakeredis.FakeRedis(server=servidor, decode_responses=True)
    ordem = []
    monkeypatch.setattr(runner, "cliente_redis_sincrono", lambda: cliente)
    monkeypatch.setattr(runner, "_parar_com_sigterm", lambda: None)
    monkeypatch.setattr(runner.banco, "criar_tabelas", lambda: None)

    def trabalho(nome):
        def _rodar(*_a, vivo=None, **_k):
            ordem.append(nome)
            if vivo is not None:
                vivo()
            return {"handoffs": 0, "gastos": 0} if nome == "ciclo" else {}
        return _rodar
    for nome, atributo in (("ciclo", "rodar_ciclo"), ("cutucada", "rodar_cutucadas"),
                           ("remarketing", "rodar_remarketing"), ("pos_venda", "rodar_pos_venda"),
                           ("reativacao", "rodar_reativacao"), ("retencao", "rodar_retencao")):
        if hasattr(runner, atributo):
            monkeypatch.setattr(runner, atributo, trabalho(nome))
    return {"cliente": cliente, "servidor": servidor, "ordem": ordem}


class TravaContada(TravaRunner):
    renovacoes = 0

    def renovar(self):
        TravaContada.renovacoes += 1
        return super().renovar()


def test_relogio_renova_a_trava_entre_um_trabalho_e_outro(relogio_falso, monkeypatch):
    TravaContada.renovacoes = 0
    monkeypatch.setattr(runner, "TravaRunner", TravaContada)
    assert runner.main(["--uma-vez"]) == 0
    # 1 no começo da volta + 1 depois de CADA trabalho + as dos trabalhos (vivo)
    trabalhos = len(relogio_falso["ordem"])
    assert trabalhos >= 5
    assert TravaContada.renovacoes >= 1 + 2 * trabalhos


def test_trava_vencida_e_livre_o_relogio_retoma_sozinho_e_anota(relogio_falso, monkeypatch):
    """O que aconteceu em 02 a 06/12: o PC suspendeu, a trava venceu, ninguém mais a tinha."""
    cliente = relogio_falso["cliente"]
    voltas = {"n": 0}

    def dormir(_s):
        voltas["n"] += 1
        if voltas["n"] == 1:
            cliente.delete("trava:runner")          # venceu enquanto o computador dormia
        else:
            raise KeyboardInterrupt
    monkeypatch.setattr(runner.time, "sleep", dormir)
    assert runner.main([]) == 0
    assert relogio_falso["ordem"].count("ciclo") == 2          # continuou na segunda volta
    eventos = batimento.ler_eventos(cliente)
    assert [e["tipo"] for e in eventos][:2] == ["parou", "retomou"]
    retomou = [e for e in eventos if e["tipo"] == "retomou"][0]
    assert "suspenso" in retomou["motivo"]
    assert eventos[0]["codigo"] == 0 and eventos[0]["motivo"] == batimento.MOTIVO_PARADO


def test_outro_relogio_com_a_trava_este_para_com_codigo_3(relogio_falso, monkeypatch):
    cliente = relogio_falso["cliente"]

    def outro_assume(_s):
        cliente.set("trava:runner", "outro-relogio")
    monkeypatch.setattr(runner.time, "sleep", outro_assume)
    assert runner.main([]) == runner.SAIDA_TRAVA_PERDIDA == 3
    ultimo = batimento.ler_eventos(cliente)[0]
    assert ultimo["tipo"] == "parou" and ultimo["codigo"] == 3 and "outro relógio" in ultimo["motivo"]
    assert cliente.get("trava:runner") == "outro-relogio"      # não soltou a trava dos outros


def test_trava_perdida_dentro_de_um_trabalho_tambem_e_tratada(relogio_falso, monkeypatch):
    cliente = relogio_falso["cliente"]

    def cutucada_longa(*_a, vivo=None, **_k):
        cliente.set("trava:runner", "outro-relogio")            # outro assumiu no meio da rodada
        vivo()
    monkeypatch.setattr(runner, "rodar_cutucadas", cutucada_longa)
    assert runner.main(["--uma-vez"]) == 3
    assert "remarketing" not in relogio_falso["ordem"]           # parou na hora, não seguiu enviando


def test_redis_fora_ao_renovar_para_com_codigo_4(relogio_falso, monkeypatch):
    def quebrar(self):
        raise ConnectionError("Redis fora")
    monkeypatch.setattr(TravaRunner, "renovar", quebrar)
    assert runner.main(["--uma-vez"]) == runner.SAIDA_REDIS == 4


def test_erro_inesperado_para_com_codigo_5_e_motivo(relogio_falso, monkeypatch):
    def quebrar(*_a, **_k):
        raise RuntimeError("bug")
    monkeypatch.setattr(runner, "_rodar_trabalhos", quebrar)
    assert runner.main(["--uma-vez"]) == runner.SAIDA_ERRO == 5
    ultimo = batimento.ler_eventos(relogio_falso["cliente"])[0]
    assert ultimo["codigo"] == 5 and "RuntimeError" in ultimo["motivo"]


def test_parado_pelo_docker_sai_com_0(relogio_falso, monkeypatch):
    def docker_para(_s):
        raise KeyboardInterrupt
    monkeypatch.setattr(runner.time, "sleep", docker_para)
    assert runner.main([]) == 0
    ultimo = batimento.ler_eventos(relogio_falso["cliente"])[0]
    assert ultimo["codigo"] == 0 and ultimo["motivo"] == batimento.MOTIVO_PARADO


def test_relogio_morto_a_forca_e_anotado_quando_liga_de_novo(relogio_falso):
    cliente = relogio_falso["cliente"]
    batimento.marcar_giro(cliente)                               # girando... e o processo sumiu (kill)
    assert runner.main(["--uma-vez"]) == 0
    eventos = batimento.ler_eventos(cliente)
    assert any(e["tipo"] == "parou" and e["codigo"] == runner.SAIDA_SEM_AVISO for e in eventos)


def test_vigia_avisa_o_reinicio_com_o_motivo_uma_vez(relogio_falso):
    from app import vigia
    cliente = relogio_falso["cliente"]
    batimento.registrar_evento(cliente, "parou", "antigo", 3)      # antes do vigia ligar: não avisa
    v = vigia.Vigia(enviar=lambda t: None)
    assert v.eventos_do_relogio(cliente) == []
    batimento.registrar_evento(cliente, "parou", batimento.MOTIVO_PARADO, 0)    # de propósito: não avisa
    batimento.registrar_evento(cliente, "parou", "outro relógio assumiu a trava", 3)
    batimento.registrar_evento(cliente, "retomou", "a trava tinha vencido (computador suspenso?)", 0)
    textos = v.eventos_do_relogio(cliente)
    assert len(textos) == 2
    assert "outro relógio assumiu a trava" in textos[0] and "código 3" in textos[0]
    assert "retomou" in textos[1].lower() and "suspenso" in textos[1]
    assert v.eventos_do_relogio(cliente) == []                   # uma vez só


def test_rodar_ciclo_passa_o_vivo_ao_vendedor_sumido(monkeypatch):
    from app.jobs import alertas
    chamadas = []
    monkeypatch.setattr("app.vendedor_sumido.cuidar_dos_sumidos",
                        lambda agora, vivo=None: chamadas.append(vivo) or {"lembretes": 0, "gestor": 0, "leo": 0})
    vivos = []
    alertas.rodar_ciclo(U(R(1, 15)), vivo=lambda: vivos.append(1))
    assert chamadas and chamadas[0] is not None
    assert len(vivos) >= 3                                       # entre os trabalhos do ciclo


# ================================================================== 2. vendedor sumido
@pytest.fixture(autouse=True)
def telegram(monkeypatch):
    enviados = []
    monkeypatch.setattr(avisos, "_enviar", lambda chat, texto: enviados.append((chat, texto)) or (True, None))
    monkeypatch.setattr(config, "TELEGRAM_AVISOS_OPERADOR_CHAT_ID", "99999")
    return enviados


@pytest.fixture
def redis_falso(monkeypatch):
    cliente = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr("app.redis_lock._cliente_sincrono", lambda: cliente)
    return cliente


def _fala(direcao, quando, texto="x", lead=LEAD, loja_id=1, canal="whatsapp", autor=None):
    _sql("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, autor, criado_em) "
         "VALUES (?, ?, ?, ?, ?, ?, ?)", (lead, loja_id, canal, direcao, texto, autor, para_banco(U(quando))))


def _chamado_assumido(loja_id, quando, lead=LEAD):
    _sql("INSERT INTO handoffs (loja_id, lead_id, motivo, resumo, estado, criado_em, assumido_em, vendedor, "
         "avisado_em) VALUES (?, ?, 'desconto', 'quer desconto', 'humano_assumiu', ?, ?, 'Carlos', ?)",
         (loja_id, lead, para_banco(U(quando)), para_banco(U(quando)), para_banco(U(quando))))


class Resultado:
    def __init__(self, texto, midias=()):
        self.texto, self.midias, self.silenciado = texto, list(midias), False


class EnviadorFalso:
    def __init__(self, ordem):
        self.ordem = ordem

    async def texto(self, loja_id, canal, lead_id, texto):
        self.ordem.append(("texto", loja_id, lead_id, texto))
        return ResultadoEnvio(ok=True)


def _preparar_sumido(monkeypatch, loja_id=1, midias=(), foto_ok=True):
    criar_usuario(loja_id, "Carlos", "vendedor", f"1111{loja_id}")
    _fala("cliente", R(1, 14), "tem fotos do Onix?", loja_id=loja_id)
    _chamado_assumido(loja_id, R(1, 13))
    ordem, turnos = [], []

    def turno_falso(funcao, loja, canal, lead, texto, **k):
        turnos.append((loja, lead, texto, k))
        _fala("leo", R(1, 14, 31), "Seguem as fotos do Onix.", loja_id=loja)
        return Resultado("Seguem as fotos do Onix. " + sumido.FRASE_PASSAR, midias)

    async def em_linha(funcao, *a, **k):
        return turno_falso(funcao, *a, **k)
    monkeypatch.setattr("app.core.turno.em_linha_do_turno", em_linha)

    async def foto(loja_id, canal, lead_id, ref):
        ordem.append(("foto", loja_id, lead_id, ref))
        return foto_ok
    monkeypatch.setattr("app.envio_canal.foto_pelo_canal", foto)
    monkeypatch.setattr("app.jobs.remarketing.EnviadorReal", lambda: EnviadorFalso(ordem))
    return ordem, turnos


def test_vendedor_sumido_manda_as_fotos_primeiro_e_depois_o_texto(monkeypatch, redis_falso):
    ordem, turnos = _preparar_sumido(monkeypatch, midias=["loja1/a.jpg", "loja1/b.jpg"])
    assert sumido.responder_de_verdade(1, "whatsapp", LEAD, "tem fotos do Onix?") is True
    assert [o[0] for o in ordem] == ["foto", "foto", "texto"]
    assert turnos[0][3]["vendedor_sumido"] is True and turnos[0][3]["ja_gravada"] is True
    assert not redis_falso.exists(chave_redis("lock", 1, LEAD))           # soltou a trava do cliente


def test_vendedor_sumido_foto_que_falha_vira_frase_e_chamado(monkeypatch, redis_falso):
    ordem, _ = _preparar_sumido(monkeypatch, midias=["loja1/a.jpg"], foto_ok=False)
    from app.envio_fotos import FRASE_FOTO_FALHOU
    assert sumido.responder_de_verdade(1, "whatsapp", LEAD, "tem fotos do Onix?") is True
    texto = [o for o in ordem if o[0] == "texto"][0][3]
    assert FRASE_FOTO_FALHOU in texto and "Seguem as fotos" not in texto     # nunca diz que mandou
    abertos = _ler("SELECT motivo FROM handoffs WHERE loja_id = 1 AND lead_id = ?", (LEAD,))
    assert any("fotos" in (a["motivo"] or "").lower() for a in abertos)


def test_vendedor_sumido_cliente_sendo_atendido_agora_nao_responde_em_dobro(monkeypatch, redis_falso):
    ordem, turnos = _preparar_sumido(monkeypatch)
    redis_falso.set(chave_redis("lock", 1, LEAD), "o-turno-do-webhook")    # o turno está rodando agora
    assert sumido.responder_de_verdade(1, "whatsapp", LEAD, "tem fotos do Onix?") is False
    assert turnos == [] and ordem == []
    assert redis_falso.get(chave_redis("lock", 1, LEAD)) == "o-turno-do-webhook"   # não mexeu na trava


def test_vendedor_sumido_alguem_respondeu_enquanto_esperava_a_trava(monkeypatch, redis_falso):
    ordem, turnos = _preparar_sumido(monkeypatch)
    _fala("vendedor", R(1, 14, 29), "Já te mando.", autor="Carlos")         # a última fala não é do cliente
    assert sumido.responder_de_verdade(1, "whatsapp", LEAD, "tem fotos do Onix?") is False
    assert turnos == [] and ordem == []


def test_vendedor_sumido_trava_e_por_loja(monkeypatch, redis_falso):
    garantir_lojas(2)
    ordem, turnos = _preparar_sumido(monkeypatch, loja_id=2)
    redis_falso.set(chave_redis("lock", 1, LEAD), "turno-da-loja-1")       # mesmo número, OUTRA loja
    assert sumido.responder_de_verdade(2, "whatsapp", LEAD, "tem fotos do Onix?") is True
    assert turnos[0][0] == 2


# ================================================================== 3. pós-venda e reativação
def test_pos_venda_com_cliente_sendo_atendido_fica_para_a_proxima(monkeypatch, redis_falso):
    from app.jobs import pos_venda
    processados = []
    monkeypatch.setattr(pos_venda, "processar", lambda loja, e, agora, **k: processados.append(e["lead_id"]) or "enviado")
    monkeypatch.setattr(pos_venda.regua, "vencidas", lambda loja_id, agora, n: [
        {"lead_id": "5581000000001", "id": 1}, {"lead_id": "5581000000002", "id": 2}])
    lojas.salvar_config(1, {"modulos.pos_venda": True}, "teste", papel="operador")
    redis_falso.set(chave_redis("lock", 1, "5581000000001"), "turno")
    t = pos_venda.rodar_pos_venda(U(R(1, 10)), envio_real=False, lojas=[1])
    assert processados == ["5581000000002"]
    assert t["adiado"] == 1
    assert not redis_falso.exists(chave_redis("lock", 1, "5581000000002"))


def test_reativacao_com_cliente_sendo_atendido_fica_para_a_proxima(monkeypatch, redis_falso):
    from app.jobs import reativacao
    processados = []
    monkeypatch.setattr(reativacao, "processar",
                        lambda loja, linha, agora, foto, **k: processados.append(linha["telefone"]) or "simulado")
    monkeypatch.setattr(reativacao, "_fila", lambda loja_id, agora, real: [
        {"telefone": "81999990001"}, {"telefone": "81999990002"}])
    monkeypatch.setattr(reativacao, "no_horario_de_envio", lambda loja, agora: True)
    monkeypatch.setattr(reativacao, "vagas_no_mes", lambda loja_id, agora: 10)
    monkeypatch.setattr(reativacao.rv, "fotografia", lambda loja_id, agora: None)
    monkeypatch.setattr(reativacao.rv, "vagas_no_dia", lambda loja, agora, real: 10)
    monkeypatch.setattr(reativacao, "lead_da_base", lambda loja_id, telefone: "55" + telefone)
    lojas.salvar_config(1, {"modulos.remarketing": True}, "teste", papel="operador")
    redis_falso.set(chave_redis("lock", 1, "5581999990001"), "turno")
    t = reativacao.rodar_reativacao(U(R(1, 10)), envio_real=False, lojas=[1], pausa_s=0)
    assert processados == ["81999990002"]
    assert t["adiado"] == 1


# ================================================================== 4. a descrição das guardas bate com a lista real
def test_descricao_do_pos_processamento_tem_os_26_passos_na_ordem():
    import re as _re
    from app.core import pos_processamento as pp
    descritos = _re.findall(r"^\s+\d+\.\s+(\w+)", pp.__doc__, flags=_re.M)
    assert descritos == [f.__name__ for f in pp.PASSOS]
    assert len(descritos) == 27   # M10 OB5: + taxa_da_simulacao; SE6: + desconto_na_resposta
