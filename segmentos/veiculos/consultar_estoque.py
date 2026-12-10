from typing import Annotated
from langchain_core.tools import tool, InjectedToolArg
from segmentos.veiculos.categorias import categoria_do_modelo, categoria_pedida
from banco import conectar
from tools.utils import formatar_brl

FICHA_JUNTO_ATE = 3   # ES2 (Maratona 8): até quantos carros a ficha da loja vem junto na consulta


@tool
def consultar_estoque(marca: str = "", modelo: str = "", cor: str = "",
                      cambio: str = "", preco_max: float = 0, categoria: str = "",
                      *, loja_id: Annotated[int, InjectedToolArg]) -> str:
    """Consulta os carros DISPONÍVEIS no estoque da loja.
    Use esta ferramenta sempre que o cliente perguntar sobre carros,
    modelos, preços ou disponibilidade. NUNCA invente carros ou preços.

    Parâmetros (todos opcionais - preencha só os que o cliente mencionou):
    - marca: ex. "Honda", "Fiat"
    - modelo: ex. "Civic", "Onix"
    - cor: ex. "Branco", "Preto"
    - cambio: "Automático" ou "Manual"
    - preco_max: preço máximo que o cliente quer pagar (ex. 80000)
    - categoria: "SUV", "sedã", "hatch" ou "picape"
    """
    # L2: "SUV" no campo modelo também é pedido de categoria.
    if not categoria and categoria_pedida(modelo):
        categoria, modelo = modelo, ""
    pedida = categoria_pedida(categoria) if categoria else None
    if categoria and not pedida:
        return (f"Não sei filtrar pela categoria \"{categoria}\". Use SUV, sedã, hatch "
                "ou picape, ou consulte sem a categoria.")

    sql = "SELECT * FROM estoque WHERE loja_id = ? AND status = 'disponivel'"
    parametros = [loja_id]

    if marca:
        sql += " AND sem_acento(marca) LIKE sem_acento(?)"
        parametros.append(f"%{marca}%")
    if modelo:
        sql += " AND sem_acento(modelo) LIKE sem_acento(?)"
        parametros.append(f"%{modelo}%")
    if cor:
        sql += " AND sem_acento(cor) LIKE sem_acento(?)"
        parametros.append(f"%{cor}%")
    if cambio:
        sql += " AND sem_acento(cambio) LIKE sem_acento(?)"
        parametros.append(f"%{cambio}%")
    if preco_max and preco_max > 0:
        sql += " AND preco <= ?"
        parametros.append(preco_max)

    conexao = conectar()
    try:
        carros = conexao.execute(sql, parametros).fetchall()
    finally:
        conexao.close()

    if pedida:
        sem_categoria = sum(1 for c in carros if categoria_do_modelo(c["modelo"]) is None)
        carros = [c for c in carros if categoria_do_modelo(c["modelo"]) == pedida]
        if not carros:
            texto = f"Nenhum carro da categoria {pedida} encontrado no estoque."
            if sem_categoria:
                texto += (f" Há {sem_categoria} carro(s) que não sei classificar: consulte "
                          "sem a categoria antes de dizer ao cliente que não tem.")
            return texto

    if not carros:
        return "Nenhum carro disponível encontrado com esses critérios."

    # ES2 (Maratona 8): com poucos carros, a ficha preenchida pela loja vem junto (laudo, IPVA, versão...);
    # com mais, só o aviso de que ela existe. O que não está na ficha, o assistente não sabe.
    from app.estoque import ler_ficha
    from segmentos.veiculos.ficha import linhas_para_o_assistente
    linhas, tem_ficha, sem_ficha = [], False, []
    for c in carros:
        km_formatado = f"{c['km']:,}".replace(",", ".")
        linhas.append(
            f"ID {c['id']}: {c['marca']} {c['modelo']} {c['ano']}, "
            f"{c['cor']}, {c['cambio']}, {km_formatado} km, "
            f"{formatar_brl(c['preco'])}"
        )
        da_ficha = linhas_para_o_assistente(ler_ficha(dict(c), loja_id=loja_id))
        if da_ficha and len(carros) <= FICHA_JUNTO_ATE:
            linhas.extend("  " + linha for linha in da_ficha)
        elif not da_ficha:
            sem_ficha.append(str(c["id"]))
        tem_ficha = tem_ficha or bool(da_ficha)
    if tem_ficha and len(carros) > FICHA_JUNTO_ATE:
        linhas.append("Há ficha da loja (laudo, IPVA, versão, opcionais): use detalhes_veiculo com o ID do carro.")
    if sem_ficha:                     # M10 OB5 (item 5): sem ficha cadastrada, não oferecer "ficha técnica"
        quais = "este carro" if len(carros) == 1 else "os carros de ID " + ", ".join(sem_ficha)
        linhas.append(f"Sem ficha técnica cadastrada pela loja para {quais}: não ofereça ficha técnica.")
    return "Carros disponíveis:\n" + "\n".join(linhas)
