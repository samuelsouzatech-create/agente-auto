"""
Quem a loja pode procurar AGORA (Etapa 2, Bloco 2; P5 e S6 do Plano Mestre).

Uma regra só decide (a função de decisão deste arquivo). Duas formas de
buscar os dados para ela:
  avaliar(loja_id, lead_id, canal, agora): UM cliente, consultando o banco
      na hora. É o que o robô usa na reconferência logo antes de enviar.
  fotografia(loja_id, agora) + decidir(foto, lead_id, canal): a loja
      inteira lida de uma vez (S6): poucas consultas por loja, nenhuma por
      cliente. É o que a lista (candidatos, elegiveis e as telas) usa.
Um teste (tests/test_s6_mensagens.py) prova que as duas dão o mesmo
resultado para todos os motivos.

Não envia nem grava nada. Horas sempre em UTC; o horário de envio é o do
fuso da loja.

Ordem das conferências (a primeira que barrar decide o motivo):
  loja : desativada, módulo desligado, limite do contrato não definido,
         canal sem envio por iniciativa da loja
  lead : não quer contato / sem interesse, já comprou, teto de toques,
         a loja marcou "não enviar" (P5), conversa com vendedor,
         carência depois do atendimento (P5)
  tempo: nunca conversou, respondeu depois do último toque, intervalo
         ainda não passou, limite do mês, fora do horário de envio

Toques: só os ENVIADOS contam (simulado, falhou e bloqueado não gastam
o teto nem o limite). RG3c (decisão do analista): o teto de 3 vale por CICLO. O cliente que volta a
escrever reabre o ciclo inteiro (cutucada, 1º, 2º e 3º toques), contado do novo silêncio; o ciclo é
marcado pela última fala do cliente (coluna ciclo, migração 26). Freio: no máximo
remarketing.max_toques_30d (padrão 6) toques ENVIADOS por cliente, por loja, em 30 dias corridos
(as cutucadas não contam); atingiu, para até a janela de 30 dias liberar (motivo limite_30d).
Intervalos: o 1º toque usa remarketing.primeiro_toque_h (RG3b: padrão 2 h), contado da última
mensagem da conversa (de qualquer lado) ou da cutucada (app/jobs/cutucada.py), a mais recente; o
toque N usa intervalos_h[N-1], contado do toque anterior.

Faixa (RG3b, decisão do Samuel: "mensagem nova nunca começa depois das 20 h"): o 1º toque só COMEÇA
entre remarketing.faixa_inicio (9) e remarketing.faixa_fim (20), TODOS os dias, sem depender do
horário da loja; fora dela, sai na próxima abertura da faixa (09:00). O 2º e o 3º toques continuam no
horário de envio da loja (remarketing.horario_envio e dias_envio, cortados pela abertura da loja).

Atraso (RG1): passou mais de ATRASO_MAXIMO (3 dias) da hora em que o toque deveria sair: "atrasado",
não sai mais (a conversa nova do cliente recomeça a conta do 1º toque).

Carência (P5): sem retomada por remarketing.carencia_dias depois que um
vendedor atendeu ou uma visita foi marcada (a visita conta do dia em que
foi marcada: a data combinada é texto livre; decisão A7). 0 = desligada.
M7 (V1): chamado fechado sozinho por falta de atividade (encerrado_motivo 'parado') não conta: ninguém
atendeu, e o cliente volta ao ciclo.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone

from banco import conectar
from app.bloqueios import bloqueado
from app.chaves import exigir_loja
from app.interesse import pode_contatar, situacao_do_lead
from app.janela import (
    CANAIS_COM_JANELA, CANAIS_SEM_JANELA, DURACAO_JANELA, MARGEM_SEGURANCA,
    janela_aberta, ultima_mensagem_do_cliente,
)
from app.lojas import TETO_TOQUES_REMARKETING, carregar_loja, modulo_ativo
from app.relogio import dia_local, do_banco, fuso, hora_local, horario_do_dia, para_banco

CANAIS_COM_REMARKETING = ("whatsapp", "telegram", "instagram")   # telegram: modo de testes
# IG1: no Instagram não existe modelo aprovado: fora da janela de 24 h, nada sai.
CANAIS_SEM_MODELO = frozenset({"instagram"})
HORARIO_ENVIO_PADRAO = "09:00-19:00"
DIAS_ENVIO_PADRAO = (0, 1, 2, 3, 4, 5)
PRIMEIRO_TOQUE_PADRAO_H = 2                # RG3b: era 20 (RG3) e 48 antes
FAIXA_INICIO_PADRAO = 9                    # RG3b: o 1º toque só começa entre 09:00 e 20:00, todo dia
FAIXA_FIM_PADRAO = 20
INTERVALOS_PADRAO_H = (48, 48, 120)          # M7 (V1): o 1º usa primeiro_toque_h; 2º 48 h; 3º 120 h
CARENCIA_PADRAO_DIAS = 7
# RG1 (Maratona 5): toque que passou mais que isto da hora em que deveria sair não sai mais (não
# manda "ainda tem interesse?" semanas depois, ex.: relógio parado ou módulo ligado tarde).
ATRASO_MAXIMO = timedelta(days=3)
MAX_TOQUES_30D_PADRAO = 6                  # RG3c: freio por cliente, por loja, em 30 dias corridos
JANELA_DO_FREIO = timedelta(days=30)

ROTULOS = {
    "elegivel": "Pode receber agora",
    "loja_inativa": "Loja desativada",
    "modulo_desligado": "Remarketing desligado nesta loja",
    "limite_nao_definido": "Limite mensal do contrato ainda não definido",
    "canal_sem_envio": "Este canal não recebe mensagem por iniciativa da loja",
    "nao_contatar": "Pediu para não ser procurado",
    "sem_interesse": "Disse que não tem interesse",
    "pediu_tempo": "Pediu um tempo",
    "ja_comprou": "Já comprou",
    "teto_atingido": "Já recebeu o número máximo de contatos",
    "experiencia": "Desligado durante o período de experiência",                # M9 (OP5)
    "bloqueado_pela_loja": "A loja marcou para não enviar",
    "com_vendedor": "Conversa com vendedor",
    "carencia": "Pausa depois do atendimento com vendedor ou da visita marcada",
    "sem_conversa": "Nunca conversou com a loja neste canal",
    "aguardando_intervalo": "Ainda não deu o tempo do próximo contato",
    "limite_mensal": "Limite de contatos do mês atingido",
    "fora_do_horario": "Fora do horário de envio",
    "atrasado": "Passou mais de 3 dias da hora do contato: não sai mais",      # RG1
    "limite_30d": "Já recebeu o máximo de retomadas em 30 dias",              # RG3c
    "visita_marcada": "Visita marcada: nada antes do dia seguinte à visita",   # M7 V3
    "visita_remarcar": "Pode receber o \"Conseguiu vir? Quer remarcar?\"",     # M7 V3
}
# M7 V3 (R8): a visita com data de verdade (agendamentos.data_marcada, migração 28) segura a régua até o
# dia da visita; no dia seguinte, às HORA_REMARCAR, sem venda, sai o "Conseguiu vir? Quer remarcar?" (um
# toque do ciclo, uma vez por visita). Agendamento antigo (sem a data) segue a carência de antes.
HORA_REMARCAR = 10


@dataclass(frozen=True)
class Decisao:
    loja_id: int
    lead_id: str
    canal: str
    elegivel: bool
    motivo: str
    toque: int | None = None             # número do PRÓXIMO toque
    proximo_em: datetime | None = None   # quando pode (UTC), se der para saber
    janela_aberta: bool | None = None    # só calculada quando elegível
    ciclo: str = ""                      # RG3c: a marca do ciclo (última fala do cliente, texto do banco)
    visita_id: int | None = None         # M7 V3: o toque é o "Conseguiu vir? Quer remarcar?" desta visita

    @property
    def rotulo(self) -> str:
        return ROTULOS.get(self.motivo, self.motivo)


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _limpo(texto) -> str:
    return " ".join(str(texto or "").split())


# ------------------------------------------------------------ horário

def _faixa_envio(loja) -> tuple[time, time]:
    faixa = loja.get("remarketing.horario_envio") or HORARIO_ENVIO_PADRAO
    inicio, fim = faixa.split("-")
    return time.fromisoformat(inicio), time.fromisoformat(fim)


def _dias_envio(loja) -> set[int]:
    return set(loja.get("remarketing.dias_envio") or DIAS_ENVIO_PADRAO)


def _janela_do_dia(loja, dia: date):
    """H13: a janela de envio daquele dia, cortada pela abertura da loja
    (sábado 08:00-13:00 com janela 09:00-19:00 = 09:00-13:00). None = não envia."""
    if dia.weekday() not in _dias_envio(loja):
        return None
    aberta = horario_do_dia(loja, dia.weekday())
    if aberta is None:
        return None
    inicio, fim = _faixa_envio(loja)
    inicio = max(inicio, time.fromisoformat(aberta[0]))
    fim = min(fim, time.fromisoformat(aberta[1]))
    return (inicio, fim) if inicio < fim else None


def no_horario_de_envio(loja, quando: datetime) -> bool:
    local = hora_local(loja, _utc(quando))
    janela = _janela_do_dia(loja, local.date())
    return janela is not None and janela[0] <= local.time() < janela[1]


def proxima_abertura(loja, quando: datetime) -> datetime:
    """'quando', se já estiver no horário; senão, a próxima abertura (UTC)."""
    quando = _utc(quando)
    if no_horario_de_envio(loja, quando):
        return quando
    local = hora_local(loja, quando)
    for d in range(8):
        dia = local.date() + timedelta(days=d)
        janela = _janela_do_dia(loja, dia)
        if janela is None:
            continue
        abertura = datetime.combine(dia, janela[0], tzinfo=fuso(loja))
        if abertura > local:
            return abertura.astimezone(timezone.utc)
    return quando   # loja sem nenhum dia em comum com os dias de envio


# ------------------------------------------------------------ faixa do 1º toque (RG3b)

def _faixa_do_primeiro_toque(loja) -> tuple[time, time]:
    inicio = loja.get("remarketing.faixa_inicio")
    fim = loja.get("remarketing.faixa_fim")
    inicio = FAIXA_INICIO_PADRAO if inicio is None else int(inicio)
    fim = FAIXA_FIM_PADRAO if fim is None else int(fim)
    return time(inicio), (time(fim) if fim < 24 else time.max)


def na_faixa_do_primeiro_toque(loja, quando: datetime) -> bool:
    """O fim não entra: com a faixa 9-20, 20:00 em ponto já é fora."""
    inicio, fim = _faixa_do_primeiro_toque(loja)
    return inicio <= hora_local(loja, _utc(quando)).time() < fim


def proxima_na_faixa(loja, quando: datetime) -> datetime:
    """'quando', se já estiver na faixa do 1º toque; senão, a próxima abertura dela (UTC)."""
    quando = _utc(quando)
    if na_faixa_do_primeiro_toque(loja, quando):
        return quando
    inicio, _ = _faixa_do_primeiro_toque(loja)
    local = hora_local(loja, quando)
    dia = local.date() if local.time() < inicio else local.date() + timedelta(days=1)
    return datetime.combine(dia, inicio, tzinfo=fuso(loja)).astimezone(timezone.utc)


def _abertura(loja, toque: int):
    """A função 'próxima hora permitida' deste toque: faixa própria no 1º, horário da loja nos outros."""
    return (lambda q: proxima_na_faixa(loja, q)) if toque == 1 else (lambda q: proxima_abertura(loja, q))


def _inicio_do_dia_utc(loja, dia: date) -> datetime:
    return datetime.combine(dia, time(0), tzinfo=fuso(loja)).astimezone(timezone.utc)


def _inicio_do_mes(loja, agora: datetime) -> datetime:
    local = hora_local(loja, agora)
    return datetime(local.year, local.month, 1, tzinfo=fuso(loja))


def _inicio_do_proximo_mes(loja, agora: datetime) -> datetime:
    local = hora_local(loja, agora)
    ano, mes = (local.year + 1, 1) if local.month == 12 else (local.year, local.month + 1)
    return datetime(ano, mes, 1, tzinfo=fuso(loja)).astimezone(timezone.utc)


# ------------------------------------------------------------ consultas de UM cliente

def _consulta(sql: str, parametros: tuple):
    conexao = conectar()
    try:
        return conexao.execute(sql, parametros).fetchall()
    finally:
        conexao.close()


def _toques_enviados(loja_id: int, lead_id: str, canal: str, ciclo: str) -> list[datetime]:
    linhas = _consulta(
        "SELECT COALESCE(enviado_em, criado_em) AS quando FROM remarketing_envios "
        "WHERE loja_id = ? AND lead_id = ? AND canal = ? AND ciclo = ? AND estado = 'enviado' "
        "ORDER BY toque",
        (loja_id, lead_id, canal, ciclo),
    )
    return [do_banco(l["quando"]) for l in linhas]


def _enviados_30d(loja_id: int, lead_id: str, agora: datetime) -> list[datetime]:
    """RG3c: toques ENVIADOS a este cliente nesta loja (qualquer canal e ciclo) nos últimos 30 dias."""
    linhas = _consulta(
        "SELECT enviado_em FROM remarketing_envios WHERE loja_id = ? AND lead_id = ? AND estado = 'enviado' "
        "AND enviado_em >= ? AND enviado_em <= ? ORDER BY enviado_em",
        (loja_id, lead_id, para_banco(agora - JANELA_DO_FREIO), para_banco(agora)),
    )
    return [do_banco(l["enviado_em"]) for l in linhas]


def _ja_comprou(loja_id: int, lead_id: str) -> bool:
    return bool(_consulta(
        "SELECT 1 FROM resultados WHERE loja_id = ? AND lead_id = ? AND resultado = 'comprou' "
        "UNION SELECT 1 FROM vendas WHERE loja_id = ? AND lead_id = ? LIMIT 1",
        (loja_id, lead_id, loja_id, lead_id),
    ))


def _com_vendedor(loja_id: int, lead_id: str) -> bool:
    return bool(_consulta(
        "SELECT 1 FROM handoffs WHERE loja_id = ? AND lead_id = ? "
        "AND estado IN ('aguardando_humano', 'humano_assumiu') LIMIT 1",
        (loja_id, lead_id),
    ))


# M7 V3: a última fala que conta (as automáticas do Léo não contam) é do VENDEDOR, num cliente com
# chamado aberto: a régua vale normalmente (o Léo decide pela conversa, não pelo status do chamado).
_AUTOMATICOS = "('cutucada', 'remarketing', 'pos_venda', 'reativacao')"
_SQL_VENDEDOR_POR_ULTIMO = (
    "SELECT m.lead_id, m.canal FROM mensagens m WHERE m.loja_id = ? AND m.direcao = 'vendedor' "
    "AND m.lead_id IN (SELECT lead_id FROM handoffs WHERE loja_id = ? "
    "                  AND estado IN ('aguardando_humano', 'humano_assumiu')) "
    "AND NOT EXISTS (SELECT 1 FROM mensagens d WHERE d.loja_id = m.loja_id AND d.lead_id = m.lead_id "
    "  AND d.canal = m.canal AND d.id > m.id "
    f"  AND NOT (d.direcao = 'leo' AND COALESCE(d.autor, '') IN {_AUTOMATICOS}))")


_SQL_VISITA = ("SELECT id, lead_id, data_marcada FROM agendamentos WHERE loja_id = ? AND status = 'agendado' "
               "AND data_marcada IS NOT NULL AND remarcar_em IS NULL")


def _visita(loja_id: int, lead_id: str) -> dict | None:
    linhas = _consulta(_SQL_VISITA + " AND lead_id = ? ORDER BY data_marcada DESC LIMIT 1", (loja_id, lead_id))
    return {"id": linhas[0]["id"], "data": do_banco(linhas[0]["data_marcada"])} if linhas else None


def _vendedor_por_ultimo(loja_id: int, lead_id: str, canal: str) -> bool:
    return bool(_consulta(_SQL_VENDEDOR_POR_ULTIMO + " AND m.lead_id = ? AND m.canal = ? LIMIT 1",
                          (loja_id, loja_id, lead_id, canal)))


def _dias_de_carencia(loja) -> int:
    dias = loja.get("remarketing.carencia_dias", CARENCIA_PADRAO_DIAS)
    return CARENCIA_PADRAO_DIAS if dias is None else int(dias)


def _marco_da_carencia(loja_id: int, lead_id: str) -> datetime | None:
    """Último atendimento de vendedor ou visita marcada (UTC), ou None."""
    linha = _consulta(
        "SELECT MAX(quando) AS quando FROM ("
        " SELECT COALESCE(encerrado_em, assumido_em) AS quando FROM handoffs"
        " WHERE loja_id = ? AND lead_id = ? AND assumido_em IS NOT NULL"
        " AND COALESCE(encerrado_motivo, '') != 'parado'"
        " UNION ALL"
        " SELECT criado_em AS quando FROM agendamentos WHERE loja_id = ? AND lead_id = ?"
        " AND data_marcada IS NULL)",
        (loja_id, lead_id, loja_id, lead_id),
    )
    if not linha or not linha[0]["quando"]:
        return None
    return do_banco(linha[0]["quando"])


def _fim_da_carencia(loja, loja_id: int, lead_id: str) -> datetime | None:
    """P5: quando acaba a pausa depois do atendimento. None = sem pausa."""
    dias = _dias_de_carencia(loja)
    if dias <= 0:
        return None
    marco = _marco_da_carencia(loja_id, lead_id)
    return marco + timedelta(days=dias) if marco else None


def _ultima_atividade(loja_id: int, lead_id: str, canal: str) -> datetime | None:
    linha = _consulta(
        "SELECT MAX(criado_em) AS quando FROM mensagens "
        "WHERE loja_id = ? AND lead_id = ? AND canal = ?",
        (loja_id, lead_id, canal),
    )
    return do_banco(linha[0]["quando"]) if linha and linha[0]["quando"] else None


def enviados_no_mes(loja_id, agora: datetime) -> int:
    """Remarketing + reativação (Bloco 6C) dividem o mesmo limite mensal."""
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    inicio = para_banco(_inicio_do_mes(loja, _utc(agora)))
    linha = _consulta(
        "SELECT (SELECT COUNT(*) FROM remarketing_envios WHERE loja_id = ? "
        "        AND estado = 'enviado' AND COALESCE(enviado_em, criado_em) >= ?) "
        "     + (SELECT COUNT(*) FROM reativacao WHERE loja_id = ? "
        "        AND estado = 'enviado' AND enviado_em >= ?) AS n",
        (loja_id, inicio, loja_id, inicio),
    )
    return int(linha[0]["n"])


def vagas_no_mes(loja_id, agora: datetime) -> int:
    loja_id = exigir_loja(loja_id)
    limite = carregar_loja(loja_id).get("remarketing.limite_mensal")
    if limite is None:
        return 0
    return max(0, int(limite) - enviados_no_mes(loja_id, agora))


# ------------------------------------------------------------ regras de tempo

def _max_toques_30d(loja) -> int:
    valor = loja.get("remarketing.max_toques_30d")
    return MAX_TOQUES_30D_PADRAO if valor is None else int(valor)


def _max_toques(loja) -> int:
    return min(int(loja.get("remarketing.max_toques") or TETO_TOQUES_REMARKETING),
               TETO_TOQUES_REMARKETING)


def _horas_ate_o_toque(loja, toque: int) -> int:
    if toque == 1:
        return int(loja.get("remarketing.primeiro_toque_h") or PRIMEIRO_TOQUE_PADRAO_H)
    intervalos = list(loja.get("remarketing.intervalos_h") or INTERVALOS_PADRAO_H)
    return int(intervalos[min(toque - 1, len(intervalos) - 1)])


# ------------------------------------------------------------ as duas formas de buscar

class _FonteBanco:
    """UM cliente, consultando o banco na hora (as mesmas consultas de antes do S6)."""

    def __init__(self, loja_id: int, lead_id: str, canal: str, agora: datetime):
        self.loja_id, self.lead_id, self.canal, self.agora = loja_id, lead_id, canal, agora

    def pode_contatar(self, hoje: date) -> bool:
        return pode_contatar(self.loja_id, self.lead_id, hoje)

    def em_experiencia(self) -> bool:                      # M9 (OP5)
        from app.experiencia import em_experiencia
        return em_experiencia(self.loja_id)

    def situacao(self):
        return situacao_do_lead(self.loja_id, self.lead_id)

    def ja_comprou(self) -> bool:
        return _ja_comprou(self.loja_id, self.lead_id)

    def toques(self, ciclo: str) -> list[datetime]:
        return _toques_enviados(self.loja_id, self.lead_id, self.canal, ciclo)

    def enviados_30d(self) -> list[datetime]:
        return _enviados_30d(self.loja_id, self.lead_id, self.agora)

    def bloqueado(self, toque: int) -> bool:
        return bloqueado(self.loja_id, self.lead_id, "remarketing", toque)

    def com_vendedor(self) -> bool:
        return _com_vendedor(self.loja_id, self.lead_id)

    def vendedor_por_ultimo(self) -> bool:
        return _vendedor_por_ultimo(self.loja_id, self.lead_id, self.canal)

    def visita(self):
        return _visita(self.loja_id, self.lead_id)

    def marco_carencia(self):
        return _marco_da_carencia(self.loja_id, self.lead_id)

    def ultima_cliente(self):
        return ultima_mensagem_do_cliente(self.loja_id, self.lead_id, self.canal)

    def ultima_atividade(self):
        return _ultima_atividade(self.loja_id, self.lead_id, self.canal)

    def ultima_cutucada(self):
        linha = _consulta(
            "SELECT MAX(criado_em) AS quando FROM remarketing_cutucadas WHERE loja_id = ? AND lead_id = ? "
            "AND canal = ? AND estado IN ('enviado', 'simulado')", (self.loja_id, self.lead_id, self.canal))
        return do_banco(linha[0]["quando"]) if linha and linha[0]["quando"] else None

    def enviados_no_mes(self) -> int:
        return enviados_no_mes(self.loja_id, self.agora)

    def janela_aberta(self) -> bool:
        return janela_aberta(self.loja_id, self.lead_id, self.canal, self.agora)


@dataclass
class Fotografia:
    """A loja inteira lida de uma vez (S6). Chaves: lead_id, ou (lead_id, canal)."""
    loja: object
    loja_id: int
    agora: datetime
    enviados_no_mes: int
    conversas: list = field(default_factory=list)          # [(lead_id, canal)], na ordem da fila
    ultima_cliente: dict = field(default_factory=dict)     # (lead, canal) -> datetime
    ultima_atividade: dict = field(default_factory=dict)   # (lead, canal) -> datetime
    optouts: set = field(default_factory=set)
    situacoes: dict = field(default_factory=dict)          # lead -> linha de situacao_lead
    compraram: set = field(default_factory=set)
    toques: dict = field(default_factory=dict)             # (lead, canal) -> [(ciclo, datetime)]
    enviados_30d: dict = field(default_factory=dict)       # lead -> [datetime] (RG3c)
    bloqueios: dict = field(default_factory=dict)          # lead -> [(tipo, passo)]
    com_vendedor: set = field(default_factory=set)
    vendedor_por_ultimo: set = field(default_factory=set)  # (lead, canal): M7 V3
    visitas: dict = field(default_factory=dict)            # lead -> {"id", "data"}: M7 V3
    marco_carencia: dict = field(default_factory=dict)     # lead -> datetime
    ultima_cutucada: dict = field(default_factory=dict)    # (lead, canal) -> datetime (RG3b)
    em_experiencia: bool = False                           # M9 (OP5): lido uma vez para a loja inteira


def fotografia(loja_id, agora: datetime) -> Fotografia:
    """Lê tudo que a decisão precisa, para todos os clientes, com consultas
    agrupadas por loja (nenhuma consulta por cliente)."""
    loja_id = exigir_loja(loja_id)
    agora = _utc(agora)
    loja = carregar_loja(loja_id)
    from app.experiencia import em_experiencia
    foto = Fotografia(loja=loja, loja_id=loja_id, agora=agora,
                      enviados_no_mes=enviados_no_mes(loja_id, agora), em_experiencia=em_experiencia(loja_id))
    canais = tuple(CANAIS_COM_REMARKETING)
    marcas = ",".join("?" for _ in canais)
    conexao = conectar()
    try:
        def ler(sql, parametros):
            return conexao.execute(sql, parametros).fetchall()

        for l in ler(f"SELECT lead_id, canal, MAX(criado_em) AS ultima FROM mensagens "
                     f"WHERE loja_id = ? AND direcao = 'cliente' AND canal IN ({marcas}) "
                     f"GROUP BY lead_id, canal ORDER BY ultima, lead_id", (loja_id, *canais)):
            chave = (str(l["lead_id"]), l["canal"])
            foto.conversas.append(chave)
            if l["ultima"]:
                foto.ultima_cliente[chave] = do_banco(l["ultima"])
        for l in ler(f"SELECT lead_id, canal, MAX(criado_em) AS ultima FROM mensagens "
                     f"WHERE loja_id = ? AND canal IN ({marcas}) GROUP BY lead_id, canal",
                     (loja_id, *canais)):
            if l["ultima"]:
                foto.ultima_atividade[(str(l["lead_id"]), l["canal"])] = do_banco(l["ultima"])
        foto.optouts = {str(l["lead_id"]) for l in ler(
            "SELECT DISTINCT lead_id FROM optouts WHERE loja_id = ?", (loja_id,))}
        foto.situacoes = {str(l["lead_id"]): dict(l) for l in ler(
            "SELECT * FROM situacao_lead WHERE loja_id = ?", (loja_id,))}
        foto.compraram = {str(l["lead_id"]) for l in ler(
            "SELECT lead_id FROM resultados WHERE loja_id = ? AND resultado = 'comprou' "
            "UNION SELECT lead_id FROM vendas WHERE loja_id = ?", (loja_id, loja_id))}
        for l in ler("SELECT lead_id, canal, ciclo, COALESCE(enviado_em, criado_em) AS quando "
                     "FROM remarketing_envios WHERE loja_id = ? AND estado = 'enviado' "
                     "ORDER BY lead_id, canal, toque", (loja_id,)):
            foto.toques.setdefault((str(l["lead_id"]), l["canal"]), []).append(
                (l["ciclo"] or "", do_banco(l["quando"])))
        for l in ler("SELECT lead_id, enviado_em FROM remarketing_envios WHERE loja_id = ? AND estado = 'enviado' "
                     "AND enviado_em >= ? AND enviado_em <= ? ORDER BY enviado_em",
                     (loja_id, para_banco(agora - JANELA_DO_FREIO), para_banco(agora))):
            foto.enviados_30d.setdefault(str(l["lead_id"]), []).append(do_banco(l["enviado_em"]))
        for l in ler("SELECT lead_id, tipo, passo FROM bloqueios_envio WHERE loja_id = ? "
                     "AND desfeito_em IS NULL AND tipo IN ('todos', 'remarketing')", (loja_id,)):
            foto.bloqueios.setdefault(_limpo(l["lead_id"]), []).append((l["tipo"], l["passo"]))
        foto.com_vendedor = {str(l["lead_id"]) for l in ler(
            "SELECT DISTINCT lead_id FROM handoffs WHERE loja_id = ? "
            "AND estado IN ('aguardando_humano', 'humano_assumiu')", (loja_id,))}
        foto.vendedor_por_ultimo = {(str(l["lead_id"]), l["canal"]) for l in ler(
            _SQL_VENDEDOR_POR_ULTIMO, (loja_id, loja_id))}
        for l in ler(_SQL_VISITA + " ORDER BY data_marcada", (loja_id,)):       # a mais nova fica
            foto.visitas[str(l["lead_id"])] = {"id": l["id"], "data": do_banco(l["data_marcada"])}
        for l in ler("SELECT lead_id, MAX(quando) AS quando FROM ("
                     " SELECT lead_id, COALESCE(encerrado_em, assumido_em) AS quando FROM handoffs"
                     " WHERE loja_id = ? AND assumido_em IS NOT NULL"
                     " AND COALESCE(encerrado_motivo, '') != 'parado'"
                     " UNION ALL"
                     " SELECT lead_id, criado_em AS quando FROM agendamentos WHERE loja_id = ?"
                     " AND data_marcada IS NULL)"
                     " GROUP BY lead_id", (loja_id, loja_id)):
            if l["quando"]:
                foto.marco_carencia[str(l["lead_id"])] = do_banco(l["quando"])
        for l in ler("SELECT lead_id, canal, MAX(criado_em) AS quando FROM remarketing_cutucadas "
                     "WHERE loja_id = ? AND estado IN ('enviado', 'simulado') GROUP BY lead_id, canal", (loja_id,)):
            if l["quando"]:
                foto.ultima_cutucada[(str(l["lead_id"]), l["canal"])] = do_banco(l["quando"])
    finally:
        conexao.close()
    return foto


class _FonteFoto:
    """Os dados de um cliente, tirados da fotografia (sem ir ao banco)."""

    def __init__(self, foto: Fotografia, lead_id: str, canal: str):
        self.f, self.lead_id, self.canal = foto, lead_id, canal
        self.chave = (lead_id, canal)

    def em_experiencia(self) -> bool:                      # M9 (OP5): da fotografia, sem ir ao banco
        return self.f.em_experiencia

    def pode_contatar(self, hoje: date) -> bool:
        # Mesma regra de app/interesse.py (pode_contatar), lida de uma vez.
        if self.lead_id in self.f.optouts:
            return False
        situacao = self.f.situacoes.get(self.lead_id)
        if situacao is None:
            return True
        if situacao["situacao"] == "pediu_tempo" and situacao.get("retomar_em"):
            return hoje >= date.fromisoformat(situacao["retomar_em"])
        return False

    def situacao(self):
        return self.f.situacoes.get(self.lead_id)

    def ja_comprou(self) -> bool:
        return self.lead_id in self.f.compraram

    def toques(self, ciclo: str) -> list[datetime]:
        return [quando for c, quando in self.f.toques.get(self.chave, []) if c == ciclo]

    def enviados_30d(self) -> list[datetime]:
        return list(self.f.enviados_30d.get(self.lead_id, []))

    def bloqueado(self, toque: int) -> bool:
        # Mesma regra de app/bloqueios.py (bloqueio_ativo).
        for tipo, passo in self.f.bloqueios.get(_limpo(self.lead_id), ()):
            if tipo == "todos" or passo is None or int(passo) == int(toque):
                return True
        return False

    def com_vendedor(self) -> bool:
        return self.lead_id in self.f.com_vendedor

    def vendedor_por_ultimo(self) -> bool:
        return self.chave in self.f.vendedor_por_ultimo

    def visita(self):
        return self.f.visitas.get(self.lead_id)

    def marco_carencia(self):
        return self.f.marco_carencia.get(self.lead_id)

    def ultima_cliente(self):
        return self.f.ultima_cliente.get(self.chave)

    def ultima_atividade(self):
        return self.f.ultima_atividade.get(self.chave)

    def ultima_cutucada(self):
        return self.f.ultima_cutucada.get(self.chave)

    def enviados_no_mes(self) -> int:
        return self.f.enviados_no_mes

    def janela_aberta(self) -> bool:
        # Mesma regra de app/janela.py (janela_aberta).
        if self.canal in CANAIS_SEM_JANELA:
            return True
        if self.canal not in CANAIS_COM_JANELA:
            return False
        ultima = self.ultima_cliente()
        return ultima is not None and self.f.agora < ultima + DURACAO_JANELA - MARGEM_SEGURANCA


# ------------------------------------------------------------ decisão (a regra única)

def _decidir(loja, loja_id: int, lead_id: str, canal: str, agora: datetime, fonte) -> Decisao:
    def nao(motivo, proximo_em=None, toque=None) -> Decisao:
        return Decisao(loja_id, lead_id, canal, False, motivo, toque, proximo_em)

    # --- loja
    if not loja.ativo:
        return nao("loja_inativa")
    if not modulo_ativo(loja, "remarketing"):
        return nao("modulo_desligado")
    limite = loja.get("remarketing.limite_mensal")
    if limite is None:
        return nao("limite_nao_definido")
    if canal not in CANAIS_COM_REMARKETING:
        return nao("canal_sem_envio")

    # --- lead
    if not fonte.pode_contatar(dia_local(loja, agora)):
        situacao = fonte.situacao()
        if situacao and situacao["situacao"] == "pediu_tempo" and situacao.get("retomar_em"):
            volta = _inicio_do_dia_utc(loja, date.fromisoformat(situacao["retomar_em"]))
            return nao("pediu_tempo", proxima_abertura(loja, volta))
        if situacao and situacao["situacao"] == "sem_interesse":
            return nao("sem_interesse")
        return nao("nao_contatar")
    if fonte.ja_comprou():
        return nao("ja_comprou")
    # RG3c: o ciclo é marcado pela última fala do cliente. Ele voltou a escrever = ciclo novo, do zero.
    ultima_cliente = fonte.ultima_cliente()
    ciclo = para_banco(ultima_cliente) if ultima_cliente else ""
    toques = fonte.toques(ciclo)
    if len(toques) >= _max_toques(loja):
        return nao("teto_atingido")
    toque = len(toques) + 1
    from app.experiencia import liberado_na_experiencia
    if fonte.em_experiencia() and not liberado_na_experiencia(loja, "remarketing", toque):   # M9 (OP5)
        return nao("experiencia", toque=toque)
    abre = _abertura(loja, toque)              # RG3b: o 1º toque tem faixa própria (9-20, todo dia)
    recentes = sorted(fonte.enviados_30d())
    freio = _max_toques_30d(loja)
    if len(recentes) >= freio:                 # RG3c: libera quando o mais antigo que conta sai da janela
        return nao("limite_30d", abre(recentes[len(recentes) - freio] + JANELA_DO_FREIO), toque)
    if fonte.bloqueado(toque):
        return nao("bloqueado_pela_loja", toque=toque)
    # M7 V3: com chamado aberto, a régua só vale se o VENDEDOR falou por último (e aí, sem carência:
    # a carência conta depois que o chamado fecha).
    vendedor_por_ultimo = fonte.com_vendedor() and fonte.vendedor_por_ultimo()
    if fonte.com_vendedor() and not vendedor_por_ultimo:
        return nao("com_vendedor", toque=toque)
    visita = fonte.visita()                    # M7 V3: visita com data e sem o "quer remarcar?" ainda
    if visita is not None:
        remarcar = _inicio_do_dia_utc(loja, hora_local(loja, visita["data"]).date() + timedelta(days=1)) \
            + timedelta(hours=HORA_REMARCAR)
        if agora < remarcar:
            return nao("visita_marcada", remarcar, toque)
        if agora <= remarcar + ATRASO_MAXIMO:
            if fonte.enviados_no_mes() >= int(limite):
                return nao("limite_mensal", abre(_inicio_do_proximo_mes(loja, agora)), toque)
            if not na_faixa_do_primeiro_toque(loja, agora):
                return nao("fora_do_horario", abre(agora), toque)
            return Decisao(loja_id, lead_id, canal, True, "visita_remarcar", toque, agora,
                           fonte.janela_aberta(), ciclo, visita["id"])
    dias = _dias_de_carencia(loja)
    marco = fonte.marco_carencia() if dias > 0 and not vendedor_por_ultimo else None
    fim_carencia = None
    if marco is not None:
        fim_carencia = marco + timedelta(days=dias)
        if agora < fim_carencia:
            return nao("carencia", abre(fim_carencia), toque)

    # --- tempo
    if ultima_cliente is None:
        return nao("sem_conversa", toque=toque)
    if toques:
        # RG3c: os toques são só os DESTE ciclo (todos depois da última fala do cliente); "respondeu"
        # não acontece mais: quem responde abre um ciclo novo.
        alvo = toques[-1] + timedelta(hours=_horas_ate_o_toque(loja, toque))
    else:
        # RG3b: conta da última fala da conversa ou da cutucada (a mais recente). Sem o mínimo de horas
        # desde a última fala do cliente (era 20 h no RG3): a cutucada e o 1º toque vêm em minutos/horas.
        base = max(filter(None, (fonte.ultima_atividade() or ultima_cliente, fonte.ultima_cutucada())))
        alvo = base + timedelta(hours=_horas_ate_o_toque(loja, 1))
    # RG1: retomada atrasada é cancelada. "A hora em que deveria sair" é a primeira hora de envio
    # permitida depois do intervalo E da carência (esperar a carência ou o fim de semana não é atraso).
    devido = abre(max(alvo, fim_carencia) if fim_carencia else alvo)
    if agora > devido + ATRASO_MAXIMO:
        return nao("atrasado", toque=toque)
    if agora < alvo:
        return nao("aguardando_intervalo", abre(alvo), toque)
    if fonte.enviados_no_mes() >= int(limite):
        return nao("limite_mensal", abre(_inicio_do_proximo_mes(loja, agora)), toque)
    dentro = na_faixa_do_primeiro_toque(loja, agora) if toque == 1 else no_horario_de_envio(loja, agora)
    if not dentro:
        return nao("fora_do_horario", abre(agora), toque)

    return Decisao(loja_id, lead_id, canal, True, "elegivel", toque, agora, fonte.janela_aberta(), ciclo)


def avaliar(loja_id, lead_id, canal: str, agora: datetime) -> Decisao:
    """UM cliente, direto do banco. É a reconferência do robô antes de enviar."""
    loja_id = exigir_loja(loja_id)
    lead_id = str(lead_id)
    agora = _utc(agora)
    loja = carregar_loja(loja_id)
    return _decidir(loja, loja_id, lead_id, canal, agora,
                    _FonteBanco(loja_id, lead_id, canal, agora))


def decidir(foto: Fotografia, lead_id, canal: str) -> Decisao:
    """Um cliente, com os dados da fotografia da loja (sem ir ao banco)."""
    lead_id = str(lead_id)
    return _decidir(foto.loja, foto.loja_id, lead_id, canal, foto.agora,
                    _FonteFoto(foto, lead_id, canal))


def candidatos(loja_id, agora: datetime) -> list[Decisao]:
    """Todos os leads que já falaram com a loja, com a decisão de cada um.
    Mais antigo primeiro: quem espera há mais tempo vem antes. S6: lê a
    loja de uma vez (fotografia), sem consulta por cliente."""
    foto = fotografia(loja_id, agora)
    return [decidir(foto, lead_id, canal) for lead_id, canal in foto.conversas]


def elegiveis(loja_id, agora: datetime) -> list[Decisao]:
    """Só quem pode receber agora, cortado nas vagas que sobram no mês."""
    loja_id = exigir_loja(loja_id)
    prontos = [d for d in candidatos(loja_id, agora) if d.elegivel]
    return prontos[:vagas_no_mes(loja_id, agora)]
