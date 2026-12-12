"""
Correções 1, Parte B (lado do agente-auto): textos e regras do painel do operador consertados.
Offline, sem canal real.
"""
import logging
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ B5

def test_b5_ajuda_do_identificador_do_whatsapp():
    from app.equipe_canais import AJUDA_ID_CANAL
    assert "Phone number ID da Meta (só números, uns 15 dígitos). Não é o telefone nem o ID da conta do " \
           "WhatsApp Business." in AJUDA_ID_CANAL


# ------------------------------------------------------------------ B11

def test_b11_webhook_esconde_o_verify_token_no_log():
    import app.api.webhook  # noqa: F401  (instala o filtro no log de acesso)
    from app.api_painel.logs import esconder
    linha = '127.0.0.1:5000 - "GET /webhook?hub.mode=subscribe&hub.verify_token=segredo-123&hub.challenge=99 HTTP/1.1" 200'
    assert "segredo-123" not in esconder(linha) and "hub.challenge=99" in esconder(linha)
    registro = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                                 ("127.0.0.1", "GET", "/webhook/instagram?hub.verify_token=outro-segredo&x=1",
                                  "1.1", 200), None)
    for filtro in logging.getLogger("uvicorn.access").filters:
        filtro.filter(registro)
    assert "outro-segredo" not in registro.getMessage()


def test_b11_env_example_tem_os_nomes_vazios():
    linhas = (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines()
    for nome in ("WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET"):
        assert f"{nome}=" in linhas, nome


# ------------------------------------------------------------------ B9

def test_b9_criar_operador_listar_mostra_nome_e_email_escondido(capsys):
    import sys
    sys.path.insert(0, str(RAIZ / "scripts"))
    import criar_operador
    _, senha = criar_operador.criar("Ana Operadora", "ana.operadora@exemplo.com")
    assert criar_operador.main(["listar"]) == 0
    saida = capsys.readouterr().out
    assert "Ana Operadora · a***@exemplo.com" in saida
    assert "ana.operadora" not in saida and senha not in saida


# ------------------------------------------------------------------ B10

def test_b10_o_que_pedir_usa_o_texto_da_ficha_sem_o_que_o_sistema_nao_guarda():
    from app import pedido_a_loja as pl
    texto = " ".join(i for _, itens in pl.SECOES for i in itens).lower()
    for fora in ("registrar venda", "prazos aceitos", "feriado"):
        assert fora not in texto, fora
    titulos = [t for t, _ in pl.SECOES]
    assert titulos[0] == "Sobre a loja" and "Clientes antigos (opcional)" in titulos and len(titulos) == 9
    for trecho in ("Taxa de juros ao mês", "Prazo máximo em meses", "Telegram instalado", "A101-1.jpg",
                   "autorizaram a loja a mandar mensagem", "WhatsApp Business"):
        assert trecho.lower() in texto, trecho


# ------------------------------------------------------------------ B6

def test_b6_os_dois_horarios_dizem_a_que_mensagem_valem():
    from app.config_tela import CAMPOS
    por_chave = {c.chave: c for c in CAMPOS}
    envio = por_chave["remarketing.horario_envio"]
    assert "2º e 3º toques" in envio.rotulo and "1º toque não usa este campo" in envio.ajuda
    assert "1º toque" in por_chave["remarketing.faixa_inicio"].rotulo
    assert "nem do horário de envio" in por_chave["remarketing.faixa_inicio"].ajuda


def test_b6_campos_de_pos_venda_sao_lidos_pela_regua_e_ficam():
    """Lidos indiretamente: segmentos/veiculos/reguas.json (meses_config), ao copiar a régua da loja."""
    from app.config_tela import CAMPOS
    texto = (RAIZ / "segmentos" / "veiculos" / "reguas.json").read_text(encoding="utf-8")
    chaves = {c.chave for c in CAMPOS}
    for chave in ("pos_venda.revisao_meses", "pos_venda.troca_avista_meses",
                  "pos_venda.troca_financiado_meses_restantes"):
        assert f'"meses_config": "{chave}"' in texto and chave in chaves, chave


# ------------------------------------------------------------------ B7

from tests.test_op2_api_operador import _L, lojas, op  # noqa: E402,F401  (fixtures)
from tests.test_op1_api_operador import _confere  # noqa: E402


def test_b7_endereco_vazio_nao_pode_ser_confirmado(op, lojas):
    from app.config_tela import chaves_a_confirmar
    from app.lojas import carregar_loja
    a, b = lojas
    versao = op.get(_L(a) + "/configuracao/identidade").json()["versao"]
    r = op.put(_L(a) + "/configuracao/identidade",
               json={"valores": {"endereco": "", "nome_agente": "Lia"}, "confirmar": True, "versao": versao})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/configuracao/{slug}", "put")
    assert "endereço está vazio" in r.json()["aviso"]
    assert "endereco" in chaves_a_confirmar(carregar_loja(a))           # o resto confirmou; o endereço não
    versao = r.json()["versao"]
    # com endereço escrito, confirma; apagado depois, volta a ficar "a confirmar"
    r = op.put(_L(a) + "/configuracao/identidade",
               json={"valores": {"endereco": "Rua do Exemplo, 10"}, "confirmar": True, "versao": versao})
    assert r.status_code == 200, r.text
    assert "endereco" not in chaves_a_confirmar(carregar_loja(a))
    r = op.put(_L(a) + "/configuracao/identidade",
               json={"valores": {"endereco": ""}, "confirmar": False, "versao": r.json()["versao"]})
    assert r.status_code == 200, r.text
    assert "endereco" in chaves_a_confirmar(carregar_loja(a))
    assert "endereco" in chaves_a_confirmar(carregar_loja(b))


def test_b7_taxa_salva_sem_confirmar_avisa(op, lojas):
    a, _ = lojas
    versao = op.get(_L(a) + "/configuracao/financiamento").json()["versao"]
    r = op.put(_L(a) + "/configuracao/financiamento",
               json={"valores": {"financiamento.taxa_mensal": 1.99}, "confirmar": False, "versao": versao})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/configuracao/{slug}", "put")
    assert "sem marcar \"Confirmado com a loja\"" in r.json()["aviso"]
    r = op.put(_L(a) + "/configuracao/financiamento",
               json={"valores": {"financiamento.taxa_mensal": 2.05}, "confirmar": True, "versao": r.json()["versao"]})
    assert r.status_code == 200 and "aviso" not in r.json()


# ------------------------------------------------------------------ B8

def _letra(i: int) -> str:
    return (chr(64 + i // 26) if i >= 26 else "") + chr(65 + i % 26)


def _xlsx(linhas: list[list], folha: bytes | None = None) -> bytes:
    import io
    import zipfile
    from xml.sax.saxutils import escape
    corpo = "".join(
        "<row>" + "".join(f'<c r="{_letra(i)}{n}"' + (f'><v>{v}</v></c>' if isinstance(v, int) else
                          f' t="inlineStr"><is><t>{escape(str(v))}</t></is></c>') for i, v in enumerate(l)) + "</row>"
        for n, l in enumerate(linhas, start=1))
    xml = folha or ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    f"{corpo}</sheetData></worksheet>").encode()
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/worksheets/sheet1.xml", xml)
    return saida.getvalue()


def test_b8_base_de_clientes_aceita_xlsx():
    from datetime import date
    from app import importacao
    dados = _xlsx([["Nome", "Celular", "Carro comprado", "Data da compra", "Pagamento", "Parcelas"],
                   ["Maria Exemplo", 81999998888, "Onix 2020", 45000, "financiado", 48],
                   ["Sem Telefone", "", "", "", "", ""]])
    p = importacao.ler_planilha(dados, hoje=date(2026, 12, 11))
    assert p.total_linhas == 2 and len(p.linhas) == 1 and p.recusadas
    assert p.linhas[0].telefone.endswith("999998888") and p.linhas[0].nome == "Maria Exemplo"
    assert p.compras and p.compras[0].data_compra.year == 2023


def test_b8_xlsx_da_base_tem_os_limites_do_se5():
    import pytest
    from app import importacao
    from app.importar_estoque import MAX_DESCOMPACTADO
    bomba = _xlsx([], folha=b" " * (MAX_DESCOMPACTADO + 10))
    assert len(bomba) < 1024 * 1024
    with pytest.raises(importacao.PlanilhaInvalida, match="grande demais"):
        importacao.ler_planilha(bomba)
    with pytest.raises(importacao.PlanilhaInvalida, match="colunas demais"):
        importacao.ler_planilha(_xlsx([["Nome"] + ["x"] * 70]))
    with pytest.raises(importacao.PlanilhaInvalida, match="abrir a planilha"):
        importacao.ler_planilha(b"PK\x03\x04quebrado")
    ref_quebrada = (b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                    b'<row><c r="[1"><v>1</v></c></row></sheetData></worksheet>')
    with pytest.raises(importacao.PlanilhaInvalida, match="abrir a planilha"):
        importacao.ler_planilha(_xlsx([], folha=ref_quebrada))


# ------------------------------------------------------------------ B4

def test_b4_item_equipe_diz_o_porque(lojas):
    from app import implantacao
    from app.lojas import carregar_loja
    from app.usuarios import criar_usuario
    a, b = lojas
    feito, texto = implantacao._automaticos(carregar_loja(a))["equipe"]
    assert not feito and texto.startswith("Nenhuma pessoa cadastrada")
    for nome in ("Ana", "Bia", "Caio", "Davi"):
        criar_usuario(a, nome, "vendedor")
    assert implantacao._automaticos(carregar_loja(a))["equipe"] == (
        False, "4 pessoas cadastradas; falta ligar o Telegram de pelo menos 1.")
    criar_usuario(a, "Eva", "gestor", contato_telegram="5550909")
    assert implantacao._automaticos(carregar_loja(a))["equipe"] == (
        True, "5 pessoas cadastradas; 1 com Telegram ligado (recebe aviso).")
    assert implantacao._automaticos(carregar_loja(b))["equipe"][0] is False


def test_b4_revisao_diz_que_a_implantacao_termina_no_colocar_no_ar():
    from app.implantacao_guiada import REVISAO
    assert "A implantação termina aqui" in REVISAO[2] and "período de experiência" in REVISAO[2]


# ------------------------------------------------------------------ B2

def test_b2_email_no_cadastro_e_link_de_senha_na_tela(op, lojas):
    a, b = lojas
    r = op.post(_L(a) + "/equipe", json={"nome": "Ana Gerente", "papel": "gestor", "telegram": "", "whatsapp": "",
                                         "email": "Ana.Gerente@Exemplo.com"})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas/{loja_id}/equipe", "post")
    ana = next(p for p in r.json()["pessoas"] if p["nome"] == "Ana Gerente")
    assert ana["email"] == "ana.gerente@exemplo.com"
    # e-mail repetido em outra pessoa: recusado e nada cadastrado
    r = op.post(_L(b) + "/equipe", json={"nome": "Outra", "papel": "vendedor", "email": "ana.gerente@exemplo.com"})
    assert r.status_code == 422 and "já é usado" in r.text
    assert all(p["nome"] != "Outra" for p in op.get(_L(b) + "/equipe").json()["pessoas"])
    # o link de senha funciona sem o scripts/login.py: aparece uma vez, com a validade
    r = op.post(f"{_L(a)}/equipe/{ana['id']}/link-senha")
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/equipe/{pessoa_id}/link-senha", "post")
    assert "/criar-senha/" in r.json()["link"] or r.json()["link"].startswith("http")
    assert "vale até" in r.json()["texto"] and "uma vez" in r.json()["texto"]
    # editar sem e-mail não apaga o e-mail; com e-mail novo, troca
    r = op.put(f"{_L(a)}/equipe/{ana['id']}", json={"nome": "Ana Gerente", "papel": "gestor", "telegram": "",
                                                    "whatsapp": "", "email": "", "versao": ana["versao"]})
    assert r.status_code == 200, r.text
    ana = next(p for p in r.json()["pessoas"] if p["id"] == ana["id"])
    assert ana["email"] == "ana.gerente@exemplo.com"
    r = op.put(f"{_L(a)}/equipe/{ana['id']}", json={"nome": "Ana Gerente", "papel": "gestor", "telegram": "",
                                                    "whatsapp": "", "email": "ana@exemplo.com", "versao": ana["versao"]})
    assert next(p for p in r.json()["pessoas"] if p["id"] == ana["id"])["email"] == "ana@exemplo.com"


def test_b2_com_envio_de_email_configurado_manda_por_email(op, lojas, monkeypatch):
    from app import email_envio, links_senha
    a, _ = lojas
    enviados = []
    monkeypatch.setitem(email_envio.PROVEDORES, "real_de_teste", email_envio.ProvedorNenhum)
    monkeypatch.setenv("LEO_EMAIL_PROVEDOR", "real_de_teste")
    monkeypatch.setattr(links_senha, "ENVIADOR", lambda email, link, tipo: enviados.append(email))
    r = op.post(_L(a) + "/equipe", json={"nome": "Bia", "papel": "vendedor", "email": "bia@exemplo.com"})
    bia = next(p for p in r.json()["pessoas"] if p["nome"] == "Bia")
    r = op.post(f"{_L(a)}/equipe/{bia['id']}/link-senha")
    assert r.status_code == 200 and r.json()["link"] == "" and "b***@exemplo.com" in r.json()["texto"]
    assert enviados == ["bia@exemplo.com"]


# ------------------------------------------------------------------ B1

from tests.test_es2_fotos_vendido_ficha import _carro, _png, deposito  # noqa: E402,F401  (fixture)


def _fotos_de(carro_id):
    from app import fotos as _fotos
    from tests.test_es2_fotos_vendido_ficha import _ler as _ler_es2
    return _fotos.separar(_ler_es2("SELECT fotos FROM estoque WHERE id = ?", (carro_id,))[0]["fotos"])


def _enviar(op, loja, pares):
    arquivos = [("arquivos", (nome, dados, "image/png")) for nome, dados, _ in pares]
    return op.post(f"{_L(loja)}/estoque/fotos-em-massa", files=arquivos,
                   data={"destinos": [str(d) for _, _, d in pares]})


def test_b1_desfazer_volta_o_ultimo_envio_inteiro(op, lojas, deposito):
    a, _ = lojas
    c1, c2, c3 = (_carro(a, f"Carro {i}", codigo=f"C{i}") for i in (1, 2, 3))
    r = _enviar(op, a, [("C1-1.jpg", _png((1, 1, 1)), c1), ("C1-2.jpg", _png((2, 2, 2)), c1),
                        ("C2-1.jpg", _png((3, 3, 3)), c2), ("C2-2.jpg", _png((4, 4, 4)), c2),
                        ("C3-1.jpg", _png((5, 5, 5)), c3), ("C3-2.jpg", _png((6, 6, 6)), c3)])
    assert r.status_code == 201, r.text
    assert r.json()["mensagem"].startswith("6 fotos adicionadas a 3 carros")
    assert [len(_fotos_de(c)) for c in (c1, c2, c3)] == [2, 2, 2]
    r = op.post(f"{_L(a)}/estoque/desfazer")
    assert r.status_code == 200, r.text
    assert [len(_fotos_de(c)) for c in (c1, c2, c3)] == [0, 0, 0], r.json()["mensagem"]


def test_b1_foto_repetida_no_mesmo_carro_e_recusada_com_aviso(op, lojas, deposito):
    a, _ = lojas
    c1, c2 = _carro(a, "Carro 1", codigo="D1"), _carro(a, "Carro 2", codigo="D2")
    foto = _png((7, 8, 9))
    r = _enviar(op, a, [("D1-1.jpg", foto, c1), ("D1-2.jpg", _png((1, 0, 0)), c1)])
    assert r.status_code == 201 and len(_fotos_de(c1)) == 2
    # o mesmo envio de novo (o duplo clique que virava 6 fotos): nada entra, com aviso
    r = _enviar(op, a, [("D1-1.jpg", foto, c1), ("D1-2.jpg", _png((1, 0, 0)), c1)])
    assert r.status_code == 201, r.text
    assert len(_fotos_de(c1)) == 2
    assert r.json()["enviadas"] == 0 and all("já está neste carro" in x["mensagem"] for x in r.json()["recusadas"])
    # a mesma foto em OUTRO carro pode; repetida dentro do mesmo envio, não
    r = _enviar(op, a, [("x.jpg", foto, c2), ("y.jpg", foto, c2)])
    assert len(_fotos_de(c2)) == 1 and r.json()["enviadas"] == 1


def test_b1_lotes_do_mesmo_envio_contam_e_desfazem_juntos(op, lojas, deposito):
    a, b = lojas
    c1, c2 = _carro(a, "Carro 1", codigo="E1"), _carro(a, "Carro 2", codigo="E2")
    outro = _carro(b, "Carro B", codigo="E1")
    pares1 = [("E1-1.jpg", _png((10, 1, 1)), c1), ("E2-1.jpg", _png((10, 2, 2)), c2)]
    arquivos = [("arquivos", (n, d, "image/png")) for n, d, _ in pares1]
    r = op.post(f"{_L(a)}/estoque/fotos-em-massa", files=arquivos,
                data={"destinos": [str(x) for *_, x in pares1], "envio": "envio-de-teste-1"})
    assert r.status_code == 201 and r.json()["envio"] == "envio-de-teste-1"
    _confere(r, "/lojas/{loja_id}/estoque/fotos-em-massa", "post")
    pares2 = [("E1-2.jpg", _png((10, 3, 3)), c1)]
    r = op.post(f"{_L(a)}/estoque/fotos-em-massa", files=[("arquivos", (n, d, "image/png")) for n, d, _ in pares2],
                data={"destinos": [str(c1)], "envio": "envio-de-teste-1"})
    assert r.json()["mensagem"] == "3 fotos adicionadas a 2 carros."
    plano = op.get(f"{_L(a)}/estoque").json()["desfazer"]
    assert "3 fotos adicionadas a 2 carros" in plano["texto"]
    r = op.post(f"{_L(a)}/estoque/desfazer")
    assert r.status_code == 200, r.text
    assert (len(_fotos_de(c1)), len(_fotos_de(c2)), len(_fotos_de(outro))) == (0, 0, 0)
    # a loja B não enxerga o envio da A
    assert op.get(f"{_L(b)}/estoque").json()["desfazer"] is None


def test_b1_desfazer_recusa_se_as_fotos_mudaram_depois(op, lojas, deposito):
    from banco import conectar
    a, _ = lojas
    c1, c2 = _carro(a, "Carro 1", codigo="F1"), _carro(a, "Carro 2", codigo="F2")
    _enviar(op, a, [("F1-1.jpg", _png((20, 1, 1)), c1), ("F2-1.jpg", _png((20, 2, 2)), c2)])
    conexao = conectar()                                   # mudou por fora (sem passar pelo Registro)
    conexao.execute("UPDATE estoque SET fotos = '' WHERE id = ?", (c2,))
    conexao.commit()
    conexao.close()
    r = op.post(f"{_L(a)}/estoque/desfazer")
    assert r.status_code == 422 and "Nada foi desfeito" in r.text
    assert len(_fotos_de(c1)) == 1                         # nenhum carro mexido
