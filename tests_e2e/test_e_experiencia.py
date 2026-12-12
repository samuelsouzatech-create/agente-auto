"""Cenário (e): a Experiência de 14 dias na loja do cenário (a), pela tela do operador.
- Avisos ao operador: 3 dias antes, 1 dia antes, último dia e vencida (relógio controlado), cada um uma vez só.
- 2º toque DESLIGADO na experiência: com a loja em experiência ele não sai; convertida, o MESMO toque sai.
- Prorrogar, converter e encerrar pela tela: cada escolha vai para o Registro.
- O relatório mostra os números exatos do que aconteceu nos cenários b e c (hoje)."""
from __future__ import annotations

import re
from datetime import timedelta

import pytest

import banco
from app.ator import como
from tests_e2e.ajuda import criar_operador, entrar_operador
from tests_e2e.ambiente import agora_utc, como_o_relogio
from tests_e2e.test_a_implantacao import ESTADO

OPERADOR_CHAT = "700000999"


def _avisos_operador(s):
    return [a["texto"] for a in s.avisos if a["chat"] == OPERADOR_CHAT]


def _escolher(pagina, botao: str, janela: str, preencher=None):
    pagina.get_by_role("button", name=botao, exact=True).click()
    j = pagina.get_by_role("dialog", name=janela)
    if preencher:
        preencher(j)
    j.get_by_role("button", name=botao.split()[0], exact=True).click()
    j.wait_for(state="hidden")


def test_e_experiencia(sistema, pagina):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    entrar_operador(pagina, s, criar_operador("Operador Implantacao", "implantacao@exemplo.com"))
    pagina.goto(f"{s.operador.url}/lojas/{loja}/experiencia")
    # Correções 1 (B4): um lugar só para começar a experiência (o "Colocar no ar" da implantação); aqui a página só
    # mostra e leva até lá. A loja do cenário (a) entrou "já como cliente"; a experiência começa pelo caminho do
    # servidor (o mesmo que o "Colocar no ar" chama), só para este cenário.
    pagina.get_by_text("Esta loja não está em período de experiência.").wait_for()
    assert pagina.get_by_role("button", name="Começar hoje").count() == 0
    assert pagina.get_by_role("link", name="Ir para a implantação").is_visible()
    from app import experiencia as _exp
    with banco.como_sistema("e2e: começar a experiência"), como("Operador Implantacao", "operador", "painel"):
        _exp.iniciar(loja)
    pagina.reload()
    pagina.get_by_role("button", name="Converter em cliente").wait_for()
    # M10 OB1: meio-dia de HOJE no fuso da loja (antes: agora + 1 h, que virava o dia depois das 23:00 e o aviso
    # de "3 dias" saía um dia antes do esperado)
    from zoneinfo import ZoneInfo
    local = agora_utc().astimezone(ZoneInfo("America/Recife"))
    inicio = local.replace(hour=11, minute=0, second=0, microsecond=0)

    # --- avisos 3d / 1d / último dia / vencida (14 dias: último dia = início + 13)
    from app import experiencia
    for dia, esperado in ((9, 0), (10, 1), (11, 1), (12, 2), (13, 3), (14, 4), (15, 4)):
        como_o_relogio(experiencia.verificar_alertas, inicio + timedelta(days=dia, hours=1))
        assert len(_avisos_operador(s)) == esperado, (dia, _avisos_operador(s))
    textos = _avisos_operador(s)
    print("\n[e] avisos ->", textos)
    assert "Faltam 3 dias" in textos[0] or "3 dias" in textos[0], textos
    assert "vencida" in textos[3].lower(), textos

    # --- 2º toque desligado na experiência (o cliente da manhã do cenário d já teve o 1º toque)
    from app.jobs.remarketing import rodar_remarketing
    manha = "5581988880401"
    t1 = s.consulta("SELECT COALESCE(enviado_em, criado_em) AS q FROM remarketing_envios WHERE loja_id = ? "
                    "AND lead_id = ? AND toque = 1 AND estado = 'enviado'", (loja, manha))
    if not t1:
        pytest.skip("depende do cenário (d)")
    from app.relogio import do_banco
    from app import templates
    with banco.como_sistema("e2e: a Meta aprovou os modelos"), como("Bateria e2e (script)", "operador", "painel"):
        for nome in templates.modelos_da_loja(loja):      # fora da janela de 24 h, o 2º toque vai por modelo
            templates.registrar_status(loja, nome, "aprovado")
    hora_do_2 = do_banco(t1[0]["q"]) + timedelta(hours=49)
    como_o_relogio(rodar_remarketing, hora_do_2, envio_real=True, pausa_s=0, lojas=[loja])
    segundo = "SELECT COUNT(*) AS n FROM remarketing_envios WHERE loja_id = ? AND lead_id = ? AND toque = 2 AND estado = 'enviado'"
    assert s.consulta(segundo, (loja, manha))[0]["n"] == 0, "2º toque saiu durante a experiência"
    assert not s.consulta("SELECT 1 FROM remarketing_envios WHERE loja_id = ? AND lead_id = ? AND toque = 2",
                          (loja, manha)), "na experiência o 2º toque nem é tentado"

    # --- relatório: números exatos (hoje: os clientes dos cenários b e c escreveram; 1 chamado, atendido)
    pagina.get_by_role("tab", name="Relatório").click()
    pagina.get_by_role("heading", name=re.compile("Relatório da experiência")).wait_for()
    corpo = pagina.locator("main").inner_text()
    print("[e] relatório ->", corpo[:1500])
    from app.experiencia_relatorio import relatorio
    with banco.como_sistema("e2e"):
        r = relatorio(loja)
    numeros = {n["rotulo"]: n for n in r["numeros"]}
    print("[e] números ->", {k: (v["valor"], v["texto"]) for k, v in numeros.items()})
    for n in r["numeros"]:
        assert n["texto"] in corpo, n                     # a tela mostra exatamente o que o banco diz
    ESTADO["relatorio_e"] = numeros

    # --- prorrogar, converter (pela tela) -> o 2º toque passa a sair; reiniciar e encerrar
    pagina.get_by_role("tab", name="Situação").click()
    _escolher(pagina, "Prorrogar", "Prorrogar a experiência", lambda j: j.get_by_label("Dias a mais").fill("5"))
    _escolher(pagina, "Converter em cliente", "Converter em cliente")
    como_o_relogio(rodar_remarketing, hora_do_2, envio_real=True, pausa_s=0, lojas=[loja])
    assert s.consulta(segundo, (loja, manha))[0]["n"] == 1, "convertida, o 2º toque deveria sair"
    assert any(m.startswith("[modelo]") for m in s.enviados_whatsapp(manha)), "o modelo não saiu pela Meta falsa"
    acoes = [l["acao"] for l in s.consulta("SELECT acao FROM registro_acoes WHERE loja_id = ? AND acao LIKE 'experiencia_%' "
                                           "ORDER BY id", (loja,))]
    assert acoes == ["experiencia_iniciar", "experiencia_prorrogar", "experiencia_converter"], acoes
    # M10 OB5 (item 7): uma experiência por loja. A tela diz e o servidor recusa começar outra.
    pagina.get_by_text("Não dá para começar outro").wait_for()
    assert pagina.get_by_role("button", name="Começar hoje").count() == 0
    from app.experiencia import ExperienciaInvalida
    with banco.como_sistema("e2e"), como("Operador Implantacao", "operador", "painel"):
        with pytest.raises(ExperienciaInvalida, match="já teve o período de experiência"):
            experiencia.iniciar(loja)
    pagina.goto(f"{s.operador.url}/lojas/{loja}/registro")
    for rotulo in ("Começou a experiência", "Prorrogou a experiência", "Converteu a experiência em cliente"):
        pagina.get_by_text(rotulo).filter(visible=True).first.wait_for()

    # --- encerrar: numa outra loja (a do texto colado, do cenário a2; sem ela, uma loja nova só para isto)
    achada = s.consulta("SELECT id FROM lojas WHERE nome = 'Loja E2E Texto Colado'")
    from app.estado_loja import colocar_no_ar
    from app.lojas import criar_loja
    with banco.como_sistema("e2e: preparar"), como("Bateria e2e (script)", "operador", "painel"):
        outra = achada[0]["id"] if achada else criar_loja("Loja E2E Encerrar")
        colocar_no_ar(outra)
    with banco.como_sistema("e2e: começar a experiência"), como("Bateria e2e (script)", "operador", "painel"):
        _exp.iniciar(outra)                                   # Correções 1 (B4): ver o começo do cenário
    pagina.goto(f"{s.operador.url}/lojas/{outra}/experiencia")
    pagina.get_by_role("button", name="Encerrar", exact=True).wait_for()
    daqui = (agora_utc() + timedelta(days=30)).astimezone(__import__("zoneinfo").ZoneInfo("America/Recife"))

    def _quando(j):
        j.get_by_label("Dia para desligar").fill(daqui.strftime("%Y-%m-%d"))
        j.get_by_label("Hora para desligar").fill("18:00")
    _escolher(pagina, "Encerrar", "Encerrar a experiência", _quando)
    pagina.get_by_text("O atendimento desliga em").wait_for()
    acoes = [l["acao"] for l in s.consulta("SELECT acao FROM registro_acoes WHERE loja_id = ? AND acao LIKE 'experiencia_%' "
                                           "ORDER BY id", (outra,))]
    assert acoes == ["experiencia_iniciar", "experiencia_encerrar"], acoes
    from app import pausa
    with banco.como_sistema("e2e"):
        assert pausa.pausado(outra), "encerrar tem de pausar os envios na hora"
    pagina.goto(f"{s.operador.url}/lojas/{outra}/registro")
    pagina.get_by_text("Encerrou a experiência").filter(visible=True).first.wait_for()
