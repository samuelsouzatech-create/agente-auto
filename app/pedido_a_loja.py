"""
M10 OB4: "O que pedir à loja antes da implantação". A lista que o operador imprime e leva à loja, e as colunas
que a importação de estoque aceita (as mesmas de app/importar_estoque, do ramo da loja), para o modelo de
planilha. Só texto e leitura; não grava nada.
"""
from __future__ import annotations

from app.importar_estoque import ImportacaoInvalida, _ramo
from app.chaves import exigir_loja

TITULO = "O que pedir à loja antes da implantação"
INTRODUCAO = ("Leve esta lista à primeira conversa com a loja. Com tudo em mãos, a implantação anda sem "
              "voltas. O que a loja não tiver ainda fica marcado para depois.")

SECOES = (
    ("Endereço e horário", (
        "Endereço completo, com ponto de referência.",
        "Horário de atendimento de cada dia da semana, incluindo sábado, domingo e feriados.",
        "Horário em que há alguém da equipe para assumir uma conversa.",
    )),
    ("Equipe", (
        "Nome e telefone de cada pessoa que vai atender pelo painel.",
        "Quem é o dono ou o gerente (quem decide e recebe os avisos).",
        "Quem pode registrar venda.",
    )),
    ("Financiamento", (
        "Taxa de juros ao mês que a loja usa para simular.",
        "Entrada mínima, em porcentagem do valor do carro (é o que o sistema aceita).",
        "Prazos aceitos (por exemplo 12, 24, 36, 48 e 60 meses).",
    )),
    ("Canais", (                                  # M10 OB5 (09/12/2026)
        "Número do WhatsApp da loja e se ele usa o app WhatsApp Business.",
        "Quem tem acesso à conta da Meta (Facebook) da loja.",
        "Instagram da loja e se é conta profissional.",
        "O celular da loja disponível no dia da implantação, para receber o código de confirmação.",
    )),
    ("Estoque", (
        "Planilha do estoque no modelo abaixo (uma linha por carro).",
        "Fotos de cada carro, boas e com luz do dia.",
    )),
    ("Políticas da loja", (
        "Como funciona a troca (aceita carro na troca? como avalia?).",
        "Garantia: quanto tempo e o que cobre.",
        "Documentos que o cliente precisa trazer para comprar e para financiar.",
        "Test-drive: quando pode, o que precisa levar e se precisa marcar.",
    )),
)


def o_que_pedir(loja_id: int) -> dict:
    loja_id = exigir_loja(loja_id)
    try:
        ramo = _ramo(loja_id)
        colunas = [{"coluna": c, "rotulo": r, "obrigatorio": campo in ramo.OBRIGATORIOS}
                   for c, campo, r in ramo.COLUNAS]
    except ImportacaoInvalida:
        colunas = []
    return {"titulo": TITULO, "introducao": INTRODUCAO,
            "secoes": [{"titulo": t, "itens": list(itens)} for t, itens in SECOES],
            "colunas": colunas}
