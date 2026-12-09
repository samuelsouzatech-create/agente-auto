"""
M10 JORNADA: a bateria com o Gemini de verdade (LEO_E2E_IA_REAL=1). Só o modelo do atendimento é real; Meta,
canais, e-mail e o índice do conhecimento continuam falsos. Conta o gasto de cada chamada pelos tokens que o
próprio Gemini devolve (mesmos preços da bancada) e PARA antes de passar de E2E_PARAR_USD (0,40); o teto
LEO_API_TETO_USD (0,50) é a trava de cima. Cada chamada vai para SAIDA/jornada/chamadas.jsonl.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

PRECO_ENTRADA_USD_MILHAO = 0.25        # iguais a scripts/rodar_bancada.py
PRECO_SAIDA_USD_MILHAO = 1.50


class TetoAtingido(RuntimeError):
    pass


def _numero(nome: str, padrao: float) -> float:
    try:
        return float(os.environ.get(nome, "").strip().replace(",", ".") or padrao)
    except ValueError:
        return padrao


class Contador:
    def __init__(self, pasta: Path):
        self.parar = min(_numero("E2E_PARAR_USD", 0.40), _numero("LEO_API_TETO_USD", 0.50))
        self.entrada = self.saida = self.chamadas = 0
        self.trava = threading.Lock()
        self.pasta = pasta
        pasta.mkdir(parents=True, exist_ok=True)
        self.arquivo = pasta / "chamadas.jsonl"

    @property
    def gasto_usd(self) -> float:
        return (self.entrada / 1_000_000 * PRECO_ENTRADA_USD_MILHAO
                + self.saida / 1_000_000 * PRECO_SAIDA_USD_MILHAO)

    def antes(self):
        if self.gasto_usd >= self.parar:
            raise TetoAtingido(f"[jornada] parada no limite de gasto: US$ {self.gasto_usd:.4f}")

    def depois(self, mensagens, resposta, segundos: float):
        uso = getattr(resposta, "usage_metadata", None) or {}
        with self.trava:
            self.entrada += int(uso.get("input_tokens") or 0)
            self.saida += int(uso.get("output_tokens") or 0)
            self.chamadas += 1
            pedido = ""
            for m in reversed(list(mensagens)):
                if getattr(m, "type", "") in ("human", "user"):
                    pedido = str(getattr(m, "content", ""))
                    break
            linha = {"n": self.chamadas, "segundos": round(segundos, 2), "pedido": pedido[:2000],
                     "resposta": str(getattr(resposta, "content", "")),
                     "ferramentas": [c.get("name") for c in (getattr(resposta, "tool_calls", None) or [])],
                     "tokens_entrada": int(uso.get("input_tokens") or 0),
                     "tokens_saida": int(uso.get("output_tokens") or 0),
                     "gasto_acumulado_usd": round(self.gasto_usd, 6)}
            with self.arquivo.open("a", encoding="utf-8") as f:
                f.write(json.dumps(linha, ensure_ascii=False) + "\n")

    def resumo(self) -> dict:
        return {"chamadas": self.chamadas, "tokens_entrada": self.entrada, "tokens_saida": self.saida,
                "gasto_usd": round(self.gasto_usd, 6), "parar_em_usd": self.parar}


class ModeloContado:
    """Embrulha o ChatGoogleGenerativeAI: bind_tools devolve outro embrulho; invoke conta e confere o limite."""

    def __init__(self, modelo, contador: Contador):
        self._modelo = modelo
        self._contador = contador

    def bind_tools(self, *a, **k):
        return ModeloContado(self._modelo.bind_tools(*a, **k), self._contador)

    def invoke(self, mensagens, *a, **k):
        mensagens = list(mensagens) if not isinstance(mensagens, str) else mensagens
        self._contador.antes()
        inicio = time.monotonic()
        resposta = self._modelo.invoke(mensagens, *a, **k)
        self._contador.depois(mensagens if not isinstance(mensagens, str) else [], resposta,
                              time.monotonic() - inicio)
        return resposta

    def __getattr__(self, nome):
        return getattr(self._modelo, nome)


def gravar_conversas(contador: Contador) -> Path:
    """Todas as conversas do banco da bateria (texto completo, na ordem) e o gasto, em SAIDA/jornada/conversas.md."""
    import psycopg
    from psycopg.rows import dict_row
    from banco import url_do_dono
    with psycopg.connect(url_do_dono(), row_factory=dict_row) as c:   # banco da bateria; dono: vê todas as lojas
        lojas = {r["id"]: r["nome"] for r in c.execute("SELECT id, nome FROM lojas").fetchall()}
        linhas = c.execute("SELECT loja_id, lead_id, canal, direcao, conteudo, criado_em FROM mensagens "
                           "ORDER BY loja_id, lead_id, criado_em, id").fetchall()
    r = contador.resumo()
    saida = [f"# JORNADA (Gemini real): conversas completas", "",
             f"Chamadas ao modelo: {r['chamadas']} · tokens de entrada {r['tokens_entrada']} · saída "
             f"{r['tokens_saida']} · gasto estimado US$ {r['gasto_usd']:.4f} (para em US$ {r['parar_em_usd']:.2f})", ""]
    atual = None
    for l in linhas:
        chave = (l["loja_id"], l["lead_id"])
        if chave != atual:
            atual = chave
            saida += ["", f"## {lojas.get(l['loja_id'], l['loja_id'])} · {l['canal']} · {l['lead_id']}", ""]
        saida.append(f"- **{l['direcao']}** ({l['criado_em']}): {l['conteudo']}")
    arquivo = contador.pasta / "conversas.md"
    arquivo.write_text("\n".join(saida) + "\n", encoding="utf-8")
    (contador.pasta / "gasto.json").write_text(json.dumps(r), encoding="utf-8")
    return arquivo
