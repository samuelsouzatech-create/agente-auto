"""
Visão geral do painel do operador em React (Maratona 9, OP1).

Monta, a partir do que a Visão geral do Streamlit já calcula (app/visao_geral), o que o painel novo mostra:
- saúde: banco, Redis, relógio, canais (webhook), IA, vigia, backup e fila durável;
- as lojas com a situação (em teste / no ar; a experiência entra no OP5), conversas de hoje, esperando,
  gasto de IA do dia e do mês, canais e quantos alertas;
- os números de relance e os alertas ("Precisa de atenção").
Não cria regra nova: as contas são as de app/visao_geral, app/backup_diario e app/vigia. Sem emoji.
"""
from __future__ import annotations

from datetime import datetime, timezone

from banco import conectar
from app import visao_geral as vg
from app.apresentacao import nome_do_canal
from app.custos_precos import hoje_brasilia
from app.registro_leitura import FUSO_GERAL
from app.relogio import limites_do_dia_em_utc

NIVEIS = (vg.VERDE, vg.AMARELO, vg.VERMELHO, vg.DESCONHECIDO, vg.SEM_DADOS)


def _item(chave: str, nome: str, nivel: str, texto: str, detalhes=()) -> dict:
    return {"chave": chave, "nome": nome, "nivel": nivel if nivel in NIVEIS else vg.DESCONHECIDO,
            "texto": texto, "detalhes": list(detalhes)}


def _banco_responde() -> bool:
    try:
        conexao = conectar()
        try:
            conexao.execute("SELECT 1").fetchone()
        finally:
            conexao.close()
        return True
    except Exception:
        return False


def _itens_extras(cliente, redis_ok: bool, agora: datetime) -> list[dict]:
    """Vigia, backup e fila: só dá para saber com o Redis respondendo."""
    if not redis_ok:
        aviso = "Desconhecido: sem o Redis, não dá para confiar neste item."
        return [_item("vigia", "Vigia", vg.DESCONHECIDO, aviso),
                _item("backup", "Backup automático", vg.DESCONHECIDO, aviso),
                _item("fila", "Fila de mensagens", vg.DESCONHECIDO, aviso)]
    from app import backup_diario, fila, vigia
    itens = []
    rodada = vigia.ler_rodada(cliente)
    if rodada is None:
        itens.append(_item("vigia", "Vigia", vg.AMARELO,
                           "Sem conferência nos últimos 10 minutos. Confira se a peça do vigia está ligada."))
    elif rodada.get("problemas"):
        n = len(rodada["problemas"])
        itens.append(_item("vigia", "Vigia", vg.AMARELO,
                           f"Ligado. Achou {n} problema(s) na última conferência (o aviso vai ao Telegram).",
                           [vigia.NOMES.get(p.split(":", 1)[0], p.split(":", 1)[0]) for p in rodada["problemas"]]))
    else:
        itens.append(_item("vigia", "Vigia", vg.VERDE, "Ligado. Nada de errado na última conferência."))
    estado = backup_diario.ler_estado(cliente)
    problemas = backup_diario.problemas(estado, agora)
    if problemas:
        itens.append(_item("backup", "Backup automático", vg.VERMELHO, " ".join(problemas.values())))
    elif not estado:
        itens.append(_item("backup", "Backup automático", vg.SEM_DADOS,
                           "A peça de backup ainda não deu sinal neste ambiente."))
    else:
        ultimo = estado.get("ultimo_ok_em")
        texto = "Em dia." + (f" Último certo: {vg._brasilia(datetime.fromisoformat(ultimo))}." if ultimo else "")
        itens.append(_item("backup", "Backup automático", vg.VERDE, texto))
    try:
        pendentes = int(cliente.zcard(fila.PENDENTES) or 0)
    except Exception:
        pendentes = None
    if pendentes is None:
        itens.append(_item("fila", "Fila de mensagens", vg.DESCONHECIDO, "Não consegui ler a fila."))
    elif pendentes == 0:
        itens.append(_item("fila", "Fila de mensagens", vg.VERDE, "Vazia: nenhuma mensagem esperando."))
    else:
        nivel = vg.AMARELO if pendentes < 20 else vg.VERMELHO
        itens.append(_item("fila", "Fila de mensagens", nivel,
                           f"{pendentes} mensagem(ns) de cliente em andamento ou esperando retomada."))
    return itens


def _saude(agora: datetime, cliente, canais_parados: int) -> tuple[list[dict], dict | None]:
    """Os itens da tela e a saúde de app/visao_geral (None se o banco não responde)."""
    if cliente is None:
        try:
            cliente = vg.cliente_redis()
        except Exception:
            cliente = None
    banco_ok = _banco_responde()
    itens = [_item("banco", "Banco de dados", vg.VERDE if banco_ok else vg.VERMELHO,
                   "Respondendo." if banco_ok else "Não responde. O Léo não consegue atender.")]
    if not banco_ok:
        return itens, None
    s = vg.saude(agora, cliente, canais_parados)
    itens += [_item(i["chave"], i["nome"], i["nivel"], i["texto"], i.get("detalhes") or ()) for i in s["itens"]]
    itens += _itens_extras(cliente, s["redis_ok"], agora)
    return itens, s


def saude(agora: datetime | None = None, cliente=None, canais_parados: int = 0) -> list[dict]:
    return _saude(agora or datetime.now(timezone.utc), cliente, canais_parados)[0]


def _gasto_ia_hoje(agora: datetime) -> dict[int, float]:
    """Gasto de IA do dia de Brasília, por loja (o mesmo uso_custos da tela Custos e preços)."""
    de, ate = limites_do_dia_em_utc(FUSO_GERAL, hoje_brasilia(agora))
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT loja_id, COALESCE(SUM(custo_llm), 0) AS ia FROM uso_custos "
            "WHERE criado_em >= ? AND criado_em < ? AND loja_id IS NOT NULL GROUP BY loja_id",
            (de, ate)).fetchall()
    finally:
        conexao.close()
    return {int(l["loja_id"]): float(l["ia"]) for l in linhas}


def _linha(loja_id: int, agora: datetime | None = None) -> dict:
    """M10 (OB2): a situação numa linha só (app/linha_da_loja.py), a mesma da lista, da ficha e da Visão geral."""
    from app.linha_da_loja import linha_da_loja
    from app.lojas import carregar_loja
    return linha_da_loja(carregar_loja(loja_id), agora)


def _loja(d: dict, alertas: list[dict], gasto_hoje: dict[int, float], experiencias: dict | None = None,
          agora: datetime | None = None) -> dict:
    meus = [a for a in alertas if a.get("loja_id") == d["loja_id"]]
    exp = (experiencias or {}).get(d["loja_id"])
    return {
        "loja_id": d["loja_id"], "nome": d["nome"], "ativa": bool(d["ativo"]),
        "situacao": d["estado"] if d["ativo"] else "desativada", "situacao_rotulo": d["estado_rotulo"],
        "conversas_hoje": d["conversas_hoje"], "esperando": d["esperando"],
        "esperando_vermelho": d["esperando_vermelho"], "envios_mes": d["envios"], "limite_mes": d["limite"],
        "gasto_ia_hoje": round(gasto_hoje.get(d["loja_id"], 0.0), 4), "gasto_ia_mes": round(d["gasto_ia"], 4),
        "canais": [{"canal": c["canal"], "nome": nome_do_canal(c["canal"]), "situacao": c["situacao"]}
                   for c in d["canais"]],
        "alertas": len(meus), "alertas_vermelhos": sum(1 for a in meus if a["nivel"] == vg.VERMELHO),
        # M9 (OP5): o contador da experiência (None = a loja não tem experiência)
        "experiencia": None if exp is None else {k: exp[k] for k in ("estado", "rotulo", "texto", "dia", "dias",
                                                                       "faltam")},
        "linha": _linha(d["loja_id"], agora),
    }


def visao_geral(agora: datetime | None = None, cliente=None) -> dict:
    agora = agora or datetime.now(timezone.utc)
    dados = vg.dados_das_lojas(agora)
    alertas_lojas = vg.alertas(dados)
    parados = sum(1 for a in alertas_lojas if a["tipo"] == vg.CANAL_PARADO)
    itens, s = _saude(agora, cliente, parados)
    alertas = [{"nivel": a["nivel"], "tipo": a["tipo"], "loja_id": a["loja_id"], "texto": a["texto"]}
               for a in vg.alertas(dados, s)]
    from app import experiencia                 # M9 (OP5): 3 dias antes, 1 dia antes, último dia e vencida
    experiencias = experiencia.para_o_painel(agora)
    nomes = {d["loja_id"]: d["nome"] for d in dados}
    alertas += [{"nivel": e["nivel_do_aviso"], "tipo": "experiencia", "loja_id": loja_id,
                 "texto": f"{nomes.get(loja_id, 'Loja')}: {e['aviso']}"}
                for loja_id, e in sorted(experiencias.items()) if e["nivel_do_aviso"] and loja_id in nomes]
    gasto_hoje = _gasto_ia_hoje(agora)
    lojas = [_loja(d, alertas, gasto_hoje, experiencias, agora) for d in dados]
    ativas = [l for l in lojas if l["ativa"]]
    # M10 OB5: loja com a experiência Encerrada não conta em "Lojas ativas" nem em "No ar"
    contam = [l for l in ativas if not (l["experiencia"] and l["experiencia"]["estado"] == "encerrada")]
    numeros = {
        "lojas": len(contam),
        "no_ar": sum(1 for l in contam if l["situacao"] == vg.NO_AR),
        "em_teste": sum(1 for l in ativas if l["situacao"] == vg.EM_TESTE),
        "conversas_hoje": sum(l["conversas_hoje"] for l in ativas),
        "esperando": sum(l["esperando"] for l in ativas),
        "gasto_ia_hoje": round(sum(l["gasto_ia_hoje"] for l in lojas), 4),
        "gasto_ia_mes": round(sum(l["gasto_ia_mes"] for l in lojas), 4),
    }
    return {"atualizado_em": agora.astimezone(timezone.utc).isoformat(), "saude": itens,
            "numeros": numeros, "alertas": alertas, "lojas": lojas}


def lojas_para_escolher() -> list[dict]:
    """A lista curta do seletor de loja (busca por nome): id, nome, situação."""
    return [{"loja_id": d["loja_id"], "nome": d["nome"], "ativa": bool(d["ativo"]),
             "situacao": d["estado"] if d["ativo"] else "desativada", "situacao_rotulo": d["estado_rotulo"],
             "linha": _linha(d["loja_id"])}
            for d in vg.dados_das_lojas()]
