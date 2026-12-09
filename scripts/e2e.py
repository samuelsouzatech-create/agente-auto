"""Bateria de ponta a ponta (Maratona 10, parte E2E): UM comando que sobe, roda e derruba tudo.

    python scripts/e2e.py                 (no computador: Docker ligado; leva alguns minutos)
    python scripts/e2e.py -k chamado      (só os cenários com "chamado" no nome)
    python scripts/e2e.py --sem-docker    (GitHub Actions: banco e Redis já vêm como serviços)

O que faz, em ordem:
1. Sobe um PostgreSQL 17 e um Redis 7 PRÓPRIOS da bateria (contêineres leo-e2e-pg e leo-e2e-redis, portas
   5446 e 6391 só em 127.0.0.1). Nunca usa os contêineres nem o banco em uso.
2. Compila as duas telas do leo-painel-web (lojista e operador) numa pasta própria da bateria.
3. Roda os cenários (tests_e2e/) com um ambiente LIMPO: nenhuma variável do computador nem do .env entra
   (só as da bateria, todas falsas). A IA é um modelo falso; WhatsApp e Instagram vão para a Meta falsa; a
   rede para fora do computador fica bloqueada.
4. Derruba os contêineres (sempre, mesmo com falha). Sai com o código do pytest (0 = tudo passou).
Explicação para o Samuel: docs/testes_e2e.md.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
TELA = Path(os.environ.get("E2E_TELA_PASTA") or RAIZ.parent / "leo-painel-web").resolve()
PG, REDIS = "leo-e2e-pg", "leo-e2e-redis"
PORTA_PG, PORTA_REDIS = 5446, 6391
SENHA_DONO, SENHA_APP = "senha-so-da-bateria-e2e", "app-so-da-bateria-e2e"
SAIDA = RAIZ / "logs" / "e2e"        # capturas, relatório de acessibilidade e telas compiladas (fora do Git)


def _rodar(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=False, **kw)


def _docker(*args: str, quieto: bool = True) -> subprocess.CompletedProcess:
    return _rodar(["docker", *args], capture_output=quieto, text=True)


def subir_conteineres() -> None:
    derrubar_conteineres()
    print("[e2e] Subindo PostgreSQL e Redis próprios da bateria...")
    r = _docker("run", "-d", "--rm", "--name", PG, "-p", f"127.0.0.1:{PORTA_PG}:5432",
                "-e", "POSTGRES_USER=leo", "-e", f"POSTGRES_PASSWORD={SENHA_DONO}", "-e", "POSTGRES_DB=leo",
                "postgres:17.12")
    if r.returncode:
        raise SystemExit(f"[e2e] Não subiu o PostgreSQL da bateria: {r.stderr.strip()}")
    r = _docker("run", "-d", "--rm", "--name", REDIS, "-p", f"127.0.0.1:{PORTA_REDIS}:6379", "redis:7.4.7-alpine")
    if r.returncode:
        raise SystemExit(f"[e2e] Não subiu o Redis da bateria: {r.stderr.strip()}")
    for _ in range(60):
        pronto = _docker("exec", PG, "pg_isready", "-U", "leo", "-d", "leo").returncode == 0
        redis_ok = _docker("exec", REDIS, "redis-cli", "ping").stdout.strip() == "PONG"
        if pronto and redis_ok:
            time.sleep(1)
            return
        time.sleep(1)
    raise SystemExit("[e2e] O banco ou o Redis da bateria não ficou pronto em 60 s.")


def derrubar_conteineres() -> None:
    for nome in (PG, REDIS):
        _docker("rm", "-f", nome)


def compilar_telas() -> Path:
    """As duas telas, compiladas para falar com a API de verdade (como o porteiro do Docker faz)."""
    destino = SAIDA / "telas"
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        raise SystemExit("[e2e] npm não encontrado: a bateria precisa compilar as telas do leo-painel-web.")
    if not (TELA / "node_modules").exists():
        print("[e2e] Instalando as dependências do leo-painel-web (npm ci)...")
        if _rodar([npm, "ci", "--no-audit", "--no-fund"], cwd=TELA).returncode:
            raise SystemExit("[e2e] npm ci falhou.")
    print("[e2e] Compilando as telas (lojista e operador)...")
    amb = {**os.environ, "VITE_API_URL": "/api/v1"}
    amb.pop("VITE_OPERADOR_MOCKS", None)
    for script, pasta, saida in (("build", "dist", "lojista"), ("build:operador", "dist-operador", "operador")):
        if _rodar([npm, "run", script, "--silent"], cwd=TELA, env=amb).returncode:
            raise SystemExit(f"[e2e] npm run {script} falhou.")
        alvo = destino / saida
        shutil.rmtree(alvo, ignore_errors=True)
        shutil.copytree(TELA / pasta, alvo)
    shutil.copy2(TELA / "node_modules" / "axe-core" / "axe.min.js", destino / "axe.min.js")
    return destino


def ambiente_limpo(telas: Path, host_pg: str, porta_pg: int, host_redis: str, porta_redis: int) -> dict:
    """Só o mínimo do sistema operacional + as variáveis FALSAS da bateria. Nada do .env, nada do computador."""
    manter = ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP", "USERPROFILE", "HOME", "LOCALAPPDATA",
              "APPDATA", "PROGRAMDATA", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
              "PLAYWRIGHT_BROWSERS_PATH", "XDG_CACHE_HOME", "LANG")
    amb = {k: v for k, v in os.environ.items() if k in manter}
    dono = f"postgresql://leo:{SENHA_DONO}@{host_pg}:{porta_pg}/leo"
    amb.update({
        "LEO_E2E": "1",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TZ": "America/Recife",
        "BANCO_URL_DONO": dono,
        "BANCO_URL": f"postgresql://leo_app:{SENHA_APP}@{host_pg}:{porta_pg}/leo",
        "BANCO_APP_USUARIO": "leo_app",
        "BANCO_APP_SENHA": SENHA_APP,
        "REDIS_URL": f"redis://{host_redis}:{porta_redis}/0",
        "GOOGLE_API_KEY": "chave-falsa-da-bateria-e2e",
        "LEO_API_TETO_USD": "0",
        "WHATSAPP_VERIFY_TOKEN": "verificacao-falsa-e2e",
        "WHATSAPP_APP_SECRET": "segredo-falso-e2e",
        "INSTAGRAM_VERIFY_TOKEN": "verificacao-falsa-e2e-ig",
        "INSTAGRAM_APP_SECRET": "segredo-falso-e2e-ig",
        # chave do cofre só da bateria (32 bytes em base64; não abre nada de verdade)
        "LEO_CHAVE_MESTRA": "ZTJlLWNoYXZlLWZhbHNhLWRhLWJhdGVyaWEtMzJieXQ=",
        "LEO_EMAIL_PROVEDOR": "arquivo",
        "TELEGRAM_AVISOS_OPERADOR_CHAT_ID": "700000999",
        "LEO_EMAIL_PASTA": str(SAIDA / "emails"),
        "FOTOS_DEPOSITO": "local",
        "FOTOS_PASTA": str(SAIDA / "fotos"),
        "OPERADOR_NOME": "Operador da bateria",
        "E2E_TELAS": str(telas),
        "E2E_SAIDA": str(SAIDA),
    })
    return amb


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sem-docker", action="store_true", help="banco e Redis já existem (E2E_PG_HOST/E2E_REDIS_HOST)")
    p.add_argument("--manter", action="store_true", help="não derruba os contêineres no fim (para investigar)")
    p.add_argument("--sem-compilar", action="store_true", help="usa as telas já compiladas em logs/e2e/telas")
    p.add_argument("-k", default="", help="só os cenários com este texto no nome")
    p.add_argument("--ia-real", action="store_true",
                   help="M10 JORNADA: o modelo do atendimento é o Gemini de verdade (gasta; para em US$ 0,40)")
    args, resto = p.parse_known_args(argv)
    SAIDA.mkdir(parents=True, exist_ok=True)
    for pasta in ("emails", "fotos", "capturas"):
        shutil.rmtree(SAIDA / pasta, ignore_errors=True)
    try:
        if not args.sem_docker:
            subir_conteineres()
        telas = SAIDA / "telas" if args.sem_compilar else compilar_telas()
        amb = ambiente_limpo(telas,
                             os.environ.get("E2E_PG_HOST", "127.0.0.1"),
                             int(os.environ.get("E2E_PG_PORTA", PORTA_PG if not args.sem_docker else 5432)),
                             os.environ.get("E2E_REDIS_HOST", "127.0.0.1"),
                             int(os.environ.get("E2E_REDIS_PORTA", PORTA_REDIS if not args.sem_docker else 6379)))
        if args.ia_real:
            # Só a chave do Gemini sai do .env, lida aqui dentro e passada ao pytest; nunca é mostrada nem gravada.
            from dotenv import dotenv_values
            chave = (dotenv_values(RAIZ / ".env").get("GOOGLE_API_KEY") or "").strip()
            if not chave or chave.startswith("chave-falsa"):
                print("[e2e] GOOGLE_API_KEY real não encontrada. Nada foi gasto.")
                return 2
            amb.update({"GOOGLE_API_KEY": chave, "LEO_E2E_IA_REAL": "1", "LEO_API_TETO_USD": "0.50",
                        "E2E_PARAR_USD": "0.40"})
            del chave
            print("[e2e] IA REAL ligada (Gemini). Limite: para em US$ 0,40; teto US$ 0,50.")
        if args.sem_docker and os.environ.get("E2E_PG_SENHA"):
            amb["BANCO_URL_DONO"] = amb["BANCO_URL_DONO"].replace(SENHA_DONO, os.environ["E2E_PG_SENHA"])
        cmd = [sys.executable, "-m", "pytest", "-c", str(RAIZ / "tests_e2e" / "pytest.ini"), "-q",
               "-p", "no:cacheprovider", str(RAIZ / "tests_e2e")]
        if args.k:
            cmd += ["-k", args.k]
        cmd += resto
        print("[e2e] Rodando os cenários...")
        return _rodar(cmd, cwd=RAIZ, env=amb).returncode
    finally:
        if not args.sem_docker and not args.manter:
            derrubar_conteineres()
            print("[e2e] Contêineres da bateria derrubados.")


if __name__ == "__main__":
    raise SystemExit(main())
