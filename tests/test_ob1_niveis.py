"""
M10 OB1 (decisão do Samuel e do analista, 08/12/2026): configurações em 3 níveis a partir de UMA lista.
- todo campo tem nível (essencial, quando_pede, avancado) e a lista bate com o pedido;
- a implantação pede só o essencial (?nivel=essencial) e a versão continua a do assunto inteiro (sem 409);
- "a confirmar" só em horário, endereço e taxa; "Colocar no ar" trava por eles (taxa só se a loja simula);
- avançado: "Personalizado" quando o valor sai do padrão, e o padrão vem para o botão "Voltar ao padrão do produto".
Duas lojas: o que uma faz não muda a outra.
"""
import pytest

from app import config_tela, implantacao
from app.lojas import EDITAVEIS, carregar_loja, salvar_config
from tests.test_op2_api_operador import NOME_OP, _L, lojas, op  # noqa: F401  (fixtures)
from tests.test_opa_painel import _salvar, _ver

E, Q, A = config_tela.ESSENCIAL, config_tela.QUANDO_PEDE, config_tela.AVANCADO


# ------------------------------------------------------------ a lista única

def test_todo_campo_tem_nivel_e_so_os_campos_que_existem():
    chaves = {c.chave for c in config_tela.CAMPOS}
    assert set(config_tela.NIVEL_DO_CAMPO) == chaves
    assert set(config_tela.NIVEL_DO_CAMPO.values()) <= set(config_tela.NIVEIS)
    # nenhum campo saiu do código (o módulo WhatsApp nunca teve tela: config_tela.MODULOS_SEM_TELA)
    assert chaves == set(EDITAVEIS) - {f"modulos.{m}" for m in config_tela.MODULOS_SEM_TELA}


@pytest.mark.parametrize("chave, nivel", [
    # essencial: nome, endereço, horário, financiamento, módulos, limite mensal, envio real, experiência
    ("nome_agente", E), ("endereco", E), ("atendimento.horario_humano", E), ("atendimento.dias_humano", E),
    ("financiamento.taxa_mensal", E), ("financiamento.entrada_minima_pct", E), ("financiamento.prazo_maximo_meses", E),
    ("modulos.remarketing", E), ("remarketing.limite_mensal", E), ("envio_real.remarketing", E),
    ("experiencia.dias_padrao", E),
    # quando a loja pede: tom, horário e dias de envio, carência, revisão do pós-venda, palavras do Instagram
    ("tom", Q), ("remarketing.horario_envio", Q), ("remarketing.dias_envio", Q), ("remarketing.carencia_dias", Q),
    ("pos_venda.revisao_meses", Q), ("instagram.palavras_comentario", Q),
    # avançado: cutucada, 1º toque, toques 48/48/120, faixa 9-20, máximos, juntar mensagens, vendedor sumido,
    # fechar parado, reabordar troca, modo sombra
    ("remarketing.cutucada_min", A), ("remarketing.primeiro_toque_h", A), ("remarketing.intervalos_h", A),
    ("remarketing.faixa_inicio", A), ("remarketing.faixa_fim", A), ("remarketing.max_por_dia", A),
    ("remarketing.max_toques_30d", A), ("atendimento.debounce_s", A), ("handoff.assumido_reaviso_min", A),
    ("handoff.assumido_gestor_min", A), ("handoff.assumido_leo_volta_min", A), ("handoff.fechar_parado_h", A),
    ("pos_venda.troca_avista_meses", A), ("modo_sombra", A),
])
def test_nivel_de_cada_campo_do_pedido(chave, nivel):
    assert config_tela.nivel(chave) == nivel


def test_marca_a_confirmar_so_em_horario_endereco_e_taxa(lojas):
    a, _ = lojas
    faltam = config_tela.chaves_a_confirmar(carregar_loja(a))
    assert faltam <= set(config_tela.CHAVES_COM_SELO)
    assert "tom" not in faltam and "nome_agente" not in faltam
    assert "financiamento.taxa_mensal" not in faltam          # nunca informada: não há o que confirmar


# ------------------------------------------------------------ API: nível, versão, personalizado

def test_implantacao_pede_so_o_essencial_e_a_versao_e_do_assunto_inteiro(op, lojas):
    a, _ = lojas
    tudo = _ver(op, a, "identidade")
    so = op.get(_L(a) + "/configuracao/identidade?nivel=essencial").json()
    assert {c["chave"] for c in so["campos"]} == {"nome_agente", "cidade", "endereco", "fuso"}
    assert all(c["nivel"] == E for c in so["campos"])
    assert so["versao"] == tudo["versao"]
    assert {c["chave"] for c in tudo["campos"]} >= {"tom", "aceita_troca"}
    # salvar pela tela da implantação (só os essenciais) e depois o assunto inteiro: nenhum 409
    r = op.put(_L(a) + "/configuracao/identidade?nivel=essencial",
               json={"valores": {"endereco": "Rua da Aurora, 10"}, "confirmar": True, "versao": so["versao"]})
    assert r.status_code == 200, r.text
    assert {c["chave"] for c in r.json()["campos"]} == {"nome_agente", "cidade", "endereco", "fuso"}
    depois = _ver(op, a, "identidade")
    assert _salvar(op, a, "identidade", {"tom": "bem direto"}, depois["versao"]).status_code == 200
    assert op.get(_L(a) + "/configuracao/identidade?nivel=outro").status_code == 422


def test_avancado_mostra_personalizado_e_o_padrao_do_produto(op, lojas):
    a, b = lojas
    plano = _ver(op, a, "plano")
    cutucada = next(c for c in plano["campos"] if c["chave"] == "remarketing.cutucada_min")
    assert cutucada["nivel"] == A and cutucada["personalizado"] is False and cutucada["valor_padrao"] == 5
    assert plano["aviso_avancado"] == "Decisão de produto; mude só com motivo."
    r = _salvar(op, a, "plano", {"remarketing.cutucada_min": 15}, plano["versao"])
    assert r.status_code == 200, r.text
    cutucada = next(c for c in r.json()["campos"] if c["chave"] == "remarketing.cutucada_min")
    assert cutucada["personalizado"] is True and cutucada["valor"] == 15
    # voltar ao padrão = salvar o valor_padrao (vai ao Registro e tem Desfazer, como toda mudança)
    r = _salvar(op, a, "plano", {"remarketing.cutucada_min": cutucada["valor_padrao"]}, r.json()["versao"])
    cutucada = next(c for c in r.json()["campos"] if c["chave"] == "remarketing.cutucada_min")
    assert cutucada["personalizado"] is False and r.json()["desfazer"] is not None
    outra = next(c for c in _ver(op, b, "plano")["campos"] if c["chave"] == "remarketing.cutucada_min")
    assert outra["personalizado"] is False                     # a loja B não mudou


def test_quando_pede_nao_tem_marca_a_confirmar(op, lojas):
    a, _ = lojas
    for slug in ("identidade", "atendimento", "plano", "instagram", "regras"):
        for c in _ver(op, a, slug)["campos"]:
            if c["nivel"] != E or c["chave"] not in config_tela.CHAVES_COM_SELO:
                assert c["a_confirmar"] is False, (slug, c["chave"])


# ------------------------------------------------------------ "Colocar no ar"

def _item(loja, chave):
    return next(i for i in implantacao.checklist(loja) if i["chave"] == chave)


def test_identidade_pede_endereco_confirmado_nao_nome_nem_tom(op, lojas):
    a, b = lojas
    assert "endereço confirmado" in _item(a, "identidade")["detalhe"]
    salvar_config(a, {"endereco": "Av. Boa Viagem, 1", "cidade": "Recife"}, NOME_OP)
    assert _item(a, "identidade")["feito"] is True                          # nome e tom continuam no padrão
    assert "endereço confirmado" in _item(b, "identidade")["detalhe"]       # a loja B continua pendente


def test_horario_trava_ate_confirmar_e_fuso_nao_trava(op, lojas):
    a, _ = lojas
    assert _item(a, "horario")["feito"] is False
    salvar_config(a, {"atendimento.horario_humano": "09:00-18:00", "atendimento.dias_humano": [0, 1, 2, 3, 4, 5]},
                  NOME_OP)
    assert _item(a, "horario")["feito"] is True


def test_taxa_informada_e_a_confirmar_trava_o_ar(op, lojas):
    """Taxa nunca informada: recomendada (não trava). Informada mas ainda "a confirmar": obrigatória (trava)."""
    a, _ = lojas
    item = _item(a, "taxa_financiamento")
    assert item["nivel"] == implantacao.RECOMENDADO and item["feito"] is False
    salvar_config(a, {"financiamento.taxa_mensal": 0.0199}, NOME_OP)        # salvar já confirma
    assert _item(a, "taxa_financiamento")["feito"] is True
    from app.lojas import limpar_cache
    from banco import conectar
    import json
    conexao = conectar()                     # força o estado "informada e a confirmar" (importação antiga, por ex.)
    try:
        cfg = json.loads(conexao.execute("SELECT config FROM lojas WHERE id = ?", (a,)).fetchone()["config"])
        cfg["_confirmados"] = [c for c in cfg.get("_confirmados", []) if c != "financiamento.taxa_mensal"]
        conexao.execute("UPDATE lojas SET config = ? WHERE id = ?", (json.dumps(cfg), a))
        conexao.commit()
    finally:
        conexao.close()
    limpar_cache()
    item = _item(a, "taxa_financiamento")
    assert item["nivel"] == implantacao.OBRIGATORIO and item["feito"] is False
    assert "Taxa do financiamento" in implantacao.faltando_para_o_ar(a)
