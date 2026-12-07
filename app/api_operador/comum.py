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


def para_tela(loja: Loja, valor):
    """Valor de app/ -> JSON para a tela: horário (datetime) vira texto no fuso da loja, data vira dd/mm/aaaa,
    Decimal vira número, tupla e conjunto viram lista. Recursivo."""
    from datetime import date, datetime
    from decimal import Decimal
    if isinstance(valor, datetime):
        return quando(loja, valor)
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, dict):
        return {str(k): para_tela(loja, v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [para_tela(loja, v) for v in valor]
    return valor


def item_do_ramo(loja: Loja) -> dict:
    """O cadastro do item do ramo da loja (segmentos/<ramo>/cadastro.py): nome e campos do formulário."""
    from app.segmentos import gancho, ramo_da_loja
    ramo = ramo_da_loja(loja)
    campos = gancho(ramo, "cadastro", "CAMPOS") or ()
    singular, plural = gancho(ramo, "cadastro", "ITEM") or ("item", "itens")
    return {"singular": singular, "plural": plural, "vazio": dict(gancho(ramo, "cadastro", "VAZIO") or {}),
            "campos": [{"campo": c, "rotulo": r, "tipo": t, "opcoes": list(o), "obrigatorio": bool(ob)}
                       for c, r, t, o, ob in campos]}


HORAS = ("quando", "criado_em", "atualizado_em", "em", "desfeita_em", "agendado_para", "enviado_em", "ultima")


def com_horas(loja: Loja, valor, chaves=HORAS):
    """Como para_tela, e as chaves de horário conhecidas (texto do banco ou datetime) viram texto no fuso da loja."""
    if isinstance(valor, dict):
        return {str(k): (quando(loja, v) if k in chaves and v and not isinstance(v, (dict, list)) and
                         _parece_hora(v) else com_horas(loja, v, chaves)) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [com_horas(loja, v, chaves) for v in valor]
    return para_tela(loja, valor)


def _parece_hora(v) -> bool:
    from datetime import datetime
    if isinstance(v, datetime):
        return True
    texto = str(v)
    return len(texto) >= 16 and texto[4] == "-" and texto[7] == "-"
