"""
Rotas do C2d, parte 2: Estoque (GET, POST, PUT).

- Só dono e gerente, e só com o módulo estoque ligado (D2).
- "vendido" nunca entra por aqui (P2): só por Registrar venda, na conversa.
- Carro vendido não se edita pela API (422).
- PUT com "esperado": se o carro mudou desde que a tela abriu, 409 e nada muda.
- Quem age vem da sessão (ator 'cliente', origem 'api'): cadastrar_carro e
  alterar_carro vão para o Registro na mesma transação (S4c).
- Fotos iguais (mesmos links, na mesma ordem) não viram alteração no Registro.
"""
from __future__ import annotations

from datetime import date
from typing import List, Optional

from fastapi import APIRouter, Depends, File, UploadFile
from app.entrada_estrita import EntradaEstrita

from app import estoque
from app.api_painel.carros import (TAMANHO_PADRAO, fotos_para_o_painel, interessados, montar_carro,
                                   montar_estoque, valores_da_api)
from app.api_painel.erros import ErroApi
from app.api_painel.modulos import ESTOQUE, escrita, leitura
from app.ator import como
from app import fotos as _fotos
from app.estoque import FotosInvalidas

MAX_TEXTO = 60
ANO_MINIMO = 1950
MAX_KM = 2_000_000
MAX_PRECO = 10_000_000
USE_VENDA = "Para marcar como vendido, use Registrar venda na conversa do cliente."
CARRO_NAO_ENCONTRADO = "Não encontramos esse carro."
CARRO_MUDOU = "Outra pessoa mudou este carro enquanto você editava. Recarregue e tente de novo."

router = APIRouter(tags=["Estoque"])


class CarroEntrada(EntradaEstrita):
    marca: str = ""
    modelo: str = ""
    ano: int = 0
    km: int = 0
    cor: str = ""
    cambio: str = ""
    preco: float = 0
    status: str = "disponivel"
    fotos: List[str] = []


class CarroEdicao(EntradaEstrita):
    dados: CarroEntrada
    esperado: Optional[dict] = None


def _como(sessao: dict):
    return como(sessao["nome"], "cliente", "api", sessao["loja_id"])


def _texto(valor) -> str:
    return " ".join(str(valor or "").split())


def validar(entrada: CarroEntrada, loja_id: int) -> dict:
    if entrada.status == estoque.VENDIDO:
        raise ErroApi("invalido", {"status": "Use Registrar venda."}, USE_VENDA)
    campos = {}
    textos = {c: _texto(getattr(entrada, c)) for c in ("marca", "modelo", "cor")}
    for campo, valor in textos.items():
        if not valor:
            campos[campo] = "Preencha este campo."
        elif len(valor) > MAX_TEXTO:
            campos[campo] = f"No máximo {MAX_TEXTO} caracteres."
    ano_maximo = date.today().year + 1
    if not ANO_MINIMO <= entrada.ano <= ano_maximo:
        campos["ano"] = f"Entre {ANO_MINIMO} e {ano_maximo}."
    if not 0 <= entrada.km <= MAX_KM:
        campos["km"] = "Quilometragem inválida."
    if entrada.cambio not in estoque.OPCOES_CAMBIO:
        campos["cambio"] = "Escolha " + " ou ".join(estoque.OPCOES_CAMBIO) + "."
    if not 0 < entrada.preco <= MAX_PRECO:
        campos["preco"] = "Informe o preço."
    if entrada.status not in estoque.OPCOES_STATUS:
        campos["status"] = "Escolha Disponível, Reservado ou Indisponível."
    fotos = [_texto(u) for u in entrada.fotos if _texto(u)]
    if len(fotos) > _fotos.MAX_FOTOS_POR_CARRO:
        campos["fotos"] = _fotos.MSG_DEMAIS
    if any("," in u for u in fotos):
        campos["fotos"] = _fotos.MSG_LINK
    if campos:
        raise ErroApi("invalido", campos)
    # Maratona Fotos: as fotos passam pelo preparo único dentro de app/estoque.py (endereço de
    # foto desta loja vira a referência do depósito; link https de fora é baixado e preparado).
    return {**textos, "ano": entrada.ano, "km": entrada.km, "cambio": entrada.cambio,
            "preco": float(entrada.preco), "status": entrada.status,
            "fotos": _fotos.juntar(fotos)}


def _erro_das_fotos(erro: FotosInvalidas) -> ErroApi:
    return ErroApi("invalido", {"fotos": str(erro)}, str(erro))


def _carro_da_loja(loja_id: int, carro_id: int) -> dict:
    carro = estoque.buscar_carro(carro_id, loja_id)
    if carro is None:
        raise ErroApi("nao_encontrado", mensagem=CARRO_NAO_ENCONTRADO)
    return carro


def _resposta(loja_id: int, carro_id: int) -> dict:
    return montar_carro(_carro_da_loja(loja_id, carro_id), interessados(loja_id))


@router.get("/estoque")
def listar(pagina: int = 1, tamanho: int = TAMANHO_PADRAO,
           sessao: dict = Depends(leitura(ESTOQUE))):
    return montar_estoque(sessao["loja_id"], pagina, tamanho)


@router.post("/estoque", status_code=201)
def cadastrar(entrada: CarroEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    dados = validar(entrada, loja_id)
    with _como(sessao):
        try:
            novo = estoque.adicionar_carro(**dados, loja_id=loja_id)
        except FotosInvalidas as erro:
            raise _erro_das_fotos(erro) from None
        except estoque.StatusInvalido as erro:
            raise ErroApi("invalido", {"status": str(erro)}, str(erro)) from None
    return _resposta(loja_id, novo)


@router.put("/estoque/{id}")
def editar(id: int, entrada: CarroEdicao, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    atual = _carro_da_loja(loja_id, id)
    if atual["status"] == estoque.VENDIDO:
        raise ErroApi("invalido", mensagem=estoque.MENSAGEM_JA_VENDIDO)
    dados = validar(entrada.dados, loja_id)
    esperado = None
    if entrada.esperado is not None:
        esperado = {**entrada.esperado}
        if isinstance(esperado.get("fotos"), list):
            esperado["fotos"] = ", ".join(esperado["fotos"])
        if valores_da_api(atual)["fotos"] == [u.strip() for u in
                                              str(esperado.get("fotos", "")).split(",")
                                              if u.strip()]:
            esperado["fotos"] = estoque.valores_do_carro(atual)["fotos"]
    with _como(sessao):
        try:
            estoque.atualizar_carro(id, **dados, loja_id=loja_id, esperado=esperado)
        except FotosInvalidas as erro:
            raise _erro_das_fotos(erro) from None
        except estoque.CarroMudou:
            raise ErroApi("conflito", mensagem=CARRO_MUDOU) from None
        except estoque.StatusInvalido as erro:
            raise ErroApi("invalido", {"status": str(erro)}, str(erro)) from None
    return _resposta(loja_id, id)


# ------------------------------------------------------------ fotos do carro (Maratona Fotos, F2)

class FotoPorLinkEntrada(EntradaEstrita):
    link: str = ""


class OrdemDasFotosEntrada(EntradaEstrita):
    fotos: List[str] = []


def _fotos_do_carro(loja_id: int, refs: list, recusadas: list | None = None) -> dict:
    return {"fotos": fotos_para_o_painel(loja_id, _fotos.juntar(refs)),
            "recusadas": [{"arquivo": n, "mensagem": m} for n, m in (recusadas or [])]}


def _fazer(sessao: dict, campo: str, acao):
    """Roda a operação de foto com o ator da sessão e traduz os erros para o contrato."""
    with _como(sessao):
        try:
            return acao()
        except estoque.CarroNaoEncontrado as erro:
            raise ErroApi("nao_encontrado", mensagem=str(erro)) from None
        except estoque.StatusInvalido as erro:
            raise ErroApi("invalido", mensagem=str(erro)) from None
        except FotosInvalidas as erro:
            raise ErroApi("invalido", {campo: str(erro)}, str(erro)) from None


def _ler_arquivo(arquivo: UploadFile) -> bytes:
    """Lê no máximo o limite + 1 byte (passou do limite, o preparo recusa sem ler o resto)."""
    return arquivo.file.read(_fotos.MAX_BYTES + 1)


@router.post("/estoque/{id}/fotos", status_code=201)
def enviar_fotos(id: int, arquivos: List[UploadFile] = File(...), sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    if len(arquivos) > _fotos.MAX_FOTOS_POR_CARRO:
        raise ErroApi("invalido", {"arquivos": _fotos.MSG_DEMAIS}, _fotos.MSG_DEMAIS)
    lidos = [(a.filename or "foto", _ler_arquivo(a)) for a in arquivos]
    refs, recusadas = _fazer(sessao, "arquivos", lambda: estoque.adicionar_fotos(id, lidos, loja_id=loja_id))
    return _fotos_do_carro(loja_id, refs, recusadas)


@router.post("/estoque/{id}/fotos/link", status_code=201)
def adicionar_por_link(id: int, entrada: FotoPorLinkEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    refs = _fazer(sessao, "link", lambda: estoque.adicionar_foto_por_link(id, entrada.link, loja_id=loja_id))
    return _fotos_do_carro(loja_id, refs)


@router.put("/estoque/{id}/fotos/ordem")
def mudar_ordem(id: int, entrada: OrdemDasFotosEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    refs = _fazer(sessao, "fotos", lambda: estoque.ordenar_fotos(id, entrada.fotos, loja_id=loja_id))
    return _fotos_do_carro(loja_id, refs)


@router.delete("/estoque/{id}/fotos/{nome}")
def apagar_foto(id: int, nome: str, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    refs = _fazer(sessao, "fotos", lambda: estoque.apagar_foto(id, nome, loja_id=loja_id))
    return _fotos_do_carro(loja_id, refs)


# ------------------------------------------------------------ importar o estoque (ES1, Maratona 8)
# O mesmo caminho do operador (app/importar_estoque.py): prévia sem gravar; confirmar grava só os
# novos e os alterados (a prévia é refeita aqui); desfazer a última. O texto colado vira a MESMA
# prévia pela IA (nunca grava sozinho). Só dono e gerente, com o módulo estoque.

from fastapi import Query, Response   # noqa: E402

from app import importar_estoque as _imp   # noqa: E402
from app.api_painel.formato import horario   # noqa: E402

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ImportacaoTextoEntrada(EntradaEstrita):
    texto: str = ""


class LinhaParaConfirmar(EntradaEstrita):
    linha: int = 0
    valores: dict = {}


class ImportacaoConfirmarEntrada(EntradaEstrita):
    origem: str = "planilha"
    linhas: List[LinhaParaConfirmar] = []


def _previa_para_api(feita: dict, ignoradas: list | None = None) -> dict:
    linhas = []
    for l in feita["linhas"]:
        linhas.append({
            "linha": l["linha"], "situacao": l["situacao"], "nome": l["nome"] or "",
            "valores": {k: v for k, v in l["valores"].items()}, "marcados": list(l["marcados"]),
            "erros": {k: v for k, v in l["erros"].items()}, "motivo": l.get("motivo"),
            "mudancas": l["mudancas"], "carro_id": l["item_id"]})
    return {"linhas": linhas, "resumo": feita["resumo"], "colunas": feita["colunas"],
            "colunas_ignoradas": list(ignoradas or [])}


def _erro_da_importacao(erro: Exception) -> ErroApi:
    return ErroApi("invalido", {"arquivo": str(erro)}, str(erro))


@router.get("/estoque/importacao/modelo")
def baixar_modelo(formato: str = Query("csv", pattern="^(csv|xlsx)$"),
                  sessao: dict = Depends(leitura(ESTOQUE))):
    loja_id = sessao["loja_id"]
    if formato == "xlsx":
        return Response(_imp.modelo_xlsx(loja_id), media_type=TIPO_XLSX,
                        headers={"Content-Disposition": 'attachment; filename="estoque-modelo.xlsx"'})
    return Response(_imp.modelo_csv(loja_id), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="estoque-modelo.csv"'})


@router.post("/estoque/importacao/previa")
def previa_da_planilha(arquivo: UploadFile = File(...), sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    try:
        linhas, ignoradas = _imp.ler_arquivo(loja_id, arquivo.filename or "", arquivo.file.read(_imp.MAX_BYTES + 1))
        return _previa_para_api(_imp.previa(loja_id, linhas), ignoradas)
    except _imp.ImportacaoInvalida as erro:
        raise _erro_da_importacao(erro) from None


@router.post("/estoque/importacao/previa-texto")
def previa_do_texto(entrada: ImportacaoTextoEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    try:
        return _previa_para_api(_imp.ler_texto(sessao["loja_id"], entrada.texto))
    except _imp.ImportacaoInvalida as erro:
        raise ErroApi("invalido", {"texto": str(erro)}, str(erro)) from None


@router.post("/estoque/importacao/confirmar")
def confirmar_importacao(entrada: ImportacaoConfirmarEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    if entrada.origem not in ("planilha", "texto"):
        raise ErroApi("invalido", {"origem": "Use planilha ou texto."})
    if not entrada.linhas or len(entrada.linhas) > _imp.MAX_LINHAS:
        raise ErroApi("invalido", {"linhas": f"Mande de 1 a {_imp.MAX_LINHAS} linhas."})
    with _como(sessao):
        try:
            linhas = _imp.linhas_dos_valores(loja_id, [l.model_dump() for l in entrada.linhas])
            feita = _imp.confirmar(loja_id, linhas, quem=sessao["nome"], origem=entrada.origem)
        except _imp.ImportacaoInvalida as erro:
            raise _erro_da_importacao(erro) from None
        except FotosInvalidas as erro:
            raise _erro_das_fotos(erro) from None
    return {"resumo": feita["resumo"]}


def _ultima_para_api(loja_id: int) -> dict:
    from app.lojas import carregar_loja
    feita = _imp.ultima(loja_id)
    if feita is None:
        return {"ultima": None}
    return {"ultima": {"quem": feita["quem"], "origem": feita["origem"],
                       "quando": horario(carregar_loja(loja_id), feita["criado_em"]),
                       "resumo": feita["resumo"]}}


@router.get("/estoque/importacao/ultima")
def ultima_importacao(sessao: dict = Depends(leitura(ESTOQUE))):
    return _ultima_para_api(sessao["loja_id"])


@router.post("/estoque/importacao/desfazer")
def desfazer_importacao(sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    with _como(sessao):
        try:
            totais = _imp.desfazer_ultima(loja_id, quem=sessao["nome"])
        except _imp.ImportacaoInvalida as erro:
            raise ErroApi("invalido", mensagem=str(erro)) from None
    return totais


# ------------------------------------------------------------ ES2 (Maratona 8): ficha, balcão e fotos em massa

from fastapi import Form   # noqa: E402

from app import fotos_em_massa as _massa   # noqa: E402
from app.api_painel.carros import dinheiro   # noqa: E402


class FichaEntrada(EntradaEstrita):
    ficha: dict = {}


class VendidoNaLojaEntrada(EntradaEstrita):
    motivo: str = ""


class FotosEmMassaPreviaEntrada(EntradaEstrita):
    nomes: List[str] = []


def _ficha_para_api(loja_id: int, carro_id: int) -> dict:
    from app.lojas import carregar_loja
    carro = _carro_da_loja(loja_id, carro_id)
    loja = carregar_loja(loja_id)
    balcao = estoque.vendido_na_loja(carro)
    return {
        "campos": estoque.campos_da_ficha(loja_id=loja_id),
        "ficha": estoque.ler_ficha(carro, loja_id=loja_id),
        "historico_preco": [
            {"antes": None if h["antes"] is None else {"valor": h["antes"], "texto": dinheiro(h["antes"])},
             "depois": {"valor": h["depois"], "texto": dinheiro(h["depois"])},
             "quando": horario(loja, h["quando"]), "quem": h["quem"]}
            for h in estoque.historico_de_preco(carro_id, loja_id=loja_id)],
        "vendido_na_loja": None if balcao is None else
        {"motivo": balcao["motivo"], "quem": balcao["quem"], "quando": horario(loja, balcao["quando"])},
    }


@router.get("/estoque/{id}/ficha")
def ver_ficha(id: int, sessao: dict = Depends(leitura(ESTOQUE))):
    return _ficha_para_api(sessao["loja_id"], id)


@router.put("/estoque/{id}/ficha")
def salvar_ficha(id: int, entrada: FichaEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    _carro_da_loja(loja_id, id)
    with _como(sessao):
        try:
            estoque.salvar_ficha(id, entrada.ficha, loja_id=loja_id)
        except estoque.FichaInvalida as erro:
            raise ErroApi("invalido", erro.campos, str(erro)) from None
        except estoque.CarroNaoEncontrado:
            raise ErroApi("nao_encontrado", mensagem=CARRO_NAO_ENCONTRADO) from None
    return _ficha_para_api(loja_id, id)


@router.post("/estoque/{id}/vendido-na-loja")
def marcar_vendido_na_loja(id: int, entrada: VendidoNaLojaEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    _carro_da_loja(loja_id, id)
    with _como(sessao):
        try:
            estoque.vender_no_balcao(id, entrada.motivo, loja_id=loja_id)
        except estoque.StatusInvalido as erro:
            raise ErroApi("invalido", {"motivo": str(erro)}, str(erro)) from None
    return _resposta(loja_id, id)


@router.post("/estoque/fotos-em-massa/previa")
def previa_fotos_em_massa(entrada: FotosEmMassaPreviaEntrada, sessao: dict = Depends(escrita(ESTOQUE))):
    try:
        feita = _massa.previa(sessao["loja_id"], entrada.nomes)
    except ValueError as erro:
        raise ErroApi("invalido", {"nomes": str(erro)}, str(erro)) from None
    return {"arquivos": [{"arquivo": a["arquivo"], "carro_id": a["item_id"], "carro": a["item"],
                          "mensagem": a["mensagem"]} for a in feita["arquivos"]],
            "carros": [{"carro_id": i["item_id"], "carro": i["item"]} for i in feita["itens"]]}


@router.post("/estoque/fotos-em-massa", status_code=201)
def enviar_fotos_em_massa(arquivos: List[UploadFile] = File(...), carros: List[int] = Form(...),
                          sessao: dict = Depends(escrita(ESTOQUE))):
    loja_id = sessao["loja_id"]
    if len(arquivos) > _massa.MAX_ARQUIVOS:
        raise ErroApi("invalido", {"arquivos": _massa.MSG_DEMAIS}, _massa.MSG_DEMAIS)
    lidos = [(a.filename or "foto", _ler_arquivo(a)) for a in arquivos]
    with _como(sessao):
        try:
            feito = _massa.confirmar(loja_id, lidos, carros)
        except ValueError as erro:
            raise ErroApi("invalido", {"carros": str(erro)}, str(erro)) from None
    return {"enviadas": feito["enviadas"], "carros": feito["itens"],
            "recusadas": [{"arquivo": n, "mensagem": m} for n, m in feito["recusadas"]]}
