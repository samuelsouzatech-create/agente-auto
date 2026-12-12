"""
Gera os dados falsos da API do operador (docs/api/mocks_operador/) a partir das respostas REAIS da API, com uma
loja fictícia no banco de TESTE. Não é teste da suíte (o nome não começa com test_); roda só quando alguém pede:

    python -m pytest -q tests/gerar_mocks_operador.py          (MOCKS_DESTINO=<pasta> para gravar em outro lugar)

Depois: python docs/api/conferir_mocks_operador.py, e no leo-painel-web: npm run mocks:operador.
Só dados fictícios (Loja Exemplo, pessoas de exemplo). Links e códigos trocados por textos de exemplo.
"""
import json
import os
import re
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app import autenticacao
from app import importar_estoque as imp
from app import visao_geral as vg
from app.api_operador.dependencias import CABECALHO_CSRF
from app.api_operador.main import PREFIXO, criar_app
from app.lojas import criar_loja

RAIZ = Path(__file__).resolve().parent.parent
SENHA = "Senha-De-Exemplo-2026"


def _limpar(dados):
    texto = json.dumps(dados, ensure_ascii=False)
    texto = re.sub(r"https://painel\.exemplo/[^\"]+", "https://painel.exemplo/criar-senha/exemplo", texto)
    texto = re.sub(r"https://t\.me/[^\"]+", "https://t.me/LeoAvisosExemploBot?start=exemplo", texto)
    return json.loads(texto)


def test_gerar(monkeypatch):
    destino = Path(os.environ.get("MOCKS_DESTINO") or RAIZ / "docs" / "api" / "mocks_operador")
    indice_arquivo = destino / "_indice.json"
    indice = json.loads(indice_arquivo.read_text(encoding="utf-8"))
    monkeypatch.setenv("TELEGRAM_AVISOS_BOT_NOME", "LeoAvisosExemploBot")
    monkeypatch.setenv("PAINEL_URL", "https://painel.exemplo")
    cliente_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(vg, "cliente_redis", lambda: cliente_redis)

    autenticacao.criar_usuario_com_login(None, "Operador Exemplo", "operador", "operador@exemplo.com", SENHA)
    loja = criar_loja("Loja Exemplo Boa Vista", "veiculos")
    c = TestClient(criar_app(), base_url="https://testserver")
    eu = c.post(PREFIXO + "/auth/entrar", json={"email": "operador@exemplo.com", "senha": SENHA}).json()
    h = {CABECALHO_CSRF: eu["csrf"]}
    L = f"{PREFIXO}/lojas/{loja}"

    def guardar(nome, rota, metodo, resposta, tipo="resposta"):
        assert resposta.status_code < 500, (nome, resposta.text)
        esperado = {"conflito": 409, "recusado": 422, "incompleto": 422, "invalida": 422, "nao_encontrada": 404,
                    "sem_email": 422}.get(nome.rsplit("__", 1)[-1])
        assert esperado is None or resposta.status_code == esperado, (nome, resposta.status_code, resposta.text)
        (destino / f"{nome}.json").write_text(
            json.dumps(_limpar(resposta.json()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        indice[f"{nome}.json"] = {"rota": rota, "metodo": metodo, "status": str(resposta.status_code), "tipo": tipo}

    def pedido(nome, rota, metodo, corpo):
        (destino / f"{nome}.json").write_text(json.dumps(corpo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        indice[f"{nome}.json"] = {"rota": rota, "metodo": metodo, "status": "", "tipo": "pedido"}

    nova = {"nome": "Loja Exemplo Centro", "cidade": "Recife", "fuso": "America/Recife", "segmento": "veiculos"}
    pedido("lojas__pedido_nova", "/lojas", "post", nova)
    guardar("lojas__criada", "/lojas", "post", c.post(PREFIXO + "/lojas", json=nova, headers=h))
    guardar("lojas__nova_invalida", "/lojas", "post",
            c.post(PREFIXO + "/lojas", json={"nome": "", "cidade": "", "fuso": "x", "segmento": "veiculos"}, headers=h))
    guardar("opcoes_nova_loja__ok", "/opcoes/nova-loja", "get", c.get(PREFIXO + "/opcoes/nova-loja"))

    # equipe (antes da ficha, para a ficha ter gente)
    pessoa = {"nome": "Ana Exemplo", "papel": "vendedor", "telegram": "", "whatsapp": "81999990000"}
    pedido("equipe__pedido_nova", "/lojas/{loja_id}/equipe", "post", pessoa)
    guardar("equipe__cadastrada", "/lojas/{loja_id}/equipe", "post", c.post(L + "/equipe", json=pessoa, headers=h))
    eq = c.get(L + "/equipe").json()
    ana = eq["pessoas"][0]
    editada = {**pessoa, "nome": "Ana Exemplo Lima", "versao": ana["versao"]}
    guardar("equipe_pessoa__salva", "/lojas/{loja_id}/equipe/{pessoa_id}", "put",
            c.put(f"{L}/equipe/{ana['id']}", json=editada, headers=h))
    guardar("equipe_pessoa__conflito", "/lojas/{loja_id}/equipe/{pessoa_id}", "put",
            c.put(f"{L}/equipe/{ana['id']}", json=editada, headers=h))
    guardar("equipe_ativo__desativada", "/lojas/{loja_id}/equipe/{pessoa_id}/ativo", "put",
            c.put(f"{L}/equipe/{ana['id']}/ativo", json={"ativo": False}, headers=h))
    c.put(f"{L}/equipe/{ana['id']}/ativo", json={"ativo": True}, headers=h)
    guardar("equipe_telegram__ok", "/lojas/{loja_id}/equipe/{pessoa_id}/telegram", "post",
            c.post(f"{L}/equipe/{ana['id']}/telegram", headers=h))
    guardar("equipe_link_senha__sem_email", "/lojas/{loja_id}/equipe/{pessoa_id}/link-senha", "post",
            c.post(f"{L}/equipe/{ana['id']}/link-senha", headers=h))
    gestor = autenticacao.criar_usuario_com_login(loja, "Bruno Exemplo", "gestor", "bruno@exemplo.com", SENHA)
    guardar("equipe_link_senha__ok", "/lojas/{loja_id}/equipe/{pessoa_id}/link-senha", "post",
            c.post(f"{L}/equipe/{gestor}/link-senha", headers=h))
    guardar("equipe__ok", "/lojas/{loja_id}/equipe", "get", c.get(L + "/equipe"))

    # canais e números de teste
    canal = {"tipo": "telegram", "identificador": "7000000001", "nome_chave": ""}
    pedido("canais__pedido_novo", "/lojas/{loja_id}/canais", "post", canal)
    guardar("canais__ligado", "/lojas/{loja_id}/canais", "post", c.post(L + "/canais", json=canal, headers=h))
    canal_id = c.get(L + "/canais").json()["canais"][0]["id"]
    from app import cofre
    monkeypatch.setattr(cofre, "tem_chave", lambda: True)
    monkeypatch.setattr(cofre, "guardar_token", lambda *a, **k: None)
    guardar("canais_token__guardado", "/lojas/{loja_id}/canais/{canal_id}/token", "put",
            c.put(f"{L}/canais/{canal_id}/token", json={"token": "7000000001:exemplo-que-nao-e-de-verdade"}, headers=h))
    guardar("canais_token__recusado", "/lojas/{loja_id}/canais/{canal_id}/token", "put",
            c.put(f"{L}/canais/{canal_id}/token", json={"token": "9999:outro"}, headers=h))
    guardar("canais_testar__ok", "/lojas/{loja_id}/canais/{canal_id}/testar", "post",
            c.post(f"{L}/canais/{canal_id}/testar", headers=h))
    guardar("canais_ativo__desativado", "/lojas/{loja_id}/canais/{canal_id}/ativo", "put",
            c.put(f"{L}/canais/{canal_id}/ativo", json={"ativo": False}, headers=h))
    c.put(f"{L}/canais/{canal_id}/ativo", json={"ativo": True}, headers=h)
    numero = {"canal": "telegram", "numero": "123456789", "nome": "Celular do teste"}
    pedido("numeros_de_teste__pedido_novo", "/lojas/{loja_id}/numeros-de-teste", "post", numero)
    guardar("numeros_de_teste__cadastrado", "/lojas/{loja_id}/numeros-de-teste", "post",
            c.post(L + "/numeros-de-teste", json=numero, headers=h))
    guardar("numeros_de_teste_telegram__ok", "/lojas/{loja_id}/numeros-de-teste/telegram", "post",
            c.post(L + "/numeros-de-teste/telegram", json={"nome": "Celular do teste"}, headers=h))
    guardar("canais__ok", "/lojas/{loja_id}/canais", "get", c.get(L + "/canais"))
    num_id = c.get(L + "/canais").json()["numeros_de_teste"][0]["id"]
    c.post(L + "/numeros-de-teste", json={**numero, "numero": "987654321", "nome": ""}, headers=h)
    outro = [n["id"] for n in c.get(L + "/canais").json()["numeros_de_teste"] if n["id"] != num_id][0]
    guardar("numeros_de_teste__desativado", "/lojas/{loja_id}/numeros-de-teste/{numero_id}", "delete",
            c.delete(f"{L}/numeros-de-teste/{outro}", headers=h))
    # Correções 1 (A5): o número de teste é também da Ana (equipe): aviso e "Tratar como cliente durante o teste"
    versao_ana = next(p for p in c.get(L + "/equipe").json()["pessoas"] if p["id"] == ana["id"])["versao"]
    c.put(f"{L}/equipe/{ana['id']}", json={**editada, "telegram": "123456789", "versao": versao_ana}, headers=h)
    pedido("numeros_de_teste_tratar__pedido", "/lojas/{loja_id}/numeros-de-teste/{numero_id}/tratar-como-cliente",
           "put", {"ligado": True})
    guardar("numeros_de_teste_tratar__ligado", "/lojas/{loja_id}/numeros-de-teste/{numero_id}/tratar-como-cliente",
            "put", c.put(f"{L}/numeros-de-teste/{num_id}/tratar-como-cliente", json={"ligado": True}, headers=h))
    c.put(f"{L}/numeros-de-teste/{num_id}/tratar-como-cliente", json={"ligado": False}, headers=h)

    # configuração
    guardar("configuracao__ok", "/lojas/{loja_id}/configuracao", "get", c.get(L + "/configuracao"))
    ident = c.get(L + "/configuracao/identidade").json()
    guardar("configuracao_assunto__identidade", "/lojas/{loja_id}/configuracao/{slug}", "get",
            c.get(L + "/configuracao/identidade"))
    for slug in ("atendimento", "financiamento", "plano", "dados"):
        guardar(f"configuracao_assunto__{slug}", "/lojas/{loja_id}/configuracao/{slug}", "get",
                c.get(f"{L}/configuracao/{slug}"))
    salvar = {"valores": {"nome_agente": "Lia", "endereco": "Rua do Exemplo, 100, Boa Vista"},
              "confirmar": True, "versao": ident["versao"]}
    pedido("configuracao_assunto__pedido_salvar", "/lojas/{loja_id}/configuracao/{slug}", "put", salvar)
    guardar("configuracao_assunto__salvo", "/lojas/{loja_id}/configuracao/{slug}", "put",
            c.put(L + "/configuracao/identidade", json=salvar, headers=h))
    guardar("configuracao_assunto__conflito", "/lojas/{loja_id}/configuracao/{slug}", "put",
            c.put(L + "/configuracao/identidade", headers=h,
                  json={**salvar, "valores": {"nome_agente": "Bia"}, "confirmar": False}))
    versao = c.get(L + "/configuracao/atendimento").json()["versao"]   # OPa: a versão é a do assunto
    guardar("configuracao_assunto__recusado", "/lojas/{loja_id}/configuracao/{slug}", "put",
            c.put(L + "/configuracao/atendimento", headers=h,
                  json={"valores": {"atendimento.horario_humano": "25:00-99:00"}, "confirmar": False,
                        "versao": versao}))
    guardar("configuracao_desfazer__ok", "/lojas/{loja_id}/configuracao/{slug}/desfazer", "post",
            c.post(L + "/configuracao/identidade/desfazer", headers=h,
                   json={"versao": c.get(L + "/configuracao/identidade").json()["versao"]}))
    guardar("nome__salvo", "/lojas/{loja_id}/nome", "put",
            c.put(L + "/nome", json={"nome": "Loja Exemplo Boa Vista"}, headers=h))
    guardar("regua__ok", "/lojas/{loja_id}/regua", "get", c.get(L + "/regua"))
    passo = c.get(L + "/regua").json()["passos"][0]["id"]
    guardar("regua_passo__desligado", "/lojas/{loja_id}/regua/{passo_id}", "put",
            c.put(f"{L}/regua/{passo}", json={"ligado": False}, headers=h))
    c.put(f"{L}/regua/{passo}", json={"ligado": True}, headers=h)

    # implantação
    guardar("implantacao__ok", "/lojas/{loja_id}/implantacao", "get", c.get(L + "/implantacao"))
    guardar("implantacao_o_que_pedir__ok", "/lojas/{loja_id}/implantacao/o-que-pedir", "get",
            c.get(L + "/implantacao/o-que-pedir"))
    guardar("implantacao_item__marcado", "/lojas/{loja_id}/implantacao/itens/{item}", "post",
            c.post(L + "/implantacao/itens/teste_conversa", json={"observacao": "Conversa de teste completa"},
                   headers=h))
    guardar("implantacao_item__desmarcado", "/lojas/{loja_id}/implantacao/itens/{item}", "delete",
            c.delete(L + "/implantacao/itens/teste_conversa", headers=h))
    guardar("no_ar__incompleto", "/lojas/{loja_id}/no-ar", "post",
            c.post(L + "/no-ar", json={"nome_digitado": "Loja Exemplo Boa Vista"}, headers=h))
    guardar("lojas_ficha__ok", "/lojas/{loja_id}", "get", c.get(L))
    guardar("lojas_ficha__nao_encontrada", "/lojas/{loja_id}", "get", c.get(PREFIXO + "/lojas/999999"))
    guardar("resumo__ok", "/lojas/{loja_id}/resumo", "get", c.get(L + "/resumo"))

    # sucesso do "Colocar no ar" e do "Reiniciar a demonstração" (regras de app/ trocadas só aqui)
    from app import demo, implantacao, pessoas_de_teste
    monkeypatch.setattr(demo, "reiniciar_demo", lambda loja_id: None)
    monkeypatch.setattr(pessoas_de_teste, "criar_pessoas_de_teste", lambda loja_id, ator: [
        {"papel": p, "nome": n, "email": f"{p}@exemplo.com", "senha": "senha-de-exemplo"}
        for p, n in (("dono", "Dono Exemplo"), ("gestor", "Gestor Exemplo"), ("vendedor", "Vendedor Exemplo"))])
    pedido("demo_reiniciar__pedido", "/lojas/{loja_id}/demo/reiniciar", "post", {"confirmar": True})
    guardar("demo_reiniciar__ok", "/lojas/{loja_id}/demo/reiniciar", "post",
            c.post(L + "/demo/reiniciar", json={"confirmar": True}, headers=h))
    monkeypatch.setattr(implantacao, "faltando_para_o_ar", lambda loja_id: [])
    pedido("no_ar__pedido", "/lojas/{loja_id}/no-ar", "post", {"nome_digitado": "Loja Exemplo Boa Vista"})
    guardar("no_ar__ok", "/lojas/{loja_id}/no-ar", "post",
            c.post(L + "/no-ar", json={"nome_digitado": "Loja Exemplo Boa Vista"}, headers=h))

    indice_arquivo.write_text(json.dumps(dict(sorted(indice.items())), ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")


def test_gerar_op3(monkeypatch):
    """OP3: estoque, conhecimento, recados, registro, mensagens automáticas, base, custos e ver como a loja."""
    from datetime import timedelta

    from app import conhecimento, envio_painel
    from app.ator import como
    from app.mensagens import salvar_mensagem
    from app.recados import registrar_recado
    from app.relogio import agora_utc, dia_local
    from tests.test_s4c_estoque_conhecimento import IndiceFalso

    destino = Path(os.environ.get("MOCKS_DESTINO") or RAIZ / "docs" / "api" / "mocks_operador")
    indice_arquivo = destino / "_indice.json"
    indice = json.loads(indice_arquivo.read_text(encoding="utf-8"))
    falso = IndiceFalso()
    monkeypatch.setattr(conhecimento, "_indice", lambda: falso)

    async def envio(loja_id, canal, lead_id, texto):
        return True
    monkeypatch.setattr(envio_painel, "_despachar", envio)
    cliente_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(vg, "cliente_redis", lambda: cliente_redis)

    autenticacao.criar_usuario_com_login(None, "Operador Exemplo", "operador", "operador@exemplo.com", SENHA)
    loja = criar_loja("Loja Exemplo Boa Vista", "veiculos")
    c = TestClient(criar_app(), base_url="https://testserver")
    eu = c.post(PREFIXO + "/auth/entrar", json={"email": "operador@exemplo.com", "senha": SENHA}).json()
    c.headers[CABECALHO_CSRF] = eu["csrf"]
    L = f"{PREFIXO}/lojas/{loja}"

    def guardar(nome, rota, metodo, resposta, tipo="resposta"):
        assert resposta.status_code < 500, (nome, resposta.text)
        esperado = {"conflito": 409, "recusado": 422}.get(nome.rsplit("__", 1)[-1])
        assert esperado is None or resposta.status_code == esperado, (nome, resposta.status_code, resposta.text)
        assert esperado is not None or resposta.status_code < 300, (nome, resposta.status_code, resposta.text)
        (destino / f"{nome}.json").write_text(
            json.dumps(_limpar(resposta.json()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        indice[f"{nome}.json"] = {"rota": rota, "metodo": metodo, "status": str(resposta.status_code), "tipo": tipo}

    # estoque
    valores = {"marca": "Chevrolet", "modelo": "Onix LT", "ano": 2021, "km": 45000, "cor": "Prata",
               "cambio": "Manual", "preco": 69900}
    guardar("estoque__cadastrado", "/lojas/{loja_id}/estoque", "post",
            c.post(L + "/estoque", json={"valores": valores, "status": "disponivel", "fotos": ""}))
    item = c.get(L + "/estoque").json()["itens"][0]
    c.post(L + "/estoque", json={"valores": {**valores, "marca": "Toyota", "modelo": "Corolla XEi", "ano": 2020,
                                             "preco": 112000, "cambio": "Automático"}, "status": "reservado"})
    guardar("estoque_item__salvo", "/lojas/{loja_id}/estoque/{item_id}", "put",
            c.put(f"{L}/estoque/{item['id']}", json={"valores": {**item["versao"], "preco": 67900},
                                                     "status": "disponivel", "fotos": "", "versao": item["versao"]}))
    guardar("estoque_item__conflito", "/lojas/{loja_id}/estoque/{item_id}", "put",
            c.put(f"{L}/estoque/{item['id']}", json={"valores": {**item["versao"], "preco": 1},
                                                     "status": "disponivel", "fotos": "", "versao": item["versao"]}))
    guardar("estoque__ok", "/lojas/{loja_id}/estoque", "get", c.get(L + "/estoque"))
    guardar("estoque_item__ok", "/lojas/{loja_id}/estoque/{item_id}", "get", c.get(f"{L}/estoque/{item['id']}"))
    campos = c.get(f"{L}/estoque/{item['id']}").json()["campos_da_ficha"]
    guardar("estoque_ficha__salva", "/lojas/{loja_id}/estoque/{item_id}/ficha", "put",
            c.put(f"{L}/estoque/{item['id']}/ficha", json={"ficha": {campos[0]["campo"]: None} if campos else {}}))
    guardar("estoque_desfazer__ok", "/lojas/{loja_id}/estoque/desfazer", "post", c.post(L + "/estoque/desfazer"))
    guardar("estoque_fotos_previa__ok", "/lojas/{loja_id}/estoque/fotos-em-massa/previa", "post",
            c.post(L + "/estoque/fotos-em-massa/previa", json={"nomes": ["chevrolet onix lt 2021-1.jpg", "foto.jpg"]}))
    from tests.conftest import _foto_de_teste
    guardar("estoque_fotos__enviadas", "/lojas/{loja_id}/estoque/fotos-em-massa", "post",
            c.post(L + "/estoque/fotos-em-massa", files=[("arquivos", ("onix-1.jpg", _foto_de_teste(), "image/jpeg"))],
                   data={"destinos": [str(item["id"])]}))
    modelo = c.get(L + "/estoque/importacao/modelo?formato=csv").content
    previa = c.post(L + "/estoque/importacao/previa", files={"arquivo": ("estoque.csv", modelo, "text/csv")})
    guardar("estoque_importacao_previa__ok", "/lojas/{loja_id}/estoque/importacao/previa", "post", previa)
    monkeypatch.setattr(imp, "_chamar_ia", lambda loja_id, prompt: json.dumps(
        {"carros": [{"marca": "Fiat", "modelo": "Uno", "ano": "2015", "cor": "Azul", "preco": "25000"}]}))
    guardar("estoque_importacao_texto__ok", "/lojas/{loja_id}/estoque/importacao/previa-texto", "post",
            c.post(L + "/estoque/importacao/previa-texto", json={"texto": "Fiat Uno 2015 azul 25 mil"}))
    linhas = [{"linha": l["linha"], "valores": l["valores"]} for l in previa.json()["linhas"]]
    guardar("estoque_importacao_confirmar__ok", "/lojas/{loja_id}/estoque/importacao/confirmar", "post",
            c.post(L + "/estoque/importacao/confirmar", json={"origem": "planilha", "linhas": linhas}))
    guardar("estoque_importacao_desfazer__ok", "/lojas/{loja_id}/estoque/importacao/desfazer", "post",
            c.post(L + "/estoque/importacao/desfazer"))
    guardar("estoque_vendido_na_loja__ok", "/lojas/{loja_id}/estoque/{item_id}/vendido-na-loja", "post",
            c.post(f"{L}/estoque/{item['id']}/vendido-na-loja", json={"motivo": "Venda no balcão"}))

    # conhecimento
    guardar("conhecimento__criado", "/lojas/{loja_id}/conhecimento", "post",
            c.post(L + "/conhecimento", json={"titulo": "Garantia", "texto": "Garantia de 3 meses de motor e câmbio."}))
    c.post(L + "/conhecimento", json={"titulo": "Documentos", "texto": "RG, CPF e comprovante de residência."})
    doc = c.get(L + "/conhecimento").json()["documentos"][1]
    guardar("conhecimento_documento__salvo", "/lojas/{loja_id}/conhecimento/{doc_id}", "put",
            c.put(f"{L}/conhecimento/{doc['id']}", json={"titulo": "Garantia", "texto": "Garantia de 6 meses.",
                                                        "versao": doc["versao"]}))
    guardar("conhecimento_documento__conflito", "/lojas/{loja_id}/conhecimento/{doc_id}", "put",
            c.put(f"{L}/conhecimento/{doc['id']}", json={"titulo": "Garantia", "texto": "Um ano.",
                                                        "versao": doc["versao"]}))
    outro = c.get(L + "/conhecimento").json()["documentos"][0]
    guardar("conhecimento_apagar__ok", "/lojas/{loja_id}/conhecimento/{doc_id}/apagar", "post",
            c.post(f"{L}/conhecimento/{outro['id']}/apagar", json={"versao": outro["versao"]}))
    guardar("conhecimento_desfazer__ok", "/lojas/{loja_id}/conhecimento/desfazer", "post",
            c.post(L + "/conhecimento/desfazer"))
    guardar("conhecimento_consulta__ok", "/lojas/{loja_id}/conhecimento/atualizar-consulta", "post",
            c.post(L + "/conhecimento/atualizar-consulta"))
    guardar("conhecimento__ok", "/lojas/{loja_id}/conhecimento", "get", c.get(L + "/conhecimento"))

    # recados
    hoje = dia_local(__import__("app.lojas", fromlist=["carregar_loja"]).carregar_loja(loja), agora_utc())
    with como("Dono Exemplo", "cliente", "painel", loja_id=loja):
        r1 = registrar_recado(loja, "Dono Exemplo", "Revisão grátis para quem fechar esta semana.",
                              hoje + timedelta(days=5), hoje=hoje)
        registrar_recado(loja, "Dono Exemplo", "Loja fechada no feriado.", hoje + timedelta(days=2), hoje=hoje)
    guardar("recados__ok", "/lojas/{loja_id}/recados", "get", c.get(L + "/recados"))
    guardar("recados_desativar__ok", "/lojas/{loja_id}/recados/{recado_id}/desativar", "post",
            c.post(f"{L}/recados/{r1['id']}/desativar"))

    # ver como a loja
    lead = "5581999990001"
    salvar_mensagem(lead, "cliente", "Oi, o Onix ainda está disponível?", loja_id=loja, canal="telegram")
    salvar_mensagem(lead, "agente", "Está sim! Quer agendar uma visita?", loja_id=loja, canal="telegram")
    guardar("ver_como_conversas__ok", "/lojas/{loja_id}/ver-como/conversas", "get", c.get(L + "/ver-como/conversas"))
    guardar("ver_como_conversa__ok", "/lojas/{loja_id}/ver-como/conversas/{lead_id}", "get",
            c.get(f"{L}/ver-como/conversas/{lead}"))
    guardar("ver_como_assumir__ok", "/lojas/{loja_id}/ver-como/conversas/{lead_id}/assumir", "post",
            c.post(f"{L}/ver-como/conversas/{lead}/assumir"))
    guardar("ver_como_responder__ok", "/lojas/{loja_id}/ver-como/conversas/{lead_id}/responder", "post",
            c.post(f"{L}/ver-como/conversas/{lead}/responder", json={"texto": "Pode vir amanhã às 10h."}))
    disponivel = c.get(f"{L}/ver-como/conversas/{lead}").json()["itens_para_venda"]
    if disponivel:
        guardar("ver_como_venda__ok", "/lojas/{loja_id}/ver-como/conversas/{lead_id}/venda", "post",
                c.post(f"{L}/ver-como/conversas/{lead}/venda", json={
                    "item_id": disponivel[0]["id"], "data_venda": hoje.isoformat(), "forma": "financiado",
                    "meses": 48}))
    guardar("ver_como_devolver__ok", "/lojas/{loja_id}/ver-como/conversas/{lead_id}/devolver", "post",
            c.post(f"{L}/ver-como/conversas/{lead}/devolver"))
    guardar("ver_como_leads__ok", "/lojas/{loja_id}/ver-como/leads", "get", c.get(L + "/ver-como/leads"))
    guardar("ver_como_resultado__ok", "/lojas/{loja_id}/ver-como/resultado", "get", c.get(L + "/ver-como/resultado"))
    guardar("ver_como_pausar__ok", "/lojas/{loja_id}/ver-como/pausar", "post",
            c.post(L + "/ver-como/pausar", json={"motivo": "Feriado"}))
    guardar("ver_como_retomar__ok", "/lojas/{loja_id}/ver-como/retomar", "post", c.post(L + "/ver-como/retomar"))
    guardar("ver_como_bloquear__ok", "/lojas/{loja_id}/ver-como/bloqueios", "post",
            c.post(L + "/ver-como/bloqueios", json={"lead_id": lead, "tipo": "todos", "todos": True}))
    marcado = c.get(L + "/ver-como/acompanhamento").json()["marcados"]
    guardar("ver_como_acompanhamento__ok", "/lojas/{loja_id}/ver-como/acompanhamento", "get",
            c.get(L + "/ver-como/acompanhamento"))
    if marcado:
        guardar("ver_como_desbloquear__ok", "/lojas/{loja_id}/ver-como/bloqueios/{bloqueio_id}/desfazer", "post",
                c.post(f"{L}/ver-como/bloqueios/{marcado[0]['id']}/desfazer"))

    # mensagens automáticas
    for aba in ("agora", "mes", "resultado", "base"):
        guardar(f"mensagens_{aba}__ok", f"/lojas/{{loja_id}}/mensagens/{aba}", "get", c.get(f"{L}/mensagens/{aba}"))
    guardar("configuracao_assunto__regras", "/lojas/{loja_id}/configuracao/{slug}", "get",
            c.get(L + "/configuracao/regras"))

    # base de clientes (a loja fictícia liga pós-venda e retomada, como uma loja que contratou)
    from tests.test_comportamento_etapa2_api import configurar_loja
    from app.lojas import carregar_loja as _carregar
    configurar_loja(loja, "Loja Exemplo Boa Vista",
                    {**_carregar(loja).config, "modulos": {**_carregar(loja).config.get("modulos", {}),
                                                            "pos_venda": True, "remarketing": True},
                     "remarketing": {**_carregar(loja).config.get("remarketing", {}), "limite_mensal": 200}})
    csv = ("telefone,nome,carro,data_compra,pagamento,meses\n81999990002,Ana Exemplo,Onix,10/01/2024,financiado,48\n"
           "81999990003,Bruno Exemplo,,,,\n123,Linha ruim,,,,\n").encode("utf-8")
    guardar("clientes_previa__ok", "/lojas/{loja_id}/clientes/previa", "post",
            c.post(L + "/clientes/previa", files={"arquivo": ("base.csv", csv, "text/csv")}))
    guardar("clientes_importar__ok", "/lojas/{loja_id}/clientes/importar", "post",
            c.post(L + "/clientes/importar", files={"arquivo": ("base.csv", csv, "text/csv")},
                   data={"consentimento": "true"}))
    guardar("mensagens_base_agendar__ok", "/lojas/{loja_id}/mensagens/base/agendar", "post",
            c.post(L + "/mensagens/base/agendar"))
    guardar("mensagens_reativacao__ok", "/lojas/{loja_id}/mensagens/reativacao", "post",
            c.post(L + "/mensagens/reativacao", json={"meses": 6, "publico": "todos", "maximo": 50}))
    guardar("mensagens_reativacao_cancelar__ok", "/lojas/{loja_id}/mensagens/reativacao", "delete",
            c.delete(L + "/mensagens/reativacao"))
    imp_id = c.get(L + "/clientes").json()["importacoes"][0]["id"]
    guardar("clientes__ok", "/lojas/{loja_id}/clientes", "get", c.get(L + "/clientes"))
    guardar("clientes_desfazer__ok", "/lojas/{loja_id}/clientes/importacoes/{importacao_id}/desfazer", "post",
            c.post(f"{L}/clientes/importacoes/{imp_id}/desfazer", json={"confirmar": True}))

    # registro e custos
    guardar("registro_loja__ok", "/lojas/{loja_id}/registro", "get", c.get(L + "/registro"))
    guardar("registro__ok", "/registro", "get", c.get(PREFIXO + "/registro"))
    custos = c.get(PREFIXO + "/custos").json()
    it = custos["itens_de_preco"][0]
    guardar("custos_precos__salvo", "/custos/precos", "post",
            c.post(PREFIXO + "/custos/precos", json={"item": it["valor"], "valor": 0.3, "moeda": it["moeda"],
                                                    "vigente_desde": custos["hoje"]}))
    preco = c.get(PREFIXO + "/custos").json()["precos"][0]
    guardar("custos_recalcular__ok", "/custos/recalcular", "post",
            c.post(PREFIXO + "/custos/recalcular", json={"ano": custos["mes"]["ano"], "mes": custos["mes"]["mes"]}))
    guardar("custos__ok", "/custos", "get", c.get(PREFIXO + "/custos"))
    guardar("custos_12_meses__ok", "/custos/12-meses", "get", c.get(PREFIXO + "/custos/12-meses"))
    guardar("custos_precos__apagado", "/custos/precos/{preco_id}", "delete",
            c.delete(f"{PREFIXO}/custos/precos/{preco['id']}"))
    # SE6: teto diário de IA de todas as lojas (mudar e desfazer)
    guardar("custos_teto_geral__ok", "/custos/teto-geral", "post",
            c.post(PREFIXO + "/custos/teto-geral", json={"valor": 20}))
    guardar("custos_teto_geral_desfazer__ok", "/custos/teto-geral/desfazer", "post",
            c.post(PREFIXO + "/custos/teto-geral/desfazer"))

    indice_arquivo.write_text(json.dumps(dict(sorted(indice.items())), ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")


def test_gerar_op4(monkeypatch):
    """OP4: Instagram (com a Meta falsa do IG2; nada sai do computador)."""
    import asyncio

    from app import canais, comentarios_instagram as ci, lojas
    from app.api.dados import registrar_pedido
    from app.estado_loja import colocar_no_ar
    from banco import conectar
    from tests.test_ig2_comentarios import AGORA, MetaFalsa, _carro, _comentario

    destino = Path(os.environ.get("MOCKS_DESTINO") or RAIZ / "docs" / "api" / "mocks_operador")
    indice_arquivo = destino / "_indice.json"
    indice = json.loads(indice_arquivo.read_text(encoding="utf-8"))
    cliente_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(vg, "cliente_redis", lambda: cliente_redis)
    falsa = MetaFalsa()
    monkeypatch.setattr(ci, "FABRICA_DO_CANAL", falsa.canal)
    monkeypatch.setenv("INSTAGRAM_TOKEN_EXEMPLO", "token-de-exemplo")

    autenticacao.criar_usuario_com_login(None, "Operador Exemplo", "operador", "operador@exemplo.com", SENHA)
    loja = criar_loja("Loja Exemplo Boa Vista", "veiculos")
    colocar_no_ar(loja)
    canais.cadastrar_canal(loja, "instagram", "17841400000000001", "INSTAGRAM_TOKEN_EXEMPLO")
    lojas.salvar_config(loja, {"modulos.instagram": True, "instagram.responder_comentarios": True}, "exemplo")
    _carro(loja, "Civic")
    asyncio.run(ci.tratar_comentario(loja, _comentario(), agora=AGORA))
    c2 = conectar()
    c2.execute("INSERT INTO clientes_vinculados (loja_id, lead_principal, lead_vinculado, canal_vinculado) "
               "VALUES (?, 'ig:123', '5581999990001', 'whatsapp')", (loja,))
    c2.commit()
    c2.close()
    registrar_pedido(loja, "resumo-de-exemplo", "meta", 4)

    c = TestClient(criar_app(), base_url="https://testserver")
    eu = c.post(PREFIXO + "/auth/entrar", json={"email": "operador@exemplo.com", "senha": SENHA}).json()
    c.headers[CABECALHO_CSRF] = eu["csrf"]
    L = f"{PREFIXO}/lojas/{loja}/instagram"

    def guardar(nome, rota, metodo, resposta):
        assert resposta.status_code < 300, (nome, resposta.status_code, resposta.text)
        (destino / f"{nome}.json").write_text(
            json.dumps(_limpar(resposta.json()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        indice[f"{nome}.json"] = {"rota": rota, "metodo": metodo, "status": str(resposta.status_code),
                                  "tipo": "resposta"}

    guardar("instagram__ok", "/lojas/{loja_id}/instagram", "get", c.get(L))
    guardar("instagram_comentarios__ok", "/lojas/{loja_id}/instagram/comentarios", "get", c.get(L + "/comentarios"))
    guardar("instagram_posts__ok", "/lojas/{loja_id}/instagram/posts", "get", c.get(L + "/posts"))
    guardar("instagram_testar__ok", "/lojas/{loja_id}/instagram/posts/testar", "post",
            c.post(L + "/posts/testar", json={"legenda": "Honda Civic 2019 automático, revisado."}))
    guardar("instagram_juntados__ok", "/lojas/{loja_id}/instagram/clientes-juntados", "get",
            c.get(L + "/clientes-juntados"))
    guardar("instagram_exclusao__ok", "/lojas/{loja_id}/instagram/pedidos-de-exclusao", "get",
            c.get(L + "/pedidos-de-exclusao"))
    guardar("configuracao_assunto__instagram", "/lojas/{loja_id}/configuracao/{slug}", "get",
            c.get(f"{PREFIXO}/lojas/{loja}/configuracao/instagram"))
    indice_arquivo.write_text(json.dumps(dict(sorted(indice.items())), ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")


def test_gerar_op5(monkeypatch):
    """OP5: período de experiência e o relatório (com dados de exemplo gravados no banco de teste)."""
    from datetime import timedelta

    from app.estado_loja import colocar_no_ar
    from app.relogio import agora_utc, dia_local, para_banco
    from app.lojas import carregar_loja
    from banco import conectar

    destino = Path(os.environ.get("MOCKS_DESTINO") or RAIZ / "docs" / "api" / "mocks_operador")
    indice_arquivo = destino / "_indice.json"
    indice = json.loads(indice_arquivo.read_text(encoding="utf-8"))
    cliente_redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(vg, "cliente_redis", lambda: cliente_redis)

    autenticacao.criar_usuario_com_login(None, "Operador Exemplo", "operador", "operador@exemplo.com", SENHA)
    loja = criar_loja("Loja Exemplo Boa Vista", "veiculos")
    outra = criar_loja("Loja Exemplo Casa Forte", "veiculos")
    em_teste = criar_loja("Loja Exemplo Graças", "veiculos")
    terceira = criar_loja("Loja Exemplo Espinheiro", "veiculos")     # M10 OB5: uma experiência por loja
    for l in (loja, outra, terceira):
        colocar_no_ar(l)

    c = TestClient(criar_app(), base_url="https://testserver")
    eu = c.post(PREFIXO + "/auth/entrar", json={"email": "operador@exemplo.com", "senha": SENHA}).json()
    c.headers[CABECALHO_CSRF] = eu["csrf"]
    L = f"{PREFIXO}/lojas/{loja}/experiencia"
    R = "/lojas/{loja_id}/experiencia"

    def guardar(nome, rota, metodo, resposta, esperado=200):
        assert resposta.status_code == esperado, (nome, resposta.status_code, resposta.text)
        (destino / f"{nome}.json").write_text(
            json.dumps(_limpar(resposta.json()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        indice[f"{nome}.json"] = {"rota": rota, "metodo": metodo, "status": str(resposta.status_code),
                                  "tipo": "resposta" if esperado < 300 else "erro"}

    guardar("experiencia__nenhuma", R, "get", c.get(L))
    guardar("experiencia_iniciar__recusado", R + "/iniciar", "post",
            c.post(f"{PREFIXO}/lojas/{em_teste}/experiencia/iniciar", json={}), 422)
    guardar("experiencia_iniciar__ok", R + "/iniciar", "post", c.post(L + "/iniciar", json={}))
    # 12 dias atrás: hoje é o dia 13 de 14 (aparece o aviso "Falta 1 dia").
    agora = agora_utc()
    inicio = dia_local(carregar_loja(loja), agora) - timedelta(days=12)
    con = conectar()
    con.execute("UPDATE experiencias SET inicio = ? WHERE loja_id = ?", (inicio.isoformat(), loja))
    for i, (lead, nome) in enumerate((("5581999990001", "Carla"), ("5581999990002", "Rafael"),
                                       ("5581999990003", "Bruna"))):
        quando = agora - timedelta(days=10 - 3 * i, hours=2)
        con.execute("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) "
                    "VALUES (?, ?, 'whatsapp', 'cliente', 'Oi, ainda tem o carro?', ?)", (lead, loja, para_banco(quando)))
        con.execute("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo, criado_em) "
                    "VALUES (?, ?, 'whatsapp', 'leo', 'Tem sim.', ?)",
                    (lead, loja, para_banco(quando + timedelta(seconds=35 + 10 * i))))
    con.execute("INSERT INTO agendamentos (lead_id, loja_id, nome_cliente, tipo, data_hora, criado_em) VALUES "
                "('5581999990001', ?, 'Carla', 'visita', '2026-12-20 10:00', ?)",
                (loja, para_banco(agora - timedelta(days=9))))
    con.execute("INSERT INTO handoffs (lead_id, loja_id, motivo, criado_em, assumido_em) VALUES "
                "('5581999990002', ?, 'quer negociar', ?, ?)",
                (loja, para_banco(agora - timedelta(days=7)), para_banco(agora - timedelta(days=7) + timedelta(minutes=4))))
    con.execute("INSERT INTO uso_custos (loja_id, lead_id, canal, execucao_id, custo_llm, custo_meta, criado_em) VALUES "
                "(?, '5581999990001', 'whatsapp', 'exemplo', 0.42, 0, ?)", (loja, para_banco(agora - timedelta(days=8))))
    con.commit()
    con.close()
    guardar("experiencia__ok", R, "get", c.get(L))
    guardar("experiencia_relatorio__ok", R + "/relatorio", "get", c.get(L + "/relatorio"))
    guardar("experiencia_prorrogar__ok", R + "/prorrogar", "post", c.post(L + "/prorrogar", json={"dias": 7}))
    guardar("experiencia_prorrogar__recusado", R + "/prorrogar", "post", c.post(L + "/prorrogar", json={"dias": 0}), 422)
    O = f"{PREFIXO}/lojas/{outra}/experiencia"
    c.post(O + "/iniciar", json={"dias": 14})
    guardar("experiencia_converter__ok", R + "/converter", "post", c.post(O + "/converter"))
    guardar("experiencia_iniciar__ja_teve", R + "/iniciar", "post", c.post(O + "/iniciar", json={"dias": 14}), 422)
    T = f"{PREFIXO}/lojas/{terceira}/experiencia"                       # M10 OB5: a 2ª não começa; encerrar em outra
    c.post(T + "/iniciar", json={"dias": 14})
    amanha = (dia_local(carregar_loja(terceira), agora) + timedelta(days=1)).isoformat()
    guardar("experiencia_encerrar__ok", R + "/encerrar", "post",
            c.post(T + "/encerrar", json={"dia": amanha, "hora": "18:00"}))
    guardar("configuracao_assunto__experiencia", "/lojas/{loja_id}/configuracao/{slug}", "get",
            c.get(f"{PREFIXO}/lojas/{loja}/configuracao/experiencia"))
    guardar("visao_geral__com_experiencia", "/visao-geral", "get", c.get(PREFIXO + "/visao-geral"))
    indice_arquivo.write_text(json.dumps(dict(sorted(indice.items())), ensure_ascii=False, indent=2) + "\n",
                              encoding="utf-8")
