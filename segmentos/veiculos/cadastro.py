"""
Cadastro do item do ramo VEÍCULOS para as telas (Maratona 9, decisão D6): os campos do formulário de um carro
(além da situação e das fotos, que são do motor), com rótulo, tipo e opções. O painel do operador em React lê
daqui pela API (app.segmentos.gancho), e o motor não precisa saber palavra de carro.
Os nomes dos campos são as colunas da tabela do estoque (app/estoque.CAMPOS_DO_CARRO).
"""
from app.estoque import OPCOES_CAMBIO

ITEM = ("carro", "carros")          # singular e plural, para os textos da tela
# (campo, rótulo, tipo, opções, obrigatório). Tipos: texto, inteiro, dinheiro, opcao.
CAMPOS = (
    ("marca", "Marca", "texto", (), True),
    ("modelo", "Modelo", "texto", (), True),
    ("ano", "Ano", "inteiro", (), True),
    ("km", "Km", "inteiro", (), True),
    ("cor", "Cor", "texto", (), True),
    ("cambio", "Câmbio", "opcao", tuple(OPCOES_CAMBIO), True),
    ("preco", "Preço (R$)", "dinheiro", (), True),
)
VAZIO = {"marca": "", "modelo": "", "ano": 2020, "km": 0, "cor": "", "cambio": OPCOES_CAMBIO[0], "preco": 0.0}
