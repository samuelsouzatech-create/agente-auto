"""
Ver como a loja (OP3). As mesmas funções de paginas/operador/ver_como.py: Atender (conversas, histórico, cartão
do cliente, assumir, devolver ao assistente, responder pelo número da loja, registrar venda), Leads, Resultado e
Acompanhamento (pausar e retomar os envios, a fila, "Não enviar", "Não procurar mais" e Desfazer, quem pausou).

Loja em teste: o operador age por ela; tudo vai ao Registro com o nome dele e o papel de operador. Loja no ar: só
leitura, menos pausar e retomar. A regra NÃO fica aqui: app/permissoes.py recusa a ação mesmo chamada direto
(a resposta traz o motivo); a API só diz à tela o que pode ("pode_agir") para ela esconder os botões.
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import bloqueios, pausa
from app import painel_envios as pe
from app.api_operador.comum import loja_do_endereco, quando
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.apresentacao import data_para_tela, nomes_dos_clientes
from app.envio_painel import CANAIS_COM_ENVIO, EnvioRecusado, enviar_pelo_painel
from app.estoque_conhecimento import estoque_da_loja
from app.handoff import assumir_conversa, devolver_ao_agente
from app.mensagens import historico_do_lead
from app.painel_leitura import (ORDEM_DAS_ETAPAS, ROTULOS_ETAPA, cartao_do_lead, etapas_dos_leads,
                                resultado_do_periodo)
from app.permissoes import AcaoNaoPermitida
from app.relogio import agora_utc, dia_local
from app.vendas import FORMAS, VendaInvalida, registrar_venda, vendas_do_lead
from app.ver_como import conversas_para_atender, situacao_para_tela

router = APIRouter(tags=["Ver como a loja"])
ERROS_DA_ACAO = (AcaoNaoPermitida, VendaInvalida, EnvioRecusado, bloqueios.BloqueioInvalido, pausa.PausaInvalida)
CAMPOS_DO_CARTAO = (("Telefone", "telefone"), ("Origem", "origem"), ("Interesse", "carro"),
                    ("Pagamento", "pagamento"), ("Troca", "troca"), ("Prazo", "prazo"), ("Visita", "visita"),
                    ("Motivo do chamado", "motivo_do_chamado"), ("Percebido na conversa", "etiqueta"))
FORMAS_ROTULO = {"avista": "À vista", "financiado": "Financiado"}


def _rotulo_do_estado(estado: str, agente: str) -> str:
    """O rótulo do estado sem o ícone do Streamlit (L10: sem emoji no que vai à tela)."""
    return {"ativo": f"{agente} atendendo", "aguardando_humano": "Esperando vendedor",
            "humano_assumiu": "Com vendedor"}.get(estado, estado)


class Texto(EntradaEstrita):
    texto: str = ""


class Venda(EntradaEstrita):
    item_id: int
    data_venda: str
    forma: str
    meses: int = 0


class Motivo(EntradaEstrita):
    motivo: str = ""


class Bloqueio(EntradaEstrita):
    lead_id: str
    tipo: str
    passo: int | None = None
    todos: bool = False


def _agir(sessao, acao):
    with ator(sessao):
        try:
            return acao()
        except ERROS_DA_ACAO as erro:
            raise recusado(erro) from None


def _situacao(loja) -> dict:
    s = situacao_para_tela(loja.id)
    agente = loja.get("nome_agente", "Léo")
    texto = (f"Loja {s['rotulo']}: você pode agir por ela. Tudo o que fizer aqui fica no Registro como feito pelo "
             "operador." if s["pode_agir"] else
             f"Loja {s['rotulo']}: esta tela é só para ver. Quem atende é a equipe da loja. Pausar os envios "
             "continua liberado.")
    return {"rotulo": s["rotulo"], "pode_agir": bool(s["pode_agir"]), "texto": texto, "agente": agente}


# ------------------------------------------------------------ Atender

@router.get("/lojas/{loja_id}/ver-como/conversas")
def conversas(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    lista = conversas_para_atender(loja.id)
    return {
        "situacao": _situacao(loja),
        "numeros": {"esperando": sum(c["estado"] == "aguardando_humano" for c in lista),
                    "com_vendedor": sum(c["estado"] == "humano_assumiu" for c in lista), "conversas": len(lista)},
        "conversas": [{"lead_id": str(c["lead_id"]), "nome": c["nome"], "origem": c["origem"],
                       "estado": c["estado"], "estado_rotulo": _rotulo_do_estado(c["estado"], loja.get("nome_agente", "Léo")),
                       "vendedor": c["vendedor"], "motivo": c["motivo"], "ultima": c["ultima"]} for c in lista],
    }


def _conversa(loja, lead_id: str, operador: str) -> dict:
    lista = {str(c["lead_id"]): c for c in conversas_para_atender(loja.id)}
    c = lista.get(str(lead_id))
    if c is None:
        raise ErroApi("nao_encontrado", mensagem="Conversa não encontrada nesta loja.")
    situacao = _situacao(loja)
    cartao = cartao_do_lead(loja.id, c["lead_id"])
    if c["estado"] != "humano_assumiu":
        responder = f"Para escrever ao cliente, assuma a conversa. O {situacao['agente']} fica em silêncio enquanto isso."
    elif c["vendedor"] and c["vendedor"] != operador:
        responder = f"Esta conversa está com {c['vendedor']}. Só quem assumiu responde."
    elif c["canal"] not in CANAIS_COM_ENVIO:
        responder = "O simulador não recebe mensagens do painel. Para testar a resposta, use o Telegram."
    else:
        responder = ""
    return {
        "situacao": situacao,
        "conversa": {"lead_id": str(c["lead_id"]), "nome": c["nome"], "origem": c["origem"], "estado": c["estado"],
                     "estado_rotulo": _rotulo_do_estado(c["estado"], situacao["agente"]), "vendedor": c["vendedor"], "ultima": c["ultima"]},
        "mensagens": [{"de": m["direcao"], "autor": m.get("autor") or "", "texto": m["conteudo"],
                       "quando": quando(loja, m.get("criado_em") or m.get("quando"))}
                      for m in historico_do_lead(c["lead_id"], loja_id=loja.id)],
        "cartao": {"nome": cartao["nome"], "etapa": cartao["etapa_rotulo"], "proximo_passo": cartao["proximo_passo"],
                   "campos": [{"rotulo": r, "valor": str(cartao[k])} for r, k in CAMPOS_DO_CARTAO if cartao.get(k)],
                   "compras": [f"Comprou {v['carro'] or 'um item'} em {data_para_tela(v['data_venda'])}"
                               for v in vendas_do_lead(loja.id, c["lead_id"])]},
        "pode_responder": situacao["pode_agir"] and not responder, "por_que_nao_responde": responder,
        "itens_para_venda": [{"id": i["id"], "nome": i["titulo"]}
                             for i in estoque_da_loja(loja.id, incluir_vendidos=False)],
        "formas": [{"valor": f, "rotulo": FORMAS_ROTULO.get(f, f)} for f in FORMAS],
        "hoje": dia_local(loja, agora_utc()).isoformat(),
    }


@router.get("/lojas/{loja_id}/ver-como/conversas/{lead_id}")
def conversa(loja_id: int, lead_id: str, sessao: dict = Depends(operador_logado)):
    return _conversa(loja_do_endereco(loja_id), lead_id, sessao["nome"])


@router.post("/lojas/{loja_id}/ver-como/conversas/{lead_id}/assumir")
def assumir(loja_id: int, lead_id: str, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    c = _conversa(loja, lead_id, sessao["nome"])["conversa"]
    texto = _agir(sessao, lambda: assumir_conversa(c["lead_id"], sessao["nome"], loja.id))
    return {**_conversa(loja, lead_id, sessao["nome"]), "mensagem": str(texto or "Conversa assumida.")}


@router.post("/lojas/{loja_id}/ver-como/conversas/{lead_id}/devolver")
def devolver(loja_id: int, lead_id: str, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    c = _conversa(loja, lead_id, sessao["nome"])["conversa"]
    texto = _agir(sessao, lambda: devolver_ao_agente(c["lead_id"], loja.id))
    return {**_conversa(loja, lead_id, sessao["nome"]), "mensagem": str(texto or "Conversa devolvida.")}


@router.post("/lojas/{loja_id}/ver-como/conversas/{lead_id}/responder")
def responder(loja_id: int, lead_id: str, entrada: Texto, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    atual = _conversa(loja, lead_id, sessao["nome"])
    canal = next(c["canal"] for c in conversas_para_atender(loja.id) if str(c["lead_id"]) == str(lead_id))
    _agir(sessao, lambda: enviar_pelo_painel(loja.id, canal, atual["conversa"]["lead_id"], entrada.texto,
                                             sessao["nome"]))
    return {**_conversa(loja, lead_id, sessao["nome"]), "mensagem": "Mensagem enviada."}


@router.post("/lojas/{loja_id}/ver-como/conversas/{lead_id}/venda", status_code=201)
def venda(loja_id: int, lead_id: str, entrada: Venda, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    atual = _conversa(loja, lead_id, sessao["nome"])
    try:
        dia = date.fromisoformat(entrada.data_venda)
    except ValueError:
        raise ErroApi("invalido", campos={"data_venda": "Escolha a data da venda."}) from None
    r = _agir(sessao, lambda: registrar_venda(loja.id, atual["conversa"]["lead_id"], entrada.item_id, dia,
                                              entrada.forma, meses_financiamento=entrada.meses or None,
                                              vendedor=sessao["nome"]))
    return {**_conversa(loja, lead_id, sessao["nome"]), "mensagem": f"Venda registrada: {r['carro']}."}


# ------------------------------------------------------------ Leads e Resultado

@router.get("/lojas/{loja_id}/ver-como/leads")
def leads(loja_id: int, dias: int = 30, busca: str = "", sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    if dias not in (7, 30, 90):
        raise ErroApi("invalido", campos={"dias": "Use 7, 30 ou 90 dias."})
    lista = etapas_dos_leads(loja.id, dias, busca.strip() or None)
    contagem = {e: 0 for e in ORDEM_DAS_ETAPAS}
    for l in lista:
        contagem[l["etapa"]] += 1
    return {
        "agente": loja.get("nome_agente", "Léo"),
        "etapas": [{"etapa": e, "rotulo": ROTULOS_ETAPA[e], "total": contagem[e]} for e in ORDEM_DAS_ETAPAS],
        "leads": [{"cliente": l["nome"], "interesse": l["carro"] or "", "origem": l["origem"],
                   "ultimo_contato": l["ultimo_contato"], "etapa": l["etapa_rotulo"],
                   "proximo_passo": l["proximo_passo"]} for l in lista],
    }


@router.get("/lojas/{loja_id}/ver-como/resultado")
def resultado(loja_id: int, inicio: str = "", fim: str = "", sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    hoje = dia_local(loja, agora_utc())
    try:
        de = date.fromisoformat(inicio) if inicio else hoje - timedelta(days=29)
        ate = date.fromisoformat(fim) if fim else hoje
    except ValueError:
        raise ErroApi("invalido", campos={"periodo": "Use a data no formato AAAA-MM-DD."}) from None
    try:
        r = resultado_do_periodo(loja.id, de, ate)
    except ValueError as erro:
        raise recusado(erro) from None
    return {
        "inicio": r["inicio"], "fim": r["fim"], "dados_de_teste": bool(r["dados_de_teste"]),
        "contando_desde": quando(loja, r["contando_desde"]),
        "numeros": [{"rotulo": "Conversas atendidas", "valor": str(r["conversas_atendidas"])},
                    {"rotulo": "Chegaram fora do horário", "valor": str(r["fora_do_horario"])},
                    {"rotulo": "Primeira resposta (média)", "valor": r["primeira_resposta_texto"]},
                    {"rotulo": "Até o vendedor assumir (média)", "valor": r["ate_vendedor_assumir_texto"]},
                    {"rotulo": "Passados ao vendedor", "valor": str(r["passados_ao_vendedor"])},
                    {"rotulo": "Visitas marcadas", "valor": str(r["visitas_marcadas"])},
                    {"rotulo": "Vendas registradas", "valor": str(r["vendas_registradas"])}],
        "funil": [{"rotulo": x["rotulo"], "total": x["total"]} for x in r["funil"]],
        "por_dia": [{"dia": x["dia_texto"], "no_horario": x["no_horario"], "fora_do_horario": x["fora_do_horario"]}
                    for x in r["por_dia"]],
    }


# ------------------------------------------------------------ Acompanhamento

def _acompanhamento(loja) -> dict:
    s = pausa.situacao(loja.id)
    itens = pe.fila(loja.id, agora_utc())
    nomes = nomes_dos_clientes(loja.id, [i["lead_id"] for i in itens])
    ativos = bloqueios.listar_ativos(loja.id)
    nomes_b = nomes_dos_clientes(loja.id, [b["lead_id"] for b in ativos])
    return {
        "situacao": _situacao(loja),
        "pausa": {"pausado": bool(s["pausado"]),
                  "texto": (f"Envios pausados por {s['usuario']} ({pausa.ROTULOS_PAPEL.get(s['papel'], s['papel'])})"
                            f" · {quando(loja, s['em'])}" + (f" — {s['motivo']}" if s.get("motivo") else ""))
                  if s["pausado"] else ""},
        "fila": [{"lead_id": str(i["lead_id"]), "tipo": i["tipo"], "tipo_rotulo": pe.TIPOS[i["tipo"]],
                  "passo": i["passo"], "cliente": nomes.get(str(i["lead_id"]), "—"),
                  "quando": "—" if i.get("bloqueio") else (quando(loja, i["quando"]) if i["quando"]
                                                         else "na próxima rodada"),
                  "situacao": "Não será enviada" if i.get("bloqueio") else i["situacao"],
                  "detalhe": i["detalhe"], "bloqueada": bool(i.get("bloqueio"))} for i in itens],
        "marcados": [{"id": b["id"], "cliente": nomes_b.get(str(b["lead_id"]), "—"), "o_que": bloqueios.descricao(b),
                      "quem": b["criado_por"], "quando": quando(loja, b["criado_em"])} for b in ativos],
        "pausas": [{"quando": quando(loja, p["criado_em"]), "acao": "Pausou" if p["acao"] == "pausar" else "Retomou",
                    "quem": p["usuario"], "papel": pausa.ROTULOS_PAPEL.get(p["papel"], p["papel"]),
                    "motivo": p["motivo"] or ""} for p in pausa.historico(loja.id)],
    }


@router.get("/lojas/{loja_id}/ver-como/acompanhamento")
def acompanhamento(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _acompanhamento(loja_do_endereco(loja_id))


@router.post("/lojas/{loja_id}/ver-como/pausar")
def pausar(loja_id: int, entrada: Motivo, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    _agir(sessao, lambda: pausa.pausar(loja.id, usuario=sessao["nome"], papel="operador", motivo=entrada.motivo))
    return {**_acompanhamento(loja), "mensagem": "Envios pausados. O atendimento de quem escreve continua normal."}


@router.post("/lojas/{loja_id}/ver-como/retomar")
def retomar(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    r = _agir(sessao, lambda: pausa.retomar(loja.id, usuario=sessao["nome"], papel="operador"))
    texto = (f"Envios retomados. {r['cancelados']} passo(s) de pós-venda que venceram durante a pausa foram "
             "cancelados." if r.get("cancelados") else "Envios retomados.")
    return {**_acompanhamento(loja), "mensagem": texto}


@router.post("/lojas/{loja_id}/ver-como/bloqueios", status_code=201)
def bloquear(loja_id: int, entrada: Bloqueio, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    tipo, passo = ("todos", None) if entrada.todos else (entrada.tipo, entrada.passo)
    _agir(sessao, lambda: bloqueios.bloquear(loja.id, entrada.lead_id, tipo, passo, sessao["nome"]))
    texto = ("Marcado. A loja não procura mais este cliente até alguém desfazer." if entrada.todos
             else "Marcado. Essa mensagem não sai até alguém desfazer.")
    return {**_acompanhamento(loja), "mensagem": texto}


@router.post("/lojas/{loja_id}/ver-como/bloqueios/{bloqueio_id}/desfazer")
def desfazer_bloqueio(loja_id: int, bloqueio_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    feito = _agir(sessao, lambda: bloqueios.desfazer(loja.id, bloqueio_id, sessao["nome"]))
    return {**_acompanhamento(loja), "mensagem": ("Desfeito. Se ainda valer, a mensagem sai na próxima rodada."
                                                  if feito else "Isso já tinha sido desfeito.")}
