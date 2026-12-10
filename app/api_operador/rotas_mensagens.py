"""
Mensagens automáticas e Base de clientes (OP3). As mesmas funções do Streamlit:
- paginas/operador/mensagens_automaticas.py: Agora (por que cada cliente recebe ou não a retomada hoje), No mês,
  Resultado e histórico (com quem pausou e retomou), Base da loja (agendar o pós-venda da base, montar e cancelar
  a fila de reativação). A aba Regras usa a Configuração (slug "regras", sem Desfazer);
- paginas/operador/base_clientes.py: resumo, planilha modelo, prévia (nada gravado), importar (com ou sem a
  declaração de autorização da loja), importações feitas e Desfazer (com confirmação).
Os horários saem no fuso da loja; nada é enviado a ninguém por estas rotas.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from app.entrada_estrita import EntradaEstrita

from app import base_pos_venda, importacao, pausa, reativacao
from app import mensagens_automaticas as ma
from app import painel_envios as pe
from app.api_operador.comum import loja_do_endereco, quando
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.apresentacao import nomes_dos_clientes
from app.modo_envio import chave_geral_na_tela
from app.permissoes import AcaoNaoPermitida
from app.relogio import agora_utc, dia_local
from app.telefone import formatar_telefone_br
from tools.utils import formatar_brl

router = APIRouter()
TAG_MSG, TAG_BASE = "Mensagens automáticas", "Base de clientes"
AVISO_NADA_ENVIADO = ("Nada é enviado a ninguém nesta tela. A importação apenas registra os contatos e as compras "
                      "anteriores na base da loja.")
AVISO_CONSENTIMENTO = ("A loja declara que possui autorização dos clientes desta planilha para receber mensagens "
                       "pelo WhatsApp. A loja é responsável por essa declaração. Sem a declaração, os contatos ficam "
                       "guardados e o assistente os reconhece quando escreverem, mas a loja não manda mensagem por "
                       "iniciativa própria para eles.")
ROTULO_CONSENTIMENTO = ("Confirmo, em nome da loja, que temos autorização dos clientes importados para receber "
                        "mensagens pelo WhatsApp.")
PAGAMENTOS = {"avista": "à vista", "financiado": "financiado"}
CAMPOS_DA_BASE = {"telefone": "Telefone", "nome": "Nome", "carro": "Carro", "data_compra": "Data da compra",
                  "pagamento": "Pagamento", "meses": "Meses"}
MAX_PREVIA = 50


class Fila(EntradaEstrita):
    meses: int = reativacao.MESES_PADRAO
    publico: str = "todos"
    maximo: int = 50


class Confirmacao(EntradaEstrita):
    confirmar: bool = False


# ------------------------------------------------------------ Mensagens automáticas

def _chave() -> dict:
    c = chave_geral_na_tela()
    return {"texto": c["texto"], "tudo_ligado": not c["desligadas"]}


def _historico_de_pausas(loja) -> list[dict]:
    return [{"quando": quando(loja, p["criado_em"]), "acao": "Pausou" if p["acao"] == "pausar" else "Retomou",
             "quem": p["usuario"], "papel": pausa.ROTULOS_PAPEL.get(p["papel"], p["papel"]),
             "motivo": p["motivo"] or ""} for p in pausa.historico(loja.id)]


@router.get("/lojas/{loja_id}/mensagens/agora", tags=[TAG_MSG])
def agora(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    momento = agora_utc()
    dados = ma.situacao_agora(loja.id, momento)
    limite = dados["limite"]
    hoje = pe.uso_diario_reativacao(loja.id, momento)
    return {
        "chave_geral": _chave(),
        "podem_agora": dados["podem_agora"], "modo": dados["modo"],
        "limite": {"usados": limite["usados"], "limite": limite["limite"],
                   "texto": (f'{limite["usados"]} (limite não definido)' if limite["limite"] is None
                             else f'{limite["usados"]} de {limite["limite"]}')},
        "reativacao_hoje": {"usados": hoje["usados"], "limite": hoje["limite"]},
        "resumo": [{"situacao": r["situacao"], "clientes": r["clientes"]} for r in dados["resumo"]],
        "itens": [{"cliente": i["cliente"], "canal": i["canal"], "situacao": i["situacao"], "pode": i["pode"],
                   "proximo_contato": i["quando"], "toque": i["toque"]} for i in dados["itens"]],
    }


@router.get("/lojas/{loja_id}/mensagens/mes", tags=[TAG_MSG])
def no_mes(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    mes = ma.gravado_no_mes(loja.id, agora_utc())
    return {"aviso": ma.AVISO_NO_MES,
            "totais": [{"tipo": t, "rotulo": r, "total": mes["totais"][t]} for t, r in ma.TIPOS.items()],
            "linhas": [{"mensagem": l["mensagem"], "resultado": l["resultado"], "motivo": l["motivo"] or "",
                        "quantas": l["quantidade"]} for l in mes["linhas"]]}


@router.get("/lojas/{loja_id}/mensagens/resultado", tags=[TAG_MSG])
def resultado(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    res = pe.resultado_do_mes(loja.id, agora_utc())
    hist = pe.historico(loja.id, 100)
    nomes = nomes_dos_clientes(loja.id, [h["lead_id"] for h in hist])

    def _linha(x: dict) -> dict:
        return {"enviadas": x["enviados"], "responderam": x["responderam"], "agendaram": x["agendaram"],
                "custo": formatar_brl(x["custo"])}

    return {
        "total": _linha(res["total"]),
        "por_tipo": [{"tipo": pe.TIPOS[t], **_linha(res[t])} for t in pe.TIPOS],
        "historico": [{"quando": quando(loja, h["quando"]), "tipo": pe.TIPOS[h["tipo"]],
                       "cliente": nomes.get(str(h["lead_id"]), "—"),
                       "situacao": pe.ROTULOS_ESTADO.get(h["estado"], h["estado"]), "motivo": h["motivo"] or "",
                       "detalhe": h["detalhe"] or "", "mensagem": h["texto"] or ""} for h in hist],
        "pausas": _historico_de_pausas(loja),
    }


def _base_da_loja(loja) -> dict:
    pv = base_pos_venda.resumo(loja.id)
    rr = reativacao.resumo(loja.id)
    return {
        "pos_venda": {"pendentes": pv["pendentes"], "agendados": pv["agendados"]},
        "reativacao": {"na_fila": rr["na_fila"] + rr["simulado"] + rr["falhou"], "enviados": rr["enviado"],
                       "bloqueados": rr["bloqueado"], "cancelados": rr["cancelado"]},
        "opcoes": {"meses": list(reativacao.OPCOES_MESES), "meses_padrao": reativacao.MESES_PADRAO,
                   "publicos": [{"valor": k, "rotulo": v} for k, v in reativacao.PUBLICOS.items()],
                   "maximo": reativacao.MAX_POR_LOTE},
        "ultimos": [{"telefone": formatar_telefone_br(l["telefone"]) or l["telefone"],
                     "situacao": reativacao.ROTULOS_ESTADO.get(l["estado"], l["estado"]),
                     "motivo": reativacao.MOTIVOS.get(l["motivo"] or "", l["motivo"] or ""),
                     "mensagem": l["texto"] or "", "atualizado": quando(loja, l["atualizado_em"])}
                    for l in reativacao.listar(loja.id)],
    }


@router.get("/lojas/{loja_id}/mensagens/base", tags=[TAG_MSG])
def base_da_loja(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _base_da_loja(loja_do_endereco(loja_id))


@router.post("/lojas/{loja_id}/mensagens/base/agendar", tags=[TAG_MSG])
def agendar_base(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            r = base_pos_venda.agendar_base(loja.id)
        except (base_pos_venda.BaseNaoAgendada, AcaoNaoPermitida) as erro:
            raise recusado(erro) from None
    return {**_base_da_loja(loja), "mensagem": f"{r['compras']} compra(s): {r['agendados']} passo(s) agendado(s), "
                                               f"{r['ja_passaram']} já tinham passado."}


@router.post("/lojas/{loja_id}/mensagens/reativacao", tags=[TAG_MSG])
def montar_fila(loja_id: int, entrada: Fila, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    if entrada.meses not in reativacao.OPCOES_MESES or entrada.publico not in reativacao.PUBLICOS \
            or not 1 <= entrada.maximo <= reativacao.MAX_POR_LOTE:
        raise ErroApi("invalido", mensagem="Confira o período, o público e o máximo de contatos.")
    with ator(sessao):
        try:
            r = reativacao.montar_fila(loja.id, meses=entrada.meses, publico=entrada.publico,
                                       maximo=entrada.maximo, usuario=sessao["nome"])
        except (reativacao.ReativacaoInvalida, AcaoNaoPermitida) as erro:
            raise recusado(erro) from None
    fora = ", ".join(f"{reativacao.MOTIVOS.get(k, k)}: {v}" for k, v in r["ignorados"].items())
    return {**_base_da_loja(loja),
            "mensagem": f"{r['na_fila']} contato(s) na fila." + (f" Ficaram de fora - {fora}." if fora else "")}


@router.delete("/lojas/{loja_id}/mensagens/reativacao", tags=[TAG_MSG])
def cancelar_fila(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            n = reativacao.cancelar_fila(loja.id)
        except AcaoNaoPermitida as erro:
            raise recusado(erro) from None
    return {**_base_da_loja(loja), "mensagem": f"{n} contato(s) tirados da fila."}


# ------------------------------------------------------------ Base de clientes

def _base(loja) -> dict:
    return {
        "resumo": importacao.resumo_da_base(loja.id),
        "aviso_nada_enviado": AVISO_NADA_ENVIADO, "aviso_consentimento": AVISO_CONSENTIMENTO,
        "rotulo_consentimento": ROTULO_CONSENTIMENTO,
        "importacoes": [{"id": i["id"], "quando": quando(loja, i["criado_em"]), "arquivo": i["arquivo"] or "",
                         "quem": i["usuario"], "contatos_novos": i["contatos_novos"] or 0,
                         "contatos_atualizados": i["contatos_atualizados"] or 0, "compras": i["compras"] or 0,
                         "recusadas": i["recusadas"] or 0, "autorizacao": bool(i["consentimento"]),
                         "desfeita": quando(loja, i["desfeita_em"])}
                        for i in importacao.listar_importacoes(loja.id)],
    }


def _ler(loja, arquivo: UploadFile) -> importacao.Previa:
    try:
        return importacao.ler_planilha(arquivo.file.read(), hoje=dia_local(loja, agora_utc()))
    except importacao.PlanilhaInvalida as erro:
        raise recusado(erro) from None


@router.get("/lojas/{loja_id}/clientes", tags=[TAG_BASE])
def base(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _base(loja_do_endereco(loja_id))


@router.get("/lojas/{loja_id}/clientes/modelo", tags=[TAG_BASE], response_class=Response,
            responses={200: {"content": {"text/csv": {}}, "description": "A planilha modelo."}})
def modelo(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja_do_endereco(loja_id)
    return Response(importacao.MODELO_CSV.encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="modelo_base.csv"'})


@router.post("/lojas/{loja_id}/clientes/previa", tags=[TAG_BASE])
def previa(loja_id: int, arquivo: UploadFile = File(...), sessao: dict = Depends(exigir_csrf)):
    """Só lê (nada é gravado). A tela manda o mesmo arquivo de novo para importar."""
    loja = loja_do_endereco(loja_id)
    p = _ler(loja, arquivo)
    return {
        "colunas": [{"campo": CAMPOS_DA_BASE.get(c, c), "coluna": n} for c, n in p.colunas.items()],
        "total_linhas": p.total_linhas, "contatos": len(p.contatos()), "compras": len(p.compras),
        "linhas": [{"linha": l.linha, "nome": l.nome or "", "telefone": formatar_telefone_br(l.telefone),
                    "compra": l.carro or "", "data": l.data_compra.strftime("%d/%m/%Y") if l.data_compra else "",
                    "pagamento": PAGAMENTOS.get(l.pagamento or "", ""), "meses": str(l.meses) if l.meses else ""}
                   for l in p.linhas[:MAX_PREVIA]],
        "mais_linhas": max(0, len(p.linhas) - MAX_PREVIA),
        "recusadas": [{"linha": n, "motivo": m} for n, m in p.recusadas],
        "avisos": [{"linha": n, "aviso": m} for n, m in p.avisos],
    }


@router.post("/lojas/{loja_id}/clientes/importar", status_code=201, tags=[TAG_BASE])
def importar(loja_id: int, arquivo: UploadFile = File(...), consentimento: bool = Form(False),
             sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    p = _ler(loja, arquivo)
    if not p.linhas:
        raise ErroApi("recusado", mensagem="Nenhuma linha válida: corrija a planilha e escolha o arquivo de novo.")
    quem = sessao["nome"]
    with ator(sessao):
        try:
            r = importacao.importar(loja.id, p, usuario=quem, consentimento=consentimento,
                                    arquivo=arquivo.filename or "")
        except importacao.ImportacaoInvalida as erro:
            raise recusado(erro) from None
    texto = (f"Importação feita: {r['contatos_novos']} contato(s) novo(s), {r['contatos_atualizados']} "
             f"atualizado(s) e {r['compras_novas']} compra(s) nova(s).")
    if r["compras_repetidas"]:
        texto += f" {r['compras_repetidas']} compra(s) já estavam na base."
    texto += (f" Autorização declarada por {quem}." if consentimento else
              " Sem autorização declarada: a loja não manda mensagem por iniciativa própria para esses contatos.")
    return {**_base(loja), "mensagem": texto}


@router.post("/lojas/{loja_id}/clientes/importacoes/{importacao_id}/desfazer", tags=[TAG_BASE])
def desfazer(loja_id: int, importacao_id: int, entrada: Confirmacao, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    if not entrada.confirmar:
        raise ErroApi("recusado", mensagem="Marque que confirma: desfazer apaga as compras e os contatos que esta "
                                           "importação criou.")
    with ator(sessao):
        try:
            r = importacao.desfazer_importacao(loja.id, importacao_id)
        except importacao.ImportacaoInvalida as erro:
            raise recusado(erro) from None
    return {**_base(loja), "mensagem": f"Importação desfeita: {r['contatos']} contato(s) e {r['compras']} "
                                       "compra(s) apagados."}
