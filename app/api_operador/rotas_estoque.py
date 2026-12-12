"""
Estoque do operador (OP3). As mesmas funções de paginas/operador/config_estoque.py e config_estoque_extras.py:
listar (com ou sem vendidos), cadastrar e editar (com a versão vista: conflito = nada gravado), Desfazer a última
alteração, importar (planilha ou texto colado: prévia, confirmar, desfazer a última importação), fotos em massa,
e em cada item a ficha do ramo, o histórico de preço e "vendido na loja". Ver as fotos do depósito.

Os campos do formulário vêm do pacote do ramo (segmentos/<ramo>/cadastro.py, decisão D6): esta API não sabe
palavra de nenhum ramo. Vender de verdade continua só em "Registrar venda", na conversa do cliente.
"""
from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from app.entrada_estrita import EntradaEstrita

from app import deposito as _deposito
from app import estoque
from app import fotos as _fotos
from app import fotos_em_massa as _massa
from app import importar_estoque as _imp
from app.api_operador.comum import item_do_ramo, loja_do_endereco, para_tela, quando
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.config_assunto import DesfazerRecusado, NadaParaDesfazer
from app.estoque_conhecimento import (AJUDA_FOTOS, FONTE_DO_ESTOQUE, NOTA_ESTOQUE, desfazer_ultima,
                                      estoque_da_loja, o_que_desfazer, rotulo_status, ultima_alteracao)
from tools.utils import formatar_brl

router = APIRouter(tags=["Estoque"])
ASSUNTO = "Estoque"
CONFLITO = ("Outra pessoa mudou este item enquanto você editava. Nada foi gravado. Carregue os valores atuais, "
            "confira e salve de novo.")
NAO_ENCONTRADO = "Item não encontrado nesta loja."
TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Item(EntradaEstrita):
    valores: dict = {}
    status: str = "disponivel"
    fotos: str = ""


class ItemEditado(Item):
    versao: dict


class Ficha(EntradaEstrita):
    ficha: dict = {}


class Motivo(EntradaEstrita):
    motivo: str = ""


class Texto(EntradaEstrita):
    texto: str = ""


class LinhaParaConfirmar(EntradaEstrita):
    linha: int = 0
    valores: dict = {}


class Confirmar(EntradaEstrita):
    origem: str = "planilha"
    linhas: List[LinhaParaConfirmar] = []


class Nomes(EntradaEstrita):
    nomes: List[str] = []


# ------------------------------------------------------------ ajudas

def _cadastro(loja) -> dict:
    ramo = item_do_ramo(loja)
    return {**ramo, "situacoes": [{"valor": s, "rotulo": rotulo_status(s)} for s in estoque.OPCOES_STATUS],
            "ajuda_fotos": AJUDA_FOTOS}


def _item_na_lista(loja, c: dict) -> dict:
    fotos = _fotos.refs_do_carro(loja.id, ", ".join(c["fotos"]))
    return {"id": c["id"], "titulo": c["titulo"], "situacao": c["versao"]["status"],
            "rotulo_situacao": c["rotulo_status"], "preco_texto": c["preco_tela"], "vendido": c["vendido"],
            "fotos": len(fotos), "versao": para_tela(loja, c["versao"])}


def _lista(loja, vendidos: bool) -> dict:
    ultima = ultima_alteracao(loja.id, ASSUNTO)
    plano = o_que_desfazer(loja.id, ASSUNTO)
    feita = _imp.ultima(loja.id)
    return {
        "nota": NOTA_ESTOQUE, "fonte": FONTE_DO_ESTOQUE, "cadastro": _cadastro(loja),
        "itens": [_item_na_lista(loja, c) for c in estoque_da_loja(loja.id, incluir_vendidos=vendidos)],
        "ultima_alteracao": ultima,
        "desfazer": {"quem": plano["quem"], "quando": plano["quando"], "texto": plano["texto"]} if plano else None,
        "ultima_importacao": None if feita is None else {
            "quem": feita["quem"], "origem": feita["origem"], "quando": quando(loja, feita["criado_em"]),
            "resumo": feita["resumo"]},
    }


def _item_da_loja(loja, item_id: int) -> dict:
    achado = estoque.buscar_carro(item_id, loja.id)
    if achado is None:
        raise ErroApi("nao_encontrado", mensagem=NAO_ENCONTRADO)
    return achado


def _dados(loja, entrada: Item) -> dict:
    """Os valores do formulário -> argumentos de app/estoque. Campo do ramo obrigatório vazio: recusa
    (o mesmo "preencha" do Streamlit)."""
    ramo = item_do_ramo(loja)
    campos, faltam, dados = {}, [], {}
    for c in ramo["campos"]:
        valor = entrada.valores.get(c["campo"], ramo["vazio"].get(c["campo"]))
        if c["tipo"] in ("texto", "opcao"):
            valor = str(valor or "").strip()
            if c["obrigatorio"] and not valor:
                faltam.append(c["rotulo"])
                campos[c["campo"]] = "Preencha este campo."
        elif c["tipo"] == "inteiro":
            try:
                valor = int(valor)
            except (TypeError, ValueError):
                campos[c["campo"]] = "Use um número inteiro."
        elif c["tipo"] == "dinheiro":
            try:
                valor = float(valor)
            except (TypeError, ValueError):
                campos[c["campo"]] = "Use um valor em reais."
        dados[c["campo"]] = valor
    if campos:
        texto = f"Preencha {', '.join(faltam)}." if faltam else "Confira os campos marcados."
        raise ErroApi("recusado", campos=campos, mensagem=texto)
    return {**dados, "status": entrada.status, "fotos": (entrada.fotos or "").strip()}


def _detalhe(loja, item_id: int) -> dict:
    carro = _item_da_loja(loja, item_id)
    balcao = estoque.vendido_na_loja(carro)
    c = next(x for x in estoque_da_loja(loja.id, incluir_vendidos=True) if x["id"] == item_id)
    refs = _fotos.refs_do_carro(loja.id, ", ".join(c["fotos"]))
    return {
        **_item_na_lista(loja, c),
        "campos_da_ficha": estoque.campos_da_ficha(loja_id=loja.id),
        "ficha": para_tela(loja, estoque.ler_ficha(carro, loja_id=loja.id)),
        "historico_de_preco": [{"quando": quando(loja, h["quando"]), "quem": h["quem"],
                                "antes": None if h["antes"] is None else formatar_brl(h["antes"]),
                                "depois": formatar_brl(h["depois"])}
                               for h in estoque.historico_de_preco(item_id, loja_id=loja.id)],
        "vendido_na_loja": None if balcao is None else {
            "motivo": balcao["motivo"], "quem": balcao["quem"], "quando": quando(loja, balcao["quando"])},
        "fotos_do_deposito": [n for n in (_fotos.nome_da_ref(r) for r in refs) if n],
    }


# ------------------------------------------------------------ lista, cadastro, edição e desfazer

@router.get("/lojas/{loja_id}/estoque")
def listar(loja_id: int, vendidos: bool = False, sessao: dict = Depends(operador_logado)):
    return _lista(loja_do_endereco(loja_id), vendidos)


@router.post("/lojas/{loja_id}/estoque", status_code=201)
def cadastrar(loja_id: int, entrada: Item, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    dados = _dados(loja, entrada)
    with ator(sessao):
        try:
            novo = estoque.adicionar_carro(loja_id=loja.id, **dados)
        except (estoque.StatusInvalido, estoque.FotosInvalidas) as erro:
            raise recusado(erro) from None
    return {**_detalhe(loja, int(novo)), "mensagem": "Item cadastrado."}


@router.get("/lojas/{loja_id}/estoque/{item_id}")
def ver_item(loja_id: int, item_id: int, sessao: dict = Depends(operador_logado)):
    return _detalhe(loja_do_endereco(loja_id), item_id)


@router.put("/lojas/{loja_id}/estoque/{item_id}")
def editar(loja_id: int, item_id: int, entrada: ItemEditado, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _item_da_loja(loja, item_id)
    dados = _dados(loja, entrada)
    with ator(sessao):
        try:
            resultado = estoque.atualizar_carro(item_id, loja_id=loja.id, esperado=entrada.versao, **dados)
        except estoque.CarroMudou:
            raise ErroApi("conflito", mensagem=CONFLITO) from None
        except (estoque.StatusInvalido, estoque.FotosInvalidas) as erro:
            raise recusado(erro) from None
    if isinstance(resultado, str) and "não encontrado" in resultado:
        raise ErroApi("nao_encontrado", mensagem=NAO_ENCONTRADO)
    return {**_detalhe(loja, item_id), "mensagem": "Alterações salvas."}


@router.post("/lojas/{loja_id}/estoque/desfazer")
def desfazer(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            texto = desfazer_ultima(loja.id, ASSUNTO)
        except (NadaParaDesfazer, DesfazerRecusado) as erro:
            raise recusado(erro) from None
    return {**_lista(loja, False), "mensagem": texto}


# ------------------------------------------------------------ ficha, balcão e fotos

@router.put("/lojas/{loja_id}/estoque/{item_id}/ficha")
def salvar_ficha(loja_id: int, item_id: int, entrada: Ficha, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    carro = _item_da_loja(loja, item_id)
    if carro["status"] == estoque.VENDIDO:
        raise ErroApi("recusado", mensagem="Item vendido: a ficha não muda mais.")
    with ator(sessao):
        try:
            estoque.salvar_ficha(item_id, entrada.ficha, loja_id=loja.id)
        except estoque.FichaInvalida as erro:
            raise ErroApi("recusado", campos=dict(erro.campos),
                          mensagem=" ".join(f"{c}: {m}" for c, m in erro.campos.items())) from None
    return {**_detalhe(loja, item_id), "mensagem": "Ficha salva."}


@router.post("/lojas/{loja_id}/estoque/{item_id}/vendido-na-loja")
def vendido_na_loja(loja_id: int, item_id: int, entrada: Motivo, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _item_da_loja(loja, item_id)
    with ator(sessao):
        try:
            estoque.vender_no_balcao(item_id, entrada.motivo, loja_id=loja.id)
        except (estoque.StatusInvalido, estoque.CarroNaoEncontrado) as erro:
            raise recusado(erro) from None
    return {**_detalhe(loja, item_id),
            "mensagem": "Marcado como vendido na loja: o assistente não oferece mais este item."}


@router.get("/lojas/{loja_id}/estoque/{item_id}/fotos/{nome}", response_class=Response,
            responses={200: {"content": {"image/jpeg": {}}, "description": "A foto."}})
def foto(loja_id: int, item_id: int, nome: str, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    _item_da_loja(loja, item_id)
    if not _fotos.NOME.match(str(nome or "")):
        raise ErroApi("nao_encontrado", mensagem="Foto não encontrada.")
    try:
        dados = _fotos.ler(loja.id, _fotos.ref_de(loja.id, nome))
    except (_deposito.FotoNaoEncontrada, _deposito.FalhaNoDeposito, _deposito.DepositoMalConfigurado):
        raise ErroApi("nao_encontrado", mensagem="Foto não encontrada.") from None
    return Response(dados, media_type=_deposito.TIPO, headers={"Cache-Control": "private, max-age=86400"})


@router.post("/lojas/{loja_id}/estoque/fotos-em-massa/previa")
def previa_das_fotos(loja_id: int, entrada: Nomes, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    try:
        feita = _massa.previa(loja.id, entrada.nomes)
    except ValueError as erro:
        raise recusado(erro) from None
    return {"arquivos": [{"arquivo": a["arquivo"], "item_id": a["item_id"], "item": a["item"],
                          "mensagem": a["mensagem"]} for a in feita["arquivos"]],
            "itens": feita["itens"]}


@router.post("/lojas/{loja_id}/estoque/fotos-em-massa", status_code=201)
def enviar_fotos(loja_id: int, arquivos: List[UploadFile] = File(...), destinos: List[int] = Form(...),
                 envio: str = Form(""), sessao: dict = Depends(exigir_csrf)):
    """destinos[i] = o item do arquivos[i] (0 = não enviar), na MESMA ordem do envio."""
    loja = loja_do_endereco(loja_id)
    if len(arquivos) > _massa.MAX_ARQUIVOS:
        raise ErroApi("recusado", mensagem=_massa.MSG_DEMAIS)
    lidos = [(a.filename or "foto", a.file.read()) for a in arquivos]
    with ator(sessao):
        try:
            feito = _massa.confirmar(loja.id, lidos, destinos, envio=envio or None)
        except ValueError as erro:
            raise recusado(erro) from None
    # Correções 1 (B1): a mensagem conta o ENVIO inteiro (todos os lotes até aqui)
    texto = _massa.texto_do_envio(feito["envio_enviadas"], feito["envio_itens"])
    if feito["recusadas"]:
        texto += " Não entraram: " + "; ".join(f"{n} ({m})" for n, m in feito["recusadas"])
    return {"enviadas": feito["enviadas"], "itens": feito["itens"], "envio": feito["envio"],
            "recusadas": [{"arquivo": n, "mensagem": m} for n, m in feito["recusadas"]], "mensagem": texto}


# ------------------------------------------------------------ importar

def _previa(loja, feita: dict, ignoradas: list | None = None) -> dict:
    return {
        "linhas": [{"linha": l["linha"], "situacao": l["situacao"], "nome": l["nome"] or "",
                    "valores": para_tela(loja, l["valores"]), "marcados": list(l["marcados"]),
                    "erros": dict(l["erros"]), "motivo": l.get("motivo"),
                    "mudancas": para_tela(loja, l["mudancas"])} for l in feita["linhas"]],
        "resumo": feita["resumo"], "colunas": feita["colunas"], "colunas_ignoradas": list(ignoradas or []),
    }


@router.get("/lojas/{loja_id}/estoque/importacao/modelo", response_class=Response,
            responses={200: {"content": {"text/csv": {}, TIPO_XLSX: {}}, "description": "A planilha modelo."}})
def modelo(loja_id: int, formato: str = Query("csv", pattern="^(csv|xlsx)$"), sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    if formato == "xlsx":
        return Response(_imp.modelo_xlsx(loja.id), media_type=TIPO_XLSX,
                        headers={"Content-Disposition": 'attachment; filename="modelo_estoque.xlsx"'})
    return Response(_imp.modelo_csv(loja.id), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="modelo_estoque.csv"'})


@router.post("/lojas/{loja_id}/estoque/importacao/previa")
def previa_da_planilha(loja_id: int, arquivo: UploadFile = File(...), sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    try:
        linhas, ignoradas = _imp.ler_arquivo(loja.id, arquivo.filename or "", arquivo.file.read(_imp.MAX_BYTES + 1))
        return _previa(loja, _imp.previa(loja.id, linhas), ignoradas)
    except _imp.ImportacaoInvalida as erro:
        raise recusado(erro) from None


@router.post("/lojas/{loja_id}/estoque/importacao/previa-texto")
def previa_do_texto(loja_id: int, entrada: Texto, sessao: dict = Depends(exigir_csrf)):
    """O texto colado vira a MESMA prévia (a leitura é feita pela IA; ela nunca grava)."""
    loja = loja_do_endereco(loja_id)
    try:
        return _previa(loja, _imp.ler_texto(loja.id, entrada.texto))
    except _imp.ImportacaoInvalida as erro:
        raise recusado(erro) from None


@router.post("/lojas/{loja_id}/estoque/importacao/confirmar")
def confirmar_importacao(loja_id: int, entrada: Confirmar, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    if entrada.origem not in ("planilha", "texto"):
        raise ErroApi("invalido", campos={"origem": "Use planilha ou texto."})
    if not entrada.linhas or len(entrada.linhas) > _imp.MAX_LINHAS:
        raise ErroApi("invalido", campos={"linhas": f"Mande de 1 a {_imp.MAX_LINHAS} linhas."})
    with ator(sessao):
        try:
            linhas = _imp.linhas_dos_valores(loja.id, [l.model_dump() for l in entrada.linhas])
            feita = _imp.confirmar(loja.id, linhas, quem=sessao["nome"], origem=entrada.origem)
        except (_imp.ImportacaoInvalida, estoque.FotosInvalidas, estoque.StatusInvalido) as erro:
            raise recusado(erro) from None
    g = feita["resumo"]
    return {**_lista(loja, False),
            "mensagem": f"Importação gravada: {g['novos']} novos, {g['alterados']} alterados, "
                        f"{g['ignorados']} ignorados."}


@router.post("/lojas/{loja_id}/estoque/importacao/desfazer")
def desfazer_importacao(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            totais = _imp.desfazer_ultima(loja.id, quem=sessao["nome"])
        except _imp.ImportacaoInvalida as erro:
            raise recusado(erro) from None
    return {**_lista(loja, False),
            "mensagem": "Importação desfeita: " + ", ".join(f"{v} {k}" for k, v in totais.items()) + "."}
