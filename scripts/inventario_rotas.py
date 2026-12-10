"""SE5 (item 10): inventário das rotas dos 3 serviços, tirado do CÓDIGO (as aplicações FastAPI de verdade).

Para cada rota: serviço, método, caminho, se exige sessão (e qual), se exige CSRF e se a documentação automática
(/docs, /redoc, /openapi.json) está ligada. Não sobe servidor, não lê o .env, não fala com banco nem Redis.

    python scripts/inventario_rotas.py            (tabela em texto)
    python scripts/inventario_rotas.py --md       (tabela em Markdown)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.routing import APIRoute  # noqa: E402


def _deps(dependant, nomes=None) -> set[str]:
    nomes = set() if nomes is None else nomes
    for d in dependant.dependencies:
        if d.call is not None:
            nomes.add(getattr(d.call, "__name__", repr(d.call)))
        _deps(d, nomes)
    return nomes


def _apps():
    from app.api.webhook import app as webhook
    from app.api_painel.main import criar_app as painel
    from app.api_operador.main import criar_app as operador
    return [("webhook", webhook), ("api-painel", painel()), ("api-operador", operador())]


def _rotas(rotas):
    """As rotas de verdade (o FastAPI 0.143 guarda o include_router num invólucro: abre-se pelos candidatos)."""
    for r in rotas:
        candidatos = getattr(r, "effective_candidates", None)
        if candidatos is not None:
            yield from _rotas(candidatos() if callable(candidatos) else candidatos)
        else:
            yield r


def inventario() -> list[dict]:
    linhas = []
    for servico, app in _apps():
        todas = list(_rotas(app.routes))
        docs = [r.path for r in todas if getattr(r, "path", "").endswith(("/docs", "/redoc", "/openapi.json"))]
        for r in todas:
            if not (isinstance(r, APIRoute) or hasattr(r, "dependant")) or not getattr(r, "methods", None):
                continue
            deps = _deps(r.dependant)
            for metodo in sorted(r.methods - {"HEAD", "OPTIONS"}):
                linhas.append({"servico": servico, "metodo": metodo, "caminho": r.path,
                               "dependencias": ", ".join(sorted(deps)) or "-", "docs": ", ".join(docs) or "-"})
    return linhas


if __name__ == "__main__":
    linhas = inventario()
    if "--md" in sys.argv:
        print("| Serviço | Método | Caminho | Dependências (sessão, CSRF, papel) |")
        print("|---|---|---|---|")
        for l in linhas:
            print(f"| {l['servico']} | {l['metodo']} | `{l['caminho']}` | {l['dependencias']} |")
    else:
        for l in linhas:
            print(f"{l['servico']:13} {l['metodo']:6} {l['caminho']:70} {l['dependencias']}")
    print(f"\nTotal: {len(linhas)} rotas. Documentação automática ligada:",
          sorted({(l['servico'], l['docs']) for l in linhas}), file=sys.stderr)
