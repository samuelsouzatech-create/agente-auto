"""
Lojas (OP2): nova loja, ficha da loja, Resumo e reiniciar a demo.
Chamam as mesmas funções do Streamlit (operador.py "Nova loja", paginas/operador/resumo.py).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import equipe_canais, implantacao_guiada, lojas_admin, modo_envio, recebidas, resumo_loja
from app.api_operador.comum import loja_do_endereco, numeros, quando
from app.api_operador.dependencias import ator, exigir_csrf, operador_logado
from app.api_operador.erros import ErroApi, recusado
from app.apresentacao import nome_do_canal
from app.estado_loja import ROTULOS, SoOperador, situacao_da_loja
from app.segmentos import segmentos_disponiveis
from app.telefone import formatar_telefone_br

router = APIRouter(tags=["Lojas"])


class NovaLoja(EntradaEstrita):
    nome: str = ""
    cidade: str = ""
    fuso: str = ""
    segmento: str = ""


class Confirmacao(EntradaEstrita):
    confirmar: bool = False


def _situacao(loja) -> dict:
    from app.linha_da_loja import linha_da_loja       # M10 (OB2): a mesma linha da lista e da Visão geral
    s = situacao_da_loja(loja.id)
    linha = linha_da_loja(loja)
    if not loja.ativo:
        return {"situacao": "desativada", "situacao_rotulo": "Desativada", "linha": linha}
    return {"situacao": s["estado"], "situacao_rotulo": ROTULOS.get(s["estado"], s["estado"]), "linha": linha}


@router.get("/opcoes/nova-loja")
def opcoes_nova_loja(sessao: dict = Depends(operador_logado)):
    return {"fusos": [{"valor": v, "rotulo": r} for v, r in lojas_admin.FUSOS_DO_BRASIL.items()],
            "fuso_padrao": lojas_admin.FUSO_PADRAO,
            "segmentos": [{"valor": s, "rotulo": lojas_admin.rotulo_segmento(s)} for s in segmentos_disponiveis()]}


@router.post("/lojas", status_code=201)
def nova_loja(entrada: NovaLoja, sessao: dict = Depends(exigir_csrf)):
    with ator(sessao):
        try:
            novo = lojas_admin.criar_loja(entrada.nome, entrada.cidade, entrada.fuso, entrada.segmento)
        except lojas_admin.LojaInvalida as erro:
            campos = {}
            for texto in erro.erros:
                rotulo = texto.split(":", 1)[0]
                chave = {"Nome da loja": "nome", "Cidade": "cidade", "Fuso horário": "fuso",
                         "Segmento": "segmento"}.get(rotulo, "corpo")
                campos[chave] = texto.split(":", 1)[-1].strip().capitalize()
            raise ErroApi("recusado", campos=campos, mensagem="Confira os campos destacados.") from None
        except SoOperador as erro:
            raise recusado(erro) from None
    return {"loja_id": novo}


@router.get("/lojas/{loja_id}")
def ficha_da_loja(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    s = situacao_da_loja(loja.id)
    guiada = implantacao_guiada.implantacao_guiada(loja.id)
    hoje_mes = resumo_loja.resumo_hoje_e_mes(loja.id)
    return {
        "loja_id": loja.id, "nome": loja.nome, "ativa": bool(loja.ativo), **_situacao(loja),
        "segmento_rotulo": lojas_admin.rotulo_segmento(loja.segmento), "cidade": loja.get("cidade") or "",
        "no_ar_desde": quando(loja, s["no_ar_em"]),
        "implantacao": {"feitos": guiada["feitos"], "total": guiada["total"],
                        "obrigatorios_faltando": guiada["obrigatorios_faltando"],
                        "pode_colocar_no_ar": guiada["pode_colocar_no_ar"]},
        "equipe": equipe_canais.resumo_da_equipe(loja.id),
        "canais": [{"nome": c["nome"], "ativo": c["ativo"], "chave_texto": c["chave_texto"]}
                   for c in equipe_canais.canais_da_loja(loja.id)],
        "numeros": {"hoje": numeros(hoje_mes["hoje"]), "mes": numeros(hoje_mes["mes"])},
        "demo": bool(loja.get("demo")),
    }


@router.get("/lojas/{loja_id}/resumo")
def resumo(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    hoje_mes = resumo_loja.resumo_hoje_e_mes(loja.id)
    chave = modo_envio.chave_geral_na_tela()
    return {
        **_situacao(loja),
        "chave_geral": {"texto": chave["texto"], "tudo_ligado": not chave["desligadas"]},
        "numeros": {"hoje": numeros(hoje_mes["hoje"]), "mes": numeros(hoje_mes["mes"])},
        "alertas": [{"nivel": "amarelo", "texto": a["texto"]} for a in resumo_loja.alertas_da_loja(loja.id)],
        "ultimas_mudancas": resumo_loja.ultimas_mudancas(loja.id),
        "sem_resposta": [{"quando": quando(loja, p["quando"]) or "", "canal": nome_do_canal(p["canal"]),
                          "cliente": formatar_telefone_br(p["lead_id"]) or "cliente"}
                         for p in recebidas.sem_resposta(loja.id)],
        "demo": bool(loja.get("demo")),
    }


@router.post("/lojas/{loja_id}/demo/reiniciar")
def reiniciar_demo(loja_id: int, entrada: Confirmacao, sessao: dict = Depends(exigir_csrf)):
    from app.demo import LojaNaoEDemo, reiniciar_demo as _reiniciar
    from app.pessoas_de_teste import LojaComCanalReal, criar_pessoas_de_teste
    loja = loja_do_endereco(loja_id)
    if not entrada.confirmar:
        raise ErroApi("recusado", mensagem="Marque que entendeu: as conversas desta demonstração serão apagadas.")
    with ator(sessao):
        try:
            _reiniciar(loja.id)
        except LojaNaoEDemo:
            raise ErroApi("recusado", mensagem="Esta loja não é de demonstração. Nada foi apagado.") from None
        try:
            pessoas = criar_pessoas_de_teste(loja.id, "Painel do operador (reiniciar demo)")
        except LojaComCanalReal:
            return {"mensagem": "A demo foi reiniciada, mas esta loja tem um canal real ligado: as pessoas de "
                                "teste não foram criadas.", "pessoas": []}
    return {"mensagem": "Demo reiniciada: a loja voltou ao estado inicial. Anote as senhas agora: elas não "
                        "aparecem de novo.",
            "pessoas": [{"nome": p["nome"], "email": p["email"], "senha": p["senha"]} for p in pessoas]}
