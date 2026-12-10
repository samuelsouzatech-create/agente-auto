"""Cenário (a): o operador implanta uma loja do zero pela tela, como faria de verdade, e (b) o Léo usa o que foi
importado. Cada passo salva na hora; os assuntos são salvos em sequência, sem recarregar (o 409 da OPa não pode
voltar: qualquer resposta 409 da API reprova). No fim, tudo é conferido no BANCO, não só na tela.
"""
from __future__ import annotations

import json
import re

import pytest

from tests_e2e import dados
from tests_e2e.ajuda import criar_operador, entrar_operador

NUMERO_DA_LOJA = "5581900000101"        # o "phone_number_id" falso da loja na Meta falsa
CLIENTE = "5581988880101"
ESTADO: dict = {}


@pytest.fixture
def sem_409(pagina):
    vistos: list[str] = []
    pagina.on("response", lambda r: vistos.append(f"{r.request.method} {r.url}") if r.status == 409 else None)
    yield vistos
    assert not vistos, f"A API respondeu 409 (conflito) sem ninguém mais editando: {vistos}"


def _form(pagina, botao: str):
    return pagina.locator("form").filter(has=pagina.get_by_role("button", name=botao))


def _salvar(pagina, botao: str, confirmar: bool = True):
    form = _form(pagina, botao)
    if confirmar:
        caixa = form.get_by_role("checkbox", name=re.compile(r"^Confirmado com a loja"))
        if not caixa.is_checked():
            caixa.check()
    with pagina.expect_response(lambda r: "/configuracao/" in r.url and r.request.method == "PUT") as resposta:
        form.get_by_role("button", name=botao).click()
    assert resposta.value.status == 200, (botao, resposta.value.status, resposta.value.text())


def _passo(pagina, titulo: str):
    pagina.get_by_role("navigation", name="Passos da implantação").get_by_text(titulo, exact=True).click()


def _arquivo(nome: str, conteudo: bytes, tipo: str):
    return {"name": nome, "mimeType": tipo, "buffer": conteudo}


def test_a_implantacao_guiada_pela_tela(sistema, pagina, sem_409, tmp_path):
    s = sistema
    email = criar_operador("Operador Implantacao", "implantacao@exemplo.com")
    entrar_operador(pagina, s, email)

    # Nova loja -> abre a implantação
    pagina.get_by_role("link", name="Lojas", exact=True).click()
    pagina.get_by_role("button", name="Nova loja").click()
    janela = pagina.get_by_role("dialog", name="Nova loja")
    janela.get_by_label("Nome da loja").fill("Loja E2E Boa Viagem")
    janela.get_by_label("Cidade").fill("Recife")
    janela.get_by_role("button", name="Criar loja").click()
    pagina.get_by_role("heading", name="Implantação").wait_for()
    loja = int(re.search(r"/lojas/(\d+)/", pagina.url).group(1))
    ESTADO["loja"] = loja

    # 1. Dados e horário: três assuntos salvos em sequência, sem recarregar
    _passo(pagina, "Dados e horário")
    form = _form(pagina, "Salvar Identidade")
    form.get_by_label(re.compile("Nome do agente")).fill("Lia")
    form.get_by_label(re.compile("Endereço da loja")).fill("Av. Boa Viagem, 1000, Recife")
    _salvar(pagina, "Salvar Identidade")
    _salvar(pagina, "Salvar Atendimento")
    taxa = _form(pagina, "Salvar Financiamento").get_by_label(re.compile("Taxa da simulação"))
    assert taxa.input_value() == "", "A taxa tem de vir vazia (OPa)"
    taxa.fill("1.99")
    _salvar(pagina, "Salvar Financiamento")

    # 2. Equipe
    _passo(pagina, "Equipe")
    pagina.get_by_role("button", name="Cadastrar pessoa").click()
    pagina.get_by_label("Nome", exact=True).fill("Vera Vendedora")
    pagina.get_by_label("Número do Telegram").fill("700000101")
    pagina.get_by_role("button", name="Salvar", exact=True).click()
    pagina.get_by_role("cell", name="Vera Vendedora").wait_for()

    # 3. Canais: WhatsApp com token falso (vai cifrado para o cofre)
    _passo(pagina, "Canais")
    pagina.get_by_role("button", name="Ligar canal").click()
    pagina.get_by_label("Tipo de canal").select_option("whatsapp")
    pagina.get_by_label("Identificador do canal").fill(NUMERO_DA_LOJA)
    pagina.get_by_role("button", name="Ligar", exact=True).click()
    pagina.get_by_role("button", name="Colar a chave (token)").click()
    pagina.get_by_label("Chave (token) do canal").fill("EAAtokenFalsoDaBateriaE2E")
    pagina.get_by_role("button", name="Guardar no cofre").click()
    pagina.get_by_text("Chave (token) guardada no cofre").wait_for()

    # 4. Números de teste
    _passo(pagina, "Números de teste")
    pagina.get_by_role("button", name="Cadastrar número").click()
    janela = pagina.get_by_role("dialog", name="Cadastrar número de teste")
    janela.get_by_role("combobox").select_option("whatsapp")
    janela.get_by_role("textbox").first.fill(CLIENTE)
    janela.get_by_role("button", name="Cadastrar", exact=True).click()
    pagina.get_by_text("Número de teste cadastrado").wait_for()

    # 5. Estoque: planilha com erros -> a prévia mostra -> planilha corrigida -> gravar
    _passo(pagina, "Estoque")
    pagina.get_by_role("link", name=re.compile("Abrir Estoque")).click()
    pagina.get_by_role("heading", name="Estoque").wait_for()
    pagina.get_by_role("button", name="Importar", exact=True).click()
    janela = pagina.get_by_role("dialog", name="Importar estoque")
    janela.get_by_label("Planilha", exact=True).set_input_files(_arquivo("estoque-com-erros.xlsx", dados.planilha_xlsx(True),
                                                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    previa = janela.get_by_role("table", name="Prévia da importação")
    previa.wait_for()
    texto_previa = previa.inner_text()
    assert "Incompleto" in texto_previa or "Com erro" in texto_previa, texto_previa
    assert "Preço inválido" in texto_previa, texto_previa          # o "barato" do Kwid
    ESTADO["previa_com_erros"] = texto_previa
    janela.get_by_label("Planilha", exact=True).set_input_files(_arquivo("estoque-corrigido.csv", dados.planilha_csv(False), "text/csv"))
    pagina.wait_for_function("() => !document.body.innerText.includes('Preço inválido')")
    janela.get_by_role("button", name=re.compile(r"Gravar 10 linha")).click()
    pagina.get_by_text("10 carros").first.wait_for()

    # fotos em massa, ligadas aos carros pelo nome do arquivo
    arquivos = dados.fotos(tmp_path / "fotos")
    pagina.get_by_role("button", name="Fotos em massa").click()
    janela = pagina.get_by_role("dialog", name="Fotos em massa")
    janela.get_by_label("Fotos", exact=True).set_input_files([str(a) for a in arquivos])
    janela.get_by_label(f"Destino de {arquivos[0].name}").wait_for()
    for a in arquivos:
        assert janela.get_by_label(f"Destino de {a.name}").input_value() != "0", f"{a.name} sem destino"
    janela.get_by_role("button", name="Enviar as fotos").click()
    janela.locator("[role=status]").first.wait_for()
    pagina.get_by_role("button", name="Fechar").click()

    # 6. Conhecimento
    pagina.goto(f"{s.operador.url}/lojas/{loja}/conhecimento")
    pagina.get_by_role("button", name="Novo documento").click()
    pagina.get_by_label("Título").fill("Garantia e troca")
    pagina.get_by_label("Texto").fill("Todo carro tem 3 meses de garantia de motor e câmbio. Aceitamos troca.")
    pagina.get_by_role("dialog").get_by_role("button", name="Salvar").click()
    pagina.get_by_text("Garantia e troca", exact=True).wait_for()
    assert not pagina.get_by_text("consulta do assistente não foi atualizada").is_visible()

    # 7. Plano, limites e envios
    pagina.goto(f"{s.operador.url}/lojas/{loja}/implantacao")
    _passo(pagina, "Plano, limites e envios")
    form = _form(pagina, "Salvar Plano e limites")
    remarketing = form.get_by_role("checkbox", name=re.compile(r"^(Remarketing|Mensagens automáticas)"))
    if not remarketing.is_checked():
        remarketing.check()
    form.get_by_label(re.compile(r"^Limite mensal de envios")).fill("300")
    _salvar(pagina, "Salvar Plano e limites")

    # 8. Teste e contrato (itens manuais)
    _passo(pagina, "Teste e contrato")
    for _ in range(2):
        pagina.get_by_role("button", name="Marcar como feito").first.click()
        pagina.wait_for_timeout(400)

    # reabrir tudo do zero (outra visita) e conferir que nada sumiu nem dá conflito
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/financiamento")
    assert _form(pagina, "Salvar Financiamento").get_by_label(re.compile("Taxa da simulação")).input_value() == "1.99"
    pagina.goto(f"{s.operador.url}/lojas/{loja}/configuracao/identidade")
    _form(pagina, "Salvar Identidade").get_by_label(re.compile("Nome do agente")).fill("Lia Assistente")
    _salvar(pagina, "Salvar Identidade", confirmar=False)

    # 9. Revisão e colocar no ar
    pagina.goto(f"{s.operador.url}/lojas/{loja}/implantacao")
    pagina.get_by_role("navigation", name="Passos da implantação").get_by_text(re.compile("Revisão final")).click()
    pagina.get_by_role("button", name="Colocar no ar", exact=True).click()
    janela = pagina.get_by_role("dialog", name="Colocar a loja no ar")
    janela.get_by_label("Confirmação").fill("Loja E2E Boa Viagem")
    # M10 OB2: a janela pergunta como a loja entra; sem escolha o botão fica desligado
    assert janela.get_by_role("button", name="Colocar no ar").is_disabled()
    assert janela.get_by_text("Começar a experiência de 14 dias").is_visible()
    janela.get_by_role("radio", name=re.compile("Já como cliente")).check()   # o cenário e começa a experiência
    janela.get_by_role("button", name="Colocar no ar").click()
    pagina.get_by_text("Esta loja já está no ar").wait_for()
    pagina.goto(f"{s.operador.url}/lojas/{loja}/resumo")                 # a linha da situação: Cliente
    pagina.get_by_role("list", name="Situação: Cliente").wait_for()

    # ---------------------------------------------------------- o BANCO
    from app.lojas import carregar_loja, tem_valor_proprio
    import banco
    with banco.como_sistema("e2e: conferir"):
        cfg = carregar_loja(loja)
        assert cfg.get("nome_agente") == "Lia Assistente"
        assert abs(cfg.get("financiamento.taxa_mensal") - 0.0199) < 1e-9 and tem_valor_proprio(loja, "financiamento.taxa_mensal")
        assert cfg.get("remarketing.limite_mensal") == 300
    carros = {c["codigo_loja"]: c for c in s.consulta(
        "SELECT codigo_loja, modelo, preco, km, fotos FROM estoque WHERE loja_id = ?", (loja,))}
    assert set(carros) == set(dados.ESPERADO), carros.keys()
    for codigo, esperado in dados.ESPERADO.items():
        assert float(carros[codigo]["preco"]) == esperado["preco"], (codigo, carros[codigo])
        assert int(carros[codigo]["km"]) == esperado["km"], (codigo, carros[codigo])
    com_foto = [c for c, v in carros.items() if (v["fotos"] or "").strip()]
    assert sorted(com_foto) == [f"E0{i}" for i in range(1, 9)], com_foto      # as 8 fotos no carro certo
    assert s.consulta("SELECT estado FROM estado_lojas WHERE loja_id = ?", (loja,))[0]["estado"] == "no_ar"
    no_ar = s.consulta("SELECT depois FROM registro_acoes WHERE loja_id = ? AND acao = 'colocar_no_ar'", (loja,))
    depois = no_ar[0]["depois"] if no_ar else None
    depois = json.loads(depois) if isinstance(depois, str) else depois
    assert len(no_ar) == 1 and depois.get("como") == "cliente", no_ar               # M10 OB2: a escolha no Registro
    assert not s.consulta("SELECT 1 FROM experiencias WHERE loja_id = ?", (loja,))
    assert s.consulta("SELECT COUNT(*) AS n FROM conhecimento WHERE loja_id = ?", (loja,))[0]["n"] == 1
    assert s.consulta("SELECT COUNT(*) AS n FROM cofre_credenciais WHERE loja_id = ?", (loja,))[0]["n"] == 1
    ESTADO["pronta"] = True


def test_a2_importacao_por_texto_colado(sistema, pagina, sem_409):
    """A mesma implantação, agora com a lista colada do WhatsApp: a prévia marca o carro sem km, só o que está
    completo é gravado e preço/km saem do texto (o modelo de leitura é falso, a guarda do Léo é a de verdade)."""
    s = sistema
    entrar_operador(pagina, s, criar_operador("Operador Texto", "texto@exemplo.com"))
    pagina.get_by_role("link", name="Lojas", exact=True).click()
    pagina.get_by_role("button", name="Nova loja").click()
    janela = pagina.get_by_role("dialog", name="Nova loja")
    janela.get_by_label("Nome da loja").fill("Loja E2E Texto Colado")
    janela.get_by_label("Cidade").fill("Olinda")
    janela.get_by_role("button", name="Criar loja").click()
    pagina.get_by_role("heading", name="Implantação").wait_for()
    loja = int(re.search(r"/lojas/(\d+)/", pagina.url).group(1))

    pagina.goto(f"{s.operador.url}/lojas/{loja}/estoque")
    pagina.get_by_role("button", name="Importar", exact=True).click()
    janela = pagina.get_by_role("dialog", name="Importar estoque")
    janela.get_by_role("tab", name="Texto colado").click()
    janela.get_by_label("Cole a lista").fill(dados.TEXTO_COLADO)
    janela.get_by_role("button", name="Ver a prévia").click()
    previa = janela.get_by_role("table", name="Prévia da importação")
    previa.wait_for()
    texto = previa.inner_text()
    assert "Incompleto" in texto, texto                     # o Civic veio sem km
    janela.get_by_role("button", name=re.compile(r"Gravar 4 linha")).click()
    pagina.get_by_text("4 carros").first.wait_for()

    carros = {c["modelo"].split()[0].lower(): c for c in s.consulta(
        "SELECT modelo, preco, km FROM estoque WHERE loja_id = ?", (loja,))}
    assert set(carros) == {"onix", "hb20", "corolla", "compass"}, carros.keys()
    assert float(carros["corolla"]["preco"]) == 94900 and int(carros["corolla"]["km"]) == 78000
    assert float(carros["compass"]["preco"]) == 139900 and int(carros["compass"]["km"]) == 41500
    assert int(carros["onix"]["km"]) == 45000


def test_b_leo_usa_o_que_foi_importado(sistema):
    """(b) O cliente escreve no WhatsApp (webhook real, assinado; resposta sai pela Meta falsa). O Léo responde com
    o preço e o km DO BANCO, manda a foto importada (do depósito) e simula com a taxa 1,99% da loja."""
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s = sistema
    loja = ESTADO["loja"]
    r1 = s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, "Oi, vocês têm Corolla?")
    print("\n[b] Corolla ->", r1)
    texto = " ".join(r1)
    assert "94.900" in texto, r1
    assert "78" in texto, r1
    r2 = s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, "Me manda foto do Corolla")
    print("[b] foto ->", r2)
    fotos = [m for m in r2 if m.startswith("[foto]")]
    assert len(fotos) == 1 and f"/loja-{loja}/" in fotos[0], r2          # a foto importada, do depósito desta loja
    assert not any("pedir para a equipe" in m for m in r2), r2
    r3 = s.cliente_escreve(NUMERO_DA_LOJA, CLIENTE, "Simula o Corolla com 20 mil de entrada em 48 parcelas")
    print("[b] simulação ->", r3)
    simulacao = " ".join(r3)
    # M10 OB5 (item 4): confere a PARCELA que a ferramenta calcula (com o preço do banco e a taxa 1,99% da loja),
    # não a frase do modelo; e a taxa sempre aparece (frase pronta da ferramenta + guarda taxa_da_simulacao).
    import banco
    from tools.simular_financiamento import frase_pronta_do_turno, simular_financiamento
    with banco.como_sistema("e2e: a conta da ferramenta"):
        frase, taxa = frase_pronta_do_turno([simular_financiamento.func(94900, 20000, 48, loja_id=loja)])
    parcela = frase.split("em torno de ", 1)[1].split(". ", 1)[0]
    print("[b] parcela da ferramenta ->", parcela, taxa)
    assert parcela in simulacao and taxa == "1,99%" and "1,99%" in simulacao, (parcela, r3)
    ESTADO["respostas_b"] = r1 + r2 + r3
    lead = s.consulta("SELECT lead_id FROM leads WHERE loja_id = ? AND lead_id = ?", (loja, CLIENTE))
    assert lead, "o cliente não virou lead"
