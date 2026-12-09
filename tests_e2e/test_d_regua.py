"""Cenário (d): a régua de retomada com o relógio controlado pelo teste.
- Cutucada: 5 min depois da última fala do Léo, a qualquer hora (não sai aos 4 min, sai aos 6).
- 1º toque: 2 h depois da última mensagem ou da cutucada (a mais recente).
- Faixa: o 1º toque só COMEÇA entre 09:00 e 20:00 (fora dela, espera a abertura das 09:00).
As conversas acontecem de verdade (webhook, Léo, Meta falsa); depois as horas delas são levadas para um dia
escolhido pelo teste (o "relógio"), e os trabalhos do relógio rodam com esse agora."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from tests_e2e.ambiente import como_o_relogio
from tests_e2e.test_a_implantacao import ESTADO, NUMERO_DA_LOJA

RECIFE = ZoneInfo("America/Recife")
DIA = (datetime.now(RECIFE) - timedelta(days=3)).date()


def _local(h, m=0, dia=0) -> datetime:
    return datetime(DIA.year, DIA.month, DIA.day, h, m, tzinfo=RECIFE).astimezone(timezone.utc) + timedelta(days=dia)


def _levar_conversa(s, loja, lead, inicio_utc: datetime):
    """Leva as mensagens da conversa para 'inicio' (mantendo a ordem, 20 s entre elas)."""
    from app.relogio import para_banco
    ids = [r["id"] for r in s.consulta("SELECT id FROM mensagens WHERE loja_id = ? AND lead_id = ? ORDER BY id",
                                       (loja, lead))]
    for n, i in enumerate(ids):
        s.executar("UPDATE mensagens SET criado_em = ? WHERE id = ?", (para_banco(inicio_utc + timedelta(seconds=20 * n)), i))
    return inicio_utc + timedelta(seconds=20 * (len(ids) - 1))      # a última fala (do Léo)


def _cutucadas(loja, agora):
    from app.jobs.cutucada import rodar_cutucadas
    return como_o_relogio(rodar_cutucadas, agora, envio_real=True, lojas=[loja])


def _toques(loja, agora):
    from app.jobs.remarketing import rodar_remarketing
    return como_o_relogio(rodar_remarketing, agora, envio_real=True, pausa_s=0, lojas=[loja])


def _enviados(s, loja, lead, tabela):
    return s.consulta(f"SELECT estado, criado_em FROM {tabela} WHERE loja_id = ? AND lead_id = ? AND estado = 'enviado'",
                      (loja, lead))


def test_d_regua_cutucada_primeiro_toque_e_faixa(sistema):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    manha, tarde = "5581988880401", "5581988880402"
    s.cliente_escreve(NUMERO_DA_LOJA, manha, "Oi, vocês têm Onix?", nome="Mário Manhã")
    s.cliente_escreve(NUMERO_DA_LOJA, tarde, "Oi, vocês têm Polo?", nome="Telma Tarde")
    fim_manha = _levar_conversa(s, loja, manha, _local(10, 0))
    fim_tarde = _levar_conversa(s, loja, tarde, _local(18, 30))
    antes = {lead: len(s.enviados_whatsapp(lead)) for lead in (manha, tarde)}

    # --- cutucada: 5 min, a qualquer hora
    _cutucadas(loja, fim_manha + timedelta(minutes=4))
    assert not _enviados(s, loja, manha, "remarketing_cutucadas"), "cutucada antes dos 5 min"
    r = _cutucadas(loja, fim_manha + timedelta(minutes=6))
    print("\n[d] cutucada manhã ->", r, s.enviados_whatsapp(manha)[antes[manha]:])
    assert len(_enviados(s, loja, manha, "remarketing_cutucadas")) == 1
    assert len(s.enviados_whatsapp(manha)) == antes[manha] + 1, "a cutucada não saiu pelo canal"
    _cutucadas(loja, fim_manha + timedelta(minutes=30))
    assert len(_enviados(s, loja, manha, "remarketing_cutucadas")) == 1, "uma cutucada só por silêncio"
    cutucada_manha = fim_manha + timedelta(minutes=6)
    _cutucadas(loja, fim_tarde + timedelta(minutes=6))
    cutucada_tarde = fim_tarde + timedelta(minutes=6)
    assert len(_enviados(s, loja, tarde, "remarketing_cutucadas")) == 1

    # --- 1º toque: 2 h da cutucada (a mais recente)
    _toques(loja, cutucada_manha + timedelta(hours=2) - timedelta(minutes=2))
    assert not _enviados(s, loja, manha, "remarketing_envios"), "1º toque antes das 2 h"
    r = _toques(loja, cutucada_manha + timedelta(hours=2, minutes=2))
    print("[d] 1º toque manhã ->", r, s.enviados_whatsapp(manha)[antes[manha] + 1:])
    assert len(_enviados(s, loja, manha, "remarketing_envios")) == 1, "o 1º toque não saiu às 12h08"

    # --- faixa 09-20: a tarde passaria das 20 h -> espera as 09:00 do dia seguinte
    _toques(loja, cutucada_tarde + timedelta(hours=2, minutes=2))          # ~20:38
    assert not _enviados(s, loja, tarde, "remarketing_envios"), "toque começou depois das 20 h"
    _toques(loja, _local(8, 55, dia=1))
    assert not _enviados(s, loja, tarde, "remarketing_envios"), "toque antes das 09 h"
    _toques(loja, _local(9, 5, dia=1))
    assert len(_enviados(s, loja, tarde, "remarketing_envios")) == 1, "o toque não saiu na abertura das 09 h"
