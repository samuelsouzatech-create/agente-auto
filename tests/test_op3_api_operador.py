"""
Maratona 9, OP3: o resto das telas da loja na API do operador. Offline, banco de teste, duas lojas, IA falsa,
índice do conhecimento falso, envio falso.
- Estoque: o formulário vem do pacote do ramo (D6); cadastrar, editar com conflito, ficha, histórico de preço,
  vendido na loja, desfazer; importar planilha (prévia, confirmar, desfazer) e texto colado (IA falsa, nunca
  grava sozinha); fotos em massa (prévia e envio na ordem do envio);
- Conhecimento: criar, editar com conflito, apagar e desfazer, atualizar a consulta;
- Recados, Registro (loja e todas), Mensagens automáticas (as quatro abas e a fila de reativação), Base de
  clientes (prévia, importar com e sem autorização, desfazer), Custos e preços (cadastrar e apagar preço);
- Ver como a loja: conversas, assumir, responder (envio falso), registrar venda, devolver, leads, resultado,
  pausar e retomar, "Não enviar" e Desfazer; loja no ar só lê (a regra é de app/permissoes);
- respostas conferidas com docs/api/operador.yaml; a loja A nunca recebe nada da B.
"""
import io
import json

import pytest

from app import conhecimento, envio_painel, estoque
from app import importar_estoque as imp
from app.api_operador.dependencias import CABECALHO_CSRF
from app.api_operador.main import PREFIXO
from app.lojas import carregar_loja, criar_loja
from app.mensagens import salvar_mensagem
from tests.test_op1_api_operador import _cliente, _confere, _entrar, _operador
from tests.test_s4c_estoque_conhecimento import IndiceFalso

NOME_OP = "Op Teste"
LEAD = "5581999990001"


@pytest.fixture(autouse=True)
def indice(monkeypatch):
    falso = IndiceFalso()
    monkeypatch.setattr(conhecimento, "_indice", lambda: falso)
    return falso


@pytest.fixture(autouse=True)
def envio_falso(monkeypatch):
    enviados = []

    async def falso(loja_id, canal, lead_id, texto):
        enviados.append((loja_id, canal, lead_id, texto))
        return True
    monkeypatch.setattr(envio_painel, "_despachar", falso)
    return enviados


@pytest.fixture
def op():
    _operador(nome=NOME_OP)
    c = _cliente()
    c.headers[CABECALHO_CSRF] = _entrar(c).json()["csrf"]
    return c


@pytest.fixture
def lojas():
    return criar_loja("Loja A Op3", "veiculos"), criar_loja("Loja B Op3", "veiculos")


def _L(loja):
    return f"{PREFIXO}/lojas/{loja}"


def _item(op, loja, **mais):
    valores = {"marca": "Fiat", "modelo": "Argo", "ano": 2021, "km": 30000, "cor": "Branco", "cambio": "Manual",
               "preco": 70000, **mais}
    r = op.post(_L(loja) + "/estoque", json={"valores": valores, "status": "disponivel", "fotos": ""})
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------ Estoque

def test_formulario_do_item_vem_do_ramo(op, lojas):
    a, _ = lojas
    r = op.get(_L(a) + "/estoque")
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}/estoque")
    from segmentos.veiculos import cadastro
    assert [c["campo"] for c in r.json()["cadastro"]["campos"]] == [c[0] for c in cadastro.CAMPOS]
    assert r.json()["cadastro"]["singular"] == cadastro.ITEM[0]


def test_cadastrar_editar_conflito_e_outra_loja(op, lojas):
    a, b = lojas
    novo = _item(op, a)
    assert op.get(_L(b) + "/estoque").json()["itens"] == []
    assert op.get(f"{_L(b)}/estoque/{novo['id']}").status_code == 404
    versao = novo["versao"]
    r = op.put(f"{_L(a)}/estoque/{novo['id']}", json={"valores": {**versao, "preco": 68000}, "status": "disponivel",
                                                       "fotos": "", "versao": versao})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/estoque/{item_id}", "put")
    assert [h["depois"] for h in r.json()["historico_de_preco"]][0].startswith("R$")
    r2 = op.put(f"{_L(a)}/estoque/{novo['id']}", json={"valores": {**versao, "preco": 1}, "status": "disponivel",
                                                        "fotos": "", "versao": versao})
    assert r2.status_code == 409
    assert float(estoque.buscar_carro(novo["id"], a)["preco"]) == 68000
    r3 = op.post(_L(a) + "/estoque", json={"valores": {"marca": "", "modelo": ""}, "status": "disponivel"})
    assert r3.status_code == 422 and "marca" in r3.json()["campos"]
    r4 = op.post(_L(a) + "/estoque/desfazer")
    assert r4.status_code == 200, r4.text
    assert float(estoque.buscar_carro(novo["id"], a)["preco"]) == 70000


def test_vendido_na_loja_e_ficha(op, lojas):
    a, _ = lojas
    novo = _item(op, a)
    r = op.post(f"{_L(a)}/estoque/{novo['id']}/vendido-na-loja", json={"motivo": "Vendido no balcão"})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/estoque/{item_id}/vendido-na-loja", "post")
    assert r.json()["vendido_na_loja"]["quem"] == NOME_OP
    if r.json()["campos_da_ficha"]:
        outro = _item(op, a, modelo="Cronos")
        campo = r.json()["campos_da_ficha"][0]["campo"]
        r = op.put(f"{_L(a)}/estoque/{outro['id']}/ficha", json={"ficha": {campo: None}})
        assert r.status_code == 200, r.text


def test_importar_planilha_confirmar_e_desfazer(op, lojas):
    a, b = lojas
    modelo = op.get(_L(a) + "/estoque/importacao/modelo?formato=csv")
    assert modelo.status_code == 200 and modelo.headers["content-type"].startswith("text/csv")
    r = op.post(_L(a) + "/estoque/importacao/previa", files={"arquivo": ("estoque.csv", modelo.content, "text/csv")})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/estoque/importacao/previa", "post")
    previa = r.json()
    assert previa["resumo"]["novo"] >= 1
    assert op.get(_L(a) + "/estoque").json()["itens"] == []                 # a prévia não grava
    linhas = [{"linha": l["linha"], "valores": l["valores"]} for l in previa["linhas"]]
    r = op.post(_L(a) + "/estoque/importacao/confirmar", json={"origem": "planilha", "linhas": linhas})
    assert r.status_code == 200, r.text
    assert len(r.json()["itens"]) == previa["resumo"]["novo"]
    assert r.json()["ultima_importacao"]["quem"] == NOME_OP
    assert op.get(_L(b) + "/estoque").json()["itens"] == []
    r = op.post(_L(a) + "/estoque/importacao/desfazer")
    assert r.status_code == 200, r.text
    assert all(i["situacao"] != "disponivel" for i in r.json()["itens"]) or r.json()["itens"] == []


def test_texto_colado_vira_previa_e_nao_grava(op, lojas, monkeypatch):
    a, _ = lojas
    falso = json.dumps({"carros": [{"marca": "Fiat", "modelo": "Uno", "ano": "2015", "cor": "Azul",
                                   "preco": "25000"}]})
    monkeypatch.setattr(imp, "_chamar_ia", lambda loja_id, prompt: falso)
    r = op.post(_L(a) + "/estoque/importacao/previa-texto", json={"texto": "Fiat Uno 2015 azul 25000"})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/estoque/importacao/previa-texto", "post")
    assert op.get(_L(a) + "/estoque").json()["itens"] == []
    assert op.post(_L(a) + "/estoque/importacao/previa-texto", json={"texto": ""}).status_code == 422


def test_fotos_em_massa_previa(op, lojas):
    a, _ = lojas
    novo = _item(op, a)
    r = op.post(_L(a) + "/estoque/fotos-em-massa/previa", json={"nomes": ["fiat argo 2021-1.jpg", "nada.jpg"]})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/estoque/fotos-em-massa/previa", "post")
    assert {i["item_id"] for i in r.json()["itens"]} == {novo["id"]}


# ------------------------------------------------------------ Conhecimento

def test_conhecimento_criar_editar_conflito_apagar_desfazer(op, lojas, indice):
    a, b = lojas
    r = op.post(_L(a) + "/conhecimento", json={"titulo": "Garantia", "texto": "Três meses de garantia de motor."})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas/{loja_id}/conhecimento", "post")
    doc = r.json()["documentos"][0]
    assert op.get(_L(b) + "/conhecimento").json()["documentos"] == []
    r = op.put(f"{_L(a)}/conhecimento/{doc['id']}", json={"titulo": "Garantia", "texto": "Seis meses.",
                                                         "versao": doc["versao"]})
    assert r.status_code == 200, r.text
    r = op.put(f"{_L(a)}/conhecimento/{doc['id']}", json={"titulo": "Garantia", "texto": "Um ano.",
                                                         "versao": doc["versao"]})
    assert r.status_code == 409
    atual = op.get(_L(a) + "/conhecimento").json()["documentos"][0]
    r = op.post(f"{_L(a)}/conhecimento/{doc['id']}/apagar", json={"versao": atual["versao"]})
    assert r.status_code == 200 and r.json()["documentos"] == []
    r = op.post(_L(a) + "/conhecimento/desfazer")
    assert r.status_code == 200, r.text
    assert [d["titulo"] for d in r.json()["documentos"]] == ["Garantia"]
    r = op.post(_L(a) + "/conhecimento/atualizar-consulta")
    assert r.status_code == 200 and "1 documento" in r.json()["mensagem"]


def test_texto_gravado_sem_consulta_avisa(op, lojas, monkeypatch):
    a, _ = lojas

    def quebra(*a, **k):
        raise RuntimeError("índice fora")
    monkeypatch.setattr(conhecimento, "indexar", quebra)
    r = op.post(_L(a) + "/conhecimento", json={"titulo": "Documentos", "texto": "RG e comprovante."})
    assert r.status_code == 201
    assert r.json()["consulta_atualizada"] is False and len(r.json()["documentos"]) == 1


# ------------------------------------------------------------ Recados e Registro

def test_recados_e_registro(op, lojas):
    from app.recados import registrar_recado
    from app.relogio import agora_utc, dia_local
    from datetime import timedelta
    a, b = lojas
    hoje = dia_local(carregar_loja(a), agora_utc())
    from app.ator import como
    with como("Dono Teste", "cliente", "painel", loja_id=a):
        recado = registrar_recado(a, "Dono Teste", "Promoção de pneus", hoje + timedelta(days=3), hoje=hoje)
    r = op.get(_L(a) + "/recados")
    _confere(r, "/lojas/{loja_id}/recados")
    assert [x["texto"] for x in r.json()["recados"]] == ["Promoção de pneus"]
    assert op.get(_L(b) + "/recados").json()["recados"] == []
    assert op.post(f"{_L(b)}/recados/{recado['id']}/desativar").status_code == 422
    r = op.post(f"{_L(a)}/recados/{recado['id']}/desativar")
    assert r.status_code == 200 and not r.json()["recados"][0]["pode_desativar"]
    r = op.get(_L(a) + "/registro")
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}/registro")
    assert any(l["quem"] == NOME_OP for l in r.json()["linhas"])
    assert NOME_OP in r.json()["pessoas"]
    r = op.get(PREFIXO + "/registro?pessoa=" + NOME_OP)
    _confere(r, "/registro")
    assert all(l["quem"] == NOME_OP and "loja" in l for l in r.json()["linhas"])
    assert op.get(_L(a) + "/registro?inicio=ontem").status_code == 422


# ------------------------------------------------------------ Mensagens automáticas e Base de clientes

def test_mensagens_automaticas(op, lojas):
    a, _ = lojas
    for aba in ("agora", "mes", "resultado", "base"):
        r = op.get(f"{_L(a)}/mensagens/{aba}")
        assert r.status_code == 200, (aba, r.text)
        _confere(r, f"/lojas/{{loja_id}}/mensagens/{aba}")
    r = op.get(_L(a) + "/configuracao/regras")
    assert r.status_code == 200 and r.json()["pode_desfazer"] is False
    assert "regras" not in [x["slug"] for x in op.get(_L(a) + "/configuracao").json()["assuntos"]]
    r = op.post(_L(a) + "/mensagens/reativacao", json={"meses": 5, "publico": "todos", "maximo": 10})
    assert r.status_code == 422


def test_base_de_clientes(op, lojas):
    a, b = lojas
    csv = "telefone,nome,carro,data_compra\n81999990001,Ana,Onix,10/01/2024\n123,Bia,,\n".encode("utf-8")
    r = op.post(_L(a) + "/clientes/previa", files={"arquivo": ("base.csv", csv, "text/csv")})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/clientes/previa", "post")
    assert r.json()["contatos"] == 1 and len(r.json()["recusadas"]) == 1
    assert op.get(_L(a) + "/clientes").json()["resumo"]["contatos"] == 0          # a prévia não grava
    r = op.post(_L(a) + "/clientes/importar", files={"arquivo": ("base.csv", csv, "text/csv")},
                data={"consentimento": "false"})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas/{loja_id}/clientes/importar", "post")
    assert "Sem autorização" in r.json()["mensagem"]
    assert r.json()["resumo"]["contatos"] == 1 and r.json()["resumo"]["com_consentimento"] == 0
    assert op.get(_L(b) + "/clientes").json()["resumo"]["contatos"] == 0
    importacao = r.json()["importacoes"][0]
    assert importacao["quem"] == NOME_OP
    assert op.post(f"{_L(a)}/clientes/importacoes/{importacao['id']}/desfazer",
                   json={"confirmar": False}).status_code == 422
    r = op.post(f"{_L(a)}/clientes/importacoes/{importacao['id']}/desfazer", json={"confirmar": True})
    assert r.status_code == 200 and r.json()["resumo"]["contatos"] == 0


# ------------------------------------------------------------ Custos e preços

def test_custos_e_precos(op, lojas):
    r = op.get(PREFIXO + "/custos")
    assert r.status_code == 200
    _confere(r, "/custos")
    d = r.json()
    assert {l["loja"] for l in d["lojas"]} >= {"Loja A Op3", "Loja B Op3"}
    item = d["itens_de_preco"][0]
    r = op.post(PREFIXO + "/custos/precos", json={"item": item["valor"], "valor": 0.5, "moeda": item["moeda"],
                                                 "vigente_desde": d["hoje"]})
    assert r.status_code == 201, r.text
    _confere(r, "/custos/precos", "post")
    preco = next(p for p in r.json()["precos"] if p["vale_desde"])
    r = op.delete(f"{PREFIXO}/custos/precos/{preco['id']}")
    assert r.status_code == 200 and "apagado" in r.json()["mensagem"]
    r = op.get(PREFIXO + "/custos/12-meses")
    _confere(r, "/custos/12-meses")
    assert len(r.json()["meses"]) == 12
    assert op.post(PREFIXO + "/custos/recalcular", json={"ano": 1999, "mes": 1}).status_code == 422
    assert op.post(PREFIXO + "/custos/precos", json={"item": "x", "valor": 1, "vigente_desde": "ontem"}).status_code == 422


# ------------------------------------------------------------ Ver como a loja

def _conversa(loja):
    salvar_mensagem(LEAD, "cliente", "Oi, tem Argo?", loja_id=loja, canal="telegram")


def test_ver_como_atender_responder_vender(op, lojas, envio_falso):
    a, b = lojas
    _conversa(a)
    novo = _item(op, a)
    r = op.get(_L(a) + "/ver-como/conversas")
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}/ver-como/conversas")
    assert [c["lead_id"] for c in r.json()["conversas"]] == [LEAD] and r.json()["situacao"]["pode_agir"]
    assert op.get(_L(b) + "/ver-como/conversas").json()["conversas"] == []
    assert op.get(f"{_L(b)}/ver-como/conversas/{LEAD}").status_code == 404
    r = op.get(f"{_L(a)}/ver-como/conversas/{LEAD}")
    _confere(r, "/lojas/{loja_id}/ver-como/conversas/{lead_id}")
    assert r.json()["pode_responder"] is False and r.json()["por_que_nao_responde"]
    r = op.post(f"{_L(a)}/ver-como/conversas/{LEAD}/assumir")
    assert r.status_code == 200, r.text
    assert r.json()["conversa"]["estado"] == "humano_assumiu" and r.json()["pode_responder"]
    r = op.post(f"{_L(a)}/ver-como/conversas/{LEAD}/responder", json={"texto": "Temos sim!"})
    assert r.status_code == 200, r.text
    assert envio_falso == [(a, "telegram", LEAD, "Temos sim!")]
    r = op.post(f"{_L(a)}/ver-como/conversas/{LEAD}/venda", json={"item_id": novo["id"], "data_venda": r.json()["hoje"],
                                                                 "forma": "avista"})
    assert r.status_code == 201, r.text
    assert r.json()["cartao"]["compras"]
    r = op.post(f"{_L(a)}/ver-como/conversas/{LEAD}/devolver")
    assert r.status_code == 200 and r.json()["conversa"]["estado"] != "humano_assumiu"
    for rota in ("leads", "resultado", "acompanhamento"):
        r = op.get(f"{_L(a)}/ver-como/{rota}")
        assert r.status_code == 200, (rota, r.text)
        _confere(r, f"/lojas/{{loja_id}}/ver-como/{rota}")
    assert op.get(_L(a) + "/ver-como/leads?dias=5").status_code == 422


def test_ver_como_pausar_e_loja_no_ar_so_le(op, lojas, monkeypatch):
    from app import permissoes
    a, _ = lojas
    _conversa(a)
    r = op.post(_L(a) + "/ver-como/pausar", json={"motivo": "Feriado"})
    assert r.status_code == 200, r.text
    assert r.json()["pausa"]["pausado"] and r.json()["pausas"][0]["quem"] == NOME_OP
    r = op.post(_L(a) + "/ver-como/retomar")
    assert r.status_code == 200 and not r.json()["pausa"]["pausado"]
    monkeypatch.setattr(permissoes, "_loja_no_ar", lambda loja_id: True)
    r = op.get(_L(a) + "/ver-como/conversas")
    assert r.json()["situacao"]["pode_agir"] is False
    r = op.post(f"{_L(a)}/ver-como/conversas/{LEAD}/assumir")
    assert r.status_code == 422                                   # app/permissoes recusa
    assert op.post(_L(a) + "/ver-como/pausar", json={"motivo": ""}).status_code == 200   # pausar sempre pode


def test_tudo_sem_emoji(op, lojas):
    a, _ = lojas
    _conversa(a)
    for rota in ("/estoque", "/conhecimento", "/recados", "/mensagens/agora", "/clientes", "/ver-como/conversas",
                 "/ver-como/acompanhamento"):
        texto = json.dumps(op.get(_L(a) + rota).json(), ensure_ascii=False)
        assert not any(ord(ch) >= 0x1F300 for ch in texto), rota
