"""
Maratona 9, OP4: o Instagram no painel do operador. Offline, com a Meta FALSA do IG2 (nenhum pedido sai do
computador), duas lojas (a A nunca vê nada da B).
- situação: conta, chave, webhook do servidor (só sim/não), números da semana;
- comentários tratados (com o item do post e a resposta pública), posts e o item que a legenda cita, "testar uma
  legenda" (nada é enviado), clientes juntados e pedidos de exclusão;
- a configuração dos comentários é o assunto "instagram" (fora da lista da Configuração, sem Desfazer), e salvar
  muda o que o tratamento do comentário faz;
- respostas conferidas com o contrato; nada com emoji.
"""
import json

import pytest

from app import lojas
from app.api.dados import registrar_pedido
from app.api_operador.dependencias import CABECALHO_CSRF
from app.api_operador.main import PREFIXO
from banco import conectar
from tests.test_ig2_comentarios import (_carro, _comentario, _tratar, lojas_ig, meta, sem_redis)  # noqa: F401
from tests.test_op1_api_operador import _cliente, _confere, _entrar, _operador


@pytest.fixture
def op():
    _operador(nome="Op Insta")
    c = _cliente()
    c.headers[CABECALHO_CSRF] = _entrar(c).json()["csrf"]
    return c


def _L(loja):
    return f"{PREFIXO}/lojas/{loja}/instagram"


def _sql(sql, args=()):
    c = conectar()
    try:
        c.execute(sql, args)
        c.commit()
    finally:
        c.close()


def test_situacao_e_comentario_tratado(op, lojas_ig, meta):
    a, b = lojas_ig
    _carro(a, "Civic")
    assert _tratar(a, _comentario()) == "respondido"
    r = op.get(_L(a))
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/instagram")
    d = r.json()
    assert d["modulo_ligado"] and d["comentarios_ligados"] and d["conta"] is not None
    assert d["respondidos_na_ultima_hora"] in (0, 1)        # o relógio do teste é fixo no passado
    assert "token-falso" not in json.dumps(d)
    r = op.get(_L(a) + "/comentarios")
    _confere(r, "/lojas/{loja_id}/instagram/comentarios")
    [c] = r.json()["comentarios"]
    assert c["respondido"] and c["mensagem"] == "Citou o item do post" and "Civic" in (c["item"] or "")
    assert op.get(_L(b) + "/comentarios").json()["comentarios"] == []
    r = op.get(_L(a) + "/posts")
    _confere(r, "/lojas/{loja_id}/instagram/posts")
    [p] = r.json()["posts"]
    assert p["comentarios"] == 1 and "Civic" in (p["item"] or "") and "R$" not in p["mensagem"]
    assert op.get(_L(b) + "/posts").json()["posts"] == []


def test_testar_legenda_nao_envia_nada(op, lojas_ig, meta):
    a, _ = lojas_ig
    _carro(a, "Civic")
    r = op.post(_L(a) + "/posts/testar", json={"legenda": "Honda Civic 2019 revisado"})
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/instagram/posts/testar", "post")
    assert "Civic" in r.json()["item"] and r.json()["item_disponivel"] is True
    r = op.post(_L(a) + "/posts/testar", json={"legenda": "Promoção de fim de semana"})
    assert r.json()["item"] is None and r.json()["caminho"] == "Texto geral"
    assert meta.envios == []


def test_clientes_juntados_e_pedidos_de_exclusao(op, lojas_ig):
    a, b = lojas_ig
    _sql("INSERT INTO clientes_vinculados (loja_id, lead_principal, lead_vinculado, canal_vinculado) "
         "VALUES (?, 'ig:123', '5581999990001', 'whatsapp')", (a,))
    registrar_pedido(a, "resumo-falso", "meta", 3)
    r = op.get(_L(a) + "/clientes-juntados")
    _confere(r, "/lojas/{loja_id}/instagram/clientes-juntados")
    [c] = r.json()["clientes"]
    assert c["canal"] == "WhatsApp" and c["motivo"] == "Mesmo telefone"
    r = op.get(_L(a) + "/pedidos-de-exclusao")
    _confere(r, "/lojas/{loja_id}/instagram/pedidos-de-exclusao")
    [p] = r.json()["pedidos"]
    assert p["apagados"] == 3 and p["origem"] == "Pedido da pessoa pela Meta" and "resumo-falso" not in json.dumps(p)
    assert op.get(_L(b) + "/clientes-juntados").json()["clientes"] == []
    assert op.get(_L(b) + "/pedidos-de-exclusao").json()["pedidos"] == []


def test_configuracao_do_instagram_muda_o_tratamento(op, lojas_ig, meta):
    a, _ = lojas_ig
    r = op.get(f"{PREFIXO}/lojas/{a}/configuracao/instagram")
    assert r.status_code == 200, r.text
    _confere(r, "/lojas/{loja_id}/configuracao/{slug}")
    assert r.json()["pode_desfazer"] is False
    assert "instagram" not in [x["slug"] for x in op.get(f"{PREFIXO}/lojas/{a}/configuracao").json()["assuntos"]]
    assert {c["chave"] for c in r.json()["campos"]} >= {"instagram.responder_comentarios", "instagram.palavras_comentario"}
    r = op.put(f"{PREFIXO}/lojas/{a}/configuracao/instagram",
               json={"valores": {"instagram.responder_comentarios": False}, "confirmar": False,
                     "versao": r.json()["versao"]})
    assert r.status_code == 200, r.text
    lojas.limpar_cache()
    assert _tratar(a, _comentario()) == "desligado"
    assert meta.envios == []


def test_sem_emoji_e_loja_inexistente(op, lojas_ig, meta):
    a, _ = lojas_ig
    _carro(a, "Civic")
    _tratar(a, _comentario())
    for rota in ("", "/comentarios", "/posts", "/clientes-juntados", "/pedidos-de-exclusao"):
        texto = json.dumps(op.get(_L(a) + rota).json(), ensure_ascii=False)
        assert not any(ord(ch) >= 0x1F300 for ch in texto), rota
    assert op.get(_L(99999)).status_code == 404
