"""Dados que a própria bateria cria (nada vem de loja real): planilhas com erros de propósito, a versão corrigida,
texto colado no jeito de mensagem de lojista e 8 fotos com nome que casa com os carros.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from openpyxl import Workbook
from PIL import Image, ImageDraw

# 10 carros (código, marca, modelo, ano, km, cor, câmbio, preço). O preço vai no jeito brasileiro ("94.900").
CARROS = [
    ("E01", "Chevrolet", "Onix", "2021", "45.000", "Prata", "Manual", "72.900"),
    ("E02", "Hyundai", "HB20", "2020", "52000", "Branco", "Manual", "68.500"),
    ("E03", "Toyota", "Corolla", "2019", "78.000", "Preto", "Automático", "94.900"),
    ("E04", "Honda", "Civic", "2018", "88000", "Cinza", "Automático", "99.000"),
    ("E05", "Jeep", "Compass", "2021", "41.500", "Branco", "Automático", "139.900"),
    ("E06", "Volkswagen", "T-Cross", "2022", "30000", "Azul", "Automático", "121.000"),
    ("E07", "Renault", "Kwid", "2022", "22.000", "Vermelho", "Manual", "52.900"),
    ("E08", "Fiat", "Argo", "2020", "61000", "Prata", "Manual", "63.900"),
    ("E09", "Jeep", "Renegade", "2019", "70.000", "Preto", "Automático", "89.900"),
    ("E10", "Volkswagen", "Polo", "2021", "39000", "Branco", "Manual", "79.900"),
]
# O que o banco precisa ter depois de confirmar (preço e km como números)
ESPERADO = {c[0]: {"modelo": c[2], "preco": float(c[7].replace(".", "")), "km": int(c[4].replace(".", ""))}
            for c in CARROS}

# Cabeçalho com nomes DIFERENTES do modelo (Quilometragem, Valor, Transmissão) e uma coluna que não existe
CABECALHO = ["Código", "Marca", "Modelo", "Ano", "Quilometragem", "Cor", "Transmissão", "Valor", "Observação"]


def _linhas(com_erros: bool) -> list[list[str]]:
    linhas = [[*c, ""] for c in CARROS]
    if com_erros:
        linhas[3][4] = ""                    # E04 Civic: km vazio
        linhas.append(list(linhas[1]))       # E02 HB20 repetido (linha duplicada)
        linhas[6][7] = "barato"              # E07 Kwid: preço que não dá para ler
    return linhas


def planilha_xlsx(com_erros: bool) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(CABECALHO)
    for linha in _linhas(com_erros):
        ws.append(linha)
    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()


def planilha_csv(com_erros: bool) -> bytes:
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";")
    escritor.writerow(CABECALHO)
    for linha in _linhas(com_erros):
        escritor.writerow(linha)
    return saida.getvalue().encode("utf-8-sig")


TEXTO_COLADO = """Bom dia! Segue o estoque atualizado:
- Chevrolet Onix LT 2021 prata, 45 mil km, R$ 72.900, manual
- Hyundai HB20 Comfort 2020 branco, 52 mil km, R$ 68.500, manual
- Toyota Corolla XEi 2019 preto, 78 mil km, R$ 94.900, automático
- Honda Civic EXL 2018 cinza, R$ 99.000, automático
- Jeep Compass Longitude 2021 branco, 41.500 km, R$ 139.900, automático
Qualquer coisa me chama!"""


def fotos(pasta: Path) -> list[Path]:
    """8 fotos (Pillow), com o nome do carro no arquivo: "marca modelo ano-n.jpg"."""
    pasta.mkdir(parents=True, exist_ok=True)
    nomes = []
    for i, (_, marca, modelo, ano, *_resto) in enumerate(CARROS[:8]):
        img = Image.new("RGB", (800, 600), (40 + i * 20, 90, 140 - i * 10))
        d = ImageDraw.Draw(img)
        d.rectangle((100, 200, 700, 450), fill=(220, 220, 220))
        d.text((120, 220), f"{marca} {modelo} {ano}", fill=(0, 0, 0))
        caminho = pasta / f"{marca} {modelo} {ano}-1.jpg"
        img.save(caminho, "JPEG", quality=80)
        nomes.append(caminho)
    return nomes


def jpeg(cor: tuple[int, int, int]) -> bytes:
    """Correções 1 (cenário j): uma foto simples de uma cor."""
    import io
    saida = io.BytesIO()
    Image.new("RGB", (640, 480), cor).save(saida, "JPEG", quality=80)
    return saida.getvalue()
