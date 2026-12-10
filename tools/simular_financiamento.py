"""Simulação de parcelas (Tabela Price), sempre como ESTIMATIVA.

Maratona 7, V1 (decisão do Samuel e do analista, 01/12/2026):
- só simula com a taxa que a LOJA cadastrou (Configuração > Financiamento). Sem ela, NÃO simula: devolve
  ao Léo a orientação de passar o pedido para a equipe (acionar_handoff). O padrão do produto nunca vira taxa.
- financiamento.prazo_maximo_meses (opcional): prazo maior é recusado (o Léo oferece o prazo máximo).
- financiamento.entrada_minima_pct (opcional, % do valor do carro): entrada abaixo dela simula, com aviso.
"""
from typing import Annotated

from langchain_core.tools import tool, InjectedToolArg

from tools.utils import formatar_brl

SEM_TAXA = ("Esta loja não tem a taxa cadastrada, então você NÃO faz a simulação: não diga taxa nem valor de "
            "parcela. Chame acionar_handoff com o pedido (valor do carro, entrada e parcelas que o cliente "
            "quer) e diga que o pessoal da equipe faz a simulação com ele. Depois ofereça um próximo passo "
            "(ficha do carro, fotos ou marcar uma visita).")


def taxa_da_loja(loja_id: int) -> float | None:
    """A taxa mensal que a LOJA cadastrou, ou None (o padrão do produto não conta)."""
    from app.lojas import LojaNaoEncontrada, carregar_loja, tem_valor_proprio   # import tardio: evita ciclo
    try:
        if not tem_valor_proprio(loja_id, "financiamento.taxa_mensal"):
            return None
        taxa = float(carregar_loja(loja_id).get("financiamento.taxa_mensal"))
    except (LojaNaoEncontrada, TypeError, ValueError):
        return None
    return taxa if taxa >= 0 else None


def _limites(loja_id: int) -> tuple[int | None, int | None]:
    """(prazo máximo em meses, entrada mínima em % do valor do carro), cada um None se a loja não definiu."""
    from app.lojas import LojaNaoEncontrada, carregar_loja
    try:
        loja = carregar_loja(loja_id)
    except LojaNaoEncontrada:
        return None, None
    prazo, entrada = loja.get("financiamento.prazo_maximo_meses"), loja.get("financiamento.entrada_minima_pct")
    return (int(prazo) if prazo else None), (int(entrada) if entrada else None)


def _percentual(taxa: float) -> str:
    return f"{taxa * 100:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "%"


@tool
def simular_financiamento(valor_carro: float, entrada: float, parcelas: int,
                          *, loja_id: Annotated[int, InjectedToolArg]) -> str:
    """Faz uma ESTIMATIVA de financiamento. Deixe claro ao cliente que é
    apenas uma simulação aproximada, e que as condições reais dependem de
    análise de crédito do banco (um vendedor acompanha a análise com o cliente).

    Parâmetros:
    - valor_carro: preço do carro
    - entrada: valor de entrada que o cliente pode dar
    - parcelas: número de parcelas (ex: 48)
    """
    if parcelas < 1 or valor_carro <= 0:
        return "Não consigo simular: informe um valor de carro válido e ao menos 1 parcela."
    if entrada >= valor_carro:
        return "A entrada cobre o valor total. Não é necessário financiamento."
    taxa = taxa_da_loja(loja_id)
    if taxa is None:
        return SEM_TAXA
    prazo_maximo, entrada_minima = _limites(loja_id)
    if prazo_maximo and parcelas > prazo_maximo:
        return (f"Não simulei: o prazo máximo desta loja é de {prazo_maximo} meses. Diga isso ao cliente "
                f"com naturalidade e ofereça simular em até {prazo_maximo}x.")

    valor_financiado = valor_carro - entrada
    if taxa == 0:
        parcela = valor_financiado / parcelas
    else:
        fator = (1 + taxa) ** parcelas          # Tabela Price
        parcela = valor_financiado * (taxa * fator) / (fator - 1)

    texto = (
        f"Estimativa (não é valor definitivo, depende de análise de crédito):\n"
        f"Valor do carro: {formatar_brl(valor_carro)}\n"
        f"Entrada: {formatar_brl(entrada)}\n"
        f"Valor financiado: {formatar_brl(valor_financiado)}\n"
        f"{parcelas}x de aproximadamente {formatar_brl(parcela)}\n"
        f"Taxa da loja usada: {_percentual(taxa)} ao mês."
    )
    if entrada_minima and entrada < valor_carro * entrada_minima / 100:
        texto += (f"\nAtenção: a entrada mínima desta loja é de {entrada_minima}% do valor do carro "
                  f"({formatar_brl(valor_carro * entrada_minima / 100)}). Avise o cliente que, com essa "
                  "entrada, a aprovação fica mais difícil, e que a equipe confirma as condições.")
    # M10 OB5 (item 4): a frase pronta, com valor financiado, taxa, prazo, parcela e o aviso. O Léo mostra sempre
    # a taxa (a guarda taxa_da_simulacao, em app/core/pos_processamento.py, confere).
    texto += f"\n{MARCA_FRASE_PRONTA} {frase_pronta(valor_financiado, taxa, parcelas, parcela)}"
    return texto


MARCA_FRASE_PRONTA = "Frase pronta para o cliente (use assim, sem tirar a taxa):"


def frase_pronta(valor_financiado: float, taxa: float, parcelas: int, parcela: float) -> str:
    return (f"Financiando {formatar_brl(valor_financiado)} em {parcelas} parcelas, com a taxa de {_percentual(taxa)} "
            f"ao mês, a parcela fica em torno de {formatar_brl(parcela)}. É uma estimativa: as condições de verdade "
            "dependem da análise de crédito.")


def frase_pronta_do_turno(conteudos) -> tuple[str, str] | None:
    """(frase pronta, taxa em texto) da ÚLTIMA simulação feita no turno, ou None."""
    achada = None
    for conteudo in conteudos:
        for linha in str(conteudo or "").splitlines():
            if linha.startswith(MARCA_FRASE_PRONTA):
                frase = linha[len(MARCA_FRASE_PRONTA):].strip()
                taxa = frase.split("com a taxa de ", 1)[1].split(" ao mês", 1)[0] if "com a taxa de " in frase else ""
                achada = (frase, taxa)
    return achada
