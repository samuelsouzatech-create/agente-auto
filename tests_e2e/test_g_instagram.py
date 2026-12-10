"""Cenário (g): Instagram com a Meta falsa (HTTP de verdade em 127.0.0.1). O operador liga o canal pela tela;
comentário no post do Corolla -> mensagem privada citando o carro (sem preço) -> o cliente responde no direct ->
passa o telefone -> escreve no WhatsApp da loja -> o painel do cliente mostra UM cliente com os dois canais."""
from __future__ import annotations

import time

import pytest

from tests_e2e.ajuda import configurar, criar_operador, entrar_lojista, entrar_operador
from tests_e2e.test_a_implantacao import ESTADO, NUMERO_DA_LOJA

CONTA, POST, COMENTARIO, PESSOA = "17841400000000101", "18100000000000101", "18000000000000101", "9100000000000101"
TELEFONE = "5581988880707"


def _comentario(texto: str) -> dict:
    return {"object": "instagram", "entry": [{"id": CONTA, "time": int(time.time()), "changes": [{"field": "comments",
            "value": {"id": COMENTARIO, "from": {"id": PESSOA, "username": "cliente_e2e"}, "text": texto,
                      "media": {"id": POST, "media_product_type": "FEED"}}}]}]}


def _direct(texto: str) -> dict:
    return {"object": "instagram", "entry": [{"id": CONTA, "time": int(time.time() * 1000), "messaging": [{
        "sender": {"id": PESSOA}, "recipient": {"id": CONTA}, "timestamp": int(time.time() * 1000),
        "message": {"mid": f"mid-e2e-{time.time_ns()}", "text": texto}}]}]}


def test_g_instagram_comentario_direct_e_cliente_unico(sistema, pagina, navegador):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    entrar_operador(pagina, s, criar_operador("Operador Implantacao", "implantacao@exemplo.com"))
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/canais")
    pagina.get_by_role("button", name="Ligar canal").click()
    pagina.get_by_label("Tipo de canal").select_option("instagram")
    pagina.get_by_label("Identificador do canal").fill(CONTA)
    pagina.get_by_role("button", name="Ligar", exact=True).click()
    pagina.locator("li").filter(has_text="Instagram").get_by_role("button", name="Colar a chave (token)").click()
    pagina.get_by_role("dialog", name="Colar a chave (token): Instagram").wait_for()
    pagina.get_by_label("Chave (token) do canal").fill("IGtokenFalsoDaBateriaE2E")
    pagina.get_by_role("button", name="Guardar no cofre").click()
    pagina.get_by_text("Chave (token) guardada no cofre").wait_for()
    configurar(loja, {"modulos.instagram": True, "instagram.responder_comentarios": True,
                      "instagram.palavras_comentario": ["valor", "tem", "quero"], "instagram.resposta_publica": True,
                      "instagram.whatsapp_da_loja": "81 99000-0101"})
    s.meta.legendas[POST] = "Toyota Corolla 2019 automático, revisado. Chama no direct!"

    # 1. comentário -> privada citando o carro, sem preço; resposta pública curta
    s.instagram_evento(_comentario("Qual o valor?"))
    s.esperar(lambda: s.ig_privadas(), descricao="mensagem privada do comentário")
    privada = s.ig_privadas()[0]["corpo"]
    print("\n[g] privada ->", privada)
    assert privada["recipient"] == {"comment_id": COMENTARIO}
    assert "Corolla" in privada["message"]["text"] and "R$" not in privada["message"]["text"]

    # 2. o cliente responde no direct: o Léo sabe do carro do post
    antes = len(s.ig_textos())
    s.instagram_evento(_direct("quero sim"))
    s.esperar(lambda: len(s.ig_textos()) > antes, descricao="resposta no direct")
    time.sleep(4)                                                     # as bolhas seguintes da mesma resposta
    if s.llm is not None:                                             # modelo falso: o que ele recebeu
        assert "Corolla" in s.llm.ultimo_contexto, "o Léo não recebeu o carro do post"
    else:                                                             # --ia-real (M10 OB5): o que o Léo respondeu
        assert "Corolla" in " ".join(s.ig_textos()[antes:]), "o Léo não falou do carro do post"

    # 3. pede o WhatsApp e passa o telefone: o link da loja vai junto
    s.instagram_evento(_direct("pode me chamar no zap? meu número é (81) 98888-0707"))
    s.esperar(lambda: s.consulta("SELECT telefone FROM leads WHERE loja_id = ? AND lead_id = ?",
                                 (loja, f"ig:{PESSOA}")) == [{"telefone": TELEFONE}], timeout=60,
              descricao="telefone do cliente gravado")
    assert any("wa.me/5581990000101" in t for t in s.ig_textos()), "o link do WhatsApp da loja não foi"

    # 4. escreve no WhatsApp da loja, do telefone que passou
    r = s.cliente_escreve(NUMERO_DA_LOJA, TELEFONE, "oi, sou eu do instagram", nome="Cliente do Insta")
    assert r, "o WhatsApp não respondeu"

    # 5. painel do cliente: UM cliente, os dois canais (API e tela)
    ctx = navegador.new_context(viewport={"width": 1280, "height": 900}, locale="pt-BR")
    p = ctx.new_page()
    entrar_lojista(p, s, "gina@exemplo.com")
    itens = p.request.get(f"{s.lojista.url}/api/v1/leads").json()["itens"]
    meus = [i for i in itens if i["lead"] in (f"ig:{PESSOA}", TELEFONE)]
    print("[g] leads ->", meus)
    assert len(meus) == 1 and meus[0]["canais"] == ["Instagram", "WhatsApp"], meus
    p.goto(f"{s.lojista.url}/conversas/ig:{PESSOA}")
    p.get_by_text("oi, sou eu do instagram").first.wait_for()
    p.get_by_text("quero sim").first.wait_for()
    ctx.close()
