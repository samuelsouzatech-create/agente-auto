"""
Instagram (OP4): a tela própria do Instagram no painel do operador. Situação da conta e do webhook, comentários
tratados, posts e o item do catálogo que cada legenda cita (com "testar uma legenda"), clientes juntados entre
Instagram e WhatsApp e pedidos de exclusão de dados. Só leitura (app/instagram_painel); a configuração dos
comentários é o assunto "instagram" da Configuração (rotas_config), salvo com a mesma regra das outras.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from app.entrada_estrita import EntradaEstrita

from app import instagram_painel as ip
from app.api_operador.comum import loja_do_endereco
from app.api_operador.dependencias import exigir_csrf, operador_logado

router = APIRouter(tags=["Instagram"])
PRECISA_DA_CONTA = ("Para funcionar de verdade falta a conta da Meta: o app aprovado, a conta da loja ligada e o "
                    "endereço do webhook cadastrado lá. Até lá, tudo aqui foi testado com um servidor falso da Meta.")


class Legenda(EntradaEstrita):
    legenda: str = ""


@router.get("/lojas/{loja_id}/instagram")
def situacao(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    return {**ip.situacao(loja.id), "precisa_da_conta": PRECISA_DA_CONTA}


@router.get("/lojas/{loja_id}/instagram/comentarios")
def comentarios(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    return {"comentarios": ip.comentarios(loja.id), "limite": ip.LIMITE_DA_TELA}


@router.get("/lojas/{loja_id}/instagram/posts")
def posts(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    return {"posts": ip.posts(loja.id),
            "como_funciona": ("O assistente lê a legenda do post e procura no estoque. Se a legenda cita exatamente "
                              "um item, a resposta privada cita esse item (sem preço). Para ligar um post a um item, "
                              "escreva o nome do item na legenda do post.")}


@router.post("/lojas/{loja_id}/instagram/posts/testar")
def testar(loja_id: int, entrada: Legenda, sessao: dict = Depends(exigir_csrf)):
    loja = loja_do_endereco(loja_id)
    return ip.testar_legenda(loja.id, entrada.legenda)


@router.get("/lojas/{loja_id}/instagram/clientes-juntados")
def juntados(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    return {"clientes": ip.clientes_juntados(loja.id)}


@router.get("/lojas/{loja_id}/instagram/pedidos-de-exclusao")
def exclusao(loja_id: int, sessao: dict = Depends(operador_logado)):
    loja = loja_do_endereco(loja_id)
    return {"pedidos": ip.pedidos_de_exclusao(loja.id),
            "como_funciona": ("Quando a pessoa pede pela Meta para apagar os dados, o Léo apaga tudo dela nesta loja "
                              "na hora e mostra este código para ela conferir. Nenhum dado pessoal fica aqui.")}
