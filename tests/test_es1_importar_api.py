"""
ES1 (Maratona 8): o texto colado com a IA REAL (Gemini). Só com: pytest -m api tests/test_es1_importar_api.py

Três textos no jeito de lojista (lista do WhatsApp, anúncio com emoji, tudo numa linha). Confere:
- a IA monta a prévia e NADA é gravado no estoque;
- o Corolla do texto da Capibaribe, que não diz a quilometragem, vem com km VAZIO e MARCADO;
- os números que estão no texto (ano, preço, km) vêm certos nos outros carros.
Relatório com o texto completo de cada prévia e o custo: logs/testes_api/importar_estoque_<data>.txt
"""
import json
from datetime import datetime
from pathlib import Path

import pytest

from app import importar_estoque as imp
from banco import conectar

pytestmark = pytest.mark.api

RAIZ = Path(__file__).resolve().parent.parent
TEXTOS = {
    "capibaribe": ("Bom dia pessoal! Chegou aqui na Capibaribe Veículos: Corolla XEi 2020 prata automático, revisado, "
                   "R$ 112.900. E o Onix LT 2021 branco manual com 45 mil km por 69.900."),
    "lista_whatsapp": ("HB20 Comfort 2019 vermelho manual 52.000km 58.500\n"
                       "Hilux SRV 2018 diesel automática preta 98 mil km R$ 189.000\n"
                       "Renegade Sport 2020 cinza automático 61mil km 92.500"),
    "anuncio": ("*SAIU DO FORNO* 🔥🔥 Compass Limited 2021, 38.500 km, branco, automático, por 149.990 à vista. "
                "Aceito troca, financio. Chama no zap!"),
}


def _ler(sql, args=()):
    c = conectar()
    try:
        return [dict(l) for l in c.execute(sql, args).fetchall()]
    finally:
        c.close()


PRECO_ENTRADA, PRECO_SAIDA = 0.25, 1.50      # US$ por milhão de tokens (modelo leve; os mesmos dos outros -m api)


def _custo():
    linha = _ler("SELECT COALESCE(SUM(tokens_entrada), 0) AS e, COALESCE(SUM(tokens_saida), 0) AS s, COUNT(*) AS n "
                 "FROM uso_custos WHERE loja_id = 1 AND tipo = 'importacao'")[0]
    return (int(linha["e"]) * PRECO_ENTRADA + int(linha["s"]) * PRECO_SAIDA) / 1_000_000, int(linha["n"])


def test_tres_textos_de_lojista_com_a_ia_real():
    estoque_antes = _ler("SELECT COUNT(*) AS n FROM estoque WHERE loja_id = 1")[0]["n"]
    custo_antes, chamadas_antes = _custo()
    relatorio, por_texto = [], {}
    for nome, texto in TEXTOS.items():
        feita = imp.ler_texto(1, texto)
        por_texto[nome] = feita
        relatorio.append(f"=== {nome}\nTEXTO: {texto}\nPRÉVIA:\n" + "\n".join(
            f"  linha {l['linha']} [{l['situacao']}] {l['nome']} valores={json.dumps(l['valores'], ensure_ascii=False)} "
            f"marcados={l['marcados']} motivo={l.get('motivo') or ''}" for l in feita["linhas"]))
    custo_depois, chamadas_depois = _custo()
    gasto = custo_depois - custo_antes
    relatorio.append(f"\nCUSTO: US$ {gasto:.5f} em {chamadas_depois - chamadas_antes} chamadas")
    pasta = RAIZ / "logs" / "testes_api"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"importar_estoque_{datetime.now():%Y%m%d_%H%M}.txt").write_text("\n".join(relatorio), encoding="utf-8")
    # (sem print: o console do Windows não mostra emoji; o texto completo está no relatório)

    assert _ler("SELECT COUNT(*) AS n FROM estoque WHERE loja_id = 1")[0]["n"] == estoque_antes   # nunca grava
    capibaribe = {l["valores"]["modelo"].split()[0].lower(): l for l in por_texto["capibaribe"]["linhas"]}
    corolla = capibaribe["corolla"]
    assert corolla["valores"]["km"] is None and "km" in corolla["marcados"]      # sem km: vazio e marcado
    assert corolla["valores"]["preco"] == 112900 and corolla["valores"]["ano"] == 2020
    assert capibaribe["onix"]["valores"]["km"] == 45000 and capibaribe["onix"]["valores"]["preco"] == 69900
    assert len(por_texto["lista_whatsapp"]["linhas"]) == 3
    compass = por_texto["anuncio"]["linhas"][0]["valores"]
    assert compass["km"] == 38500 and compass["preco"] == 149990 and compass["ano"] == 2021
    assert gasto < 0.05
