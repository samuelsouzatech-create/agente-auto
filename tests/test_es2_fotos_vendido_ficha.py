"""
ES2 (Maratona 8): fotos em massa, "vendido na loja" e ficha completa. OFFLINE, duas lojas.

1. Fotos em massa: o nome do arquivo liga ao carro (código da loja ou "marca modelo ano", com o número
   de ordem no fim); sem par = a pessoa escolhe; a prévia não grava; a confirmação passa pelo MESMO
   preparo (estoque.adicionar_fotos) na ordem do número; carro sem foto: a primeira vira a capa.
2. Vendido na loja (balcão): com motivo, indisponível NA HORA (consultar_estoque e detalhes_veiculo já
   não oferecem), sem linha em vendas; registrar_venda continua o caminho da venda com cliente.
3. Ficha completa: campos opcionais do ramo, validados; a ferramenta detalhes_veiculo devolve só o que
   foi preenchido; laudo/IPVA respondidos pela ficha NÃO abrem chamado (leilão continua abrindo).
4. Histórico de preço: cada mudança, com antes, depois e quem.
5. A loja A nunca enxerga a B. Migração 31 sobe da 30 sem perder dado; precos_estoque está na tranca.
"""
from __future__ import annotations

import io

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from PIL import Image

import banco
import app.core.turno  # noqa: F401  (M10 OB5: as guardas acham o turno em sys.modules; sozinho, ninguém o carregava)
from app import estoque
from app import fotos_em_massa as massa
from app.ator import como
from app.core.pos_processamento import Contexto, chamado_pelo_codigo
from app.estado_loja import colocar_no_ar
from app.lojas import criar_loja
from banco import conectar
from segmentos.veiculos import ficha as ficha_do_ramo


def _ler(sql, args=()):
    c = conectar()
    try:
        return [dict(l) for l in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def _png(cor=(200, 30, 30)) -> bytes:
    saida = io.BytesIO()
    Image.new("RGB", (64, 48), cor).save(saida, "PNG")
    return saida.getvalue()


def _carro(loja, modelo="Onix LT", codigo=None, ano=2021, preco=72000, status="disponivel"):
    with como("Dona", "cliente", "api", loja):
        novo = estoque.adicionar_carro("Chevrolet", modelo, ano, 41000, "Prata", "Manual", preco, "disponivel", "",
                                       loja_id=loja)
    c = conectar()                     # "vendido" só por registrar_venda: aqui o teste põe direto no banco
    c.execute("UPDATE estoque SET codigo_loja = ?, status = ? WHERE id = ?", (codigo, status, novo))
    c.commit()
    c.close()
    return novo


@pytest.fixture
def loja_a():
    loja = criar_loja("Loja A ES2")
    colocar_no_ar(loja)
    return loja


@pytest.fixture
def loja_b():
    loja = criar_loja("Loja B ES2")
    colocar_no_ar(loja)
    return loja


@pytest.fixture
def deposito(tmp_path, monkeypatch):
    monkeypatch.setenv("LEO_FOTOS_PASTA", str(tmp_path / "fotos"))
    monkeypatch.delenv("LEO_FOTOS_DESTINO", raising=False)
    return tmp_path


# ================================================================== 1. fotos em massa
def test_previa_liga_pelo_codigo_e_pelo_nome_e_nao_grava(loja_a):
    onix = _carro(loja_a, codigo="AB-12")
    tracker = _carro(loja_a, modelo="Tracker", ano=2022)
    feita = massa.previa(loja_a, ["AB-12-2.jpg", "ab12_1.JPG", "chevrolet tracker 2022 (3).png",
                                  "IMG_4410.jpg"])
    por_arquivo = {a["arquivo"]: a for a in feita["arquivos"]}
    assert por_arquivo["AB-12-2.jpg"]["item_id"] == onix and por_arquivo["AB-12-2.jpg"]["ordem"] == 2
    assert por_arquivo["ab12_1.JPG"]["item_id"] == onix
    assert por_arquivo["chevrolet tracker 2022 (3).png"]["item_id"] == tracker
    assert por_arquivo["IMG_4410.jpg"]["item_id"] is None
    assert por_arquivo["IMG_4410.jpg"]["mensagem"] == massa.SEM_PAR
    assert {i["item_id"] for i in feita["itens"]} == {onix, tracker}
    assert _ler("SELECT fotos FROM estoque WHERE id = ?", (onix,))[0]["fotos"] in ("", None)


def test_nome_que_serve_para_dois_carros_pede_escolha(loja_a):
    _carro(loja_a)
    _carro(loja_a)
    linha = massa.previa(loja_a, ["chevrolet onix lt 2021-1.jpg"])["arquivos"][0]
    assert linha["item_id"] is None and linha["mensagem"] == massa.VARIOS


def test_confirmar_usa_o_preparo_na_ordem_e_a_primeira_e_a_capa(loja_a, deposito, monkeypatch):
    onix = _carro(loja_a, codigo="AB12")
    chamadas = []
    original = estoque.adicionar_fotos
    monkeypatch.setattr(estoque, "adicionar_fotos",
                        lambda cid, arqs, *, loja_id: chamadas.append([n for n, _ in arqs]) or
                        original(cid, arqs, loja_id=loja_id))
    with como("Dona", "cliente", "api", loja_a):
        feito = massa.confirmar(loja_a, [("AB12-2.jpg", _png((1, 2, 3))), ("AB12-1.jpg", _png((9, 9, 9))),
                                         ("solta.jpg", _png()), ("nao-e-foto.jpg", b"texto")],
                                [onix, onix, 0, onix])
    # ordem pelo número do fim (sem número = antes); "solta.jpg" (0 = não enviar) não foi
    assert chamadas == [["nao-e-foto.jpg", "AB12-1.jpg", "AB12-2.jpg"]]
    assert feito["enviadas"] == 2 and feito["itens"] == 1
    assert [n for n, _ in feito["recusadas"]] == ["nao-e-foto.jpg"]
    fotos = _ler("SELECT fotos FROM estoque WHERE id = ?", (onix,))[0]["fotos"].split(", ")
    assert len(fotos) == 2                                     # depósito; a primeira (AB12-1) é a capa
    assert all(f.endswith(".jpg") and "AB12" not in f for f in fotos)


def test_confirmar_nao_manda_foto_para_carro_de_outra_loja_nem_vendido(loja_a, loja_b, deposito):
    da_b = _carro(loja_b)
    vendido = _carro(loja_a, status="vendido")
    assert {i["item_id"] for i in massa.previa(loja_a, ["x.jpg"])["itens"]} == set()   # nada da B, nem vendido
    with como("Dona", "cliente", "api", loja_a):
        feito = massa.confirmar(loja_a, [("a.jpg", _png()), ("b.jpg", _png())], [da_b, vendido])
    assert feito["enviadas"] == 0 and len(feito["recusadas"]) == 2
    assert _ler("SELECT fotos FROM estoque WHERE id = ?", (da_b,))[0]["fotos"] in ("", None)


def test_limites_da_massa(loja_a):
    with pytest.raises(ValueError):
        massa.previa(loja_a, ["a.jpg"] * (massa.MAX_ARQUIVOS + 1))
    with pytest.raises(ValueError):
        massa.confirmar(loja_a, [("a.jpg", b"")], [])


# ================================================================== 2. vendido na loja
def test_vendido_na_loja_tira_da_oferta_na_hora_sem_virar_venda(loja_a):
    from segmentos.veiculos.consultar_estoque import consultar_estoque
    from segmentos.veiculos.detalhes_veiculo import detalhes_veiculo
    onix = _carro(loja_a)
    assert "Onix" in consultar_estoque.func(modelo="Onix", loja_id=loja_a)
    with como("Dona", "cliente", "api", loja_a):
        with pytest.raises(estoque.StatusInvalido):
            estoque.vender_no_balcao(onix, "   ", loja_id=loja_a)
        estoque.vender_no_balcao(onix, "Cliente veio direto na loja", loja_id=loja_a)
    linha = _ler("SELECT * FROM estoque WHERE id = ?", (onix,))[0]
    assert linha["status"] == "indisponivel" and linha["vendido_na_loja_motivo"] == "Cliente veio direto na loja"
    assert linha["vendido_na_loja_por"] == "Dona" and linha["vendido_na_loja_em"]
    assert "Nenhum carro" in consultar_estoque.func(modelo="Onix", loja_id=loja_a)
    assert "não está mais disponível" in detalhes_veiculo.func(id_veiculo=onix, loja_id=loja_a)
    assert _ler("SELECT COUNT(*) AS n FROM vendas WHERE loja_id = ?", (loja_a,))[0]["n"] == 0
    assert _ler("SELECT acao FROM registro_acoes WHERE loja_id = ? AND acao = 'vendido_na_loja'", (loja_a,))


def test_vendido_na_loja_volta_a_venda_e_limpa_o_motivo(loja_a):
    onix = _carro(loja_a)
    with como("Dona", "cliente", "api", loja_a):
        estoque.vender_no_balcao(onix, "Balcão", loja_id=loja_a)
        estoque.marcar_status(onix, "disponivel", loja_id=loja_a)
    linha = _ler("SELECT status, vendido_na_loja_em FROM estoque WHERE id = ?", (onix,))[0]
    assert linha == {"status": "disponivel", "vendido_na_loja_em": None}


def test_vendido_na_loja_nao_mexe_em_vendido_nem_em_outra_loja(loja_a, loja_b):
    vendido = _carro(loja_a, status="vendido")
    da_b = _carro(loja_b)
    with como("Dona", "cliente", "api", loja_a):
        with pytest.raises(estoque.StatusInvalido):
            estoque.vender_no_balcao(vendido, "x", loja_id=loja_a)
        with pytest.raises(estoque.CarroNaoEncontrado):
            estoque.vender_no_balcao(da_b, "x", loja_id=loja_a)
    assert _ler("SELECT status FROM estoque WHERE id = ?", (da_b,))[0]["status"] == "disponivel"


def test_registrar_venda_continua_o_unico_caminho_da_venda():
    import pathlib
    raiz = pathlib.Path(__file__).resolve().parent.parent
    quem_grava = [p for p in (raiz / "app").rglob("*.py")
                  if "status = 'vendido'" in p.read_text(encoding="utf-8")]
    assert [p.name for p in quem_grava] == ["vendas.py"]


# ================================================================== 3. ficha completa
def test_ficha_valida_grava_e_le(loja_a):
    onix = _carro(loja_a)
    with como("Dona", "cliente", "api", loja_a):
        with pytest.raises(estoque.FichaInvalida) as erro:
            estoque.salvar_ficha(onix, {"portas": "muitas", "combustivel": "água", "laudo_cautelar": "talvez",
                                        "cor_do_banco": "x"}, loja_id=loja_a)
        assert set(erro.value.campos) == {"portas", "combustivel", "laudo_cautelar", "cor_do_banco"}
        estoque.salvar_ficha(onix, {"versao": "LT 1.0 Turbo", "combustivel": "flex", "portas": "4",
                                    "final_placa": "PEX-1D27", "laudo_cautelar": "sim", "ipva_pago": False,
                                    "observacoes": ""}, loja_id=loja_a)
    carro = estoque.buscar_carro(onix, loja_a)
    ficha = estoque.ler_ficha(carro, loja_id=loja_a)
    assert ficha["versao"] == "LT 1.0 Turbo" and ficha["combustivel"] == "Flex" and ficha["portas"] == 4
    assert ficha["final_placa"] == "7" and carro["final_placa"] == "7"        # coluna própria (migração 30)
    assert ficha["laudo_cautelar"] is True and ficha["ipva_pago"] is False and ficha["observacoes"] is None
    assert ficha["motor"] is None
    assert _ler("SELECT acao FROM registro_acoes WHERE loja_id = ? AND acao = 'alterar_ficha'", (loja_a,))


def test_ficha_de_outra_loja_nao_grava(loja_a, loja_b):
    da_b = _carro(loja_b)
    with como("Dona", "cliente", "api", loja_a):
        with pytest.raises(estoque.CarroNaoEncontrado):
            estoque.salvar_ficha(da_b, {"versao": "x"}, loja_id=loja_a)
    assert _ler("SELECT ficha FROM estoque WHERE id = ?", (da_b,))[0]["ficha"] is None


def test_detalhes_veiculo_mostra_so_o_que_foi_preenchido(loja_a):
    from segmentos.veiculos.detalhes_veiculo import detalhes_veiculo
    onix = _carro(loja_a)
    sem = detalhes_veiculo.func(id_veiculo=onix, loja_id=loja_a)
    assert "Laudo" not in sem and "IPVA" not in sem and "Versão" not in sem
    with como("Dona", "cliente", "api", loja_a):
        estoque.salvar_ficha(onix, {"versao": "LT", "laudo_cautelar": True, "ipva_pago": True}, loja_id=loja_a)
    com = detalhes_veiculo.func(id_veiculo=onix, loja_id=loja_a)
    assert "Versão: LT" in com
    assert "Laudo cautelar: sim, o carro tem laudo cautelar aprovado" in com
    assert "IPVA: pago" in com and "Motor" not in com


def _ctx(loja, texto, mensagens):
    return Contexto(loja_id=loja, canal="telegram", lead_id="5581900000077", texto=texto, do_turno=[],
                    mensagens=list(mensagens), rotulo="[teste]", resposta="Tem sim.", midias=[], handoff=False,
                    ferramentas=[], sombra=True)


def _ficha_lida(texto):
    return [AIMessage(content="", tool_calls=[{"name": "detalhes_veiculo", "args": {"id_veiculo": 1}, "id": "t1"}]),
            ToolMessage(content=texto, tool_call_id="t1")]


def test_laudo_e_ipva_respondidos_pela_ficha_nao_abrem_chamado(loja_a):
    lida = _ficha_lida("Chevrolet Onix 2021\nLaudo cautelar: sim, o carro tem laudo cautelar aprovado\nIPVA: pago")
    for pergunta in ("esse onix tem laudo cautelar?", "o ipva tá pago?"):
        c = _ctx(loja_a, pergunta, lida)
        chamado_pelo_codigo(c)
        assert c.handoff is False, pergunta


def test_sem_ficha_o_laudo_continua_abrindo_chamado(loja_a):
    sem_ficha = _ficha_lida("Chevrolet Onix 2021\nCor: Prata")
    c = _ctx(loja_a, "esse onix tem laudo cautelar?", sem_ficha)
    chamado_pelo_codigo(c)
    assert c.handoff is True
    c = _ctx(loja_a, "ele é de leilão?", _ficha_lida("Laudo cautelar: sim\nIPVA: pago"))
    chamado_pelo_codigo(c)                                   # leilão não está na ficha: chamado
    assert c.handoff is True


def test_ficha_so_vale_se_veio_de_ferramenta():
    assert ficha_do_ramo.assunto_na_ficha("laudo", [AIMessage(content="Laudo cautelar: sim")]) is False
    assert ficha_do_ramo.assunto_na_ficha("IPVA", _ficha_lida("IPVA: pago")) is True
    assert ficha_do_ramo.assunto_na_ficha("leilão", _ficha_lida("IPVA: pago")) is False


# ================================================================== 4. histórico de preço
def test_historico_de_preco_guarda_cada_mudanca_com_quem(loja_a, loja_b):
    onix = _carro(loja_a, preco=72000)
    with como("Gerente Ana", "cliente", "api", loja_a):
        carro = estoque.buscar_carro(onix, loja_a)
        estoque.atualizar_carro(onix, carro["marca"], carro["modelo"], carro["ano"], carro["km"], carro["cor"],
                                carro["cambio"], 69900, carro["status"], carro["fotos"] or "", loja_id=loja_a)
        estoque.atualizar_carro(onix, carro["marca"], carro["modelo"], carro["ano"], carro["km"], "Preto",
                                carro["cambio"], 69900, carro["status"], carro["fotos"] or "", loja_id=loja_a)
    h = estoque.historico_de_preco(onix, loja_id=loja_a)
    assert [(x["antes"], x["depois"], x["quem"]) for x in h] == [(72000, 69900, "Gerente Ana"),
                                                               (None, 72000, "Dona")]
    assert estoque.historico_de_preco(onix, loja_id=loja_b) == []


# ================================================================== 5. migração e tranca
def test_migracao_31_sobe_da_30_sem_perder_dado():
    """Volta o esquema ao jeito da 30 (numa transação desfeita no fim), grava um carro e roda a 31."""
    import psycopg
    assert banco.VERSAO_SCHEMA >= 31          # M9: a 32 (sessões do operador) veio depois
    sql = (banco.PASTA_MIGRACOES / "031_ficha_e_precos.sql").read_text(encoding="utf-8")
    with psycopg.connect(banco.url_do_dono()) as bruta:
        try:
            bruta.execute("SET CONSTRAINTS ALL IMMEDIATE")
            bruta.execute("DROP TABLE precos_estoque")
            bruta.execute("ALTER TABLE estoque DROP COLUMN ficha, DROP COLUMN vendido_na_loja_em, "
                          "DROP COLUMN vendido_na_loja_motivo, DROP COLUMN vendido_na_loja_por")
            bruta.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status, codigo_loja) "
                          "VALUES (1, 'Fiat', 'Uno Mig30', 2010, 1, 'Branco', 'Manual', 1000, 'disponivel', 'U30')")
            bruta.execute(sql)
            linha = bruta.execute("SELECT modelo, codigo_loja, ficha, vendido_na_loja_em FROM estoque "
                                  "WHERE modelo = 'Uno Mig30'").fetchone()
            assert linha == ("Uno Mig30", "U30", None, None)
            rls = bruta.execute("SELECT relrowsecurity FROM pg_class WHERE relname = 'precos_estoque'").fetchone()
            assert rls == (True,)
            bruta.execute(sql)                                           # rodar de novo não quebra
        finally:
            bruta.rollback()


def test_tranca_precos_estoque_por_loja():
    # a lista completa (toda tabela com loja_id) é conferida em test_se3_tranca; aqui, a regra da 31
    regra = _ler("SELECT qual FROM pg_policies WHERE tablename = 'precos_estoque'")
    assert regra and "leo_pode_ver" in regra[0]["qual"]


def test_bancada_grava_a_ficha_do_roteiro_com_ator_valido(monkeypatch):
    """A bancada grava a ficha do roteiro pelo mesmo caminho do painel (o ator precisa ser válido)."""
    from app import estoque as est
    from app.ator import ator_atual as atual
    from scripts import rodar_bancada as rb
    gravadas = []
    monkeypatch.setattr(rb, "_id_do_carro", lambda modelo: 7)
    monkeypatch.setattr(est, "salvar_ficha", lambda cid, dados, loja_id: gravadas.append((cid, dados, loja_id, atual())))
    rb._aplicar_fichas({"Civic": {"laudo_cautelar": "sim"}})
    assert gravadas and gravadas[0][:3] == (7, {"laudo_cautelar": "sim"}, rb.LOJA_ID)
    assert gravadas[0][3] is not None
    rb._aplicar_fichas(None)                     # roteiro sem ficha: nada
    assert len(gravadas) == 1


def test_consultar_estoque_traz_a_ficha_com_poucos_carros_e_so_o_aviso_com_muitos(loja_a, loja_b):
    """A bancada mostrou: o assistente pergunta do laudo pelo consultar_estoque. Com até 3 carros a ficha vem
    junto (e a guarda reconhece a linha); com mais, só o aviso. A ficha da loja A não aparece na B."""
    from segmentos.veiculos.consultar_estoque import FICHA_JUNTO_ATE, consultar_estoque
    from segmentos.veiculos.ficha import assunto_na_ficha
    civic = _carro(loja_a, modelo="Civic EXL")
    _carro(loja_b, modelo="Civic EXL")
    assert "Laudo" not in consultar_estoque.func(modelo="Civic", loja_id=loja_a)
    with como("Dona", "cliente", "api", loja_a):
        estoque.salvar_ficha(civic, {"laudo_cautelar": True, "ipva_pago": True}, loja_id=loja_a)
    um = consultar_estoque.func(modelo="Civic", loja_id=loja_a)
    assert "Laudo cautelar: sim" in um and "IPVA: pago" in um
    assert assunto_na_ficha("laudo", _ficha_lida(um)) and assunto_na_ficha("IPVA", _ficha_lida(um))
    assert "Laudo" not in consultar_estoque.func(modelo="Civic", loja_id=loja_b)
    for i in range(FICHA_JUNTO_ATE):
        _carro(loja_a, modelo=f"Onix {i}")
    muitos = consultar_estoque.func(marca="Chevrolet", loja_id=loja_a)
    assert "Laudo" not in muitos and "detalhes_veiculo" in muitos
    sem_ficha = consultar_estoque.func(modelo="Onix", loja_id=loja_a)
    assert "detalhes_veiculo" not in sem_ficha
