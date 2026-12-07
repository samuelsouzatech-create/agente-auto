"""Ajudas das rotas do operador: achar a loja do endereço (404 se não existe) e escrever horário em texto."""
from __future__ import annotations

from app.apresentacao import horario_para_tela
from app.api_operador.erros import ErroApi
from app.lojas import Loja, LojaNaoEncontrada, carregar_loja


def loja_do_endereco(loja_id: int) -> Loja:
    try:
        return carregar_loja(int(loja_id))
    except (LojaNaoEncontrada, ValueError):
        raise ErroApi("nao_encontrado", mensagem="Loja não encontrada.") from None


def quando(loja: Loja, valor) -> str | None:
    """Horário do banco -> texto no fuso da loja ("hoje 21:40"); None se vazio."""
    return horario_para_tela(loja, valor) if valor else None


def numeros(r: dict) -> dict:
    """Os números de app/painel_leitura.resultado_do_periodo que o Resumo mostra."""
    return {"conversas": int(r["conversas_atendidas"]), "passados_ao_vendedor": int(r["passados_ao_vendedor"]),
            "visitas_marcadas": int(r["visitas_marcadas"]), "vendas_registradas": int(r["vendas_registradas"])}
