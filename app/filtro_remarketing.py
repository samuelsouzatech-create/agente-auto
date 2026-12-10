"""
Filtro do texto que a IA escreve no remarketing (Bloco S1, furos 3 e 15; S4).

- Preço: a MESMA guarda do atendimento (app/guarda_politica.py). Valor em
  dinheiro que não está na conversa nem no estoque DESTA loja barra o texto.
- Ação inventada barra o texto:
    "falei com o gerente", "fechei com o gerente uma condição",
    "o gerente liberou / aprovou / topou / autorizou / aceitou",
    "consegui um desconto", "seu financiamento foi aprovado",
    "crédito aprovado", "reservamos o carro", "retorno sobre a sua proposta".
  O certo é OFERECER: "quer que eu veja com o gerente se ele aprova?".
- Texto barrado não deixa o cliente sem nada: o remarketing manda o texto
  reserva, que não tem preço nem promessa.
Só leitura. Sem Streamlit, sem IA.
"""
from __future__ import annotations

import re

from banco import conectar
from app.chaves import exigir_loja
from app.guarda_politica import numeros_do_cliente, valores_em_reais

_DECISOR = (r"(?:gerente|ger[eê]ncia|dono|diretor|financeiro|financeira|banco|chefe"
            r"|patr[aã]o|respons[aá]vel)")
_DECIDIU = (r"(?:liberou|liberaram|aprovou|aprovaram|topou|toparam|fechou|fecharam|autorizou"
            r"|autorizaram|aceitou|aceitaram|concordou|concordaram|deu\s+(?:o\s+)?ok)")

_ACAO_INVENTADA = re.compile(
    # "falei com o gerente", "fechei com o gerente"
    r"\b(?:falei|conversei|consegui\s+falar|levei|passei|consultei|chamei|fechei|fechamos"
    r"|acertei|acertamos|combinei|combinamos|negociei|negociamos|consegui|conseguimos)\b"
    r"[^.!?\n]{0,30}\b" + _DECISOR +
    # "o gerente liberou 5%", "o banco aprovou"
    r"|\b" + _DECISOR + r"\b[^.!?\n]{0,30}?\b" + _DECIDIU + r"\b"
    # "consegui um desconto", "aprovamos sua proposta"
    r"|\b(?:consegui|conseguimos|liberei|liberamos|liberaram|aprovei|aprovamos|aprovaram"
    r"|autorizei|autorizamos)\b[^.!?\n]{0,30}"
    r"\b(?:desconto|abatimento|condi[çc][ãa]o|redu[çc][ãa]o|proposta|cr[eé]dito|financiamento"
    r"|ficha|cadastro|(?:valor|pre[çc]o)\s+(?:especial|menor|melhor))"
    # "seu financiamento foi aprovado", "crédito aprovado", "proposta do Renegade foi aprovada"
    r"|\b(?:cr[eé]dito|financiamento|proposta|ficha|cadastro|parcelamento|empr[eé]stimo)\b"
    r"(?:\s+(?:d[oa]|de)\s+\w+)?\s+(?:j[aá]\s+)?"
    r"(?:foi\s+|foram\s+|est[aá]\s+|t[aá]\s+|ficou\s+|saiu\s+|veio\s+)?"
    r"(?:pr[eé][\s-]?)?(?:aprovad|liberad|autorizad)"
    r"|\b(?:retorno|resposta)\s+(?:sobre|da|de|para|pra)\s+(?:a\s+)?(?:sua\s+)?proposta"
    r"|\b(?:reservamos|separamos)\b"
    r"|\b(?:guardei|guardamos|segurei|seguramos)\s+(?:o|ele|esse|aquele|pra|para)\b"
    r"|\b(?:deixamos|deixei|t[aá]|est[aá]|ficou)\s+(?:ele\s+|o\s+carro\s+)?(?:reservad|separad|guardad)",
    re.I,
)


def acao_inventada(texto) -> bool:
    """True se o texto diz que alguém já fez ou decidiu algo que ninguém fez."""
    return bool(_ACAO_INVENTADA.search(texto or ""))


# Bloco S6: fato que não está nos dados do redator.
# "Chegou a ver as fotos?", "alguma novidade?" e "quer ver as fotos?" passam.
_FATO_INVENTADO = re.compile(
    r"\bcheg(?:ou|aram)\b(?!\s+a\s)"
    r"|\bacab(?:ou|aram)\s+de\s+chegar"
    r"|\brec[eé]m[\s-]?chegad"
    r"|(?<!alguma\s)\bnovidades?\b"
    r"|\bimpec[aá]ve"
    r"|\b(?:perfeito|[oó]timo)\s+estado\b"
    r"|\bzeradinh"
    r"|\bconsegu(?:i|imos)\s+(?:(?:mais|uns|umas|alguns|algumas|novos|novas|outros|outras)\s+)*"
    r"(?:detalhes|informa[çc][õo]es|infos?|fotos|novidades?|dados)\b"
    r"|\bv[ií]deos?\b",
    re.I,
)


def fato_inventado(texto) -> bool:
    """True se o texto traz novidade que ninguém informou (chegou, impecável, vídeo...)."""
    return bool(_FATO_INVENTADO.search(texto or ""))


def preco_fora(texto, permitidos) -> bool:
    """True se o texto cita dinheiro fora de permitidos (centavos)."""
    return bool(valores_em_reais(texto) - set(permitidos or ()))


def precos_da_conversa(historico) -> set:
    """Valores já ditos na conversa: do cliente (menos distância, que não é dinheiro) e da loja (Léo, vendedor)."""
    permitidos = set()
    for m in historico or ():
        conteudo = str(m.get("conteudo") or "")
        if m.get("direcao") == "cliente":
            permitidos |= numeros_do_cliente(conteudo)
        else:
            permitidos |= valores_em_reais(conteudo)
    return permitidos


def precos_do_estoque(loja_id, dados) -> set:
    """Preço do item de interesse e da alternativa, como está no CATÁLOGO desta loja (SG2: o
    catálogo do ramo; para carro, o estoque, com a mesma consulta de antes)."""
    from app.catalogo import catalogo_da_loja
    ids = [i for i in (dados.get("veiculo_id"), dados.get("alternativa_id")) if i]
    if not ids:
        return set()
    loja_id = exigir_loja(loja_id)
    return catalogo_da_loja(loja_id).precos(loja_id, ids)


# L10: os toques têm de ser diferentes de verdade (abertura e semelhança).
LIMITE_SEMELHANCA = 0.60
PALAVRAS_DA_ABERTURA = 5


def _normal(texto: str) -> str:
    import unicodedata
    sem = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(c for c in sem if unicodedata.category(c) != "Mn").lower()


def abertura(texto: str) -> str:
    """As 5 primeiras palavras, sem acento e sem pontuação."""
    return " ".join(re.findall(r"[a-z0-9]+", _normal(texto))[:PALAVRAS_DA_ABERTURA])


def repete_toque(texto: str, anteriores: list[str]) -> bool:
    """True se o texto começa igual a um toque anterior ou passa de 60% de semelhança."""
    import difflib
    novo = _normal(texto)
    for velho in anteriores or []:
        velho_n = _normal(velho)
        if abertura(novo) and abertura(novo) == abertura(velho_n):
            return True
        if difflib.SequenceMatcher(None, novo, velho_n).ratio() > LIMITE_SEMELHANCA:
            return True
    return False


# M10 OB5 (item 3): o 1º toque não repete a oferta nem a estrutura da cutucada que saiu antes.
_OFERTAS = {
    "fotos": re.compile(r"\bfotos?\b|\bimage(m|ns)\b"),
    "visita": re.compile(r"\bvisita\w*|\bagend\w*|\bvir (aqui|ate|na loja)|\bpassar (aqui|na loja)"),
    "test-drive": re.compile(r"\btest[\s-]?drive\b"),
    "simulacao": re.compile(r"\bsimul\w*|\bparcel\w*|\bfinanc\w*"),
    "ficha": re.compile(r"\bficha\b|\bdetalhes\b"),
}
SEMELHANCA_DA_FRASE = 0.60


def ofertas_do_texto(texto: str) -> set[str]:
    t = _normal(texto)
    return {nome for nome, padrao in _OFERTAS.items() if padrao.search(t)}


def _frases(texto: str) -> list[str]:
    return [f for f in (x.strip() for x in re.split(r"(?<=[.!?])\s+", _normal(texto))) if len(f.split()) >= 4]


def parecido_com_a_cutucada(texto: str, cutucada: str) -> bool:
    """True se o texto repete a OFERTA da cutucada (oferece só o que ela já ofereceu, ex.: "fotos ou visita?") ou a
    ESTRUTURA (alguma frase passa de 60% de semelhança com uma frase da cutucada)."""
    import difflib
    if not texto or not cutucada:
        return False
    novas, velhas = ofertas_do_texto(texto), ofertas_do_texto(cutucada)
    if novas and novas <= velhas:
        return True
    return any(difflib.SequenceMatcher(None, a, b).ratio() > SEMELHANCA_DA_FRASE
               for a in _frases(texto) for b in _frases(cutucada))
