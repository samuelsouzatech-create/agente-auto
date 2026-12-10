"""Cenário (i), SE6: o operador muda o limite de respostas por cliente PELA TELA (Configuração > Plano e limites >
Avançado) e o novo valor vale na hora: com limite 2 por hora, a 3ª mensagem do cliente recebe o texto fixo, sem IA,
e a equipe ganha o chamado "limite de mensagens". Depois o operador volta ao padrão do produto pela tela."""
from __future__ import annotations

import re

import pytest

from tests_e2e.ajuda import criar_operador, entrar_operador
from tests_e2e.test_a_implantacao import ESTADO, NUMERO_DA_LOJA, _form, _salvar

CLIENTE = "5581988880909"
CAMPO = re.compile(r"^Respostas do assistente por cliente, por hora")
TEXTO_LIMITE = "Vou pedir para a equipe continuar com você por aqui."


def test_i_operador_muda_o_limite_por_cliente_pela_tela_e_vale(sistema, pagina):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    email = criar_operador("Operador Limite", "operador.limite@exemplo.com")
    entrar_operador(pagina, s, email)
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/plano")
    form = _form(pagina, "Salvar Plano e limites")
    form.get_by_text(re.compile(r"^Avançado")).first.click()              # o grupo Avançado abre
    form.get_by_label(CAMPO).fill("2")
    _salvar(pagina, "Salvar Plano e limites")
    pagina.reload()
    form = _form(pagina, "Salvar Plano e limites")
    form.get_by_text(re.compile(r"^Avançado")).first.click()
    assert form.get_by_label(CAMPO).input_value() == "2"
    assert form.get_by_text("Personalizado").first.is_visible()

    respostas = [s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, texto, nome="Lia Limite")
                 for texto in ("Oi, tem Compass?", "E Onix?", "E HB20?")]
    print("\n[i] respostas ->", respostas)
    assert respostas[0] and respostas[1] and TEXTO_LIMITE not in " ".join(respostas[0] + respostas[1])
    assert respostas[2] == [TEXTO_LIMITE], respostas[2]
    chamado = s.consulta("SELECT motivo FROM handoffs WHERE loja_id = ? AND lead_id = ?", (loja, CLIENTE))
    assert chamado and chamado[0]["motivo"] == "limite de mensagens", chamado
    falas = s.consulta("SELECT conteudo FROM mensagens WHERE loja_id = ? AND lead_id = ? AND direcao = 'cliente'",
                       (loja, CLIENTE))
    assert [f["conteudo"] for f in falas][-1] == "E HB20?"               # a fala continua gravada

    # volta ao padrão do produto pela tela
    pagina.reload()
    form = _form(pagina, "Salvar Plano e limites")
    form.get_by_text(re.compile(r"^Avançado")).first.click()
    form.get_by_role("button", name="Voltar ao padrão do produto").first.click()
    assert form.get_by_label(CAMPO).input_value() == "30"
    _salvar(pagina, "Salvar Plano e limites")
    import banco
    from app.lojas import carregar_loja
    with banco.como_sistema("e2e: conferir"):
        assert carregar_loja(loja).get("custos.respostas_cliente_hora") == 30
