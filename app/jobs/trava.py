"""
Trava do runner no Redis (revisão da Etapa 1).

Só UM runner por vez em todo o sistema, mesmo que alguém abra dois
terminais ou dois servidores. A trava expira sozinha (TTL) se o runner
morrer, e é renovada a cada ciclo. Só o dono renova ou libera (Lua).
"""
from __future__ import annotations

import uuid

CHAVE = "trava:runner"
TTL_S = 90

_RENOVAR = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("expire", KEYS[1], ARGV[2])
else
    return 0
end
"""
_LIBERAR = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


class TravaPerdida(RuntimeError):
    """O relógio tem de parar (outro assumiu a trava ou o Redis falhou): 'codigo' é o código de saída
    (app/jobs/runner.py, SAIDA_*). Fica aqui (e não no runner) para os trabalhos poderem deixá-la subir
    sem importar o runner."""

    def __init__(self, motivo: str = "perdi a trava do relógio no meio da rodada", codigo: int = 3):
        super().__init__(motivo)
        self.motivo, self.codigo = motivo, codigo


def cliente_redis_sincrono():
    import redis
    from app.redis_cliente import REDIS_URL
    return redis.Redis.from_url(REDIS_URL, decode_responses=True)


class TravaRunner:
    def __init__(self, cliente, chave: str = CHAVE, ttl: int = TTL_S):
        self.cliente, self.chave, self.ttl = cliente, chave, int(ttl)
        self.token = uuid.uuid4().hex

    def adquirir(self) -> bool:
        return bool(self.cliente.set(self.chave, self.token, nx=True, ex=self.ttl))

    def renovar(self) -> bool:
        return bool(self.cliente.eval(_RENOVAR, 1, self.chave, self.token, self.ttl))

    def ttl_restante(self) -> int | None:
        """Segundos até a trava (de quem estiver com ela) vencer; None se não há trava ou sem prazo."""
        restante = self.cliente.ttl(self.chave)
        return int(restante) if isinstance(restante, int) and restante > 0 else None

    def liberar(self, tentativas: int = 3, dormir=None) -> bool:
        """Solta a trava (só se for dela). SE6b: o Redis pode estar sendo trocado junto com o relógio (o Docker
        recria as peças ao mesmo tempo); tenta até 3 vezes, 1 s entre elas, antes de desistir."""
        import time
        dormir = dormir or time.sleep
        for vez in range(1, max(1, tentativas) + 1):
            try:
                self.cliente.eval(_LIBERAR, 1, self.chave, self.token)
                return True
            except Exception as erro:
                if vez == tentativas:
                    print(f"[Runner] Aviso: não consegui liberar a trava ({type(erro).__name__}).")
                    return False
                dormir(1)
        return False
