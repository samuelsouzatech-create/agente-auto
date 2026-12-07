"""
M9 OP0: o IP fixo do porteiro nunca é dado a outra peça.

Em 07/12/2026 (fechamento da Maratona 8) o serviço do Telegram subiu antes do porteiro e o Docker deu a
ele o 172.28.0.10, o IP fixo do porteiro: o porteiro não subiu ("Address already in use"). O conserto é a
faixa ip_range: as peças sem IP fixo pegam endereço só dela, e todo IP fixo fica fora dela.
"""
from __future__ import annotations

import ipaddress
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent


def _compose() -> dict:
    return yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))


def _rede(compose):
    config = compose["networks"]["interna"]["ipam"]["config"][0]
    return ipaddress.ip_network(config["subnet"]), ipaddress.ip_network(config["ip_range"])


def _ips_fixos(compose) -> dict[str, ipaddress.IPv4Address]:
    fixos = {}
    for nome, servico in compose["services"].items():
        redes = servico.get("networks")
        if isinstance(redes, dict):
            for dados in redes.values():
                if dados and dados.get("ipv4_address"):
                    fixos[nome] = ipaddress.ip_address(dados["ipv4_address"])
    return fixos


def test_faixa_automatica_fica_dentro_da_rede():
    rede, faixa = _rede(_compose())
    assert faixa.subnet_of(rede) and faixa != rede


def test_nenhum_ip_fixo_cai_na_faixa_automatica():
    compose = _compose()
    rede, faixa = _rede(compose)
    fixos = _ips_fixos(compose)
    assert "porteiro" in fixos                      # o porteiro tem IP fixo (a API confia só nele)
    for nome, ip in fixos.items():
        assert ip in rede, nome
        assert ip not in faixa, f"{nome}: o IP fixo {ip} está na faixa que o Docker dá às outras peças"


def test_a_api_confia_no_mesmo_ip_fixo_do_porteiro():
    compose = _compose()
    ip = str(_ips_fixos(compose)["porteiro"])
    for nome, servico in compose["services"].items():
        comando = " ".join(map(str, servico.get("command") or []))
        if "--forwarded-allow-ips" in comando:
            assert f"--forwarded-allow-ips {ip}" in comando, nome
