"""
Custos e preços (OP3, nível Geral). As mesmas funções de paginas/operador/custos_precos.py (app/custos_precos):
custo cheio de cada loja no mês (Brasília), recalcular o mês, últimos 12 meses (todas ou uma loja), custo da
implantação, histórico de preços, cadastrar e apagar preço (já recalcula; vai ao Registro sem loja).
Valores em número (para o gráfico) e em texto pronto (para a tabela).
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import config_sistema
from app import custos_precos as cp
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.precos import MOEDAS, PrecoInvalido

router = APIRouter(tags=["Custos e preços"])


class Mes(EntradaEstrita):
    ano: int
    mes: int


class TetoGeral(EntradaEstrita):
    valor: float = 0.0


class Preco(EntradaEstrita):
    item: str = ""
    valor: float = 0.0
    moeda: str = ""
    vigente_desde: str = ""


def _numeros(c: dict) -> dict:
    return {"conversas": c["conversas"], "custo_ia": c["custo_ia"], "custo_meta": c["custo_meta"],
            "custo_total": c["custo_total"], "custo_por_conversa": c["custo_por_conversa"],
            "custo_ia_texto": cp.dinheiro(c["custo_ia"], 4), "custo_meta_texto": cp.dinheiro(c["custo_meta"], 4),
            "custo_total_texto": cp.dinheiro(c["custo_total"]),
            "custo_por_conversa_texto": cp.dinheiro(c["custo_por_conversa"], 4)}


def _mes_valido(ano: int, mes: int) -> tuple[int, int]:
    if (ano, mes) not in cp.meses_para_escolher():
        raise ErroApi("invalido", campos={"mes": "Escolha um dos últimos 12 meses."})
    return ano, mes


def _visao(ano: int | None, mes: int | None) -> dict:
    meses = cp.meses_para_escolher()
    ano, mes = _mes_valido(ano, mes) if ano and mes else meses[0]
    r = cp.custos_do_mes(ano, mes)
    precos = cp.historico_de_precos()
    implantacao = cp.implantacao_de_todas()
    return {
        "faltando": cp.precos_faltando(),
        "meses": [{"ano": a, "mes": m, "nome": cp.nome_do_mes(a, m)} for a, m in meses],
        "mes": {"ano": ano, "mes": mes, "nome": cp.nome_do_mes(ano, mes)},
        "lojas": [{"loja_id": l["loja_id"], "loja": l["loja"], "situacao": l["situacao"],
                   "incompletas": l["incompletas"], **_numeros(l)} for l in r["lojas"]],
        "total": {"incompletas": r["total"]["incompletas"], **_numeros(r["total"])},
        "implantacao": [{"loja": i["loja"], "situacao": linha["Situação"], **_numeros(i)}
                        for i, linha in zip(implantacao, cp.linhas_da_implantacao(implantacao))],
        "precos": [{"id": p["id"], "item": p["rotulo"], "unidade": f'por {p["unidade"]}',
                    "valor": cp.dinheiro(p["valor"], 4, p["moeda"]), "vale_desde": linha["Vale desde"],
                    "situacao": p["situacao"], "rotulo_para_apagar": cp.rotulo_para_apagar(p)}
                   for p, linha in zip(precos, cp.linhas_de_precos(precos))],
        "itens_de_preco": [{"valor": c, "rotulo": t, "moeda": m} for c, t, m in cp.itens_de_preco()],
        "moedas": list(MOEDAS), "hoje": cp.hoje_brasilia().isoformat(),
        "lojas_para_escolher": [{"valor": str(i), "rotulo": n} for i, n in cp.opcoes_de_loja()],
        "teto_geral": _teto_geral(),
    }


def _teto_geral() -> dict:
    """SE6: o teto diário de IA de todas as lojas (US$), com o gasto de hoje ao lado e o Desfazer."""
    from app import limites_ia
    from app.relogio import agora_utc
    valor = config_sistema.teto_geral_usd()
    gasto = limites_ia.gasto_ia_usd_de_todas(agora_utc())
    desfazer = config_sistema.o_que_desfazer()
    return {"valor": valor, "valor_texto": f"US$ {valor:.2f}".replace(".", ","),
            "padrao": config_sistema.PADROES[config_sistema.TETO_GERAL],
            "gasto_hoje": round(gasto, 4), "gasto_hoje_texto": f"US$ {gasto:.2f}".replace(".", ","),
            "atingido": gasto >= valor,
            "ajuda": ("Somando todas as lojas. Ao chegar nele, o assistente para de responder em todas as lojas até "
                      "a virada do dia (horário de Brasília) e as mensagens automáticas pausam. O teto de cada loja "
                      "fica em Configuração > Avançado."),
            "desfazer": ({"quem": desfazer["quem"], "quando": desfazer["quando"],
                          "volta_para_texto": f"US$ {float(desfazer['volta_para']):.2f}".replace(".", ",")}
                         if desfazer else None)}


@router.get("/custos")
def custos(ano: int = 0, mes: int = 0, sessao: dict = Depends(operador_logado)):
    return _visao(ano or None, mes or None)


@router.get("/custos/12-meses")
def doze_meses(loja: int = 0, sessao: dict = Depends(operador_logado)):
    return {"meses": [{"nome": cp.nome_do_mes(m["ano"], m["mes"]), "ano": m["ano"], "mes": m["mes"], **_numeros(m)}
                      for m in cp.ultimos_12_meses(loja or None)]}


@router.post("/custos/recalcular")
def recalcular(entrada: Mes, sessao: dict = Depends(exigir_csrf)):
    ano, mes = _mes_valido(entrada.ano, entrada.mes)
    with ator(sessao):
        try:
            n = cp.recalcular_mes(ano, mes)
        except cp.SoOperadorPrecos as erro:
            raise recusado(erro) from None
    return {**_visao(ano, mes), "mensagem": f"Custos de {cp.nome_do_mes(ano, mes)} recalculados: {n} registro(s) "
                                            "atualizado(s)."}


@router.post("/custos/precos", status_code=201)
def cadastrar_preco(entrada: Preco, sessao: dict = Depends(exigir_csrf)):
    try:
        dia = date.fromisoformat(entrada.vigente_desde)
    except ValueError:
        raise ErroApi("invalido", campos={"vigente_desde": "Escolha a data em que o preço passa a valer."}) from None
    with ator(sessao):
        try:
            r = cp.cadastrar_preco(entrada.item, entrada.valor, dia, entrada.moeda or None)
        except PrecoInvalido as erro:
            raise ErroApi("recusado", mensagem=" ".join(erro.erros)) from None
        except cp.SoOperadorPrecos as erro:
            raise recusado(erro) from None
    texto = "Preço corrigido." if r["corrigiu"] else "Preço salvo."
    return {**_visao(None, None), "mensagem": f"{texto} {r['recalculados']} registro(s) de custo recalculado(s) "
                                              f"a partir de {r['vigente_desde']}."}


@router.delete("/custos/precos/{preco_id}")
def apagar_preco(preco_id: int, sessao: dict = Depends(exigir_csrf)):
    with ator(sessao):
        try:
            r = cp.apagar_preco(preco_id)
        except cp.SoOperadorPrecos as erro:
            raise recusado(erro) from None
    texto = (f"Preço apagado. {r['recalculados']} registro(s) de custo recalculado(s)." if r["apagado"]
             else "Esse preço já tinha sido apagado.")
    return {**_visao(None, None), "mensagem": texto}


@router.post("/custos/teto-geral")
def alterar_teto_geral(entrada: TetoGeral, sessao: dict = Depends(exigir_csrf)):
    """SE6: muda o teto diário de IA de todas as lojas (vai ao Registro, com Desfazer)."""
    with ator(sessao):
        try:
            r = config_sistema.alterar_teto_geral(entrada.valor)
        except config_sistema.ValorInvalido as erro:
            raise ErroApi("invalido", campos={"valor": str(erro)}) from None
        except config_sistema.SoOperadorSistema as erro:
            raise recusado(erro) from None
    return {**_visao(None, None), "mensagem": f"Teto geral salvo: US$ {r['depois']:.2f}.".replace(".", ",", 1)}


@router.post("/custos/teto-geral/desfazer")
def desfazer_teto_geral(sessao: dict = Depends(exigir_csrf)):
    with ator(sessao):
        try:
            r = config_sistema.desfazer_teto_geral()
        except (config_sistema.NadaParaDesfazer, config_sistema.SoOperadorSistema) as erro:
            raise recusado(erro) from None
    return {**_visao(None, None), "mensagem": f"Teto geral voltou para US$ {r['depois']:.2f}.".replace(".", ",", 1)}
