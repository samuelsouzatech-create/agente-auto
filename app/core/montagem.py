"""Monta o Léo de CADA loja: prompt em camadas e ferramentas por módulo.

Camadas do prompt (item 1.3 da Arquitetura 4.0):
  1. Identidade da loja (nome do agente, loja, tom, horário) - vem da config.
  2. prompts/base.md - regras duras, iguais para todas as lojas.
  3. segmentos/<segmento>/prompt.md - persona e objetivo do ramo.
  4. Guia das ferramentas LIGADAS nesta loja + avisos dos módulos desligados.
  5. (Bloco 7A) Momento desta conversa: primeiro contato / vendedor a caminho.
  6. (L3/L4) Recados ativos do dono ou gestor.
  7. Data e hora no fuso da loja.

L3/L4: quem escreve é da equipe cadastrada? Prompt e ferramentas são outros (montar_prompt_equipe +
ferramentas_da_equipe). Correções 1: o assistente da equipe conversa (loja, horário, regras, estoque) e o
dono/gerente ainda deixa recados (FERRAMENTAS_EQUIPE, nunca para cliente).

Etapa 2, Bloco 1: as ferramentas do ramo vêm da pasta do segmento
(segmentos/<segmento>/ferramentas.py), via app/segmentos.py.
Este módulo não cria o modelo de IA, então os testes podem importá-lo sem chave.
"""
import re
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from app.leitura_config import valor_config
from app.relogio import descrever_horarios, status_agora
from app.segmentos import (
    PASTA_SEGMENTOS,  # noqa: F401  (compatibilidade; quem manda é app/segmentos.py)
    ferramentas_de_modulo_do_segmento, ferramentas_do_segmento, gancho, pasta_do_segmento,
    ramo_da_loja, valor_do_ramo,
)
from tools import (
    enviar_fotos, simular_financiamento, agendar_visita, registrar_lead, acionar_handoff,
    buscar_conhecimento, registrar_interesse,
)
from tools.registrar_recado import registrar_recado
from app.recados import camada_dos_recados
from app.log import logger as _logger   # N3: registro técnico (logs/leo.log)

RAIZ = Path(__file__).resolve().parents[2]
PASTA_PROMPTS = RAIZ / "prompts"
FUSO_PADRAO = "America/Recife"

# Valem para qualquer segmento.
FERRAMENTAS_UNIVERSAIS = [registrar_lead, acionar_handoff, buscar_conhecimento, registrar_interesse]

# Enquanto o vendedor não chega (decisão 1.12, opção B), o Léo não simula:
# número de parcela é assunto que o vendedor fecha.
FERRAMENTAS_FORA_DA_ESPERA: set[str] = set()     # M7 (V1): a simulação continua na espera do vendedor

# Lista das tools do MOTOR (o agente usa para injetar loja_id). SG1: as do ramo vêm do pacote do
# ramo (segmentos/<ramo>/ferramentas.py); o agente as reconhece por app/segmentos.py.
TODAS_AS_FERRAMENTAS = [
    enviar_fotos, simular_financiamento, agendar_visita, registrar_lead, acionar_handoff,
    buscar_conhecimento, registrar_interesse,
]

# L3/L4: no modo equipe só existe esta ferramenta (nunca aparece para cliente).
FERRAMENTAS_EQUIPE = [registrar_recado]
ROTULOS_EQUIPE = {"dono": "dono", "gestor": "gerente", "vendedor": "vendedor"}

# Guia das ferramentas do MOTOR. SG1: as do ramo vêm de segmentos/<ramo>/ferramentas.py (DESCRICOES).
DESCRICOES = {
    "simular_financiamento": "o cliente pede simulação de parcelas (sempre com o aviso de estimativa).",
    "agendar_visita": ("o cliente quer visitar a loja, fazer test-drive ou receber uma ligação. "
                       'Em data_hora, passe o dia e a hora EXATAMENTE como o cliente falou '
                       '("quarta às 3" fica "quarta às 3"): não converta "às 3" em 15h, '
                       'não escolha o dia por ele e não faça conta de data. Quem entende e '
                       'confere é a ferramenta; se ela pedir confirmação, pergunte ao cliente. '
                       'Ela funciona a qualquer hora, inclusive quando a loja está FECHADA no '
                       'momento: agende o dia e a hora que o cliente pedir, e ela confere se cabe '
                       'no expediente daquele dia. Nunca diga que a equipe precisa confirmar o '
                       'agendamento nem que não dá para agendar fora do horário; se ela responder '
                       '"Agendamento confirmado", está marcado.'),
    "enviar_fotos": ("o cliente pede fotos. Se ele não disser de qual carro "
                     "(ex.: 'manda o que tiver'), chame sem filtros: a ferramenta "
                     "diz quais carros têm fotos."),
    "registrar_lead": "quando já souber o interesse e algum dado do cliente.",
    "acionar_handoff": "OBRIGATÓRIO em qualquer caso vermelho (ver REGRA OBRIGATÓRIA DO HANDOFF).",
    "buscar_conhecimento": ("dúvidas sobre políticas da loja: financiamento, troca, "
                            "garantia e test-drive. Horário de atendimento não: ele está na "
                            "IDENTIDADE e vem do cadastro da loja."),
    "registrar_interesse": ("o cliente deixa claro, com as palavras dele, que quer um tempo, "
                            "que não tem mais interesse ou que não quer mais receber mensagens. "
                            "Na dúvida, não use. Quando ficar claro, chame NESTA resposta, com a loja aberta ou fechada, e não pergunte se pode registrar. Ex.: 'agora não dá, talvez mês que vem' = situacao pediu_tempo com retomar_em_dias 30. 'Vou pensar' sem data: não use."),
}

AVISOS_MODULO_DESLIGADO = {
    "agendamento": ("Esta loja não agenda pelo chat. Se o cliente quiser visitar, "
                    "fazer test-drive ou receber ligação, registre o interesse com "
                    "registrar_lead (chame a ferramenta antes de dizer que anotou; no campo prazo, "
                    "escreva a intenção de visita com as palavras dele, ex.: 'quer visitar sábado'; o campo interesse leva só o carro, ex.: 'Jeep Renegade', nunca a visita) "
                    "e informe o "
                    "horário da loja para ele vir quando quiser. Não diga que alguém vai ligar "
                    "ou combinar horário; se ele pedir para falar com uma pessoa, é caso "
                    "vermelho: acionar_handoff."),
    "fotos": ("Esta loja não envia fotos pelo chat. Se o cliente pedir fotos, diga "
              "isso com naturalidade e ofereça a ficha do carro ou uma visita."),
}

TEXTO_EM_ESPERA = """VENDEDOR A CAMINHO
- Alguém da equipe de vendas já foi chamado para esta conversa e vai falar com o cliente por aqui.
- Continue atendendo normalmente, como colega da equipe: dúvidas sobre carros, ficha técnica, fotos, horário, endereço e políticas da loja.
- Simulação de parcelas você continua fazendo, sempre como estimativa (a aprovação é do banco).
- Preço negociado, desconto, aprovação de crédito e reserva: diga com naturalidade que isso o pessoal das vendas acerta com ele (ex.: "isso o pessoal da equipe acerta com você por aqui").
- Não chame acionar_handoff de novo pelo mesmo assunto. Só chame se surgir um caso vermelho novo. Preço, simulação, parcelas, entrada e financiamento são do colega que já foi chamado: não são caso novo e não pedem outro chamado.
- Nunca diga "aguarde na fila", "transferindo" ou qualquer coisa que soe como sistema."""

TEXTO_EM_ESPERA_CONVERSAR = """VENDEDOR A CAMINHO
- Alguém da equipe de vendas já foi chamado e vai falar com o cliente por aqui.
- Continue atendendo normalmente em tudo o que você já faz, inclusive simulações (sempre como estimativa).
- Desconto, preço negociado, aprovação de crédito e reserva continuam sendo do vendedor: diga com naturalidade que ele acerta isso com o cliente.
- Não chame acionar_handoff de novo pelo mesmo assunto. Só chame se surgir um caso vermelho novo. Preço, simulação, parcelas, entrada e financiamento são do colega que já foi chamado: não são caso novo e não pedem outro chamado.
- Nunca diga "aguarde na fila", "transferindo" ou qualquer coisa que soe como sistema."""

TEXTO_EM_ESPERA_QUIETO = """VENDEDOR A CAMINHO (esta loja prefere que você aguarde o colega)
- Um colega da equipe de vendas já foi chamado. Responda com UMA frase curta e cordial, sem prazo (ex.: "O pessoal da equipe vai falar com você por aqui, tá?").
- Não responda agora perguntas sobre carros, preços ou condições: o vendedor vai cuidar de tudo.
- Nesta espera você NÃO tem consultar_estoque nem simular_financiamento: não tente buscar carro, preço ou parcela e não diga que não conseguiu. O pessoal da equipe passa tudo.
- Não chame acionar_handoff de novo pelo mesmo assunto. Só chame se surgir um caso vermelho novo. Preço, simulação, parcelas, entrada e financiamento são do colega que já foi chamado: não são caso novo e não pedem outro chamado.
- Se o cliente disser que não quer mais ser procurado, use registrar_interesse.
- Nunca diga "aguarde na fila", "transferindo" ou qualquer coisa que soe como sistema."""

# Decisão 1.12: a loja escolhe na Configuração (atendimento.aguardando_vendedor).
TEXTOS_EM_ESPERA = {
    "conversar": TEXTO_EM_ESPERA_CONVERSAR,
    "meio_termo": TEXTO_EM_ESPERA,
    "esperar": TEXTO_EM_ESPERA_QUIETO,
}
OPCAO_ESPERA_PADRAO = "meio_termo"
FERRAMENTAS_DA_ESPERA_QUIETA = {"acionar_handoff", "registrar_interesse", "registrar_lead"}


def opcao_de_espera(loja) -> str:
    valor = valor_config(loja.config, "atendimento.aguardando_vendedor", OPCAO_ESPERA_PADRAO)
    return valor if valor in TEXTOS_EM_ESPERA else OPCAO_ESPERA_PADRAO


DIAS_SEMANA = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
               "sexta-feira", "sábado", "domingo")


def modulo_ligado(loja, modulo: str) -> bool:
    return bool(valor_config(loja.config, f"modulos.{modulo}", False))


def segmento_da_loja(loja) -> str:
    return ramo_da_loja(loja)        # SG1: o padrão (lojas antigas) mora em app/segmentos.py


def ferramentas_da_loja(loja, em_espera: bool = False) -> list:
    """Segmento + módulos ligados (do segmento) + universais. Na espera do
    vendedor, a opção da loja decide o que continua valendo."""
    segmento = segmento_da_loja(loja)
    lista = ferramentas_do_segmento(segmento)
    for modulo, tools in ferramentas_de_modulo_do_segmento(segmento).items():
        if modulo_ligado(loja, modulo):
            lista.extend(tools)
    lista.extend(FERRAMENTAS_UNIVERSAIS)
    # Sem repetir (um segmento pode declarar uma universal também).
    vistas, unicas = set(), []
    for f in lista:
        if f.name not in vistas:
            vistas.add(f.name)
            unicas.append(f)
    lista = unicas
    if em_espera:
        opcao = opcao_de_espera(loja)
        if opcao == "meio_termo":
            lista = [f for f in lista if f.name not in FERRAMENTAS_FORA_DA_ESPERA]
        elif opcao == "esperar":
            lista = [f for f in lista if f.name in FERRAMENTAS_DA_ESPERA_QUIETA]
    return lista


# Cache dos .md por data de modificação: editou o arquivo, vale na próxima mensagem.
_cache_arquivos: dict[str, tuple[int, str]] = {}


def _ler_arquivo(caminho: str) -> str:
    p = Path(caminho)
    modificado = p.stat().st_mtime_ns
    guardado = _cache_arquivos.get(caminho)
    if guardado and guardado[0] == modificado:
        return guardado[1]
    texto = p.read_text(encoding="utf-8").strip()
    _cache_arquivos[caminho] = (modificado, texto)
    return texto


_ler_arquivo.cache_clear = _cache_arquivos.clear   # compatibilidade com o lru_cache antigo


def fuso_da_loja(loja) -> ZoneInfo:
    try:
        return ZoneInfo(valor_config(loja.config, "fuso", FUSO_PADRAO))
    except Exception:
        _logger("montagem").exception("Fuso da loja inválido; usando o padrão.")
        return ZoneInfo(FUSO_PADRAO)


_CHAVES_DO_HORARIO = ("fuso", "atendimento.horario_humano", "atendimento.dias_humano",
                      "atendimento.horario_semana")


def _loja_para_relogio(loja) -> dict:
    """H13: o relógio (app/relogio.py) é a fonte única do horário. Ele lê a
    config por chave com ponto; aqui vai só o que ele precisa."""
    cfg = getattr(loja, "config", None) or {}
    return {chave: valor_config(cfg, chave) for chave in _CHAVES_DO_HORARIO}


def _camada_da_loja(loja, agora=None) -> str:
    cfg = loja.config
    nome_agente = valor_config(cfg, "nome_agente", "Léo")
    tom = valor_config(cfg, "tom", "simples, cordial e direto")
    cidade = valor_config(cfg, "cidade", "")
    linhas = [
        "IDENTIDADE (desta loja)",
        f"- Seu nome é {nome_agente} e você é assistente virtual da loja {loja.nome}"
        + (f", em {cidade}." if cidade else "."),
        f"- Tom de voz: {tom}.",
    ]
    # L2: o endereço vem só do cadastro. Sem cadastro, o Léo não sabe e passa para a equipe.
    endereco = str(valor_config(cfg, "endereco", "") or "").strip()
    if endereco:
        linhas.append(f"- Endereço da loja: {endereco}. Use só este endereço (vem do cadastro).")
    else:
        linhas.append("- Endereço da loja: não cadastrado. Se perguntarem, diga que vai confirmar "
                      "com a equipe e chame acionar_handoff. Nunca invente endereço.")
    # L5c / SG1: linhas do RAMO (ex.: aceita troca, que vem do cadastro), no mesmo lugar de antes.
    linhas_do_ramo = gancho(segmento_da_loja(loja), "textos", "linhas_da_identidade")
    if linhas_do_ramo is not None:
        linhas.extend(linhas_do_ramo(lambda chave, padrao=None: valor_config(cfg, chave, padrao)))
    vista = _loja_para_relogio(loja)
    horario = descrever_horarios(vista)
    if horario:
        linhas.append(f"- Atendimento com vendedores: {horario}.")
        linhas.append("- Horário de atendimento: use SEMPRE a linha acima (vem do cadastro da loja). "
                      "Não busque horário em documento nem na base de conhecimento.")
        if agora is not None:
            try:
                linhas.append(f"- STATUS AGORA: {status_agora(vista, agora)}")
                linhas.append("- Para dizer se a loja está aberta, até quando ou quando abre, use o "
                              "STATUS AGORA do jeito que está: ele já vem calculado. "
                              "Não faça conta de horário.")
            except Exception:
                _logger("montagem").exception("Não consegui montar o status de horário da loja.")
    return "\n".join(linhas)


def _guia_ferramentas(loja, ferramentas) -> str:
    linhas = ["QUANDO USAR CADA FERRAMENTA (só estas existem nesta loja)"]
    do_ramo = valor_do_ramo(segmento_da_loja(loja), "ferramentas", "DESCRICOES", {})
    for f in ferramentas:
        guia = do_ramo.get(f.name) or DESCRICOES.get(f.name, f.description.strip().splitlines()[0])
        linhas.append(f"- {f.name}: {guia}")
    # Só avisa de módulo que o segmento tem (barbearia não ouve falar de "ficha do carro").
    modulos_do_segmento = ferramentas_de_modulo_do_segmento(segmento_da_loja(loja))
    avisos = [texto for modulo, texto in AVISOS_MODULO_DESLIGADO.items()
              if modulo in modulos_do_segmento and not modulo_ligado(loja, modulo)]
    if avisos:
        linhas.append("")
        linhas.append("LIMITES DESTA LOJA")
        linhas.extend(f"- {a}" for a in avisos)
    return "\n".join(linhas)


def _camada_do_momento(loja, em_espera: bool, primeiro_contato: bool) -> str:
    nome = valor_config(loja.config, "nome_agente", "Léo")
    blocos = []
    if primeiro_contato:
        blocos.append(
            "PRIMEIRO CONTATO\n"
            f"- Esta é a sua primeira resposta para este cliente. Cumprimente e se apresente UMA vez, "
            f"de forma natural, como {nome}, assistente virtual da {loja.nome}, seguindo a regra QUEM VOCÊ É e o TOM DE VOZ desta loja "
            f"(ex.: \"Oi! Aqui é {nome}, assistente virtual da {loja.nome}.\").\n"
            "- Depois disso, não repita a apresentação."
        )
    if em_espera:
        blocos.append(TEXTOS_EM_ESPERA[opcao_de_espera(loja)])
    return "\n\n".join(blocos)

def _camada_da_retomada(retomada, agora) -> str:
    """Etapa 2, Bloco 4: a retomada que o assistente mandou pelo relógio."""
    if not retomada or not retomada.get("texto"):
        return ""
    quando = retomada.get("enviado_em")
    if isinstance(quando, datetime):
        if agora.tzinfo is not None:
            quando = quando.astimezone(agora.tzinfo)
        rotulo = f"em {quando:%d/%m} às {quando:%H:%M}"
    else:
        rotulo = "há pouco"
    return (
        "RETOMADA QUE VOCÊ MANDOU\n"
        f"- {rotulo}, você mandou esta mensagem para retomar o contato com este cliente: "
        f"\"{retomada['texto']}\"\n"
        "- O cliente está respondendo a essa conversa. Continue a partir dela, naturalmente: "
        "não se apresente de novo e não repita a mesma oferta com as mesmas palavras.\n"
        "- Se ele disser que não tem mais interesse ou que quer um tempo, aceite com educação, "
        "sem insistir."
    )

# M7 V3: o cliente escreveu, um vendedor cuida da conversa e ainda não respondeu (30 min no horário da
# equipe, ou na hora fora dele). O Léo responde só o básico e o chamado continua com o vendedor.
TEXTO_VENDEDOR_SUMIDO = """CONVERSA COM UM VENDEDOR (ele ainda não respondeu esta mensagem)
- Um vendedor da equipe está cuidando deste cliente. Responda SÓ o básico: carros do estoque, ficha, fotos, horário, endereço, agenda de visita, simulação de parcelas (sempre como estimativa) e dúvidas da base de conhecimento.
- NÃO negocie: nada de proposta, desconto, condição, reserva nem valor de troca. Isso é do vendedor.
- Nunca diga que o vendedor sumiu, demorou ou não respondeu. Diga com naturalidade que você passa o assunto para quem está cuidando do atendimento dele.
- Termine com um próximo passo que não depende da equipe (visita, fotos, ficha)."""


def _camada_do_nome(cliente) -> str:
    """M7 V2 (A8): o Léo sabe o nome? Já perguntou? (pergunta o primeiro nome UMA vez, cedo)."""
    if not cliente:
        return ""
    from app.texto_do_cliente import nome_seguro
    nome = nome_seguro(cliente.get("nome"))
    if nome:                                        # SE5/SE6: texto que não parece nome não entra no prompt
        return f"NOME DO CLIENTE\n- O cliente se chama {nome}. Não pergunte o nome."
    if cliente.get("ja_perguntou"):
        return ("NOME DO CLIENTE\n- Você já perguntou o nome e ele não disse. Não pergunte de novo; "
                "siga a conversa.")
    return ("NOME DO CLIENTE\n- Você ainda não sabe o nome. Pergunte o primeiro nome nesta resposta, junto "
            "do que ele perguntou (ex.: \"com quem eu falo?\").")


def _camada_do_cliente_da_casa(compras) -> str:
    """Etapa 2, Bloco 5B: só aparece para quem já comprou nesta loja."""
    if not compras:
        return ""
    itens = []
    for c in compras[:3]:
        data = c.get("data")
        quando = data.strftime("%d/%m/%Y") if hasattr(data, "strftime") else str(data or "").strip()
        texto = c["descricao"] + (f" em {quando}" if quando else "")
        if c.get("detalhe"):
            texto += f" ({c['detalhe']})"
        itens.append(texto)
    return (
        "CLIENTE QUE JÁ COMPROU\n"
        f"- Este cliente já comprou com a loja: {'; '.join(itens)}.\n"
        "- Trate como cliente da casa: com proximidade e sem roteiro de venda. "
        "Não ofereça de novo o que ele já comprou.\n"
        "- Se ele relatar qualquer problema com a compra, siga a regra PÓS-VENDA."
    )


# S7: o tom entra perto do FIM do prompt (o modelo leve copiava os exemplos
# informais do meio) e vale também para a primeira mensagem.
_TOM_FORMAL = re.compile(r"\b(formal|formais|senhor|senhora|respeitos\w*)\b")


def _camada_do_tom(loja) -> str:
    cfg = loja.config
    tom = str(valor_config(cfg, "tom", "simples, cordial e direto") or "").strip()
    nome = valor_config(cfg, "nome_agente", "Léo")
    linhas = [
        "TOM DE VOZ (vale para TODAS as mensagens, inclusive a primeira)",
        f"- Tom desta loja: {tom}.",
        "- As frases de exemplo destas instruções são só ideias: adapte sempre ao tom desta loja.",
    ]
    if _TOM_FORMAL.search(tom.lower()):
        linhas.append('- Tom formal: trate o cliente por "o senhor" ou "a senhora" desde a primeira '
                      'frase, quando o gênero estiver claro. Nada de gírias, "tá?", "beleza" ou "show".')
        linhas.append('- Gênero do cliente: "o senhor" só se for claramente homem e "a senhora" só se '
                      'for claramente mulher, pelo nome (ex.: Carlos, Paula) ou pelo que o próprio '
                      'cliente disse. Sem nome, ou com nome que serve para os dois (ex.: Alex, Ariel, '
                      'Darci), não use senhor nem senhora: chame pelo nome ("Alex, ...") e use frases '
                      'formais sem gênero (ex.: "Posso ajudar com mais alguma informação?").')
    linhas.append(f'- Ao falar de si, não marque gênero: diga "aqui é {nome}", nunca '
                  f'"aqui é o {nome}" nem "aqui é a {nome}".')
    return "\n".join(linhas)


# SG1: trechos de prompts/base.md que são do RAMO ({{ramo:<chave>}}). Ramo sem o trecho: o neutro.
_TRECHO_DO_RAMO = re.compile(r"\{\{ramo:([a-z_]+)\}\}")
TRECHOS_NEUTROS = {"nao_invente": "item, preço", "exemplo_sem_foto": "um item sem fotos",
                   "o_item": "o item", "fotos_do_cliente": ""}


def base_do_ramo(base: str, loja) -> str:
    """prompts/base.md com os trechos do ramo da loja. Linha que era só o trecho e ficou vazia sai."""
    do_ramo = valor_do_ramo(segmento_da_loja(loja), "textos", "TRECHOS_DO_PROMPT_BASE", {})
    saida = []
    for linha in base.split("\n"):
        nova = _TRECHO_DO_RAMO.sub(lambda m: do_ramo.get(m.group(1), TRECHOS_NEUTROS.get(m.group(1), "")), linha)
        if nova.strip() or not linha.strip():
            saida.append(nova)
    return "\n".join(saida)


def montar_prompt(loja, ferramentas, agora, *, em_espera: bool = False,
                  primeiro_contato: bool = False, retomada: dict | None = None,
                  compras: list | None = None, recados: list | None = None,
                  cliente: dict | None = None, vendedor_sumido: bool = False) -> str:
    base = base_do_ramo(_ler_arquivo(str(PASTA_PROMPTS / "base.md")), loja)
    segmento = _ler_arquivo(str(pasta_do_segmento(segmento_da_loja(loja)) / "prompt.md"))
    data = (f"DATA E HORA ATUAL: {agora.strftime('%d/%m/%Y %H:%M')} "
            f"({DIAS_SEMANA[agora.weekday()]}).")
    camadas = [
        _camada_da_loja(loja, agora),
        base,
        segmento,
        _guia_ferramentas(loja, ferramentas),
        _camada_do_momento(loja, em_espera, primeiro_contato),
        TEXTO_VENDEDOR_SUMIDO if vendedor_sumido else "",                 # M7 V3
        _camada_do_nome(cliente),
        _camada_do_cliente_da_casa(compras),
        _camada_da_retomada(retomada, agora),
        camada_dos_recados(recados or []),
        _camada_do_tom(loja),
        data,
    ]
    return "\n\n".join(c for c in camadas if c)



def ferramentas_da_equipe(loja, membro: dict) -> list:
    """Correções 1 (A2): ferramentas do assistente da equipe. Só leitura: as de ficha do catálogo do ramo
    (estoque), conhecimento e fotos (se o módulo estiver ligado); registrar_recado só para dono ou gerente.
    Nenhuma lê cliente, telefone, conversa, venda ou gasto."""
    from app.recados import pode_deixar_recado
    de_ficha = set(valor_do_ramo(segmento_da_loja(loja), "ferramentas", "FERRAMENTAS_DE_FICHA", ()) or ())
    leitura = de_ficha | {"buscar_conhecimento", "enviar_fotos"}
    lista = [f for f in ferramentas_da_loja(loja) if f.name in leitura]
    if pode_deixar_recado(membro):
        lista.extend(FERRAMENTAS_EQUIPE)
    return lista


GUIA_EQUIPE = {
    "buscar_conhecimento": "a pessoa pergunta uma regra da loja (troca, garantia, documentos, financiamento, "
                           "test-drive, pagamento).",
    "enviar_fotos": "a pessoa pede foto de um carro do estoque.",
    "registrar_recado": "a pessoa deixa um recado para você comentar com os clientes (campanha, feirão, evento, "
                        "aviso). Texto curto, nas palavras dela. valido_ate: o último dia que ela disse, no formato "
                        "AAAA-MM-DD, contando a partir do AGORA; se não disse, vazio.",
}


def _dados_da_loja_para_equipe(loja, agora) -> str:
    """Correções 1 (A2): o que o assistente da equipe sabe da loja. Tudo vem do cadastro e do relógio."""
    cfg = loja.config
    cidade = str(valor_config(cfg, "cidade", "") or "").strip() or "não cadastrada"
    endereco = str(valor_config(cfg, "endereco", "") or "").strip() or "não cadastrado"
    vista = _loja_para_relogio(loja)
    horario = descrever_horarios(vista) or "não cadastrado"
    linhas = ["DADOS DA LOJA (do cadastro)",
              f"- Nome da loja: {loja.nome}",
              f"- Cidade: {cidade}",
              f"- Endereço: {endereco}",
              f"- Horário da equipe: {horario}"]
    try:
        linhas.append(f"- Situação agora: {status_agora(vista, agora)}")
    except Exception:
        _logger("montagem").exception("Não consegui montar o status de horário da loja (equipe).")
    linhas.append(f"AGORA: {agora.strftime('%d/%m/%Y')}, {DIAS_SEMANA[agora.weekday()]}, "
                  f"{agora.strftime('%H:%M')} (horário da loja)")
    return "\n".join(linhas)


def _guia_da_equipe(loja, ferramentas) -> str:
    do_ramo = valor_do_ramo(segmento_da_loja(loja), "ferramentas", "DESCRICOES", {})
    linhas = ["FERRAMENTAS (só estas existem aqui)"]
    for f in ferramentas:
        guia = GUIA_EQUIPE.get(f.name) or do_ramo.get(f.name) or f.description.strip().splitlines()[0]
        guia = guia.replace("o cliente", "a pessoa")
        linhas.append(f"- {f.name}: {guia}")
    return "\n".join(linhas)


TEXTO_RECADO_GESTOR = ("Recado para os clientes (campanha, feirão, evento, aviso): chame registrar_recado. Se não "
                       "der para entender qual é o recado, pergunte em uma frase curta.")
TEXTO_RECADO_VENDEDOR = ("Recado para os clientes só o dono ou o gerente deixam. Se pedirem, diga isso com "
                         "naturalidade.")


def montar_prompt_equipe(loja, membro: dict, agora, ferramentas=None) -> str:
    """Correções 1 (A2): prompt do assistente da equipe (dono, gerente ou vendedor cadastrado escrevendo).
    Separado do prompt do Léo (prompts/equipe.md); o nome da pessoa vem do cadastro da equipe."""
    from app.assistente_equipe import onde_ficam_os_numeros, primeiro_nome
    from app.recados import pode_deixar_recado
    modelo = _ler_arquivo(str(PASTA_PROMPTS / "equipe.md"))
    nome = " ".join(str(membro.get("nome") or "").split()) or "alguém da equipe"
    corpo = modelo.format(
        agente=valor_config(loja.config, "nome_agente", "Léo"), loja=loja.nome, nome=nome,
        primeiro_nome=primeiro_nome(membro) or nome,
        papel=ROTULOS_EQUIPE.get(membro.get("papel"), membro.get("papel") or "pessoa"),
        recados=TEXTO_RECADO_GESTOR if pode_deixar_recado(membro) else TEXTO_RECADO_VENDEDOR,
        onde=onde_ficam_os_numeros(membro))
    if ferramentas is None:
        ferramentas = ferramentas_da_equipe(loja, membro)
    return "\n\n".join([corpo, _dados_da_loja_para_equipe(loja, agora), _guia_da_equipe(loja, ferramentas)])
