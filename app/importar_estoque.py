"""
Importar o estoque de uma vez (ES1, Maratona 8): planilha (CSV ou XLSX) ou texto colado lido pela IA.

Para o operador (Configuração > Estoque) e para o dono da loja (painel do cliente, aba Estoque).
O assistente continua lendo SÓ a tabela do estoque: a importação só grava nela (pelas funções de
app/estoque.py, com o Registro), nada muda no atendimento.

Caminho (sempre o mesmo, planilha ou texto):
  1. ler    -> linhas (coluna padrão -> texto). Planilha: ler_arquivo. Texto: ler_texto (IA).
  2. prévia -> cada linha vira NOVO / ALTERADO (com antes e depois) / IGUAL / INCOMPLETO (campo
               obrigatório vazio, marcado) / ERRO (linha e motivo). NADA é gravado.
  3. confirmar -> grava só NOVOS e ALTERADOS (refaz a prévia com o que a pessoa mandou: a tela pode
               completar um campo marcado). Fica registrado quem importou e o que fazer para desfazer.
  4. desfazer a última importação da loja: os itens criados saem (ou ficam indisponíveis, se alguém
               já os usa) e os alterados voltam ao que eram.
A IA NUNCA grava sozinha: o texto vira a MESMA prévia. O que ela não achou fica vazio e marcado; a
guarda do ramo tira número que não está no texto (nunca inventa).

O que é do ramo (colunas, como ler cada valor, como achar o mesmo item no estoque, a guarda da IA)
mora no pacote do ramo: segmentos/<ramo>/importacao.py (app.segmentos.gancho).
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from xml.etree import ElementTree

from app.chaves import exigir_loja
from app.segmentos import gancho, ramo_da_loja_id
from banco import conectar

MAX_BYTES = 2 * 1024 * 1024
MAX_LINHAS = 500
MAX_TEXTO = 20_000
# SE5 (item 2): o limite de 2 MB vale para o arquivo enviado, que é um zip. Sem limite DEPOIS de descompactar,
# um .xlsx pequeno podia virar centenas de MB na memória (bomba de zip); uma célula na coluna XFD criava 16 mil
# colunas por linha; e um texto compartilhado inexistente derrubava a leitura (erro 500).
MAX_DESCOMPACTADO = 20 * 1024 * 1024
MAX_COLUNAS = 60
NOVO, ALTERADO, IGUAL, INCOMPLETO, ERRO = "novo", "alterado", "igual", "incompleto", "erro"
SEM_RAMO = "Este ramo ainda não tem importação de estoque."


class ImportacaoInvalida(ValueError):
    """Arquivo ou texto que não dá para ler (o texto vem pronto para a tela)."""


def _ramo(loja_id: int):
    """O módulo de importação do ramo da loja (ou ImportacaoInvalida)."""
    ramo = ramo_da_loja_id(loja_id)
    colunas = gancho(ramo, "importacao", "COLUNAS")
    if colunas is None:
        raise ImportacaoInvalida(SEM_RAMO)
    from app.segmentos import modulo_do_segmento
    return modulo_do_segmento(ramo, "importacao")


# ------------------------------------------------------------ 1. ler a planilha

def ler_arquivo(loja_id: int, nome: str, dados: bytes) -> tuple[list[dict], list[str]]:
    """(linhas, colunas que não são da planilha padrão). Cada linha: coluna padrão -> texto, mais
    '_linha' (o número da linha no arquivo, contando o cabeçalho como 1)."""
    ramo = _ramo(exigir_loja(loja_id))
    if len(dados) > MAX_BYTES:
        raise ImportacaoInvalida("Arquivo grande demais (no máximo 2 MB).")
    nome = (nome or "").lower()
    if nome.endswith(".xlsx") or dados[:2] == b"PK":
        tabela = _ler_xlsx(dados)
    elif nome.endswith((".csv", ".txt")) or not nome:
        tabela = _ler_csv(dados)
    else:
        raise ImportacaoInvalida("Envie a planilha em CSV ou XLSX (baixe o modelo).")
    tabela = [l for l in tabela if any(str(c or "").strip() for c in l)]
    if not tabela:
        raise ImportacaoInvalida("A planilha está vazia.")
    cabecalho, corpo = tabela[0], tabela[1:]
    mapa, ignoradas = {}, []
    for i, titulo in enumerate(cabecalho):
        coluna = ramo.coluna_padrao(str(titulo or ""))
        if coluna and coluna not in mapa.values():
            mapa[i] = coluna
        elif str(titulo or "").strip():
            ignoradas.append(str(titulo).strip()[:40])
    if not mapa:
        raise ImportacaoInvalida("Não achei as colunas da planilha padrão na primeira linha (baixe o modelo).")
    if len(corpo) > MAX_LINHAS:
        raise ImportacaoInvalida(f"No máximo {MAX_LINHAS} linhas por importação.")
    linhas = []
    for n, valores in enumerate(corpo, start=2):
        linha = {coluna: str(valores[i]).strip() if i < len(valores) and valores[i] is not None else ""
                 for i, coluna in mapa.items()}
        if any(linha.values()):
            linha["_linha"] = n
            linhas.append(linha)
    return linhas, ignoradas


def _ler_csv(dados: bytes) -> list[list[str]]:
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            texto = dados.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportacaoInvalida("Não consegui ler o arquivo (salve como CSV UTF-8).")
    primeira = texto.splitlines()[0] if texto.splitlines() else ""
    separador = ";" if primeira.count(";") > primeira.count(",") else ","
    return [linha for linha in csv.reader(io.StringIO(texto), delimiter=separador)]


_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _coluna_da_celula(ref: str) -> int:
    achado = re.match(r"[A-Z]+", ref or "A")
    if achado is None:                                  # Correções 1 (B8): referência quebrada era erro 500
        raise ImportacaoInvalida("Não consegui abrir a planilha XLSX (salve de novo ou use CSV).")
    letras = achado.group(0)
    n = 0
    for letra in letras:
        n = n * 26 + (ord(letra) - 64)
    return n - 1


def _ler_do_pacote(pacote, nome: str, max_linhas: int) -> bytes:
    """Lê um arquivo de dentro do zip parando no limite (o tamanho anotado no zip pode mentir)."""
    grande = f"Planilha grande demais depois de aberta (use até {max_linhas} linhas)."
    if pacote.getinfo(nome).file_size > MAX_DESCOMPACTADO:
        raise ImportacaoInvalida(grande)
    with pacote.open(nome) as arquivo:
        conteudo = arquivo.read(MAX_DESCOMPACTADO + 1)
    if len(conteudo) > MAX_DESCOMPACTADO:
        raise ImportacaoInvalida(grande)
    return conteudo


def ler_xlsx(dados: bytes, max_linhas: int) -> list[list[str]]:
    """O leitor protegido de XLSX (limites do SE5), usado pelo estoque e pela base de clientes (Correções 1, B8)."""
    return _ler_xlsx(dados, max_linhas)


def _ler_xlsx(dados: bytes, max_linhas: int = MAX_LINHAS) -> list[list[str]]:
    """XLSX simples (a primeira aba), sem pacote extra: o arquivo é um zip com XML."""
    try:
        with zipfile.ZipFile(io.BytesIO(dados)) as pacote:
            nomes = pacote.namelist()
            compartilhados = []
            if "xl/sharedStrings.xml" in nomes:
                raiz = ElementTree.fromstring(_ler_do_pacote(pacote, "xl/sharedStrings.xml", max_linhas))
                for si in raiz.iter(f"{_NS}si"):
                    compartilhados.append("".join(t.text or "" for t in si.iter(f"{_NS}t")))
            abas = sorted(n for n in nomes if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
            if not abas:
                raise ImportacaoInvalida("A planilha não tem nenhuma aba.")
            raiz = ElementTree.fromstring(_ler_do_pacote(pacote, "xl/worksheets/sheet1.xml"
                                                         if "xl/worksheets/sheet1.xml" in abas else abas[0],
                                                         max_linhas))
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError):
        raise ImportacaoInvalida("Não consegui abrir a planilha XLSX (salve de novo ou use CSV).") from None
    tabela = []
    for linha in raiz.iter(f"{_NS}row"):
        celulas = {}
        for c in linha.iter(f"{_NS}c"):
            tipo, valor = c.get("t"), c.find(f"{_NS}v")
            if tipo == "s" and valor is not None:
                try:
                    texto = compartilhados[int(valor.text or "")]
                except (ValueError, IndexError):
                    raise ImportacaoInvalida("Não consegui abrir a planilha XLSX (salve de novo ou use CSV).")                         from None
            elif tipo == "inlineStr":
                texto = "".join(t.text or "" for t in c.iter(f"{_NS}t"))
            else:
                texto = valor.text if valor is not None and valor.text else ""
                if re.fullmatch(r"-?\d+\.0+", texto):
                    texto = texto.split(".")[0]
            coluna = _coluna_da_celula(c.get("r"))
            if coluna >= MAX_COLUNAS:
                raise ImportacaoInvalida("A planilha tem colunas demais (use só as colunas do modelo).")
            celulas[coluna] = texto
        if celulas:
            if len(tabela) > max_linhas:                 # cabeçalho + max_linhas: o resto nem é montado
                raise ImportacaoInvalida(f"No máximo {max_linhas} linhas por importação.")
            tabela.append([celulas.get(i, "") for i in range(max(celulas) + 1)])
    return tabela


# ------------------------------------------------------------ o modelo para baixar

def modelo_csv(loja_id: int) -> bytes:
    ramo = _ramo(exigir_loja(loja_id))
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";")
    escritor.writerow([c for c, _, _ in ramo.COLUNAS])
    for exemplo in ramo.EXEMPLOS:
        escritor.writerow([exemplo.get(c, "") for c, _, _ in ramo.COLUNAS])
    return ("﻿" + saida.getvalue()).encode("utf-8")


def modelo_xlsx(loja_id: int) -> bytes:
    """O mesmo modelo em XLSX (abre no Excel e no Google Planilhas)."""
    ramo = _ramo(exigir_loja(loja_id))
    linhas = [[c for c, _, _ in ramo.COLUNAS]] + [[e.get(c, "") for c, _, _ in ramo.COLUNAS]
                                                 for e in ramo.EXEMPLOS]

    def celula(i, j, texto):
        ref = f"{chr(65 + j)}{i + 1}"
        texto = (str(texto).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        return f'<c r="{ref}" t="inlineStr"><is><t>{texto}</t></is></c>'
    corpo = "".join(f'<row r="{i + 1}">' + "".join(celula(i, j, v) for j, v in enumerate(l)) + "</row>"
                    for i, l in enumerate(linhas))
    arquivos = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/'
            'content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override '
            'PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType='
            '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
            'officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/'
            'spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships"><sheets><sheet name="Estoque" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
            'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
            'officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'),
        "xl/worksheets/sheet1.xml": (
            '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/'
            f'spreadsheetml/2006/main"><sheetData>{corpo}</sheetData></worksheet>'),
    }
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome, conteudo in arquivos.items():
            pacote.writestr(nome, conteudo)
    return saida.getvalue()


# ------------------------------------------------------------ 2. a prévia

def previa(loja_id: int, linhas: list[dict], *, marcados: dict | None = None) -> dict:
    """A prévia, sem gravar nada. 'marcados': n da linha -> campos que a IA não achou ou que a guarda
    esvaziou (aparecem marcados mesmo quando não são obrigatórios)."""
    loja_id = exigir_loja(loja_id)
    ramo = _ramo(loja_id)
    saida, vistos = [], {}
    for posicao, bruta in enumerate(linhas, start=1):
        n = int(bruta.get("_linha") or posicao)
        valores, faltando, erros = ramo.ler_linha(bruta)
        item = {"linha": n, "valores": valores, "faltando": faltando,
                "marcados": sorted(set(faltando) | set((marcados or {}).get(n, []))),
                "erros": dict(erros), "mudancas": {}, "item_id": None, "nome": ramo.nome_do_item(valores)}
        chave = valores.get("codigo_loja")
        if chave and str(chave).lower() in vistos:
            item["erros"]["codigo_loja"] = f"Código repetido (já está na linha {vistos[str(chave).lower()]})."
        elif chave:
            vistos[str(chave).lower()] = n
        atual = None if item["erros"] else ramo.achar_no_estoque(loja_id, valores)
        if atual is not None:
            item["item_id"] = atual["id"]
            if atual.get("status") == "vendido":
                item["erros"]["_"] = "Este já foi vendido: a importação não mexe nele."
        if item["erros"]:
            item["situacao"] = ERRO
            item["motivo"] = " ".join(item["erros"].values())
        elif atual is not None:
            item["faltando"] = []                     # na alteração, o vazio fica como está
            item["marcados"] = sorted(set((marcados or {}).get(n, [])))
            item["mudancas"] = ramo.diferencas(atual, valores)
            item["situacao"] = ALTERADO if item["mudancas"] else IGUAL
        else:
            item["situacao"] = INCOMPLETO if faltando else NOVO
            if faltando:
                item["motivo"] = "Falta preencher: " + ", ".join(ramo.ROTULOS[c] for c in faltando) + "."
        saida.append(item)
    resumo = {s: sum(1 for i in saida if i["situacao"] == s) for s in (NOVO, ALTERADO, IGUAL, INCOMPLETO, ERRO)}
    return {"linhas": saida, "resumo": resumo,
            "colunas": [{"coluna": c, "campo": campo, "rotulo": r, "obrigatorio": campo in ramo.OBRIGATORIOS}
                        for c, campo, r in ramo.COLUNAS]}


def linhas_dos_valores(loja_id: int, itens: list[dict]) -> list[dict]:
    """O que a tela devolve na confirmação (campo -> valor, já completado pela pessoa) vira linha da
    planilha de novo (a prévia é refeita: nada que a tela mande escapa da validação)."""
    ramo = _ramo(exigir_loja(loja_id))
    linhas = []
    for posicao, item in enumerate(itens, start=1):
        valores = item.get("valores") if isinstance(item.get("valores"), dict) else item
        linha = {coluna: "" if valores.get(campo) is None else str(valores.get(campo))
                 for coluna, campo, _ in ramo.COLUNAS}
        linha["_linha"] = int(item.get("linha") or posicao)
        linhas.append(linha)
    return linhas


# ------------------------------------------------------------ 3. confirmar (grava)

def confirmar(loja_id: int, linhas: list[dict], *, quem: str, origem: str) -> dict:
    """Grava os NOVOS e os ALTERADOS (a prévia é refeita aqui). Exige o ator (Registro).
    Devolve {"importacao_id", "resumo", "linhas"}."""
    from app import estoque
    from app.registro import conferir_ator, registrar
    loja_id = exigir_loja(loja_id)
    conferir_ator(loja_id)
    ramo = _ramo(loja_id)
    feita = previa(loja_id, linhas)
    criados, alterados, gravadas = [], [], []
    for item in feita["linhas"]:
        if item["situacao"] == NOVO:
            base, extras = ramo.valores_para_gravar(item["valores"])
            novo_id = estoque.adicionar_carro(**base, status="disponivel", fotos="", loja_id=loja_id)
            _gravar_extras(loja_id, novo_id, extras)
            criados.append(novo_id)
            gravadas.append({**item, "item_id": novo_id})
        elif item["situacao"] == ALTERADO:
            atual = estoque.buscar_carro(item["item_id"], loja_id)
            base, extras = ramo.valores_para_gravar(item["valores"], atual)
            antes = {c: atual.get(c) for c in (*base, *extras)}
            estoque.atualizar_carro(item["item_id"], **base, status=atual["status"],
                                    fotos=atual.get("fotos") or "", loja_id=loja_id)
            _gravar_extras(loja_id, item["item_id"], extras)
            alterados.append({"id": item["item_id"], "antes": _para_json(antes)})
            gravadas.append(item)
    resumo = {"novos": len(criados), "alterados": len(alterados),
              "ignorados": len(feita["linhas"]) - len(gravadas)}
    conexao = conectar()
    try:
        importacao_id = conexao.execute(
            "INSERT INTO importacoes_estoque (loja_id, quem, origem, resumo, desfazer) VALUES (?, ?, ?, ?, ?) "
            "RETURNING id", (loja_id, str(quem or "")[:80], origem, json.dumps(resumo),
                             json.dumps({"criados": criados, "alterados": alterados}))).fetchone()["id"]
        registrar("importar_estoque", loja_id, None, {**resumo, "origem": origem}, conexao=conexao,
                  alvo=f"importacao:{importacao_id}")
        conexao.commit()
    finally:
        conexao.close()
    return {"importacao_id": importacao_id, "resumo": resumo, "linhas": gravadas}


def _gravar_extras(loja_id: int, item_id: int, extras: dict) -> None:
    if not extras:
        return
    permitidos = {k: v for k, v in extras.items() if re.fullmatch(r"[a-z_]{1,40}", k)}
    conexao = conectar()
    try:
        conexao.execute(f"UPDATE estoque SET {', '.join(f'{k} = ?' for k in permitidos)} "
                        "WHERE id = ? AND loja_id = ?", (*permitidos.values(), item_id, loja_id))
        conexao.commit()
    finally:
        conexao.close()


def _para_json(d: dict) -> dict:
    return {k: (float(v) if hasattr(v, "as_integer_ratio") and not isinstance(v, (int, bool)) else v)
            for k, v in d.items()}


# ------------------------------------------------------------ 4. desfazer a última

def ultima(loja_id: int) -> dict | None:
    """A última importação da loja que ainda dá para desfazer (para a tela mostrar o botão)."""
    loja_id = exigir_loja(loja_id)
    conexao = conectar(somente_leitura=True)
    try:
        linha = conexao.execute(
            "SELECT id, quem, origem, criado_em, resumo FROM importacoes_estoque WHERE loja_id = ? "
            "AND desfeita_em IS NULL ORDER BY id DESC LIMIT 1", (loja_id,)).fetchone()
    finally:
        conexao.close()
    if linha is None:
        return None
    return {**dict(linha), "resumo": json.loads(linha["resumo"] or "{}")}


def _usado(conexao, loja_id: int, item_id: int) -> bool:
    """Algum registro da loja aponta para este item (interesse, venda, troca...)?"""
    tabelas = [l["table_name"] for l in conexao.execute(
        "SELECT table_name FROM information_schema.columns WHERE table_schema = current_schema() "
        "AND column_name = 'veiculo_id' AND table_name <> 'precos_estoque'").fetchall()]   # o histórico não conta
    return any(conexao.execute(f"SELECT 1 FROM {t} WHERE loja_id = ? AND veiculo_id = ? LIMIT 1",
                               (loja_id, item_id)).fetchone() for t in tabelas)


def desfazer_ultima(loja_id: int, *, quem: str) -> dict:
    """Desfaz a última importação da loja. Criados: saem (ou ficam indisponíveis, se já são usados).
    Alterados: voltam ao que eram (vendido no meio tempo: fica como está)."""
    from app import estoque
    from app.registro import conferir_ator, registrar
    loja_id = exigir_loja(loja_id)
    conferir_ator(loja_id)
    feita = ultima(loja_id)
    if feita is None:
        raise ImportacaoInvalida("Não há importação para desfazer.")
    conexao = conectar()
    try:
        desfazer = json.loads(conexao.execute("SELECT desfazer FROM importacoes_estoque WHERE id = ? AND loja_id = ?",
                                              (feita["id"], loja_id)).fetchone()["desfazer"])
    finally:
        conexao.close()
    totais = {"apagados": 0, "indisponiveis": 0, "voltaram": 0, "mantidos": 0}
    for item_id in desfazer.get("criados", []):
        atual = estoque.buscar_carro(item_id, loja_id)
        if atual is None:
            continue
        conexao = conectar()
        try:
            if atual["status"] == "vendido" or _usado(conexao, loja_id, item_id):
                conexao.close()
                if atual["status"] != "vendido":
                    estoque.marcar_status(item_id, "indisponivel", loja_id)
                    totais["indisponiveis"] += 1
                else:
                    totais["mantidos"] += 1
                continue
            conexao.execute("DELETE FROM estoque WHERE id = ? AND loja_id = ?", (item_id, loja_id))
            registrar("apagar_carro", loja_id, {"carro": item_id}, None, conexao=conexao, alvo=f"carro:{item_id}")
            conexao.commit()
            totais["apagados"] += 1
        finally:
            try:
                conexao.close()
            except Exception:
                pass
    for alterado in desfazer.get("alterados", []):
        atual = estoque.buscar_carro(alterado["id"], loja_id)
        if atual is None or atual["status"] == "vendido":
            totais["mantidos"] += 1
            continue
        antes = alterado["antes"]
        cadastro = {c: antes.get(c, atual[c]) for c in estoque.CAMPOS_DO_CARRO if c not in ("status", "fotos")}
        estoque.atualizar_carro(alterado["id"], **cadastro, status=atual["status"],
                                fotos=atual.get("fotos") or "", loja_id=loja_id)
        _gravar_extras(loja_id, alterado["id"], {k: v for k, v in antes.items() if k not in estoque.CAMPOS_DO_CARRO})
        totais["voltaram"] += 1
    conexao = conectar()
    try:
        conexao.execute("UPDATE importacoes_estoque SET desfeita_em = agora_texto(), desfeita_por = ? "
                        "WHERE id = ? AND loja_id = ?", (str(quem or "")[:80], feita["id"], loja_id))
        registrar("desfazer_importacao", loja_id, None, totais, conexao=conexao, alvo=f"importacao:{feita['id']}")
        conexao.commit()
    finally:
        conexao.close()
    return totais


# ------------------------------------------------------------ texto colado: a IA monta a MESMA prévia

def ler_texto(loja_id: int, texto: str, *, chamar=None) -> dict:
    """A IA lê o texto colado e devolve a MESMA prévia da planilha (NUNCA grava). O que ela não achou
    fica vazio e marcado; número que não está no texto é tirado pela guarda do ramo."""
    loja_id = exigir_loja(loja_id)
    ramo = _ramo(loja_id)
    texto = str(texto or "").strip()
    if not texto:
        raise ImportacaoInvalida("Cole o texto com os itens.")
    if len(texto) > MAX_TEXTO:
        raise ImportacaoInvalida(f"Texto grande demais (no máximo {MAX_TEXTO} caracteres).")
    bruto = (chamar or _chamar_ia)(loja_id, ramo.PROMPT_TEXTO + texto)
    try:
        dados = json.loads(bruto) if isinstance(bruto, str) else bruto
        itens = dados.get("carros") if isinstance(dados, dict) else dados
        if not isinstance(itens, list):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ImportacaoInvalida("A leitura do texto falhou. Tente de novo ou use a planilha.") from None
    linhas, marcados = [], {}
    for n, item in enumerate(itens[:MAX_LINHAS], start=1):
        if not isinstance(item, dict):
            continue
        conferida, tirados = ramo.conferir_da_ia(texto, item)
        conferida["_linha"] = n
        linhas.append(conferida)
        campos = {c: campo for c, campo, _ in ramo.COLUNAS}
        marcados[n] = [campos[c] for c in tirados]
    if not linhas:
        raise ImportacaoInvalida("Não encontrei nenhum item no texto.")
    return previa(loja_id, linhas, marcados=marcados)


def _chamar_ia(loja_id: int, prompt: str) -> str:
    """Uma chamada ao modelo leve, pedindo JSON. O custo vai para a loja (uso_custos)."""
    from google import genai

    from app.api.receber_audio import uso_da_resposta
    from app.config import GOOGLE_API_KEY, MODELO_LLM
    from app.custos import registrar_uso
    cliente = genai.Client(api_key=GOOGLE_API_KEY)
    try:
        resposta = cliente.models.generate_content(
            model=MODELO_LLM, contents=[prompt],
            config=genai.types.GenerateContentConfig(response_mime_type="application/json", temperature=0))
    except Exception as erro:
        print(f"[Importação] Erro na IA: {type(erro).__name__}")
        raise ImportacaoInvalida("A leitura do texto falhou. Tente de novo ou use a planilha.") from None
    registrar_uso(loja_id, None, "interno", uso_da_resposta(resposta), tipo="importacao",
                  ferramentas=["importar_estoque"])
    return resposta.text or ""
