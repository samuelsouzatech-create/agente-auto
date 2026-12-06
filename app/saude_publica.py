"""
Saúde pública para o monitor de fora (Maratona 8, OC2; V3 do raio-x).

GET /saude (no webhook, publicado pelo porteiro em https://<domínio>/saude) responde SÓ:
  200 "ok"     -> o banco responde, o Redis responde e o relógio está girando;
  503 "falha"  -> qualquer um deles não.
Sem nenhum dado (nem qual peça falhou, nem versão): quem quiser saber o motivo olha o vigia/Visão geral.
Para quê: o vigia não avisa se o SERVIDOR INTEIRO cair (ele cai junto). Um monitor de fora (UptimeRobot
ou parecido) consulta esta rota a cada poucos minutos e avisa quando ela falha ou não responde.
Como cadastrar: docs/hospedagem_pendencias.md.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable


def _banco_responde() -> bool:
    try:
        import banco
        conexao = banco.conectar(somente_leitura=True)
        try:
            conexao.execute("SELECT 1").fetchone()
        finally:
            conexao.close()
        return True
    except Exception:
        return False


def tudo_certo(*, cliente_redis=None, banco_ok: Callable[[], bool] | None = None,
               agora: datetime | None = None) -> bool:
    """As mesmas regras do vigia e da Visão geral (app/visao_geral.py) para banco, Redis e relógio."""
    from app import visao_geral as vg
    agora = agora or datetime.now(timezone.utc)
    if not (banco_ok or _banco_responde)():
        return False
    try:
        cliente_redis = cliente_redis if cliente_redis is not None else vg.cliente_redis()
    except Exception:
        return False
    if not vg._redis_responde(cliente_redis):
        return False
    return vg._item_relogio(cliente_redis, agora)["nivel"] != vg.VERMELHO
