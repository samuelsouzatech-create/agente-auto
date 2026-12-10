"""
M10 OB5 (item 3): o REDATOR do 1º toque com o Gemini real, depois de uma cutucada. Só com: pytest -m api.
O caso da JORNADA (09/12/2026): a cutucada perguntou "fotos do Onix ou visita?" e o 1º toque repetiu a mesma
pergunta. Agora o redator recebe o texto da cutucada e traz outro ângulo; se ficar parecido, escreve de novo 1 vez;
senão sai o texto reserva. 3 rodadas. Nada é enviado: sem banco, sem canal.
Teto: LEO_API_TETO_USD (padrão US$ 0,30 neste arquivo; para em US$ 0,25). Relatório: logs/testes_api/ob5_redator_<data>.txt
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from app.filtro_remarketing import parecido_com_a_cutucada
from app.jobs.remarketing import _limpar_texto, _texto_reserva, escrever_com_ia
from tests.test_remarketing_redator_api import LojaDeTeste, _msg

RAIZ = Path(__file__).resolve().parent.parent
PRECO_ENTRADA, PRECO_SAIDA = 0.25, 1.50       # US$ por milhão (gemini-3.1-flash-lite, preços da bancada)
TETO = float(os.getenv("LEO_API_TETO_USD") or "0.30")
PARAR_EM = min(TETO, 0.25)
RODADAS = 3
CUTUCADA = "Quer que eu te envie as fotos do Onix ou prefere agendar uma visita para conhecer o carro de perto?"
DADOS = {"nome": "Mário", "interesse": "Onix", "veiculo_id": 1, "carro": "Chevrolet Onix 2021",
         "carro_disponivel": True, "carro_vendido": False, "alternativa": "", "alternativa_id": None,
         "toques_anteriores": [], "cutucada": CUTUCADA, "pode_ontem": False}
HISTORICO = [_msg("cliente", "Oi, vocês têm Onix?"),
             _msg("leo", "Oi, Mário! Temos sim um Chevrolet Onix 2021, prata, manual, com 45.000 km, por R$ 72.900,00."),
             _msg("leo", CUTUCADA)]


def _usd(uso) -> float:
    return uso.tokens_entrada / 1e6 * PRECO_ENTRADA + uso.tokens_saida / 1e6 * PRECO_SAIDA


@pytest.mark.api
def test_primeiro_toque_traz_outro_angulo_depois_da_cutucada():
    loja = LojaDeTeste()
    gasto, linhas, finais = 0.0, [], []
    for rodada in range(1, RODADAS + 1):
        if gasto >= PARAR_EM:
            linhas.append(f"Rodada {rodada}: não rodou (gasto US$ {gasto:.4f} >= US$ {PARAR_EM:.2f}).")
            break
        bruto, uso = escrever_com_ia(loja, "5581900000001", "whatsapp", 1, dict(DADOS), HISTORICO)
        gasto += _usd(uso)
        texto = _limpar_texto(bruto, {72900.0}, loja)
        linhas.append(f"Rodada {rodada}, 1ª tentativa: {bruto!r}")
        origem = "ia"
        if texto and parecido_com_a_cutucada(texto, CUTUCADA):
            linhas.append("  parecida com a cutucada: escrevendo de novo")
            bruto, uso = escrever_com_ia(loja, "5581900000001", "whatsapp", 1,
                                         {**DADOS, "cutucada_parecida": texto}, HISTORICO)
            gasto += _usd(uso)
            texto = _limpar_texto(bruto, {72900.0}, loja)
            linhas.append(f"  2ª tentativa: {bruto!r}")
            if texto and parecido_com_a_cutucada(texto, CUTUCADA):
                texto = ""
        if not texto:
            texto, origem = _texto_reserva(loja, DADOS, 1), "reserva"
        linhas.append(f"  SAIRIA ({origem}): {texto}")
        finais.append(texto)
    linhas.append(f"Gasto: US$ {gasto:.4f} (teto US$ {TETO:.2f}, parar em US$ {PARAR_EM:.2f}).")
    pasta = RAIZ / "logs" / "testes_api"
    pasta.mkdir(parents=True, exist_ok=True)
    relatorio = "\n".join([f"OB5 redator x cutucada, {datetime.now():%d/%m/%Y %H:%M}", f"Cutucada: {CUTUCADA}", ""] + linhas)
    (pasta / f"ob5_redator_{datetime.now():%Y%m%d_%H%M}.txt").write_text(relatorio, encoding="utf-8")
    print("\n" + relatorio)
    assert finais, "nenhuma rodada"
    for t in finais:
        assert not parecido_com_a_cutucada(t, CUTUCADA), t
