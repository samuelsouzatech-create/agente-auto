"""
Configuração por assuntos (OP2): os mesmos campos de app/config_tela, a mesma conversão (para_tela / da_tela via
mudancas_da_tela), a mesma gravação (lojas.salvar_config, com a versão vista: conflito = nada gravado), o mesmo
histórico e Desfazer (app/config_assunto). Mais: nome da loja (lojas_admin.renomear_loja) e os passos do
pós-venda (app/regua). "Dados" = prazo de guarda das conversas (saiu de "Outros ajustes"; como lá, sem Desfazer).
Os campos do Instagram ("instagram") ficam na tela própria do Instagram (OP4), como "Outros ajustes": sem Desfazer.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import config_assunto, config_tela, regua
from app.api_operador.comum import loja_do_endereco
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.lojas import ConfigInvalida, ConflitoDeVersao, carregar_loja, salvar_config
from app.lojas_admin import renomear_loja

router = APIRouter(tags=["Configuração"])

CONFLITO = ("Outra pessoa salvou a configuração desta loja enquanto você editava. Nada foi gravado. "
            "Carregue os valores atuais, confira e salve de novo.")
SLUGS = {"identidade": "Identidade", "atendimento": "Atendimento", "handoff": "Handoff",
         "financiamento": "Financiamento", "plano": config_tela.PLANO_E_LIMITES, "dados": "Dados",
         "regras": config_tela.REGRAS_DAS_MENSAGENS, "instagram": "Instagram",
         "experiencia": "Experiência"}
# "regras" (OP3) é a aba Regras de Mensagens automáticas (paginas/form_config.mostrar_campos): fora da lista de
# assuntos da Configuração e, como lá, sem Desfazer (cada mudança fica no Registro).
FORA_DA_CONFIGURACAO = {"regras", "instagram", "experiencia"}   # OP4/OP5: cada um fica na sua tela
NOTA_REGRAS = ("Envio de verdade desligado: o sistema faz tudo, menos enviar. Ligado: só envia se o envio também "
               "estiver liberado no servidor. Mudou aqui, vale em até 1 minuto.")
TITULOS = {"Handoff": "Passar ao vendedor", config_tela.PLANO_E_LIMITES: "Plano e limites"}
NOTA_DADOS = "Por quanto tempo as conversas ficam guardadas antes de serem apagadas."
SEM_DESFAZER = {"dados", "regras", "instagram", "experiencia"}


class Salvar(EntradaEstrita):
    valores: dict[str, Any] = {}
    confirmar: bool = False
    versao: int


class Desfazer(EntradaEstrita):
    versao: int


class Nome(EntradaEstrita):
    nome: str = ""


class Passo(EntradaEstrita):
    ligado: bool


def _assunto(slug: str) -> str:
    if slug not in SLUGS:
        raise ErroApi("nao_encontrado", mensagem="Assunto não encontrado.")
    return SLUGS[slug]


def _campos(slug: str) -> list:
    if slug in ("dados", "instagram", "experiencia"):
        return [c for c in config_tela.campos_de_outros_ajustes() if c.grupo == SLUGS[slug]]
    if slug == "regras":
        return config_tela.campos_das_regras()
    return config_tela.campos_do_assunto(SLUGS[slug])


def _opcoes(c) -> list[dict]:
    if c.tipo == "dias":
        return [{"valor": d, "rotulo": d} for d in config_tela.DIAS]
    return [{"valor": o, "rotulo": config_tela.ROTULO_OPCAO.get(o, o)} for o in c.opcoes]


def _visao(loja, slug: str, nivel: str | None = None) -> dict:
    """nivel (M10 OB1): só os campos daquele nível (a implantação guiada pede "essencial"). A versão continua
    sendo a do assunto INTEIRO: o salvar confere com todos os campos do assunto (o 409 do OPa não volta)."""
    assunto = _assunto(slug)
    todos = _campos(slug)
    campos = [c for c in todos if nivel is None or config_tela.nivel(c.chave) == nivel]
    faltam = config_tela.chaves_a_confirmar(loja)
    desfazer = None if slug in SEM_DESFAZER else config_assunto.o_que_desfazer(loja.id, assunto)
    ultima = None if slug in SEM_DESFAZER else config_assunto.ultima_alteracao(loja.id, assunto)
    return {
        "slug": slug, "titulo": TITULOS.get(assunto, assunto),
        "nota": {"dados": NOTA_DADOS, "regras": NOTA_REGRAS}.get(slug) or config_tela.NOTAS_ASSUNTO.get(assunto, ""),
        "texto_confirmar": (config_tela.texto_confirmar(assunto) if slug not in SEM_DESFAZER
                            else "Confirmado com a loja"),                       # M10 OB5: um texto só
        "versao": config_assunto.versao_do_assunto(loja.id, [c.chave for c in todos]),
        "aviso_avancado": config_tela.AVISO_AVANCADO,
        "ultima_alteracao": ultima,
        "a_confirmar": sum(1 for c in campos if c.chave in faltam),
        "campos": [{
            "chave": c.chave, "rotulo": c.rotulo, "tipo": c.tipo, "ajuda": c.ajuda,
            "padrao": config_tela.formatar(c, config_tela.padrao(c)),
            "opcoes": _opcoes(c), "valor": config_tela.valor_para_tela(loja, c),
            "exemplo": config_tela.exemplo(c),
            "a_confirmar": c.chave in faltam, "so_operador": c.dono == "operador", "grupo": c.grupo,
            "nivel": config_tela.nivel(c.chave), "personalizado": config_tela.personalizado(loja, c),
            "valor_padrao": config_tela.para_tela(c, config_tela.padrao(c)),
        } for c in campos],
        "pode_desfazer": slug not in SEM_DESFAZER,
        "desfazer": ({"quem": desfazer["quem"], "quando": desfazer["quando"],
                      "itens": [{k: i[k] for k in ("rotulo", "agora", "volta_para")} for i in desfazer["itens"]]}
                     if desfazer else None),
    }


def _erro_de_config(erro: ConfigInvalida) -> ErroApi:
    campos = {}
    for mensagem in erro.erros:
        chave, _, resto = mensagem.partition(":")
        if chave in config_tela.ROTULO:
            campos[chave] = resto.strip()
    textos = [config_tela.traduzir_erro(m) for m in erro.erros]
    return ErroApi("recusado", campos=campos or None, mensagem=" ".join(textos))


@router.get("/lojas/{loja_id}/configuracao")
def assuntos(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    faltam = config_tela.chaves_a_confirmar(loja)
    saida = []
    for slug, assunto in SLUGS.items():
        if slug in FORA_DA_CONFIGURACAO:
            continue
        saida.append({"slug": slug, "titulo": TITULOS.get(assunto, assunto),
                      "a_confirmar": sum(1 for c in _campos(slug) if c.chave in faltam)})
    return {"nome": loja.nome, "assuntos": saida}


@router.get("/lojas/{loja_id}/configuracao/{slug}")
def ver_assunto(loja_id: int, slug: str, nivel: str | None = None, sessao: dict = Depends(operador_logado)):
    return _visao(loja_do_endereco(loja_id), slug, _nivel_valido(nivel))


def _nivel_valido(nivel: str | None) -> str | None:
    if nivel is not None and nivel not in config_tela.NIVEIS:
        raise ErroApi("invalido", campos={"nivel": "Use essencial, quando_pede ou avancado."})
    return nivel


@router.put("/lojas/{loja_id}/configuracao/{slug}")
def salvar(loja_id: int, slug: str, entrada: Salvar, nivel: str | None = None,
           sessao: dict = Depends(exigir_csrf)):
    nivel = _nivel_valido(nivel)
    loja = loja_do_endereco(loja_id)
    _assunto(slug)
    permitidas = {c.chave for c in _campos(slug)}
    fora = sorted(set(entrada.valores) - permitidas)
    if fora:
        raise ErroApi("invalido", campos={c: "Este campo não é deste assunto." for c in fora})
    mudancas, erros = config_tela.mudancas_da_tela(loja, entrada.valores, entrada.confirmar)
    if erros:
        raise ErroApi("recusado", mensagem=" ".join(erros),
                      campos={c.chave: e.split(":", 1)[-1].strip() for e in erros for c in _campos(slug)
                              if e.startswith(c.rotulo + ":")} or None)
    aviso = config_tela.aviso_ao_salvar(entrada.valores, mudancas, entrada.confirmar)   # Correções 1 (B7)
    if not mudancas:
        saida = {**_visao(loja, slug, nivel), "mensagem": "Nada mudou neste assunto."}
        return {**saida, "aviso": aviso} if aviso else saida

    def gravar(atual):
        # OPa: a versão conferida é a do assunto; a da loja só trava a gravação (relida a cada tentativa)
        novas, _ = config_tela.mudancas_da_tela(atual, entrada.valores, entrada.confirmar)
        if novas:
            salvar_config(atual.id, novas, sessao["nome"], papel="operador", versao_esperada=atual.versao_config)
        return novas

    with ator(sessao):
        try:
            mudancas = config_assunto.gravar_no_assunto(loja.id, permitidas, entrada.versao, gravar)
        except ConflitoDeVersao:
            raise ErroApi("conflito", mensagem=CONFLITO) from None
        except ConfigInvalida as erro:
            raise _erro_de_config(erro) from None
    if not mudancas:
        return {**_visao(carregar_loja(loja.id), slug, nivel), "mensagem": "Nada mudou neste assunto."}
    saida = {**_visao(carregar_loja(loja.id), slug, nivel), "mensagem": f"{len(mudancas)} valor(es) salvo(s)."}
    return {**saida, "aviso": aviso} if aviso else saida


@router.post("/lojas/{loja_id}/configuracao/{slug}/desfazer")
def desfazer(loja_id: int, slug: str, entrada: Desfazer, nivel: str | None = None,
             sessao: dict = Depends(exigir_csrf)):
    nivel = _nivel_valido(nivel)
    loja = loja_do_endereco(loja_id)
    assunto = _assunto(slug)
    if slug in SEM_DESFAZER:
        raise ErroApi("recusado", mensagem="Este assunto não tem Desfazer.")
    with ator(sessao):
        try:
            config_assunto.gravar_no_assunto(
                loja.id, [c.chave for c in _campos(slug)], entrada.versao,
                lambda atual: config_assunto.desfazer_ultima(atual.id, assunto, sessao["nome"], "operador",
                                                             versao_esperada=atual.versao_config))
        except (config_assunto.NadaParaDesfazer, config_assunto.DesfazerRecusado) as erro:
            raise recusado(erro) from None
        except ConflitoDeVersao:
            raise ErroApi("conflito", mensagem=CONFLITO) from None
        except ConfigInvalida as erro:
            raise _erro_de_config(erro) from None
    return {**_visao(carregar_loja(loja.id), slug, nivel), "mensagem": "Última alteração desfeita."}


@router.put("/lojas/{loja_id}/nome")
def renomear(loja_id: int, entrada: Nome, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    with ator(sessao):
        try:
            mudou = renomear_loja(loja.id, entrada.nome)
        except ValueError as erro:
            raise ErroApi("recusado", campos={"nome": f"Nome da loja: {erro}"}, mensagem=f"Nome da loja: {erro}") from None
    return {"nome": carregar_loja(loja.id).nome, "mensagem": "Nome da loja salvo." if mudou else "Nada mudou."}


def _passos(loja_id: int) -> dict:
    return {"passos": [{k: p[k] for k in ("id", "nome", "prazo", "ligado", "acao", "agendados")}
                       for p in regua.passos_para_tela(loja_id)]}


@router.get("/lojas/{loja_id}/regua")
def ver_regua(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _passos(loja_do_endereco(loja_id).id)


@router.put("/lojas/{loja_id}/regua/{passo_id}")
def ligar_passo(loja_id: int, passo_id: int, entrada: Passo, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    if passo_id not in {p["id"] for p in regua.passos_para_tela(loja.id)}:
        raise ErroApi("nao_encontrado", mensagem="Passo não encontrado.")
    with ator(sessao):
        cancelados = regua.ligar_passo(loja.id, passo_id, entrada.ligado)
    texto = "Passo ligado." if entrada.ligado else (
        f"Passo desligado. {cancelados} envio(s) agendado(s) cancelado(s)." if cancelados else "Passo desligado.")
    return {**_passos(loja.id), "mensagem": texto}
