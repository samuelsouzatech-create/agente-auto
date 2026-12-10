"""
Job de remarketing (Etapa 2, Blocos 3, 4 e 8): manda a mensagem de retomada.

Roda dentro do relógio (python -m app.jobs.runner), a cada 5 minutos.
Para cada loja ativa com o módulo ligado, pergunta à elegibilidade
(Bloco 2) quem pode receber agora, confere DE NOVO cada lead logo antes
de mandar, e escolhe como falar:

  janela aberta (Telegram; WhatsApp só se o cliente falou há < 24 h):
      o assistente escreve uma mensagem natural, no tom da loja,
      retomando o assunto da conversa. Se a IA falhar, escrever algo
      com cara de robô ou disser que já fez algo, usa um texto reserva.
  janela fechada (WhatsApp): modelo aprovado pela Meta, preenchido com
      nome, carro, agente e loja. Modelo não aprovado não sai.

Bloco 4: falhou 3 vezes -> 'bloqueado' (falhas_repetidas) e não tenta
mais sozinho. Lead pulado não ocupa vaga da rodada.

Bloco 8: carro de interesse vendido -> oferece um parecido (mesma loja,
preço até 20% de diferença). M7 (V1): sem parecido, NÃO bloqueia mais: vai a
retomada geral (redator sem carro; fora da janela, o modelo retomada_geral).
Limite do mês acabou -> avisa gestor e operador.

MODO SIMULAÇÃO é o padrão: faz tudo, menos enviar, e grava 'simulado'
com o texto que sairia. Envio de verdade só com REMARKETING_ENVIO_REAL=1
no .env, e só pelo runner (que tem a trava no Redis).

Ver o que sairia, sem enviar nada (não precisa de Redis):
    python -m app.jobs.remarketing --loja 1
    python -m app.jobs.remarketing --loja 1 --agora 2026-11-05T10:00 --de-novo
(--agora é no horário da loja; --de-novo apaga as simulações anteriores)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import banco
from banco import conectar
from app.console import id_no_console   # N1: privacidade no console
from app import config  # noqa: F401  (carrega o .env)
from app.aviso_limite import avisar_limite
from app.chaves import exigir_loja
from app.pausa import pausado
from app.sombra import em_sombra
from app.modo_envio import real_para
from app.custos import Uso, registrar_uso, uso_das_mensagens
from app.guarda_politica import sem_emoji, tirar_texto_interno
from app.texto_do_cliente import AVISO_DE_DADOS, bloco_de_dados, interesse_seguro, nome_seguro
from app.filtro_remarketing import (acao_inventada, fato_inventado, preco_fora,
                                    parecido_com_a_cutucada, precos_da_conversa, precos_do_estoque,
                                    repete_toque)
from app.elegibilidade import Decisao, avaliar, candidatos, elegiveis
from app.lojas import PADROES, TETO_TOQUES_REMARKETING, Loja, carregar_loja, modulo_ativo
from app.relogio import agora_utc, do_banco, hora_local, para_banco
from app.resultado_envio import ResultadoEnvio
from app.limites_ia import automaticas_paradas     # SE6: teto diário de IA pausa as automáticas
from app.templates import (
    ModeloInexistente, ModeloInvalido, ValoresFaltando, categoria_para_custo,
    modelo_aprovado, modelo_conforme_o_nome, modelo_do_segmento, preencher,
)

INTERVALO_S = 300                       # o runner chama a cada 5 minutos
MAX_POR_RODADA = 10                     # por loja, por rodada (só conta quem foi processado)
PAUSA_ENTRE_ENVIOS_S = 3                # não dispara tudo de uma vez
REPETIR_FALHA_APOS = timedelta(hours=6)
MAX_TENTATIVAS = 3                      # falhou 3 vezes: para e espera alguém olhar
LIMITE_TEXTO_LIVRE = 400
MENSAGENS_DE_CONTEXTO = 12
MODELO_COM_CARRO = "retomada_interesse"
MODELO_ALTERNATIVA = "retomada_alternativa"
MODELO_GERAL = "retomada_geral"
FAIXA_PRECO_ALTERNATIVA = 0.20          # parecido = até 20% mais caro ou mais barato
CANAIS_COBRADOS = {"whatsapp"}
ESTADOS = ("enviado", "simulado", "falhou", "bloqueado", "pulado", "erro")

MOTIVOS = {
    "sem_modelo": "O segmento não tem modelo de retomada",
    "faltam_dados": "Falta o nome do cliente para o modelo",
    "modelo_nao_aprovado": "Modelo ainda não aprovado pela Meta nesta loja",
    "janela_fechada": "A Meta recusou: janela de 24 h fechada",
    "erro_no_envio": "O canal recusou o envio",
    "falhas_repetidas": "Falhou 3 vezes; precisa de alguém olhar",
    "carro_vendido": "O carro de interesse foi vendido e não há outro parecido",
}

# Coisas que um vendedor de verdade não escreve.
_CARA_DE_ROBO = re.compile(
    r"(?i)(responda\s+\"?sair|digite\s|parar\s+de\s+receber|n[aã]o\s+quer\s+mais\s+receber"
    r"|rob[oô]\b|assistente\s+virtual|intelig[eê]ncia\s+artificial|sou\s+um\s+bot)"
)
# Promessa de algo que ninguém fez (o certo é OFERECER).
_PROMESSA = re.compile(
    r"(?i)\b(separei|consegui\s+separar|j[aá]\s+(te\s+)?(enviei|mandei|separei)"
    r"|reservei|deixei\s+separad)"
)


def envio_real_ligado() -> bool:
    return (os.getenv("REMARKETING_ENVIO_REAL") or "").strip().lower() in ("1", "true", "sim", "yes")


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


# ------------------------------------------------------------ envio real

class EnviadorReal:
    """Manda pelo número/bot DESTA loja. Nunca levanta exceção."""

    async def texto(self, loja_id, canal: str, lead_id: str, texto: str) -> ResultadoEnvio:
        try:
            if canal == "whatsapp":
                from app.api.enviar_whatsapp import enviar_texto_whatsapp_detalhado
                return await enviar_texto_whatsapp_detalhado(lead_id, texto, loja_id=loja_id)
            if canal == "instagram":                      # IG1: pela conta DESTA loja
                from app.channels.instagram import CanalInstagram
                from app.instagram import gravar_ids_do_leo
                ig = CanalInstagram(loja_id)
                resultado = await ig.enviar_texto_detalhado(lead_id, texto)
                if resultado.ok:
                    gravar_ids_do_leo(loja_id, lead_id, ig.ids_enviados)
                return resultado
            if canal == "telegram":
                from telegram import Bot
                from app.credenciais import SemCredencial, token_telegram
                try:
                    token = token_telegram(loja_id)
                except SemCredencial as erro:
                    return ResultadoEnvio(ok=False, detalhe=f"sem credencial: {erro}")
                async with Bot(token) as bot:
                    enviada = await bot.send_message(chat_id=lead_id, text=texto)
                return ResultadoEnvio(ok=True, id_externo=str(enviada.message_id))
        except Exception as erro:
            return ResultadoEnvio(ok=False, detalhe=f"{type(erro).__name__}: {erro}"[:300])
        return ResultadoEnvio(ok=False, detalhe=f"canal {canal} sem envio")

    async def modelo(self, loja_id, lead_id: str, modelo, valores: dict) -> ResultadoEnvio:
        try:
            from app.api.enviar_whatsapp import enviar_template_whatsapp
            return await enviar_template_whatsapp(lead_id, modelo, valores, loja_id=loja_id)
        except Exception as erro:
            return ResultadoEnvio(ok=False, detalhe=f"{type(erro).__name__}: {erro}"[:300])


# ------------------------------------------------------------ redação pela IA

_ORIENTACAO_DO_TOQUE = {
    1: "Primeira retomada: lembre do que ele estava vendo e ofereça uma ajuda concreta "
       "(tirar uma dúvida, marcar uma visita).",
    2: "Segunda retomada: puxe a conversa de novo, sem inventar novidade (tirar uma dúvida, facilitar "
       "a visita), sem pressionar.",
    3: "Última retomada: leve e sem pressão, deixe a porta aberta para quando ele quiser.",
}
_QUEM = {"cliente": "Cliente", "leo": "Você", "vendedor": "Vendedor da loja"}


def _linha_do_carro(dados: dict) -> str:
    if dados.get("vendido_sem_parecido"):          # M7 (V1): retomada geral
        return (f"nenhum. O {dados['vendido_sem_parecido']} que ele viu já foi vendido e não há parecido: "
                "não ofereça esse carro; ofereça ajuda para achar outra opção no estoque.")
    if dados.get("alternativa"):
        return (f"{dados['carro']} (JÁ FOI VENDIDO: não ofereça esse). "
                f"Ofereça no lugar o {dados['alternativa']}, que está disponível e é parecido.")
    return dados.get("carro") or "-"


def _prompt_redator(loja: Loja, toque: int, dados: dict, historico: list[dict]) -> str:
    agente = loja.get("nome_agente") or "Léo"
    cidade = loja.get("cidade") or ""
    max_toques = min(int(loja.get("remarketing.max_toques") or TETO_TOQUES_REMARKETING),
                     TETO_TOQUES_REMARKETING)
    return f"""Você é {agente}, da equipe de vendas da {loja.nome}{' em ' + cidade if cidade else ''}.
Seu tom: {loja.get('tom') or 'simples, cordial e direto'}.

Este cliente conversou com a loja e parou de responder. Escreva a mensagem que você
vai mandar agora para retomar o contato (retomada {toque} de no máximo {max_toques}).

Como escrever:
- Uma mensagem só, curta: no máximo 2 frases e 300 caracteres.
- Natural, como um vendedor de verdade no WhatsApp. Sem markdown, sem listas, sem emoji.
- Retome o assunto da conversa (ela vem na mensagem seguinte). Não repita o que você já disse.
- {AVISO_DE_DADOS}
- OFEREÇA, não diga que já fez: nada de "separei", "consegui separar", "já te mandei" ou "reservei".
- Não invente preço, condição nem desconto. Só fale de carros que aparecem na conversa
  ou na linha "Carro de interesse" abaixo.
- Não fale de robô, IA ou assistente virtual e não dê instruções como "responda SAIR".
- Só fale fatos que estão na conversa ou nas linhas abaixo. Não invente novidade: nada de
  "chegou", "acabou de chegar", "novidade", "consegui mais detalhes", "impecável" ou
  estado do carro que ninguém informou.
- Não ofereça vídeo nem material que não existe.
- Não diga prazo nem palavra de tempo ("já já", "em breve", "logo").
- {_orientacao(toque, dados)}{_bloco_do_dia(dados)}{_bloco_das_ofertas(loja)}
- Escreva só a mensagem, sem aspas.{_bloco_do_vendedor(historico)}{_bloco_dos_anteriores(dados)}{_bloco_da_cutucada(dados)}

Nome do cliente: {dados['nome'] or 'não informado'}
Interesse anotado: {dados['interesse'] or '-'}
Carro de interesse: {_linha_do_carro(dados)}"""


def conversa_como_dados(historico: list[dict]) -> str:
    """SE6 (item 6): a conversa vai na mensagem 'human', marcada como dado do cliente (nunca no prompt de sistema)."""
    conversa = "\n".join(
        f"{_QUEM.get(m['direcao'], m['direcao'])}: {str(m['conteudo'] or '')[:300]}"
        for m in historico) or "(sem mensagens)"
    return bloco_de_dados("Conversa (mais antiga primeiro):\n" + conversa)


def _orientacao(toque: int, dados: dict) -> str:
    """M7 V3: no dia seguinte à visita marcada, a mensagem é o "Conseguiu vir? Quer remarcar?"."""
    if dados.get("visita_remarcar"):
        return (f'Esta mensagem é sobre a visita que ele marcou ({dados["visita_remarcar"]}): pergunte, com leveza, '
                'se ele conseguiu vir e, se não deu, se quer remarcar (ex.: "Conseguiu vir? Quer remarcar?"). '
                "Não fale de outro assunto e não cobre.")
    return _ORIENTACAO_DO_TOQUE.get(toque, _ORIENTACAO_DO_TOQUE[3])


def fala_do_vendedor(historico: list[dict]) -> dict | None:
    """M7 V3: a última fala de vendedor DEPOIS da última fala do cliente (o vendedor falou por último)."""
    for m in reversed(historico or []):
        if m.get("direcao") == "cliente":
            return None
        if m.get("direcao") == "vendedor":
            return m
    return None


def _bloco_do_vendedor(historico: list[dict]) -> str:
    """M7 V3: o redator recebe a última fala do vendedor e pode citá-la, sem repetir valores dela."""
    m = fala_do_vendedor(historico)
    if m is None:
        return ""
    quem = (m.get("autor") or "").strip() or "o vendedor"
    return (f'\n- A última fala foi de {quem}, da equipe da loja: "{str(m.get("conteudo") or "")[:300]}". Você '
            f'pode citá-la (ex.: "a proposta que {quem} te passou"), mas NUNCA repita valor, desconto ou '
            "condição que ele deu, e não negocie.")


def _bloco_das_ofertas(loja) -> str:
    """RG3c: só oferecer o que o Léo realmente faz nesta loja (app/ofertas.py)."""
    from app.ofertas import orientacao_das_ofertas
    return "".join(f"\n- {l}" for l in orientacao_das_ofertas(loja))


def _bloco_do_dia(dados: dict) -> str:
    """RG3b: o 1º toque que sai de manhã depois de uma conversa da noite (ou da madrugada) começa com
    "Bom dia" e retoma o assunto dizendo QUANDO foi. "ontem" só quando a conversa foi ontem."""
    linhas = []
    if dados.get("bom_dia"):
        quando = dados.get("quando_foi") or ""
        linhas.append('Comece com "Bom dia" e o primeiro nome do cliente (ex.: "Bom dia, Ana!"; sem nome: '
                      '"Bom dia!").')
        if quando:
            linhas.append(f'A conversa foi {quando}: retome o assunto dizendo isso (ex.: "{quando.capitalize()} '
                          'você perguntou do Civic..."). Nunca escreva "de madrugada".')
    if not dados.get("pode_ontem"):
        linhas.append('Não use a palavra "ontem" (a conversa não foi ontem).')
    return "".join(f"\n- {l}" for l in linhas)


def _bloco_dos_anteriores(dados: dict) -> str:
    """L10: o redator vê o que já mandou e não pode repetir abertura nem pergunta final."""
    anteriores = dados.get("toques_anteriores") or []
    if not anteriores:
        return ""
    linhas = "\n".join(f"- Retomada {i}: {t}" for i, t in enumerate(anteriores, 1))
    return ("\n- PROIBIDO repetir a abertura (as primeiras palavras, ex.: \"Oi, tudo bem?\") e a "
            "pergunta final das retomadas que você já mandou. Comece de outro jeito e termine "
            "de outro jeito (ou sem pergunta).\n\nRetomadas que você já mandou:\n" + linhas)


def _bloco_da_cutucada(dados: dict) -> str:
    """M10 OB5 (item 3): o 1º toque vê a cutucada que já saiu e traz OUTRO ângulo (não repete oferta nem estrutura)."""
    cutucada = (dados.get("cutucada") or "").strip()
    if not cutucada:
        return ""
    linhas = (f'\n- Depois da conversa você já mandou esta cutucada: "{cutucada[:300]}". NÃO repita a oferta nem o '
              'jeito dela (ex.: se ela perguntou "fotos ou visita?", não pergunte de novo "fotos ou visita?"). '
              "Traga outro ângulo: que o carro continua disponível, um test-drive, ou uma dúvida específica da "
              "conversa.")
    if dados.get("cutucada_parecida"):
        linhas += (f'\n- A sua tentativa anterior ficou parecida demais com a cutucada: "{dados["cutucada_parecida"][:300]}". '
                   "Escreva diferente: outra abertura, outra oferta e outra pergunta final.")
    return linhas


def _texto_da_ia(resposta) -> str:
    conteudo = getattr(resposta, "content", "")
    if isinstance(conteudo, list):
        conteudo = "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in conteudo)
    return str(conteudo or "")


def escrever_com_ia(loja: Loja, lead_id: str, canal: str, toque: int,
                    dados: dict, historico: list[dict]) -> tuple[str, Uso]:
    from app.core.agent import llm      # import tardio: os testes nunca chamam a IA
    resposta = llm.invoke([("system", _prompt_redator(loja, toque, dados, historico)),
                           ("human", conversa_como_dados(historico) + "\n\nEscreva a mensagem agora.")])
    return _texto_da_ia(resposta), uso_das_mensagens([resposta])


def _limpar_texto(texto, permitidos=frozenset(), loja=None) -> str:
    """Bloco S1: barra também ação inventada e preço fora de permitidos (centavos).
    RG3c: barra também oferta sem ferramenta ou sem dados da loja (app/ofertas.py) e o Léo avaliando
    o carro da troca. Sem loja: só as regras que não dependem dela (e a simulação fica barrada)."""
    if not isinstance(texto, str):
        return ""
    t = sem_emoji(texto.replace("**", "").replace("__", "").strip().strip('"').strip())   # L10
    t = tirar_texto_interno(t)[0]                                                         # M1
    t = re.sub(r"\n{3,}", "\n\n", t)
    if not t or len(t) > LIMITE_TEXTO_LIVRE or _CARA_DE_ROBO.search(t) or _PROMESSA.search(t) or acao_inventada(t) or fato_inventado(t) or preco_fora(t, permitidos):
        return ""
    from app.ofertas import oferta_proibida
    if oferta_proibida(t, loja):                                                          # RG3c
        return ""
    return t


def _primeiro_nome(nome: str) -> str:
    partes = (nome or "").split()
    return partes[0] if partes else ""


def _texto_reserva(loja: Loja, dados: dict, toque: int = 1) -> str:
    """Texto pronto quando a IA falha ou repete um toque anterior. L10: um diferente por toque."""
    nome = _primeiro_nome(dados["nome"])
    oi = f"Oi, {nome}!" if nome else "Oi!"
    if dados.get("bom_dia") and toque == 1:          # RG3b: 1º toque da manhã depois da conversa da noite
        oi = f"Bom dia, {nome}!" if nome else "Bom dia!"
    quem = f"{loja.get('nome_agente') or 'Léo'} aqui, da {loja.nome}."
    if dados.get("visita_remarcar"):                 # M7 V3
        return f"{oi} {quem} Conseguiu vir na visita? Se não deu, quer remarcar?"
    if dados.get("alternativa"):
        opcoes = (f"{oi} {quem} Aquele {dados['carro']} já foi vendido, mas temos um "
                  f"{dados['alternativa']} bem parecido. Quer dar uma olhada?",
                  f"Lembrei de você: o {dados['alternativa']} ainda está aqui na loja, parecido com o "
                  f"{dados['carro']} que você viu. Se quiser, te conto mais.",
                  f"Fico à disposição se quiser ver o {dados['alternativa']} ou outra opção do estoque.")
    elif dados["carro_disponivel"]:
        opcoes = (f"{oi} {quem} O {dados['carro']} que você viu continua disponível. Quer que eu te passe mais detalhes?",
                  f"Lembrei de você: o {dados['carro']} ainda está aqui na loja. Se quiser, marco uma visita.",
                  f"Fico à disposição para quando quiser falar do {dados['carro']}.")
    else:
        opcoes = (f"{oi} {quem} Passando para saber se ainda posso te ajudar. Ficou alguma dúvida?",
                  "Lembrei de você por aqui. Se ainda estiver procurando carro, me conta o que precisa.",
                  "Fico à disposição para quando quiser voltar a conversar.")
    return opcoes[min(max(toque, 1), len(opcoes)) - 1]


_ONTEM = re.compile(r"(?i)\bontem\b")
_MADRUGADA = re.compile(r"(?i)\bde\s+madrugada\b")                     # RG3c: "Mais cedo você perguntou..."
_COMECA_BOM_DIA = re.compile(r"(?i)^\s*bom\s+dia\b")
_SAUDACOES = ((re.compile(r"(?i)\bbom\s+dia\b"), range(5, 12)),
              (re.compile(r"(?i)\bboa\s+tarde\b"), range(12, 18)),
              (re.compile(r"(?i)\bboa\s+noite\b"), (*range(18, 24), *range(0, 5))))
AUTORES_AUTOMATICOS = ("remarketing", "pos_venda", "reativacao", "cutucada")


def _ultima_conversa(loja_id: int, lead_id: str, canal: str):
    """A última fala de CONVERSA (cliente, Léo ou vendedor; sem as mensagens automáticas), em UTC."""
    marcas = ", ".join("?" * len(AUTORES_AUTOMATICOS))
    conexao = conectar()
    try:
        linha = conexao.execute(
            f"SELECT MAX(criado_em) AS quando FROM mensagens WHERE loja_id = ? AND lead_id = ? AND canal = ? "
            f"AND COALESCE(autor, '') NOT IN ({marcas})", (loja_id, lead_id, canal, *AUTORES_AUTOMATICOS)).fetchone()
    finally:
        conexao.close()
    return do_banco(linha["quando"]) if linha and linha["quando"] else None


def contexto_do_dia(loja: Loja, ultima_conversa, toque: int, agora: datetime) -> dict:
    """RG3b. bom_dia: 1º toque saindo de manhã, depois de uma conversa da noite anterior ou da madrugada.
    quando_foi: "ontem", "ontem à noite", "mais cedo" (madrugada, 00:00-05:59) ou "hoje cedo". pode_ontem: a conversa foi ontem."""
    if ultima_conversa is None:
        return {"bom_dia": False, "quando_foi": "", "pode_ontem": False}
    from datetime import time as _hora
    from app.elegibilidade import _faixa_do_primeiro_toque
    local, conversa = hora_local(loja, agora), hora_local(loja, ultima_conversa)
    ontem = conversa.date() == local.date() - timedelta(days=1)
    bom_dia, quando = False, ""
    inicio, _ = _faixa_do_primeiro_toque(loja)
    mesma_madrugada = conversa.date() == local.date() and conversa.time() < inicio
    if toque == 1 and local.hour < 12 and (ontem or mesma_madrugada):      # só a manhã SEGUINTE à conversa
        bom_dia = True
        if ontem:
            quando = "ontem à noite" if conversa.time() >= _hora(18) else "ontem"
        elif conversa.date() == local.date():
            quando = "mais cedo" if conversa.time() < _hora(6) else "hoje cedo"     # RG3c: nunca "de madrugada"
    return {"bom_dia": bom_dia, "quando_foi": quando, "pode_ontem": ontem}


def respeita_o_dia(texto: str, dados: dict, hora: int) -> bool:
    """RG3b: "ontem" só se a conversa foi ontem; no modo "Bom dia" começa com "Bom dia"; e nada de
    cumprimento da hora errada (ex.: "bom dia" às 15 h)."""
    if not dados.get("pode_ontem") and _ONTEM.search(texto):
        return False
    if dados.get("bom_dia") and not _COMECA_BOM_DIA.search(texto):
        return False
    if _MADRUGADA.search(texto):                                            # RG3c
        return False
    return all(hora in horas for padrao, horas in _SAUDACOES if padrao.search(texto))


def _toques_anteriores(loja_id: int, lead_id: str, canal: str, toque: int, ciclo: str = "") -> list[str]:
    """L10: textos dos toques já ENVIADOS a este cliente, nesta loja e canal (RG3c: neste ciclo)."""
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT contexto FROM remarketing_envios WHERE loja_id = ? AND lead_id = ? AND canal = ? "
            "AND ciclo = ? AND toque < ? AND estado = 'enviado' ORDER BY toque",
            (loja_id, lead_id, canal, ciclo, toque)).fetchall()
    finally:
        conexao.close()
    textos = []
    for l in linhas:
        try:
            texto = (json.loads(l["contexto"] or "{}") or {}).get("texto")
        except ValueError:
            texto = None
        if texto:
            textos.append(texto)
    return textos


# ------------------------------------------------------------ banco

def _nome_do_carro(linha) -> str:
    return f'{linha["marca"]} {linha["modelo"]} {linha["ano"]}'


def _dados_do_lead(loja_id: int, lead_id: str) -> dict:
    """SG2: o item de interesse e o parecido vêm do CATÁLOGO do ramo (para carro, o estoque, com
    as mesmas consultas e a mesma regra do parecido: preço até 20%, mesmo modelo, mesma marca)."""
    from app.catalogo import catalogo_da_loja
    catalogo = catalogo_da_loja(loja_id)
    conexao = conectar()
    try:
        lead = conexao.execute(
            "SELECT nome, interesse FROM leads WHERE loja_id = ? AND lead_id = ?",
            (loja_id, lead_id)).fetchone()
        interesse = conexao.execute(
            "SELECT veiculo_id FROM interesse_veiculo WHERE loja_id = ? AND lead_id = ?",
            (loja_id, lead_id)).fetchone()
    finally:
        conexao.close()
    carro = catalogo.detalhar(loja_id, interesse["veiculo_id"]) if interesse else None
    vendido = bool(carro) and carro.situacao != "disponivel"
    alternativa = catalogo.parecido(loja_id, carro) if vendido else None
    return {
        "nome": nome_seguro(lead["nome"]) if lead else "",                  # SE6 (item 6)
        "interesse": interesse_seguro(lead["interesse"]) if lead else "",   # SE6 (item 6)
        "veiculo_id": carro.id if carro else None,
        "carro": carro.nome if carro else "",
        "carro_disponivel": bool(carro) and not vendido,
        "carro_vendido": vendido,
        "alternativa": alternativa.nome if alternativa else "",
        "alternativa_id": alternativa.id if alternativa else None,
    }


def _historico(loja_id: int, lead_id: str, canal: str) -> list[dict]:
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT direcao, conteudo, autor FROM mensagens WHERE loja_id = ? AND lead_id = ? "
            "AND canal = ? ORDER BY id DESC LIMIT ?",
            (loja_id, lead_id, canal, MENSAGENS_DE_CONTEXTO)).fetchall()
    finally:
        conexao.close()
    return [dict(l) for l in reversed(linhas)]


def _tentativa_anterior(loja_id: int, lead_id: str, canal: str, toque: int, ciclo: str = "") -> dict | None:
    conexao = conectar()
    try:
        linha = conexao.execute(
            "SELECT estado, motivo_bloqueio, contexto, criado_em FROM remarketing_envios "
            "WHERE loja_id = ? AND lead_id = ? AND canal = ? AND ciclo = ? AND toque = ?",
            (loja_id, lead_id, canal, ciclo, toque)).fetchone()
    finally:
        conexao.close()
    return dict(linha) if linha else None


def _tentativas_ate_agora(anterior: dict | None) -> int:
    if not anterior or anterior["estado"] != "falhou":
        return 0
    try:
        return int(json.loads(anterior["contexto"] or "{}").get("tentativas") or 1)
    except (TypeError, ValueError):
        return 1


def _deve_pular(anterior: dict | None, real: bool, agora: datetime) -> bool:
    if not anterior:
        return False
    if anterior["estado"] == "enviado":
        return True
    if anterior.get("motivo_bloqueio") == "falhas_repetidas":
        return True                      # só alguém olhando destrava
    if not real:                         # simulação: uma vez por toque basta
        return True
    if anterior["estado"] == "simulado":  # ligou o envio: agora vai de verdade
        return False
    quando = do_banco(anterior["criado_em"])
    return quando is not None and agora - quando < REPETIR_FALHA_APOS


def _gravar_envio(loja_id: int, d: Decisao, agora: datetime, estado: str, *, modelo, categoria,
                  motivo, contexto: dict, veiculo_id, custo_meta, execucao_id: str) -> None:
    quando = para_banco(agora)
    conexao = conectar()
    try:
        conexao.execute(
            """INSERT INTO remarketing_envios (loja_id, lead_id, canal, toque, veiculo_id, modelo,
                   categoria, estado, motivo_bloqueio, contexto, enviado_em, criado_em,
                   custo_meta, execucao_id, ciclo)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (loja_id, lead_id, canal, ciclo, toque) DO UPDATE SET
                   veiculo_id = excluded.veiculo_id, modelo = excluded.modelo,
                   categoria = excluded.categoria, estado = excluded.estado,
                   motivo_bloqueio = excluded.motivo_bloqueio, contexto = excluded.contexto,
                   enviado_em = excluded.enviado_em, criado_em = excluded.criado_em,
                   custo_meta = excluded.custo_meta, execucao_id = excluded.execucao_id
               WHERE remarketing_envios.estado != 'enviado'""",
            (loja_id, d.lead_id, d.canal, d.toque, veiculo_id, modelo, categoria, estado, motivo,
             json.dumps(contexto, ensure_ascii=False),
             quando if estado == "enviado" else None, quando, custo_meta, execucao_id, d.ciclo or ""))
        conexao.commit()
    finally:
        conexao.close()


def _gravar_na_conversa(loja_id: int, lead_id: str, canal: str, texto: str, agora: datetime) -> None:
    """A mensagem enviada aparece no histórico do painel, como fala do assistente."""
    conexao = conectar()
    try:
        conexao.execute(
            "INSERT INTO mensagens (lead_id, loja_id, canal, direcao, tipo, conteudo, autor, criado_em) "
            "VALUES (?, ?, ?, 'leo', 'texto', ?, 'remarketing', ?)",
            (lead_id, loja_id, canal, texto, para_banco(agora)))
        conexao.commit()
    finally:
        conexao.close()


def limpar_simulacoes(loja_id) -> int:
    loja_id = exigir_loja(loja_id)
    conexao = conectar()
    try:
        n = conexao.execute("DELETE FROM remarketing_envios WHERE loja_id = ? AND estado = 'simulado'",
                            (loja_id,)).rowcount
        conexao.commit()
    finally:
        conexao.close()
    return n


# ------------------------------------------------------------ um lead

def _registrar(loja: Loja, d: Decisao, agora: datetime, estado: str, *, real: bool,
               texto: str = "", origem: str = "", modelo: str | None = None,
               categoria: str | None = None, motivo: str | None = None,
               veiculo_id=None, uso: Uso | None = None, detalhe: str = "",
               tentativas: int = 0, extra: dict | None = None) -> str:
    uso = uso or Uso()
    execucao_id = uuid.uuid4().hex
    custo_meta = None
    if estado == "enviado":
        registro = registrar_uso(
            loja.id, d.lead_id, d.canal, uso, tipo="remarketing",
            msgs_servico=1 if categoria == "livre" and d.canal in CANAIS_COBRADOS else 0,
            msgs_utilidade=1 if categoria == "utilidade" else 0,
            msgs_marketing=1 if categoria == "marketing" else 0,
            execucao_id=execucao_id, agora=agora)
        custo_meta = registro["custo_meta"] if registro else None
        _gravar_na_conversa(loja.id, d.lead_id, d.canal, texto, agora)
    elif not uso.vazio:                  # a IA escreveu: os tokens foram gastos
        registrar_uso(loja.id, d.lead_id, d.canal, uso,
                      tipo="remarketing" if real else "remarketing_simulado",
                      execucao_id=execucao_id, agora=agora)
    contexto = {"texto": texto, "origem": origem, "janela_aberta": bool(d.janela_aberta),
                "modo": "real" if real else "simulacao"}
    if extra:
        contexto.update(extra)
    if detalhe:
        contexto["detalhe"] = detalhe[:300]
    if tentativas:
        contexto["tentativas"] = tentativas
    _gravar_envio(loja.id, d, agora, estado, modelo=modelo, categoria=categoria, motivo=motivo,
                  contexto=contexto, veiculo_id=veiculo_id, custo_meta=custo_meta,
                  execucao_id=execucao_id)
    rotulo = {"enviado": "ENVIADO", "simulado": "SIMULADO (nada saiu)",
              "falhou": "FALHOU", "bloqueado": "BLOQUEADO"}[estado]
    print(f"[Remarketing][loja {loja.id}] {rotulo} toque {d.toque} -> {id_no_console(d.lead_id, d.canal)} ({d.canal})"
          + (f" | {MOTIVOS.get(motivo, motivo)}" if motivo else ""))
    if texto and estado in ("simulado", "enviado"):
        print(f'    "{sem_emoji(texto)}"')
    return estado


def _depois_do_envio(loja, d, agora, resultado: ResultadoEnvio, comum: dict) -> str:
    if resultado.ok:
        return _registrar(loja, d, agora, "enviado", **comum)
    anterior = _tentativa_anterior(loja.id, d.lead_id, d.canal, d.toque, d.ciclo)
    tentativas = _tentativas_ate_agora(anterior) + 1
    if tentativas >= MAX_TENTATIVAS:
        return _registrar(loja, d, agora, "bloqueado", motivo="falhas_repetidas",
                          detalhe=resultado.detalhe, tentativas=tentativas, **comum)
    motivo = "janela_fechada" if resultado.janela_fechada else "erro_no_envio"
    return _registrar(loja, d, agora, "falhou", motivo=motivo, detalhe=resultado.detalhe,
                      tentativas=tentativas, **comum)


def _extra_da_alternativa(dados: dict) -> dict | None:
    return {"alternativa_de": dados["carro"]} if dados.get("alternativa") else None


def cutucada_desta_conversa(loja_id: int, lead_id: str, canal: str) -> str:
    """M10 OB5 (item 3): o texto da cutucada que saiu (ou foi simulada) depois da última fala do cliente, ou ""."""
    conexao = conectar()
    try:
        linha = conexao.execute(
            "SELECT c.texto FROM remarketing_cutucadas c WHERE c.loja_id = ? AND c.lead_id = ? AND c.canal = ? "
            "AND c.estado IN ('enviado', 'simulado') AND c.texto IS NOT NULL AND c.criado_em >= COALESCE(("
            "SELECT MAX(m.criado_em) FROM mensagens m WHERE m.loja_id = c.loja_id AND m.lead_id = c.lead_id "
            "AND m.direcao = 'cliente'), '') ORDER BY c.id DESC LIMIT 1", (loja_id, lead_id, canal)).fetchone()
    finally:
        conexao.close()
    return str(linha["texto"]) if linha else ""


def _mensagem_livre(loja, d, agora, dados, *, real, redator, enviador) -> str:
    anteriores = _toques_anteriores(loja.id, d.lead_id, d.canal, d.toque, d.ciclo)
    cutucada = cutucada_desta_conversa(loja.id, d.lead_id, d.canal) if d.toque == 1 else ""
    dados = {**dados, "toques_anteriores": anteriores, "cutucada": cutucada,
             **contexto_do_dia(loja, _ultima_conversa(loja.id, d.lead_id, d.canal), d.toque, agora)}
    historico = _historico(loja.id, d.lead_id, d.canal)
    # M7 V3: valor que só o vendedor disse não é repetido pelo Léo (só os da ficha e do cliente).
    permitidos = (precos_da_conversa([m for m in historico if m.get("direcao") != "vendedor"])
                  | precos_do_estoque(loja.id, dados))
    uso_total = Uso()

    def _escrever(dados_da_vez):
        nonlocal uso_total
        try:
            bruto, uso = redator(loja, d.lead_id, d.canal, d.toque, dados_da_vez,
                                 _historico(loja.id, d.lead_id, d.canal))
        except Exception as erro:
            print(f"[Remarketing][loja {loja.id}] IA falhou ({type(erro).__name__}); usando texto reserva.")
            bruto, uso = "", Uso()
        uso_total = uso_total + uso if isinstance(uso, Uso) else uso_total
        return _limpar_texto(bruto, permitidos, loja)

    texto, origem = _escrever(dados), "ia"
    if texto and cutucada and parecido_com_a_cutucada(texto, cutucada):     # M10 OB5: gera de novo UMA vez
        print(f"[Remarketing][loja {loja.id}] 1º toque parecido demais com a cutucada; escrevendo de novo.")
        texto = _escrever({**dados, "cutucada_parecida": texto})
        if texto and parecido_com_a_cutucada(texto, cutucada):
            print(f"[Remarketing][loja {loja.id}] Ainda parecido com a cutucada; usando reserva.")
            texto = ""
    uso = uso_total
    if texto and repete_toque(texto, anteriores):          # L10: igual a um toque anterior
        print(f"[Remarketing][loja {loja.id}] Texto da IA repetia um toque anterior; usando reserva.")
        texto = ""
    if texto and not respeita_o_dia(texto, dados, hora_local(loja, agora).hour):     # RG3b
        print(f"[Remarketing][loja {loja.id}] Texto da IA errou o dia (bom dia/ontem); usando reserva.")
        texto = ""
    if not texto:
        texto, origem = _texto_reserva(loja, dados, d.toque), "reserva"
    comum = dict(real=real, texto=texto, origem=origem, categoria="livre",
                 veiculo_id=dados["alternativa_id"] or dados["veiculo_id"], uso=uso,
                 extra=_extra_da_alternativa(dados))
    if not real:
        return _registrar(loja, d, agora, "simulado", **comum)
    resultado = asyncio.run(enviador.texto(loja.id, d.canal, d.lead_id, texto))
    return _depois_do_envio(loja, d, agora, resultado, comum)


def _mensagem_modelo(loja, d, agora, dados, *, real, enviador) -> str:
    if dados.get("visita_remarcar"):                 # M7 V3
        nome_modelo, carro = MODELO_VISITA, dados["carro"]
    elif dados["alternativa"]:
        nome_modelo, carro = MODELO_ALTERNATIVA, dados["alternativa"]
    elif dados["carro_disponivel"]:
        nome_modelo, carro = MODELO_COM_CARRO, dados["carro"]
    else:
        nome_modelo, carro = MODELO_GERAL, dados["carro"]
    base = dict(real=real, origem="modelo",
                veiculo_id=dados["alternativa_id"] or dados["veiculo_id"],
                extra=_extra_da_alternativa(dados))
    valores = {"nome": _primeiro_nome(dados["nome"]), "carro": carro,
               "agente": loja.get("nome_agente") or "Léo", "loja": loja.nome}
    try:
        modelo = modelo_conforme_o_nome(loja.segmento, nome_modelo, valores)   # M7 V2: sem nome, versão sem nome
    except (ModeloInexistente, ModeloInvalido):
        return _registrar(loja, d, agora, "bloqueado", motivo="sem_modelo", modelo=nome_modelo, **base)
    try:
        texto = preencher(modelo, valores)
    except ValoresFaltando:
        return _registrar(loja, d, agora, "bloqueado", motivo="faltam_dados", modelo=modelo.nome, **base)
    comum = dict(texto=texto, modelo=modelo.nome, categoria=categoria_para_custo(loja.id, modelo), **base)
    if not real:
        return _registrar(loja, d, agora, "simulado", **comum)
    if not modelo_aprovado(loja.id, modelo.nome, modelo.idioma):
        return _registrar(loja, d, agora, "bloqueado", motivo="modelo_nao_aprovado", **comum)
    resultado = asyncio.run(enviador.modelo(loja.id, d.lead_id, modelo, valores))
    return _depois_do_envio(loja, d, agora, resultado, comum)


def processar_lead(loja: Loja, decisao: Decisao, agora: datetime, *, real: bool,
                   redator, enviador) -> str:
    # Confere de novo: o cliente pode ter respondido ou um vendedor assumido.
    d = avaliar(loja.id, decisao.lead_id, decisao.canal, agora)
    if not d.elegivel:
        return "pulado"
    if _deve_pular(_tentativa_anterior(loja.id, d.lead_id, d.canal, d.toque, d.ciclo), real, agora):
        return "pulado"
    dados = _dados_do_lead(loja.id, d.lead_id)
    if dados["carro_vendido"] and not dados["alternativa"]:
        # M7 (V1, R11): carro vendido e nada parecido: retomada GERAL (sem carro), nunca "ainda tem
        # interesse no ...?". O nome do vendido vai só para o redator saber o que NÃO oferecer.
        dados = {**dados, "carro": "", "carro_disponivel": False, "vendido_sem_parecido": dados["carro"]}
    if d.visita_id:                           # M7 V3: "Conseguiu vir? Quer remarcar?"
        dados = {**dados, "visita_remarcar": _texto_da_visita(loja.id, d.visita_id)}
    if d.janela_aberta:
        estado = _mensagem_livre(loja, d, agora, dados, real=real, redator=redator, enviador=enviador)
    else:
        from app.elegibilidade import CANAIS_SEM_MODELO
        if d.canal in CANAIS_SEM_MODELO:      # IG1: Instagram fora da janela de 24 h: não envia
            return _registrar(loja, d, agora, "bloqueado", real=real, origem="regra",
                              motivo="janela_fechada", veiculo_id=dados["veiculo_id"])
        estado = _mensagem_modelo(loja, d, agora, dados, real=real, enviador=enviador)
    if d.visita_id and estado == "enviado":
        _marcar_visita_remarcada(loja.id, d.visita_id, agora)
    return estado


MODELO_VISITA = "visita_remarcar"


def _texto_da_visita(loja_id: int, visita_id: int) -> str:
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT data_hora FROM agendamentos WHERE loja_id = ? AND id = ?",
                                (loja_id, visita_id)).fetchone()
    finally:
        conexao.close()
    return (linha["data_hora"] if linha else "") or "a visita marcada"


def _marcar_visita_remarcada(loja_id: int, visita_id: int, agora: datetime) -> None:
    conexao = conectar()
    try:
        conexao.execute("UPDATE agendamentos SET remarcar_em = ? WHERE loja_id = ? AND id = ? AND remarcar_em IS NULL",
                        (para_banco(agora), loja_id, visita_id))
        conexao.commit()
    finally:
        conexao.close()


# ------------------------------------------------------------ rodada

LIMITE_DIARIO_PADRAO = 50


def enviados_hoje(loja: Loja, agora: datetime, *, real: bool) -> int:
    """RG2: toques de remarketing que já saíram HOJE (dia no fuso da loja). No modo simulação contam
    também os simulados (para a simulação mostrar o mesmo freio que o envio real teria)."""
    from app.relogio import limites_do_dia_em_utc
    inicio, fim = limites_do_dia_em_utc(loja.get("fuso"), hora_local(loja, agora).date())
    estados = ("enviado",) if real else ("enviado", "simulado")
    marcas = ", ".join("?" * len(estados))
    conexao = conectar()
    try:
        linha = conexao.execute(
            f"SELECT COUNT(*) AS n FROM remarketing_envios WHERE loja_id = ? AND estado IN ({marcas}) "
            "AND COALESCE(enviado_em, criado_em) >= ? AND COALESCE(enviado_em, criado_em) < ?",
            (loja.id, *estados, inicio, fim)).fetchone()
    finally:
        conexao.close()
    return int(linha["n"])


def limite_do_dia(loja: Loja) -> int:
    valor = loja.get("remarketing.max_por_dia")
    return LIMITE_DIARIO_PADRAO if valor is None else int(valor)


def _ids_lojas_ativas() -> list[int]:
    from app.lojas_admin import listar_lojas
    return [l["id"] for l in listar_lojas() if l["ativo"]]


def rodar_remarketing(agora: datetime | None = None, *, envio_real: bool | None = None,
                      redator=None, enviador=None, pausa_s: float | None = None,
                      max_por_loja: int = MAX_POR_RODADA, lojas: list[int] | None = None,
                      vivo=None) -> dict:
    """RG1: 'vivo' (do runner) renova a trava e marca o sinal de vida a cada loja e a cada cliente,
    porque uma rodada cheia (10 lojas x 10 envios x 3 s de pausa) passa do tempo da trava.
    RG1: cada envio pega a MESMA trava por cliente do atendimento; ocupada = pula nesta rodada."""
    from app.jobs.batimento import avisar_que_esta_vivo
    agora = _utc(agora or agora_utc())
    redator = redator or escrever_com_ia
    enviador = enviador or EnviadorReal()
    pausa = PAUSA_ENTRE_ENVIOS_S if pausa_s is None else pausa_s
    totais = dict.fromkeys(ESTADOS, 0)

    for loja_id in (lojas or _ids_lojas_ativas()):
        try:
            loja = carregar_loja(loja_id)
            if not loja.ativo or not modulo_ativo(loja, "remarketing") or pausado(loja_id) or automaticas_paradas(loja, agora):
                continue
            if em_sombra(loja_id):          # L9: loja em sombra não manda nada
                continue
            fila = elegiveis(loja_id, agora)
            real = real_para(loja, "remarketing", envio_real)
        except Exception as erro:        # uma loja com problema não trava as outras
            print(f"[Remarketing] Erro na loja {loja_id}: {sem_emoji(repr(erro))}")
            continue
        try:
            avisar_limite(loja, agora, real=real)
        except Exception as erro:        # o aviso nunca trava os envios
            print(f"[Remarketing] Erro no aviso de limite da loja {loja_id}: {sem_emoji(repr(erro))}")
        avisar_que_esta_vivo(vivo)
        processados = 0
        try:                             # RG2: limite do DIA (dia da loja), além do mês e da rodada
            no_dia = enviados_hoje(loja, agora, real=real)
        except Exception as erro:
            print(f"[Remarketing] Erro ao contar os envios do dia da loja {loja_id}: {sem_emoji(repr(erro))}")
            continue
        limite_dia = limite_do_dia(loja)
        for decisao in fila:
            if processados >= max_por_loja:
                break
            if no_dia >= limite_dia:     # chegou no limite do dia: o resto fica para amanhã (não é falha)
                print(f"[Remarketing][loja {loja_id}] Limite do dia atingido ({limite_dia}). O resto fica para amanhã.")
                break
            from app.redis_lock import adquirir_lock_sincrono, liberar_lock_sincrono
            token = adquirir_lock_sincrono(decisao.lead_id, loja_id=loja_id)
            if token is None:            # o cliente está sendo atendido agora: fica para a próxima
                totais["pulado"] += 1
                continue
            try:
                estado = processar_lead(loja, decisao, agora, real=real,
                                        redator=redator, enviador=enviador)
            except Exception as erro:
                print(f"[Remarketing][loja {loja_id}] Erro com {id_no_console(decisao.lead_id, decisao.canal)}: {sem_emoji(repr(erro))}")
                estado = "erro"
            finally:
                liberar_lock_sincrono(decisao.lead_id, token, loja_id=loja_id)
            totais[estado] += 1
            if estado != "pulado":       # pulado não ocupa vaga da rodada
                processados += 1
            if estado in (("enviado",) if real else ("enviado", "simulado")):
                no_dia += 1
            if estado == "enviado" and pausa:
                time.sleep(pausa)
            avisar_que_esta_vivo(vivo)
    return totais


# ------------------------------------------------------------ linha de comando (só simulação)

def _ler_agora(texto: str | None) -> datetime:
    if not texto:
        return agora_utc()
    dt = datetime.fromisoformat(texto)
    if dt.tzinfo is None:                # horário da loja
        dt = dt.replace(tzinfo=ZoneInfo(PADROES["fuso"]))
    return _utc(dt)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Remarketing em SIMULAÇÃO (não envia nada).")
    parser.add_argument("--loja", type=int, help="só esta loja")
    parser.add_argument("--agora", help='fingir outra hora, no horário da loja: "2026-11-05T10:00"')
    parser.add_argument("--de-novo", action="store_true", help="apaga as simulações anteriores")
    args = parser.parse_args(argv)

    banco.criar_tabelas()
    agora = _ler_agora(args.agora)
    ids = [args.loja] if args.loja else _ids_lojas_ativas()
    print(f"[Remarketing] SIMULAÇÃO: nada é enviado. Hora usada (UTC): {agora:%Y-%m-%d %H:%M}")

    for loja_id in ids:
        if args.de_novo:
            print(f"Loja {loja_id}: {limpar_simulacoes(loja_id)} simulações apagadas.")
        print(f"\nLoja {loja_id} - situação de cada lead:")
        lista = candidatos(loja_id, agora)
        if not lista:
            print("  (nenhum lead com conversa no WhatsApp ou Telegram)")
        for d in lista:
            extra = f" (próximo: {d.proximo_em:%d/%m %H:%M} UTC)" if d.proximo_em and not d.elegivel else ""
            print(f"  {id_no_console(d.lead_id, d.canal)} ({d.canal}): {d.rotulo}{extra}")

    print()
    totais = rodar_remarketing(agora, envio_real=False, lojas=ids, pausa_s=0)
    print(f"\n[Remarketing] Resultado: {totais}")
    return 0


if __name__ == "__main__":
    import banco as _banco                  # SE3: este programa vê todas as lojas (modo sistema)
    _banco.declarar_sistema("app/jobs/remarketing.py")
    raise SystemExit(main())
