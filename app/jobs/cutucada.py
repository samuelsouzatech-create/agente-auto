"""
Cutucada do remarketing (Maratona 5, RG3b; decisão do Samuel: "O Léo é um vendedor 24 h. Cliente que
para de responder recebe uma cutucada rápida a qualquer hora; mensagem nova nunca começa depois das 20 h.")

O que é: o Léo falou por último e o cliente não respondeu. remarketing.cutucada_min (padrão 5) minutos
depois, a QUALQUER hora (inclusive de madrugada), sai UMA frase curta sobre o assunto da conversa,
escrita pelo redator (texto livre, só dentro da janela de 24 h; nunca por modelo).

  - Uma por silêncio (o silêncio é marcado pela última fala do cliente: cliente voltou = silêncio novo).
  - Não é toque: não conta nos 3 toques, nem no limite do dia nem no do mês (tabela própria, migração 25).
  - Não sai se: o cliente encerrou ("vou pensar", "obrigado", "valeu"...; aí vai direto ao 1º toque),
    o Léo se despediu, há chamado aberto ou vendedor na conversa, o cliente pediu para não ser
    procurado / disse que não tem interesse / pediu um tempo, já comprou, a loja marcou "não enviar",
    a loja está pausada ou em sombra, o remarketing está desligado, a janela de 24 h fechou.
  - Só depois de uma fala de CONVERSA do Léo (não depois de retomada, pós-venda ou reativação).
  - Atrasou mais de ATRASO_MAXIMO (relógio parado, módulo ligado agora): não sai (não é mais "rápida").
  - Usa a trava por cliente (RG1): o cliente está sendo atendido agora = não sai nesta volta.
  - O relógio (runner) confere a cada ciclo de 30 s.

MODO SIMULAÇÃO: o mesmo do remarketing (real_para): grava 'simulado' com o texto, não envia, não
grava na conversa.
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from banco import conectar
from app.chaves import exigir_loja
from app.console import id_no_console
from app.custos import Uso, registrar_uso, uso_das_mensagens
from app.guarda_politica import sem_emoji
from app.interesse import pode_contatar
from app.janela import CANAIS_COM_JANELA, CANAIS_SEM_JANELA, DURACAO_JANELA, MARGEM_SEGURANCA
from app.lojas import Loja, carregar_loja, modulo_ativo
from app.relogio import agora_utc, dia_local, do_banco, para_banco
from app.limites_ia import automaticas_paradas     # SE6: teto diário de IA pausa as automáticas

CUTUCADA_PADRAO_MIN = 5
ATRASO_MAXIMO = timedelta(hours=1)          # cutucada é rápida: com mais de 1 h de atraso, não sai
LIMITE_CUTUCADA = 160                       # "uma frase curta"
AUTOR = "cutucada"
AUTORES_AUTOMATICOS = ("remarketing", "pos_venda", "reativacao", AUTOR)

MOTIVOS = {
    "elegivel": "Pode receber a cutucada agora",
    "sem_conversa": "O cliente ainda não falou neste canal",
    "cliente_falou_por_ultimo": "A última fala é do cliente",
    "nao_e_conversa": "A última fala do Léo foi automática (retomada, pós-venda ou reativação)",
    "vendedor_na_conversa": "Vendedor na conversa ou chamado aberto",
    "cedo": "Ainda não deu o tempo da cutucada",
    "atrasada": "Passou da hora da cutucada (ela é rápida: não sai atrasada)",
    "ja_cutucou": "Já recebeu a cutucada neste silêncio",
    "janela_fechada": "Janela de 24 h fechada (cutucada nunca vai por modelo)",
    "cliente_encerrou": "O cliente encerrou a conversa (vai direto ao 1º toque)",
    "leo_se_despediu": "A última fala do Léo foi despedida",
    "nao_contatar": "Pediu para não ser procurado, não tem interesse ou pediu um tempo",
    "ja_comprou": "Já comprou",
    "bloqueado_pela_loja": "A loja marcou para não enviar",
}

# O cliente encerrou: "vou pensar", "depois te falo", "obrigado", "valeu" e parecidos.
_ENCERROU = re.compile(
    r"(?i)\b(vou\s+pensar|vou\s+ver\s+(isso|aqui|com|e\s+te)|deixa\s+eu\s+(pensar|ver)"
    r"|depois\s+(eu\s+)?(te\s+)?(falo|aviso|vejo|retorno|chamo|respondo|mando)"
    r"|(eu\s+)?te\s+(falo|aviso|chamo|retorno)\s+(depois|mais\s+tarde|amanh)"
    r"|mais\s+tarde\s+(eu\s+)?(falo|vejo|te\s+falo|respondo)|outra\s+hora|qualquer\s+coisa\s+(eu\s+)?(te\s+)?(chamo|falo|aviso)"
    r"|obrigad[oa]|obg|brigad[oa]|agrade[cç]o|valeu|vlw|tchau|at[eé]\s+(mais|logo|amanh[aã]|depois|breve)|falou\b|flw"
    r"|boa\s+noite\s*[!.]*$|bom\s+descanso|fechou\s*[!.]*$)")

# O Léo se despediu.
_DESPEDIDA = re.compile(
    r"(?i)(at[eé]\s+(mais|logo|breve|amanh[aã]|a\s+pr[oó]xima)|tchau|abra[cç]o|bom\s+descanso"
    r"|tenha\s+(um|uma)\s+(bom|[oó]tim[oa]|boa|excelente)|fico\s+(à|a)\s+disposi|estou\s+(à|a)\s+disposi"
    r"|sigo\s+(à|a)\s+disposi|qualquer\s+(coisa|d[uú]vida),?\s+([eé]\s+s[oó]\s+)?(me\s+)?(chamar|chama|falar|fala)"
    r"|quando\s+quiser,?\s+([eé]\s+s[oó]\s+)?(me\s+)?(chamar|chama|falar)|disponha|foi\s+um\s+prazer|boa\s+noite\s*[!.]*$)")

# Proibido na cutucada: cobrar resposta.
_COBRANCA = re.compile(
    r"(?i)(sumiu|sumid[oa]|est[aá]\s+a[ií]|t[aá]\s+a[ií]|ainda\s+(est[aá]|t[aá])\s+(a[ií]|por\s+a[ií]|comigo)"
    r"|n[aã]o\s+(me\s+)?respond|ficou\s+sem\s+respo|sem\s+resposta|cad[eê]\s+voc|esqueceu\s+de\s+mim"
    r"|me\s+ignor|vi\s+que\s+voc[eê]\s+n[aã]o|aguardando\s+(sua|seu|a\s+sua)\s+respost|alguma\s+not[ií]cia)")
_CUMPRIMENTO = re.compile(r"(?i)^\s*(oi|ol[aá]|e\s+a[ií]|bom\s+dia|boa\s+tarde|boa\s+noite)\b")
_FIM_DE_FRASE = re.compile(r"[.!?]+\s+(?=\S)")


@dataclass(frozen=True)
class DecisaoCutucada:
    loja_id: int
    lead_id: str
    canal: str
    pode: bool
    motivo: str
    silencio_de: datetime | None = None      # a última fala do cliente (marca o silêncio)
    ultima_leo: str = ""                     # o texto da última fala do Léo (ou do vendedor, M7 V3)
    vendedor: str = ""                       # M7 V3: o vendedor falou por último (nome); "" = foi o Léo

    @property
    def rotulo(self) -> str:
        return MOTIVOS.get(self.motivo, self.motivo)


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def minutos_da_cutucada(loja: Loja) -> int:
    valor = loja.get("remarketing.cutucada_min")
    return CUTUCADA_PADRAO_MIN if valor is None else int(valor)


def cliente_encerrou(texto: str) -> bool:
    return bool(_ENCERROU.search(str(texto or "")))


def leo_se_despediu(texto: str) -> bool:
    from app.core.turno import MENSAGEM_ERRO          # a mensagem de erro já pede para mandar de novo
    texto = str(texto or "")
    return texto.strip() == MENSAGEM_ERRO or bool(_DESPEDIDA.search(texto))


def _ler(conexao, sql, args):
    return conexao.execute(sql, args).fetchall()


def avaliar_cutucada(loja: Loja, lead_id: str, canal: str, agora: datetime) -> DecisaoCutucada:
    """UM cliente, direto do banco (a conferência dentro da trava usa esta mesma função)."""
    agora = _utc(agora)
    loja_id = loja.id

    def nao(motivo, silencio=None):
        return DecisaoCutucada(loja_id, lead_id, canal, False, motivo, silencio)

    conexao = conectar()
    try:
        ultimas = _ler(conexao, "SELECT direcao, conteudo, autor, criado_em FROM mensagens WHERE loja_id = ? "
                                "AND lead_id = ? AND canal = ? ORDER BY criado_em DESC, id DESC LIMIT 1",
                       (loja_id, lead_id, canal))
        cliente = _ler(conexao, "SELECT conteudo, criado_em FROM mensagens WHERE loja_id = ? AND lead_id = ? "
                                "AND canal = ? AND direcao = 'cliente' ORDER BY criado_em DESC, id DESC LIMIT 1",
                       (loja_id, lead_id, canal))
        if not cliente:
            return nao("sem_conversa")
        silencio = do_banco(cliente[0]["criado_em"])
        ultima = ultimas[0]
        if ultima["direcao"] == "cliente":
            return nao("cliente_falou_por_ultimo", silencio)
        # M7 V3: o vendedor falou por último e o cliente não respondeu: a régua vale (chamado aberto ou não).
        do_vendedor = ultima["direcao"] == "vendedor"
        if ultima["direcao"] not in ("leo", "vendedor"):
            return nao("vendedor_na_conversa", silencio)
        if not do_vendedor and (ultima["autor"] or "") in AUTORES_AUTOMATICOS:
            return nao("ja_cutucou" if ultima["autor"] == AUTOR else "nao_e_conversa", silencio)
        if _ler(conexao, "SELECT 1 FROM remarketing_cutucadas WHERE loja_id = ? AND lead_id = ? AND canal = ? "
                         "AND silencio_de = ?", (loja_id, lead_id, canal, para_banco(silencio))):
            return nao("ja_cutucou", silencio)
        if not do_vendedor and _ler(conexao, "SELECT 1 FROM handoffs WHERE loja_id = ? AND lead_id = ? "
                         "AND estado IN ('aguardando_humano', 'humano_assumiu') LIMIT 1", (loja_id, lead_id)) \
                or not do_vendedor and _ler(conexao, "SELECT 1 FROM mensagens WHERE loja_id = ? AND lead_id = ? AND canal = ? "
                                 "AND direcao = 'vendedor' AND criado_em > ? LIMIT 1",
                        (loja_id, lead_id, canal, para_banco(silencio))):
            return nao("vendedor_na_conversa", silencio)
        ja_comprou = _ler(conexao, "SELECT 1 FROM resultados WHERE loja_id = ? AND lead_id = ? AND resultado = 'comprou' "
                                   "UNION SELECT 1 FROM vendas WHERE loja_id = ? AND lead_id = ? LIMIT 1",
                          (loja_id, lead_id, loja_id, lead_id))
        bloqueio = _ler(conexao, "SELECT 1 FROM bloqueios_envio WHERE loja_id = ? AND lead_id = ? "
                                 "AND desfeito_em IS NULL AND tipo IN ('todos', 'remarketing') LIMIT 1",
                        (loja_id, lead_id))
    finally:
        conexao.close()

    fala_do_leo = do_banco(ultima["criado_em"])
    devida = fala_do_leo + timedelta(minutes=minutos_da_cutucada(loja))
    if agora < devida:
        return nao("cedo", silencio)
    if agora > devida + ATRASO_MAXIMO:
        return nao("atrasada", silencio)
    if canal not in CANAIS_SEM_JANELA and (canal not in CANAIS_COM_JANELA
                                           or agora >= silencio + DURACAO_JANELA - MARGEM_SEGURANCA):
        return nao("janela_fechada", silencio)
    if cliente_encerrou(cliente[0]["conteudo"]):
        return nao("cliente_encerrou", silencio)
    if leo_se_despediu(ultima["conteudo"]):
        return nao("leo_se_despediu", silencio)
    if not pode_contatar(loja_id, lead_id, dia_local(loja, agora)):
        return nao("nao_contatar", silencio)
    if ja_comprou:
        return nao("ja_comprou", silencio)
    if bloqueio:
        return nao("bloqueado_pela_loja", silencio)
    return DecisaoCutucada(loja_id, lead_id, canal, True, "elegivel", silencio, str(ultima["conteudo"] or ""),
                           (ultima["autor"] or "Vendedor") if do_vendedor else "")


def candidatos(loja: Loja, agora: datetime) -> list[tuple[str, str]]:
    """Conversas em que a última fala é do Léo e caiu no intervalo da cutucada (uma consulta por loja)."""
    from app.elegibilidade import CANAIS_COM_REMARKETING
    agora = _utc(agora)
    minutos = minutos_da_cutucada(loja)
    desde = para_banco(agora - timedelta(minutes=minutos) - ATRASO_MAXIMO)
    ate = para_banco(agora - timedelta(minutes=minutos))
    canais = tuple(CANAIS_COM_REMARKETING)
    marcas = ",".join("?" for _ in canais)
    conexao = conectar()
    try:
        linhas = _ler(conexao,
                      f"SELECT m.lead_id, m.canal FROM mensagens m "
                      f"WHERE m.loja_id = ? AND m.direcao IN ('leo', 'vendedor') AND m.canal IN ({marcas}) "
                      f"AND m.criado_em >= ? AND m.criado_em <= ? "
                      f"AND NOT EXISTS (SELECT 1 FROM mensagens d WHERE d.loja_id = m.loja_id AND d.lead_id = m.lead_id "
                      f"  AND d.canal = m.canal AND d.criado_em > m.criado_em) "
                      f"ORDER BY m.criado_em", (loja.id, *canais, desde, ate))
    finally:
        conexao.close()
    vistos, saida = set(), []
    for l in linhas:
        chave = (str(l["lead_id"]), l["canal"])
        if chave not in vistos:
            vistos.add(chave)
            saida.append(chave)
    return saida


# ------------------------------------------------------------ texto

def _prompt_cutucada(loja: Loja, dados: dict, historico: list[dict]) -> str:
    from app.jobs.remarketing import _linha_do_carro
    from app.texto_do_cliente import AVISO_DE_DADOS
    agente = loja.get("nome_agente") or "Léo"
    return f"""Você é {agente}, da equipe de vendas da {loja.nome}.
Seu tom: {loja.get('tom') or 'simples, cordial e direto'}.

Você está no meio de uma conversa com este cliente. {_quem_falou_por_ultimo(dados)} e ele
ainda não respondeu. Escreva UMA frase curta para continuar a conversa: uma pergunta ou uma ajuda
concreta sobre o assunto da conversa, que vem na mensagem seguinte (ex.: tirar uma dúvida, mandar fotos que ele pediu, marcar
uma visita).

Como escrever:
- Uma frase só, com no máximo 120 caracteres. Natural, como um vendedor de verdade no WhatsApp.
- Não cumprimente de novo (nada de "oi", "olá", "bom dia", "boa noite") e não repita a sua última mensagem.
- Nunca cobre resposta: PROIBIDO "você sumiu", "está aí?", "ainda está por aí?", "não me respondeu" ou parecido.
- Sem markdown, sem emoji. Não fale de robô, IA ou assistente virtual.
- OFEREÇA, não diga que já fez: nada de "separei", "reservei", "já te mandei".
- Não invente preço, condição, desconto nem novidade ("chegou", "acabou de chegar"). Só fale de carros
  que aparecem na conversa ou na linha "Carro de interesse".
- Não diga prazo nem palavra de tempo ("já já", "em breve", "logo").{_ofertas(loja)}
- Escreva só a frase, sem aspas.
- {AVISO_DE_DADOS}

Nome do cliente: {dados['nome'] or 'não informado'}
Carro de interesse: {_linha_do_carro(dados)}"""


def _quem_falou_por_ultimo(dados: dict) -> str:
    """M7 V3: a última fala pode ser do vendedor; o Léo pode citá-la, sem repetir valor que não está na ficha."""
    vendedor = dados.get("vendedor_por_ultimo")
    if not vendedor:
        return "A sua última mensagem foi há poucos minutos"
    return (f"A última mensagem foi de {vendedor}, da equipe da loja, há poucos minutos. Você pode citar o "
            f"que {vendedor} disse (ex.: \"a proposta que {vendedor} te passou\"), mas NUNCA repita valor, "
            f"desconto ou condição que ele deu; não negocie")


def _ofertas(loja) -> str:
    from app.ofertas import orientacao_das_ofertas          # RG3c
    return "".join(f"\n- {l}" for l in orientacao_das_ofertas(loja))


def escrever_cutucada_com_ia(loja: Loja, lead_id: str, canal: str, dados: dict,
                             historico: list[dict]) -> tuple[str, Uso]:
    from app.core.agent import llm      # import tardio: os testes nunca chamam a IA
    from app.jobs.remarketing import _texto_da_ia, conversa_como_dados
    resposta = llm.invoke([("system", _prompt_cutucada(loja, dados, historico)),
                           ("human", conversa_como_dados(historico) + "\n\nEscreva a frase agora.")])
    return _texto_da_ia(resposta), uso_das_mensagens([resposta])


def limpar_cutucada(texto, permitidos=frozenset(), ultima_leo: str = "", loja=None) -> str:
    """As MESMAS guardas do redator (preço, fato inventado, promessa, ação inventada, emoji, texto
    interno, cara de robô) + as da cutucada: curta, uma frase, sem cumprimento, sem cobrar resposta."""
    from app.jobs.remarketing import _limpar_texto
    t = _limpar_texto(texto, permitidos, loja)
    if not t or len(t) > LIMITE_CUTUCADA or "\n" in t:
        return ""
    if _COBRANCA.search(t) or _CUMPRIMENTO.search(t) or len(_FIM_DE_FRASE.findall(t)) > 0:
        return ""
    if ultima_leo and " ".join(t.lower().split()) == " ".join(str(ultima_leo).lower().split()):
        return ""
    return t


def texto_reserva_cutucada(dados: dict) -> str:
    carro = dados.get("alternativa") or (dados.get("carro") if dados.get("carro_disponivel") else "")
    if carro:
        return f"Quer que eu te passe mais algum detalhe do {carro}?"
    return "Posso te ajudar com mais alguma informação?"


# ------------------------------------------------------------ gravação

def _gravar(loja_id, d: DecisaoCutucada, agora, estado, texto, origem, detalhe="") -> bool:
    """False = outra volta já gravou a cutucada deste silêncio (UNIQUE)."""
    conexao = conectar()
    try:
        cur = conexao.execute(
            "INSERT INTO remarketing_cutucadas (loja_id, lead_id, canal, silencio_de, estado, texto, origem, "
            "detalhe, criado_em) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (loja_id, lead_id, canal, silencio_de) DO NOTHING",
            (loja_id, d.lead_id, d.canal, para_banco(d.silencio_de), estado, texto, origem,
             detalhe[:300] or None, para_banco(agora)))
        conexao.commit()
        return cur.rowcount != 0
    finally:
        conexao.close()


def _na_conversa(loja_id, d: DecisaoCutucada, texto, agora) -> None:
    conexao = conectar()
    try:
        conexao.execute(
            "INSERT INTO mensagens (lead_id, loja_id, canal, direcao, tipo, conteudo, autor, criado_em) "
            "VALUES (?, ?, ?, 'leo', 'texto', ?, ?, ?)", (d.lead_id, loja_id, d.canal, texto, AUTOR, para_banco(agora)))
        conexao.commit()
    finally:
        conexao.close()


def processar(loja: Loja, d: DecisaoCutucada, agora: datetime, *, real: bool, redator, enviador) -> str:
    from app.filtro_remarketing import precos_da_conversa, precos_do_estoque
    from app.jobs.remarketing import CANAIS_COBRADOS, _dados_do_lead, _historico
    dados = _dados_do_lead(loja.id, d.lead_id)
    dados["vendedor_por_ultimo"] = d.vendedor                 # M7 V3
    historico = _historico(loja.id, d.lead_id, d.canal)
    try:
        bruto, uso = redator(loja, d.lead_id, d.canal, dados, historico)
    except Exception as erro:
        print(f"[Cutucada][loja {loja.id}] IA falhou ({type(erro).__name__}); usando texto reserva.")
        bruto, uso = "", Uso()
    # M7 V3: valor que só o vendedor disse não pode ser repetido pelo Léo (só os da ficha e do cliente).
    permitidos = (precos_da_conversa([m for m in historico if m.get("direcao") != "vendedor"])
                  | precos_do_estoque(loja.id, dados))
    texto, origem = limpar_cutucada(bruto, permitidos, d.ultima_leo, loja), "ia"
    if not texto:
        texto, origem = texto_reserva_cutucada(dados), "reserva"
    if not real:
        if not uso.vazio:
            registrar_uso(loja.id, d.lead_id, d.canal, uso, tipo="cutucada_simulada", agora=agora)
        estado = "simulado" if _gravar(loja.id, d, agora, "simulado", texto, origem) else "pulado"
    else:
        resultado = asyncio.run(enviador.texto(loja.id, d.canal, d.lead_id, texto))
        if resultado.ok:
            if not _gravar(loja.id, d, agora, "enviado", texto, origem):
                return "pulado"
            registrar_uso(loja.id, d.lead_id, d.canal, uso, tipo="cutucada",
                          msgs_servico=1 if d.canal in CANAIS_COBRADOS else 0, agora=agora)
            _na_conversa(loja.id, d, texto, agora)
            estado = "enviado"
        else:                                # falhou: não tenta de novo neste silêncio (nada de insistir)
            if not uso.vazio:
                registrar_uso(loja.id, d.lead_id, d.canal, uso, tipo="cutucada", agora=agora)
            _gravar(loja.id, d, agora, "falhou", texto, origem, resultado.detalhe or "")
            estado = "falhou"
    rotulo = {"enviado": "ENVIADA", "simulado": "SIMULADA (nada saiu)", "falhou": "FALHOU", "pulado": "JÁ FEITA"}[estado]
    print(f"[Cutucada][loja {loja.id}] {rotulo} -> {id_no_console(d.lead_id, d.canal)} ({d.canal})")
    if estado in ("enviado", "simulado"):
        print(f'    "{sem_emoji(texto)}"')
    return estado


def rodar_cutucadas(agora: datetime | None = None, *, envio_real: bool | None = None, redator=None,
                    enviador=None, lojas: list[int] | None = None, vivo=None) -> dict:
    from app.jobs.batimento import avisar_que_esta_vivo
    from app.jobs.remarketing import EnviadorReal, _ids_lojas_ativas
    from app.modo_envio import real_para
    from app.pausa import pausado
    from app.redis_lock import adquirir_lock_sincrono, liberar_lock_sincrono
    from app.sombra import em_sombra
    from app.experiencia import envio_liberado
    agora = _utc(agora or agora_utc())
    redator = redator or escrever_cutucada_com_ia
    enviador = enviador or EnviadorReal()
    totais = {"enviado": 0, "simulado": 0, "falhou": 0, "pulado": 0, "erro": 0}
    for loja_id in (lojas or _ids_lojas_ativas()):
        try:
            loja = carregar_loja(exigir_loja(loja_id))
            if not loja.ativo or not modulo_ativo(loja, "remarketing") or pausado(loja_id) or automaticas_paradas(loja, agora) or em_sombra(loja_id):
                continue
            if not envio_liberado(loja, "cutucada"):    # M9 (OP5): a experiência desliga a cutucada?
                continue
            fila = candidatos(loja, agora)
            real = real_para(loja, "remarketing", envio_real) if fila else False
        except Exception as erro:
            print(f"[Cutucada] Erro na loja {loja_id}: {sem_emoji(repr(erro))}")
            continue
        avisar_que_esta_vivo(vivo)
        for lead_id, canal in fila:
            token = adquirir_lock_sincrono(lead_id, loja_id=loja_id)
            if token is None:                # o cliente está sendo atendido agora: fica para a próxima volta
                totais["pulado"] += 1
                continue
            try:
                d = avaliar_cutucada(loja, lead_id, canal, agora)       # confere de novo, dentro da trava
                estado = processar(loja, d, agora, real=real, redator=redator, enviador=enviador) if d.pode else "pulado"
            except Exception as erro:
                print(f"[Cutucada][loja {loja_id}] Erro com {id_no_console(lead_id, canal)}: {sem_emoji(repr(erro))}")
                estado = "erro"
            finally:
                liberar_lock_sincrono(lead_id, token, loja_id=loja_id)
            totais[estado] += 1
            avisar_que_esta_vivo(vivo)
    return totais
