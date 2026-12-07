"""
Prazo de guarda dos dados (Maratona 8, OC3; A1/G1 do raio-x; LGPD).

A Configuração tem "Guardar conversas por quantos dias" (dados.retencao_dias). Antes o campo era
gravado e nada o lia. Agora o relógio (app/jobs/runner.py, a cada INTERVALO_S) apaga, em cada loja com
o prazo preenchido, os clientes SEM NENHUMA MENSAGEM há mais de N dias:
  - mensagens, memória da conversa, ficha (leads), trocas, agendamentos, situação, chamados e o resto
    das tabelas com o cliente: APAGADOS;
  - vendas, resultados e custos: FICAM, mas ANÔNIMOS (os números da loja não mudam).
É o MESMO caminho da exclusão a pedido da Meta (app/api/dados.apagar_cliente, SE0), cliente por
cliente, cada um numa transação. Cada rodada fica em pedidos_exclusao (origem "retencao", só a
contagem, sem dado pessoal).

Padrão: VAZIO = desligado ("Desligado até o prazo ser definido em contrato"). O prazo sai do contrato
com o advogado (decisão 5). Uma loja nunca apaga dados de outra (a consulta e a exclusão são por loja).
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta

from app import relogio
from app.chaves import exigir_loja
from app.relogio import para_banco
from banco import conectar

INTERVALO_S = 6 * 3600          # o relógio confere 4 vezes por dia
MAX_POR_RODADA = 200            # por loja: uma loja grande não segura o relógio
MINIMO_DIAS = 30
ORIGEM = "retencao"


def prazo_da_loja(loja) -> int | None:
    """Dias de guarda desta loja, ou None (desligado)."""
    valor = loja.get("dados.retencao_dias")
    if valor in (None, "", 0):
        return None
    return max(MINIMO_DIAS, int(valor))


def clientes_vencidos(loja_id: int, limite: datetime, maximo: int = MAX_POR_RODADA) -> list[str]:
    """Clientes desta loja cuja última mensagem é mais velha que 'limite' (UTC), e fichas sem
    mensagem nenhuma criadas antes dele."""
    loja_id = exigir_loja(loja_id)
    conexao = conectar(somente_leitura=True)
    try:
        linhas = conexao.execute(
            "SELECT lead_id FROM mensagens WHERE loja_id = ? GROUP BY lead_id HAVING MAX(criado_em) < ? "
            "UNION SELECT l.lead_id FROM leads l WHERE l.loja_id = ? AND l.criado_em < ? AND NOT EXISTS "
            "(SELECT 1 FROM mensagens m WHERE m.loja_id = l.loja_id AND m.lead_id = l.lead_id) "
            "ORDER BY 1 LIMIT ?",
            (loja_id, para_banco(limite), loja_id, para_banco(limite), int(maximo))).fetchall()
    finally:
        conexao.close()
    return [l["lead_id"] for l in linhas if l["lead_id"] and not str(l["lead_id"]).startswith("excluido:")]


def aplicar_na_loja(loja, agora: datetime, *, vivo=None) -> int:
    """Apaga os clientes vencidos desta loja. Devolve quantos clientes saíram."""
    from app.api.dados import apagar_cliente, registrar_pedido
    from app.jobs.batimento import avisar_que_esta_vivo
    dias = prazo_da_loja(loja)
    if dias is None:
        return 0
    vencidos = clientes_vencidos(loja.id, agora - timedelta(days=dias))
    linhas = 0
    for lead_id in vencidos:
        linhas += apagar_cliente(loja.id, lead_id)
        avisar_que_esta_vivo(vivo)
    if vencidos:
        resumo = hashlib.sha256(f"{loja.id}:{agora.isoformat()}".encode()).hexdigest()[:16]
        registrar_pedido(loja.id, resumo, ORIGEM, linhas)
        print(f"[Retenção][loja {loja.id}] {len(vencidos)} cliente(s) sem mensagem há mais de {dias} dias "
              "apagado(s) (vendas, resultados e custos ficam anônimos).")
    return len(vencidos)


def rodar_retencao(agora: datetime | None = None, *, lojas: list[int] | None = None, vivo=None) -> dict:
    """Todas as lojas ativas com prazo preenchido. Uma loja com erro não trava as outras."""
    from app.lojas import carregar_loja
    from app.lojas_admin import listar_lojas
    agora = agora or relogio.agora_utc()
    ids = lojas if lojas is not None else [l["id"] for l in listar_lojas() if l["ativo"]]
    total = {"lojas": 0, "clientes": 0}
    for loja_id in ids:
        try:
            n = aplicar_na_loja(carregar_loja(loja_id), agora, vivo=vivo)
        except Exception as erro:
            print(f"[Retenção] Erro na loja {loja_id}: {type(erro).__name__}")
            continue
        if n:
            total["lojas"] += 1
            total["clientes"] += n
    return total
