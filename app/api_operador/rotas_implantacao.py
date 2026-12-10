"""
Implantação guiada (OP2): os passos (app/implantacao_guiada), marcar/desmarcar os itens manuais e
"Colocar no ar" (app/implantacao.colocar_no_ar, a mesma regra do Streamlit: nome digitado e obrigatórios feitos).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app.experiencia import ExperienciaInvalida
from app import implantacao, implantacao_guiada, modo_envio, pedido_a_loja
from app.api_operador.comum import loja_do_endereco, quando
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.estado_loja import NO_AR, SoOperador, situacao_da_loja

router = APIRouter(tags=["Implantação"])


class Marcar(EntradaEstrita):
    observacao: str = ""


class NoAr(EntradaEstrita):
    nome_digitado: str = ""
    como: str | None = None          # M10 (OB2): "experiencia" ou "cliente"


def _item(loja, i: dict) -> dict:
    return {"chave": i["chave"], "rotulo": i["rotulo"], "manual": i["como"] == implantacao.MANUAL,
            "nivel": i["nivel"], "nivel_rotulo": i["nivel_rotulo"], "ajuda": i["ajuda"], "feito": i["feito"],
            "detalhe": i["detalhe"] or "", "marcado_por": i["marcado_por"],
            "marcado_em": quando(loja, i["marcado_em"]), "observacao": i["observacao"]}


def _visao(loja) -> dict:
    g = implantacao_guiada.implantacao_guiada(loja.id)
    chave = modo_envio.chave_geral_na_tela()
    return {
        "no_ar": situacao_da_loja(loja.id)["estado"] == NO_AR,
        "chave_geral": {"texto": chave["texto"], "tudo_ligado": not chave["desligadas"]},
        "passos": [{**{k: p[k] for k in ("chave", "titulo", "descricao", "onde", "completo", "tudo_feito",
                                               "situacao", "situacao_rotulo")},
                    "itens": [_item(loja, i) for i in p["itens"]]} for p in g["passos"]],
        "revisao": g["revisao"], "faltando": g["faltando"], "pode_colocar_no_ar": g["pode_colocar_no_ar"],
        "proximo": g["proximo"], "feitos": g["feitos"], "total": g["total"],
        "opcoes_no_ar": implantacao.opcoes_no_ar(loja),
    }


@router.get("/lojas/{loja_id}/implantacao")
def ver(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _visao(loja_do_endereco(loja_id))


@router.get("/lojas/{loja_id}/implantacao/o-que-pedir")
def o_que_pedir(loja_id: int, sessao: dict = Depends(operador_logado)):
    """M10 OB4: a lista para imprimir e as colunas do modelo de planilha (o .xlsx vem de estoque/importacao/modelo)."""
    return pedido_a_loja.o_que_pedir(loja_do_endereco(loja_id).id)


@router.post("/lojas/{loja_id}/implantacao/itens/{item}")
def marcar(loja_id: int, item: str, entrada: Marcar, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            implantacao.marcar_item(loja.id, item, entrada.observacao)
        except (implantacao.ItemInvalido, SoOperador) as erro:
            raise recusado(erro) from None
    return _visao(loja)


@router.delete("/lojas/{loja_id}/implantacao/itens/{item}")
def desmarcar(loja_id: int, item: str, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            implantacao.desmarcar_item(loja.id, item)
        except (implantacao.ItemInvalido, SoOperador) as erro:
            raise recusado(erro) from None
    return _visao(loja)


@router.post("/lojas/{loja_id}/no-ar")
def colocar_no_ar(loja_id: int, entrada: NoAr, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            mudou = implantacao.colocar_no_ar(loja.id, entrada.nome_digitado, como=entrada.como)
        except implantacao.ConfirmacaoErrada as erro:
            campo = "como" if entrada.como not in (None, *implantacao.COMO_NO_AR) else "nome_digitado"
            raise ErroApi("recusado", campos={campo: str(erro)}, mensagem=str(erro)) from None
        except (implantacao.ChecklistIncompleto, SoOperador, ExperienciaInvalida) as erro:
            raise recusado(erro) from None
    visao = _visao(loja)
    visao["mensagem"] = ("A loja já estava no ar." if not mudou else
                         "A loja está no ar e a experiência começou hoje." if entrada.como == "experiencia" else
                         "A loja está no ar, já como cliente." if entrada.como == "cliente" else
                         "A loja está no ar. O assistente atende todos os clientes.")
    return visao
