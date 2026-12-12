"""
O "relógio" do sistema (Etapa 1, Bloco 7B; trava na revisão; Etapa 2, Blocos 3, 5A e 6C).

Rodar num terminal só para ele (venv ativa e Redis ligado):
    python -m app.jobs.runner                    fica rodando (Ctrl+C para parar)
    python -m app.jobs.runner --uma-vez          roda um ciclo e sai
    python -m app.jobs.runner --sem-remarketing  sem remarketing
    python -m app.jobs.runner --sem-pos-venda    sem pós-venda
    python -m app.jobs.runner --sem-reativacao   sem reativação

A cada ciclo (30 s): avisos de handoff e alerta de gasto.
A cada 5 min: remarketing, pós-venda e reativação (simulação, a menos que
REMARKETING_ENVIO_REAL=1 / POS_VENDA_ENVIO_REAL=1 / REATIVACAO_ENVIO_REAL=1).

Trava no Redis: só um runner por vez. SE6b: ao ligar com a trava ocupada (o relógio anterior acabou de parar e a
trava ainda não venceu), espera com calma, tentando a cada 15 s até o prazo dela; se outro runner está ligado de
verdade (a trava continua ocupada depois do prazo), este sai.
Sem Redis, o runner NÃO liga (--sem-trava existe só para teste local).

OC1 (Maratona 8): a trava é renovada no começo de cada volta, DEPOIS de cada trabalho e dentro dos
trabalhos longos (a cada loja e a cada cliente: 'vivo'). Se ela venceu e ninguém mais a tem (o computador
suspendeu: foi a causa dos reinícios de 02 a 06/12, conferida no log e nos eventos de energia do
Windows), o relógio pega de novo e segue. Ao parar, o motivo fica no log e no Redis
(app/jobs/batimento.registrar_evento) e o código de saída diz o porquê (SAIDA_*): 0 só quando foi de
propósito. O vigia avisa o operador (app/vigia.py).
"""
from __future__ import annotations

import argparse
import signal
import time
import traceback
from datetime import datetime

import banco
from app import avisos, config, logs, precos
from app.jobs.alertas import rodar_ciclo
from app.jobs.pos_venda import INTERVALO_S as INTERVALO_POS_VENDA_S
from app.jobs.pos_venda import envio_real_ligado as pos_venda_real_ligado
from app.jobs.pos_venda import rodar_pos_venda
from app.jobs.reativacao import INTERVALO_S as INTERVALO_REATIVACAO_S
from app.jobs.reativacao import envio_real_ligado as reativacao_real_ligado
from app.jobs.reativacao import rodar_reativacao
from app.jobs.remarketing import INTERVALO_S as INTERVALO_REMARKETING_S
from app.jobs.remarketing import envio_real_ligado, rodar_remarketing
from app.jobs.cutucada import rodar_cutucadas
from app.jobs.trava import TTL_S, TravaPerdida, TravaRunner, cliente_redis_sincrono  # noqa: F401
from app.jobs import batimento
from app.retencao import INTERVALO_S as INTERVALO_RETENCAO_S
from app.retencao import rodar_retencao

INTERVALO_S = 30


def _pegar_trava(intervalo: int):
    """Devolve (trava, None) ou (None, motivo)."""
    try:
        trava = TravaRunner(cliente_redis_sincrono(), ttl=max(TTL_S, intervalo * 3))
        if not trava.adquirir():
            return None, "já existe outro runner ligado (trava no Redis). Este vai sair."
        return trava, None
    except Exception as erro:
        return None, (f"Redis indisponível ({type(erro).__name__}). Sem a trava o runner não liga. "
                      "Ligue o Redis (Docker) ou use --sem-trava só para teste.")


ESPERA_S = 15          # SE6b: de quanto em quanto tempo o relógio novo tenta de novo a trava ocupada


def esperar_trava(intervalo: int, dormir=None, agora=None, cliente=None):
    """SE6b (decisão do analista, 10/12/2026): ao ligar e achar a trava ocupada, espera com calma: tenta de novo a
    cada ESPERA_S segundos até o prazo da trava (o que faltava para ela vencer, mais uma tentativa), sem sair com
    erro (o Docker não reinicia a peça). Durante a espera, anota "esperando" no Redis (batimento.CHAVE_ESPERA).
    Passou o prazo e a trava continua ocupada: há outro relógio ligado DE VERDADE (ele renovou a trava); aí este
    sai, como antes. Devolve (trava, None) ou (None, motivo). Redis fora: (None, motivo) na hora, como antes."""
    dormir = dormir or time.sleep
    agora = agora or time.monotonic
    try:
        cliente = cliente or cliente_redis_sincrono()
        trava = TravaRunner(cliente, ttl=max(TTL_S, intervalo * 3))
        if trava.adquirir():
            return trava, None
        restante = trava.ttl_restante() or trava.ttl
    except Exception as erro:
        return None, (f"Redis indisponível ({type(erro).__name__}). Sem a trava o runner não liga. "
                      "Ligue o Redis (Docker) ou use --sem-trava só para teste.")
    prazo = agora() + restante + ESPERA_S
    print(f"[Runner] A trava do relógio anterior ainda está no Redis (vence em até {restante} s). "
          f"Esperando com calma: tento de novo a cada {ESPERA_S} s.")
    try:
        while True:
            batimento.marcar_esperando(cliente, ESPERA_S * 3)
            dormir(ESPERA_S)
            try:
                if trava.adquirir():
                    print("[Runner] Peguei a trava. Ligando.")
                    return trava, None
            except Exception as erro:
                return None, (f"Redis indisponível ({type(erro).__name__}) enquanto esperava a trava. "
                              "Sem a trava o runner não liga.")
            if agora() >= prazo:
                return None, ("a trava continuou ocupada depois do prazo: outro relógio está ligado de verdade. "
                              "Este vai sair.")
    finally:
        batimento.parar_espera(cliente)


def _parar_com_sigterm() -> None:
    """DK1 (Docker): o Docker para o relógio com SIGTERM, não com Ctrl+C. Sem isto o processo
    morria sem passar pelo "finally" e a trava ficava no Redis: o relógio novo recusava ligar
    até a trava vencer. Agora SIGTERM vira Ctrl+C: marca "parado" e solta a trava."""
    def _ao_receber(_sinal, _quadro):
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, _ao_receber)
    except ValueError:          # fora da linha principal (alguns testes): nada a fazer
        pass


# OC1 (Maratona 8): o código de saída diz POR QUE o relógio parou (o Docker religa em todos os casos).
SAIDA_OK = 0                  # parado de propósito (Ctrl+C, SIGTERM do Docker) ou fim do --uma-vez
SAIDA_NAO_LIGOU = 1           # não pegou a trava ao ligar (outro relógio ligado ou Redis fora)
SAIDA_TRAVA_PERDIDA = 3       # outro relógio assumiu a trava no meio
SAIDA_REDIS = 4               # o Redis falhou ao renovar a trava
SAIDA_ERRO = 5                # erro inesperado no laço
SAIDA_SEM_AVISO = 9           # só no registro: o relógio anterior sumiu sem anotar (morto à força)
MOTIVO_RETOMOU = ("a trava do relógio tinha vencido e ninguém a tinha (o computador ficou suspenso ou uma "
                  "volta demorou demais): o relógio pegou de novo e seguiu")


def renovar_ou_retomar(trava) -> None:
    """Renova a trava. Se ela VENCEU e ninguém mais a tem (o caso de 02 a 06/12: o computador suspendeu e
    o Redis deixou a trava expirar), pega de novo e segue, anotando no Redis. Se outro relógio a tem, ou o
    Redis falhou: TravaPerdida (o relógio para e anota o motivo)."""
    try:
        if trava.renovar():
            return
    except Exception as erro:
        raise TravaPerdida(f"o Redis falhou ao renovar a trava ({type(erro).__name__})", SAIDA_REDIS) from None
    adquirir = getattr(trava, "adquirir", None)
    try:
        retomou = bool(adquirir and adquirir())
    except Exception as erro:
        raise TravaPerdida(f"o Redis falhou ao retomar a trava ({type(erro).__name__})", SAIDA_REDIS) from None
    if not retomou:
        raise TravaPerdida("outro relógio assumiu a trava", SAIDA_TRAVA_PERDIDA)
    print(f"[Runner] {datetime.now():%H:%M:%S} A trava tinha vencido (computador suspenso?). Retomei e sigo.")
    batimento.registrar_evento(trava.cliente, "retomou", MOTIVO_RETOMOU, SAIDA_OK)


def manter_vivo(trava):
    """RG1: a função que os jobs chamam a cada loja e a cada cliente. Renova a trava (90 s) e marca o
    giro. Antes só acontecia entre os trabalhos, e uma rodada cheia de remarketing (10 lojas x 10
    envios x 3 s) passava de 90 s: a trava vencia e o sinal de vida parava no meio. None = sem trava.
    OC1: trava vencida e livre é retomada; perdida para outro relógio (ou Redis fora) = TravaPerdida."""
    if trava is None:
        return None

    def vivo() -> None:
        renovar_ou_retomar(trava)
        batimento.marcar_giro(trava.cliente)
    return vivo


def _com_vivo(vivo) -> dict:
    """Sem trava (--sem-trava), os jobs são chamados como antes (sem o parâmetro)."""
    return {"vivo": vivo} if vivo is not None else {}


def _na_vez(ultimo, intervalo) -> bool:
    return ultimo is None or time.monotonic() - ultimo >= intervalo


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Relógio do sistema: avisos, alertas, remarketing, pós-venda e reativação.")
    parser.add_argument("--uma-vez", action="store_true", help="roda um ciclo e sai")
    parser.add_argument("--intervalo", type=int, default=INTERVALO_S, help="segundos entre ciclos")
    parser.add_argument("--sem-trava", action="store_true", help="SÓ PARA TESTE: liga sem Redis")
    parser.add_argument("--sem-remarketing", action="store_true", help="não roda o remarketing")
    parser.add_argument("--sem-pos-venda", action="store_true", help="não roda o pós-venda")
    parser.add_argument("--sem-reativacao", action="store_true", help="não roda a reativação")
    args = parser.parse_args(argv)
    intervalo = max(5, args.intervalo)
    _parar_com_sigterm()

    banco.criar_tabelas()
    trava = None
    if args.sem_trava:
        print("[Runner] AVISO: rodando SEM trava. Não use assim com clientes reais.")
    else:
        try:
            trava, motivo = esperar_trava(intervalo)          # SE6b: espera com calma (antes: _pegar_trava)
        except KeyboardInterrupt:                             # parado (Ctrl+C ou SIGTERM) durante a espera
            print("\n[Runner] Parado enquanto esperava a trava.")
            return SAIDA_OK
        if trava is None:
            print(f"[Runner] {motivo}")
            return SAIDA_NAO_LIGOU

    if not (config.TELEGRAM_AVISOS_TOKEN or "").strip():
        print("[Runner] AVISO: TELEGRAM_AVISOS_TOKEN vazio no .env. Os avisos vão falhar.")
    if not avisos.chat_do_operador():
        print("[Runner] AVISO: TELEGRAM_AVISOS_OPERADOR_CHAT_ID vazio. Alerta de gasto sem destino.")
    faltam_precos = precos.faltando()
    if faltam_precos:
        print(f"[Runner] AVISO: preço da IA não cadastrado ({', '.join(faltam_precos)}). "
              "O custo em reais fica zero; o teto diário de IA usa o preço padrão do modelo (SE6b). "
              "Cadastre na tela Custos.")
    if args.sem_remarketing:
        print("[Runner] Remarketing desligado nesta execução.")
    elif envio_real_ligado():
        print("[Runner] Remarketing: ENVIO REAL ligado (REMARKETING_ENVIO_REAL=1).")
    else:
        print("[Runner] Remarketing: SIMULAÇÃO (nada é enviado ao cliente).")
    if args.sem_pos_venda:
        print("[Runner] Pós-venda desligado nesta execução.")
    elif pos_venda_real_ligado():
        print("[Runner] Pós-venda: ENVIO REAL ligado (POS_VENDA_ENVIO_REAL=1).")
    else:
        print("[Runner] Pós-venda: SIMULAÇÃO (nada é enviado ao cliente).")
    if args.sem_reativacao:
        print("[Runner] Reativação desligada nesta execução.")
    elif reativacao_real_ligado():
        print("[Runner] Reativação: ENVIO REAL ligado (REATIVACAO_ENVIO_REAL=1).")
    else:
        print("[Runner] Reativação: SIMULAÇÃO (nada é enviado ao cliente).")
    print("[Runner] Envio real só sai nas lojas marcadas em Plano e limites > Envios.")
    print(f"[Runner] Ligado. Ciclo a cada {intervalo}s. Ctrl+C para parar.")

    vezes = {"remarketing": None, "pos_venda": None, "reativacao": None, "retencao": None}
    vivo = manter_vivo(trava)          # RG1: os jobs renovam a trava e o sinal no meio da rodada
    codigo, motivo = SAIDA_OK, batimento.MOTIVO_PARADO
    if trava is not None:
        _anotar_se_o_anterior_sumiu(trava.cliente)
    try:
        while True:
            if vivo is not None:
                vivo()                 # OC1: renova (ou retoma a trava vencida) e marca o giro (S9)
            _rodar_trabalhos(args, vezes, vivo)
            if args.uma_vez:
                break
            time.sleep(intervalo)
    except KeyboardInterrupt:
        print("\n[Runner] Parado.")
    except TravaPerdida as erro:
        codigo, motivo = erro.codigo, erro.motivo
        print(f"[Runner] Parando: {motivo}.")
    except Exception as erro:
        codigo, motivo = SAIDA_ERRO, f"erro inesperado no relógio ({type(erro).__name__})"
        traceback.print_exc()
        _capturar_erro("relogio:laco")
    finally:
        if trava is not None:
            batimento.marcar_parado(trava.cliente)   # S9: vermelho na hora
            batimento.registrar_evento(trava.cliente, "parou", motivo, codigo)   # OC1: o porquê
            trava.liberar()                          # só solta se ainda for dela (Lua)
    return codigo


def _anotar_se_o_anterior_sumiu(cliente) -> None:
    """OC1: o sinal de vida ficou "girando" = o relógio anterior saiu SEM passar pelo finally (morto à
    força, falta de memória, o computador desligou). Anota, para o vigia avisar com o motivo."""
    try:
        sinal = batimento.ler(cliente)
    except Exception:
        return
    if sinal and sinal.get("estado") == batimento.GIRANDO:
        batimento.registrar_evento(cliente, "parou", "o relógio anterior parou sem anotar o motivo (morto à "
                                   "força, falta de memória ou o computador desligou)", SAIDA_SEM_AVISO)


def _capturar_erro(onde: str) -> None:
    """OC2: o erro vai ao serviço de erros (desligado sem LEO_ERROS_DSN). Nunca derruba o relógio."""
    try:
        from app import erros
        erros.capturar(onde=onde)
    except Exception:
        pass


def _vencer_tratar_como_cliente() -> dict:
    """Correções 1 (A5): o "Tratar como cliente durante o teste" vence sozinho em 24 h (com Registro)."""
    from app.tratar_como_cliente import vencer_os_passados
    return vencer_os_passados()


def _um_trabalho(nome: str, funcao, vivo, ignorar: str) -> None:
    """Roda um trabalho; erro dele não derruba o relógio (só a trava perdida, que sobe). Depois de
    CADA trabalho a trava é renovada (OC1: antes, só no começo da volta)."""
    try:
        t = funcao(**_com_vivo(vivo))
        feitos = {k: v for k, v in (t or {}).items()
                  if v and k != ignorar and not (isinstance(v, dict) and not any(v.values()))}
        if feitos:
            print(f"[Runner] {datetime.now():%H:%M:%S} {nome}: {feitos}")
    except TravaPerdida:
        raise
    except Exception:
        traceback.print_exc()
        _capturar_erro(f"relogio:{nome}")
    if vivo is not None:
        vivo()


def _rodar_trabalhos(args, vezes: dict, vivo) -> None:
    """Uma volta do relógio: o ciclo (avisos, gasto, chamados parados, vendedor sumido) e a cutucada a
    cada volta; remarketing, pós-venda e reativação a cada 5 min; OC3: o prazo de guarda dos dados
    (app/retencao.py) a cada 6 h (só nas lojas com o prazo preenchido)."""
    _um_trabalho("avisos", rodar_ciclo, vivo, ignorar="")
    _um_trabalho("tratar como cliente", _vencer_tratar_como_cliente, vivo, ignorar="")   # Correções 1 (A5)
    if not args.sem_remarketing:          # RG3b: a cutucada é conferida a CADA ciclo (30 s)
        _um_trabalho("cutucada", rodar_cutucadas, vivo, ignorar="pulado")
    if not args.sem_remarketing and _na_vez(vezes["remarketing"], INTERVALO_REMARKETING_S):
        vezes["remarketing"] = time.monotonic()
        _um_trabalho("remarketing", rodar_remarketing, vivo, ignorar="pulado")
    if not args.sem_pos_venda and _na_vez(vezes["pos_venda"], INTERVALO_POS_VENDA_S):
        vezes["pos_venda"] = time.monotonic()
        _um_trabalho("pós-venda", rodar_pos_venda, vivo, ignorar="adiado")
    if not args.sem_reativacao and _na_vez(vezes["reativacao"], INTERVALO_REATIVACAO_S):
        vezes["reativacao"] = time.monotonic()
        _um_trabalho("reativação", rodar_reativacao, vivo, ignorar="adiado")
    if _na_vez(vezes.get("retencao"), INTERVALO_RETENCAO_S):   # OC3: prazo de guarda dos dados
        vezes["retencao"] = time.monotonic()
        _um_trabalho("retenção", rodar_retencao, vivo, ignorar="")
        _um_trabalho("logs antigos", logs.limpar_execucoes_antigas, vivo, ignorar="")    # SE6: 90 dias


if __name__ == "__main__":
    import banco as _banco                  # SE3: este programa vê todas as lojas (modo sistema)
    _banco.declarar_sistema("app/jobs/runner.py")
    from app import erros as _erros
    _erros.instalar("relogio")              # OC2: serviço de erros (desligado sem LEO_ERROS_DSN)
    raise SystemExit(main())
