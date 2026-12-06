"""
Debounce por lead E por loja (Fase 2, Bloco 5 + Etapa 1, Bloco 3).

Acumula a rajada de mensagens do cliente num buffer no Redis e só processa
depois de alguns segundos de silêncio. Chaves: buffer:{loja}:{lead} e
ultima_hora:{loja}:{lead}. A loja é obrigatória.

OC3 (Maratona 8): a espera é a da LOJA (Configuração > Atendimento, atendimento.debounce_s, de 2 a 20 s,
padrão 8). Antes o campo era gravado e o código usava 8 s fixos. DEBOUNCE_SEGUNDOS continua existindo
só para os testes e a bancada fixarem um número (None = o da loja).
Cada pedaço da rajada pode levar a chave da fila durável (app/fila.py): a execução dona da rajada
recebe as chaves de TODAS as mensagens que juntou e confirma todas no fim.
"""
import time
import asyncio

from app.redis_cliente import redis_cliente
from app.chaves import chave_redis

DEBOUNCE_SEGUNDOS: float | None = None     # None = o da loja (testes e bancada fixam um número)
PADRAO_S, MINIMO_S, MAXIMO_S = 8.0, 2.0, 20.0
TTL_BUFFER = 120


def espera_da_loja(loja_id) -> float:
    """Quantos segundos esperar sem mensagem nova antes de responder (o da loja, entre 2 e 20)."""
    if DEBOUNCE_SEGUNDOS is not None:
        return float(DEBOUNCE_SEGUNDOS)
    try:
        from app.lojas import carregar_loja
        valor = carregar_loja(loja_id).get("atendimento.debounce_s")
        return PADRAO_S if valor is None else min(MAXIMO_S, max(MINIMO_S, float(valor)))
    except Exception:
        return PADRAO_S


async def acumular_e_esperar(lead_id: str, texto: str, loja_id: int | None = None, *,
                             marca: str | None = None, com_marcas: bool = False):
    """Devolve o texto juntado se ESTA execução for a dona da rajada;
    None se chegou mensagem mais nova (ela cuidará).
    com_marcas=True (OC3): devolve (texto_juntado ou None, [chaves da fila de cada pedaço juntado])."""
    from app.fila import com_marca, tirar_marca
    chave_buffer = chave_redis("buffer", loja_id, lead_id)   # sem loja: erro
    chave_hora = chave_redis("ultima_hora", loja_id, lead_id)
    hora_desta = time.time()

    await redis_cliente.rpush(chave_buffer, com_marca(texto, marca))
    await redis_cliente.expire(chave_buffer, TTL_BUFFER)
    await redis_cliente.set(chave_hora, hora_desta, ex=TTL_BUFFER)

    await asyncio.sleep(espera_da_loja(loja_id))

    hora_atual = await redis_cliente.get(chave_hora)
    if hora_atual is None or float(hora_atual) != hora_desta:
        return (None, []) if com_marcas else None

    # PG3 (teste de carga): ler e esvaziar o buffer num passo só (transação do Redis). Antes eram
    # passos separados e, sob carga, a mensagem que chegava no meio deles se perdia. A hora NÃO
    # é apagada: ela expira sozinha (TTL) e a mensagem seguinte sempre escreve a dela por cima.
    # Apagar a hora aqui apagava a hora da mensagem que acabou de chegar, e ela era esquecida.
    async with redis_cliente.pipeline(transaction=True) as passo:
        passo.lrange(chave_buffer, 0, -1)
        passo.delete(chave_buffer)
        partes, _ = await passo.execute()
    pedacos = [tirar_marca(p) for p in partes if p]
    texto_juntado = " ".join(t for t, _ in pedacos if t and t.strip())
    marcas = [m for _, m in pedacos if m]
    # PG3: buffer vazio (ele expirou ou se perdeu) não vira um turno com mensagem vazia.
    if com_marcas:
        return texto_juntado or None, marcas
    return texto_juntado or None
