"""Fumaça: o ambiente isolado liga, o operador entra e as duas telas abrem."""
from tests_e2e.ajuda import criar_operador, entrar_operador


def test_operador_entra_e_ve_a_visao_geral(sistema, pagina):
    email = criar_operador("Operador Fumaca", "fumaca@exemplo.com")
    entrar_operador(pagina, sistema, email)
    assert pagina.get_by_role("heading", name="Visão geral").is_visible()


def test_tela_do_lojista_abre(sistema, pagina):
    pagina.goto(sistema.lojista.url + "/")
    pagina.wait_for_load_state("networkidle")
    assert pagina.title()
