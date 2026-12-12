"""
M10 OB4: "O que pedir à loja antes da implantação". A lista que o operador imprime e leva à loja, e as colunas
que a importação de estoque aceita (as mesmas de app/importar_estoque, do ramo da loja), para o modelo de
planilha. Só texto e leitura; não grava nada.
"""
from __future__ import annotations

from app.importar_estoque import ImportacaoInvalida, _ramo
from app.chaves import exigir_loja

TITULO = "O que pedir à loja antes da implantação"
# Correções 1 (B10): o texto é o do item 9 de docs/ficha_da_loja.md (o que a loja recebe pelo WhatsApp). Saiu o que o
# sistema não guarda: "quem pode registrar venda", a lista de "prazos aceitos" e o horário de feriados. As colunas
# da planilha vêm do ramo da loja (abaixo), por isso o item do estoque aponta para o modelo.
INTRODUCAO = ("Para colocar o assistente da loja no ar, estas são as informações que a loja precisa mandar. "
              "O que está marcado (opcional) pode ficar para depois.")

SECOES = (
    ("Sobre a loja", (
        "Nome da loja como vocês querem que apareça.",
        "Endereço completo, com bairro e um ponto de referência.",
        "Cidade.",
    )),
    ("Horário da equipe", (
        "Horário em que tem gente da loja para atender, dia por dia. Exemplo: \"segunda a sexta 8h às 18h, "
        "sábado 8h às 13h, domingo fechado\". O assistente responde os clientes a qualquer hora; esse horário é o "
        "de vocês assumirem a conversa.",
    )),
    ("Financiamento", (
        "Taxa de juros ao mês que vocês usam para simular. Exemplo: 1,99% ao mês. Sem ela, o assistente não faz "
        "simulação e passa o cliente para vocês.",
        "(opcional) Entrada mínima, em % do valor do carro. Exemplo: 20%.",
        "(opcional) Prazo máximo em meses. Exemplo: 60 meses.",
    )),
    ("Troca", (
        "Vocês aceitam carro na troca? Sim ou não.",
        "(opcional) Como funciona a avaliação do carro da troca.",
    )),
    ("Regras da loja (o assistente explica isso aos clientes)", (
        "Garantia: quanto tempo e o que cobre.",
        "Documentos que o cliente precisa trazer para comprar à vista e para financiar.",
        "Test-drive: quando pode, o que precisa levar e se precisa marcar.",
        "(opcional) Formas de pagamento e bancos com que trabalham.",
    )),
    ("Equipe (para cada pessoa que vai atender os clientes)", (
        "Nome.",
        "Função: dono, gerente ou vendedor.",
        "Celular com WhatsApp.",
        "Se tem o Telegram instalado. Pelo menos uma pessoa precisa ter: é por ele que chega o aviso de \"cliente "
        "esperando\". Depois cada um recebe um link para tocar em \"Começar\".",
        "(opcional) E-mail, para quem vai entrar no painel da loja.",
    )),
    ("Estoque (mandar em anexo)", (
        "Planilha com o estoque disponível, uma linha por item, com as colunas do modelo abaixo. Pode ser Excel ou "
        "CSV. O preço é o valor cheio, sem centavos: 69900 (não 69,9).",
        "Fotos de cada item, boas e com luz do dia. No nome de cada foto, o código e a ordem: A101-1.jpg, "
        "A101-2.jpg, A101-3.jpg. A foto 1 é a capa. Até 20 fotos por item.",
    )),
    ("WhatsApp e Instagram da loja", (
        "Número do WhatsApp da loja e se ele usa o app WhatsApp Business.",
        "Quem tem acesso à conta do Facebook (Meta) da loja.",
        "(opcional) Instagram da loja e se é conta profissional.",
        "Ter o celular da loja por perto no dia da ligação, para receber um código de confirmação.",
    )),
    ("Clientes antigos (opcional)", (
        "Se quiserem que o assistente reconheça clientes antigos: planilha (Excel ou CSV) com nome, celular, carro "
        "comprado, data da compra, forma de pagamento (à vista ou financiado) e número de parcelas. O celular só "
        "com números ou no formato (81) 99999-8888.",
        "Confirmar que esses clientes autorizaram a loja a mandar mensagem.",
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
