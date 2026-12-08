"""
Conserto OPa (Maratona 9, depois do teste da implantação): o painel do operador.
1) "Outra pessoa salvou a configuração desta loja enquanto você editava" com a pessoa sozinha na tela: salvar um
   assunto e depois outro na mesma sessão (o passo "Dados e horário" da implantação mostra três assuntos juntos).
   A versão de cada assunto agora é do assunto: salvar outro assunto não a muda; duas pessoas no MESMO assunto
   continuam recebendo o aviso. Mesmo teste para Equipe, Estoque, Conhecimento, Regras, Instagram, Experiência e em
   sequência na implantação.
2) Campos cujo padrão do produto não vale sem a loja informar (taxa da simulação) vêm vazios na tela.
3) Implantação: item opcional não feito não aparece como feito; passo só com opcionais não fica verde.
"""
import pytest

from app import config_tela
from app.lojas import carregar_loja
from tests.test_op2_api_operador import NOME_OP, _L, lojas, op  # noqa: F401  (fixtures)
from tests.test_op1_api_operador import _cliente, _entrar, _operador
from app.api_operador.dependencias import CABECALHO_CSRF
from app.api_operador.main import PREFIXO


def _ver(cli, loja, slug):
    r = cli.get(_L(loja) + f"/configuracao/{slug}")
    assert r.status_code == 200, r.text
    return r.json()


def _salvar(cli, loja, slug, valores, versao, confirmar=False):
    return cli.put(_L(loja) + f"/configuracao/{slug}",
                   json={"valores": valores, "confirmar": confirmar, "versao": versao})


def _outro_valor(campo):
    """Um valor válido e diferente do atual para o campo (para salvar algo de verdade)."""
    if campo["tipo"] == "booleano":
        return not campo["valor"]
    if campo["opcoes"]:
        outros = [o["valor"] for o in campo["opcoes"] if o["valor"] != campo["valor"]]
        return outros[0] if outros else None
    return None


# ------------------------------------------------------------ 1) assunto A e depois assunto B

def test_salvar_um_assunto_e_depois_outro_na_mesma_tela(op, lojas):
    """O defeito do Samuel: a tela abre Identidade, Atendimento e Financiamento juntos (passo Dados e horário);
    salvar Identidade e depois Financiamento, sem recarregar, recusava o Financiamento."""
    a, _ = lojas
    identidade = _ver(op, a, "identidade")
    atendimento = _ver(op, a, "atendimento")
    financiamento = _ver(op, a, "financiamento")
    r = _salvar(op, a, "identidade", {"nome_agente": "Lia"}, identidade["versao"])
    assert r.status_code == 200, r.text
    r = _salvar(op, a, "financiamento", {c["chave"]: c["valor"] for c in financiamento["campos"]},
                financiamento["versao"], confirmar=True)
    assert r.status_code == 200, r.text
    r = _salvar(op, a, "atendimento", {c["chave"]: c["valor"] for c in atendimento["campos"]},
                atendimento["versao"], confirmar=True)
    assert r.status_code == 200, r.text
    assert carregar_loja(a).get("nome_agente") == "Lia"


def test_duas_pessoas_no_mesmo_assunto_continuam_com_o_aviso(op, lojas):
    a, _ = lojas
    _operador(nome="Outra Pessoa", email="outra.pessoa@exemplo.com")
    outro = _cliente()
    outro.headers[CABECALHO_CSRF] = _entrar(outro, email="outra.pessoa@exemplo.com").json()["csrf"]
    eu = _ver(op, a, "identidade")
    ela = _ver(outro, a, "identidade")
    assert _salvar(outro, a, "identidade", {"nome_agente": "Bia"}, ela["versao"]).status_code == 200
    r = _salvar(op, a, "identidade", {"nome_agente": "Lia"}, eu["versao"])
    assert r.status_code == 409
    assert "Outra pessoa salvou" in r.json()["mensagem"]
    assert carregar_loja(a).get("nome_agente") == "Bia"
    # só confirmar (sem mudar valor) também conta como salvar o assunto
    eu = _ver(op, a, "financiamento")
    ela = _ver(outro, a, "financiamento")
    tudo = {c["chave"]: c["valor"] for c in eu["campos"]}
    assert _salvar(outro, a, "financiamento", tudo, ela["versao"], confirmar=True).status_code == 200
    r = _salvar(op, a, "financiamento", {**tudo, "financiamento.entrada_minima_pct": "30"}, eu["versao"])
    assert r.status_code == 409


def test_desfazer_depois_de_salvar_outro_assunto(op, lojas):
    a, _ = lojas
    r = _salvar(op, a, "identidade", {"nome_agente": "Lia"}, _ver(op, a, "identidade")["versao"])
    vista = r.json()["versao"]
    atendimento = _ver(op, a, "atendimento")
    assert _salvar(op, a, "atendimento", {}, atendimento["versao"], confirmar=True).status_code == 200
    r = op.post(_L(a) + "/configuracao/identidade/desfazer", json={"versao": vista})
    assert r.status_code == 200, r.text
    assert carregar_loja(a).get("nome_agente") != "Lia"


def test_outras_telas_de_configuracao_salvas_em_sequencia(op, lojas):
    """Regras das mensagens, Instagram, Experiência, Plano e Dados: cada um com a versão de quando abriu, todos
    salvos um depois do outro (como alguém que deixa as telas abertas e vai salvando)."""
    a, _ = lojas
    vistas = {s: _ver(op, a, s) for s in ("regras", "instagram", "experiencia", "plano", "dados", "handoff")}
    for slug, visao in vistas.items():
        r = _salvar(op, a, slug, {c["chave"]: c["valor"] for c in visao["campos"]}, visao["versao"], confirmar=True)
        assert r.status_code == 200, (slug, r.text)


def test_nome_da_loja_e_regua_nao_atrapalham_o_assunto(op, lojas):
    a, _ = lojas
    vista = _ver(op, a, "identidade")
    assert op.put(_L(a) + "/nome", json={"nome": "Loja A Renomeada"}).status_code == 200
    assert _salvar(op, a, "identidade", {"nome_agente": "Lia"}, vista["versao"]).status_code == 200


def test_implantacao_passos_salvos_em_sequencia(op, lojas):
    """Passo 1 (dados: três assuntos), passo 2 (equipe), passo 3 (canais), sem recarregar a tela."""
    a, _ = lojas
    vistas = {s: _ver(op, a, s) for s in ("identidade", "atendimento", "financiamento", "plano")}
    for slug in ("identidade", "atendimento", "financiamento"):
        v = vistas[slug]
        r = _salvar(op, a, slug, {c["chave"]: c["valor"] for c in v["campos"]}, v["versao"], confirmar=True)
        assert r.status_code == 200, (slug, r.text)
    r = op.post(_L(a) + "/equipe", json={"nome": "Ana Teste", "papel": "vendedor", "telegram": "", "whatsapp": ""})
    assert r.status_code == 201, r.text
    r = op.post(_L(a) + "/canais", json={"tipo": "telegram", "identificador": "7000000999", "nome_chave": ""})
    assert r.status_code == 201, r.text
    v = vistas["plano"]
    r = _salvar(op, a, "plano", {c["chave"]: c["valor"] for c in v["campos"]}, v["versao"], confirmar=True)
    assert r.status_code == 200, r.text
    imp = op.get(_L(a) + "/implantacao").json()
    assert next(p for p in imp["passos"] if p["chave"] == "dados")


def test_equipe_salvar_a_mesma_pessoa_duas_vezes_e_outra_depois(op, lojas):
    a, _ = lojas
    r = op.post(_L(a) + "/equipe", json={"nome": "Ana Teste", "papel": "vendedor", "telegram": "", "whatsapp": ""})
    r = op.post(_L(a) + "/equipe", json={"nome": "Bruno Teste", "papel": "vendedor", "telegram": "", "whatsapp": ""})
    pessoas = {p["nome"]: p for p in r.json()["pessoas"]}
    ana, bruno = pessoas["Ana Teste"], pessoas["Bruno Teste"]
    r = op.put(f"{_L(a)}/equipe/{ana['id']}", json={"nome": "Ana Lima", "papel": "vendedor", "telegram": "",
                                                   "whatsapp": "", "versao": ana["versao"]})
    assert r.status_code == 200, r.text
    # a tela usa a lista que voltou do salvar
    ana2 = next(p for p in r.json()["pessoas"] if p["id"] == ana["id"])
    r = op.put(f"{_L(a)}/equipe/{ana['id']}", json={"nome": "Ana Souza", "papel": "vendedor", "telegram": "",
                                                   "whatsapp": "", "versao": ana2["versao"]})
    assert r.status_code == 200, r.text
    # Bruno com a versão da lista antiga: só a Ana mudou, então passa
    r = op.put(f"{_L(a)}/equipe/{bruno['id']}", json={"nome": "Bruno Lima", "papel": "vendedor", "telegram": "",
                                                     "whatsapp": "", "versao": bruno["versao"]})
    assert r.status_code == 200, r.text
    # salvar config não mexe na equipe
    v = _ver(op, a, "identidade")
    assert _salvar(op, a, "identidade", {"nome_agente": "Lia"}, v["versao"]).status_code == 200


def test_estoque_editar_um_item_e_depois_outro(op, lojas):
    a, _ = lojas
    cad = op.get(_L(a) + "/estoque").json()["cadastro"]
    criados = []
    for modelo in ("Onix", "HB20"):
        valores = dict(cad["vazio"])
        for c in cad["campos"]:
            if c["obrigatorio"] and not valores.get(c["campo"]):
                valores[c["campo"]] = (c["opcoes"][0] if c.get("opcoes") else
                                       2020 if c["tipo"] == "inteiro" else 50000 if c["tipo"] == "dinheiro" else "Prata")
        valores.update({"modelo": modelo})
        r = op.post(_L(a) + "/estoque", json={"valores": valores, "status": "disponivel", "fotos": ""})
        assert r.status_code == 201, r.text
        criados.append(r.json())
    um, dois = criados
    for item, novo in ((um, "60000"), (dois, "70000")):
        valores = dict(item["versao"])
        valores["preco"] = novo
        r = op.put(f"{_L(a)}/estoque/{item['id']}", json={"valores": valores, "status": "disponivel", "fotos": "",
                                                       "versao": item["versao"]})
        assert r.status_code == 200, r.text
    # o mesmo item de novo, com a versão que voltou do salvar
    valores = dict(r.json()["versao"])
    valores["preco"] = "71000"
    r2 = op.put(f"{_L(a)}/estoque/{dois['id']}", json={"valores": valores, "status": "disponivel", "fotos": "",
                                                    "versao": r.json()["versao"]})
    assert r2.status_code == 200, r2.text


def test_conhecimento_editar_um_documento_e_depois_outro(op, lojas):
    a, _ = lojas
    for titulo in ("Garantia", "Troca"):
        r = op.post(_L(a) + "/conhecimento", json={"titulo": titulo, "texto": f"Texto sobre {titulo.lower()}."})
        assert r.status_code == 201, r.text
    docs = r.json()["documentos"]
    for d in docs:
        r = op.put(f"{_L(a)}/conhecimento/{d['id']}", json={"titulo": d["titulo"], "texto": "Texto novo.",
                                                        "versao": d["versao"]})
        assert r.status_code == 200, r.text
    d = next(x for x in r.json()["documentos"] if x["id"] == docs[-1]["id"])
    r = op.put(f"{_L(a)}/conhecimento/{d['id']}", json={"titulo": d["titulo"], "texto": "Mais um.",
                                                    "versao": d["versao"]})
    assert r.status_code == 200, r.text


# ------------------------------------------------------------ 2) campo que só vale com o valor da loja

def _campo(visao, chave):
    return next(c for c in visao["campos"] if c["chave"] == chave)


def test_taxa_vem_vazia_com_o_padrao_so_como_exemplo(op, lojas):
    from tests.test_op1_api_operador import _confere
    a, _ = lojas
    r = op.get(_L(a) + "/configuracao/financiamento")
    _confere(r, "/lojas/{loja_id}/configuracao/{slug}")
    taxa = _campo(r.json(), "financiamento.taxa_mensal")
    assert taxa["valor"] is None
    assert taxa["exemplo"] and "1,90" in taxa["exemplo"]
    # os outros campos continuam sem exemplo
    assert _campo(r.json(), "financiamento.prazo_maximo_meses")["exemplo"] is None


def test_confirmar_com_a_taxa_vazia_nao_grava_o_padrao(op, lojas):
    from app.lojas import pendentes, tem_valor_proprio
    a, _ = lojas
    v = _ver(op, a, "financiamento")
    valores = {c["chave"]: c["valor"] for c in v["campos"]}
    r = _salvar(op, a, "financiamento", valores, v["versao"], confirmar=True)
    assert r.status_code == 200, r.text
    assert not tem_valor_proprio(a, "financiamento.taxa_mensal")
    assert "financiamento.taxa_mensal" in pendentes(carregar_loja(a))
    assert _campo(r.json(), "financiamento.taxa_mensal")["valor"] is None
    # a loja informa: grava e passa a aparecer
    v = r.json()
    valores["financiamento.taxa_mensal"] = 2.49
    r = _salvar(op, a, "financiamento", valores, v["versao"])
    assert r.status_code == 200, r.text
    assert tem_valor_proprio(a, "financiamento.taxa_mensal")
    assert abs(carregar_loja(a).get("financiamento.taxa_mensal") - 0.0249) < 1e-9
    assert _campo(r.json(), "financiamento.taxa_mensal")["valor"] == 2.49
    # depois de informada, vazio é recusado (não dá para apagar sem querer)
    valores["financiamento.taxa_mensal"] = ""
    r = _salvar(op, a, "financiamento", valores, r.json()["versao"])
    assert r.status_code == 422
    assert abs(carregar_loja(a).get("financiamento.taxa_mensal") - 0.0249) < 1e-9


def test_so_a_taxa_tem_padrao_que_nao_vale():
    assert [c.chave for c in config_tela.CAMPOS if c.so_da_loja] == ["financiamento.taxa_mensal"]


# ------------------------------------------------------------ 3) implantação: opcional não é "feito"

def test_passo_sem_obrigatorio_nao_fica_feito_sem_nada_feito(op, lojas):
    from tests.test_op1_api_operador import _confere
    a, _ = lojas
    r = op.get(_L(a) + "/implantacao")
    _confere(r, "/lojas/{loja_id}/implantacao")
    passos = {p["chave"]: p for p in r.json()["passos"]}
    for chave in ("conhecimento", "base"):
        p = passos[chave]
        assert not p["tudo_feito"]
        assert p["situacao"] == "opcional", p
        assert "ainda não feito" in p["situacao_rotulo"]
    assert passos["conhecimento"]["situacao_rotulo"].startswith("Recomendado")
    assert passos["base"]["situacao_rotulo"].startswith("Opcional")
    assert passos["equipe"]["situacao"] == "falta"
    assert all(p["situacao"] != "feito" or p["tudo_feito"] for p in passos.values())
    # com um documento, o Conhecimento vira feito
    assert op.post(_L(a) + "/conhecimento", json={"titulo": "Garantia", "texto": "Três meses de garantia."}
                   ).status_code == 201
    passos = {p["chave"]: p for p in op.get(_L(a) + "/implantacao").json()["passos"]}
    assert passos["conhecimento"]["situacao"] == "feito"


# ------------------------------------------------------------ 4) estoque vazio sem texto técnico

def test_estoque_sem_texto_tecnico(op, lojas):
    a, _ = lojas
    d = op.get(_L(a) + "/estoque").json()
    assert d["itens"] == []
    assert "cadastro feito neste painel" not in d["fonte"]
    assert "importa" in d["fonte"]
