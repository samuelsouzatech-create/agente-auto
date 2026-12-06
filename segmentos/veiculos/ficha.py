"""
Ficha completa do carro (ES2, Maratona 8): campos OPCIONAIS do ramo de veículos.

O motor (app/estoque.py: salvar_ficha / ler_ficha) guarda a ficha em estoque.ficha (JSON) sem saber o que
cada campo é; o que é de carro mora AQUI: os campos, a validação, as linhas que o assistente lê na
ferramenta detalhes_veiculo e a regra "laudo e IPVA respondidos pela ficha não abrem chamado".
O final da placa já é coluna do estoque (migração 30): a ficha o mostra e grava lá.

O prompt do assistente NÃO muda: a ficha chega a ele só pela resposta da ferramenta.
"""
from __future__ import annotations

import re
import unicodedata

COMBUSTIVEIS = ("Flex", "Gasolina", "Etanol", "Diesel", "Híbrido", "Elétrico")
# campo, rótulo, tipo (texto, texto_longo, opcao, inteiro, sim_nao)
CAMPOS = (
    ("versao", "Versão", "texto"),
    ("motor", "Motor", "texto"),
    ("combustivel", "Combustível", "opcao"),
    ("portas", "Portas", "inteiro"),
    ("opcionais", "Opcionais", "texto_longo"),
    ("final_placa", "Final da placa", "texto"),
    ("laudo_cautelar", "Laudo cautelar", "sim_nao"),
    ("ipva_pago", "IPVA pago", "sim_nao"),
    ("observacoes", "Observações", "texto_longo"),
)
NOMES = tuple(c for c, _, _ in CAMPOS)
OPCOES = {"combustivel": COMBUSTIVEIS}
ROTULOS = {c: r for c, r, _ in CAMPOS}
COLUNAS_PROPRIAS = ("final_placa",)          # ficam em coluna do estoque, não no JSON da ficha
MAX_TEXTO, MAX_LONGO = 60, 500


def _sem_acento(texto) -> str:
    t = unicodedata.normalize("NFD", str(texto or "")).lower()
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def validar(dados: dict) -> tuple[dict, dict]:
    """(ficha limpa, erros por campo). Campo vazio = None (não preenchido). Campo desconhecido = erro."""
    limpa, erros = {}, {}
    for nome in dados or {}:
        if nome not in NOMES:
            erros[nome] = "Campo desconhecido."
    for nome, rotulo, tipo in CAMPOS:
        valor = (dados or {}).get(nome)
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            limpa[nome] = None
            continue
        if tipo == "sim_nao":
            if isinstance(valor, bool):
                limpa[nome] = valor
            elif _sem_acento(valor).strip() in ("sim", "s", "true", "1"):
                limpa[nome] = True
            elif _sem_acento(valor).strip() in ("nao", "n", "false", "0"):
                limpa[nome] = False
            else:
                erros[nome] = "Use sim ou não."
        elif tipo == "inteiro":
            try:
                numero = int(str(valor).strip())
            except ValueError:
                erros[nome] = "Use um número."
                continue
            if not 1 <= numero <= 9:
                erros[nome] = "Entre 1 e 9."
            limpa[nome] = numero
        elif tipo == "opcao":
            achou = next((o for o in COMBUSTIVEIS if _sem_acento(o) == _sem_acento(valor).strip()), None)
            if achou is None:
                erros[nome] = "Escolha " + ", ".join(COMBUSTIVEIS) + "."
            limpa[nome] = achou
        else:
            texto = " ".join(str(valor).split())
            limite = MAX_LONGO if tipo == "texto_longo" else MAX_TEXTO
            if nome == "final_placa":
                texto = re.sub(r"[^0-9A-Za-z]", "", texto)[-1:].upper()
                if not texto:
                    erros[nome] = "Use o último número ou letra da placa."
            elif len(texto) > limite:
                erros[nome] = f"No máximo {limite} caracteres."
            limpa[nome] = texto[:limite] or None
    return limpa, erros


def linhas_para_o_assistente(ficha: dict) -> list[str]:
    """As linhas da ficha que a ferramenta detalhes_veiculo devolve (só o que está preenchido)."""
    linhas = []
    for nome, rotulo, tipo in CAMPOS:
        valor = (ficha or {}).get(nome)
        if valor is None or valor == "":
            continue
        if nome == "laudo_cautelar":
            linhas.append("Laudo cautelar: " + ("sim, o carro tem laudo cautelar aprovado" if valor
                                                 else "não, o carro não tem laudo cautelar"))
        elif nome == "ipva_pago":
            linhas.append("IPVA: " + ("pago" if valor else "não está pago"))
        elif nome == "portas":
            linhas.append(f"Portas: {valor}")
        else:
            linhas.append(f"{rotulo}: {valor}")
    return linhas


# Assunto do cliente -> o começo da linha da ficha que responde (na resposta da ferramenta).
_RESPONDE = {"laudo": "Laudo cautelar:", "cautelar": "Laudo cautelar:", "IPVA": "IPVA:"}


def assunto_na_ficha(assunto: str | None, mensagens) -> bool:
    """O assunto que abriria chamado (laudo, cautelar, IPVA) foi respondido pela FICHA nesta conversa?
    Vale só se uma ferramenta devolveu a linha da ficha (o assistente leu o dado da loja)."""
    marca = _RESPONDE.get(assunto or "")
    if not marca:
        return False
    for m in mensagens or []:
        if getattr(m, "type", "") == "tool" and marca in str(getattr(m, "content", "") or ""):
            return True
    return False
