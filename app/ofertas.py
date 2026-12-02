"""
O que o Léo realmente faz, para a cutucada e os toques do remarketing (Maratona 6, RG3c).

Decisão do analista: a cutucada e os toques só oferecem o que existe. Ferramentas do pacote do ramo
(ferramentas.py do ramo) e do motor:
  consultar_estoque, detalhes_veiculo      tirar dúvidas do carro (estoque da loja)
  enviar_fotos (módulo fotos)              mandar fotos do depósito
  agendar_visita (módulo agendamento)      marcar visita ou test-drive
  simular_financiamento                    simulação de parcelas (só com a taxa CADASTRADA pela loja)
  registrar_troca                          anotar o carro da troca (quem avalia é a equipe)
  acionar_handoff                          passar à equipe (financiamento, avaliação da troca, etc.)

Proibido (não existe ferramenta): valor de avaliação do carro do cliente, reserva do carro, vídeo; e
simulação de parcelas quando a loja não cadastrou a taxa (o padrão do produto não é dado da loja).
Texto barrado aqui vai para o texto reserva (remarketing e cutucada). Sem IA, sem Streamlit.
"""
from __future__ import annotations

import re

_SIMULACAO = re.compile(r"(?i)\bsimula(?:r|[çc][ãa]o|[çc][õo]es)\b|\bparcel(?:a|as|inha|inhas|amento)\b")
_AVALIACAO = re.compile(r"(?i)\bavali(?:ar|a[çc][ãa]o|amos|arei|aremos|aria|e|o)\b")
_QUEM_AVALIA = re.compile(r"(?i)\b(?:equipe|vendedor|vendedora|avaliador|gerente|time)\b")
_VALOR_DA_TROCA = re.compile(
    r"(?i)\bquanto\s+(?:vale|paga|pagamos|pagaria|d[aá]\s+pra\s+pagar)"
    r"|\bvalor\s+(?:d[oa]\s+)?(?:seu|sua|teu|tua)\s+(?:carro|ve[ií]culo|usado|troca|moto)"
    r"|\bvalor\s+(?:de|da)\s+avalia")
_RESERVA = re.compile(
    r"(?i)\b(?:reservar|reservo|reservamos|reservando)\b"
    r"|\bdeix(?:ar|o|e|amos)\s+(?:ele\s+|o\s+carro\s+|o\s+\w+\s+)?reservad"
    r"|\bsegur(?:ar|o|amos)\s+(?:o\s+carro|ele|pra\s+voc|para\s+voc)")
_VIDEO = re.compile(r"(?i)\bv[ií]deos?\b")
_FOTO = re.compile(r"(?i)\b(?:mand|envi|mostr|pass)\w*\b[^.!?\n]{0,25}\bfotos?\b|\bfotos?\b[^.!?\n]{0,15}\b(?:mand|envi)\w*")
_AGENDA = re.compile(r"(?i)\b(?:marc|agend)\w*\b[^.!?\n]{0,40}\b(?:visita|test[\s-]?drive|hor[aá]rio)\b")


def _modulo(loja, nome: str) -> bool:
    if loja is None:
        return True                   # sem loja (teste do texto puro): não barra o que depende de módulo
    return bool(loja.get(f"modulos.{nome}", True))


def tem_simulacao(loja) -> bool:
    """A loja CADASTROU a taxa do financiamento? (o padrão do produto não conta: seria taxa inventada)."""
    if loja is None:
        return False
    marcado = getattr(loja, "simulacao_cadastrada", None)      # loja de mentira dos testes -m api
    if marcado is not None:
        return bool(marcado)
    from app.lojas import tem_valor_proprio
    try:
        return tem_valor_proprio(loja.id, "financiamento.taxa_mensal")
    except Exception:
        return False


# M7 (V1): "eu adianto a avaliação com a equipe" passa (a equipe vem logo DEPOIS do substantivo).
_EQUIPE_DEPOIS = re.compile(
    r"(?i)^\s*(?:\w+\s+){0,2}?(?:com|para|pra|pela|pelo|da|do)\s+(?:a\s+|o\s+|nossa\s+|nosso\s+)*"
    r"(?:equipe|vendedor|vendedora|avaliador|gerente|time)\b")
_SUBSTANTIVO = re.compile(r"(?i)^avalia[çc][ãa]o$")


def _leo_avalia(texto: str) -> bool:
    """"para eu fazer uma avaliação" barra; "para a equipe fazer a avaliação" passa.
    M7 (V1): "eu adianto a avaliação com a equipe" também passa (só o substantivo "avaliação" seguido
    de "com/para/pela a equipe"); o verbo ("eu avalio", "vou avaliar") continua barrado."""
    for m in _AVALIACAO.finditer(texto):
        if _QUEM_AVALIA.search(texto[max(0, m.start() - 45):m.start()]):
            continue
        if _SUBSTANTIVO.match(m.group(0)) and _EQUIPE_DEPOIS.search(texto[m.end():m.end() + 40]):
            continue
        return True
    return False


def oferta_proibida(texto, loja=None) -> str:
    """O motivo, se o texto oferece algo sem ferramenta ou sem dados da loja; "" se pode."""
    t = str(texto or "")
    if _SIMULACAO.search(t) and not tem_simulacao(loja):
        return "simulação sem a taxa cadastrada pela loja"
    if _leo_avalia(t) or _VALOR_DA_TROCA.search(t):
        return "o Léo não avalia o carro da troca (é a equipe)"
    if _RESERVA.search(t):
        return "reserva do carro (não existe)"
    if _VIDEO.search(t):
        return "vídeo (não existe)"
    if _FOTO.search(t) and not _modulo(loja, "fotos"):
        return "fotos (módulo desligado)"
    if _AGENDA.search(t) and not _modulo(loja, "agendamento"):
        return "agenda (módulo desligado)"
    return ""


def ofertas_permitidas(loja) -> list[str]:
    pode = ["tirar dúvidas sobre o carro"]
    if _modulo(loja, "fotos"):
        pode.append("mandar fotos")
    if _modulo(loja, "agendamento"):
        pode.append("marcar visita ou test-drive")
    if tem_simulacao(loja):
        pode.append("fazer uma simulação de parcelas (sempre como estimativa, sujeita à análise de crédito, "
                    "sem dizer taxa nem valor de parcela agora)")
    pode.append("passar para a equipe o pedido de financiamento ou de avaliação do carro da troca")
    return pode


def orientacao_das_ofertas(loja) -> list[str]:
    """As linhas que entram no prompt do redator (toques) e da cutucada."""
    nunca = ["valor de avaliação do carro do cliente", "reserva do carro", "vídeo"]
    if not tem_simulacao(loja):
        nunca.append("simulação de parcelas")
    linhas = [f"Só ofereça o que você realmente faz: {'; '.join(ofertas_permitidas(loja))}.",
              f"Nunca ofereça: {', '.join(nunca)}."]
    from app.segmentos import ramo_da_loja, valor_do_ramo          # a frase da troca vem do RAMO
    troca = valor_do_ramo(ramo_da_loja(loja), "textos", "ORIENTACAO_TROCA", "") if loja is not None else ""
    return linhas + ([troca] if troca else [])
