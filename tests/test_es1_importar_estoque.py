"""
ES1 (Maratona 8): importar o estoque de uma vez. OFFLINE, IA falsa, duas lojas.

1. Planilha padrão (CSV e XLSX): o modelo volta igual; a prévia mostra novo, alterado (antes e
   depois), igual, incompleto (marcado) e erro (linha e motivo); NADA é gravado na prévia.
2. Confirmar grava só novos e alterados, com quem importou; o campo marcado completado entra.
3. Desfazer a última: criados saem (ou ficam indisponíveis se já usados), alterados voltam.
4. Texto colado: a IA monta a MESMA prévia e nunca grava; o que ela não achou fica vazio e marcado;
   número que não está no texto sai (o Corolla sem km vem com km vazio e marcado).
5. A loja A nunca enxerga nem mexe no estoque da B. Migração 30 sobe da 29 sem perder dado.
"""
from __future__ import annotations

import io
import json
import zipfile

import psycopg
import pytest

import banco
from app import importar_estoque as imp
from app.ator import como
from app.estado_loja import colocar_no_ar
from app.lojas import criar_loja
from banco import conectar

CABECALHO = "codigo;marca;modelo;ano;km;cor;cambio;preco;final_placa\n"


def _ler(sql, args=()):
    c = conectar()
    try:
        return [dict(l) for l in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def _carro(loja, codigo=None, modelo="Corolla XEi", preco=112000, final=None, status="disponivel"):
    c = conectar()
    novo = c.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status, "
                     "codigo_loja, final_placa) VALUES (?, 'Toyota', ?, 2020, 62000, 'Branco', 'Automático', "
                     "?, ?, ?, ?) RETURNING id", (loja, modelo, preco, status, codigo, final)).fetchone()["id"]
    c.commit()
    c.close()
    return novo


def _csv(*linhas: str) -> bytes:
    return (CABECALHO + "\n".join(linhas) + "\n").encode("utf-8")


def _contar(loja):
    return _ler("SELECT COUNT(*) AS n FROM estoque WHERE loja_id = ?", (loja,))[0]["n"]


@pytest.fixture
def loja_b():
    loja = criar_loja("Loja B ES1")
    colocar_no_ar(loja)
    return loja


# ================================================================== 1. a planilha e a prévia
def test_modelo_csv_e_xlsx_voltam_iguais():
    linhas_csv, ignoradas = imp.ler_arquivo(1, "modelo.csv", imp.modelo_csv(1))
    linhas_xlsx, _ = imp.ler_arquivo(1, "modelo.xlsx", imp.modelo_xlsx(1))
    assert ignoradas == [] and len(linhas_csv) == 2
    assert linhas_csv == linhas_xlsx
    assert linhas_csv[0]["marca"] == "Chevrolet" and linhas_csv[0]["_linha"] == 2
    with zipfile.ZipFile(io.BytesIO(imp.modelo_xlsx(1))) as z:         # é um XLSX de verdade
        assert "xl/worksheets/sheet1.xml" in z.namelist()


def test_planilha_com_virgula_acento_e_nomes_de_coluna_da_loja():
    dados = ("Código,Marca,Modelo,Ano,Quilometragem,Cor,Transmissão,Valor,Observação\n"
             'B7,Fiat,Argo Drive,2022,"32.500",Vermelho,manual,"R$ 74.900,00",único dono\n').encode("cp1252")
    linhas, ignoradas = imp.ler_arquivo(1, "estoque.csv", dados)
    assert ignoradas == ["Observação"]
    item = imp.previa(1, linhas)["linhas"][0]
    assert item["situacao"] == "novo"
    assert item["valores"]["km"] == 32500 and item["valores"]["preco"] == 74900
    assert item["valores"]["cambio"] == "Manual" and item["valores"]["codigo_loja"] == "B7"


def test_previa_mostra_cada_situacao_com_linha_e_motivo_e_nao_grava(loja_b):
    existente = _carro(1, codigo="A102", preco=112000)
    igual = _carro(1, codigo="A103", modelo="Corolla GLi", preco=98000)
    vendido = _carro(1, codigo="A104", status="vendido")
    pelo_final = _carro(1, modelo="Yaris XL", preco=80000, final="7")
    antes = _contar(1)
    dados = _csv("A101;Chevrolet;Onix LT 1.0;2021;45000;Prata;Manual;69900;3",
                 "A102;Toyota;Corolla XEi;2020;62000;Branco;Automático;109900;",
                 "A103;Toyota;Corolla GLi;2020;62000;Branco;Automático;98000;",
                 ";Fiat;Argo;2022;;Vermelho;Manual;74900;",
                 ";Honda;Civic;1890;80000;Preto;Automático;95000;",
                 "A104;Toyota;Corolla XEi;2020;62000;Branco;Automático;99000;",
                 "A101;Chevrolet;Onix;2021;45000;Prata;Manual;69900;",
                 ";Toyota;Yaris XL;2020;62000;Branco;Automático;78500;7")
    feita = imp.previa(1, imp.ler_arquivo(1, "e.csv", dados)[0])
    por_linha = {l["linha"]: l for l in feita["linhas"]}
    assert [por_linha[n]["situacao"] for n in range(2, 10)] == [
        "novo", "alterado", "igual", "incompleto", "erro", "erro", "erro", "alterado"]
    assert por_linha[3]["item_id"] == existente
    assert por_linha[3]["mudancas"] == {"preco": {"antes": 112000.0, "depois": 109900.0}}
    assert por_linha[4]["item_id"] == igual
    assert por_linha[5]["marcados"] == ["km"] and por_linha[5]["valores"]["km"] is None
    assert "Km" in por_linha[5]["motivo"]
    assert "Ano inválido" in por_linha[6]["motivo"]
    assert "vendido" in por_linha[7]["motivo"] and por_linha[7]["item_id"] == vendido
    assert "repetido" in por_linha[8]["motivo"] and "linha 2" in por_linha[8]["motivo"]
    assert por_linha[9]["item_id"] == pelo_final                         # final da placa + modelo
    assert feita["resumo"] == {"novo": 1, "alterado": 2, "igual": 1, "incompleto": 1, "erro": 3}
    assert _contar(1) == antes                                          # a prévia não grava


@pytest.mark.parametrize("nome,dados,motivo", [
    ("e.pdf", b"%PDF-1.4", "CSV ou XLSX"),
    ("e.csv", b"", "vazia"),
    ("e.csv", b"nada;a ver\n1;2\n", "colunas"),
    ("e.xlsx", b"PK nao e zip", "XLSX"),
])
def test_arquivo_ruim_tem_mensagem_pronta(nome, dados, motivo):
    with pytest.raises(imp.ImportacaoInvalida, match=motivo):
        imp.ler_arquivo(1, nome, dados)


def test_limite_de_linhas_e_de_tamanho():
    with pytest.raises(imp.ImportacaoInvalida, match="500"):
        imp.ler_arquivo(1, "e.csv", _csv(*[f"X{i};Fiat;Uno;2010;1;Branco;Manual;1000;" for i in range(501)]))
    with pytest.raises(imp.ImportacaoInvalida, match="2 MB"):
        imp.ler_arquivo(1, "e.csv", b"x" * (imp.MAX_BYTES + 1))


# ================================================================== 2. confirmar
def test_confirmar_grava_so_novos_e_alterados_com_quem_importou(loja_b):
    existente = _carro(1, codigo="A102", preco=112000)
    dados = _csv("A101;Chevrolet;Onix LT 1.0;2021;45000;Prata;Manual;69900;3",
                 "A102;Toyota;Corolla XEi;2020;62000;Branco;Automático;109900;8",
                 ";Fiat;Argo;2022;;Vermelho;Manual;74900;")
    linhas, _ = imp.ler_arquivo(1, "e.csv", dados)
    with como("Dona Ana", "cliente", "api", 1):
        feita = imp.confirmar(1, linhas, quem="Dona Ana", origem="planilha")
    assert feita["resumo"] == {"novos": 1, "alterados": 1, "ignorados": 1}
    onix = _ler("SELECT * FROM estoque WHERE loja_id = 1 AND codigo_loja = 'A101'")[0]
    assert (onix["modelo"], onix["km"], onix["status"], onix["final_placa"]) == ("Onix LT 1.0", 45000, "disponivel", "3")
    corolla = _ler("SELECT preco, final_placa, km FROM estoque WHERE id = ?", (existente,))[0]
    assert (float(corolla["preco"]), corolla["final_placa"], corolla["km"]) == (109900.0, "8", 62000)
    assert _ler("SELECT COUNT(*) AS n FROM estoque WHERE loja_id = 1 AND modelo = 'Argo'")[0]["n"] == 0
    registro = _ler("SELECT quem, origem, resumo FROM importacoes_estoque WHERE loja_id = 1")
    assert registro == [{"quem": "Dona Ana", "origem": "planilha", "resumo": json.dumps(feita["resumo"])}]
    acoes = [l["acao"] for l in _ler("SELECT acao FROM registro_acoes WHERE loja_id = 1 ORDER BY id")]
    assert {"cadastrar_carro", "alterar_carro", "importar_estoque"} <= set(acoes)


def test_campo_marcado_completado_na_tela_entra():
    feita = imp.previa(1, imp.ler_arquivo(1, "e.csv", _csv(";Fiat;Argo;2022;;Vermelho;Manual;74900;"))[0])
    linha = feita["linhas"][0]
    assert linha["situacao"] == "incompleto"
    completada = {"linha": linha["linha"], "valores": {**linha["valores"], "km": 31000}}
    with como("Operador", "operador", "painel"):
        imp.confirmar(1, imp.linhas_dos_valores(1, [completada]), quem="Operador", origem="planilha")
    assert _ler("SELECT km FROM estoque WHERE loja_id = 1 AND modelo = 'Argo'") == [{"km": 31000}]


def test_confirmar_sem_ator_nao_grava():
    from app.ator import sem_ator
    linhas, _ = imp.ler_arquivo(1, "e.csv", _csv("A1;Fiat;Uno;2010;1;Branco;Manual;1000;"))
    antes = _contar(1)
    with sem_ator(), pytest.raises(Exception):
        imp.confirmar(1, linhas, quem="?", origem="planilha")
    assert _contar(1) == antes


# ================================================================== 3. desfazer
def test_desfazer_a_ultima_importacao(loja_b):
    existente = _carro(1, codigo="A102", preco=112000, final=None)
    linhas, _ = imp.ler_arquivo(1, "e.csv", _csv("A101;Chevrolet;Onix;2021;45000;Prata;Manual;69900;3",
                                                  "A105;Fiat;Mobi;2019;70000;Branco;Manual;39900;",
                                                  "A102;Toyota;Corolla XEi;2020;62000;Branco;Automático;109900;8"))
    with como("Dona Ana", "cliente", "api", 1):
        imp.confirmar(1, linhas, quem="Dona Ana", origem="planilha")
        mobi = _ler("SELECT id FROM estoque WHERE loja_id = 1 AND codigo_loja = 'A105'")[0]["id"]
        c = conectar()                                                    # alguém já se interessou
        c.execute("INSERT INTO interesse_veiculo (loja_id, lead_id, veiculo_id) VALUES (1, '5581911112222', ?)", (mobi,))
        c.commit()
        c.close()
        assert imp.ultima(1)["resumo"] == {"novos": 2, "alterados": 1, "ignorados": 0}
        totais = imp.desfazer_ultima(1, quem="Dona Ana")
    assert totais == {"apagados": 1, "indisponiveis": 1, "voltaram": 1, "mantidos": 0}
    assert _ler("SELECT 1 FROM estoque WHERE loja_id = 1 AND codigo_loja = 'A101'") == []
    assert _ler("SELECT status FROM estoque WHERE id = ?", (mobi,)) == [{"status": "indisponivel"}]
    volta = _ler("SELECT preco, final_placa FROM estoque WHERE id = ?", (existente,))[0]
    assert (float(volta["preco"]), volta["final_placa"]) == (112000.0, None)
    assert imp.ultima(1) is None
    with como("Dona Ana", "cliente", "api", 1), pytest.raises(imp.ImportacaoInvalida, match="Não há"):
        imp.desfazer_ultima(1, quem="Dona Ana")


# ================================================================== 4. texto colado (IA falsa)
TEXTO_CAPIBARIBE = """Bom dia! Segue o que temos hoje na Capibaribe:
- Onix LT 1.0 2021 prata, manual, 45 mil km, R$ 69.900
- Corolla GLi 2019 branco automático R$ 98.000 (pneus novos)
- HB20 Comfort 2020 prata manual 48.000km 62.900"""


def _ia(carros):
    chamadas = []

    def chamar(loja_id, prompt):
        chamadas.append((loja_id, prompt))
        return json.dumps({"carros": carros})
    chamar.chamadas = chamadas
    return chamar


def test_texto_vira_a_mesma_previa_e_nunca_grava():
    ia = _ia([
        {"marca": "Chevrolet", "modelo": "Onix LT 1.0", "ano": "2021", "km": "45 mil", "cor": "prata",
         "cambio": "manual", "preco": "R$ 69.900"},
        {"marca": "Toyota", "modelo": "Corolla GLi", "ano": "2019", "km": "", "cor": "branco",
         "cambio": "automático", "preco": "R$ 98.000"},
        {"marca": "Hyundai", "modelo": "HB20 Comfort", "ano": "2020", "km": "48.000", "cor": "prata",
         "cambio": "manual", "preco": "62.900"}])
    antes = _contar(1)
    feita = imp.ler_texto(1, TEXTO_CAPIBARIBE, chamar=ia)
    assert _contar(1) == antes                                         # nunca grava sozinha
    assert TEXTO_CAPIBARIBE in ia.chamadas[0][1]
    onix, corolla, hb20 = feita["linhas"]
    assert onix["situacao"] == "novo" and onix["valores"]["km"] == 45000 and onix["valores"]["preco"] == 69900
    assert corolla["situacao"] == "incompleto"                         # o Corolla sem km:
    assert corolla["valores"]["km"] is None and "km" in corolla["marcados"]   # vazio e marcado
    assert hb20["valores"]["km"] == 48000 and hb20["valores"]["cambio"] == "Manual"


def test_numero_que_a_ia_inventou_sai_e_fica_marcado():
    ia = _ia([{"marca": "Toyota", "modelo": "Corolla GLi", "ano": "2019", "km": "60000", "cor": "branco",
               "cambio": "automático", "preco": "R$ 98.000"}])
    feita = imp.ler_texto(1, "Corolla GLi 2019 branco automático R$ 98.000", chamar=ia)
    linha = feita["linhas"][0]
    assert linha["valores"]["km"] is None and "km" in linha["marcados"]
    assert linha["valores"]["preco"] == 98000 and linha["valores"]["ano"] == 2019


def test_ia_que_devolve_lixo_ou_nada_tem_mensagem_pronta():
    with pytest.raises(imp.ImportacaoInvalida, match="falhou"):
        imp.ler_texto(1, "Onix 2021", chamar=lambda loja_id, p: "isto não é json")
    with pytest.raises(imp.ImportacaoInvalida, match="nenhum"):
        imp.ler_texto(1, "Onix 2021", chamar=_ia([]))
    with pytest.raises(imp.ImportacaoInvalida, match="Cole"):
        imp.ler_texto(1, "   ", chamar=_ia([]))


# ================================================================== 5. duas lojas e migração
def test_loja_b_nao_ve_nem_altera_o_estoque_da_loja_a(loja_b):
    da_a = _carro(1, codigo="A102", preco=112000)
    feita = imp.previa(loja_b, imp.ler_arquivo(loja_b, "e.csv",
                                               _csv("A102;Toyota;Corolla XEi;2020;62000;Branco;Automático;1000;"))[0])
    assert feita["linhas"][0]["situacao"] == "novo"                    # o A102 da loja A não conta
    with como("Dono B", "cliente", "api", loja_b):
        imp.confirmar(loja_b, imp.ler_arquivo(loja_b, "e.csv", _csv(
            "A102;Toyota;Corolla XEi;2020;62000;Branco;Automático;1000;"))[0], quem="Dono B", origem="planilha")
        assert imp.ultima(1) is None or imp.ultima(1)["quem"] != "Dono B"
        imp.desfazer_ultima(loja_b, quem="Dono B")
    assert float(_ler("SELECT preco FROM estoque WHERE id = ?", (da_a,))[0]["preco"]) == 112000.0
    assert _contar(loja_b) == 0


def test_migracao_30_sobe_da_29_sem_perder_dado():
    """Volta o esquema ao jeito da 29 (dentro de uma transação desfeita no fim), grava um carro e roda a 30."""
    sql = (banco.PASTA_MIGRACOES / "030_importar_estoque.sql").read_text(encoding="utf-8")
    with psycopg.connect(banco.url_do_dono()) as bruta:
        try:
            bruta.execute("SET CONSTRAINTS ALL IMMEDIATE")              # sem gatilho pendente antes do ALTER
            bruta.execute("DROP TABLE importacoes_estoque")
            bruta.execute("ALTER TABLE estoque DROP COLUMN codigo_loja, DROP COLUMN final_placa")
            bruta.execute("INSERT INTO estoque (loja_id, marca, modelo, ano, km, cor, cambio, preco, status) "
                          "VALUES (1, 'Fiat', 'Uno Mig29', 2010, 1, 'Branco', 'Manual', 1000, 'disponivel')")
            bruta.execute(sql)
            linha = bruta.execute("SELECT modelo, codigo_loja, final_placa FROM estoque WHERE modelo = 'Uno Mig29'").fetchone()
            assert linha == ("Uno Mig29", None, None)
            rls = bruta.execute("SELECT relrowsecurity FROM pg_class WHERE relname = 'importacoes_estoque'").fetchone()
            assert rls == (True,)
            bruta.execute(sql)                                           # rodar de novo não quebra
        finally:
            bruta.rollback()
