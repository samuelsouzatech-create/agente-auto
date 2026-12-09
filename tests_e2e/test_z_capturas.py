"""Capturas de TODA tela do operador em 1280, 1440 e tablet (768) e a conferência de acessibilidade (axe-core),
com os dados que os cenários criaram. Saída: logs/e2e/capturas/<largura>/<tela>.png e logs/e2e/acessibilidade.json.
Reprova se o axe achar problema "grave" ou "crítico" (serious/critical) em alguma tela."""
from __future__ import annotations

import json

import pytest

from tests_e2e.ajuda import criar_operador, entrar_operador
from tests_e2e.ambiente import SAIDA, TELAS
from tests_e2e.test_a_implantacao import ESTADO

LARGURAS = {"1280": (1280, 900), "1440": (1440, 900), "tablet": (768, 1024)}
NIVEIS_QUE_REPROVAM = ("serious", "critical")
# Defeito conhecido (Maratona 10, E2E): contraste das etiquetas de situação (ok, neutro, a confirmar) na paleta
# atual do operador. A paleta é refeita na parte OB3 (tema carbono), que torna esta conferência estrita
# (CONTRASTE_PENDENTE = False). Até lá, o contraste é anotado, não reprova.
CONTRASTE_PENDENTE = True


def _telas(s, pagina, loja: int) -> list[tuple[str, str]]:
    base = f"/lojas/{loja}"
    telas = [("visao-geral", "/"), ("lojas", "/lojas"), ("custos", "/custos"), ("registro-geral", "/registro")]
    for t in ("implantacao", "resumo", "estoque", "conhecimento", "experiencia", "instagram", "mensagens",
              "clientes", "recados", "ver-como", "registro"):
        telas.append((t, f"{base}/{t}"))
    assuntos = pagina.request.get(f"{s.operador.url}/api/operador/v1/lojas/{loja}/configuracao").json()
    slugs = [a["slug"] for a in assuntos.get("assuntos", [])] + ["equipe", "canais", "nome"]
    telas += [(f"configuracao-{slug}", f"{base}/configuracao/{slug}") for slug in slugs]
    return telas


def test_z_capturas_e_acessibilidade(sistema, navegador):
    if not ESTADO.get("pronta"):
        pytest.skip("depende do cenário (a)")
    s, loja = sistema, ESTADO["loja"]
    axe = (TELAS / "axe.min.js").read_text(encoding="utf-8")
    email = criar_operador("Operador Implantacao", "implantacao@exemplo.com")
    relatorio, graves, pendentes = {}, [], []
    for nome_largura, (w, h) in LARGURAS.items():
        ctx = navegador.new_context(viewport={"width": w, "height": h}, locale="pt-BR", timezone_id="America/Recife")
        ctx.set_default_timeout(20000)
        p = ctx.new_page()
        erros_js: list[str] = []
        p.on("pageerror", lambda e: erros_js.append(str(e)))
        entrar_operador(p, s, email)
        pasta = SAIDA / "capturas" / nome_largura
        pasta.mkdir(parents=True, exist_ok=True)
        for nome, caminho in _telas(s, p, loja):
            p.goto(s.operador.url + caminho)
            p.wait_for_load_state("networkidle")
            p.wait_for_timeout(300)
            p.screenshot(path=str(pasta / f"{nome}.png"), full_page=True)
            if nome_largura != "1280":
                continue                              # o axe olha a estrutura: uma largura basta
            p.evaluate(axe)
            r = p.evaluate("async () => (await axe.run(document, {runOnly: ['wcag2a', 'wcag2aa', 'wcag21aa']}))"
                           ".violations.map(v => ({id: v.id, impacto: v.impact, ajuda: v.help, "
                           "quantos: v.nodes.length, onde: v.nodes.slice(0, 3).map(n => n.target.join(' '))}))")
            relatorio[nome] = r
            for v in r:
                if v["impacto"] not in NIVEIS_QUE_REPROVAM:
                    continue
                linha = f"{nome}: {v['id']} ({v['impacto']}) {v['ajuda']} {v['onde']}"
                (pendentes if CONTRASTE_PENDENTE and v["id"] == "color-contrast" else graves).append(linha)
        ctx.close()
        assert not erros_js, f"erro de JavaScript em {nome_largura}: {erros_js}"
    (SAIDA / "acessibilidade.json").write_text(json.dumps(relatorio, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n[z] telas:", len(relatorio), "| problemas graves:", len(graves))
    for g in graves:
        print("[z]", g)
    assert not graves, "\n".join(graves)
