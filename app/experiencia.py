"""
Período de experiência da loja (Maratona 9, OP5; decisão D7 do Samuel).

A loja atende clientes REAIS (no ar, sem modo sombra) por um período (14 dias por padrão). Durante ele:
- ligados: a cutucada e o 1º toque; desligados: 2º e 3º toques, reativação e pós-venda. Cada um é uma chave da
  configuração da loja (experiencia.*), que só o operador altera;
- avisos ao operador 3 dias antes, 1 dia antes e no último dia, e quando vence (relógio: verificar_alertas);
- depois do último dia, a experiência fica "vencida" até o operador escolher: converter (a loja segue como
  cliente, sem as restrições), prorrogar N dias ou encerrar. Encerrar pausa os envios na hora e desliga o
  atendimento a partir de uma hora escolhida, sem cortar as conversas respondidas nas últimas 2 horas;
- toda escolha do operador vai para o Registro (app/registro), na mesma transação.

O dia vale no fuso da loja (app/relogio). Dia 1 = o dia em que começou; o último dia é o dia N.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.chaves import exigir_loja
from app.lojas import carregar_loja
from app.relogio import agora_utc, dia_local, do_banco, para_banco
from banco import conectar

EM_ANDAMENTO, CONVERTIDA, ENCERRADA = "em_andamento", "convertida", "encerrada"
VENCIDA = "vencida"                        # não é gravada: em andamento depois do último dia
MARCOS_DO_AVISO = (3, 1, 0)                # dias que faltam: 3 antes, 1 antes e o último dia
HORAS_DE_CONVERSA_VIVA = 2
MAX_PRORROGAR = 90
ROTULOS = {EM_ANDAMENTO: "Experiência", VENCIDA: "Experiência vencida", CONVERTIDA: "Cliente (convertida)",
           ENCERRADA: "Experiência encerrada"}
ACOES = {"experiencia_iniciar": "Começou a experiência", "experiencia_prorrogar": "Prorrogou a experiência",
         "experiencia_converter": "Converteu a experiência em cliente",
         "experiencia_encerrar": "Encerrou a experiência"}
CHAVE_DO_ENVIO = {"cutucada": "experiencia.cutucada", "reativacao": "experiencia.reativacao",
                  "pos_venda": "experiencia.pos_venda"}


class ExperienciaInvalida(ValueError):
    """Ação recusada (a mensagem já é o texto para a tela)."""


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _linha(loja_id: int, conexao=None) -> dict | None:
    dono = conexao is None
    conexao = conexao or conectar()
    try:
        l = conexao.execute("SELECT inicio, dias, situacao, encerrar_em, atualizado_em, atualizado_por "
                            "FROM experiencias WHERE loja_id = ?", (loja_id,)).fetchone()
        return dict(l) if l else None
    finally:
        if dono:
            conexao.close()


def _exigir_operador(loja_id: int):
    from app.registro import conferir_ator
    ator = conferir_ator(loja_id)
    if ator.papel != "operador":
        raise ExperienciaInvalida("Só o operador mexe no período de experiência.")
    return ator


# ------------------------------------------------------------ leitura

def situacao(loja_id, agora: datetime | None = None) -> dict | None:
    """None = a loja nunca começou uma experiência. Senão: o estado, o dia, quanto falta e o aviso do dia."""
    loja_id = exigir_loja(loja_id)
    linha = _linha(loja_id)
    if linha is None:
        return None
    loja = carregar_loja(loja_id)
    agora = _utc(agora or agora_utc())
    hoje = dia_local(loja, agora)
    inicio = date.fromisoformat(linha["inicio"])
    dias = int(linha["dias"])
    ultimo = inicio + timedelta(days=dias - 1)
    dia = (hoje - inicio).days + 1
    faltam = (ultimo - hoje).days
    estado = linha["situacao"]
    if estado == EM_ANDAMENTO and hoje > ultimo:
        estado = VENCIDA
    encerrar_em = do_banco(linha["encerrar_em"]) if linha["encerrar_em"] else None
    if estado == EM_ANDAMENTO:
        aviso = ("Último dia da experiência hoje." if faltam == 0 else
                 "Falta 1 dia para acabar a experiência." if faltam == 1 else
                 f"Faltam {faltam} dias para acabar a experiência." if faltam in MARCOS_DO_AVISO else "")
        texto = f"Experiência: dia {max(dia, 1)} de {dias}"
    elif estado == VENCIDA:
        aviso = (f"A experiência venceu em {ultimo.strftime('%d/%m')}. Escolha: converter em cliente, prorrogar "
                 "ou encerrar.")
        texto = f"Experiência vencida há {(hoje - ultimo).days} dia(s)"
    elif estado == CONVERTIDA:
        aviso, texto = "", "Convertida em cliente"
    else:
        aviso = ""
        texto = "Experiência encerrada"
    return {"estado": estado, "rotulo": ROTULOS[estado], "texto": texto, "aviso": aviso,
            "inicio": inicio, "ultimo_dia": ultimo, "dias": dias, "dia": dia, "faltam": faltam,
            "em_experiencia": estado in (EM_ANDAMENTO, VENCIDA), "encerrar_em": encerrar_em,
            "atendimento_desligado": bool(encerrar_em and estado == ENCERRADA and agora >= encerrar_em)}


def em_experiencia(loja_id, agora: datetime | None = None) -> bool:
    linha = _linha(exigir_loja(loja_id))
    return bool(linha and linha["situacao"] == EM_ANDAMENTO)


def envio_liberado(loja, tipo: str, toque: int | None = None) -> bool:
    """Durante a experiência (em andamento ou vencida), só sai o que a chave da loja deixa. Fora dela: tudo como
    antes (a regra de cada envio continua valendo)."""
    return not em_experiencia(loja.id) or liberado_na_experiencia(loja, tipo, toque)


def liberado_na_experiencia(loja, tipo: str, toque: int | None = None) -> bool:
    """A chave da loja para este envio (vale só quando a loja está em experiência)."""
    if tipo == "remarketing":
        chave = "experiencia.primeiro_toque" if (toque or 1) <= 1 else "experiencia.demais_toques"
    else:
        chave = CHAVE_DO_ENVIO[tipo]
    return bool(loja.get(chave))


def atendimento_aberto(loja_id, lead_id, agora: datetime | None = None) -> bool:
    """Depois da hora escolhida no "encerrar", o assistente para de responder. Conversa que recebeu resposta do
    assistente ou da equipe nas últimas 2 horas continua até acabar (não é cortada no meio)."""
    loja_id = exigir_loja(loja_id)
    linha = _linha(loja_id)
    if not linha or linha["situacao"] != ENCERRADA or not linha["encerrar_em"]:
        return True
    agora = _utc(agora or agora_utc())
    if agora < do_banco(linha["encerrar_em"]):
        return True
    conexao = conectar()
    try:
        viva = conexao.execute(
            "SELECT 1 FROM mensagens WHERE loja_id = ? AND lead_id = ? AND direcao IN ('leo', 'vendedor') "
            "AND criado_em >= ? LIMIT 1",
            (loja_id, str(lead_id), para_banco(agora - timedelta(hours=HORAS_DE_CONVERSA_VIVA)))).fetchone()
    finally:
        conexao.close()
    return viva is not None


# ------------------------------------------------------------ escolhas do operador (todas no Registro)

def _gravar(loja_id: int, acao: str, antes: dict | None, depois: dict, sql: str, args: tuple, agora: datetime):
    from app.registro import registrar
    conexao = conectar()
    try:
        conexao.execute(sql, args)
        registrar(acao, loja_id, antes, depois, conexao=conexao, alvo="experiencia", agora=agora)
        conexao.commit()
    finally:
        conexao.close()


def iniciar(loja_id, *, dias: int | None = None, agora: datetime | None = None) -> dict:
    """Começa hoje (dia da loja). A loja precisa estar no ar e fora do modo sombra (D7: clientes reais)."""
    from app.estado_loja import esta_no_ar
    loja_id = exigir_loja(loja_id)
    ator = _exigir_operador(loja_id)
    loja = carregar_loja(loja_id)
    agora = _utc(agora or agora_utc())
    if not esta_no_ar(loja_id):
        raise ExperienciaInvalida("Coloque a loja no ar antes: a experiência é com clientes reais.")
    if loja.get("modo_sombra"):
        raise ExperienciaInvalida("Desligue o modo sombra antes: na experiência o assistente responde de verdade.")
    antes = _linha(loja_id)
    if antes and antes["situacao"] == EM_ANDAMENTO:
        raise ExperienciaInvalida("Esta loja já está em experiência.")
    if antes and antes["situacao"] in (CONVERTIDA, ENCERRADA):     # M10 OB5 (09/12/2026): uma experiência por loja
        como = "virou cliente" if antes["situacao"] == CONVERTIDA else "foi encerrada"
        raise ExperienciaInvalida(f"Esta loja já teve o período de experiência (ele {como}). "
                                  "Não dá para começar outro.")
    dias = int(dias or loja.get("experiencia.dias_padrao") or 14)
    if not 1 <= dias <= MAX_PRORROGAR:
        raise ExperienciaInvalida(f"Use de 1 a {MAX_PRORROGAR} dias.")
    inicio = dia_local(loja, agora).isoformat()
    momento = para_banco(agora)
    _gravar(loja_id, "experiencia_iniciar", antes, {"inicio": inicio, "dias": dias, "situacao": EM_ANDAMENTO},
            "INSERT INTO experiencias (loja_id, inicio, dias, situacao, encerrar_em, atualizado_em, atualizado_por) "
            "VALUES (?, ?, ?, 'em_andamento', NULL, ?, ?) ON CONFLICT (loja_id) DO UPDATE SET inicio = EXCLUDED.inicio, "
            "dias = EXCLUDED.dias, situacao = EXCLUDED.situacao, encerrar_em = NULL, "
            "atualizado_em = EXCLUDED.atualizado_em, atualizado_por = EXCLUDED.atualizado_por",
            (loja_id, inicio, dias, momento, ator.pessoa), agora)
    return situacao(loja_id, agora)


def _em_andamento(loja_id: int) -> dict:
    linha = _linha(loja_id)
    if not linha or linha["situacao"] != EM_ANDAMENTO:
        raise ExperienciaInvalida("Esta loja não está em experiência.")
    return linha


def prorrogar(loja_id, dias_a_mais: int, *, agora: datetime | None = None) -> dict:
    loja_id = exigir_loja(loja_id)
    ator = _exigir_operador(loja_id)
    agora = _utc(agora or agora_utc())
    antes = _em_andamento(loja_id)
    try:
        n = int(dias_a_mais)
    except (TypeError, ValueError):
        n = 0
    if not 1 <= n <= MAX_PRORROGAR:
        raise ExperienciaInvalida(f"Prorrogue de 1 a {MAX_PRORROGAR} dias.")
    # Soma N dias ao último dia; se já venceu, conta de hoje (o dia de hoje é o 1º dos N a mais), para a loja
    # não "perder" os dias em que ficou vencida esperando a escolha.
    loja = carregar_loja(loja_id)
    hoje = dia_local(loja, agora)
    inicio = date.fromisoformat(antes["inicio"])
    fim_atual = inicio + timedelta(days=int(antes["dias"]) - 1)
    novo_fim = max(fim_atual, hoje - timedelta(days=1)) + timedelta(days=n)
    dias = (novo_fim - inicio).days + 1
    _gravar(loja_id, "experiencia_prorrogar", {"dias": antes["dias"]}, {"dias": dias, "mais": n},
            "UPDATE experiencias SET dias = ?, atualizado_em = ?, atualizado_por = ? WHERE loja_id = ?",
            (dias, para_banco(agora), ator.pessoa, loja_id), agora)
    return situacao(loja_id, agora)


def converter(loja_id, *, agora: datetime | None = None) -> dict:
    """A loja vira cliente: segue no ar, sem as restrições da experiência."""
    loja_id = exigir_loja(loja_id)
    ator = _exigir_operador(loja_id)
    agora = _utc(agora or agora_utc())
    _em_andamento(loja_id)
    _gravar(loja_id, "experiencia_converter", {"situacao": EM_ANDAMENTO}, {"situacao": CONVERTIDA},
            "UPDATE experiencias SET situacao = 'convertida', atualizado_em = ?, atualizado_por = ? WHERE loja_id = ?",
            (para_banco(agora), ator.pessoa, loja_id), agora)
    return situacao(loja_id, agora)


def encerrar(loja_id, desligar_em: datetime, *, agora: datetime | None = None) -> dict:
    """Pausa os envios automáticos agora e desliga o atendimento a partir de desligar_em (as conversas respondidas
    nas últimas 2 horas seguem até acabar)."""
    from app import pausa
    loja_id = exigir_loja(loja_id)
    ator = _exigir_operador(loja_id)
    agora = _utc(agora or agora_utc())
    _em_andamento(loja_id)
    desligar_em = _utc(desligar_em)
    if desligar_em < agora - timedelta(minutes=1):
        raise ExperienciaInvalida("Escolha uma hora de agora em diante.")
    if desligar_em > agora + timedelta(days=MAX_PRORROGAR):
        raise ExperienciaInvalida("Escolha uma hora mais próxima.")
    _gravar(loja_id, "experiencia_encerrar", {"situacao": EM_ANDAMENTO},
            {"situacao": ENCERRADA, "desligar_em": para_banco(desligar_em)},
            "UPDATE experiencias SET situacao = 'encerrada', encerrar_em = ?, atualizado_em = ?, atualizado_por = ? "
            "WHERE loja_id = ?", (para_banco(desligar_em), para_banco(agora), ator.pessoa, loja_id), agora)
    if not pausa.pausado(loja_id):
        pausa.pausar(loja_id, usuario=ator.pessoa, papel="operador", motivo="Experiência encerrada", agora=agora)
    return situacao(loja_id, agora)


# ------------------------------------------------------------ avisos ao operador (relógio)

def _texto_do_aviso(nome: str, s: dict) -> str:
    if s["estado"] == VENCIDA:
        return (f"Experiência vencida: {nome}. Venceu em {s['ultimo_dia'].strftime('%d/%m')}. "
                "Escolha no painel do operador: converter em cliente, prorrogar ou encerrar.")
    return f"Experiência de {nome}: {s['aviso']} Termina em {s['ultimo_dia'].strftime('%d/%m')}."


def verificar_alertas(agora: datetime | None = None) -> int:
    """Uma vez por marco (3 dias antes, 1 dia antes, último dia, vencida), pelo Telegram do operador. O mesmo
    aviso não sai duas vezes (app/avisos.avisar_uma_vez). Devolve quantos avisos saíram."""
    from app import avisos
    agora = _utc(agora or agora_utc())
    conexao = conectar()
    try:
        linhas = conexao.execute("SELECT loja_id FROM experiencias WHERE situacao = 'em_andamento'").fetchall()
    finally:
        conexao.close()
    enviados = 0
    for l in linhas:
        try:
            s = situacao(l["loja_id"], agora)
            if s is None:
                continue
            marco = "vencida" if s["estado"] == VENCIDA else (str(s["faltam"]) if s["faltam"] in MARCOS_DO_AVISO
                                                               else None)
            if marco is None:
                continue
            loja = carregar_loja(l["loja_id"])
            r = avisos.avisar_uma_vez(l["loja_id"], "experiencia",
                                      f"{l['loja_id']}:{s['inicio'].isoformat()}:{s['dias']}:{marco}",
                                      [avisos.chat_do_operador()], _texto_do_aviso(loja.nome, s))
            enviados += int(r.get("enviados") or 0)
        except Exception as erro:          # uma loja com problema não trava as outras
            print(f"[Experiência] Erro no aviso da loja {l['loja_id']}: {type(erro).__name__}")
    return enviados


def para_o_painel(agora: datetime | None = None) -> dict[int, dict]:
    """Contador e aviso de cada loja que tem experiência (para a visão geral do operador). Uma consulta só."""
    agora = _utc(agora or agora_utc())
    conexao = conectar()
    try:
        ids = [int(l["loja_id"]) for l in conexao.execute("SELECT loja_id FROM experiencias").fetchall()]
    finally:
        conexao.close()
    saida = {}
    for loja_id in ids:
        s = situacao(loja_id, agora)
        if s is None:
            continue
        nivel = ("vermelho" if s["estado"] == VENCIDA else
                 "amarelo" if s["estado"] == EM_ANDAMENTO and s["faltam"] in MARCOS_DO_AVISO else None)
        saida[loja_id] = {"estado": s["estado"], "rotulo": s["rotulo"], "texto": s["texto"], "aviso": s["aviso"],
                          "dia": s["dia"], "dias": s["dias"], "faltam": s["faltam"],
                          "nivel_do_aviso": nivel}
    return saida


def hora_da_loja_para_utc(loja_id, dia: str, hora: str) -> datetime:
    """A tela manda o dia e a hora como a loja vê (AAAA-MM-DD, HH:MM); a conversa de fuso fica aqui."""
    from app.relogio import fuso
    loja = carregar_loja(exigir_loja(loja_id))
    try:
        local = datetime.fromisoformat(f"{str(dia).strip()}T{str(hora).strip()}")
    except ValueError:
        raise ExperienciaInvalida("Escolha o dia e a hora.") from None
    return local.replace(tzinfo=fuso(loja)).astimezone(timezone.utc)
