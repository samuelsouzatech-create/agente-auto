"""
Fotos em massa (ES2, Maratona 8): várias fotos de uma vez, ligadas ao item pelo NOME DO ARQUIVO.

Regra do nome (a mesma no operador e no painel):
- o nome do arquivo, sem a extensão e sem o número de ordem do fim ("-1", "_2", " (3)"), é comparado
  (sem acento, sem maiúscula, sem espaço/traço) com o CÓDIGO do item na loja (estoque.codigo_loja, vindo
  da planilha) ou com o nome do item ("marca modelo ano", ex.: "onix-2020-1.jpg" não liga, "chevrolet onix 2020"
  liga se só houver um);
- nome que liga a mais de um item, ou a nenhum: fica "sem par" e a pessoa escolhe o item na prévia;
- a ordem dentro do item segue o número do fim (sem número = antes) e depois o nome. As fotos novas entram
  DEPOIS das que o item já tem; item sem foto: a primeira nova vira a capa.

Nada é gravado na prévia. Na confirmação cada foto passa pelo MESMO preparo (app/fotos.py, via
estoque.adicionar_fotos: sem metadados, reduzida, depósito da loja). Item vendido não recebe foto.
"""
from __future__ import annotations

import re
import unicodedata

from banco import conectar

MAX_ARQUIVOS = 200
MSG_DEMAIS = f"No máximo {MAX_ARQUIVOS} fotos por vez."
SEM_PAR = "Não achamos o carro pelo nome do arquivo. Escolha o carro."
VARIOS = "O nome do arquivo serve para mais de um carro. Escolha o carro."

_ORDEM = re.compile(r"(?:[\s_\-.]+\(?(\d{1,3})\)?|\((\d{1,3})\))$")


def _chave(texto) -> str:
    t = unicodedata.normalize("NFD", str(texto or "")).lower()
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^0-9a-z]", "", t)


def _base_e_ordem(nome: str) -> tuple[str, int]:
    base = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", (nome or "").replace("\\", "/").rsplit("/", 1)[-1]).strip()
    achou = _ORDEM.search(base)
    if achou and achou.start() > 0:
        return base[:achou.start()], int(achou.group(1) or achou.group(2))
    return base, 0


def _itens(loja_id) -> list[dict]:
    conexao = conectar()
    try:
        return [dict(l) for l in conexao.execute(
            "SELECT id, marca, modelo, ano, codigo_loja, status, fotos FROM estoque "
            "WHERE loja_id = ? AND status != 'vendido' ORDER BY id", (loja_id,)).fetchall()]
    finally:
        conexao.close()


def nome_do_item(item: dict) -> str:
    return f'{item["marca"]} {item["modelo"]} {item["ano"]}'


def previa(loja_id, nomes: list[str]) -> dict:
    """Para cada arquivo: o item achado ou o motivo de não achar, na ordem de envio. Não grava nada.
    {"arquivos": [{"arquivo", "item_id", "item", "ordem", "mensagem"}], "itens": [{"item_id", "item"}]}"""
    if len(nomes) > MAX_ARQUIVOS:
        raise ValueError(MSG_DEMAIS)
    itens = _itens(loja_id)
    por_codigo, por_nome = {}, {}
    for item in itens:
        if item.get("codigo_loja"):
            por_codigo.setdefault(_chave(item["codigo_loja"]), []).append(item)
        por_nome.setdefault(_chave(nome_do_item(item)), []).append(item)
    saida = []
    for nome in nomes:
        base, ordem = _base_e_ordem(nome)
        inteiro = _chave(re.sub(r"\.[A-Za-z0-9]{2,5}$", "", nome or ""))
        # primeiro o nome inteiro (código "AB-12" não perde o "-12"), depois sem o número de ordem
        achados = (por_codigo.get(inteiro) or por_codigo.get(_chave(base)) or por_nome.get(inteiro)
                   or por_nome.get(_chave(base)) or [])
        if achados and (por_codigo.get(inteiro) or por_nome.get(inteiro)):
            ordem = 0
        linha = {"arquivo": nome, "item_id": None, "item": None, "ordem": ordem, "mensagem": None}
        if len(achados) == 1:
            linha["item_id"], linha["item"] = achados[0]["id"], nome_do_item(achados[0])
        else:
            linha["mensagem"] = VARIOS if achados else SEM_PAR
        saida.append(linha)
    # na ORDEM DE ENVIO: por item, pelo número do fim do nome; os sem par no fim (na ordem recebida)
    saida.sort(key=lambda l: (l["item_id"] is None, l["item_id"] or 0, l["ordem"],
                              l["arquivo"].lower() if l["item_id"] else ""))
    return {"arquivos": saida, "itens": [{"item_id": i["id"], "item": nome_do_item(i)} for i in itens]}


def confirmar(loja_id, arquivos: list[tuple[str, bytes]], destinos: list) -> dict:
    """arquivos: [(nome, bytes)]; destinos: o item de cada arquivo, na mesma ordem (None/0 = não enviar).
    Agrupa por item, ordena pelo número do fim do nome e chama estoque.adicionar_fotos (o preparo único).
    Devolve {"enviadas": n, "itens": n, "recusadas": [(nome, mensagem)]}."""
    from app import estoque
    if len(arquivos) > MAX_ARQUIVOS:
        raise ValueError(MSG_DEMAIS)
    if len(destinos) != len(arquivos):
        raise ValueError("Escolha o carro de cada foto.")
    validos = {i["id"] for i in _itens(loja_id)}
    grupos: dict[int, list] = {}
    recusadas = []
    for (nome, dados), destino in zip(arquivos, destinos):
        if not destino:
            continue
        if int(destino) not in validos:
            recusadas.append((nome, "Carro não encontrado nesta loja ou já vendido."))
            continue
        grupos.setdefault(int(destino), []).append((nome, dados))
    enviadas = 0
    for item_id, lista in grupos.items():
        lista.sort(key=lambda a: (_base_e_ordem(a[0])[1], a[0].lower()))
        try:
            _refs, recusadas_do_item = estoque.adicionar_fotos(item_id, lista, loja_id=loja_id)
        except estoque.FotosInvalidas as erro:
            recusadas.extend((nome, str(erro)) for nome, _ in lista)
            continue
        recusadas.extend(recusadas_do_item)
        enviadas += len(lista) - len(recusadas_do_item)
    return {"enviadas": enviadas, "itens": len(grupos), "recusadas": recusadas}
