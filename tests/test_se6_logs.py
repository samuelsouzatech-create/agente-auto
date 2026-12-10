"""SE6, item 7: logs com prazo e tamanho.

- execucoes.jsonl guarda 90 dias (as linhas mais velhas saem; linha sem data fica).
- docker-compose: TODOS os serviços com log json-file de 10 MB x 5 arquivos.
- Postgres: log de erro curto (log_error_verbosity=terse) e sem o comando (log_min_error_statement=panic),
  pelo comando do serviço (sem recriar o volume).
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from app import logs

RAIZ = Path(__file__).resolve().parent.parent


def _compose() -> dict:
    return yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))


def test_todos_os_servicos_tem_teto_de_log():
    servicos = _compose()["services"]
    assert len(servicos) >= 13
    for nome, s in servicos.items():
        log = s.get("logging")
        assert log, f"{nome} sem logging"
        assert log["driver"] == "json-file", nome
        assert log["options"] == {"max-size": "10m", "max-file": "5"}, nome


def test_postgres_sem_valores_no_log_de_erro_e_sem_recriar_volume():
    pg = _compose()["services"]["postgres"]
    comando = " ".join(pg["command"])
    assert "log_error_verbosity=terse" in comando and "log_min_error_statement=panic" in comando
    assert pg["volumes"] == ["leo_banco:/var/lib/postgresql/data"]     # o mesmo volume de sempre


def test_execucoes_guarda_90_dias(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, "PASTA_LOGS", str(tmp_path))
    agora = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    linhas = [
        {"execucao_id": "velha", "criado_em": (agora - timedelta(days=91)).strftime("%Y-%m-%d %H:%M:%S")},
        {"execucao_id": "limite", "criado_em": (agora - timedelta(days=89)).strftime("%Y-%m-%d %H:%M:%S")},
        {"execucao_id": "nova", "criado_em": agora.strftime("%Y-%m-%d %H:%M:%S")},
        {"execucao_id": "sem_data"},
    ]
    for l in linhas:
        assert logs.registrar_execucao(l)
    (tmp_path / logs.ARQUIVO_EXECUCOES).open("a", encoding="utf-8").write("linha quebrada\n")
    assert logs.limpar_execucoes_antigas(agora=agora) == {"apagadas": 1}
    texto = (tmp_path / logs.ARQUIVO_EXECUCOES).read_text(encoding="utf-8")
    ids = [json.loads(l).get("execucao_id") for l in texto.splitlines() if l.startswith("{")]
    assert ids == ["limite", "nova", "sem_data"] and "linha quebrada" in texto
    assert logs.limpar_execucoes_antigas(agora=agora) == {"apagadas": 0}      # de novo: nada a fazer


def test_sem_arquivo_nao_quebra(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, "PASTA_LOGS", str(tmp_path / "nao_existe"))
    assert logs.limpar_execucoes_antigas() == {"apagadas": 0}


def test_relogio_roda_a_limpeza_junto_da_retencao():
    fonte = (RAIZ / "app" / "jobs" / "runner.py").read_text(encoding="utf-8")
    assert "logs.limpar_execucoes_antigas" in fonte
