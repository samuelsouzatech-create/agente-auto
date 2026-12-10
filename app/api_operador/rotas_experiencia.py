"""
Período de experiência (OP5, decisões D7 e D8). A regra fica em app/experiencia.py (só o operador; cada escolha
vai ao Registro); o relatório em app/experiencia_relatorio.py (números reais, com a fonte; "não medido" quando
não dá para medir). O que fica ligado durante a experiência é o assunto "experiencia" da Configuração.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import experiencia as ex
from app.api_operador.comum import loja_do_endereco
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import recusado
from app.estado_loja import SoOperador
from app.lojas import carregar_loja
from app.relogio import hora_local

router = APIRouter(tags=["Experiência"])
COMO_FUNCIONA = ("Na experiência a loja atende clientes de verdade. Ficam ligados a cutucada e o 1º toque; os outros "
                 "toques, a reativação e o pós-venda ficam desligados (dá para mudar em \"O que fica ligado\"). Você "
                 "recebe aviso 3 dias antes, 1 dia antes e no último dia. Depois disso a loja fica como experiência "
                 "vencida até você escolher: converter em cliente, prorrogar ou encerrar.")
ENCERRAR = ("Encerrar pausa os envios automáticos agora e desliga o atendimento na hora escolhida. As conversas que "
            "tiveram resposta nas últimas 2 horas continuam até acabar.")


class Iniciar(EntradaEstrita):
    dias: int | None = None


class Prorrogar(EntradaEstrita):
    dias: int = 0


class Encerrar(EntradaEstrita):
    dia: str = ""
    hora: str = ""


def _tela(loja_id: int) -> dict:
    s = ex.situacao(loja_id)
    loja = carregar_loja(loja_id)
    situacao = None
    if s is not None:
        situacao = {"estado": s["estado"], "rotulo": s["rotulo"], "texto": s["texto"], "aviso": s["aviso"],
                    "dia": s["dia"], "dias": s["dias"], "faltam": s["faltam"],
                    "inicio": s["inicio"].strftime("%d/%m/%Y"), "ultimo_dia": s["ultimo_dia"].strftime("%d/%m/%Y"),
                    "desliga_em": (hora_local(loja, s["encerrar_em"]).strftime("%d/%m/%Y %H:%M")
                                   if s["encerrar_em"] else None),
                    "atendimento_desligado": s["atendimento_desligado"],
                    "pode_escolher": s["estado"] in (ex.EM_ANDAMENTO, ex.VENCIDA)}
    return {"situacao": situacao, "dias_padrao": int(loja.get("experiencia.dias_padrao") or 14),
            "como_funciona": COMO_FUNCIONA, "encerrar_explica": ENCERRAR}


def _agir(sessao: dict, loja_id: int, acao) -> dict:
    with ator(sessao):
        try:
            acao()
        except (ex.ExperienciaInvalida, SoOperador, ValueError) as erro:
            raise recusado(erro) from None
    return _tela(loja_id)


@router.get("/lojas/{loja_id}/experiencia")
def ver(loja_id: int, sessao: dict = Depends(operador_logado)):
    return _tela(loja_do_endereco(loja_id).id)


@router.post("/lojas/{loja_id}/experiencia/iniciar")
def iniciar(loja_id: int, entrada: Iniciar, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return _agir(sessao, loja.id, lambda: ex.iniciar(loja.id, dias=entrada.dias))


@router.post("/lojas/{loja_id}/experiencia/prorrogar")
def prorrogar(loja_id: int, entrada: Prorrogar, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return _agir(sessao, loja.id, lambda: ex.prorrogar(loja.id, entrada.dias))


@router.post("/lojas/{loja_id}/experiencia/converter")
def converter(loja_id: int, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return _agir(sessao, loja.id, lambda: ex.converter(loja.id))


@router.post("/lojas/{loja_id}/experiencia/encerrar")
def encerrar(loja_id: int, entrada: Encerrar, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return _agir(sessao, loja.id,
                 lambda: ex.encerrar(loja.id, ex.hora_da_loja_para_utc(loja.id, entrada.dia, entrada.hora)))


@router.get("/lojas/{loja_id}/experiencia/relatorio")
def relatorio(loja_id: int, sessao: dict = Depends(operador_logado)):
    from app.experiencia_relatorio import relatorio as montar
    loja = loja_do_endereco(loja_id)
    r = montar(loja.id)
    if r is None:
        from app.api_operador.erros import ErroApi
        raise ErroApi("nao_encontrado", mensagem="Esta loja não teve período de experiência.")
    return r
