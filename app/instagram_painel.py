"""
Instagram no painel do operador (Maratona 9, OP4). SÓ LEITURA: junta o que o Instagram já grava (IG1 a IG3, migração
21) para uma tela. Nenhuma regra nova; quem decide o que sai continua sendo app/comentarios_instagram e
app/instagram_whatsapp.

- situacao(): conta ligada, chave, webhook do servidor configurado (só sim/não; nunca o valor), últimas chegadas e
  os números dos comentários;
- comentarios(): cada comentário tratado (o texto do comentário nunca é guardado, LGPD);
- posts() e testar_legenda(): o post e o item do catálogo que a legenda cita (a mesma busca da resposta privada,
  app/comentarios_instagram.montar_mensagem), e o texto que iria;
- clientes_juntados(): conversas do Instagram e do WhatsApp que são o mesmo cliente;
- pedidos_de_exclusao(): os pedidos de exclusão de dados (da Meta ou da retenção) desta loja.
"""
from __future__ import annotations

from datetime import timedelta

from app import comentarios_instagram as ci
from app.api.webhook_instagram import app_secret, verify_token
from app.apresentacao import horario_para_tela, nome_do_canal, nomes_dos_clientes
from app.chaves import exigir_loja
from app.equipe_canais import canais_da_loja
from app.estoque_conhecimento import estoque_da_loja
from app.lojas import carregar_loja, modulo_ativo
from app.relogio import agora_utc, do_banco, para_banco
from banco import conectar

LIMITE_DA_TELA = 200
ESTADOS = {
    "respondido": "Respondido no direct", "desligado": "Não respondido: resposta a comentários desligada",
    "propria_loja": "Ignorado: comentário da própria loja", "loja_em_teste": "Não respondido: loja em teste",
    "fora_do_prazo": "Não respondido: fora do prazo", "outro_post": "Não respondido: post fora da lista",
    "sem_palavra": "Não respondido: sem as palavras escolhidas", "nao_contatar": "Não respondido: pediu para não ser procurado",
    "limite": "Não respondido: limite por hora", "falhou": "Falhou ao enviar", "recebido": "Recebido",
}
CAMINHOS = {ci.ITEM: "Citou o item do post", ci.VENDIDO: "Item do post já vendido", ci.GENERICO: "Texto geral"}
PUBLICA = {"respondida": "Respondida", "desligada": "Desligada", "falhou": "Falhou"}
ORIGENS = {"comentario": "Post", "anuncio": "Anúncio"}
ORIGENS_PEDIDO = {"meta": "Pedido da pessoa pela Meta", "painel": "Pedido pelo painel", "retencao": "Prazo de guarda"}


def _ler(sql: str, args: tuple) -> list[dict]:
    conexao = conectar(somente_leitura=True)
    try:
        return [dict(l) for l in conexao.execute(sql, args).fetchall()]
    finally:
        conexao.close()


def _quando(loja, valor) -> str:
    return horario_para_tela(loja, do_banco(valor)) if valor else "—"


def _titulos(loja_id: int) -> dict[int, str]:
    return {i["id"]: i["titulo"] for i in estoque_da_loja(loja_id, incluir_vendidos=True)}


def situacao(loja_id) -> dict:
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    agora = agora_utc()
    conta = next((c for c in canais_da_loja(loja_id) if c["tipo"] == "instagram"), None)
    semana = _ler("SELECT estado, COUNT(*) AS n FROM instagram_comentarios WHERE loja_id = ? AND criado_em >= ? "
                  "GROUP BY estado", (loja_id, para_banco(agora - timedelta(days=7))))
    ultimo = _ler("SELECT MAX(criado_em) AS q FROM instagram_comentarios WHERE loja_id = ?", (loja_id,))[0]["q"]
    na_hora = _ler("SELECT COUNT(*) AS n FROM instagram_comentarios WHERE loja_id = ? AND estado = 'respondido' "
                   "AND criado_em >= ?", (loja_id, para_banco(agora - timedelta(hours=1))))[0]["n"]
    limite = loja.get("instagram.limite_private_replies_h")
    return {
        "modulo_ligado": modulo_ativo(loja, "instagram"),
        "comentarios_ligados": bool(loja.get("instagram.responder_comentarios")),
        "resposta_publica": bool(loja.get("instagram.resposta_publica")),
        "conta": None if conta is None else {k: conta[k] for k in ("id", "nome", "ativo", "situacao", "chave_texto",
                                                                   "ultima_mensagem")},
        "webhook_configurado": bool(verify_token()) and bool(app_secret()),
        "ultimo_comentario": _quando(loja, ultimo),
        "respondidos_na_ultima_hora": int(na_hora),
        "limite_por_hora": None if limite in (None, "") else int(limite),
        "semana": [{"estado": ESTADOS.get(l["estado"], l["estado"]), "total": int(l["n"])}
                   for l in sorted(semana, key=lambda l: -int(l["n"]))],
    }


def comentarios(loja_id) -> list[dict]:
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    linhas = _ler("SELECT lead_id, origem, estado, caminho, item_id, resposta_publica, criado_em "
                  "FROM instagram_comentarios WHERE loja_id = ? ORDER BY criado_em DESC, id DESC LIMIT ?",
                  (loja_id, LIMITE_DA_TELA))
    nomes = nomes_dos_clientes(loja_id, [l["lead_id"] for l in linhas if l["lead_id"]])
    titulos = _titulos(loja_id)
    return [{"quando": _quando(loja, l["criado_em"]), "cliente": nomes.get(str(l["lead_id"]), "—"),
             "lead_id": str(l["lead_id"] or ""), "onde": ORIGENS.get(l["origem"], l["origem"]),
             "situacao": ESTADOS.get(l["estado"], l["estado"]), "respondido": l["estado"] == "respondido",
             "mensagem": CAMINHOS.get(l["caminho"] or "", "—"),
             "item": titulos.get(l["item_id"]) if l["item_id"] else None,
             "resposta_publica": PUBLICA.get(l["resposta_publica"] or "", "—")} for l in linhas]


def _previa(loja, legenda: str) -> dict:
    texto, caminho, item = ci.montar_mensagem(loja, legenda or "")
    return {"mensagem": texto, "caminho": CAMINHOS[caminho], "item": getattr(item, "nome", None),
            "item_disponivel": None if item is None else bool(item.disponivel)}


def posts(loja_id) -> list[dict]:
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    linhas = _ler("SELECT l.media_id, l.legenda, l.lida_em, COUNT(c.id) AS comentarios "
                  "FROM instagram_legendas l LEFT JOIN instagram_comentarios c "
                  "ON c.loja_id = l.loja_id AND c.media_id = l.media_id "
                  "WHERE l.loja_id = ? GROUP BY l.media_id, l.legenda, l.lida_em ORDER BY l.lida_em DESC LIMIT ?",
                  (loja_id, LIMITE_DA_TELA))
    return [{"legenda": l["legenda"] or "", "lida": _quando(loja, l["lida_em"]), "comentarios": int(l["comentarios"]),
             **_previa(loja, l["legenda"] or "")} for l in linhas]


def testar_legenda(loja_id, legenda: str) -> dict:
    loja_id = exigir_loja(loja_id)
    return _previa(carregar_loja(loja_id), str(legenda or ""))


def clientes_juntados(loja_id) -> list[dict]:
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    linhas = _ler("SELECT lead_principal, lead_vinculado, canal_vinculado, motivo, criado_em FROM clientes_vinculados "
                  "WHERE loja_id = ? ORDER BY criado_em DESC LIMIT ?", (loja_id, LIMITE_DA_TELA))
    nomes = nomes_dos_clientes(loja_id, [x for l in linhas for x in (l["lead_principal"], l["lead_vinculado"])])
    return [{"cliente": nomes.get(str(l["lead_principal"]), "—"), "outra_conversa": nomes.get(str(l["lead_vinculado"]), "—"),
             "canal": nome_do_canal(l["canal_vinculado"]),
             "motivo": "Mesmo telefone" if l["motivo"] == "telefone" else l["motivo"],
             "quando": _quando(loja, l["criado_em"])} for l in linhas]


def pedidos_de_exclusao(loja_id) -> list[dict]:
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    linhas = _ler("SELECT codigo, origem, linhas_apagadas, criado_em FROM pedidos_exclusao WHERE loja_id = ? "
                  "ORDER BY criado_em DESC LIMIT ?", (loja_id, LIMITE_DA_TELA))
    return [{"quando": _quando(loja, l["criado_em"]), "codigo": l["codigo"],
             "origem": ORIGENS_PEDIDO.get(l["origem"], l["origem"]), "apagados": int(l["linhas_apagadas"])}
            for l in linhas]
