"""
Backup automático diário (Maratona 8, OC2; K-1, K-2 e K-3 do raio-x).

Peça própria do Docker (serviço "backup"): python -m app.backup_diario (fica rodando; --agora faz um
backup e sai; --conferir faz a conferência de restauração e sai).

Todo dia, no horário LEO_BACKUP_HORA (padrão 03:00, no fuso do sistema, app/relogio.py):
  1. o backup cifrado do banco que já existia (app/backup.py: pg_dump -> Fernet com LEO_CHAVE_BACKUP);
  2. as FOTOS do depósito local (FOTOS_DEPOSITO=local), num pacote .tar cifrado com a mesma chave.
     Com a tomada nuvem as fotos já estão fora do servidor e não entram;
  3. guarda no destino (LEO_BACKUP_DESTINO): "pasta" (LEO_BACKUP_PASTA) ou "nuvem" (S3/R2, com as
     variáveis LEO_BACKUP_NUVEM_*; sem elas, a nuvem fica desligada e o backup avisa que falhou);
  4. mantém as LEO_BACKUP_COPIAS mais novas de cada tipo (padrão 14) e apaga as mais velhas.
O índice do conhecimento (Chroma) NÃO entra: ele é refeito a partir do banco (docs/seguranca.md).

Uma vez por semana (LEO_BACKUP_CONFERIR_DIA, padrão domingo), depois do backup: restaura o backup do
dia num banco temporário, confere as contagens de cada tabela com o banco de uso e apaga o temporário.

O resultado fica no Redis ("saude:backup"); o vigia avisa o operador se o backup do dia falhou ou não
rodou (app/vigia.py). Falhou: tenta de novo a cada hora, até 3 vezes no dia.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import tarfile
import tempfile
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from app import backup, relogio

CHAVE_SAUDE = "saude:backup"
HORA_PADRAO = "03:00"
COPIAS_PADRAO = 14
DIA_CONFERIR_PADRAO = 6                 # segunda = 0 ... domingo = 6
TENTATIVAS_NO_DIA = 3
ESPERA_NOVA_TENTATIVA = timedelta(hours=1)
PRAZO_SEM_BACKUP = timedelta(hours=26)  # o vigia reclama se o último backup certo é mais velho que isto
PREFIXO_BANCO = "banco_"
PREFIXO_FOTOS = "fotos_"
SUFIXO_FOTOS = ".tar.cifrado"
VARIAVEIS_NUVEM = ("LEO_BACKUP_NUVEM_ENDPOINT", "LEO_BACKUP_NUVEM_BALDE", "LEO_BACKUP_NUVEM_CHAVE_ID",
                   "LEO_BACKUP_NUVEM_SEGREDO")
_DIAS = {"segunda": 0, "terca": 1, "terça": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5,
         "sábado": 5, "domingo": 6}


# ------------------------------------------------------------ configuração

def hora_marcada() -> tuple[int, int]:
    texto = (os.environ.get("LEO_BACKUP_HORA") or HORA_PADRAO).strip()
    try:
        h, m = (int(p) for p in texto.split(":", 1))
        if 0 <= h < 24 and 0 <= m < 60:
            return h, m
    except ValueError:
        pass
    return 3, 0


def copias() -> int:
    try:
        return max(1, int(os.environ.get("LEO_BACKUP_COPIAS") or COPIAS_PADRAO))
    except ValueError:
        return COPIAS_PADRAO


def dia_de_conferir() -> int:
    texto = (os.environ.get("LEO_BACKUP_CONFERIR_DIA") or "").strip().lower()
    return _DIAS.get(texto, DIA_CONFERIR_PADRAO)


# ------------------------------------------------------------ destinos

class DestinoPasta:
    nome = "pasta"

    def __init__(self, pasta: Path):
        self.pasta = Path(pasta)

    def guardar(self, nome: str, dados: bytes) -> str:
        self.pasta.mkdir(parents=True, exist_ok=True)
        temporario = self.pasta / (nome + ".parcial")
        temporario.write_bytes(dados)
        os.replace(temporario, self.pasta / nome)          # nunca fica um backup pela metade com o nome certo
        return str(self.pasta / nome)

    def listar(self) -> list[str]:
        if not self.pasta.exists():
            return []
        return sorted(p.name for p in self.pasta.iterdir() if p.is_file() and not p.name.endswith(".parcial"))

    def ler(self, nome: str) -> bytes:
        return (self.pasta / nome).read_bytes()

    def apagar(self, nome: str) -> None:
        (self.pasta / nome).unlink(missing_ok=True)


class DestinoNuvem:
    """S3/R2 com a mesma assinatura do depósito de fotos (app/deposito.DepositoNuvem), num balde
    SEPARADO e PRIVADO (sem endereço público)."""
    nome = "nuvem"

    def __init__(self, nuvem, prefixo: str = "backups"):
        from app.deposito import CHAVE_DO_BACKUP
        self.nuvem = nuvem
        self.nuvem.chaves = CHAVE_DO_BACKUP          # este balde guarda backups, não fotos (regra de nome própria)
        self.prefixo = prefixo.strip("/")

    def _chave(self, nome: str) -> str:
        return f"{self.prefixo}/{nome}" if self.prefixo else nome

    def guardar(self, nome: str, dados: bytes) -> str:
        self.nuvem.guardar(self._chave(nome), dados)
        return f"nuvem:{self._chave(nome)}"

    def listar(self) -> list[str]:
        inicio = len(self.prefixo) + 1 if self.prefixo else 0
        return sorted(c[inicio:] for c in self.nuvem.listar(self.prefixo + "/" if self.prefixo else ""))

    def ler(self, nome: str) -> bytes:
        return self.nuvem.ler(self._chave(nome))

    def apagar(self, nome: str) -> None:
        self.nuvem.apagar(self._chave(nome))


def destino():
    """O destino ligado (lido do ambiente a cada chamada)."""
    qual = (os.environ.get("LEO_BACKUP_DESTINO") or "pasta").strip().lower()
    if qual == "pasta":
        return DestinoPasta(Path(os.environ.get("LEO_BACKUP_PASTA") or backup.PASTA_PADRAO))
    if qual in ("nuvem", "r2", "s3"):
        faltam = [v for v in VARIAVEIS_NUVEM if not (os.environ.get(v) or "").strip()]
        if faltam:
            raise backup.ErroBackup("Backup na nuvem desligado: faltam variáveis " + ", ".join(faltam) + ".")
        from app.deposito import DepositoNuvem
        nuvem = DepositoNuvem(os.environ["LEO_BACKUP_NUVEM_ENDPOINT"], os.environ["LEO_BACKUP_NUVEM_BALDE"],
                              os.environ["LEO_BACKUP_NUVEM_CHAVE_ID"], os.environ["LEO_BACKUP_NUVEM_SEGREDO"],
                              "", os.environ.get("LEO_BACKUP_NUVEM_REGIAO", "auto"))
        return DestinoNuvem(nuvem, os.environ.get("LEO_BACKUP_NUVEM_PREFIXO") or "backups")
    raise backup.ErroBackup(f"Destino de backup desconhecido: {qual[:20]}.")


# ------------------------------------------------------------ as fotos do depósito local

def pasta_das_fotos() -> Path | None:
    """A pasta do depósito local, ou None se as fotos estão na nuvem (já fora do servidor)."""
    if (os.environ.get("FOTOS_DEPOSITO") or "local").strip().lower() != "local":
        return None
    from app.deposito import PASTA_PADRAO
    return Path(os.environ.get("FOTOS_PASTA") or PASTA_PADRAO)


def pacote_das_fotos(pasta: Path) -> bytes:
    """Todas as fotos do depósito num .tar (caminhos relativos: loja/arquivo)."""
    saida = io.BytesIO()
    with tarfile.open(fileobj=saida, mode="w") as pacote:
        if pasta.exists():
            for arquivo in sorted(pasta.rglob("*")):
                if arquivo.is_file():
                    pacote.add(arquivo, arcname=arquivo.relative_to(pasta).as_posix(), recursive=False)
    return saida.getvalue()


def restaurar_fotos(dados_cifrados: bytes, pasta: Path) -> int:
    """Desfaz o pacote numa pasta (para a restauração). Recusa caminho que sai da pasta."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    total = 0
    with tarfile.open(fileobj=io.BytesIO(backup.decifrar(dados_cifrados)), mode="r") as pacote:
        for membro in pacote.getmembers():
            alvo = (pasta / membro.name).resolve()
            if not membro.isfile() or not str(alvo).startswith(str(pasta.resolve())):
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(pacote.extractfile(membro).read())
            total += 1
    return total


# ------------------------------------------------------------ o backup do dia

@dataclass
class Resultado:
    ok: bool
    banco: str = ""
    fotos: str = ""
    apagados: int = 0
    detalhe: str = ""


def _nome(prefixo: str, momento: datetime, sufixo: str) -> str:
    return f"{prefixo}{momento:%Y-%m-%d_%H%M%S}{sufixo}"


def limpar_antigos(alvo, manter: int) -> int:
    """Mantém as 'manter' cópias mais novas de cada tipo (o nome tem a data: ordem = idade)."""
    apagados = 0
    nomes = alvo.listar()
    for prefixo in (PREFIXO_BANCO, PREFIXO_FOTOS):
        do_tipo = sorted(n for n in nomes if n.startswith(prefixo))
        for nome in do_tipo[:-manter] if len(do_tipo) > manter else []:
            alvo.apagar(nome)
            apagados += 1
    return apagados


def fazer_backup_do_dia(agora: datetime | None = None, *, url: str | None = None, alvo=None,
                        despejar=None, pasta_fotos: Path | None | str = "padrao") -> Resultado:
    """Banco + fotos, cifrados, no destino; depois apaga as cópias velhas. Nunca levanta exceção."""
    agora = agora or relogio.agora_utc()
    try:
        backup._fernet()                                   # sem chave, nem começa
        if url is None:
            import banco
            url = banco.url_do_dono()
        alvo = alvo or destino()
        dados = (despejar or backup.despejar)(url)
        res = Resultado(ok=True)
        res.banco = alvo.guardar(_nome(PREFIXO_BANCO, agora, backup.SUFIXO), backup.cifrar(dados))
        pasta = pasta_das_fotos() if pasta_fotos == "padrao" else pasta_fotos
        if pasta is not None:
            res.fotos = alvo.guardar(_nome(PREFIXO_FOTOS, agora, SUFIXO_FOTOS),
                                     backup.cifrar(pacote_das_fotos(Path(pasta))))
        res.apagados = limpar_antigos(alvo, copias())
        return res
    except Exception as erro:
        detalhe = str(erro) if isinstance(erro, backup.ErroBackup) else type(erro).__name__
        return Resultado(ok=False, detalhe=detalhe[:300])


def conferir_restauracao(nome_backup: str, *, url: str | None = None, alvo=None) -> tuple[bool, str]:
    """Restaura o backup num banco TEMPORÁRIO, compara as contagens com o banco de uso e apaga o
    temporário. (True, "") se todas as tabelas batem."""
    import banco
    url = url or banco.url_do_dono()
    alvo = alvo or destino()
    temporario = banco.trocar_nome_do_banco(url, banco.nome_do_banco(url) + "_conferencia_auto")
    if banco.banco_existe(temporario):                     # sobra de uma conferência que caiu no meio
        backup.apagar_banco(temporario)
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / nome_backup
        arquivo.write_bytes(alvo.ler(nome_backup))
        try:
            backup.restaurar(str(arquivo), temporario)
            origem, copia = backup.contagens(url), backup.contagens(temporario)
        finally:
            if banco.banco_existe(temporario):
                backup.apagar_banco(temporario)
    diferentes = sorted(t for t in set(origem) | set(copia) if origem.get(t) != copia.get(t))
    # O banco de uso continua mudando depois do backup: só reprova tabela que SUMIU ou ficou vazia.
    graves = [t for t in diferentes if not copia.get(t) and origem.get(t)]
    if graves:
        return False, "tabelas vazias ou faltando na cópia: " + ", ".join(graves[:10])
    return True, ""


# ------------------------------------------------------------ estado (Redis) e agenda

def ler_estado(cliente) -> dict:
    try:
        texto = cliente.get(CHAVE_SAUDE)
        return json.loads(texto) if texto else {}
    except Exception:
        return {}


def _gravar_estado(cliente, estado: dict) -> None:
    try:
        cliente.set(CHAVE_SAUDE, json.dumps(estado, ensure_ascii=False))
    except Exception as erro:
        print(f"[Backup] Aviso: não consegui gravar o estado no Redis ({type(erro).__name__}).")


def _local(agora: datetime) -> datetime:
    return agora.astimezone(relogio.fuso_do_sistema())


def na_hora(agora: datetime, estado: dict) -> bool:
    """Já passou do horário de hoje e o backup de hoje ainda não deu certo (nem esgotou as tentativas)?"""
    local = _local(agora)
    h, m = hora_marcada()
    if (local.hour, local.minute) < (h, m):
        return False
    hoje = local.date().isoformat()
    if estado.get("dia") == hoje and estado.get("ok"):
        return False
    if estado.get("dia") == hoje:
        if int(estado.get("tentativas") or 0) >= TENTATIVAS_NO_DIA:
            return False
        ultima = estado.get("tentou_em")
        if ultima and agora - datetime.fromisoformat(ultima) < ESPERA_NOVA_TENTATIVA:
            return False
    return True


def rodar_se_for_a_hora(cliente, agora: datetime | None = None, *, fazer=None, conferir=None) -> dict | None:
    """Um giro da peça: faz o backup se for a hora. Devolve o estado novo, ou None se não era a hora."""
    agora = agora or relogio.agora_utc()
    estado = ler_estado(cliente)
    if not na_hora(agora, estado):
        return None
    hoje = _local(agora).date().isoformat()
    tentativas = int(estado.get("tentativas") or 0) + 1 if estado.get("dia") == hoje else 1
    r = (fazer or fazer_backup_do_dia)(agora)
    novo = {**estado, "dia": hoje, "tentativas": tentativas, "tentou_em": agora.isoformat(), "ok": r.ok,
            "detalhe": r.detalhe}
    if r.ok:
        novo["ultimo_ok_em"] = agora.isoformat()
        novo["copias_apagadas"] = r.apagados
        if _local(agora).weekday() == dia_de_conferir() and r.banco:
            nome = Path(r.banco.split(":", 1)[-1]).name
            try:
                certo, detalhe = (conferir or conferir_restauracao)(nome)
            except Exception as erro:
                certo, detalhe = False, (str(erro) if isinstance(erro, backup.ErroBackup)
                                         else type(erro).__name__)[:300]
            novo.update({"conferido_em": agora.isoformat(), "conferencia_ok": certo,
                         "conferencia_detalhe": detalhe})
    _gravar_estado(cliente, novo)
    print(f"[Backup] {'Feito' if r.ok else 'FALHOU'} ({agora:%Y-%m-%d %H:%M} UTC)"
          + (f": {r.detalhe}" if r.detalhe else ""))
    return novo


def problemas(estado: dict, agora: datetime) -> dict[str, str]:
    """Para o vigia: o que está errado com o backup AGORA (vazio = tudo certo)."""
    saida: dict[str, str] = {}
    local = _local(agora)
    h, m = hora_marcada()
    if estado.get("dia") == local.date().isoformat() and estado.get("ok") is False:
        saida["backup"] = (f"O backup de hoje falhou ({estado.get('tentativas')} tentativa(s)): "
                           f"{estado.get('detalhe') or 'sem detalhe'}.")
    else:
        ultimo = estado.get("ultimo_ok_em")
        passou_da_hora = (local.hour, local.minute) >= (h, m) and (local.hour * 60 + local.minute) - (h * 60 + m) >= 30
        if not estado:
            pass                       # a peça de backup nunca ligou (ambiente sem ela): nada a cobrar
        elif ultimo is None:
            ligado = estado.get("ligado_em")
            if passou_da_hora or (ligado and agora - datetime.fromisoformat(ligado) > PRAZO_SEM_BACKUP):
                saida["backup"] = "O backup automático ainda não rodou nenhuma vez. Confira a peça de backup."
        elif agora - datetime.fromisoformat(ultimo) > PRAZO_SEM_BACKUP:
            saida["backup"] = "O backup do dia não rodou (o último certo tem mais de 26 h). Confira a peça de backup."
    if estado.get("conferencia_ok") is False:
        saida["backup_conferencia"] = (f"A conferência semanal do backup falhou: "
                                       f"{estado.get('conferencia_detalhe') or 'sem detalhe'}.")
    return saida


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Backup automático diário do Léo (banco + fotos, cifrado).")
    parser.add_argument("--agora", action="store_true", help="faz um backup agora e sai")
    parser.add_argument("--conferir", metavar="ARQUIVO", help="confere a restauração deste backup e sai")
    parser.add_argument("--intervalo", type=int, default=60, help="segundos entre conferências da hora")
    args = parser.parse_args(argv)
    if args.agora:
        r = fazer_backup_do_dia()
        print(f"[Backup] {'Feito' if r.ok else 'FALHOU'}: {r.banco or r.detalhe}"
              + (f" + {r.fotos}" if r.fotos else ""))
        return 0 if r.ok else 1
    if args.conferir:
        certo, detalhe = conferir_restauracao(args.conferir)
        print("[Backup] Conferência: " + ("tudo certo." if certo else f"FALHOU: {detalhe}"))
        return 0 if certo else 1
    from app.jobs.trava import cliente_redis_sincrono
    from app import erros
    erros.instalar("backup")
    h, m = hora_marcada()
    try:                               # o vigia passa a cobrar o backup do dia (app/vigia.py)
        cliente = cliente_redis_sincrono()
        _gravar_estado(cliente, {**ler_estado(cliente), "ligado_em": relogio.agora_utc().isoformat()})
    except Exception as erro:
        print(f"[Backup] Aviso: Redis indisponível ao ligar ({type(erro).__name__}).")
    print(f"[Backup] Ligado. Backup diário às {h:02d}:{m:02d} (fuso do sistema), {copias()} cópias.")
    try:
        while True:
            try:
                rodar_se_for_a_hora(cliente_redis_sincrono())
            except Exception:
                traceback.print_exc()
                erros.capturar(onde="backup")
            time.sleep(max(15, args.intervalo))
    except KeyboardInterrupt:
        print("\n[Backup] Parado.")
    return 0


if __name__ == "__main__":
    import banco as _banco                  # SE3: o backup lê o banco inteiro (modo sistema, usuário dono)
    _banco.declarar_sistema("app/backup_diario.py")
    raise SystemExit(main())
