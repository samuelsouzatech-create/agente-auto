"""
Limites que protegem a conta da IA (SE6, decisão do Samuel e do analista, 10/12/2026).

1. Limite por cliente (por loja): no máximo `custos.respostas_cliente_hora` (30) respostas da IA por hora e
   `custos.respostas_cliente_dia` (100) por dia (hora e dia da loja). Estourou: o cliente recebe UMA vez por janela o
   TEXTO_LIMITE, a IA não é chamada para esse número até a janela virar, a equipe ganha um chamado com o motivo
   "limite de mensagens" (no máximo 1 por dia por cliente) e o operador é avisado. As mensagens do cliente continuam
   gravadas e visíveis no painel; o vendedor responde normal. O contador fica no Redis com expiração e SEM texto
   (só um número por cliente e janela).
2. Teto diário de IA que PARA: o gasto com IA da loja no dia (US$, tokens x preço em US$; SE6b) chegou em
   `custos.teto_diario_llm` (US$ 3), ou o de TODAS as lojas chegou no teto geral (US$ 15, app/config_sistema): a loja
   responde o mesmo TEXTO_LIMITE (uma vez por cliente no dia, com chamado), as mensagens automáticas pausam até a
   virada do dia e o operador é avisado (Telegram e alerta na visão geral, 1 aviso por dia).

Sem Redis, o limite por cliente não conta (aviso no log) e o teto diário (que vem do banco) continua valendo.
O texto fixo promete a equipe, por isso sempre sai com o chamado aberto (regra: promessa de contato só com chamado).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from app import relogio
from app.chaves import chave_redis, exigir_loja
from app.console import id_no_console

TEXTO_LIMITE = "Vou pedir para a equipe continuar com você por aqui."
MOTIVO_LIMITE = "limite de mensagens"
MOTIVO_TETO = "teto diário de IA da loja"
POR_HORA_PADRAO, POR_DIA_PADRAO = 30, 100
TETO_LOJA_PADRAO_USD = 3.0
FUSO_DO_TETO_GERAL = "America/Recife"         # o dia do teto geral (todas as lojas) é o de Brasília/Recife

# Os testes trocam a fábrica por um Redis falso. Cliente criado uma vez por processo.
FABRICA_REDIS = None
_cliente = None


def _redis():
    global _cliente
    if FABRICA_REDIS is not None:
        return FABRICA_REDIS()
    if _cliente is None:
        from app.jobs.trava import cliente_redis_sincrono
        _cliente = cliente_redis_sincrono()
    return _cliente


# ------------------------------------------------------------------ dinheiro: gasto de IA em US$
# SE6b (decisão do analista, 10/12/2026): o teto NUNCA falha aberto. O gasto do teto é calculado em US$ direto dos
# tokens x preço em US$ (a cotação do dólar serve só para mostrar em reais). Sem preço cadastrado: o preço padrão do
# modelo (abaixo) e um aviso ao operador uma vez por dia. Nunca conta como zero.

PRECO_PADRAO_USD = {"ia.entrada": 0.25, "ia.saida": 1.50}   # US$ por milhão de tokens (gemini-3.1-flash-lite)
TIPO_AVISO_PRECO = "preco_ia_padrao"


def _cambio(dia) -> float | None:
    from app import precos
    p = precos.preco_vigente("cambio.usd_brl", dia)
    return float(p["valor"]) if p and float(p["valor"] or 0) > 0 else None


def _preco_cadastrado_usd(item: str, dia) -> float | None:
    """O preço cadastrado em US$ por milhão. Preço cadastrado em reais só vira dólar com a cotação. Zero ou
    negativo não vale (seria o teto contando zero)."""
    from app import precos
    p = precos.preco_vigente(item, dia)
    if not p or float(p["valor"] or 0) <= 0:
        return None
    if (p.get("moeda") or "USD") == "USD":
        return float(p["valor"])
    cambio = _cambio(dia)
    return float(p["valor"]) / cambio if cambio else None


def precos_do_teto_usd(dia) -> tuple[float, float, float, list[str]]:
    """(entrada, saída, áudio) em US$ por milhão para o teto, e a lista do que faltou (usou o padrão)."""
    faltou = []
    valores = {}
    for item, padrao in PRECO_PADRAO_USD.items():
        valor = _preco_cadastrado_usd(item, dia)
        if valor is None:
            faltou.append(item)
            valor = padrao
        valores[item] = valor
    audio = _preco_cadastrado_usd("ia.audio", dia)          # sem preço de áudio: o de entrada (como em custos.py)
    return valores["ia.entrada"], valores["ia.saida"], audio if audio is not None else valores["ia.entrada"], faltou


def _tokens(inicio: str, fim: str, loja_id: int | None) -> tuple[int, int, int]:
    from banco import conectar
    sql = ("SELECT COALESCE(SUM(tokens_entrada), 0) AS e, COALESCE(SUM(tokens_saida), 0) AS s, "
           "COALESCE(SUM(tokens_audio), 0) AS a FROM uso_custos WHERE criado_em >= ? AND criado_em < ?")
    parametros: tuple = (inicio, fim)
    if loja_id is not None:
        sql += " AND loja_id = ?"
        parametros += (loja_id,)
    conexao = conectar()
    try:
        linha = conexao.execute(sql, parametros).fetchone()
        return int(linha["e"] or 0), int(linha["s"] or 0), int(linha["a"] or 0)
    finally:
        conexao.close()


def _avisar_preco_padrao(dia, faltou: list[str]) -> None:
    """Uma vez por dia (o aviso guarda a referência do dia): o teto está usando o preço padrão."""
    nomes = ", ".join("entrada" if f == "ia.entrada" else "saída" for f in faltou)
    _avisar_operador(None, TIPO_AVISO_PRECO, f"preco:{dia}",
                     f"⚠️ Preço da IA não cadastrado ({nomes}). O teto diário de IA está usando o preço padrão do "
                     "modelo (entrada US$ 0,25 e saída US$ 1,50 por milhão). Cadastre em Custos e preços.")


def _gasto_usd(inicio: str, fim: str, loja_id: int | None, dia) -> float:
    entrada, saida, audio = _tokens(inicio, fim, loja_id)
    p_entrada, p_saida, p_audio, faltou = precos_do_teto_usd(dia)
    if faltou and (entrada or saida or audio):
        _avisar_preco_padrao(dia, faltou)
    return round((entrada * p_entrada + saida * p_saida + audio * p_audio) / 1_000_000, 6)


def gasto_ia_usd_da_loja(loja, agora: datetime) -> float:
    dia = relogio.dia_local(loja, agora)
    inicio, fim = relogio.limites_do_dia_em_utc(loja.get("fuso"), dia)
    return _gasto_usd(inicio, fim, loja.id, dia)


def gasto_ia_usd_de_todas(agora: datetime) -> float:
    dia = relogio._utc(agora).astimezone(relogio.ZoneInfo(FUSO_DO_TETO_GERAL)).date()
    inicio, fim = relogio.limites_do_dia_em_utc(FUSO_DO_TETO_GERAL, dia)
    return _gasto_usd(inicio, fim, None, dia)


def teto_da_loja(loja) -> float:
    valor = loja.get("custos.teto_diario_llm")
    return TETO_LOJA_PADRAO_USD if valor in (None, "") else float(valor)


def motivo_da_parada(loja, agora: datetime | None = None) -> str | None:
    """'teto_loja' / 'teto_geral' quando a IA desta loja está parada hoje; None quando segue. Nunca derruba quem
    chamou: erro ao ler o gasto = segue (com aviso no log)."""
    from app.config_sistema import teto_geral_usd
    agora = agora or relogio.agora_utc()
    try:
        if gasto_ia_usd_da_loja(loja, agora) >= teto_da_loja(loja):
            return "teto_loja"
        if gasto_ia_usd_de_todas(agora) >= teto_geral_usd():
            return "teto_geral"
    except Exception as erro:
        print(f"[Limites] Aviso: não consegui ler o gasto de IA ({type(erro).__name__}); seguindo.")
    return None


def automaticas_paradas(loja, agora: datetime | None = None) -> bool:
    """As mensagens automáticas (cutucada, toques, pós-venda, reativação) pausam com o teto atingido."""
    return motivo_da_parada(loja, agora) is not None


# ------------------------------------------------------------------ contador por cliente (Redis)

def _janelas(loja, agora: datetime) -> tuple[str, str, int, int]:
    local = relogio.hora_local(loja, agora)
    hora, dia = local.strftime("%Y%m%d%H"), local.strftime("%Y%m%d")
    fim_hora = (local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)) - local
    fim_dia = (local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)) - local
    return hora, dia, max(int(fim_hora.total_seconds()), 1), max(int(fim_dia.total_seconds()), 1)


def _limites(loja) -> tuple[int, int]:
    h = loja.get("custos.respostas_cliente_hora")
    d = loja.get("custos.respostas_cliente_dia")
    return (POR_HORA_PADRAO if h in (None, "") else int(h)), (POR_DIA_PADRAO if d in (None, "") else int(d))


def janela_estourada(loja, lead_id: str, agora: datetime) -> tuple[str, int] | None:
    """(nome da janela, segundos até ela virar) quando o cliente já passou do limite; senão None."""
    hora, dia, falta_h, falta_d = _janelas(loja, agora)
    por_hora, por_dia = _limites(loja)
    try:
        r = _redis()
        n_dia = int(r.get(chave_redis("ia_dia", loja.id, lead_id) + ":" + dia) or 0)
        n_hora = int(r.get(chave_redis("ia_hora", loja.id, lead_id) + ":" + hora) or 0)
    except Exception as erro:
        print(f"[Limites] Aviso: sem Redis para o limite por cliente ({type(erro).__name__}); seguindo sem ele.")
        return None
    if n_dia >= por_dia:
        return "dia:" + dia, falta_d
    if n_hora >= por_hora:
        return "hora:" + hora, falta_h
    return None


def contar_resposta(loja, lead_id: str, agora: datetime) -> None:
    """Uma resposta da IA para este cliente (chamada depois que a IA respondeu)."""
    hora, dia, falta_h, falta_d = _janelas(loja, agora)
    try:
        r = _redis()
        for chave, falta in ((chave_redis("ia_hora", loja.id, lead_id) + ":" + hora, falta_h),
                             (chave_redis("ia_dia", loja.id, lead_id) + ":" + dia, falta_d)):
            r.incr(chave)
            r.expire(chave, falta + 60)
    except Exception as erro:
        print(f"[Limites] Aviso: não contei a resposta no Redis ({type(erro).__name__}).")


def _primeira_vez(chave: str, segundos: int) -> bool:
    """True só na primeira vez da janela (SET NX com expiração). Sem Redis: True (melhor avisar do que sumir)."""
    try:
        return bool(_redis().set(chave, "1", nx=True, ex=max(int(segundos), 1)))
    except Exception:
        return True


# ------------------------------------------------------------------ o que o turno faz

def _abrir_chamado(loja, lead_id: str, motivo: str, dia: str, falta_dia: int) -> None:
    from app.core import turno as t               # o mesmo acionar_handoff do turno (os testes trocam lá)
    if not _primeira_vez(chave_redis("ia_chamado", loja.id, lead_id) + ":" + dia, falta_dia):
        return
    if t.estado_do_handoff(lead_id, loja.id) != "ativo":
        return                                    # já tem chamado (ou vendedor): não abre outro
    t.acionar_handoff.func(motivo=motivo, resumo="O assistente parou de responder este cliente por hoje; "
                         "a equipe continua por aqui.", lead_id=lead_id, loja_id=loja.id)


def _avisar_operador(loja, tipo: str, referencia: str, texto: str) -> None:
    from app import avisos
    try:
        chat = avisos.chat_do_operador()
        avisos.avisar_uma_vez(loja.id if loja is not None else None, tipo, referencia, [chat] if chat else [], texto)
    except Exception as erro:
        print(f"[Limites] Aviso: não consegui avisar o operador ({type(erro).__name__}).")


def antes_da_ia(loja_id, canal: str, lead_id: str, agora: datetime | None = None) -> tuple[bool, str | None]:
    """Chamado pelo turno ANTES da IA (a fala do cliente já foi gravada).
    (False, None) = segue normal. (True, texto) = não chama a IA: manda o texto fixo (primeira vez da janela).
    (True, None) = não chama a IA e fica em silêncio (o texto fixo já saiu nesta janela)."""
    from app.lojas import carregar_loja
    loja = carregar_loja(exigir_loja(loja_id))
    agora = agora or relogio.agora_utc()
    _, dia, _, falta_dia = _janelas(loja, agora)
    parada = motivo_da_parada(loja, agora)
    if parada:
        quem = "desta loja" if parada == "teto_loja" else "de todas as lojas"
        print(f"[Limites] Loja {loja.id}: teto diário de IA {quem} atingido. Cliente "
              f"{id_no_console(lead_id, canal)} recebe a mensagem fixa (uma vez no dia).")
        if parada == "teto_loja":
            _avisar_operador(loja, "teto_ia_loja", f"loja:{loja.id}:{dia}",
                             f"⛔ {loja.nome}: chegou no teto diário de IA (US$ {teto_da_loja(loja):.2f}). "
                             "O assistente parou de responder nesta loja até a virada do dia; as mensagens "
                             "automáticas também pausaram. A equipe recebe os chamados.")
        else:
            from app.config_sistema import teto_geral_usd
            _avisar_operador(None, "teto_ia_geral", f"geral:{dia}",
                             f"⛔ Todas as lojas: chegaram no teto diário de IA (US$ {teto_geral_usd():.2f}). "
                             "O assistente parou de responder em todas as lojas até a virada do dia.")
        if not _primeira_vez(chave_redis("ia_teto_texto", loja.id, lead_id) + ":" + dia, falta_dia):
            return True, None
        _abrir_chamado(loja, lead_id, MOTIVO_TETO, dia, falta_dia)
        return True, TEXTO_LIMITE
    janela = janela_estourada(loja, lead_id, agora)
    if janela is None:
        return False, None
    nome, falta = janela
    print(f"[Limites] Loja {loja.id}: cliente {id_no_console(lead_id, canal)} passou do limite de respostas "
          f"({nome.split(':')[0]}). Sem IA até a janela virar.")
    if not _primeira_vez(chave_redis("ia_limite_texto", loja.id, lead_id) + ":" + nome, falta):
        return True, None
    _abrir_chamado(loja, lead_id, MOTIVO_LIMITE, dia, falta_dia)
    _avisar_operador(loja, "limite_cliente", f"loja:{loja.id}:{lead_id}:{dia}",
                     f"⚠️ {loja.nome}: o cliente {id_no_console(lead_id, canal)} passou do limite de respostas do "
                     "assistente. A equipe recebeu um chamado; o assistente volta a responder quando a janela virar.")
    return True, TEXTO_LIMITE


def contar(loja_id, lead_id: str, agora: datetime | None = None) -> None:
    """O turno chama depois de cada resposta da IA. Nunca derruba o turno."""
    try:
        from app.lojas import carregar_loja
        contar_resposta(carregar_loja(exigir_loja(loja_id)), lead_id, agora or relogio.agora_utc())
    except Exception as erro:
        print(f"[Limites] Aviso: não contei a resposta ({type(erro).__name__}).")


def ia_bloqueada(loja_id, lead_id: str, agora: datetime | None = None) -> bool:
    """Sem efeito colateral: a IA está parada para este cliente agora? (foto e áudio checam ANTES de ler ou
    transcrever: a leitura também é uma chamada de IA). O turno de texto que vem depois manda o texto fixo."""
    try:
        from app.lojas import carregar_loja
        loja = carregar_loja(exigir_loja(loja_id))
        agora = agora or relogio.agora_utc()
        return motivo_da_parada(loja, agora) is not None or janela_estourada(loja, lead_id, agora) is not None
    except Exception as erro:
        print(f"[Limites] Aviso: não conferi o limite antes da mídia ({type(erro).__name__}).")
        return False
