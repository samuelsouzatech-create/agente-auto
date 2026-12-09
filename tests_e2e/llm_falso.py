"""Modelo FALSO e determinístico da bateria (no lugar do Gemini). Nunca sai do computador.

Decide pela ÚLTIMA mensagem do cliente:
- "desconto", "abaixa", "negocia"          -> acionar_handoff
- "foto"                                   -> enviar_fotos (modelo citado na conversa)
- "simula", "parcela", "financ"            -> simular_financiamento (valor do carro citado, entrada e prazo do texto)
- nome de um modelo do estoque / "tem"     -> consultar_estoque
- qualquer outra coisa                     -> uma frase simples, sem número
Depois que a ferramenta respondeu, a resposta é o TEXTO da própria ferramenta (as guardas de preço e km aceitam,
porque o número veio da ferramenta). Também escreve a cutucada e os toques (pedidos de frase do relógio).
Guarda cada chamada (self.chamadas) para o teste conferir o que o "Léo" pediu.
"""
from __future__ import annotations

import re
import uuid

from langchain_core.messages import AIMessage, ToolMessage

MODELOS = ("onix", "hb20", "corolla", "civic", "compass", "t-cross", "kwid", "gol", "argo", "renegade",
           "polo", "creta", "hilux", "toro", "mobi")


def _texto(m) -> str:
    if isinstance(m, tuple):
        return str(m[1])
    conteudo = getattr(m, "content", m)
    if isinstance(conteudo, list):
        return " ".join(str(p.get("text", "")) if isinstance(p, dict) else str(p) for p in conteudo)
    return str(conteudo or "")


def _tipo(m) -> str:
    if isinstance(m, tuple):
        return m[0]
    return getattr(m, "type", "")


def _chamada(nome: str, args: dict) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": nome, "args": args, "id": f"e2e-{uuid.uuid4().hex[:8]}"}],
                     usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110})


def _resposta(texto: str) -> AIMessage:
    return AIMessage(content=texto, usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120})


def _modelo_citado(textos: list[str]) -> str:
    for t in reversed(textos):
        for m in MODELOS:
            if re.search(rf"\b{re.escape(m)}\b", t.lower()):
                return m
    return ""


def _numeros(texto: str) -> list[float]:
    achados = []
    for bruto in re.findall(r"\d[\d.]*(?:,\d+)?\s*(?:mil)?", texto.lower()):
        mil = "mil" in bruto
        limpo = bruto.replace("mil", "").strip().replace(".", "").replace(",", ".")
        try:
            valor = float(limpo)
        except ValueError:
            continue
        achados.append(valor * 1000 if mil else valor)
    return achados


class LLMRegras:
    def __init__(self):
        self.chamadas: list[dict] = []
        self.precos: dict[str, float] = {}       # modelo -> preço visto na resposta do estoque
        self.ultimo_contexto = ""                # tudo o que a "IA" recebeu na última chamada

    # ------------------------------------------------------------ a "IA"
    def invoke(self, mensagens, *a, **k):
        mensagens = list(mensagens)
        self.ultimo_contexto = " ".join(_texto(m) for m in mensagens)
        ultima_humana = max((i for i, m in enumerate(mensagens) if _tipo(m) in ("human", "user")), default=-1)
        pedido = _texto(mensagens[ultima_humana]) if ultima_humana >= 0 else ""
        sistema = " ".join(_texto(m) for m in mensagens if _tipo(m) == "system")
        if pedido.strip().lower().startswith("escreva a frase"):          # cutucada e toques do relógio
            return self._frase_do_relogio(sistema)
        depois = mensagens[ultima_humana + 1:]
        resultados = [m for m in depois if isinstance(m, ToolMessage)]
        humanas = [_texto(m) for m in mensagens if _tipo(m) in ("human", "user")]
        if resultados:
            return self._fechar(resultados, pedido)
        return self._decidir(pedido, humanas)

    def bind_tools(self, *a, **k):          # nunca usado (o agente usa o modelo direto sem bind_tools)
        return self

    # ------------------------------------------------------------ regras
    def _decidir(self, pedido: str, humanas: list[str]) -> AIMessage:
        p = pedido.lower()
        modelo = _modelo_citado(humanas)
        if any(x in p for x in ("desconto", "abaixa", "negocia", "faz por menos")):
            self.chamadas.append({"ferramenta": "acionar_handoff", "pedido": pedido})
            return _chamada("acionar_handoff", {"motivo": "negociacao", "resumo": f"Cliente pediu desconto: {pedido}"[:200]})
        if "foto" in p and modelo:
            self.chamadas.append({"ferramenta": "enviar_fotos", "modelo": modelo})
            return _chamada("enviar_fotos", {"modelo": modelo})
        if any(x in p for x in ("simula", "parcela", "financ")) and modelo:
            numeros = _numeros(pedido)
            entrada = next((n for n in numeros if n >= 1000), 10000.0)
            prazo = int(next((n for n in numeros if 6 <= n <= 72 and n != entrada), 48))
            valor = self.precos.get(modelo, 0)
            self.chamadas.append({"ferramenta": "simular_financiamento", "valor": valor, "entrada": entrada,
                                  "parcelas": prazo})
            return _chamada("simular_financiamento", {"valor_carro": valor, "entrada": entrada, "parcelas": prazo})
        if modelo:
            self.chamadas.append({"ferramenta": "consultar_estoque", "modelo": modelo})
            return _chamada("consultar_estoque", {"modelo": modelo})
        self.chamadas.append({"ferramenta": None, "pedido": pedido})
        return _resposta("Oi! Me conta qual carro você procura que eu vejo aqui no estoque.")

    def _fechar(self, resultados: list, pedido: str) -> AIMessage:
        texto = "\n".join(_texto(r) for r in resultados).strip()
        if texto.startswith("Handoff acionado"):       # a ferramenta dá a instrução; o Léo fala com o cliente
            return _resposta("Entendi! O pessoal da equipe vai falar com você por aqui sobre isso. "
                             "Enquanto isso, quer já deixar uma visita marcada para ver o carro de perto?")
        modelo = _modelo_citado([pedido, texto])
        if modelo:
            precos = [float(v.replace(".", "").replace(",", ".")) for v in re.findall(r"R\$\s*([\d.]+(?:,\d+)?)", texto)]
            if precos and modelo not in self.precos:
                self.precos[modelo] = precos[0]
        return _resposta(texto[:900] or "Certo.")

    def _frase_do_relogio(self, sistema: str) -> AIMessage:
        self.chamadas.append({"ferramenta": "relogio"})
        return _resposta("Ficou alguma dúvida sobre o carro? Posso te ajudar por aqui.")


def ler_texto_colado(loja_id, prompt: str) -> str:
    """No lugar da IA da importação por texto colado: lê linhas no formato de mensagem de lojista
    ("Onix LT 2020 prata, 48 mil km, R$ 72.900, manual"). Devolve o JSON que a IA devolveria."""
    import json
    from segmentos.veiculos.importacao import PROMPT_TEXTO
    texto = prompt[len(PROMPT_TEXTO):] if prompt.startswith(PROMPT_TEXTO) else prompt
    carros = []
    for linha in texto.splitlines():
        l = linha.strip(" -*•\t")
        m = re.search(r"(?i)\b(chevrolet|hyundai|toyota|honda|jeep|fiat|renault|volkswagen|vw)?\s*"
                      r"(onix|hb20|corolla|civic|compass|t-cross|kwid|gol|argo|renegade|polo|creta|toro|mobi)\b"
                      r"\s*([^\d,]*?)\s*(\d{4})", l)
        if not m:
            continue
        marca = {"vw": "Volkswagen"}.get((m.group(1) or "").lower(), (m.group(1) or "").title())
        modelo = m.group(2).upper() if m.group(2).lower() in ("hb20", "t-cross") else m.group(2).title()
        km = re.search(r"(?i)(\d[\d.]*)\s*(mil)?\s*km", l)
        preco = re.search(r"(?i)r\$\s*([\d.]+)", l)
        cor = re.search(r"(?i)\b(prata|preto|branco|vermelho|cinza|azul)\b", l)
        cambio = re.search(r"(?i)\b(manual|autom[aá]tico)\b", l)
        km_valor = km.group(0).strip() if km else ""          # "como está escrito" ("45 mil km")
        carros.append({"marca": marca, "modelo": modelo, "versao": (m.group(3) or "").strip(), "ano": m.group(4),
                       "km": km_valor, "preco": preco.group(0) if preco else "",
                       "cor": cor.group(1).lower() if cor else "",
                       "cambio": (cambio.group(1).lower().replace("á", "a") if cambio else "")})
    return json.dumps({"carros": carros}, ensure_ascii=False)
