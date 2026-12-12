"""Cenário (j), Correções 1 (B12): três consertos pela tela de verdade, numa loja própria (não depende dos outros).

1. Fotos em massa com DUPLO CLIQUE no "Enviar as fotos": as fotos entram uma vez só; a mensagem conta o envio
   ("2 fotos adicionadas a 2 carros"); o "Desfazer" do Estoque tira o envio inteiro (conferido no BANCO).
2. Equipe: "Descobrir o Telegram" mostra o passo a passo; a pessoa toca em Começar (o bot de avisos recebe o
   código) e a tela se atualiza SOZINHA, sem recarregar; o item Equipe da implantação fica verde, com o porquê.
3. "Tratar como cliente durante o teste": o número de teste que é de alguém da equipe conversa como equipe (nada
   vira conversa de cliente); ligada a opção na tela, a mesma pessoa vira cliente (a conversa aparece); o Registro
   guarda o "ligou".
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import banco
from tests_e2e import dados
from tests_e2e.ajuda import criar_operador, entrar_operador

NUMERO_DA_LOJA = "5581900000909"      # phone_number_id falso desta loja na Meta falsa
EQUIPE_ZAP = "5581988880909"          # o WhatsApp da gerente, que também é número de teste
EQUIPE_TELEGRAM = "700000909"
CAPTURAS = Path(__file__).resolve().parents[1] / "docs" / "capturas_correcoes1"   # telas mudadas, dados fictícios


def _foto_da_tela(pagina, nome: str) -> None:
    CAPTURAS.mkdir(parents=True, exist_ok=True)
    pagina.wait_for_timeout(300)
    # nunca deixa chave de link visível na captura (link de senha e código do Telegram viram •••)
    pagina.locator("code").evaluate_all(
        "els => els.forEach(e => { e.textContent = e.textContent.replace(/(token=|start=)[^\\s]+/g, '$1•••'); })")
    pagina.screenshot(path=str(CAPTURAS / f"{nome}.png"), full_page=True)


def _preparar_loja() -> tuple[int, int, int]:
    from app import cofre, estoque
    from app.ator import como
    from app.canais import cadastrar_canal
    from app.estado_loja import cadastrar_numero_de_teste
    from app.lojas import criar_loja
    from app.usuarios import criar_usuario
    with banco.como_sistema("e2e (j): preparar"), como("Bateria e2e (script)", "operador", "painel"):
        loja = criar_loja("Loja E2E Correcoes", "veiculos")
        cadastrar_canal(loja, "whatsapp", NUMERO_DA_LOJA, "")
        cofre.guardar_token(loja, "whatsapp", NUMERO_DA_LOJA, "EAAtokenFalsoDaBateriaE2Ej")
        cadastrar_numero_de_teste(loja, "whatsapp", EQUIPE_ZAP, "Celular da Gina")
        criar_usuario(loja, "Gina Gerente", "gestor", "", EQUIPE_ZAP)
        carros = [estoque.adicionar_carro("Fiat", m, 2021, 30000, "Branco", "Manual", 70000.0, "disponivel", "",
                                          loja_id=loja) for m in ("Argo Drive", "Mobi Like")]
    for carro, codigo in zip(carros, ("J1", "J2")):
        banco_executar("UPDATE estoque SET codigo_loja = ? WHERE id = ?", (codigo, carro))
    return loja, carros[0], carros[1]


def banco_executar(sql, args=()):
    from tests_e2e.ambiente import Sistema
    Sistema.executar(sql, args)


def _fotos(s, carro) -> int:
    from app.fotos import separar
    return len(separar(s.consulta("SELECT fotos FROM estoque WHERE id = ?", (carro,))[0]["fotos"]))


def test_j_correcoes1_pela_tela(sistema, pagina, tmp_path, monkeypatch):
    s = sistema
    monkeypatch.setenv("TELEGRAM_AVISOS_BOT_NOME", "avisos_e2e_bot")   # nome fictício: o link nunca é aberto
    loja, c1, c2 = _preparar_loja()
    entrar_operador(pagina, s, criar_operador("Operador Correcoes", "correcoes@exemplo.com"))

    # ---------------------------------------------------------- 1. fotos em massa: duplo clique e Desfazer
    pasta = tmp_path / "fotos"
    pasta.mkdir()
    arquivos = []
    for nome, cor in (("J1-1.jpg", (200, 10, 10)), ("J2-1.jpg", (10, 200, 10))):
        caminho = pasta / nome
        caminho.write_bytes(dados.jpeg(cor))
        arquivos.append(caminho)
    pagina.goto(f"{s.operador.url}/lojas/{loja}/estoque")
    pagina.get_by_role("button", name="Fotos em massa").click()
    janela = pagina.get_by_role("dialog", name="Fotos em massa")
    janela.get_by_label("Fotos", exact=True).set_input_files([str(a) for a in arquivos])
    janela.get_by_label("Destino de J2-1.jpg").wait_for()
    janela.get_by_role("button", name="Enviar as fotos").dblclick()
    janela.get_by_text("2 fotos adicionadas a 2 carros.").wait_for()
    _foto_da_tela(pagina, "b1_fotos_em_massa_enviadas")
    assert (_fotos(s, c1), _fotos(s, c2)) == (1, 1), "o duplo clique dobrou as fotos"
    janela.get_by_role("button", name="Concluir").click()
    pagina.get_by_text(re.compile(r"Envio de fotos \(2 fotos adicionadas a 2 carros\)")).wait_for()
    pagina.get_by_role("button", name="Desfazer", exact=True).click()
    pagina.get_by_text(re.compile("Envio de fotos desfeito")).wait_for()
    _foto_da_tela(pagina, "b1_desfazer_envio")
    assert (_fotos(s, c1), _fotos(s, c2)) == (0, 0), "o Desfazer não tirou o envio inteiro"

    # ---------------------------------------------------------- 2. Telegram da equipe, sem F5
    pagina.goto(f"{s.operador.url}/lojas/{loja}/implantacao")
    pagina.get_by_role("navigation", name="Passos da implantação").get_by_text("Equipe", exact=True).click()
    pagina.get_by_text("1 pessoa cadastrada; falta ligar o Telegram de pelo menos 1.").first.wait_for()
    pagina.get_by_text(re.compile(r"\b4 de \d+ itens feitos")).wait_for()
    _foto_da_tela(pagina, "b4_equipe_falta_telegram")
    pagina.get_by_role("button", name="Descobrir o Telegram").first.click()
    passos = pagina.get_by_role("region", name="Ligar o Telegram de Gina Gerente")
    passos.get_by_text("No Telegram, toque em").wait_for()
    link = passos.locator("code").inner_text()               # antes da captura (a captura esconde o código)
    _foto_da_tela(pagina, "b3_telegram_passo_a_passo")
    codigo = parse_qs(urlparse(link).query)["start"][0]
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    from app.servico_bots import responder_codigo

    def _tocar_em_comecar():                                  # o caminho do serviço de bots, numa linha própria
        with banco.como_sistema("e2e (j): serviço de bots"):
            return asyncio.run(responder_codigo(f"/start {codigo}", EQUIPE_TELEGRAM))
    with ThreadPoolExecutor(max_workers=1) as linha:
        print("\n[j] bot de avisos ->", linha.submit(_tocar_em_comecar).result(timeout=60))
    pagina.get_by_text(re.compile("o Telegram de Gina Gerente está ligado")).wait_for(timeout=20000)
    # o item Equipe fica verde sozinho (sem F5): some o "Falta: ..." e conta mais um item feito
    pagina.get_by_text(re.compile("falta ligar o Telegram")).first.wait_for(state="hidden", timeout=20000)
    pagina.get_by_text(re.compile(r"\b5 de \d+ itens feitos")).wait_for(timeout=20000)
    _foto_da_tela(pagina, "b3_b4_telegram_ligado_sem_f5")

    # ---------------------------------------------------------- 3. Tratar como cliente durante o teste
    conversas = "SELECT COUNT(*) AS n FROM mensagens WHERE loja_id = ? AND lead_id = ?"
    s.cliente_escreve(NUMERO_DA_LOJA, EQUIPE_ZAP, "Oi, qual o nome da loja?", nome="Gina")
    assert s.consulta(conversas, (loja, EQUIPE_ZAP))[0]["n"] == 0, "a gerente virou cliente sem a opção ligada"
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/canais")
    pagina.get_by_text("Esta pessoa é da equipe e será tratada como equipe.").wait_for()
    _foto_da_tela(pagina, "a5_numero_da_equipe")
    pagina.get_by_role("checkbox", name=re.compile("Tratar como cliente durante o teste")).click()   # marca quando o servidor responde
    pagina.get_by_text(re.compile("Tratada como cliente até")).wait_for()
    _foto_da_tela(pagina, "a5_tratada_como_cliente")
    s.cliente_escreve(NUMERO_DA_LOJA, EQUIPE_ZAP, "Oi, vocês têm Argo?", nome="Gina")
    assert s.consulta(conversas, (loja, EQUIPE_ZAP))[0]["n"] > 0, "ligada a opção, a gerente devia ser cliente"
    acoes = [l["acao"] for l in s.consulta("SELECT acao FROM registro_acoes WHERE loja_id = ? AND acao LIKE "
                                           "'tratar_como_cliente%' ORDER BY id", (loja,))]
    assert acoes == ["tratar_como_cliente_ligar"], acoes
    item = s.consulta("SELECT 1 FROM usuarios WHERE loja_id = ? AND contato_telegram = ?", (loja, EQUIPE_TELEGRAM))
    assert item, "o Telegram da gerente devia continuar ligado (os avisos continuam)"


def test_j_capturas_das_telas_mudadas(sistema, pagina):
    """Só capturas (dados fictícios): telas mudadas que o cenário acima não passa."""
    s = sistema
    achada = s.consulta("SELECT id FROM lojas WHERE nome = 'Loja E2E Correcoes'")
    if not achada:
        import pytest
        pytest.skip("depende do cenário j")
    loja = achada[0]["id"]
    entrar_operador(pagina, s, criar_operador("Operador Correcoes", "correcoes@exemplo.com"))
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/canais")
    pagina.get_by_role("button", name="Ligar canal").click()
    pagina.get_by_text(re.compile("Phone number ID da Meta")).wait_for()
    _foto_da_tela(pagina, "b5_ajuda_do_canal")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/equipe")
    pagina.get_by_role("button", name="Cadastrar pessoa").click()
    pagina.get_by_label(re.compile("E-mail")).wait_for()
    _foto_da_tela(pagina, "b2_email_no_cadastro")
    pagina.get_by_role("dialog").get_by_label("Nome", exact=True).fill("Iara Vendedora")
    pagina.get_by_label(re.compile("E-mail")).fill("iara@exemplo.com")
    pagina.get_by_role("button", name="Salvar", exact=True).click()
    pagina.get_by_role("cell", name="Iara Vendedora").wait_for()
    pagina.get_by_role("row", name=re.compile("Iara Vendedora")).get_by_role("button", name="Link de senha").click()
    pagina.get_by_text(re.compile("vale até")).wait_for()
    _foto_da_tela(pagina, "b2_link_de_senha_com_validade")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/financiamento")
    form = pagina.locator("form").filter(has=pagina.get_by_role("button", name="Salvar Financiamento"))
    form.get_by_label(re.compile("Taxa da simulação")).fill("1.99")
    form.get_by_role("button", name="Salvar Financiamento").click()
    pagina.get_by_text(re.compile("sem marcar")).wait_for()
    _foto_da_tela(pagina, "b7_taxa_sem_confirmar")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/implantacao")
    pagina.get_by_role("navigation", name="Passos da implantação").get_by_text(re.compile("Revisão final")).click()
    pagina.get_by_text(re.compile("A implantação termina aqui")).wait_for()
    _foto_da_tela(pagina, "b4_revisao_termina_no_colocar_no_ar")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/experiencia")
    pagina.get_by_text("Esta loja não está em período de experiência.").wait_for()
    _foto_da_tela(pagina, "b4_experiencia_so_leitura")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/o-que-pedir")
    pagina.get_by_text("Clientes antigos (opcional)").wait_for()
    _foto_da_tela(pagina, "b10_o_que_pedir")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/plano")
    pagina.locator("summary", has_text="Avançado").first.wait_for()
    pagina.locator("details").evaluate_all("els => els.forEach(e => { e.open = true; })")
    pagina.get_by_text("Respostas do assistente por pessoa da equipe, por dia").wait_for()
    _foto_da_tela(pagina, "a4_limite_por_pessoa_e_b6_faixa_do_1o_toque")
    pagina.goto(f"{s.operador.url}/lojas/{loja}/mensagens")
    pagina.get_by_role("tab", name="Regras").click()
    pagina.wait_for_timeout(800)
    pagina.locator("details").evaluate_all("els => els.forEach(e => { e.open = true; })")
    pagina.get_by_text(re.compile(r"Horário de envio \(2º e 3º toques")).first.wait_for()
    _foto_da_tela(pagina, "b6_horario_de_envio")
