"""Ajudas dos cenários: operador, lojista, login pela tela."""
from __future__ import annotations

import banco

from tests_e2e.ambiente import SENHA


def criar_operador(nome: str, email: str) -> str:
    from app import autenticacao
    from app.ator import como
    with banco.como_sistema("bateria e2e: primeiro operador (como o scripts/criar_operador.py)"),             como("Bateria e2e (script)", "operador", "painel"):
        if not Sistema_existe(email):
            autenticacao.criar_usuario_com_login(None, nome, "operador", email, SENHA)
    return email


def Sistema_existe(email: str) -> bool:
    from tests_e2e.ambiente import Sistema
    return bool(Sistema.consulta("SELECT 1 FROM usuarios WHERE lower(email) = lower(?)", (email,)))


def entrar_operador(pagina, sistema, email: str, senha: str = SENHA) -> None:
    pagina.goto(sistema.operador.url + "/")
    pagina.get_by_label("E-mail").fill(email)
    pagina.get_by_label("Senha").fill(senha)
    pagina.get_by_role("button", name="Entrar").click()
    pagina.get_by_role("heading", name="Visão geral").wait_for()


def criar_pessoa_da_loja(loja_id: int, nome: str, papel: str, email: str, telegram: str | None = None) -> str:
    """Vendedor/gerente/dono COM login no painel da loja (como o convite faria) e, se dado, o Telegram dos avisos."""
    from app import autenticacao
    from app.ator import como
    from tests_e2e.ambiente import Sistema
    with banco.como_sistema("bateria e2e: pessoa da loja"), como("Bateria e2e (script)", "operador", "painel"):
        if not Sistema_existe(email):
            autenticacao.criar_usuario_com_login(loja_id, nome, papel, email, SENHA)
    if telegram:
        Sistema.executar("UPDATE usuarios SET contato_telegram = ? WHERE lower(email) = lower(?)", (telegram, email))
    return email


def entrar_lojista(pagina, sistema, email: str, senha: str = SENHA) -> None:
    pagina.goto(sistema.lojista.url + "/entrar")
    pagina.get_by_label("E-mail").fill(email)
    pagina.get_by_label("Senha").fill(senha)
    pagina.get_by_role("button", name="Entrar").click()
    pagina.wait_for_url(lambda u: "/entrar" not in u)


def configurar(loja_id: int, mudancas: dict) -> None:
    """Muda a configuração da loja pelo caminho oficial (salvar_config), como o operador."""
    from app.ator import como
    from app.lojas import salvar_config
    with banco.como_sistema("bateria e2e: preparar a loja"), como("Bateria e2e (script)", "operador", "painel"):
        salvar_config(loja_id, mudancas, "Bateria e2e")
