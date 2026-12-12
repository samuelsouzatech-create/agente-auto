"""
Maratona 9, OP2: lojas, implantação guiada e configuração na API do operador. Offline, banco de teste, duas lojas.
- implantação guiada: todo item do checklist em exatamente um passo; o "próximo" é o primeiro incompleto;
  marcar/desmarcar item manual; "Colocar no ar" com a regra de app/implantacao (nome digitado, obrigatórios);
- configuração: os campos de cada assunto são os de app/config_tela; salvar com a versão vista; conflito = nada
  gravado; "a confirmar"; campo de outro assunto recusado; Desfazer volta o valor; validação de app/;
- equipe, canais e números de teste: as mesmas funções do Streamlit; o token só grava (nunca volta);
  canal de outra loja recusado; conflito na edição da pessoa;
- nova loja, ficha, resumo, nome e régua; toda escrita vai ao Registro com o nome do operador (origem painel);
- a loja A nunca recebe nada da B; respostas obedecem ao docs/api/operador.yaml.
"""
import json

import pytest

import banco

from app import config_tela, implantacao, implantacao_guiada
from app.api_operador.dependencias import CABECALHO_CSRF
from app.api_operador.main import PREFIXO
from app.lojas import carregar_loja, criar_loja
from tests.test_op1_api_operador import _cliente, _confere, _entrar, _operador, _um

NOME_OP = "Op Teste"


@pytest.fixture
def op():
    _operador(nome=NOME_OP)
    c = _cliente()
    csrf = _entrar(c).json()["csrf"]
    c.headers[CABECALHO_CSRF] = csrf
    return c


@pytest.fixture
def lojas():
    a = criar_loja("Loja A Implantacao", "veiculos")
    b = criar_loja("Loja B Implantacao", "veiculos")
    return a, b


def _L(loja):
    return f"{PREFIXO}/lojas/{loja}"


def _estado(loja):
    from app.estado_loja import situacao_da_loja
    return situacao_da_loja(loja)["estado"]


def _registro(loja, acao_parte=""):
    """Quantas linhas do Registro unificado (o mesmo da tela Registro) são do operador nesta loja."""
    from app.registro_leitura import ler_registro
    with banco.como_sistema("teste: ler o Registro"):
        return sum(1 for i in ler_registro(loja, 500) if i["pessoa"] == NOME_OP and acao_parte in str(i["acao"]))


# ------------------------------------------------------------ implantação guiada

def test_todo_item_do_checklist_esta_em_exatamente_um_passo():
    nos_passos = implantacao_guiada.itens_dos_passos()
    assert sorted(nos_passos) == sorted(i.chave for i in implantacao.ITENS)
    assert len(nos_passos) == len(set(nos_passos))


def test_implantacao_mostra_passos_o_que_falta_e_o_proximo(op, lojas):
    a, _ = lojas
    r = op.get(_L(a) + "/implantacao")
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}/implantacao")
    d = r.json()
    assert [p["chave"] for p in d["passos"]] == [p[0] for p in implantacao_guiada.PASSOS]
    assert d["no_ar"] is False and d["pode_colocar_no_ar"] is False and d["faltando"]
    primeiro_incompleto = next(p["chave"] for p in d["passos"] if not p["completo"])
    assert d["proximo"] == primeiro_incompleto
    loja_criada = d["passos"][0]["itens"][0]
    assert loja_criada["chave"] == "loja_criada" and loja_criada["feito"] is True
    falta = [i for p in d["passos"] for i in p["itens"] if not i["feito"] and not i["manual"]]
    assert falta and all(i["detalhe"] for i in falta)          # o que falta vem com o porquê


def test_marcar_e_desmarcar_item_manual_vai_ao_registro(op, lojas):
    a, b = lojas
    r = op.post(_L(a) + "/implantacao/itens/teste_conversa", json={"observacao": "Conversa completa"})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/implantacao/itens/{item}", "post")
    item = next(i for p in r.json()["passos"] for i in p["itens"] if i["chave"] == "teste_conversa")
    assert item["feito"] and item["marcado_por"] == NOME_OP and item["observacao"] == "Conversa completa"
    assert _registro(a) >= 1
    outra = op.get(_L(b) + "/implantacao").json()
    assert not next(i for p in outra["passos"] for i in p["itens"] if i["chave"] == "teste_conversa")["feito"]
    r = op.delete(_L(a) + "/implantacao/itens/teste_conversa")
    assert r.status_code == 200
    item = next(i for p in r.json()["passos"] for i in p["itens"] if i["chave"] == "teste_conversa")
    assert not item["feito"]
    assert op.post(_L(a) + "/implantacao/itens/equipe", json={}).status_code == 422   # automático não se marca
    assert op.post(_L(a) + "/implantacao/itens/nao_existe", json={}).status_code == 422


def test_colocar_no_ar_segue_a_regra_de_app(op, lojas):
    a, _ = lojas
    r = op.post(_L(a) + "/no-ar", json={"nome_digitado": "Loja A Implantacao"})
    assert r.status_code == 422
    assert "falta" in r.json()["mensagem"].lower()
    assert _estado(a) == "em_teste"
    r = op.post(_L(a) + "/no-ar", json={"nome_digitado": "outro nome"})
    assert r.status_code == 422


def test_colocar_no_ar_com_tudo_feito(op, lojas, monkeypatch):
    a, _ = lojas
    monkeypatch.setattr(implantacao, "faltando_para_o_ar", lambda loja_id: [])
    r = op.post(_L(a) + "/no-ar", json={"nome_digitado": "Loja A Implantacao"})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/no-ar", "post")
    assert r.json()["no_ar"] is True
    assert _estado(a) == "no_ar"
    assert _registro(a) >= 1


# ------------------------------------------------------------ configuração

def test_os_campos_de_cada_assunto_sao_os_de_config_tela(op, lojas):
    a, _ = lojas
    r = op.get(_L(a) + "/configuracao")
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}/configuracao")
    slugs = [x["slug"] for x in r.json()["assuntos"]]
    assert slugs == ["identidade", "atendimento", "handoff", "financiamento", "plano", "dados"]
    vistos = set()
    for slug in slugs:
        r = op.get(f"{_L(a)}/configuracao/{slug}")
        assert r.status_code == 200, (slug, r.text)
        _confere(r, "/lojas/{loja_id}/configuracao/{slug}")
        vistos |= {c["chave"] for c in r.json()["campos"]}
    esperado = {c.chave for assunto in config_tela.ASSUNTOS_COM_CAMPOS for c in config_tela.campos_do_assunto(assunto)
                if assunto != "Instagram"}
    esperado |= {c.chave for c in config_tela.campos_de_outros_ajustes() if c.grupo == "Dados"}
    assert esperado <= vistos
    assert op.get(_L(a) + "/configuracao/nao_existe").status_code == 404


def test_salvar_conflito_e_desfazer(op, lojas):
    a, b = lojas
    assunto = op.get(_L(a) + "/configuracao/identidade").json()
    versao = assunto["versao"]
    r = op.put(_L(a) + "/configuracao/identidade",
               json={"valores": {"nome_agente": "Lia"}, "confirmar": False, "versao": versao})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/configuracao/{slug}", "put")
    assert carregar_loja(a).get("nome_agente") == "Lia"
    assert carregar_loja(b).get("nome_agente") != "Lia"
    assert r.json()["ultima_alteracao"]["quem"] == NOME_OP
    assert r.json()["desfazer"] is not None
    # a versão vista ficou velha: conflito e nada gravado
    r2 = op.put(_L(a) + "/configuracao/identidade",
                json={"valores": {"nome_agente": "Bia"}, "confirmar": False, "versao": versao})
    assert r2.status_code == 409
    assert carregar_loja(a).get("nome_agente") == "Lia"
    # desfazer volta o valor anterior
    nova = r.json()["versao"]
    r3 = op.post(_L(a) + "/configuracao/identidade/desfazer", json={"versao": nova})
    assert r3.status_code == 200, r3.text
    assert carregar_loja(a).get("nome_agente") != "Lia"
    assert _registro(a) >= 2


def test_campo_de_outro_assunto_e_validacao_de_app(op, lojas):
    a, _ = lojas
    versao = op.get(_L(a) + "/configuracao/identidade").json()["versao"]
    r = op.put(_L(a) + "/configuracao/identidade",
               json={"valores": {"atendimento.horario_humano": "08:00-18:00"}, "confirmar": False, "versao": versao})
    assert r.status_code == 422 and "atendimento.horario_humano" in r.json()["campos"]
    r = op.put(_L(a) + "/configuracao/atendimento",
               json={"valores": {"atendimento.horario_humano": "25:00-99:00"}, "confirmar": False, "versao": versao})
    assert r.status_code == 422 and r.json()["mensagem"]
    assert op.post(_L(a) + "/configuracao/dados/desfazer", json={"versao": versao}).status_code == 422


def test_confirmar_tira_a_marca_a_confirmar(op, lojas):
    a, _ = lojas
    antes = op.get(_L(a) + "/configuracao/identidade").json()
    assert antes["a_confirmar"] > 0
    valores = {c["chave"]: c["valor"] for c in antes["campos"]}
    valores["endereco"] = "Rua do Exemplo, 10"     # Correções 1 (B7): endereço vazio não fica confirmado
    r = op.put(_L(a) + "/configuracao/identidade",
               json={"valores": valores, "confirmar": True, "versao": antes["versao"]})
    assert r.status_code == 200, r.text
    assert r.json()["a_confirmar"] < antes["a_confirmar"]


def test_nome_regua_ficha_e_resumo(op, lojas):
    a, b = lojas
    r = op.put(_L(a) + "/nome", json={"nome": "Loja A Nova"})
    assert r.status_code == 200 and r.json()["nome"] == "Loja A Nova"
    _confere(r, "/lojas/{loja_id}/nome", "put")
    assert carregar_loja(b).nome == "Loja B Implantacao"
    assert op.put(_L(a) + "/nome", json={"nome": ""}).status_code == 422
    r = op.get(_L(a) + "/regua")
    _confere(r, "/lojas/{loja_id}/regua")
    passos = r.json()["passos"]
    if passos:
        r = op.put(f"{_L(a)}/regua/{passos[0]['id']}", json={"ligado": False})
        assert r.status_code == 200
        _confere(r, "/lojas/{loja_id}/regua/{passo_id}", "put")
    assert op.put(_L(a) + "/regua/999999", json={"ligado": False}).status_code == 404
    r = op.get(_L(a))
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}")
    assert r.json()["nome"] == "Loja A Nova" and r.json()["situacao"] == "em_teste"
    r = op.get(_L(a) + "/resumo")
    assert r.status_code == 200
    _confere(r, "/lojas/{loja_id}/resumo")
    assert op.get(PREFIXO + "/lojas/999999").status_code == 404


def test_nova_loja_nasce_em_teste(op):
    r = op.get(PREFIXO + "/opcoes/nova-loja")
    _confere(r, "/opcoes/nova-loja")
    opcoes = r.json()
    r = op.post(PREFIXO + "/lojas", json={"nome": "Loja Nova OP2", "cidade": "Recife",
                                         "fuso": opcoes["fuso_padrao"], "segmento": opcoes["segmentos"][0]["valor"]})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas", "post")
    nova = r.json()["loja_id"]
    assert _estado(nova) == "em_teste"
    assert op.post(PREFIXO + "/lojas", json={"nome": "", "cidade": "", "fuso": "x",
                                            "segmento": "veiculos"}).status_code == 422


# ------------------------------------------------------------ equipe, canais e números de teste

def test_equipe_cadastrar_editar_conflito_desativar(op, lojas):
    a, b = lojas
    r = op.post(_L(a) + "/equipe", json={"nome": "Ana Teste", "papel": "vendedor", "telegram": "", "whatsapp": ""})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas/{loja_id}/equipe", "post")
    ana = r.json()["pessoas"][0]
    assert op.get(_L(b) + "/equipe").json()["pessoas"] == []
    r = op.put(f"{_L(a)}/equipe/{ana['id']}", json={"nome": "Ana Lima", "papel": "vendedor", "telegram": "",
                                                   "whatsapp": "", "versao": ana["versao"]})
    assert r.status_code == 200, r.text
    r = op.put(f"{_L(a)}/equipe/{ana['id']}", json={"nome": "Ana Souza", "papel": "vendedor", "telegram": "",
                                                   "whatsapp": "", "versao": ana["versao"]})
    assert r.status_code == 409
    assert op.put(f"{_L(b)}/equipe/{ana['id']}/ativo", json={"ativo": False}).status_code == 404   # pessoa da A
    r = op.put(f"{_L(a)}/equipe/{ana['id']}/ativo", json={"ativo": False})
    assert r.status_code == 200 and not r.json()["pessoas"][0]["ativo"]
    assert op.post(_L(a) + "/equipe", json={"nome": "", "papel": "vendedor"}).status_code == 422
    assert _registro(a) >= 3


def test_canal_token_so_grava_e_canal_de_outra_loja(op, lojas):
    a, b = lojas
    r = op.post(_L(a) + "/canais", json={"tipo": "telegram", "identificador": "7000000123", "nome_chave": ""})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas/{loja_id}/canais", "post")
    canal = r.json()["canais"][0]["id"]
    r = op.post(_L(b) + "/canais", json={"tipo": "telegram", "identificador": "7000000123", "nome_chave": ""})
    assert r.status_code == 422                                   # canal de outra loja
    assert op.put(f"{_L(b)}/canais/{canal}/token", json={"token": "x"}).status_code == 404
    segredo = "7000000999:segredo-de-teste-que-nao-volta"
    r = op.put(f"{_L(a)}/canais/{canal}/token", json={"token": segredo})
    assert r.status_code == 422                                   # número do token não é o do canal
    assert "segredo-de-teste" not in r.text
    assert "segredo-de-teste" not in op.get(_L(a) + "/canais").text
    r = op.put(f"{_L(a)}/canais/{canal}/ativo", json={"ativo": False})
    assert r.status_code == 200 and not r.json()["canais"][0]["ativo"]


def test_numeros_de_teste(op, lojas):
    a, b = lojas
    r = op.post(_L(a) + "/numeros-de-teste", json={"canal": "telegram", "numero": "123456789", "nome": "Celular"})
    assert r.status_code == 201, r.text
    _confere(r, "/lojas/{loja_id}/numeros-de-teste", "post")
    numero = r.json()["numeros_de_teste"][0]["id"]
    assert op.get(_L(b) + "/canais").json()["numeros_de_teste"] == []
    assert op.delete(f"{_L(b)}/numeros-de-teste/{numero}").status_code == 404
    r = op.delete(f"{_L(a)}/numeros-de-teste/{numero}")
    assert r.status_code == 200 and r.json()["numeros_de_teste"] == []
    assert op.post(_L(a) + "/numeros-de-teste", json={"canal": "telegram", "numero": ""}).status_code == 422


def test_escrita_sem_csrf_e_recusada(op, lojas):
    a, _ = lojas
    del op.headers[CABECALHO_CSRF]
    assert op.put(_L(a) + "/nome", json={"nome": "X"}).status_code == 403
    assert carregar_loja(a).nome == "Loja A Implantacao"


def test_registro_tem_o_operador_e_a_origem_painel(op, lojas):
    from app.registro_leitura import ler_registro
    a, b = lojas
    op.post(_L(a) + "/implantacao/itens/plano_contrato", json={"observacao": ""})
    with banco.como_sistema("teste: ler o Registro"):
        linha = next(i for i in ler_registro(a, 50) if i["pessoa"] == NOME_OP)
        assert not [i for i in ler_registro(b, 50) if i["pessoa"] == NOME_OP]
    assert linha["papel"] == "operador" and linha["origem"] == "painel"


def test_sem_emoji_nas_respostas(op, lojas):
    a, _ = lojas
    for rota in ("", "/resumo", "/implantacao", "/configuracao", "/configuracao/identidade", "/equipe", "/canais"):
        texto = json.dumps(op.get(_L(a) + rota).json(), ensure_ascii=False)
        assert not any(ord(ch) >= 0x1F300 for ch in texto), rota
