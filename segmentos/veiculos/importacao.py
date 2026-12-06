"""
Importação do estoque do ramo de VEÍCULOS (ES1, Maratona 8).

O motor (app/importar_estoque.py) lê a planilha (CSV ou XLSX) ou pede à IA para ler o texto colado,
monta a PRÉVIA (novos / alterados / com erro) e só grava quando a pessoa confirma. O que é de carro
mora AQUI: as colunas da planilha, como cada valor é lido ("45 mil km", "R$ 89.900"), como um carro
da planilha é reconhecido no estoque (código da loja ou final da placa) e a guarda da IA.

Regra da IA: o que ela não achou no texto fica VAZIO e marcado (nunca inventa km, preço nem ano).
A guarda confere: todo número que a IA devolveu precisa aparecer no texto colado; se não aparece,
o campo volta vazio e marcado.

Contrato com o motor (nomes que o motor procura pelo app.segmentos.gancho):
  COLUNAS, OBRIGATORIOS, EXEMPLOS, ler_linha, conferir_da_ia, PROMPT_TEXTO, achar_no_estoque,
  valores_para_gravar, nome_do_item, diferencas.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from banco import conectar

# coluna da planilha -> (campo, rótulo na tela)
COLUNAS = (
    ("codigo", "codigo_loja", "Código da loja"),
    ("marca", "marca", "Marca"),
    ("modelo", "modelo", "Modelo"),
    ("ano", "ano", "Ano"),
    ("km", "km", "Km"),
    ("cor", "cor", "Cor"),
    ("cambio", "cambio", "Câmbio"),
    ("preco", "preco", "Preço"),
    ("final_placa", "final_placa", "Final da placa"),
)
CAMPOS = tuple(c for _, c, _ in COLUNAS)
ROTULOS = {c: r for _, c, r in COLUNAS}
OBRIGATORIOS = ("marca", "modelo", "ano", "km", "cor", "cambio", "preco")
EXEMPLOS = (
    {"codigo": "A101", "marca": "Chevrolet", "modelo": "Onix LT 1.0", "ano": "2021", "km": "45000",
     "cor": "Prata", "cambio": "Manual", "preco": "69900", "final_placa": "3"},
    {"codigo": "A102", "marca": "Toyota", "modelo": "Corolla XEi", "ano": "2020", "km": "62000",
     "cor": "Branco", "cambio": "Automático", "preco": "112000", "final_placa": "8"},
)
# Nomes de coluna que as lojas usam (sem acento, minúsculas) -> coluna padrão
APELIDOS = {
    "codigo": "codigo", "cod": "codigo", "codigo da loja": "codigo", "id": "codigo", "ref": "codigo",
    "referencia": "codigo", "marca": "marca", "fabricante": "marca", "modelo": "modelo", "versao": "modelo",
    "ano": "ano", "ano modelo": "ano", "ano/modelo": "ano", "km": "km", "quilometragem": "km",
    "kms": "km", "cor": "cor", "cambio": "cambio", "transmissao": "cambio", "preco": "preco",
    "valor": "preco", "preco (r$)": "preco", "final da placa": "final_placa", "final_placa": "final_placa",
    "placa": "final_placa",
}
ANO_MINIMO = 1950
MAX_KM = 2_000_000
MAX_PRECO = 10_000_000
MAX_TEXTO = 60


def sem_acento(texto) -> str:
    t = unicodedata.normalize("NFD", str(texto or "")).lower().strip()
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def coluna_padrao(nome: str) -> str | None:
    return APELIDOS.get(" ".join(sem_acento(nome).split()))


# ------------------------------------------------------------ ler cada valor

def _numero(texto: str, *, mil: bool) -> float | None:
    """'45.000', '45 mil', '45mil km', 'R$ 89.900,00', '89,9 mil' -> número. None se não houver."""
    t = sem_acento(texto).replace("r$", " ").replace("km", " ").strip()
    if not t:
        return None
    m = re.search(r"(\d+(?:[.\s]\d{3})*(?:,\d+)?|\d+(?:\.\d+)?)\s*(mil|k)?\b", t)
    if not m:
        return None
    bruto, multiplicador = m.group(1), m.group(2)
    if "," in bruto:
        bruto = bruto.replace(".", "").replace(" ", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:[.\s]\d{3})+", bruto):
        bruto = bruto.replace(".", "").replace(" ", "")
    valor = float(bruto)
    if multiplicador and mil:
        valor *= 1000
    return valor


def _ano(texto: str) -> int | None:
    m = re.search(r"\b(19[5-9]\d|20\d\d)\b", sem_acento(texto))
    return int(m.group(1)) if m else None


def _cambio(texto: str) -> str | None:
    t = sem_acento(texto)
    if not t:
        return None
    if t.startswith("aut") or t in ("at", "cvt") or "automat" in t:
        return "Automático"
    if t.startswith("man") or t in ("mt", "mecanico"):
        return "Manual"
    return "?"


def ler_linha(bruta: dict) -> tuple[dict, list[str], dict]:
    """Uma linha da planilha (coluna padrão -> texto) -> (valores, faltando, erros por campo).
    Vazio = None (fica vazio e marcado na prévia). Valor que não deu para ler vira erro do campo."""
    valores: dict = {c: None for c in CAMPOS}
    erros: dict = {}
    for coluna, campo, rotulo in COLUNAS:
        texto = " ".join(str(bruta.get(coluna) or "").split())
        if not texto:
            continue
        if campo in ("marca", "modelo", "cor", "codigo_loja"):
            if len(texto) > MAX_TEXTO:
                erros[campo] = f"{rotulo}: no máximo {MAX_TEXTO} caracteres."
            valores[campo] = texto[:MAX_TEXTO]
        elif campo == "ano":
            ano = _ano(texto)
            if ano is None or not ANO_MINIMO <= ano <= date.today().year + 1:
                erros[campo] = f"Ano inválido: {texto}."
            valores[campo] = ano
        elif campo == "km":
            km = _numero(texto, mil=True)
            if km is None or not 0 <= km <= MAX_KM:
                erros[campo] = f"Km inválido: {texto}."
            valores[campo] = None if km is None else int(round(km))
        elif campo == "preco":
            preco = _numero(texto, mil=True)
            if preco is None or not 0 < preco <= MAX_PRECO:
                erros[campo] = f"Preço inválido: {texto}."
            valores[campo] = preco
        elif campo == "cambio":
            cambio = _cambio(texto)
            if cambio == "?":
                erros[campo] = f"Câmbio: use Automático ou Manual ({texto})."
                cambio = None
            valores[campo] = cambio
        elif campo == "final_placa":
            digitos = re.sub(r"[^0-9a-z]", "", sem_acento(texto))
            valores[campo] = digitos[-1:].upper() or None      # o final: o último caractere
    faltando = [c for c in OBRIGATORIOS if valores.get(c) in (None, "") and c not in erros]
    return valores, faltando, erros


# ------------------------------------------------------------ a IA lendo o texto colado

PROMPT_TEXTO = """Você recebe um texto que um lojista de carros colou (lista do WhatsApp, anúncio,
anotação). Extraia CADA carro numa linha. Responda SÓ com JSON: {"carros": [ {...}, ... ]}.
Campos de cada carro (texto, como está escrito no original): "marca", "modelo", "ano", "km", "cor",
"cambio", "preco", "codigo", "final_placa".
REGRAS:
- Campo que o texto NÃO diz fica "" (vazio). NUNCA invente, estime ou complete km, preço, ano, cor ou câmbio.
- "modelo" inclui a versão (ex.: "Onix LT 1.0").
- Não junte dois carros numa linha e não repita carro.
TEXTO:
"""


def _numeros_do_texto(texto: str) -> set[str]:
    """Os números que aparecem no texto, sem pontuação ('45.000' e '45 mil' -> '45000', '45')."""
    t = sem_acento(texto)
    achados = set()
    for m in re.finditer(r"\d+(?:[.,\s]\d+)*", t):
        bruto = m.group(0).strip()
        achados.add(re.sub(r"\D", "", bruto))
        for parte in re.split(r"[.,\s]", bruto):
            if parte:
                achados.add(parte)
    return achados


def conferir_da_ia(texto_original: str, linha: dict) -> tuple[dict, list[str]]:
    """A guarda: número (ano, km, preço, código, final) que não aparece no texto colado sai.
    Devolve (linha conferida, campos que a guarda esvaziou)."""
    numeros = _numeros_do_texto(texto_original)
    tirados = []
    conferida = {}
    for coluna, _, _ in COLUNAS:
        valor = " ".join(str(linha.get(coluna) or "").split())
        digitos = re.findall(r"\d+", sem_acento(valor))
        if valor and digitos and not all(d in numeros or d.lstrip("0") in numeros for d in digitos):
            tirados.append(coluna)
            valor = ""
        conferida[coluna] = valor
    return conferida, tirados


# ------------------------------------------------------------ o mesmo carro no estoque

def achar_no_estoque(loja_id: int, valores: dict) -> dict | None:
    """O carro desta loja que é o MESMO da linha: pelo código da loja; sem código, pelo final da
    placa com a mesma marca e o mesmo modelo (o final sozinho repete demais)."""
    conexao = conectar()
    try:
        if valores.get("codigo_loja"):
            linha = conexao.execute(
                "SELECT * FROM estoque WHERE loja_id = ? AND lower(codigo_loja) = lower(?) ORDER BY id LIMIT 1",
                (loja_id, valores["codigo_loja"])).fetchone()
            return dict(linha) if linha else None
        if valores.get("final_placa") and valores.get("marca") and valores.get("modelo"):
            linhas = conexao.execute(
                "SELECT * FROM estoque WHERE loja_id = ? AND upper(final_placa) = upper(?) "
                "AND sem_acento(marca) = sem_acento(?) AND sem_acento(modelo) = sem_acento(?) ORDER BY id",
                (loja_id, valores["final_placa"], valores["marca"], valores["modelo"])).fetchall()
            return dict(linhas[0]) if len(linhas) == 1 else None
        return None
    finally:
        conexao.close()


def nome_do_item(valores: dict) -> str:
    return " ".join(str(valores.get(c) or "") for c in ("marca", "modelo", "ano")).strip()


def diferencas(atual: dict, valores: dict) -> dict:
    """campo -> {antes, depois}, só do que a linha traz preenchido e é diferente."""
    mudou = {}
    for campo in CAMPOS:
        novo = valores.get(campo)
        if novo in (None, ""):
            continue
        velho = atual.get(campo)
        if campo == "preco":
            iguais = velho is not None and abs(float(velho) - float(novo)) < 0.005
        else:
            iguais = sem_acento(velho) == sem_acento(novo)
        if not iguais:
            mudou[campo] = {"antes": velho, "depois": novo}
    return mudou


def valores_para_gravar(valores: dict, atual: dict | None = None) -> tuple[dict, dict]:
    """(campos do cadastro do estoque, campos extras do ramo). Na alteração, o que a linha não traz
    fica como está."""
    base = {"marca": None, "modelo": None, "ano": None, "km": None, "cor": None, "cambio": None,
            "preco": None}
    for campo in base:
        novo = valores.get(campo)
        base[campo] = novo if novo not in (None, "") else (atual or {}).get(campo)
    extras = {c: valores.get(c) for c in ("codigo_loja", "final_placa") if valores.get(c) not in (None, "")}
    return base, extras
