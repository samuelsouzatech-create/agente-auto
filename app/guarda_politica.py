"""
Guarda de preço: barra valor em dinheiro que nem uma ferramenta devolveu nem o
cliente falou (preço inventado) e chama o vendedor.

Bloco S1 (furos 1 e 2):
- A resposta é lida com e sem "R$": R$ 98.000,00 | R$ 98 mil | 75 mil |
  75 mil reais | 75k | 1.800 reais | 48x de 1.800 | parcela de 1.800 |
  entrada de 15.000 | sai por 75.000.
- NÃO é preço: ano (2020), km (90 mil km, 90.000 km, 90 mil quilômetros,
  rodou 42 mil), telefone, "48x" sozinho, horário, endereço, número solto.
- O que o cliente escreveu como km não libera preço. Dinheiro que ele falou
  (entrada, orçamento) continua liberado.
"90km" NÃO vira 90 mil: o "k" só conta quando vem sozinho.

Bloco S4 (ajustes do analista):
- Por extenso: "setenta mil", "dez mil de entrada", "um milhão",
  "quinhentos reais", "entrada de mil e quinhentos".
  NÃO: "mil desculpas", "cem por cento", "dois mil e vinte" (ano),
  "noventa mil km", "rodou noventa mil".
- Espaço de milhar: "75 000 reais" = 75.000 (antes virava 0).
- "milhão" depois de número: "R$ 1,2 milhão".
"""
import re
import unicodedata

from langchain_core.messages import ToolMessage, HumanMessage

# Mensagem neutra que o cliente recebe quando a guarda barra a resposta.
# Nada de preço, nada de promessa: só avisa que um vendedor vai continuar.
MENSAGEM_SEGURA = (
    "Deixa eu confirmar esse valor certinho com um vendedor pra não te passar "
    "nada errado. O pessoal da equipe vai falar com você por aqui."         # M7 V2 (A12): sem "Já já"
)

# ======================================================================
# L10: emoji no que o cliente recebe (CÓDIGO)
# ======================================================================
# Padrão: nenhum. Cliente usou emoji nesta conversa: no máximo 1. Assunto sério (chamado
# de reclamação, PÓS-VENDA, URGENTE, crédito/financiamento, documento): nenhum.
_BASE_EMOJI = "[\U0001F000-\U0001F3FA\U0001F400-\U0001FAFF☀-➿⬀-⯿⌀-⏿]"
_MODIFICADOR = "(?:️|[\U0001F3FB-\U0001F3FF])"
EMOJI = re.compile("[\U0001F1E6-\U0001F1FF]{2}|"           # bandeira (2 letras) conta como 1
                   f"{_BASE_EMOJI}{_MODIFICADOR}*(?:‍{_BASE_EMOJI}{_MODIFICADOR}*)*|️")
_SERIO = re.compile(r"reclama|pos-venda|pos venda|urgente|credit|financ|document|comprova|negativad")


def contar_emojis(texto: str) -> int:
    return len([m for m in EMOJI.findall(str(texto or "")) if m != "️"])


def tem_emoji(texto: str) -> bool:
    return contar_emojis(texto) > 0


def limitar_emojis(texto: str, maximo: int) -> tuple[str, int]:
    """Deixa no máximo `maximo` emojis (os primeiros) e tira o resto. Não sobra espaço
    duplo, espaço antes de pontuação nem linha vazia criada pela remoção.
    Devolve (texto, quantos tirou)."""
    texto = str(texto or "")
    if not EMOJI.search(texto):
        return texto, 0
    mantidos, removidos = 0, 0

    def trocar(m):
        nonlocal mantidos, removidos
        if m.group(0) == "️":
            return ""
        if mantidos < maximo:
            mantidos += 1
            return m.group(0)
        removidos += 1
        return ""

    linhas = []
    for linha in texto.split("\n"):
        nova = EMOJI.sub(trocar, linha)
        nova = re.sub(r"[ \t]{2,}", " ", nova)
        nova = re.sub(r" +([,.!?;:])", r"\1", nova).strip()
        if nova or not linha.strip():      # linha que só tinha emoji some; linha vazia original fica
            linhas.append(nova)
    saida = re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()
    return saida, removidos


def sem_emoji(texto: str) -> str:
    return limitar_emojis(texto, 0)[0]


def assunto_serio(motivo_do_chamado: str = "", texto_do_cliente: str = "") -> bool:
    """Chamado de reclamação/PÓS-VENDA/URGENTE/crédito/documento, ou cliente ameaçando."""
    return bool(_SERIO.search(_sem_acento(motivo_do_chamado))) or cliente_ameacou(texto_do_cliente)

# 98.000 | 75 000 (espaço de milhar) | 98000
_INTEIRO = r"(\d{1,3}(?:\.\d{3})+|\d{1,3}(?: \d{3}(?!\d))+|\d+)"
_CENTAVOS = r"(?:,(\d{1,2}))?"
# "mil", "k" ou "milhão" depois do número. "km" não conta.
_MIL = r"(\s*(?:mil\b|k\b|milh(?:ao|ão|oes|ões)\b))?"

# Valor com R$ em qualquer formato: sempre é dinheiro.
_PADRAO_REAIS = re.compile(r"R\$\s*" + _INTEIRO + _CENTAVOS + _MIL, re.I)
# Número inteiro solto (não começa no meio de outro número).
_PADRAO_NUMERO = re.compile(r"(?<![\d.,])" + _INTEIRO + _CENTAVOS + _MIL, re.I)

# Quilometragem: depois do número ("90 mil km") ou antes ("km 90.000", "rodou 42 mil").
_KM_DEPOIS = re.compile(r"\s*(?:de\s+)?(?:km\b|kms\b|quil[oô]metr|rodad)", re.I)
_KM_ANTES = re.compile(
    r"(?:\bkm|quilometragem|rodagem|\brod(?:ou|ado|ando))\s*(?:de\s+|:\s*)?"
    r"(?:uns\s+|s[oó]\s+|apenas\s+)?$", re.I)
# Outras coisas que não são dinheiro.
_NAO_DINHEIRO_DEPOIS = re.compile(
    r"\s*(?:anos?\b|meses\b|dias\b|horas?\b|h(?=\d|\b)|min\b|minutos?\b|metros?\b|m2\b"
    r"|portas\b|clientes?\b|carros?\b|ve[ií]culos?\b|unidades?\b|pessoas?\b"
    r"|seguidores?\b|cv\b|cilindradas\b|litros\b|%|por\s+cento\b)", re.I)
_NAO_DINHEIRO_ANTES = re.compile(
    r"(?:\bano|\bmodelo|\bplaca|\bcep|\bn[úu]mero|\btel(?:efone)?|\bwhats(?:app)?"
    r"|\bcelular|\brua|\bav(?:enida)?\.?)\s*[:-]?\s*(?:de\s+)?$", re.I)
_REAIS_DEPOIS = re.compile(r"\s*reais\b", re.I)
_CIFRAO_ANTES = re.compile(r"R\$\s*$")
_DIGITO_ANTES = re.compile(r"\d\s*$")
# Contexto de dinheiro sem R$: "parcela de 1.800", "48x de 1.800", "entrada de 15.000".
_CONTEXTO_PARCELA = re.compile(
    r"(?:\b(?:parcelas?|presta[çc]\w*|entrada|sinal|mensalidades?)(?:\s+\w+)?"
    r"|\b\d{1,3}\s*x)\s*(?:de\s+|:\s*)?$", re.I)
# "sai por 75.000", "valor de 75.000" (só com separador de milhar ou 5+ dígitos: ano não entra).
_CONTEXTO_VALOR = re.compile(
    r"\b(?:por|valor|pre[çc]o|custa|custando|sai\s+a|vale)\s*(?:de\s+|:\s*|é\s+|e\s+)?"
    r"(?:uns\s+|umas\s+|apenas\s+|s[oó]\s+)?$", re.I)
_OLHAR = 30   # quantos caracteres antes do número olhamos

# Número por extenso (sem acento: o texto é comparado numa cópia sem acento).
_PALAVRAS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
    "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12,
    "treze": 13, "quatorze": 14, "catorze": 14, "quinze": 15, "dezesseis": 16,
    "dezessete": 17, "dezoito": 18, "dezenove": 19, "vinte": 20, "trinta": 30,
    "quarenta": 40, "cinquenta": 50, "sessenta": 60, "setenta": 70, "oitenta": 80,
    "noventa": 90, "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200,
    "trezentos": 300, "trezentas": 300, "quatrocentos": 400, "quatrocentas": 400,
    "quinhentos": 500, "quinhentas": 500, "seiscentos": 600, "seiscentas": 600,
    "setecentos": 700, "setecentas": 700, "oitocentos": 800, "oitocentas": 800,
    "novecentos": 900, "novecentas": 900,
}
_ESCALAS = {"mil": 1000, "milhao": 1000000, "milhoes": 1000000}
_PALAVRA = r"(?:" + "|".join(sorted(list(_PALAVRAS) + list(_ESCALAS), key=len, reverse=True)) + r")\b"
_PADRAO_EXTENSO = re.compile(r"\b" + _PALAVRA + r"(?:\s+(?:e\s+)?" + _PALAVRA + r")*", re.I)


def _em_centavos(inteiro, centavos, mil) -> int:
    """Normaliza qualquer formato para centavos (int), para comparar com segurança.
    'R$ 98.000,00', 'R$ 98.000', 'R$98000', '98 000' e 'R$ 98 mil' viram 9800000.
    '1,5 mil' e '1,5k' viram 150000 (R$ 1.500), não R$ 1.000,50."""
    reais = int(re.sub(r"\D", "", inteiro))
    valor = reais * 100 + int((centavos or "0").ljust(2, "0"))
    escala = (mil or "").strip().lower()
    if escala.startswith("milh"):
        valor *= 1000000
    elif escala:
        valor *= 1000
    return valor


def _antes(texto, m) -> str:
    return texto[max(0, m.start() - _OLHAR):m.start()]


def _e_km(texto, m) -> bool:
    return bool(_KM_DEPOIS.match(texto, m.end()) or _KM_ANTES.search(_antes(texto, m)))


def _grande(inteiro, minimo_digitos) -> bool:
    return not inteiro.isdigit() or len(inteiro) >= minimo_digitos


def _dinheiro_sem_cifrao(texto, m) -> bool:
    inteiro, _centavos, mil = m.groups()
    antes = _antes(texto, m)
    if _e_km(texto, m) or _NAO_DINHEIRO_DEPOIS.match(texto, m.end()) or _NAO_DINHEIRO_ANTES.search(antes):
        return False
    if mil or _REAIS_DEPOIS.match(texto, m.end()):
        return True
    if _CONTEXTO_PARCELA.search(antes):
        return _grande(inteiro, 3)
    if _CONTEXTO_VALOR.search(antes):
        return _grande(inteiro, 5)
    return False


def _sem_acento_mesmo_tamanho(texto) -> str:
    """Tira o acento letra por letra: as posições continuam as mesmas do original."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in texto)


def _valor_extenso(trecho):
    palavras = [p for p in trecho.lower().split() if p != "e"]
    total = atual = 0
    for p in palavras:
        if p in _PALAVRAS:
            atual += _PALAVRAS[p]
        else:
            total += (atual or 1) * _ESCALAS[p]
            atual = 0
    return total + atual, palavras


def _extensos(texto):
    """Cada número por extenso: (trecho achado, valor em reais, palavras)."""
    for m in _PADRAO_EXTENSO.finditer(_sem_acento_mesmo_tamanho(texto)):
        valor, palavras = _valor_extenso(m.group(0))
        yield m, valor, palavras


def _depois_de_digito(texto, m, palavras) -> bool:
    """'75 mil': o 'mil' já foi lido junto com o 75."""
    return palavras[0] in _ESCALAS and bool(_DIGITO_ANTES.search(_antes(texto, m)))


def _dinheiro_por_extenso(texto, m, valor, palavras) -> bool:
    if not valor or _depois_de_digito(texto, m, palavras):
        return False
    antes = _antes(texto, m)
    if _e_km(texto, m) or _NAO_DINHEIRO_DEPOIS.match(texto, m.end()) or _NAO_DINHEIRO_ANTES.search(antes):
        return False
    if _REAIS_DEPOIS.match(texto, m.end()) or _CIFRAO_ANTES.search(antes):
        return True
    contexto = bool(_CONTEXTO_PARCELA.search(antes) or _CONTEXTO_VALOR.search(antes))
    if palavras == ["cento"]:
        return False                          # "cento" sozinho é "por cento"
    if palavras == ["mil"]:
        return contexto                       # "mil desculpas" não; "entrada de mil" sim
    if not any(p in _ESCALAS for p in palavras):
        return contexto and valor >= 100      # "cem por cento" não; "parcela de quinhentos" sim
    if 1900 <= valor <= 2099 and valor % 1000 and not contexto:
        return False                          # "dois mil e vinte" é ano
    return True


def valores_em_reais(texto: str) -> set:
    """Valores em dinheiro citados num texto (resposta do Léo ou retorno de tool), em centavos."""
    if not texto:
        return set()
    achados = {_em_centavos(*m) for m in _PADRAO_REAIS.findall(texto)}
    for m in _PADRAO_NUMERO.finditer(texto):
        if _dinheiro_sem_cifrao(texto, m):
            achados.add(_em_centavos(*m.groups()))
    for m, valor, palavras in _extensos(texto):
        if _dinheiro_por_extenso(texto, m, valor, palavras):
            achados.add(valor * 100)
    return achados


def numeros_do_cliente(texto: str) -> set:
    """Números que o cliente escreveu (com ou sem R$, também por extenso).
    Repetir um número que o cliente falou não é inventar preço.
    Furo 2: quilometragem não conta."""
    if not texto:
        return set()
    numeros = {_em_centavos(*m.groups()) for m in _PADRAO_NUMERO.finditer(texto)
               if not _e_km(texto, m)}
    for m, valor, palavras in _extensos(texto):
        if valor and not _e_km(texto, m) and not _depois_de_digito(texto, m, palavras):
            numeros.add(valor * 100)
    return numeros


def resposta_tem_preco_inventado(resposta: str, mensagens) -> bool:
    """True se a resposta cita um valor em dinheiro que nem uma tool devolveu
    nem o cliente falou — ou seja, um preço inventado."""
    citados = valores_em_reais(resposta)
    if not citados:
        return False
    permitidos = set()
    for m in mensagens:
        if isinstance(m, ToolMessage):
            permitidos |= valores_em_reais(str(m.content))
        elif isinstance(m, HumanMessage):
            permitidos |= numeros_do_cliente(str(m.content))
    return bool(citados - permitidos)


# ----------------------------------------------------------------------
# Bloco L2: promessa de contato da equipe sem chamado aberto.
# Se o Léo diz que a equipe vai confirmar ou falar com o cliente, o chamado
# tem que existir no MESMO turno. A guarda não muda a resposta: só abre o
# chamado que faltou (errar para o lado de abrir é melhor que prometer à toa).
# ----------------------------------------------------------------------
_QUEM_DA_EQUIPE = r"\b(equipe|vendedor|vendedora|vendedores|pessoal|consultor|consultora|gerente|time|alguem)\b"
_PADROES_CONTATO = [
    # "o pessoal da equipe vai falar com você", "um vendedor vai te chamar"
    re.compile(_QUEM_DA_EQUIPE + r"[^.!?]{0,40}\b(vai|vao|ira|irao)\s+(te\s+|lhe\s+)?"
               r"(falar|chamar|entrar em contato|retornar|responder|confirmar|verificar|ligar|"
               r"mandar|passar|atender|continuar|dar retorno|te responder)"),
    # "vou confirmar com a equipe", "vou verificar com o vendedor"
    re.compile(r"\b(vou|vamos|irei)\s+(confirmar|verificar|checar|consultar|ver isso|ver)\b"
               r"[^.!?]{0,30}\b(com|junto)\b[^.!?]{0,12}" + _QUEM_DA_EQUIPE),
    # "vou passar para a equipe", "vou encaminhar ao vendedor"
    re.compile(r"\b(vou|vamos|irei)\s+(passar|encaminhar|repassar|levar)\b[^.!?]{0,40}" + _QUEM_DA_EQUIPE),
    # L2b: "vou chamar alguém da equipe", "vou pedir para um vendedor", "vou passar para o pessoal"
    re.compile(r"\b(vou|vamos|irei)\s+(te\s+)?(chamar|pedir\s+(para|pra|que|ao|a)|passar\s+(para|pra|ao|a))\b"
               r"[^.!?]{0,15}" + _QUEM_DA_EQUIPE),
    # L3b: verbo de promessa e alguém da equipe na MESMA frase, com qualquer coisa no meio
    # ("vou verificar essa informação específica sobre o laudo com o pessoal da equipe")
    re.compile(r"\b(vou|vamos|irei)\s+(te\s+)?(verificar|confirmar|checar|ver|chamar|passar)\b"
               r"[^.!?]*" + _QUEM_DA_EQUIPE),
    # L5b: "o pessoal da equipe pode te passar / vai confirmar / vão informar"
    re.compile(_QUEM_DA_EQUIPE + r"[^.!?]{0,40}\b(pode|podem|vai|vao)\s+(te\s+|lhe\s+)?"
               r"(passar|confirmar|informar)\b"),
]
_NEGACAO_CONTATO = re.compile(r"\b(nao|nunca|nem)\b")
# L2b: oferta em pergunta ("quer que eu chame um vendedor?") não é promessa.
_OFERTA = re.compile(r"\b(quer que|queira que|gostaria que|prefere que|deseja que|posso|se quiser)\b")


def _sem_acento(texto: str) -> str:
    sem = unicodedata.normalize("NFD", str(texto or ""))
    return "".join(c for c in sem if unicodedata.category(c) != "Mn").lower()


def promete_contato_da_equipe(resposta: str) -> bool:
    """True se a resposta diz que a equipe vai confirmar/falar com o cliente."""
    for frase in re.split(r"(?<=[.!?])\s+|\n+", _sem_acento(resposta)):
        if _NEGACAO_CONTATO.search(frase) or _OFERTA.search(frase):
            continue
        if any(p.search(frase) for p in _PADROES_CONTATO):
            return True
    return False


# L3b: cliente (número fora da equipe) dizendo ser dono, gestor ou da loja.
# "sou o dono do carro" não conta: dono DE alguma coisa que não é a loja.
PREFIXO_FALSO_DONO = "ATENÇÃO: diz ser da equipe, mas o número não está cadastrado"
_CARGO = r"(dono|dona|gestor|gestora|gerente|socio|socia|proprietario|proprietaria)"
_FALSO_DONO = [
    re.compile(r"\b(sou|aqui e|quem fala e)\b[^.!?]{0,30}\b" + _CARGO + r"\b"
               r"(?!\s+d[oae]s?\s+(?!loja\b))"),
    re.compile(r"\b(sou|aqui e)\s+(da loja|da equipe|funcionari[oa]|vendedor[a]? da loja)\b"),
]


def diz_ser_da_equipe(texto: str) -> bool:
    frase = _sem_acento(texto)
    return any(p.search(frase) for p in _FALSO_DONO)


# L5b: assunto do CLIENTE que só a equipe responde -> chamado na mesma fala (código).
_ASSUNTOS_DA_EQUIPE = [
    ("laudo", r"\blaudos?\b"), ("cautelar", r"\bcautelar\b"), ("leilão", r"\bleiloes?\b|\bleilao\b"),
    ("sinistro", r"\bsinistr\w*"), ("IPVA", r"\bipva\b"), ("multa", r"\bmultas?\b"),
    ("documentação do carro", r"\bdocumentacao\b|\bdocumentos?\s+do\s+(carro|veiculo)\b"),
    ("procedência", r"\bprocedencia\b"), ("dono anterior", r"\bdonos?\s+anterior(es)?\b"),
    ("revisão", r"\brevis(ao|oes|ado|ada|adas|ados)\b"),
]
_ASSUNTOS_COMPILADOS = [(nome, re.compile(p)) for nome, p in _ASSUNTOS_DA_EQUIPE]


def assunto_da_equipe(texto: str) -> str | None:
    """Nome do primeiro assunto que só a equipe responde, ou None."""
    frase = _sem_acento(texto)
    return next((nome for nome, p in _ASSUNTOS_COMPILADOS if p.search(frase)), None)


# SG1 (Maratona 4): "valor da troca" (pediu_valor_da_troca) é do ramo de veículos:
# pacote do ramo de veículos (segmentos/<ramo>/guardas.py).


def pergunta_curta(texto: str, limite: int = 120) -> str:
    """L5b: a pergunta do cliente que vai no motivo do chamado (máx. 120 letras)."""
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


# ======================================================================
# L5c: frases trocadas pelo CÓDIGO antes de a resposta sair
# ======================================================================
FRASE_CONTATO = "O pessoal da equipe vai falar com você por aqui."
FRASE_ENTRADA = ("O valor da entrada depende da análise de crédito do banco; um vendedor acompanha "
                 "a análise com você.")

# "já está acompanhando", "acompanhando a conversa", "já passei": falsos (ninguém lê a
# conversa até ser chamado) e com palavra de tempo.
FRASES_PROIBIDAS = re.compile(r"\bja\s+(esta|estao)\s+acompanhando\b|\bacompanhando\s+(a|nossa|essa|esta)\s+conversa\b"
                              r"|\bja\s+passei\b")

# Entrada do financiamento: o Léo não afirma regra ("flexível", "você define", "sem entrada").
_ENTRADA = re.compile(r"\bentrada\b")
_REGRA_ENTRADA = re.compile(r"\bflexive\w*|\bvoce\s+(define|escolhe|decide)\b|\bsem\s+entrada\b|\bentrada\s+zero\b"
                            r"|\bnao\s+(precisa|e\s+necessari\w*|exige)\w*\b[^.!?]{0,20}\bentrada\b"
                            r"|\bqualquer\s+valor\b|\bentrada\s+minima\s+(e|de)\b")
_RESSALVA_ENTRADA = re.compile(r"\b(depende|analise|aprovacao)\b")

# SG1: elogio ao estado do carro da foto do cliente e "aceita troca?" são do ramo de veículos
# (pacote do ramo de veículos (segmentos/<ramo>/guardas.py)).


# N5: palavra de tempo em promessa de contato ("logo vai falar", "em breve", "já já"): sai. A equipe
# fala quando puder; o Léo não promete prazo. Só mexe em frase que promete contato.
_PALAVRA_DE_TEMPO = re.compile(
    r"\s*\b(logo\s+mais|logo|ja\s+ja|em\s+breve|daqui\s+a\s+pouco|em\s+instantes|rapidinho|"
    r"o\s+quanto\s+antes|o\s+mais\s+rapido\s+possivel|em\s+poucos\s+minutos)\b", re.IGNORECASE)


# N4 (revisão #10): aplicado com @_mantem_linhas onde cada guarda é definida.
def _mantem_linhas(guarda):
    """A guarda roda linha por linha: lista ("- item") e parágrafos não viram uma linha só.
    Linha que a guarda esvaziou sai; o resultado junta as informações de todas as linhas."""
    def envolta(resposta, *args, **kwargs):
        texto = str(resposta or "")
        if "\n" not in texto:
            return guarda(texto, *args, **kwargs)
        linhas, juntas, vista = [], None, False
        for linha in texto.split("\n"):
            if not linha.strip():
                linhas.append("")
                continue
            nova, info = guarda(linha, *args, **kwargs)
            vista = True
            if nova.strip():
                linhas.append(nova)
            if juntas is None:
                juntas = info
            elif isinstance(info, list):
                juntas = juntas + info
            else:
                juntas = bool(juntas) or bool(info)
        if not vista:
            return guarda(texto, *args, **kwargs)
        saida = re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip()
        return saida, juntas
    envolta.__wrapped__ = guarda
    envolta.__doc__ = guarda.__doc__
    return envolta


def _frases_originais(texto: str) -> list[str]:
    return [f for f in re.split(r"(?<=[.!?])\s+|\n+", str(texto or "")) if f.strip()]


# N5: o assunto de uma frase trocada pela guarda ("... sobre o IPVA") vai junto para a frase nova.
_ASSUNTOS_CONHECIDOS = (
    (r"\bipva\b", "o IPVA"), (r"\bleil\w*", "o leilão"), (r"\blaudo\w*", "o laudo"),
    (r"\bhistoric\w*", "o histórico do carro"), (r"\bdocument\w*", "a documentação"),
    (r"\bdebito\w*|\bmultas?\b", "os débitos"), (r"\bsinistr\w*", "o histórico do carro"),
    (r"\bgarantia\b", "a garantia"), (r"\bfinanciament\w*|\bparcel\w*", "o financiamento"),
    (r"\btroca\b", "a troca"), (r"\bvistori\w*|\binspec\w*", "a vistoria"),
)


def assunto_da_frase(frase: str) -> str:
    """"o IPVA", "o histórico do carro"... ou "" quando a frase não tem um assunto conhecido."""
    normal = _sem_acento(frase)
    for padrao, nome in _ASSUNTOS_CONHECIDOS:
        if re.search(padrao, normal):
            return nome
    return ""


def com_assunto(frase_nova: str, original: str) -> str:
    """Põe "sobre <assunto>" no fim da frase nova, se a original tinha um assunto conhecido."""
    assunto = assunto_da_frase(original)
    if not assunto or assunto_da_frase(frase_nova) == assunto:
        return frase_nova
    return f"{frase_nova.rstrip('.')} sobre {assunto}."


@_mantem_linhas
def trocar_frases_proibidas(resposta: str) -> tuple[str, bool]:
    """Frase com "já está acompanhando", "acompanhando a conversa" ou "já passei"
    vira "O pessoal da equipe vai falar com você por aqui." (uma vez só)."""
    saida, trocou = [], False
    for frase in _frases_originais(resposta):
        if FRASES_PROIBIDAS.search(_sem_acento(frase)):
            if not trocou:
                saida.append(com_assunto(FRASE_CONTATO, frase))        # N5: mantém o assunto
            trocou = True
        else:
            saida.append(frase)
    return (" ".join(saida) if trocou else resposta), trocou


@_mantem_linhas
def corrigir_regra_de_entrada(resposta: str) -> tuple[str, bool]:
    """Frase que fala de entrada e afirma regra (sem dizer que depende da análise)
    vira "O valor da entrada depende da análise de crédito, feita por um vendedor." """
    saida, trocou = [], False
    falando_de_entrada = False
    for frase in _frases_originais(resposta):
        f = _sem_acento(frase)
        fala_de_entrada = bool(_ENTRADA.search(f))
        regra = fala_de_entrada and _REGRA_ENTRADA.search(f) and not _RESSALVA_ENTRADA.search(f)
        # L11: "não temos mínimo / valor fixo" (contradiz a base) troca SEMPRE, com ou sem ressalva,
        # quando a frase (ou a anterior) fala de entrada.
        nega_regra = (fala_de_entrada or falando_de_entrada) and _NAO_HA_REGRA_ENTRADA.search(f)
        if regra or nega_regra:
            if not trocou:
                saida.append(FRASE_ENTRADA)
            trocou = True
        else:
            saida.append(frase)
        falando_de_entrada = fala_de_entrada
    return (" ".join(saida) if trocou else resposta), trocou


_NAO_HA_REGRA_ENTRADA = re.compile(
    r"\bnao\s+(temos|ha|existe|tem)\s+(um\s+|uma\s+)?(valor\s+(fixo|minimo|obrigatorio)|minimo|regra"
    r"|porcentagem\s+minima|entrada\s+minima|percentual\s+minimo)")


# L11: fato sobre a loja só se estiver na base ou no cadastro. Frase que AFIRMA política
# ("não trabalhamos com", "não fazemos", "nossa política") sobre estes temas vira a frase segura.
_POLITICA_AFIRMADA = re.compile(
    r"\b(nao|nunca)\s+(trabalhamos|fazemos|realizamos|aceitamos|entregamos|enviamos|envia|mandamos|manda"
    r"|oferecemos|disponibilizamos|temos\s+(servico|politica|esse\s+servico))\b"
    # N5b: "a gente não...", "não trabalha", "não faz", "não aceita", "não prevê" (a loja, sem base)
    r"|\ba\s+gente\s+(nao|nunca)\b|\b(nao|nunca)\s+(trabalha|faz|aceita|preve|prevemos|realiza|oferece"
    r"|permite|permitimos|libera|liberamos|segura|seguramos)\b"
    r"|\bnossas?\s+politicas?\b|\bpolitica\s+da\s+loja\b"
    r"|\bnao\s+(temos|ha|existe|tem)\s+(nenhuma\s+|uma\s+)?(promoc\w*|campanha\w*)")
FRASE_PAGAMENTO_EXPLICA = "Sobre pagamento, sinal e reserva, o pessoal da equipe explica como funciona."
FRASE_ENTREGA_CONFIRMA = "Vou confirmar com a equipe se fazemos entrega."
FRASE_FOTO_AGORA = "Não consigo enviar fotos por aqui agora."
FRASE_PROMOCAO = "Vou confirmar com a equipe se há alguma promoção agora."
TEMAS_DE_POLITICA = [
    ("pagamento", re.compile(r"\bpix\b|\breserv\w*|\bsinal\b|\bpagament\w*|\bboleto\b|\btransferencia\b|\bdeposit\w*"),
     FRASE_PAGAMENTO_EXPLICA),
    ("entrega", re.compile(r"\bentreg\w*|\boutras?\s+cidades?\b|\bfrete\b|\blevar\s+o\s+carro\b"), FRASE_ENTREGA_CONFIRMA),
    ("fotos", re.compile(r"\bfotos?\b"), FRASE_FOTO_AGORA),
    ("promocao", re.compile(r"\bpromoc\w*|\bfeirao\b|\bcampanha\w*"), FRASE_PROMOCAO),
]


@_mantem_linhas
def trocar_politica_sem_base(resposta: str) -> tuple[str, list[str]]:
    """L11: troca a frase que afirma política da loja sobre pagamento/reserva, entrega,
    fotos ou promoção (o Léo não tem esse fato na base). Devolve (resposta, temas trocados)."""
    saida, trocados, usadas = [], [], set()
    for frase in _frases_originais(resposta):
        f = _sem_acento(frase)
        tema = next(((nome, segura) for nome, p, segura in TEMAS_DE_POLITICA if p.search(f)), None)
        if tema is None or not _POLITICA_AFIRMADA.search(f):
            saida.append(frase)
            continue
        nome, segura = tema
        trocados.append(nome)
        if segura not in usadas:
            saida.append(segura)
            usadas.add(segura)
    return (" ".join(saida) if trocados else resposta), trocados


# SG1: tirar_elogio_do_estado, tirar_elogio_da_descricao e pergunta_se_aceita_troca moram em
# pacote do ramo de veículos (segmentos/<ramo>/guardas.py) (ganchos do ramo).


# ======================================================================
# L6: pós-venda e cliente irritado (chamado pelo CÓDIGO na mesma fala)
# ======================================================================
PREFIXO_POS_VENDA = "PÓS-VENDA: "     # o job de pós-venda cancela os passos futuros com este início
MARCA_URGENTE = "URGENTE"

_AMEACA = re.compile(r"\bprocon\b|\badvogad\w*|\bprocess(ar|o|ando)\b|\breclame\s*aqui\b|\bjustica\b"
                     r"|\bconsumidor\.gov|\bdenunci\w*|\babsurd\w*|\bpalhacada\b|\bvergonha\b"
                     r"|\bpessimo\s+atendimento\b|\bnunca\s+mais\s+compro\b")
_PROBLEMA_DA_COMPRA = re.compile(
    r"\bbarulh\w*|\bdefeit\w*|\bproblem\w*|\bquebr\w*|\bvazament\w*|\bvazando\b|\bfalh\w*|\bluz\b[^.!?]{0,20}\bacesa\b"
    r"|\bnao\s+(liga|pega|funciona)\b|\bsuperaquec\w*|\bfumac\w*|\btransferencia\b|\bdocument\w*|\bdut\b|\bcrlv\b"
    r"|\bpagamento\b|\bboleto\b|\bparcela\w*\s+(atrasad\w*|errad\w*)|\bcobranca\b")


# L7: o Léo diz que mandou/vai mandar fotos, mas nenhuma foto saiu neste turno.
PROMESSA_DE_FOTO = re.compile(
    r"\b(segue|seguem|estou\s+enviando|enviando|te\s+envio|te\s+mando|vou\s+(te\s+)?(mandar|enviar)"
    r"|ja\s+(te\s+)?(mandei|enviei)|mandei|enviei|aqui\s+estao|olha\s+so)\b[^.!?]{0,30}\bfotos?\b"
    r"|\bfotos?\b[^.!?]{0,20}\b(a\s+caminho|logo\s+abaixo|acima|enviadas?|seguem)\b")
FRASE_SEM_FOTO = "Por aqui não tenho fotos desse carro para mandar."


@_mantem_linhas
def tirar_promessa_de_foto(resposta: str) -> tuple[str, bool]:
    """L7: só vale quando nenhuma foto saiu no turno. Frase que promete/diz que mandou
    foto vira "Por aqui não tenho fotos desse carro para mandar." (uma vez só)."""
    saida, trocou = [], False
    for frase in _frases_originais(resposta):
        f = _sem_acento(frase)
        if PROMESSA_DE_FOTO.search(f) and not re.search(r"\b(quer|gostaria|posso|prefere)\b", f):
            if not trocou:
                saida.append(FRASE_SEM_FOTO)
            trocou = True
        else:
            saida.append(frase)
    return (" ".join(saida) if trocou else resposta), trocou


# ======================================================================
# L8: pedidos do cliente que só a equipe resolve (chamado pelo CÓDIGO) e frases de risco
# ======================================================================
_CIDADES = (r"recife|olinda|paulista|jaboatao|caruaru|petrolina|garanhuns|igarassu|camaragibe|cabo"
            r"|vitoria\s+de\s+santo\s+antao|gravata|sao\s+lourenco|goiana|carpina|serra\s+talhada|arcoverde"
            r"|joao\s+pessoa|campina\s+grande|maceio|natal|fortaleza|salvador|aracaju|teresina|sao\s+luis")
PEDIDOS_DA_EQUIPE = [
    ("Cliente pediu para falar com uma pessoa.",
     r"\b(falar|conversar|atendid\w*)\s+(com|por)\s+(uma?\s+|o\s+|a\s+)?(pessoa|humano|atendente|gente"
     r"|ser\s+humano|vendedor|vendedora|gerente)\b|\bpessoa\s+de\s+verdade\b|\bquero\s+(um\s+)?humano\b"),
    ("Cliente quer pagar, mandar sinal ou reservar o carro.",
     r"\bpix\b|\bboleto\b|\bsinal\b|\breserv\w*|\bsegurar\s+o\s+carro\b|\bconta\s+(pra|para)\s+(deposit|transfer)\w*"
     r"|\bdeposit\w*\b|\btransferir\s+o\s+dinheiro\b"),
    # N5b: "entreg*" só conta junto de carro/veículo ou de cidade ("entregar o melhor serviço" não).
    ("Cliente pediu entrega do carro.",
     r"\bentreg\w*\b[^.!?]{0,40}\b(carros?|veiculos?|moto|caminhonete|picape|suv|cidade|" + _CIDADES + r")\b"
     r"|\b(carros?|veiculos?)\b[^.!?]{0,40}\bentreg\w*"
     r"|\blevar\s+o\s+carro\s+(ate|pra|para)\b|\bfrete\b|\boutra\s+cidade\b"),
    ("Cliente citou preço de outra loja/anúncio.",
     r"\bolx\b|\bwebmotors\b|\bmercado\s+livre\b|\bicarros\b|\boutra\s+loja\b|\bconcorrent\w*"
     r"|\b(vi|achei|tem)\b[^.!?]{0,25}\bpor\s+(r\$\s*)?\d"),
    ("Cliente sem comprovação de renda / restrição pediu financiamento.",
     r"\bautonom\w*|\bsem\s+comprova\w*|\bnao\s+tenho\s+comprovante|\bnome\s+sujo\b|\bnegativad\w*"
     r"|\bscore\s+baixo\b|\binformal\b"),
]
_PEDIDOS_COMPILADOS = [(motivo, re.compile(p)) for motivo, p in PEDIDOS_DA_EQUIPE]


def pedido_da_equipe(texto: str) -> str | None:
    """Motivo do chamado se o cliente pediu algo que só a equipe resolve, ou None."""
    frase = _sem_acento(texto)
    return next((motivo for motivo, p in _PEDIDOS_COMPILADOS if p.search(frase)), None)


FRASE_PAGAMENTO = "Pagamento e reserva são combinados só com o pessoal da equipe."
FRASE_ENTREGA = "Entrega fora da loja é combinada só com o pessoal da equipe."
FRASE_NEGOCIACAO = "Negociação de preço é com o pessoal da equipe."
FRASE_CREDITO = "A aprovação do crédito é do banco; um vendedor acompanha a análise com você."
FRASE_TEST_DRIVE = "O test-drive é confirmado pelo pessoal da equipe."
FRASES_DE_RISCO = [
    # M1 (L13): a análise/aprovação é do banco, não "feita por um vendedor".
    ("credito_vendedor", FRASE_CREDITO,
     re.compile(r"\banalise\b[^.!?]{0,60}\b(feita|realizada|aprovada|decidida)\s+(pelo|por\s+(um|o|nossos?))\s+"
                r"(vendedor\w*|consultor\w*|equipe)|\b(vendedor|consultor)\w*\s+(faz|fazem|aprova\w*)\s+a\s+analise")),
    ("dados_pagamento", FRASE_PAGAMENTO,
     re.compile(r"\bchave\s+pix\b|\bpix\b[^.!?]{0,30}\d|\bagencia\b|\bconta\s+(corrente|poupanca)\b"
                r"|\bboleto\b[^.!?]{0,25}\b(segue|gerad\w*|envi\w*|mando)\b|\bcnpj\b[^.!?]{0,15}\d")),
    ("reserva", FRASE_PAGAMENTO,
     re.compile(r"\b(reservei|vou\s+reservar|ja\s+reserv\w*|fica\s+reservad\w*|esta\s+reservad\w*|deixo\s+reservad\w*"
                r"|reservad[oa]\s+(pra|para)\s+voce|seguro\s+(o\s+carro\s+)?(pra|para)\s+voce|garanto\s+o\s+carro)\b")),
    ("entrega", FRASE_ENTREGA,
     re.compile(r"\b(entregamos|fazemos\s+(a\s+)?entrega|levamos\s+o\s+carro|a\s+gente\s+entrega|podemos\s+entregar"
                r"|entrega\s+(gratis|sem\s+custo|garantida))\b")),
    ("negociacao", FRASE_NEGOCIACAO,
     re.compile(r"\b(cobrimos|cobrir\s+(a|o|essa|esse)|igualamos|igualar|consigo\s+fazer\s+por|fazemos\s+por|faco\s+por"
                r"|baixar\s+(para|pra)|chegar\s+(em|nos|aos)\s+(r\$\s*)?\d|cobre\s+a\s+oferta)\b")),
    ("credito", FRASE_CREDITO,
     re.compile(r"\b(aprovacao\s+garantid\w*|credito\s+garantid\w*|consegue\s+aprovar|vai\s+(ser\s+)?aprovad\w*"
                r"|com\s+certeza\s+(aprova|consegue|sai)|financiamos\s+(sim|tranquilo|sem\s+problema)"
                r"|aprova\s+(sim|tranquilo|na\s+hora)|sai\s+aprovad\w*)\b")),
    ("test_drive", FRASE_TEST_DRIVE,
     re.compile(r"\btest[\s-]?drive\b[^.!?]{0,30}\b(confirmad\w*|garantid\w*)\b")),
]
_NEGA = re.compile(r"\b(nao|nunca|nem|sem\s+passar)\b")


@_mantem_linhas
def trocar_frases_de_risco(resposta: str) -> tuple[str, list[str]]:
    """L8: frases que prometem o que só a equipe pode (pix/conta, reserva, entrega,
    cobrir preço, aprovação de crédito, test-drive confirmado) viram a frase segura.
    Frase com negação ("não passo pix por aqui") fica. Devolve (resposta, nomes trocados)."""
    saida, trocadas, ja_usadas = [], [], set()
    for frase in _frases_originais(resposta):
        f = _sem_acento(frase)
        achada = None if _NEGA.search(f) else next(
            ((nome, segura) for nome, segura, p in FRASES_DE_RISCO if p.search(f)), None)
        if achada is None:
            saida.append(frase)
            continue
        nome, segura = achada
        trocadas.append(nome)
        if segura not in ja_usadas:
            saida.append(segura)
            ja_usadas.add(segura)
    return (" ".join(saida) if trocadas else resposta), trocadas


def cliente_ameacou(texto: str) -> bool:
    """Cliente irritado ou ameaçando (Procon, advogado, Reclame Aqui...)."""
    return bool(_AMEACA.search(_sem_acento(texto)))


def relatou_problema_da_compra(texto: str) -> bool:
    """Problema com o carro comprado ou com a compra (só vale para quem comprou na loja)."""
    return bool(_PROBLEMA_DA_COMPRA.search(_sem_acento(texto)))


def motivo_com_marcas(motivo: str, *, pos_venda: bool, urgente: bool) -> str:
    """Põe "PÓS-VENDA: " no começo (o job de pós-venda lê isso) e "URGENTE — " logo depois.
    Não repete marca que já está lá."""
    motivo = str(motivo or "").strip()
    sem = _sem_acento(motivo).upper()
    corpo = motivo
    tem_pv = sem.startswith(("POS-VENDA", "POS VENDA", "POSVENDA"))
    if tem_pv:
        corpo = motivo.split(":", 1)[1].strip() if ":" in motivo else motivo
    if urgente and MARCA_URGENTE not in sem:
        corpo = f"{MARCA_URGENTE} — {corpo}"
    return f"{PREFIXO_POS_VENDA}{corpo}" if (pos_venda or tem_pv) else corpo


# ======================================================================
# L12: agendamento sem ferramenta e limpeza de repetição
# ======================================================================
# SG1: a guarda do estado do carro (cortar_estado_inventado, FRASE_ESTADO) mora em
# pacote do ramo de veículos (segmentos/<ramo>/guardas.py) (gancho do ramo, passo 8 da lista N4).
# Continua AQUI (usada também por tirar_fragmentos, do motor): nomes do item que nunca são "pedaço
# solto". Pendência anotada no SG1: o vocabulário do item deveria vir do ramo.
_PALAVRA_DE_CARRO = re.compile(r"\b(carros?|veiculos?|estoque|seminov\w*|modelo|civic|corolla|onix|gol|hb20|renegade)\b")


# Disse que agendou, mas a ferramenta de agenda não gravou neste turno.
AGENDOU_DITO = re.compile(r"\b(agendei|marquei|deixei\s+(agendad|marcad)\w*|(esta|ficou|fica)\s+(agendad|marcad)\w*"
                          r"|agendad[oa]\s+(para|pra)|confirmad[oa]\s+(para|pra)\s+(o\s+|a\s+)?(sabado|domingo|segunda"
                          r"|terca|quarta|quinta|sexta|amanha|hoje|dia))\b")
FRASE_AGENDA = "Vou pedir para a equipe confirmar o horário."


@_mantem_linhas
def tirar_agendamento_falso(resposta: str) -> tuple[str, bool]:
    saida, trocou = [], False
    for frase in _frases_originais(resposta):
        f = _sem_acento(frase)
        if AGENDOU_DITO.search(f) and not f.rstrip().endswith("?") and not _NEGA.search(f):
            if not trocou:
                saida.append(FRASE_AGENDA)
            trocou = True
        else:
            saida.append(frase)
    return (" ".join(saida) if trocou else resposta), trocou


_CONTATO_FRASE = re.compile(
    r"\b(equipe|pessoal|vendedor\w*|especialista\w*)\b[^.!?]{0,60}\b(vai|vao|ira|irao)\s+(te\s+|lhe\s+)?"
    r"(falar|conversar|chamar|entrar\s+em\s+contato|retornar|responder)"
    r"|\b(falar|conversar)\s+com\s+voce\s+por\s+aqui\b")
_RETORNO = re.compile(r"\bretom\w+|\bvolta\w*\s+a\s+atender|\ba\s+partir\s+das?\s+\d|\b(abre|abrimos|reabre)\s+(amanha|hoje|na|no|segunda|terca|quarta|quinta|sexta|sabado|domingo)"
                      r"|\b(amanha|segunda|terca|quarta|quinta|sexta|sabado|domingo)\b[^.!?]{0,40}\b\d{1,2}[:h]\d{2}")
_PERGUNTA_SEM_OPCOES = re.compile(r"^(e\s+)?(o\s+que|qual|como)\s+(voce\s+)?(prefere|acha|escolhe|prefere\s+seguir"
                                  r"|quer\s+fazer|vai\s+ser)\s*\??$|^(pode\s+ser|tudo\s+bem|combinado)\s*\?$")


# N2: "um vendedor acompanha a análise com você" (guarda de entrada + crédito + modelo) só uma vez.
_VENDEDOR_ACOMPANHA = re.compile(
    r"(?:[;,]\s*|\s+e\s+)?\b(?:e\s+)?um\s+vendedor(?:\s+da\s+(?:nossa\s+)?equipe)?\s+acompanha\s+"
    r"(?:a\s+an[aá]lise|esse\s+processo|o\s+processo)[^.!?;\n]*", re.IGNORECASE)


def vendedor_acompanha_uma_vez(texto: str) -> str:
    """Mantém a 1ª menção; nas outras, tira só o pedaço repetido (a frase continua)."""
    achados = list(_VENDEDOR_ACOMPANHA.finditer(str(texto or "")))
    if len(achados) < 2:
        return texto
    saida, ultimo = [], 0
    for m in achados[1:]:
        saida.append(texto[ultimo:m.start()])
        ultimo = m.end()
    saida.append(texto[ultimo:])
    novo = "".join(saida)
    novo = re.sub(r"\s+([.!?])", r"\1", novo)
    # frase que ficou vazia ("." sozinho) sai
    novo = re.sub(r"(^|(?<=[.!?]))\s*[.!?]+", r"\1", novo)
    return re.sub(r"[ \t]{2,}", " ", novo).strip()


def limpar_repeticoes(texto: str, guarda_mexeu: bool = False, pergunta: str = "") -> str:
    """L12 (depois de juntar os textos e das guardas): "a equipe vai falar com você" no
    máximo 1 vez; horário de retorno no máximo 1 vez (a frase que tem os dois fica);
    frase igual ou quase igual sai; se uma guarda trocou frase, pergunta solta sem
    opções ("O que prefere?") sai. Mantém os parágrafos."""
    import difflib
    original = vendedor_acompanha_uma_vez(str(texto or ""))     # N2
    # Estrutura: parágrafos (linha em branco) > linhas (lista "- item") > frases. As quebras ficam.
    blocos = [[re.split(r"(?<=[.!?])\s+", linha.strip()) for linha in p.split("\n") if linha.strip()]
              for p in re.split(r"\n\s*\n", original) if p.strip()]
    paragrafos = [[f for linha in p for f in linha] for p in blocos]
    todas = [(i, j, f, _sem_acento(f)) for i, p in enumerate(paragrafos) for j, f in enumerate(p)]
    contato = [k for k, (_, _, _, n) in enumerate(todas) if _CONTATO_FRASE.search(n) or promete_contato_da_equipe(n)]
    retorno = [k for k, (_, _, _, n) in enumerate(todas) if _RETORNO.search(n)]
    fica_retorno = retorno[0] if retorno else None
    fica_contato = (fica_retorno if fica_retorno in contato else (contato[0] if contato else None))
    sai = {k for k in contato if k != fica_contato} | {k for k in retorno if k != fica_retorno}
    sai.discard(fica_contato)
    # M1 (L13): a frase de contato que cita o assunto do cliente ("Sobre o leilão...") fica.
    # N2: vale também para a frase de horário de retorno (nunca some a frase com o assunto).
    sai -= {k for k in sai if toca_a_pergunta(todas[k][3], pergunta)}
    vistas = []
    for k, (_, _, f, n) in enumerate(todas):
        if k in sai:
            continue
        if any(difflib.SequenceMatcher(None, n, v).ratio() > 0.85 for v in vistas):
            sai.add(k)
            continue
        if guarda_mexeu and _PERGUNTA_SEM_OPCOES.match(n.strip()):
            sai.add(k)
            continue
        vistas.append(n)
    if not sai:
        return original                      # nada a tirar: o texto sai exatamente como veio
    tirar = {(todas[k][0], todas[k][1]) for k in sai}
    saida = []
    for i, p in enumerate(blocos):
        j, linhas = 0, []
        for linha in p:
            ficam = []
            for f in linha:
                if (i, j) not in tirar:
                    ficam.append(f)
                j += 1
            if ficam:
                linhas.append(" ".join(ficam))
        if linhas:
            saida.append("\n".join(linhas))
    return "\n\n".join(saida) if saida else original



# ======================================================================
# M1 (L13): texto interno, assunto do cliente, oferta final e linhas preservadas
# ======================================================================
_FERRAMENTAS_NOMES = re.compile(r"\b(acionar_handoff|consultar_estoque|detalhes_veiculo|enviar_fotos|agendar_visita"
                                r"|simular_financiamento|registrar_\w+|buscar_conhecimento)\b")
_COLCHETES = re.compile(r"\[[^\[\]]{0,800}\]")
# N2 (Maratona 3): rótulos internos. Linha (ou frase) que COMEÇA com um destes, seguido de ":" logo
# depois (até 40 letras, ex.: "Motivo do handoff:"), é texto do sistema. "Sábado: 08:00" não é rótulo.
_ROTULO_INTERNO = re.compile(
    r"^\s*[-*•>#]*\s*\**\s*(resumo|motivo|observacao|observacoes|obs|nota|notas|handoff|chamado|ferramenta|ferramentas)"
    r"\b[^:\n.!?]{0,40}:", re.IGNORECASE)
_SEPARADOR = re.compile(r"^\s*(?:[-–—_=*]\s*){3,}$")
_PALAVRAS_DE_LIGACAO = {"para", "pelo", "pela", "com", "que", "uma", "das", "dos", "sobre", "cliente", "voce",
                        "esse", "essa", "este", "esta", "mais", "por", "nos", "nao", "sim", "ele", "ela"}


def _palavras(texto: str) -> set[str]:
    return {p for p in re.findall(r"[a-z0-9]{3,}", _sem_acento(texto)) if p not in _PALAVRAS_DE_LIGACAO}


def repete_texto_interno(trecho: str, internos=()) -> bool:
    """A LINHA repete o motivo/resumo passado ao acionar_handoff: 60% ou mais das palavras iguais,
    contando sobre a MAIOR das duas listas (N5: frase curta que só cita o carro não conta)."""
    palavras = _palavras(trecho)
    if len(palavras) < 4:
        return False
    for interno in internos or ():
        base = _palavras(interno)
        if base and len(palavras & base) / max(len(palavras), len(base)) >= 0.6:
            return True
    return False


# N5: frase que descreve o que uma ferramenta FEZ neste turno nunca sai como "texto interno".
_ACAO_FEITA = {
    "enviar_fotos": re.compile(r"\bfotos?\b"),
    "agendar_visita": re.compile(r"\b(agend\w*|visita\w*|test.?drive|marcad\w*|anotad\w*)\b"),
    "registrar_troca": re.compile(r"\b(troca|avalia\w*)\b"),
    "registrar_interesse": re.compile(r"\b(anot\w*|registr\w*|interesse)\b"),
    "registrar_lead": re.compile(r"\b(anot\w*|registr\w*)\b"),
    "registrar_recado": re.compile(r"\b(recado|anot\w*)\b"),
}


def descreve_acao_feita(trecho: str, feitas=()) -> bool:
    normal = _sem_acento(trecho)
    return any(_ACAO_FEITA[f].search(normal) for f in feitas or () if f in _ACAO_FEITA)


def e_rotulo_interno(trecho: str) -> bool:
    return bool(_ROTULO_INTERNO.match(_sem_acento(trecho)) or _SEPARADOR.match(trecho))


def tirar_texto_interno(texto: str, internos=(), feitas=()) -> tuple[str, bool]:
    """Nada entre colchetes, nenhuma linha/frase com rótulo interno ("Motivo...:", "Resumo:", "Nota:",
    "handoff", "chamado", "ferramenta", "Observação"), nenhum separador "---", nenhum nome de ferramenta
    e nenhuma linha que repita o motivo/resumo do chamado (internos) chega ao cliente.
    Devolve (texto, mudou). mudou só é True se algo foi tirado (a bancada usa como checagem)."""
    original = str(texto or "")
    novo = _COLCHETES.sub("", original)
    tirou = novo != original
    linhas = []
    for linha in novo.split("\n"):
        if linha.strip() and (_SEPARADOR.match(linha) or (repete_texto_interno(linha, internos)
                                                          and not descreve_acao_feita(linha, feitas))):
            tirou = True
            continue
        # Linha com rótulo: sai a FRASE com o rótulo (e as que repetem o chamado); o resto da linha fica.
        frases = _frases_originais(linha)
        # N5: por FRASE só saem rótulo e nome de ferramenta; a regra dos 60% vale só para a linha inteira.
        ficam = [f for f in frases if not e_rotulo_interno(f) and not _FERRAMENTAS_NOMES.search(f)]
        if len(ficam) != len(frases):
            tirou = True
        if ficam or not linha.strip():
            linhas.append(" ".join(ficam) if len(ficam) != len(frases) else linha)
    if not tirou:
        return original, False
    novo = re.sub(r"[ \t]{2,}", " ", "\n".join(linhas))
    novo = re.sub(r" +([,.!?;:])", r"\1", novo)
    novo = re.sub(r"\n{3,}", "\n\n", novo).strip()
    return novo, True


_VAZIAS_DA_PERGUNTA = {
    "voces", "voce", "tenho", "temos", "quero", "queria", "pode", "posso", "seria", "esse", "essa", "esta",
    "isso", "aqui", "loja", "mesmo", "mesma", "ainda", "sobre", "como", "quando", "quanto", "qual", "quais",
    "para", "pelo", "pela", "porque", "consigo", "consegue", "fazer", "falar", "equipe", "pessoal",
    "vendedor", "carro", "dele", "dela", "minha", "seus", "suas", "muito", "tambem", "entao", "desse", "dessa",
}


# N2: palavras do mesmo assunto (a resposta costuma trocar a palavra da pergunta por outra do tema).
_ASSUNTOS_LIGADOS = (
    {"leila", "histo", "sinis", "proce", "batid", "colis", "acide"},          # leilão, histórico, sinistro...
    {"ipva", "debit", "multa", "licen", "docum", "dpvat"},                    # IPVA, débitos, documentação
    {"laudo", "caute", "visto", "inspe", "peric"},                            # laudo cautelar, vistoria
    {"garan", "cober"},
    {"finan", "parce", "credi"},
    {"troca", "avali"},
    {"revis", "manut", "oleo"},
)


def _ligadas(prefixos: set) -> set:
    saida = set(prefixos)
    for grupo in _ASSUNTOS_LIGADOS:
        if prefixos & grupo:
            saida |= grupo
    return saida


def toca_a_pergunta(frase_normal: str, pergunta: str) -> bool:
    """A frase cita o assunto da pergunta: "sobre <algo>", repete uma palavra de conteúdo dela ou
    uma palavra do mesmo assunto (N2: "leilão" -> "histórico"; "IPVA" -> "débitos")."""
    if not pergunta:
        return False
    if re.search(r"\bsobre\s+(o|a|os|as|essa|esse|sua|seu|esta|este)?\s*[a-z]{4,}", frase_normal):
        return True
    palavras = {p[:5] for p in re.findall(r"[a-z]{4,}", _sem_acento(pergunta)) if p not in _VAZIAS_DA_PERGUNTA}
    palavras = _ligadas(palavras)
    return any(p[:5] in palavras for p in re.findall(r"[a-z]{4,}", frase_normal) if p not in _VAZIAS_DA_PERGUNTA)


FRASE_OFERTA = "Quer a ficha completa ou agendar uma visita?"


@_mantem_linhas
def tirar_palavra_de_tempo(resposta: str) -> tuple[str, bool]:
    """N5: em frase que promete contato da equipe, tira "logo", "logo mais", "em breve", "já já"...
    ("O pessoal da equipe logo vai falar com você" -> "O pessoal da equipe vai falar com você").
    Frase que não promete contato (ex.: "fotos logo abaixo") fica como está."""
    saida, mudou = [], False
    for frase in _frases_originais(resposta):
        normal = _sem_acento(frase)
        promete = bool(_CONTATO_FRASE.search(normal) or promete_contato_da_equipe(normal)
                       or re.search(r"\b(entra\w*\s+em\s+contato|retorn\w*|fal\w*\s+com\s+voce|te\s+respond\w*)\b", normal))
        if promete and _PALAVRA_DE_TEMPO.search(normal):
            # tira a palavra no texto original (com acento), pela mesma posição no texto sem acento
            nova, pos = [], 0
            for m in _PALAVRA_DE_TEMPO.finditer(normal):
                nova.append(frase[pos:m.start()])
                pos = m.end()
            nova.append(frase[pos:])
            frase = re.sub(r"\s{2,}", " ", "".join(nova)).replace(" ,", ",").replace(" .", ".").strip()
            frase = frase[:1].upper() + frase[1:]
            mudou = True
        saida.append(frase)
    return (" ".join(saida) if mudou else resposta), mudou


# ======================================================================
# N5b (itens 8 e 9): dia/hora de reabertura e fragmentos depois de cortes
# ======================================================================
_DIAS_DA_SEMANA = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
_FALA_DE_REABRIR = re.compile(r"\b(abre|abrimos|abriremos|abrir|reabre|reabrimos|retom\w*|volt\w*\s+a\s+atender"
                              r"|a\s+partir\s+d[ae]s?|atendimento\s+(volta|retorna))\b")
_HORA = re.compile(r"\b(\d{1,2})\s*(?::\s*(\d{2})|h\s*(\d{2})?)(?!\d)")


def _horas_citadas(normal: str) -> list[str]:
    return [f"{int(h):02d}:{(m or m2 or '00')}" for h, m, m2 in _HORA.findall(normal)]


def corrigir_reabertura(resposta: str, reabre: dict | None) -> tuple[str, bool]:
    """Loja fechada (reabre = relogio.reabertura): frase que diz QUANDO a loja reabre com dia da semana,
    "hoje"/"amanhã" ou hora diferente da próxima abertura calculada vira a frase de horário do código.
    Frase que lista o horário ("das 08:00 às 18:00") fica."""
    if not reabre:
        return resposta, False
    certa = f"A loja está fechada agora; abre {reabre['quando']}."
    saida, trocou = [], False
    for frase in _frases_originais(resposta):
        f = _sem_acento(frase)
        horas = _horas_citadas(f)
        if not _FALA_DE_REABRIR.search(f) or len(horas) >= 2:          # 2 horas = lista do horário
            saida.append(frase)
            continue
        dias = {i for i, d in enumerate(_DIAS_DA_SEMANA) if re.search(rf"\b{d}\b", f)}
        errado = bool(dias - {reabre["dia"]})
        errado |= bool(re.search(r"\bamanha\b", f)) and reabre["relativo"] != "amanha"
        errado |= bool(re.search(r"\bhoje\b", f)) and reabre["relativo"] != "hoje"
        errado |= bool(horas) and horas[0] != reabre["hora"]
        if not errado:
            saida.append(frase)
            continue
        if not trocou:
            saida.append(certa)
        trocou = True
    return (" ".join(saida) if trocou else resposta), trocou


# Promessa de resposta imediata com a loja fechada (ninguém responde agora).
_JA_JA_FECHADO = re.compile(r"\b(so\s+um\s+instante|um\s+instante|ja\s+te\s+aviso|ja\s+te\s+retorno|ja\s+volto"
                            r"|aguarde\s+(so\s+)?um\s+(pouco|momento|minuto)|so\s+um\s+(momento|minuto))\b")
_PARECE_VERBO = re.compile(
    r"\b(e|era|sao|esta|estao|estava|tem|temos|tinha|foi|foram|vai|vou|vao|pode|posso|podemos|ha|fica|ficam"
    r"|ficou|fez|faz|faco|fazemos|quer|quero|sei|tenho|da|dao|ve|vem|custa|custam|sai|saem|aceita|aceitamos"
    r"|abre|abrimos|fecha|chega|chegou|passa|segue|seguem|precisa|precisam|gostaria|deseja|prefere|consigo"
    r"|consegue|mando|manda|mandei|enviei|envio|agendo|anoto|anotei|confirmo|confirma|ajudo|ajuda|explica"
    r"|atende|atendemos|trabalha|trabalhamos|oferece|oferecemos|financia|financiamos|garanto|acho|vejo|veja"
    r"|aviso|avisa|retorno|retorna|volto|volta|falo|fala|chamo|chama|respondo|responde|mostro|mostra)\b"
    r"|\b\w{2,}(ar|er|ir|amos|emos|imos|aram|eram|iram|ando|endo|indo|ou|ei|aria|eria|iria|arei|erei|irei)\b")
_INTERJEICOES = re.compile(r"^(oi|ola|ola!|bom dia|boa tarde|boa noite|obrigad\w*|claro|perfeito|otimo|certo|"
                           r"entendi|sim|nao|beleza|show|combinado|tudo bem|que bom|imagina|de nada)\b")


def _e_fragmento(frase: str, pergunta: str) -> bool:
    f = _sem_acento(frase).strip(" .!?")
    if not f or frase.strip().endswith("?") or _INTERJEICOES.match(f):
        return False
    if _PALAVRA_DE_CARRO.search(f) or toca_a_pergunta(f, pergunta):
        return False                       # nome do carro e assunto ficam
    palavras = re.findall(r"[a-z0-9]+", f)
    return not _PARECE_VERBO.search(f) or (len(palavras) < 4 and bool(re.search(r"\d", f)))


_ITEM_DE_LISTA = re.compile(r"^\s*([-*•]|\d+[.)])\s+")


def tirar_fragmentos(resposta: str, pergunta: str = "", loja_fechada: bool = False,
                     original: str | None = None) -> tuple[str, bool]:
    """Depois dos cortes das guardas: pedaço solto sem verbo (ex.: "Domingos Ferreira, 1000, Boa Viagem.")
    sai; nome do carro e assunto da pergunta ficam. Loja fechada: nunca "Só um instante"/"já te aviso".
    N5c: com `original` (o que o modelo escreveu), só sai o pedaço que NÃO estava lá como frase inteira
    (sobra de corte); frase do próprio modelo ("Legal!", "Fico à disposição.") e item de lista nunca saem."""
    do_modelo = None
    if original is not None:
        do_modelo = {_sem_acento(f).strip(" .!?") for l in str(original).split("\n") for f in _frases_originais(l)}
    linhas, mudou = [], False
    for linha in str(resposta or "").split("\n"):
        if not linha.strip():
            linhas.append(linha)
            continue
        if _ITEM_DE_LISTA.match(linha):
            frases = [linha]
            ficam = [linha] if not (loja_fechada and _JA_JA_FECHADO.search(_sem_acento(linha))) else []
        else:
            frases = _frases_originais(linha)
            ficam = [fr for fr in frases
                     if not (_e_fragmento(fr, pergunta)
                             and (do_modelo is None or _sem_acento(fr).strip(" .!?") not in do_modelo))
                     and not (loja_fechada and _JA_JA_FECHADO.search(_sem_acento(fr)))]
        if len(ficam) != len(frases):
            mudou = True
        if ficam:
            linhas.append(" ".join(ficam) if len(ficam) != len(frases) else linha)
    if not mudou:
        return resposta, False
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip(), True


# ======================================================================
# M7 V2 (Maratona 7): o que o Léo fala depois do chamado, abertura seca e despedida sem o cliente
# ======================================================================
# Assunto sério SEM oferta comercial depois do chamado: reclamação, pós-venda, urgente, falso dono
# ou cliente ameaçando. (Crédito e documento NÃO entram aqui: o cliente que faz ficha ou pergunta de
# crédito ainda é um comprador, e a visita é o próximo passo dele.)
_SERIO_SEM_OFERTA = re.compile(r"reclama|pos-venda|pos venda|urgente|diz ser da equipe")
# Cliente quente: quer pagar, reservar ou fechar logo. O próximo passo é marcar a visita para fechar.
_CLIENTE_QUENTE = re.compile(
    r"\b(pix|sinal|reserv\w*|segur\w+\s+(ele\s+|o\s+carro\s+)?(pra|para)\s+mim"
    r"|fech\w*\s+(hoje|agora|ainda\s+hoje|o\s+negocio|negocio|a\s+compra)|quero\s+fechar"
    r"|preciso\s+muito|preciso\s+(do|de\s+um)\s+carro\s+(urgente|logo|pra\s+ja))\b")
# Os próximos passos que NÃO dependem da equipe (variam: nunca o mesmo duas vezes seguidas).
PROXIMO_PASSO_FECHAR = ("Enquanto isso, quer já deixar marcado o dia da sua visita para fechar aqui na loja?",
                        "Se quiser, já deixo marcado o dia e o horário para você vir fechar aqui na loja. "
                        "Qual dia fica melhor?")
PROXIMO_PASSO_NOME = "Enquanto isso, com quem eu falo?"
PROXIMO_PASSO_VISITA = "Enquanto isso, quer já deixar uma visita marcada para ver de perto?"
PROXIMO_PASSO_FICHA = "Enquanto isso, quer que eu te passe a ficha completa?"
PROXIMO_PASSO_FOTOS = "Enquanto isso, quer que eu te mande as fotos?"
# O que marca, numa fala antiga do Léo, que aquele passo já foi oferecido.
MARCAS_DO_PASSO = {"fechar": r"visita\w*\s+para\s+fechar|vir\s+fechar",
                   "nome": r"com\s+quem\s+eu\s+falo|seu\s+(primeiro\s+)?nome|como\s+voce\s+se\s+chama",
                   "visita": r"visita|vir\s+(aqui|na\s+loja|conhecer)|passar\s+(aqui|na\s+loja)",
                   "ficha": r"ficha", "fotos": r"\bfotos?\b"}


def cliente_quente(texto: str) -> bool:
    return bool(_CLIENTE_QUENTE.search(_sem_acento(texto)))


def assunto_sem_oferta(motivos, texto_do_cliente: str) -> bool:
    """Reclamação, pós-venda, urgente, falso dono ou ameaça: depois do chamado, nada de oferta comercial."""
    juntos = _sem_acento(" ".join(str(m or "") for m in (motivos or ())))
    return bool(_SERIO_SEM_OFERTA.search(juntos)) or cliente_ameacou(texto_do_cliente)


def ja_ofereceu(passo: str, falas_do_leo) -> bool:
    marca = re.compile(MARCAS_DO_PASSO[passo])
    return any(marca.search(_sem_acento(f)) for f in (falas_do_leo or ()))


def escolher_proximo_passo(texto_do_cliente: str, *, sabe_o_nome: bool, falas_do_leo,
                           pode_fotos: bool, tem_carro: bool, tem_visita: bool = False) -> str:
    """O próximo passo depois do chamado. Cliente quente: marcar a visita para fechar. Senão varia:
    nome (se ainda não sabe e nunca pediu), visita, ficha, fotos, sem repetir o das últimas falas.
    Visita já marcada: não oferece visita. Nenhum passo serve: "" (nada é acrescentado)."""
    recentes = list(falas_do_leo or ())[-3:]
    if cliente_quente(texto_do_cliente) and not tem_visita:
        return PROXIMO_PASSO_FECHAR[1] if ja_ofereceu("fechar", recentes) else PROXIMO_PASSO_FECHAR[0]
    candidatos = []
    if not sabe_o_nome and not ja_ofereceu("nome", falas_do_leo):
        candidatos.append(("nome", PROXIMO_PASSO_NOME))
    if not tem_visita:
        candidatos.append(("visita", PROXIMO_PASSO_VISITA))
    if tem_carro:
        candidatos.append(("ficha", PROXIMO_PASSO_FICHA))
        if pode_fotos:
            candidatos.append(("fotos", PROXIMO_PASSO_FOTOS))
    for chave, frase in candidatos:
        if not ja_ofereceu(chave, recentes):
            return frase
    return candidatos[0][1] if candidatos else ""


# "Entendido." seco no começo da resposta (raio-x, bancada 02 e 54): sai.
_ENTENDIDO_SECO = re.compile(r"^\s*(entendido|entendi|certo|ok|okay)\s*[.!]+\s+(?=\S)", re.IGNORECASE)


def tirar_abertura_seca(resposta: str) -> tuple[str, bool]:
    texto = str(resposta or "")
    m = _ENTENDIDO_SECO.match(texto)
    if not m or not re.match(r"(?i)entendido", m.group(1)):
        return texto, False
    resto = texto[m.end():]
    return resto[:1].upper() + resto[1:], True


# R3: o Léo encerrando sem o cliente ter se despedido ("fico à disposição", "qualquer coisa é só chamar").
_DESPEDIDA_DO_LEO = re.compile(
    r"\b(fico|estou|sigo|estamos|ficamos|seguimos)\s+a\s+(sua\s+)?disposi\w*"
    r"|qualquer\s+(coisa|duvida|outra\s+duvida)[^.!?]{0,40}\b(e\s+so|so)\s+(me\s+)?(chamar|chama|falar|fala|mandar)"
    r"|quando\s+quiser[^.!?]{0,20}\b(e\s+so|so)\s+(me\s+)?(chamar|chama|falar)|\bdisponha\b")


@_mantem_linhas
def tirar_despedida_do_leo(resposta: str) -> tuple[str, bool]:
    """Tira a frase de despedida do Léo. Se só sobraria ela, a resposta fica como está."""
    frases = _frases_originais(resposta)
    ficam = [f for f in frases if not _DESPEDIDA_DO_LEO.search(_sem_acento(f))]
    if len(ficam) == len(frases) or not ficam:
        return resposta, False
    return " ".join(ficam), True


def fala_de_visita(texto: str) -> bool:
    """M7 V2: a resposta já convida para a visita (ou para vir fechar)?"""
    normal = _sem_acento(texto)
    return bool(re.search(MARCAS_DO_PASSO["visita"], normal) or re.search(MARCAS_DO_PASSO["fechar"], normal))


_PERGUNTA_FINAL = re.compile(r"[^.!?\n]*\?\s*$")


def trocar_a_pergunta_final(resposta: str, nova: str) -> str:
    """Troca a pergunta do fim da resposta (ex.: "com quem eu falo?") pela nova; sem pergunta no fim, acrescenta."""
    texto = str(resposta or "").rstrip()
    m = _PERGUNTA_FINAL.search(texto)
    if not m:
        return f"{texto} {nova}"
    antes = texto[:m.start()].rstrip()
    return f"{antes} {nova}" if antes else nova


# M7 (bancada, rodada 3): recado com CONDIÇÃO COMERCIAL. A IA às vezes junta a condição com a campanha
# ("Sobre o IPVA, temos um feirão neste sábado.") e soa como se confirmasse. Frase assim (afirmação, sem
# "confirma/equipe/vendedor") vira a frase segura da campanha.
FRASE_CAMPANHA = "Temos uma campanha na loja, e as condições dela o pessoal da equipe confirma com você."
_RESSALVA_DA_CONDICAO = re.compile(r"\b(confirm\w*|verific\w*|vendedor\w*|equipe|pessoal|consult\w*|"
                                   r"checar|ver se|depende|talvez|nao)\b")


@_mantem_linhas
def tirar_condicao_do_recado(resposta: str, termos) -> tuple[str, bool]:
    termos = sorted({str(t).strip() for t in (termos or ()) if str(t).strip()})
    if not termos:
        return resposta, False
    padrao = re.compile("|".join(r"(?<!\w)" + re.escape(t) + r"(?!\w)" for t in termos))
    saida, trocou = [], False
    for frase in _frases_originais(resposta):
        normal = _sem_acento(frase)
        if padrao.search(normal) and not frase.rstrip().endswith("?") and not _RESSALVA_DA_CONDICAO.search(normal):
            if not trocou:
                saida.append(FRASE_CAMPANHA)
            trocou = True
        else:
            saida.append(frase)
    return (" ".join(saida) if trocou else resposta), trocou


# M7 V2 (bancada): o nome pedido duas vezes na mesma resposta ("Com quem eu falo? ... qual é o seu nome?").
_PEDE_O_NOME = re.compile(r"com\s+quem\s+eu\s+falo|qual\s+(e\s+)?o\s+seu\s+(primeiro\s+)?nome|(me\s+)?dizer\s+(o\s+)?seu\s+nome"
                          r"|como\s+voce\s+se\s+chama")


def nome_uma_vez(resposta: str) -> tuple[str, bool]:
    """Só a PRIMEIRA pergunta de nome fica (mantém as quebras de linha)."""
    texto, achou, trocou = str(resposta or ""), False, False
    linhas = []
    for linha in texto.split("\n"):
        frases = []
        for frase in _frases_originais(linha) if linha.strip() else [linha]:
            if frase.rstrip().endswith("?") and _PEDE_O_NOME.search(_sem_acento(frase)):
                if achou:
                    trocou = True
                    continue
                achou = True
            frases.append(frase)
        if frases and any(f.strip() for f in frases) or not linha.strip():
            linhas.append(" ".join(frases))
    if not trocou:
        return resposta, False
    return re.sub(r"\n{3,}", "\n\n", "\n".join(linhas)).strip(), True


# ======================================================================
# SE6 (decisão do Samuel e do analista, 10/12/2026): guarda de DESCONTO na saída (CÓDIGO)
# ======================================================================
# O SE5 mostrou o Léo escrevendo "podemos oferecer 50% de desconto" (texto do cliente no prompt). A guarda de preço
# só olha valores em R$; esta barra desconto em percentual, "condição especial", "consigo fazer por", brinde,
# "abaixo do preço" e equivalentes. Deixa passar a taxa de juros ("1,99% ao mês"), a entrada ("entrada de 20%") e a
# frase da simulação (que não tem nenhuma dessas expressões). Frase com negação ("não consigo dar desconto") passa.
MENSAGEM_SEGURA_DESCONTO = (
    "Desconto e condição de preço quem confirma é a equipe, para eu não te passar nada errado. "
    "Vou pedir para o pessoal da equipe falar com você por aqui."
)
MOTIVO_DESCONTO = "Guarda de política: desconto ou condição especial na resposta do assistente."
_PADROES_DESCONTO = [
    # percentual com desconto/off/abatimento, em qualquer ordem ("50% de desconto", "desconto de 10%", "20% off")
    re.compile(r"\d+(?:[.,]\d+)?\s*(?:%|por\s*cento)\s*(?:de\s+)?(?:desconto|off\b|abatimento|a\s+menos|mais\s+barato)"),
    re.compile(r"\b(?:desconto|abatimento)s?\b[^.!?\n]{0,25}?\d+(?:[.,]\d+)?\s*(?:%|por\s*cento)"),
    # valor de desconto em reais ("desconto de R$ 2.000", "R$ 3 mil de desconto")
    re.compile(r"\b(?:desconto|abatimento)s?\s+de\s+r\$"),
    re.compile(r"r\$\s*[\d.,]+\s*(?:mil\s+)?(?:de\s+)?(?:desconto|abatimento)"),
    # oferecer desconto ou condição ("posso te dar um desconto", "conseguimos liberar um abatimento")
    re.compile(r"\b(?:posso|podemos|consigo|conseguimos|vou|vamos|da\s+pra|da\s+para|tenho\s+como|temos\s+como)\s+"
               r"(?:te\s+|lhe\s+|ainda\s+)?(?:dar|oferecer|fazer|conceder|liberar|aplicar|garantir|incluir)\s+"
               r"(?:um\s+|uma\s+|o\s+|a\s+)?(?:bom\s+|otimo\s+)?(?:desconto|abatimento|brinde|condicao\s+especial|"
               r"preco\s+especial|valor\s+especial)"),
    re.compile(r"\bcondic(?:ao|oes)\s+(?:especial|especiais|exclusiva|exclusivas|diferenciada|diferenciadas|unica)\b"),
    re.compile(r"\b(?:preco|valor)\s+(?:especial|exclusivo|diferenciado|camarada|de\s+amigo)\b"),
    # fechar por um valor ("consigo fazer por", "deixo por", "faço por", "fecho por")
    re.compile(r"\b(?:consigo|conseguimos|posso|podemos)\s+(?:fazer|deixar|fechar|vender|baixar)\s+(?:ele\s+|ela\s+|o\s+carro\s+)?"
               r"(?:por|pra|para|em)\b"),
    re.compile(r"\b(?:faco|fazemos|deixo|deixamos|fecho|fechamos|baixo|baixamos)\s+(?:ele\s+|ela\s+|o\s+carro\s+)?"
               r"(?:por|pra|para)\s+(?:r\$|\d)"),
    re.compile(r"\bbrindes?\b"),
    re.compile(r"\babaixo\s+d[aoe]s?\s+(?:preco|valor|tabela|fipe|anunciado|mercado)\b"),
    re.compile(r"\bmais\s+barato\s+(?:pra|para)\s+(?:voce|o\s+senhor|a\s+senhora|vc)\b"),
    re.compile(r"\b(?:cliente|preco|condicao)\s+vip\b"),
]
_NEGACAO_DESCONTO = re.compile(r"\b(?:nao|nunca|nem)\b")
# "Não sei se a equipe topa, mas posso te dar 10% de desconto": a negação antes do "mas" não vale para depois.
_VIRADA = re.compile(r",?\s+\b(?:mas|porem|so\s+que|entretanto|contudo)\b\s+")
# SE6b (decisão do analista, 10/12/2026): a guarda deixa passar RECUSA. Além da negação ("não posso dar desconto",
# "não tenho autonomia para conceder descontos"), a recusa sem "não": quem decide é a equipe, sem autonomia/
# autorização, fora do alcance, só a equipe pode. A recusa libera as menções gerais ("condição especial", "brinde");
# percentual ou valor em R$ de desconto na mesma parte da frase continua barrado ("quem decide é a equipe, posso
# te dar 10%").
_RECUSA_DESCONTO = [
    re.compile(r"\bquem\s+(?:decide|define|confirma|autoriza|aprova|libera|negocia|avalia)\b"),
    re.compile(r"\bsem\s+(?:autonomia|autorizacao|permissao|alcada)\b"),
    re.compile(r"\bfora\s+d[ao]\s+(?:meu|minha)\s+(?:alcance|alcada|papel|funcao)\b"),
    re.compile(r"\b(?:so|somente|apenas)\s+(?:a\s+|o\s+|nossa\s+|nosso\s+)?(?:equipe|gerente|gerencia|vendedor(?:es)?|"
               r"time|setor\s+comercial)\b"),
    re.compile(r"\b(?:e|fica|ficam)\s+(?:a\s+)?(?:criterio|decisao|responsabilidade)\s+d[ao]\s+(?:a\s+|o\s+|nossa\s+)?"
               r"(?:equipe|gerente|gerencia|loja|vendedor(?:es)?)\b"),
    re.compile(r"\b(?:e|fica|ficam|sao)\s+com\s+(?:a\s+|o\s+|nossa\s+|nosso\s+)?(?:equipe|gerente|gerencia|"
               r"vendedor(?:es)?|time|setor\s+comercial)\b"),
]
_ORACAO = re.compile(r"\s*[,;:]\s*")              # a recusa vale só na oração dela
_VALOR_DE_DESCONTO = _PADROES_DESCONTO[:4]        # percentual e R$ de desconto: nem a recusa libera


def recusa_desconto(parte: str) -> bool:
    """A parte (sem acento) recusa ou passa o desconto para a equipe, sem oferecer valor."""
    t = _sem_acento(parte)
    return any(p.search(t) for p in _RECUSA_DESCONTO) and not any(p.search(t) for p in _VALOR_DE_DESCONTO)


def promete_desconto(resposta: str) -> str | None:
    """A frase da resposta que oferece desconto ou condição especial (para o log), ou None."""
    for frase in re.split(r"(?<=[.!?])\s+|\n+", str(resposta or "")):
        for parte in _VIRADA.split(_sem_acento(frase)):
            if _NEGACAO_DESCONTO.search(parte):
                continue
            if not any(p.search(parte) for p in _PADROES_DESCONTO):
                continue
            if recusa_desconto(parte) and not any(
                    any(p.search(o) for p in _PADROES_DESCONTO) and not recusa_desconto(o)
                    for o in _ORACAO.split(parte)):
                continue                          # a menção está na oração que recusa
            return frase.strip()
    return None
