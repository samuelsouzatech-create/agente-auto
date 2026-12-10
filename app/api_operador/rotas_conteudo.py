"""
Conhecimento, Recados do dono e Registro (OP3). As mesmas funções do Streamlit:
- Conhecimento (paginas/operador/config_conhecimento.py): documentos da loja; criar, editar (versão vista;
  conflito = nada gravado) e apagar (com confirmação); Desfazer; "Atualizar a consulta do assistente". Se o texto
  gravou mas a consulta não, a resposta diz isso (o texto não se perde);
- Recados (paginas/operador/recados.py): a lista e "Desativar" (vai ao Registro);
- Registro (paginas/operador/registro.py): uma loja ou todas, filtros por pessoa, tipo de ação e período.
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import conhecimento as kn
from app import registro_leitura as rl
from app import registro_tela as rt
from app.api_operador.comum import loja_do_endereco, quando
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.config_assunto import DesfazerRecusado, NadaParaDesfazer
from app.estoque_conhecimento import (NOTA_CONHECIMENTO, desfazer_ultima, documentos_da_loja, o_que_desfazer,
                                      ultima_alteracao)
from app.recados import desativar_recado, listar_recados
from app.relogio import agora_utc, dia_local

router = APIRouter()
ASSUNTO = "Conhecimento"
CONFLITO = ("Outra pessoa mudou este documento enquanto você editava. Nada foi gravado. Carregue os valores "
            "atuais, confira e salve de novo.")
SEM_INDICE = ("O texto foi gravado, mas o assistente ainda não consegue consultá-lo. Use \"Atualizar a consulta "
              "do assistente\".")


class Documento(EntradaEstrita):
    titulo: str = ""
    texto: str = ""


class DocumentoEditado(Documento):
    versao: dict


class Versao(EntradaEstrita):
    versao: dict


# ------------------------------------------------------------ Conhecimento

def _conhecimento(loja) -> dict:
    plano = o_que_desfazer(loja.id, ASSUNTO)
    return {
        "nota": NOTA_CONHECIMENTO,
        "documentos": documentos_da_loja(loja.id),
        "ultima_alteracao": ultima_alteracao(loja.id, ASSUNTO),
        "desfazer": {"quem": plano["quem"], "quando": plano["quando"], "texto": plano["texto"]} if plano else None,
    }


def _salvo(loja, mensagem: str, aviso: bool = False) -> dict:
    return {**_conhecimento(loja), "mensagem": mensagem, "consulta_atualizada": not aviso}


@router.get("/lojas/{loja_id}/conhecimento", tags=["Conhecimento"])
def ver_conhecimento(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _conhecimento(loja_do_endereco(loja_id))


def _gravar(loja, sessao, titulo, texto, doc_id, esperado, mensagem):
    with ator(sessao):
        try:
            kn.salvar_documento(loja.id, titulo, texto, doc_id, esperado=esperado)
        except kn.DocumentoInvalido as erro:
            raise ErroApi("recusado", mensagem=" ".join(erro.erros)) from None
        except kn.DocumentoMudou:
            raise ErroApi("conflito", mensagem=CONFLITO) from None
        except kn.DocumentoNaoEncontrado:
            raise ErroApi("nao_encontrado", mensagem="Este documento não está mais nesta loja.") from None
        except kn.ErroIndexacao:
            return _salvo(loja, SEM_INDICE, aviso=True)
    return _salvo(loja, mensagem)


@router.post("/lojas/{loja_id}/conhecimento", status_code=201, tags=["Conhecimento"])
def novo_documento(loja_id: int, entrada: Documento, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return _gravar(loja, sessao, entrada.titulo, entrada.texto, None, None,
                   f"{entrada.titulo.strip()}: documento salvo.")


@router.put("/lojas/{loja_id}/conhecimento/{doc_id}", tags=["Conhecimento"])
def editar_documento(loja_id: int, doc_id: int, entrada: DocumentoEditado, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return _gravar(loja, sessao, entrada.titulo, entrada.texto, doc_id, entrada.versao,
                   f"{entrada.titulo.strip()}: alterações salvas.")


@router.post("/lojas/{loja_id}/conhecimento/{doc_id}/apagar", tags=["Conhecimento"])
def apagar_documento(loja_id: int, doc_id: int, entrada: Versao, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            apagou = kn.apagar_documento(loja.id, doc_id, esperado=entrada.versao)
        except kn.DocumentoMudou:
            raise ErroApi("conflito", mensagem=CONFLITO) from None
        except kn.ErroIndexacao:
            return _salvo(loja, SEM_INDICE, aviso=True)
    if not apagou:
        raise ErroApi("nao_encontrado", mensagem="Este documento não está mais nesta loja.")
    return _salvo(loja, f"{entrada.versao.get('titulo', 'Documento')}: apagado. Dá para trazer de volta com Desfazer.")


@router.post("/lojas/{loja_id}/conhecimento/desfazer", tags=["Conhecimento"])
def desfazer_conhecimento(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            texto = desfazer_ultima(loja.id, ASSUNTO)
        except (NadaParaDesfazer, DesfazerRecusado) as erro:
            raise recusado(erro) from None
        except kn.ErroIndexacao:
            return _salvo(loja, SEM_INDICE, aviso=True)
    return _salvo(loja, texto)


@router.post("/lojas/{loja_id}/conhecimento/atualizar-consulta", tags=["Conhecimento"])
def atualizar_consulta(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    """Refaz a consulta do assistente com todos os documentos desta loja."""
    loja = loja_do_endereco(loja_id)
    try:
        total = kn.reindexar_loja(loja.id)
    except kn.ErroIndexacao:
        raise ErroApi("recusado", mensagem="Não deu para atualizar agora. Tente de novo em alguns minutos.") from None
    return _salvo(loja, f"Pronto: {total} documento(s) em uso pelo assistente.")


# ------------------------------------------------------------ Recados do dono

def _recados(loja) -> dict:
    lista = listar_recados(loja.id, dia_local(loja, agora_utc()))
    return {"recados": [{"id": r["id"], "texto": r["texto"], "situacao": r["situacao"], "validade": r["validade"],
                         "autor": r["autor"], "criado_em": quando(loja, r["criado_em"]),
                         "pode_desativar": bool(r["pode_desativar"])} for r in lista]}


@router.get("/lojas/{loja_id}/recados", tags=["Recados"])
def recados(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _recados(loja_do_endereco(loja_id))


@router.post("/lojas/{loja_id}/recados/{recado_id}/desativar", tags=["Recados"])
def desativar(loja_id: int, recado_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        feito = desativar_recado(loja.id, recado_id)
    if not feito:
        raise ErroApi("recusado", mensagem="Este recado não está ativo nesta loja.")
    return {**_recados(loja), "mensagem": "Recado desativado: o assistente não comenta mais com os clientes."}


# ------------------------------------------------------------ Registro

COLUNAS = {"Quando": "quando", "Loja": "loja", "Quem": "quem", "Papel": "papel", "O quê": "o_que",
           "Detalhe": "detalhe"}


def _dia(texto: str | None) -> date | None:
    if not texto:
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise ErroApi("invalido", campos={"periodo": "Use a data no formato AAAA-MM-DD."}) from None


def _registro(itens, pessoas, acoes, padrao, com_loja: bool) -> dict:
    linhas = rt.linhas_do_registro(itens, com_loja=com_loja)
    return {
        "linhas": [{COLUNAS[k]: v for k, v in l.items()} for l in linhas],
        "pessoas": pessoas,
        "acoes": [{"valor": a, "rotulo": rl.rotulo(a)} for a in acoes],
        "periodo_padrao": {"inicio": padrao[0].isoformat(), "fim": padrao[1].isoformat()},
        "no_limite": len(itens) >= rt.LIMITE_TELA, "limite": rt.LIMITE_TELA,
    }


@router.get("/lojas/{loja_id}/registro", tags=["Registro"])
def registro_da_loja(loja_id: int, pessoa: str = "", acao: str = "", inicio: str = "", fim: str = "",
                     sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    padrao = rt.periodo_padrao(loja.id)
    try:
        itens = rl.filtrar_registro(loja.id, pessoa=pessoa or None, acao=acao or None,
                                    inicio=_dia(inicio) or padrao[0], fim=_dia(fim) or padrao[1],
                                    limite=rt.LIMITE_TELA)
    except ValueError as erro:
        raise recusado(erro) from None
    return _registro(itens, rl.pessoas_no_registro(loja.id), rl.acoes_no_registro(loja.id), padrao, False)


@router.get("/registro", tags=["Registro"])
def registro_de_todas(pessoa: str = "", acao: str = "", inicio: str = "", fim: str = "",
                      sessao: dict = Depends(operador_logado)):
    """Todas as lojas: o período segue o horário de Brasília; cada linha mostra a hora no fuso da loja dela."""
    padrao = rt.periodo_padrao_geral()
    try:
        itens = rl.filtrar_registro_de_todas(pessoa=pessoa or None, acao=acao or None,
                                             inicio=_dia(inicio) or padrao[0], fim=_dia(fim) or padrao[1],
                                             limite=rt.LIMITE_TELA)
    except ValueError as erro:
        raise recusado(erro) from None
    return _registro(itens, rl.pessoas_no_registro_de_todas(), rl.acoes_no_registro_de_todas(), padrao, True)
