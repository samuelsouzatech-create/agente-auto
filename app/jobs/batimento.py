"""
Sinal de vida do relógio (S9 da Fase 3).

O runner (app/jobs/runner.py) grava no Redis, a cada giro, a hora (UTC) em que
girou. Ao parar (Ctrl+C ou fim do --uma-vez), grava "parado" (decisão 1A):
assim a Visão geral fica vermelha na hora, sem esperar 2 minutos.
Com --sem-trava o runner não grava nada (a Visão geral fica vermelha).

Gravar nunca derruba o runner: erro vira só um aviso no terminal.
Ler pode dar erro (Redis fora): quem lê decide o que mostrar.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

CHAVE = "saude:relogio"
GIRANDO = "girando"
PARADO = "parado"
FORMATO = "%Y-%m-%d %H:%M:%S"


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _gravar(cliente, estado: str, agora: datetime | None = None) -> bool:
    quando = _utc(agora or datetime.now(timezone.utc)).strftime(FORMATO)
    try:
        cliente.set(CHAVE, json.dumps({"estado": estado, "quando": quando}))
        return True
    except Exception as erro:
        print(f"[Runner] Aviso: não consegui gravar o sinal do relógio ({type(erro).__name__}).")
        return False


def marcar_giro(cliente, agora: datetime | None = None) -> bool:
    return _gravar(cliente, GIRANDO, agora)


def marcar_parado(cliente, agora: datetime | None = None) -> bool:
    return _gravar(cliente, PARADO, agora)


# SE6b: o relógio que acabou de ligar e achou a trava do anterior ainda no Redis ESPERA com calma (não sai e o
# Docker não o reinicia). Enquanto espera, anota aqui (com prazo curto, renovado a cada tentativa): a Visão geral
# mostra "Ligando" (amarelo), o vigia não avisa "relógio parado" e a saúde do Docker fica verde.
CHAVE_ESPERA = "saude:relogio:esperando"


def marcar_esperando(cliente, segundos: int) -> bool:
    try:
        cliente.set(CHAVE_ESPERA, "1", ex=max(int(segundos), 1))
        return True
    except Exception as erro:
        print(f"[Runner] Aviso: não consegui anotar a espera no Redis ({type(erro).__name__}).")
        return False


def parar_espera(cliente) -> None:
    try:
        cliente.delete(CHAVE_ESPERA)
    except Exception:
        pass


def esperando(cliente) -> bool:
    """Erro do Redis sobe para quem chamou (como em ler)."""
    return bool(cliente.exists(CHAVE_ESPERA))


def ler(cliente) -> dict | None:
    """{"estado": "girando"/"parado", "quando": datetime UTC} ou None (nunca gravado).
    Erro do Redis sobe para quem chamou."""
    texto = cliente.get(CHAVE)
    if not texto:
        return None
    try:
        dados = json.loads(texto)
        quando = datetime.strptime(dados["quando"], FORMATO).replace(tzinfo=timezone.utc)
        return {"estado": dados.get("estado"), "quando": quando}
    except (TypeError, ValueError, KeyError):
        return None


def avisar_que_esta_vivo(vivo) -> None:
    """RG1: os jobs chamam isto a cada loja e a cada cliente processado. 'vivo' é a função do
    runner que renova a trava e marca o giro (None = rodando fora do runner: nada a fazer).
    Se a trava foi perdida, o erro sobe e o job para (outro runner assumiu)."""
    if vivo is not None:
        vivo()


# ------------------------------------------------------------ OC1 (Maratona 8): por que o relógio parou

EVENTOS = "saude:relogio:eventos"       # lista no Redis, o mais novo primeiro
CONTADOR = "saude:relogio:eventos:n"
MAX_EVENTOS = 50
MOTIVO_PARADO = "parado de propósito (Ctrl+C ou o Docker parou o relógio)"


def registrar_evento(cliente, tipo: str, motivo: str, codigo: int = 0, agora: datetime | None = None) -> bool:
    """tipo: "parou" (o processo vai sair; codigo = código de saída) ou "retomou" (a trava tinha
    vencido e ninguém a tinha: o relógio pegou de novo e seguiu). O vigia lê e avisa o operador.
    Nunca derruba o relógio (Redis fora: só o aviso no terminal)."""
    quando = _utc(agora or datetime.now(timezone.utc)).strftime(FORMATO)
    try:
        numero = int(cliente.incr(CONTADOR))
        cliente.lpush(EVENTOS, json.dumps({"n": numero, "tipo": tipo, "motivo": motivo,
                                           "codigo": int(codigo), "quando": quando}, ensure_ascii=False))
        cliente.ltrim(EVENTOS, 0, MAX_EVENTOS - 1)
        return True
    except Exception as erro:
        print(f"[Runner] Aviso: não consegui anotar o motivo no Redis ({type(erro).__name__}).")
        return False


def ler_eventos(cliente) -> list[dict]:
    """Os eventos do relógio, o mais novo primeiro. Erro do Redis sobe para quem chamou."""
    eventos = []
    for texto in cliente.lrange(EVENTOS, 0, MAX_EVENTOS - 1) or []:
        try:
            eventos.append(json.loads(texto))
        except (TypeError, ValueError):
            continue
    return eventos
