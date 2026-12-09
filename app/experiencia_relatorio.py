"""
Relatório do período de experiência (Maratona 9, OP5; decisão D8 do Samuel).

Só números REAIS do banco, cada um com a sua fonte. O que não dá para medir com o que o sistema grava aparece como
"não medido" (nunca um número inventado). Período: do 1º dia da experiência até o último dia (ou até agora, se
ainda não acabou), no fuso da loja. Só leitura; nenhuma regra nova.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, time, timedelta, timezone

from app import experiencia
from app.chaves import exigir_loja
from app.custos_precos import dinheiro
from app.estoque_conhecimento import estoque_da_loja
from app.lojas import carregar_loja
from app.relogio import agora_utc, do_banco, fuso, no_horario, para_banco
from banco import conectar

NAO_MEDIDO = "não medido"
JANELA_DA_VOLTA = timedelta(hours=48)      # M10 OB4: "voltou" = escreveu em até 48 h depois do envio (era 7 dias)
RESPOSTA_ATE = timedelta(hours=1)          # resposta do assistente que conta no tempo médio
LIMITE_DE_MENSAGENS = 50000                # teto de leitura (uma loja em 14 dias fica muito abaixo)
MAIS_PROCURADOS = 5



def _plural(n: int, palavra: str) -> str:
    """M10 OB4: "1 segundo", "2 segundos" (antes saía "1 segundos")."""
    return f"{n} {palavra}" if n == 1 else f"{n} {palavra}s"

def _ler(sql: str, args: tuple) -> list[dict]:
    conexao = conectar(somente_leitura=True)
    try:
        return [dict(l) for l in conexao.execute(sql, args).fetchall()]
    finally:
        conexao.close()


def _item(rotulo: str, valor, texto: str, fonte: str) -> dict:
    return {"rotulo": rotulo, "valor": valor, "texto": texto if valor is not None else NAO_MEDIDO,
            "medido": valor is not None, "fonte": fonte}


def _periodo(loja, s: dict, agora: datetime) -> tuple[datetime, datetime]:
    inicio = datetime.combine(s["inicio"], time(0), tzinfo=fuso(loja)).astimezone(timezone.utc)
    fim_do_ultimo = datetime.combine(s["ultimo_dia"] + timedelta(days=1), time(0),
                                     tzinfo=fuso(loja)).astimezone(timezone.utc)
    return inicio, min(agora, fim_do_ultimo)


def _voltaram(_loja_id: int, envios: list[dict], clientes: dict[str, list[datetime]]) -> int:
    voltou = set()
    for e in envios:
        quando = do_banco(e["q"])
        if any(quando < m <= quando + JANELA_DA_VOLTA for m in clientes.get(str(e["lead_id"]), ())):
            voltou.add(str(e["lead_id"]))
    return len(voltou)


def relatorio(loja_id, agora: datetime | None = None) -> dict | None:
    """None = a loja nunca teve experiência."""
    loja_id = exigir_loja(loja_id)
    agora = agora or agora_utc()
    s = experiencia.situacao(loja_id, agora)
    if s is None:
        return None
    loja = carregar_loja(loja_id)
    ini, fim = _periodo(loja, s, agora)
    a, b = para_banco(ini), para_banco(fim)

    msgs = _ler("SELECT lead_id, direcao, criado_em FROM mensagens WHERE loja_id = ? AND criado_em >= ? "
                "AND criado_em < ? AND direcao IN ('cliente', 'leo') ORDER BY lead_id, criado_em, id LIMIT ?",
                (loja_id, a, b, LIMITE_DE_MENSAGENS))
    clientes: dict[str, list[datetime]] = {}
    esperas, fora_msgs, fora_conversas = [], 0, set()
    pendente: dict[str, datetime] = {}
    for m in msgs:
        lead, quando = str(m["lead_id"]), do_banco(m["criado_em"])
        if m["direcao"] == "cliente":
            clientes.setdefault(lead, []).append(quando)
            pendente.setdefault(lead, quando)
            if not no_horario(loja, quando):
                fora_msgs += 1
                fora_conversas.add(lead)
        elif lead in pendente:
            espera = quando - pendente.pop(lead)
            if espera <= RESPOSTA_ATE:
                esperas.append(espera.total_seconds())
    conversas = len(clientes)
    media = sum(esperas) / len(esperas) if esperas else None

    visitas = _ler("SELECT COUNT(*) AS n FROM agendamentos WHERE loja_id = ? AND criado_em >= ? AND criado_em < ?",
                   (loja_id, a, b))[0]["n"]
    chamados = _ler("SELECT COUNT(*) AS n, COUNT(assumido_em) AS atendidos FROM handoffs WHERE loja_id = ? "
                    "AND criado_em >= ? AND criado_em < ?", (loja_id, a, b))[0]
    cutucadas = _ler("SELECT lead_id, criado_em AS q FROM remarketing_cutucadas WHERE loja_id = ? AND estado = 'enviado' "
                     "AND criado_em >= ? AND criado_em < ?", (loja_id, a, b))
    toques = _ler("SELECT lead_id, COALESCE(enviado_em, criado_em) AS q FROM remarketing_envios WHERE loja_id = ? "
                  "AND toque = 1 AND estado = 'enviado' AND COALESCE(enviado_em, criado_em) >= ? "
                  "AND COALESCE(enviado_em, criado_em) < ?", (loja_id, a, b))
    # Para "voltou", vale a fala do cliente até 48 h depois do envio, mesmo depois do fim do período.
    if cutucadas or toques:
        depois = _ler("SELECT lead_id, criado_em FROM mensagens WHERE loja_id = ? AND direcao = 'cliente' "
                      "AND criado_em >= ? AND criado_em < ? LIMIT ?",
                      (loja_id, a, para_banco(fim + JANELA_DA_VOLTA), LIMITE_DE_MENSAGENS))
        todas: dict[str, list[datetime]] = {}
        for m in depois:
            todas.setdefault(str(m["lead_id"]), []).append(do_banco(m["criado_em"]))
    else:
        todas = {}
    interesses = _ler("SELECT veiculo_id FROM interesse_veiculo WHERE loja_id = ? AND atualizado_em >= ? "
                      "AND atualizado_em < ?", (loja_id, a, b))
    titulos = {i["id"]: i["titulo"] for i in estoque_da_loja(loja_id, incluir_vendidos=True)}
    contagem = Counter(int(i["veiculo_id"]) for i in interesses)
    procurados = [{"item": titulos.get(v, "Item que saiu do cadastro"), "clientes": n}
                  for v, n in contagem.most_common(MAIS_PROCURADOS)]
    # M10 OB4: vendas do período (data da venda no dia da loja) e quantas a loja marcou como "Veio do Léo"
    dia_ini = ini.astimezone(fuso(loja)).date().isoformat()
    dia_fim = (fim - timedelta(seconds=1)).astimezone(fuso(loja)).date().isoformat()
    vendas = _ler("SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE veio_do_leo) AS do_leo, "
                  "COUNT(*) FILTER (WHERE veio_do_leo IS NULL) AS sem_info FROM vendas "
                  "WHERE loja_id = ? AND data_venda >= ? AND data_venda <= ?", (loja_id, dia_ini, dia_fim))[0]
    custo = _ler("SELECT COALESCE(SUM(custo_llm), 0) AS ia, COUNT(*) AS n FROM uso_custos WHERE loja_id = ? "
                 "AND criado_em >= ? AND criado_em < ?", (loja_id, a, b))[0]

    voltou_cutucada, voltou_toque = _voltaram(loja_id, cutucadas, todas), _voltaram(loja_id, toques, todas)

    def _pct(parte, total):
        return f" ({round(100 * parte / total)}%)" if total else ""

    numeros = [
        _item("Conversas", conversas, f"{conversas} cliente(s) escreveram",
              "Mensagens recebidas de clientes no período"),
        _item("Fora do horário", fora_msgs,
              f"{len(fora_conversas)} conversa(s), {fora_msgs} mensagem(ns){_pct(len(fora_conversas), conversas)}",
              "Mensagens de clientes que chegaram fora do horário de atendimento do cadastro"),
        _item("Tempo médio de resposta", None if media is None else round(media),
              "" if media is None else (_plural(round(media), "segundo") if media < 90 else _plural(round(media / 60), "minuto")),
              "Da mensagem do cliente até a resposta do assistente (respostas em até 1 hora)"),
        _item("Visitas marcadas", int(visitas), f"{int(visitas)} visita(s)",
              "Agendamentos criados no período"),
        _item("Chamados para a equipe", int(chamados["n"]),
              f"{int(chamados['n'])} aberto(s), {int(chamados['atendidos'])} atendido(s) por vendedor",
              "Chamados abertos no período; atendido = um vendedor assumiu"),
        _item("Voltaram depois da cutucada", voltou_cutucada,
              f"{voltou_cutucada} de {len({str(c['lead_id']) for c in cutucadas})} cliente(s)",
              "Clientes que escreveram em até 48 horas depois de uma cutucada enviada"),
        _item("Voltaram depois do 1º toque", voltou_toque,
              f"{voltou_toque} de {len({str(t['lead_id']) for t in toques})} cliente(s)",
              "Clientes que escreveram em até 48 horas depois do 1º toque enviado"),
        _item("Vendas que vieram do Léo", int(vendas["do_leo"]),
              f"{int(vendas['do_leo'])} de {int(vendas['n'])} venda(s) registrada(s)"
              + (f" ({int(vendas['sem_info'])} sem essa informação)" if int(vendas["sem_info"]) else ""),
              "Vendas registradas no período em que a loja marcou \"Veio do Léo\" (o assistente atendeu o cliente)"),
        _item("Custo de IA", round(float(custo["ia"]), 4), dinheiro(custo["ia"], 2),
              "Custo das chamadas de IA desta loja no período (tabela de custos)"),
    ]
    return {"loja": loja.nome, "situacao": {k: s[k] for k in ("estado", "rotulo", "texto", "dias", "dia")},
            "inicio": s["inicio"].strftime("%d/%m/%Y"), "ultimo_dia": s["ultimo_dia"].strftime("%d/%m/%Y"),
            "periodo": f"{ini.astimezone(fuso(loja)):%d/%m/%Y} a {(fim - timedelta(seconds=1)).astimezone(fuso(loja)):%d/%m/%Y}",
            "numeros": numeros, "mais_procurados": procurados,
            "mais_procurados_fonte": "Item de interesse que o assistente anotou na conversa (o último de cada cliente)",
            "nao_medido": ["Vendas que a loja fechou sem registrar no painel.",
                           "Clientes que foram à loja sem marcar visita."]}
