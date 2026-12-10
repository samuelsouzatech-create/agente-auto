"""SE6b, item 3 (decisão do analista, 10/12/2026): o relógio solta a trava ao desligar (SIGTERM) e, ao ligar com
a trava do anterior ainda no Redis, ESPERA com calma (tenta de novo a cada 15 s até o prazo da trava), sem sair com
erro e sem o Docker reiniciar a peça. Durante a espera: Visão geral amarela ("Ligando"), o vigia não avisa "relógio
parado" e a saúde do Docker fica verde. Tudo com Redis de teste (fakeredis) e relógio falso: nenhum teste dorme de
verdade. A prova no Docker real fica para o HS0 (o pedido proíbe reiniciar a demo).
"""
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

import fakeredis
import pytest

from app import vigia
from app import visao_geral as vg
from app.jobs import batimento, runner
from app.jobs.trava import CHAVE, TravaRunner

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "docker"))
import saude  # noqa: E402  (docker/saude.py)

AGORA = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def servidor(monkeypatch):
    s = fakeredis.FakeServer()
    monkeypatch.setattr(runner, "cliente_redis_sincrono", lambda: fakeredis.FakeRedis(server=s, decode_responses=True))
    return s


def _cliente(servidor):
    return fakeredis.FakeRedis(server=servidor, decode_responses=True)


@pytest.fixture
def relogio_falso(monkeypatch):
    """time.monotonic e time.sleep do runner num relógio de mentira. 'ao_dormir' roda a cada espera."""
    estado = {"agora": 0.0, "dormidas": [], "ao_dormir": None}

    def dormir(segundos):
        estado["dormidas"].append(segundos)
        estado["agora"] += segundos
        if estado["ao_dormir"]:
            estado["ao_dormir"]()
    monkeypatch.setattr(runner.time, "monotonic", lambda: estado["agora"])
    monkeypatch.setattr(runner.time, "sleep", dormir)
    return estado


def test_trava_do_anterior_ainda_no_redis_o_novo_espera_e_liga(servidor, relogio_falso):
    anterior = TravaRunner(_cliente(servidor))
    assert anterior.adquirir()                              # o relógio anterior morreu sem soltar
    vistos = []

    def ao_dormir():
        vistos.append(batimento.esperando(_cliente(servidor)))
        if len(relogio_falso["dormidas"]) == 3:             # 45 s depois a trava venceu
            _cliente(servidor).delete(CHAVE)
    relogio_falso["ao_dormir"] = ao_dormir
    assert runner.main(["--uma-vez"]) == runner.SAIDA_OK   # não saiu com erro: esperou e ligou
    assert relogio_falso["dormidas"][:3] == [runner.ESPERA_S] * 3
    assert vistos == [True, True, True]                     # anotou "esperando" durante a espera
    assert not batimento.esperando(_cliente(servidor))      # e tirou ao ligar
    assert TravaRunner(_cliente(servidor)).adquirir()       # e soltou a trava ao terminar


def test_outro_relogio_ligado_de_verdade_o_novo_sai_depois_do_prazo(servidor, relogio_falso):
    outro = TravaRunner(_cliente(servidor))
    assert outro.adquirir()
    relogio_falso["ao_dormir"] = outro.renovar             # o outro está vivo e renova a trava
    assert runner.main(["--uma-vez"]) == runner.SAIDA_NAO_LIGOU
    # prazo = o que faltava para a trava vencer (90 s) + uma tentativa (15 s): 7 tentativas de 15 s
    assert relogio_falso["dormidas"] == [runner.ESPERA_S] * 7
    assert not batimento.esperando(_cliente(servidor))
    assert _cliente(servidor).get(CHAVE) == outro.token      # não mexeu na trava do outro


def test_sigterm_durante_a_espera_sai_limpo(servidor, relogio_falso):
    assert TravaRunner(_cliente(servidor)).adquirir()

    def sigterm():
        raise KeyboardInterrupt                             # o SIGTERM do Docker vira Ctrl+C (DK1)
    relogio_falso["ao_dormir"] = sigterm
    assert runner.main(["--uma-vez"]) == runner.SAIDA_OK
    assert not batimento.esperando(_cliente(servidor))


def test_redis_fora_ao_ligar_continua_saindo_na_hora(monkeypatch, relogio_falso):
    def sem_redis():
        raise ConnectionError("fora")
    monkeypatch.setattr(runner, "cliente_redis_sincrono", sem_redis)
    assert runner.main(["--uma-vez"]) == runner.SAIDA_NAO_LIGOU
    assert relogio_falso["dormidas"] == []


def test_sigterm_de_verdade_solta_a_trava(servidor, monkeypatch):
    """O sinal de verdade (signal.raise_signal) no meio do laço: o relógio passa pelo finally e solta a trava."""
    anterior = signal.getsignal(signal.SIGTERM)

    def trabalhos(*_a, **_k):
        signal.raise_signal(signal.SIGTERM)
    monkeypatch.setattr(runner, "_rodar_trabalhos", trabalhos)
    try:
        assert runner.main([]) == runner.SAIDA_OK
    finally:
        signal.signal(signal.SIGTERM, anterior)
    assert _cliente(servidor).get(CHAVE) is None
    assert batimento.ler(_cliente(servidor))["estado"] == batimento.PARADO


def test_liberar_tenta_de_novo_se_o_redis_falhar_um_instante(servidor):
    trava = TravaRunner(_cliente(servidor))
    assert trava.adquirir()
    real, falhas, dormidas = trava.cliente.eval, [ConnectionError("trocando o Redis")], []

    def eval_instavel(*a):
        if falhas:
            raise falhas.pop()
        return real(*a)
    trava.cliente.eval = eval_instavel
    assert trava.liberar(dormir=dormidas.append) is True
    assert dormidas == [1] and _cliente(servidor).get(CHAVE) is None


def test_liberar_desiste_depois_de_3_tentativas_sem_derrubar(servidor):
    trava = TravaRunner(_cliente(servidor))
    assert trava.adquirir()

    def quebrado(*a):
        raise ConnectionError("fora")
    trava.cliente.eval = quebrado
    dormidas = []
    assert trava.liberar(dormir=dormidas.append) is False
    assert dormidas == [1, 1]


# ------------------------------------------------------------------ quem olha de fora durante a espera

def test_durante_a_espera_visao_geral_fica_amarela(servidor):
    cliente = _cliente(servidor)
    batimento.marcar_parado(cliente, AGORA)                 # o anterior marcou "parado" ao sair
    batimento.marcar_esperando(cliente, 45)
    item = vg._item_relogio(cliente, AGORA)
    assert item["nivel"] == vg.AMARELO and "Ligando" in item["texto"]
    batimento.parar_espera(cliente)
    assert vg._item_relogio(cliente, AGORA)["nivel"] == vg.VERMELHO     # sem espera: parado é vermelho


def test_durante_a_espera_o_vigia_nao_avisa_relogio_parado(servidor):
    cliente = _cliente(servidor)
    batimento.marcar_parado(cliente, AGORA)
    batimento.marcar_esperando(cliente, 45)
    problemas = vigia.conferir(AGORA, cliente_redis=cliente, banco_ok=lambda: True, pecas={}, sonda=lambda e: True)
    assert "relogio" not in problemas
    batimento.parar_espera(cliente)
    problemas = vigia.conferir(AGORA, cliente_redis=cliente, banco_ok=lambda: True, pecas={}, sonda=lambda e: True)
    assert "relogio" in problemas                           # parado de verdade continua avisando


def test_durante_a_espera_a_saude_do_docker_fica_verde(servidor, monkeypatch):
    cliente = _cliente(servidor)
    monkeypatch.setattr(saude, "_redis", lambda: cliente)
    batimento.marcar_parado(cliente)
    assert saude.relogio() is False
    batimento.marcar_esperando(cliente, 45)
    assert saude.relogio() is True
    cliente.delete(batimento.CHAVE_ESPERA)
    assert saude.relogio() is False


def test_a_espera_some_sozinha_se_o_relogio_morrer_esperando(servidor):
    cliente = _cliente(servidor)
    batimento.marcar_esperando(cliente, 45)
    assert 0 < cliente.ttl(batimento.CHAVE_ESPERA) <= 45
