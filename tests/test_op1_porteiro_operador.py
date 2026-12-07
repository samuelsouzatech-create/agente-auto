"""
Maratona 9, OP1 (decisão D4): o painel do operador em React só existe em 127.0.0.1.
- a porta 8503 do porteiro é publicada SÓ em 127.0.0.1 (escrita fixa) e NUNCA com o PORTEIRO_IP;
- a peça api-operador não publica porta nenhuma (só o porteiro fala com ela pela rede interna);
- o site público (443) não manda nada para a API do operador nem serve a tela do operador;
- o porteiro compila o painel do operador num build separado (/srv/operador);
- o vigia confere a api-operador; a api-operador confia só no IP fixo do porteiro.
"""
import re
from pathlib import Path

import pytest
import yaml

RAIZ = Path(__file__).resolve().parent.parent
CADDY = (RAIZ / "docker" / "Caddyfile").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def compose() -> dict:
    return yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))


def _blocos_do_caddy() -> dict[str, str]:
    """Endereço do site -> texto do bloco (só os blocos de site, de nível de cima)."""
    blocos, atual, nivel, corpo = {}, None, 0, []
    for linha in CADDY.splitlines():
        limpa = linha.split("#", 1)[0].rstrip()
        if nivel == 0 and limpa.endswith("{") and not limpa.startswith("("):
            atual, corpo = limpa[:-1].strip(), []
        if atual is not None:
            corpo.append(linha)
        nivel += limpa.count("{") - limpa.count("}")
        if nivel == 0 and atual is not None:
            blocos[atual] = "\n".join(corpo)
            atual = None
    return blocos


def test_porta_8503_so_em_127_e_nunca_no_porteiro_ip(compose):
    portas = [str(p) for p in compose["services"]["porteiro"]["ports"]]
    da_8503 = [p for p in portas if p.endswith(":8503")]
    assert da_8503 == ["127.0.0.1:8503:8503"]
    for porta in portas:
        if "PORTEIRO_IP" in porta:
            assert not porta.endswith(":8503"), porta
            assert "8503" not in porta


def test_api_do_operador_nao_publica_porta_e_confia_so_no_porteiro(compose):
    api = compose["services"]["api-operador"]
    assert not api.get("ports")
    comando = " ".join(api["command"])
    assert "app.api_operador.main:app" in comando and "--port 8003" in comando
    assert "--forwarded-allow-ips 172.28.0.10" in comando
    assert compose["services"]["porteiro"]["networks"]["interna"]["ipv4_address"] == "172.28.0.10"
    assert "/api/operador/v1/saude" in " ".join(api["healthcheck"]["test"])
    assert "api-operador" in compose["services"]["porteiro"]["depends_on"]


def test_site_publico_nao_leva_ao_operador():
    blocos = _blocos_do_caddy()
    publico = blocos["{$LEO_DOMINIO:localhost}"]
    assert "api-operador" not in publico and "/srv/operador" not in publico and "operador" not in publico
    operador = blocos["https://{$LEO_DOMINIO:localhost}:8503"]
    assert "reverse_proxy api-operador:8003" in operador
    assert "handle /api/operador/*" in operador and "root * /srv/operador" in operador
    assert "api-painel" not in operador                    # a API do lojista não sai pela 8503
    assert "import seguranca" in operador
    so_api_do_operador = [b for b, t in blocos.items() if "api-operador" in t]
    assert so_api_do_operador == ["https://{$LEO_DOMINIO:localhost}:8503"]


def test_porteiro_compila_o_operador_em_build_separado():
    texto = (RAIZ / "docker" / "porteiro.Dockerfile").read_text(encoding="utf-8")
    assert "RUN npm run build:operador" in texto
    assert "COPY --from=compilar /tela/dist-operador /srv/operador" in texto
    assert "COPY --from=compilar /tela/dist /srv/tela" in texto
    assert texto.index("RUN npm run build\n") < texto.index("COPY --from=tela operador ./operador")


def test_vigia_confere_a_api_do_operador(compose):
    pecas = compose["services"]["vigia"]["environment"]["VIGIA_PECAS"]
    assert re.search(r"api-operador=http://api-operador:8003/api/operador/v1/saude", pecas)
