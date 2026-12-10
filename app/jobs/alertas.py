"""
Tarefas do relógio (Etapa 1, Bloco 7B - item 1.10).

Handoff: aviso ao vendedor na hora; re-aviso depois de handoff.reaviso_min;
gestor depois de handoff.gestor_min (tempos da Configuração da loja).
Os lembretes só contam minutos DENTRO do horário de atendimento humano.

Gasto: alerta ao operador em 80% e em 100% do teto diário, uma vez por dia
(o dia vira à meia-noite no fuso da loja). Não bloqueia o agente.

Toda função recebe 'agora' (UTC) para os testes adiantarem o relógio.
"""
from __future__ import annotations

from datetime import datetime

from app import avisos, custos, links_vendedor, relogio
from app.lojas import Loja, carregar_loja
from app.lojas_admin import listar_lojas
from app.usuarios import contatos_para_aviso, listar_usuarios
from banco import conectar

COLUNA = {"aviso": "avisado_em", "reaviso": "reavisado_em", "gestor": "gestor_avisado_em"}
FAIXAS_GASTO = ((1.0, "teto_ia_loja"), (0.8, "gasto_80"))   # a maior primeiro (SE6: 100% = o aviso do turno)
LIMITE_RESUMO = 600


# ---------------------------------------------------------------- apoio
def _ids_lojas_ativas() -> list[int]:
    return [l["id"] for l in listar_lojas() if l["ativo"]]


def _chats(loja_id: int, papel: str) -> list[str]:
    return [u["contato_telegram"] for u in contatos_para_aviso(loja_id, papel)]


def _abertos(loja_id: int) -> list[dict]:
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT id, lead_id, motivo, resumo, criado_em, avisado_em, reavisado_em, "
            "gestor_avisado_em FROM handoffs "
            "WHERE loja_id = ? AND estado = 'aguardando_humano' ORDER BY id",
            (loja_id,),
        ).fetchall()
    finally:
        conexao.close()
    return [dict(l) for l in linhas]


def _ainda_esperando(handoff_id: int) -> bool:
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT estado FROM handoffs WHERE id = ?", (handoff_id,)).fetchone()
    finally:
        conexao.close()
    return bool(linha) and linha["estado"] == "aguardando_humano"


def _dados_do_lead(loja_id: int, lead_id: str) -> dict:
    conexao = conectar()
    try:
        lead = conexao.execute(
            "SELECT nome FROM leads WHERE loja_id = ? AND lead_id = ?", (loja_id, lead_id)
        ).fetchone()
        canal = conexao.execute(
            "SELECT canal FROM mensagens WHERE loja_id = ? AND lead_id = ? "
            "AND COALESCE(canal, '') != '' ORDER BY id DESC LIMIT 1",
            (loja_id, lead_id),
        ).fetchone()
    finally:
        conexao.close()
    return {"nome": lead["nome"] if lead and lead["nome"] else None,
            "canal": canal["canal"] if canal else None}


def _marcar(handoff_id: int, etapa: str, agora: datetime) -> None:
    coluna = COLUNA[etapa]                      # vem do dicionário fixo, não do usuário
    conexao = conectar()
    try:
        conexao.execute(f"UPDATE handoffs SET {coluna} = ? WHERE id = ? AND {coluna} IS NULL",
                        (relogio.para_banco(agora), handoff_id))
        conexao.commit()
    finally:
        conexao.close()


def _brl(valor: float) -> str:
    texto = f"{float(valor or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"


# ---------------------------------------------------------------- handoff
def _texto_handoff(loja: Loja, h: dict, dados: dict, etapa: str, minutos: int,
                   no_horario: bool, link: str | None = None) -> str:
    cabecalho = {
        "aviso": f"🔔 {loja.nome}: cliente esperando um vendedor.",
        "reaviso": f"⏰ {loja.nome}: cliente esperando há {minutos} min e ninguém assumiu ainda.",
        "gestor": f"🚨 {loja.nome}: cliente esperando há {minutos} min sem ninguém assumir.",
    }[etapa]
    cliente = dados["nome"] or h["lead_id"]
    if dados["canal"]:
        cliente += f" (via {dados['canal']})"
    linhas = [cabecalho, "", f"Cliente: {cliente}", f"Motivo: {h['motivo'] or '-'}"]
    resumo = (h["resumo"] or "").strip()
    if resumo:
        linhas.append(f"Resumo: {resumo[:LIMITE_RESUMO]}")
    if link:                                    # C3b: link do vendedor (uso unico)
        linhas += ["", f"Abrir a conversa: {link}",
                   f"O link é só seu e vale uma vez, por {HORAS_DO_LINK} h."]
    else:
        linhas += ["", "Para atender: painel da loja > Fila de handoff > Assumir."]
    if etapa == "aviso" and not no_horario:
        linhas.append("Fora do horário de atendimento. O lembrete vem quando a loja abrir.")
    return "\n".join(linhas)


# ---------------------------------------------------------------- C3b: link no aviso
# Cada pessoa recebe o PROPRIO link (uso unico, app/links_vendedor.py).
# Na tabela avisos o link vira MARCA_LINK: o token nunca fica no banco.
# Quem ja recebeu nao ganha link de novo; o reaviso traz um novo (so o mais novo vale).
# Sem API_PUBLICA_URL no .env, o aviso fica como antes (texto igual para todos).
MARCA_LINK = "[link]"
HORAS_DO_LINK = int(links_vendedor.VALIDADE.total_seconds() // 3600)


def _ids_por_chat(loja_id: int) -> dict:
    return {u["contato_telegram"]: u["id"] for u in listar_usuarios(loja_id)
            if u["contato_telegram"]}


def _avisar_handoff(loja: Loja, h: dict, dados: dict, etapa: str, destinos, minutos: int,
                    no_horario: bool) -> dict:
    tipo, referencia = f"handoff_{etapa}", f"handoff:{h['id']}"
    sem_link = _texto_handoff(loja, h, dados, etapa, minutos, no_horario)
    chats = list(dict.fromkeys(str(d).strip() for d in (destinos or []) if str(d or "").strip()))
    if not chats or not links_vendedor.links_ligados():
        return avisos.avisar_uma_vez(loja.id, tipo, referencia, destinos, sem_link)
    ids = _ids_por_chat(loja.id)
    total = {"enviados": 0, "falhas": 0, "pulados": 0, "concluido": True}
    for chat in chats:
        texto, guardado = sem_link, None
        if chat in ids and not avisos.ja_resolvido(tipo, referencia, chat):
            try:
                # Relogio real: o link vale 12 h a partir de agora, nao do ciclo.
                link = links_vendedor.gerar_link(loja.id, ids[chat], h["lead_id"])
            except links_vendedor.SemAcesso:
                link = None
            if link:
                texto = _texto_handoff(loja, h, dados, etapa, minutos, no_horario, link)
                guardado = texto.replace(link, MARCA_LINK)
        r = avisos.avisar_uma_vez(loja.id, tipo, referencia, [chat], texto, texto_guardado=guardado)
        for chave in ("enviados", "falhas", "pulados"):
            total[chave] += r[chave]
        total["concluido"] = total["concluido"] and r["concluido"]
    return total


def _handoffs_da_loja(loja: Loja, agora: datetime) -> int:
    abertos = _abertos(loja.id)
    if not abertos:
        return 0
    vendedores = _chats(loja.id, "vendedor")
    gestores = _chats(loja.id, "gestor")
    equipe = vendedores or gestores             # sem vendedor, o gestor recebe
    no_horario = relogio.no_horario(loja, agora)
    reaviso_min = loja.get("handoff.reaviso_min", 5)
    gestor_min = loja.get("handoff.gestor_min", 10)

    enviados = 0
    for h in abertos:
        etapas = []
        if not h["avisado_em"]:
            etapas.append(("aviso", equipe, 0))
        if no_horario and h["criado_em"]:
            minutos = relogio.minutos_no_expediente(loja, relogio.do_banco(h["criado_em"]), agora)
            if not h["reavisado_em"] and minutos >= reaviso_min:
                etapas.append(("reaviso", equipe, minutos))
            if not h["gestor_avisado_em"] and minutos >= gestor_min:
                etapas.append(("gestor", gestores, minutos))
        if not etapas:
            continue

        dados = _dados_do_lead(loja.id, h["lead_id"])
        for etapa, destinos, minutos in etapas:
            if not _ainda_esperando(h["id"]):   # alguém assumiu no meio do ciclo
                break
            r = _avisar_handoff(loja, h, dados, etapa, destinos, minutos, no_horario)
            enviados += r["enviados"]
            if r["concluido"]:
                _marcar(h["id"], etapa, agora)
    return enviados


def verificar_handoffs(agora: datetime | None = None) -> int:
    agora = agora or relogio.agora_utc()
    total = 0
    for loja_id in _ids_lojas_ativas():
        try:
            total += _handoffs_da_loja(carregar_loja(loja_id), agora)
        except Exception as erro:               # uma loja com problema não trava as outras
            print(f"[Avisos] Erro nos handoffs da loja {loja_id}: {erro!r}")
    return total


# ---------------------------------------------------------------- gasto
def _texto_gasto(loja: Loja, dia, gasto: float, teto: float, faixa: float) -> str:
    """SE6: o teto é em US$ (só IA) e PARA o assistente. 80% = aviso; 100% = o mesmo aviso do turno."""
    pct = int(round(gasto / teto * 100))
    if faixa >= 1.0:
        return (f"⛔ {loja.nome}: chegou no teto diário de IA (US$ {teto:.2f}). O assistente parou de responder "
                "nesta loja até a virada do dia; as mensagens automáticas também pausaram. A equipe recebe os "
                "chamados.")
    return (f"💰 {loja.nome}: chegou a 80% do teto diário de IA.\n\nGasto de hoje ({dia:%d/%m}): US$ {gasto:.2f} de "
            f"US$ {teto:.2f} ({pct}%).\nAo chegar em 100%, o assistente para de responder nesta loja até a virada do "
            "dia. Ajuste em Configuração > Avançado, se precisar.")


def _gasto_da_loja(loja: Loja, agora: datetime, chat: str) -> int:
    from app import limites_ia
    teto = limites_ia.teto_da_loja(loja)
    dia = relogio.dia_local(loja, agora)
    gasto = limites_ia.gasto_ia_usd_da_loja(loja, agora)
    for faixa, tipo in FAIXAS_GASTO:
        if gasto >= teto * faixa:
            # 100%: mesmo tipo e referência do aviso do turno (app/limites_ia): sai uma vez só no dia.
            referencia = f"loja:{loja.id}:{dia.isoformat()}" if faixa < 1.0 else f"loja:{loja.id}:{dia:%Y%m%d}"
            r = avisos.avisar_uma_vez(loja.id, tipo, referencia, [chat] if chat else [],
                                      _texto_gasto(loja, dia, gasto, teto, faixa))
            return r["enviados"]
    return 0


def verificar_gastos(agora: datetime | None = None) -> int:
    agora = agora or relogio.agora_utc()
    chat = avisos.chat_do_operador()
    total = 0
    for loja_id in _ids_lojas_ativas():
        try:
            total += _gasto_da_loja(carregar_loja(loja_id), agora, chat)
        except Exception as erro:
            print(f"[Avisos] Erro no gasto da loja {loja_id}: {erro!r}")
    return total


# ---------------------------------------------------------------- chamado esquecido (M7, V1)
# Decisão do Samuel e do analista (01/12/2026): chamado aguardando ou assumido sem NENHUMA mensagem
# (cliente, vendedor ou Léo) há handoff.fechar_parado_h (padrão 48) horas fecha sozinho com motivo
# próprio ('parado'), o gestor é avisado e o cliente volta ao ciclo das retomadas. Conta o tempo
# corrido (não o expediente): o chamado parado no fim de semana também é esquecido.
MOTIVO_PARADO = "parado"
PARADO_PADRAO_H = 48


def _horas_parado(loja: Loja) -> int:
    valor = loja.get("handoff.fechar_parado_h")
    return PARADO_PADRAO_H if valor is None else int(valor)


def _abertos_com_atividade(loja_id: int) -> list[dict]:
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT h.id, h.lead_id, h.estado, h.motivo, h.vendedor, h.criado_em, h.assumido_em, "
            "(SELECT MAX(m.criado_em) FROM mensagens m WHERE m.loja_id = h.loja_id AND m.lead_id = h.lead_id) "
            "AS ultima_mensagem FROM handoffs h "
            "WHERE h.loja_id = ? AND h.estado IN ('aguardando_humano', 'humano_assumiu') ORDER BY h.id",
            (loja_id,)).fetchall()
    finally:
        conexao.close()
    return [dict(l) for l in linhas]


def _texto_parado(loja: Loja, h: dict, dados: dict, horas: int) -> str:
    cliente = dados["nome"] or h["lead_id"]
    if dados["canal"]:
        cliente += f" (via {dados['canal']})"
    quem = f"com {h['vendedor']}" if h["estado"] == "humano_assumiu" and h["vendedor"] else "esperando um vendedor"
    return (f"📭 {loja.nome}: chamado fechado por falta de resposta da equipe.\n\n"
            f"Cliente: {cliente}\nMotivo: {h['motivo'] or '-'}\n"
            f"O chamado estava {quem} e ficou {horas} h sem nenhuma mensagem. "
            "O assistente volta a cuidar das retomadas deste cliente.")


def _fechar_parados_da_loja(loja: Loja, agora: datetime) -> int:
    horas = _horas_parado(loja)
    fechados = 0
    for h in _abertos_com_atividade(loja.id):
        marcas = [relogio.do_banco(v) for v in (h["criado_em"], h["assumido_em"], h["ultima_mensagem"]) if v]
        if not marcas or (agora - max(marcas)).total_seconds() < horas * 3600:
            continue
        conexao = conectar()
        try:
            cursor = conexao.execute(
                "UPDATE handoffs SET estado = 'encerrado', encerrado_em = ?, encerrado_motivo = ? "
                "WHERE id = ? AND estado = ?",
                (relogio.para_banco(agora), MOTIVO_PARADO, h["id"], h["estado"]))
            conexao.commit()
        finally:
            conexao.close()
        if not cursor.rowcount:              # alguém mexeu no meio: não fecha
            continue
        fechados += 1
        dados = _dados_do_lead(loja.id, h["lead_id"])
        avisos.avisar_uma_vez(loja.id, "handoff_parado", f"handoff:{h['id']}", _chats(loja.id, "gestor"),
                              _texto_parado(loja, h, dados, horas))
    return fechados


def fechar_parados(agora: datetime | None = None) -> int:
    agora = agora or relogio.agora_utc()
    total = 0
    for loja_id in _ids_lojas_ativas():
        try:
            total += _fechar_parados_da_loja(carregar_loja(loja_id), agora)
        except Exception as erro:               # uma loja com problema não trava as outras
            print(f"[Avisos] Erro nos chamados parados da loja {loja_id}: {erro!r}")
    return total


# ---------------------------------------------------------------- ciclo
def rodar_ciclo(agora: datetime | None = None, *, vivo=None) -> dict:
    """OC1: 'vivo' (do relógio) renova a trava ENTRE os trabalhos e dentro do vendedor sumido, que chama
    a IA (uma volta lenta não deixa mais a trava vencer no meio)."""
    from app.jobs.batimento import avisar_que_esta_vivo
    from app import vendedor_sumido                               # M7 (V3): vendedor sumido
    agora = agora or relogio.agora_utc()
    saida = {"handoffs": verificar_handoffs(agora)}
    avisar_que_esta_vivo(vivo)
    saida["gastos"] = verificar_gastos(agora)
    avisar_que_esta_vivo(vivo)
    saida["parados"] = fechar_parados(agora)
    avisar_que_esta_vivo(vivo)
    saida["sumidos"] = vendedor_sumido.cuidar_dos_sumidos(agora, vivo=vivo)
    avisar_que_esta_vivo(vivo)
    from app import experiencia                                    # M9 (OP5): avisos da experiência ao operador
    try:
        saida["experiencia"] = experiencia.verificar_alertas(agora)
    except Exception as erro:                                      # o aviso nunca trava o resto do relógio
        print(f"[Alertas] Erro nos avisos da experiência: {type(erro).__name__}")
        saida["experiencia"] = 0
    return saida
