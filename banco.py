"""
Banco do Léo: PostgreSQL 17 (Maratona Postgres, PG1). Este arquivo é a ÚNICA camada de conexão:
nenhum outro arquivo abre conexão por conta própria.

- O endereço vem da variável BANCO_URL (no .env). Nunca escreva senha no código.
- conectar() empresta uma conexão de um "pool" (um grupo de conexões abertas e reaproveitadas);
  close() devolve a conexão ao pool.
- A conexão se comporta como a do SQLite que o código sempre usou, para nada mais precisar
  mudar de uma vez:
    * "?" nos comandos vira o marcador do PostgreSQL; "INSERT OR IGNORE" vira
      "ON CONFLICT DO NOTHING"; LIKE não diferencia maiúsculas (como no SQLite);
      CURRENT_TIMESTAMP vira agora_texto() (texto UTC, igual ao SQLite);
    * cada linha responde por posição (linha[0]) e por nome (linha["modelo"]);
    * lastrowid devolve o id da linha inserida;
    * soma e média voltam como número comum (int ou float), não Decimal.
- Migrações: arquivos em migracoes/ com o número na frente (020_base_postgres.sql é a base,
  equivalente às migrações 1 a 20 do SQLite). As aplicadas ficam na tabela migracoes_aplicadas.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import threading
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import ClientCursor, sql as _sql
from psycopg.adapt import Dumper, Loader
from psycopg_pool import ConnectionPool

try:                                    # o .env do projeto (BANCO_URL); nunca sobrescreve o ambiente
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:                     # pragma: no cover
    pass

PASTA_MIGRACOES = Path(__file__).resolve().parent / "migracoes"
VERSAO_SCHEMA = 36                       # 36 tratar como cliente durante o teste (Correções 1); 35 configuração geral do sistema (SE6); 34 venda "Veio do Léo" (M10 OB4); 33 período de experiência (M9 OP5); 32 sessões do operador (M9 OP1); 31 ficha, balcão e preço (M8 ES2); 30 importar estoque (M8 ES1); 29 implantação sem terminal (M7 IM); 28 visita com data (M7 V3); 27 chamado parado (M7 V1); 20 base; 21 Instagram; 22 cofre (SE2); 23 tranca por loja e 24 chaves da loja (SE3); 25 cutucada (RG3b); 26 ciclo do remarketing (RG3c)
POOL_MIN = int(os.getenv("BANCO_POOL_MIN", "1"))
POOL_MAX = int(os.getenv("BANCO_POOL_MAX", "10"))
ESPERA_POOL_S = float(os.getenv("BANCO_POOL_ESPERA_S", "30"))

# Erros que o resto do código pode tratar sem conhecer o psycopg.
Erro = psycopg.Error
ErroDeIntegridade = psycopg.errors.IntegrityError
ErroOperacional = psycopg.OperationalError


class BancoNaoConfigurado(RuntimeError):
    """Falta a BANCO_URL no .env."""


# ---------------------------------------------------------------- qual banco

_url_em_uso: str | None = None           # trocado pelos testes e pela bancada (apontar_para)
_url_do_dono_em_uso: str | None = None   # SE3: o dono das tabelas (migrações), quando é outro usuário


def url_do_banco() -> str:
    """O endereço que o APP usa (SE3: no Docker, o usuário leo_app, que passa pela tranca por loja)."""
    url = _url_em_uso or os.getenv("BANCO_URL")
    if not url:
        raise BancoNaoConfigurado(
            "Falta a BANCO_URL no .env (veja .env.example). Suba o banco com: docker compose up -d")
    return url


def url_do_dono() -> str:
    """SE3: o endereço do DONO das tabelas (migrações, backup, criar e apagar banco). Sem
    BANCO_URL_DONO, é a própria BANCO_URL (o jeito de antes: um usuário só)."""
    if _url_em_uso:
        return _url_do_dono_em_uso or _url_em_uso
    return os.getenv("BANCO_URL_DONO") or url_do_banco()


def apontar_para(url: str | None, *, dono: str | None = None) -> None:
    """Usa outro banco (testes e bancada). None volta para a BANCO_URL. SE3: 'dono' é o endereço
    do dono das tabelas daquele banco (sem ele, o próprio url)."""
    global _url_em_uso, _url_do_dono_em_uso
    _url_em_uso = url
    _url_do_dono_em_uso = dono if url else None


def nome_do_banco(url: str) -> str:
    return urlsplit(url).path.lstrip("/")


def trocar_nome_do_banco(url: str, nome: str) -> str:
    partes = urlsplit(url)
    return urlunsplit(partes._replace(path="/" + nome))


def url_sem_senha(url: str) -> str:
    """Para mensagens e logs: nunca mostrar a senha."""
    partes = urlsplit(url)
    if partes.password:
        netloc = partes.netloc.replace(":" + partes.password + "@", ":***@")
        partes = partes._replace(netloc=netloc)
    return urlunsplit(partes)


# ---------------------------------------------------------------- tipos (igual ao SQLite)

class _TextoLiteral(Dumper):
    """Manda o valor como texto entre aspas: o PostgreSQL decide o tipo pelo lugar onde ele
    entra (coluna de texto ou de número), como o SQLite fazia."""
    oid = 0

    def dump(self, obj):
        return self._texto(obj).encode()

    def quote(self, obj):
        return b"'" + self._texto(obj).replace("'", "''").encode() + b"'"

    def _texto(self, obj) -> str:
        return str(obj)


class _InteiroComoTexto(_TextoLiteral):
    pass


class _BoolComoInteiro(_TextoLiteral):
    def _texto(self, obj) -> str:            # True/False viram 1/0, como no SQLite
        return "1" if obj else "0"


class _DataHoraComoTexto(_TextoLiteral):
    def _texto(self, obj) -> str:            # mesmo texto que o sqlite3 gravava
        return obj.isoformat(" ")


class _DataComoTexto(_TextoLiteral):
    def _texto(self, obj) -> str:
        return obj.isoformat()


class _NumeroComum(Loader):
    """numeric (resultado de SUM, AVG...) volta como int ou float, como no SQLite."""

    def load(self, data):
        texto = bytes(data).decode()
        if "." in texto or "e" in texto.lower() or texto in ("NaN", "Infinity", "-Infinity"):
            return float(texto)
        return int(texto)


def _configurar(conexao: psycopg.Connection) -> None:
    adaptadores = conexao.adapters
    adaptadores.register_dumper(bool, _BoolComoInteiro)
    adaptadores.register_dumper(int, _InteiroComoTexto)
    adaptadores.register_dumper(_dt.datetime, _DataHoraComoTexto)
    adaptadores.register_dumper(_dt.date, _DataComoTexto)
    adaptadores.register_loader("numeric", _NumeroComum)


# ---------------------------------------------------------------- tradução do SQL

_PALAVRA = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _pedacos(texto: str):
    """Separa o comando em (é_código, pedaço): textos entre aspas e comentários não são mexidos."""
    i, n, inicio = 0, len(texto), 0
    while i < n:
        c = texto[i]
        if c in ("'", '"'):
            if i > inicio:
                yield True, texto[inicio:i]
            j = i + 1
            while j < n:
                if texto[j] == c:
                    if j + 1 < n and texto[j + 1] == c:
                        j += 2
                        continue
                    break
                j += 1
            yield False, texto[i:j + 1]
            i = inicio = j + 1
            continue
        if c == "-" and texto.startswith("--", i):
            if i > inicio:
                yield True, texto[inicio:i]
            j = texto.find("\n", i)
            j = n if j == -1 else j
            yield False, texto[i:j]
            i = inicio = j
            continue
        i += 1
    if inicio < n:
        yield True, texto[inicio:]


_INSERT_IGNORE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\b", re.I)
_INSERT = re.compile(r"^\s*INSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)
_LIKE = re.compile(r"\bLIKE\b", re.I)
_AGORA = re.compile(r"\bCURRENT_TIMESTAMP\b", re.I)
# "a IS ?" do SQLite (igual, valendo também para vazio) = "IS NOT DISTINCT FROM" no PostgreSQL.
_IS_NOT_MARCADOR = re.compile(r"\bIS\s+NOT\s+%s", re.I)
_IS_MARCADOR = re.compile(r"\bIS\s+%s", re.I)
_RETURNING = re.compile(r"\bRETURNING\b", re.I)
_PROIBIDO = re.compile(r"^\s*(PRAGMA|INSERT\s+OR\s+REPLACE|BEGIN\s+IMMEDIATE)\b", re.I)


@lru_cache(maxsize=4096)
def traduzir(comando: str, com_parametros: bool) -> tuple[str, str | None]:
    """Devolve (comando para o PostgreSQL, tabela do INSERT ou None)."""
    if _PROIBIDO.match(comando):
        raise NotImplementedError(f"Comando só do SQLite, não traduzido: {comando.strip()[:60]!r}")
    ignorar = bool(_INSERT_IGNORE.match(comando))
    if ignorar:
        comando = _INSERT_IGNORE.sub("INSERT INTO", comando, count=1)
    partes = []
    for e_codigo, pedaco in _pedacos(comando):
        if e_codigo:
            if com_parametros:
                pedaco = pedaco.replace("%", "%%").replace("?", "%s")
            pedaco = _LIKE.sub("ILIKE", pedaco)
            if com_parametros:
                pedaco = _IS_NOT_MARCADOR.sub("IS DISTINCT FROM %s", pedaco)
                pedaco = _IS_MARCADOR.sub("IS NOT DISTINCT FROM %s", pedaco)
            pedaco = _AGORA.sub("agora_texto()", pedaco)
        elif com_parametros:
            pedaco = pedaco.replace("%", "%%")
        partes.append(pedaco)
    traduzido = "".join(partes).rstrip().rstrip(";")
    if ignorar:
        traduzido += " ON CONFLICT DO NOTHING"
    m = _INSERT.match(traduzido)
    tabela = m.group(1).lower() if m and not _RETURNING.search(traduzido) else None
    return traduzido, tabela


# ---------------------------------------------------------------- linhas

class Linha(tuple):
    """Uma linha do resultado: linha[0] ou linha["coluna"], dict(linha), linha.keys()."""
    __slots__ = ()
    _nomes: tuple = ()
    _posicao: dict = {}

    def __getitem__(self, chave):
        if isinstance(chave, str):
            try:
                return tuple.__getitem__(self, self._posicao[chave])
            except KeyError:
                raise IndexError(f"Coluna inexistente: {chave}") from None
        return tuple.__getitem__(self, chave)

    def keys(self):
        return list(self._nomes)


@lru_cache(maxsize=1024)
def _classe_da_linha(nomes: tuple) -> type:
    return type("Linha", (Linha,), {"__slots__": (), "_nomes": nomes,
                                    "_posicao": {n: i for i, n in enumerate(nomes)}})


def _fabrica_de_linhas(cursor):
    if not cursor.description:
        return tuple
    classe = _classe_da_linha(tuple(c.name for c in cursor.description))
    return classe


# ---------------------------------------------------------------- pool

_pools: dict[str, ConnectionPool] = {}
_trava_pools = threading.Lock()
_tabelas_com_id: dict[str, frozenset] = {}


def _pool(url: str) -> ConnectionPool:
    pool = _pools.get(url)
    if pool is None:
        with _trava_pools:
            pool = _pools.get(url)
            if pool is None:
                pool = ConnectionPool(
                    url, min_size=POOL_MIN, max_size=POOL_MAX, timeout=ESPERA_POOL_S,
                    kwargs={"cursor_factory": ClientCursor, "autocommit": False},
                    configure=_configurar, reset=_apagar_marca, open=True, name="leo")
                _pools[url] = pool
    return pool


_pools_memoria: dict[str, ConnectionPool] = {}
POOL_MEMORIA_MAX = int(os.getenv("BANCO_POOL_MEMORIA_MAX", "4"))


def pool_da_memoria(url: str | None = None) -> ConnectionPool:
    """PG2: pool só da memória das conversas (biblioteca do LangGraph, PostgresSaver), que pede
    conexões do jeito dela (autocommit e linhas como dicionário). Mesmo banco da BANCO_URL."""
    from psycopg.rows import dict_row
    url = url or url_do_banco()
    pool = _pools_memoria.get(url)
    if pool is None:
        with _trava_pools:
            pool = _pools_memoria.get(url)
            if pool is None:
                pool = ConnectionPool(
                    url, min_size=1, max_size=POOL_MEMORIA_MAX, timeout=ESPERA_POOL_S,
                    kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
                    open=True, name="leo-memoria")
                _pools_memoria[url] = pool
    return pool


def fechar_pools() -> None:
    """Fecha todas as conexões abertas (fim do processo, testes)."""
    with _trava_pools:
        for pool in [*_pools.values(), *_pools_memoria.values()]:
            pool.close()
        _pools.clear()
        _pools_memoria.clear()
        _tabelas_com_id.clear()


def fechar_pool(url: str) -> None:
    with _trava_pools:
        pools = [_pools.pop(url, None), _pools_memoria.pop(url, None)]
        _tabelas_com_id.pop(url, None)
    for pool in pools:
        if pool:
            pool.close()


def criar_banco_vazio(url_base: str, nome: str) -> str:
    """Apaga (se existir) e cria um banco vazio com esse nome, no mesmo servidor da url_base.
    Para a bancada e os testes. Devolve o endereço do banco novo."""
    url = trocar_nome_do_banco(url_base, nome)
    apagar_banco(url)
    with psycopg.connect(trocar_nome_do_banco(url_base, "postgres"), autocommit=True) as c:
        c.execute(_sql.SQL("CREATE DATABASE {}").format(_sql.Identifier(nome)))
    return url


def apagar_banco(url: str) -> None:
    """Apaga um banco inteiro. Recusa o banco de uso (BANCO_URL)."""
    nome = nome_do_banco(url)
    uso = os.getenv("BANCO_URL")
    if uso and nome == nome_do_banco(uso):
        raise RuntimeError("Recusado: este é o banco de uso.")
    fechar_pool(url)
    with psycopg.connect(trocar_nome_do_banco(url, "postgres"), autocommit=True) as c:
        c.execute(_sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(_sql.Identifier(nome)))


def estado_inicial() -> dict:
    """Fotografia do que as migrações deixam gravado (a loja 1). Testes e bancada."""
    conexao = conectar()
    try:
        semente = {}
        for tabela in tabelas():
            cur = conexao.execute(f"SELECT * FROM {tabela}")
            semente[tabela] = ([d.name for d in cur.description], [tuple(l) for l in cur.fetchall()])
        return semente
    finally:
        conexao.close()


def voltar_ao_estado_inicial(semente: dict) -> None:
    """Esvazia todas as tabelas e grava de novo a fotografia do estado_inicial().
    Recusa o banco de uso (BANCO_URL). Testes e bancada."""
    uso = os.getenv("BANCO_URL")
    if uso and nome_do_banco(url_do_banco()) == nome_do_banco(uso):
        raise RuntimeError("Recusado: este é o banco de uso.")
    conexao = conectar()
    bruta = conexao._bruta
    try:
        # DELETE (e não TRUNCATE): em tabela pequena é muito mais rápido, e os testes limpam o
        # banco antes de CADA teste. Os contadores de id voltam ao começo no mesmo comando.
        com_id = _ids_por_tabela(conexao._url, bruta)
        comandos = [f"DELETE FROM {t}" for t in semente]
        comandos += [f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), 1, false)"
                     for t in semente if t in com_id]
        # SE3: numa transação só (as chaves da loja, migração 24, são conferidas no fim dela).
        with bruta.transaction():
            bruta.execute("; ".join(comandos))
            for tabela, (nomes, linhas) in semente.items():
                if not linhas:
                    continue
                marcas = ", ".join(["%s"] * len(nomes))
                with bruta.cursor() as cur:
                    cur.executemany(f"INSERT INTO {tabela} ({', '.join(nomes)}) VALUES ({marcas})", linhas)
                if "id" in nomes:                    # o próximo id automático vem depois da semente
                    bruta.execute(f"SELECT setval(pg_get_serial_sequence('{tabela}', 'id'), "
                                  f"(SELECT MAX(id) FROM {tabela}))")
        conexao.commit()
    finally:
        conexao.close()


def estatisticas_do_pool() -> dict:
    """Números do pool da BANCO_URL em uso (teste de carga, PG3)."""
    pool = _pools.get(url_do_banco())
    return dict(pool.get_stats()) if pool else {}


def _ids_por_tabela(url: str, conexao: psycopg.Connection) -> frozenset:
    tabelas = _tabelas_com_id.get(url)
    if tabelas is None:
        with conexao.cursor() as cur:
            cur.execute("SELECT table_name FROM information_schema.columns "
                        "WHERE table_schema = current_schema() AND column_name = 'id' "
                        "AND is_identity = 'YES'")
            tabelas = frozenset(r[0] for r in cur.fetchall())
        _tabelas_com_id[url] = tabelas
    return tabelas


# ---------------------------------------------------------------- conexão

# DK3 (Maratona Docker): transação só quando precisa. Antes, TODA conexão abria uma transação
# (BEGIN) no primeiro comando e desfazia (ROLLBACK) ao fechar, até para uma leitura simples:
# 3 idas ao banco por consulta. Um turno faz ~18 consultas, cada uma na sua conexão: eram ~50
# idas só de BEGIN/ROLLBACK. Agora a leitura simples roda sem transação; o primeiro comando que
# não é leitura simples (escrita, SET LOCAL, SELECT ... FOR UPDATE, função que mexe em
# sequência ou trava de transação) abre a transação, e daí em diante tudo é como antes (commit
# confirma, rollback ou fechar sem commit desfaz). No READ COMMITTED (o padrão do PostgreSQL,
# usado aqui) cada comando já enxerga o que estava confirmado na hora: a leitura fora da
# transação vê a mesma coisa que veria dentro. Conexão somente leitura continua como antes.
_LEITURA_SIMPLES = re.compile(r"^\s*(SELECT|WITH|EXPLAIN|SHOW)\b", re.I)
_PRECISA_DE_TRANSACAO = re.compile(
    r"\bFOR\s+(UPDATE|SHARE|NO\s+KEY|KEY)\b|\b(INSERT|UPDATE|DELETE|MERGE|TRUNCATE|ANALYZE)\b"
    r"|advisory_xact|nextval|setval|set_config|\bINTO\b", re.I)

# SE0 (Maratona Segurança): SELECT que chama uma FUNÇÃO pode gravar (ex.: uma função do banco que
# faz INSERT). Na dúvida, abre a transação: só as funções desta lista (que só leem) e as palavras
# do SQL seguidas de "(" deixam a leitura sem transação. Função nova numa leitura = abre
# transação (fica certo, só um pouco mais lento); se ela só lê, entra aqui.
FUNCOES_SO_LEITURA = frozenset("""
    count sum avg min max coalesce nullif greatest least lower upper trim ltrim rtrim btrim substr
    substring length char_length octet_length strpos position replace concat concat_ws split_part
    left right lpad rpad regexp_replace regexp_match regexp_matches translate format to_char
    to_date to_timestamp to_number cast date_trunc date_part extract now current_date age abs
    round floor ceil ceiling mod power sqrt string_agg array_agg json_agg jsonb_agg
    json_build_object jsonb_build_object json_object_agg jsonb_object_agg json_array_elements
    jsonb_array_elements jsonb_array_elements_text json_array_elements_text
    json_extract_path_text jsonb_extract_path_text to_json to_jsonb jsonb_typeof row_number rank
    dense_rank lag lead first_value last_value bool_or bool_and every unnest generate_series
    array_length array_position cardinality md5 encode decode current_schema current_setting
    pg_typeof version to_regclass pg_get_serial_sequence agora_texto sem_acento fone_br
    exists any all in values over filter row array interval distinct on using lateral and or not
    as is like ilike between some where from select with when then else case by join union
    intersect except having group order limit offset returning
""".split())
_CHAMADA = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_TEXTO_ENTRE_ASPAS = re.compile(r"'(?:[^']|'')*'")


def _chama_funcao_desconhecida(comando: str) -> bool:
    codigo = _TEXTO_ENTRE_ASPAS.sub("''", comando)
    return any(nome.lower() not in FUNCOES_SO_LEITURA for nome in _CHAMADA.findall(codigo))


def leitura_simples(comando: str) -> bool:
    """True se o comando só lê e não precisa de transação (DK3). Só conta o que COMEÇA com SELECT,
    WITH, EXPLAIN ou SHOW (comentário antes, COPY, LOCK, SET, VALUES, CALL, DO: abre); escrita em
    qualquer lugar (inclusive dentro do WITH), EXPLAIN ANALYZE, set_config ou função fora da
    lista: abre."""
    return (bool(_LEITURA_SIMPLES.match(comando)) and not _PRECISA_DE_TRANSACAO.search(comando)
            and not _chama_funcao_desconhecida(comando))


class Cursor:
    def __init__(self, conexao: "Conexao"):
        self._conexao = conexao
        self._cur = conexao._bruta.cursor(row_factory=_fabrica_de_linhas)
        self.lastrowid = None
        self._pendente = None             # linha do RETURNING id, guardada até alguém pedir

    def execute(self, comando: str, parametros=()):
        if self._conexao._rastro is not None:
            self._conexao._rastro(comando)
        tem = bool(parametros)
        traduzido, tabela = traduzir(comando, tem)
        self._conexao._antes_do_comando(traduzido)
        if tabela and tabela in self._conexao._tabelas_com_id():
            traduzido += " RETURNING id"
        self._cur.execute(traduzido, parametros if tem else None)
        self.lastrowid = None
        if tabela and tabela in self._conexao._tabelas_com_id():
            linha = self._cur.fetchone() if self._cur.rowcount else None
            self.lastrowid = linha[0] if linha else None
        return self

    def executemany(self, comando: str, sequencia):
        traduzido, _ = traduzir(comando, True)
        self._conexao._antes_do_comando(traduzido)
        self._cur.executemany(traduzido, list(sequencia))
        return self

    def fetchone(self):
        if self._cur.description is None or self.lastrowid is not None:
            return None
        return self._cur.fetchone()

    def fetchall(self):
        if self._cur.description is None or self.lastrowid is not None:
            return []
        return self._cur.fetchall()

    def fetchmany(self, tamanho: int = 1):
        if self._cur.description is None:
            return []
        return self._cur.fetchmany(tamanho)

    def __iter__(self):
        return iter(self.fetchall())

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    @property
    def description(self):
        return self._cur.description

    def close(self) -> None:
        self._cur.close()


class Conexao:
    """Conexão emprestada do pool, com o mesmo jeito de usar da conexão do SQLite."""

    def __init__(self, url: str, *, somente_leitura: bool = False):
        self._url = url
        self._pool = _pool(url)
        self._bruta = self._pool.getconn()
        self._fechada = False
        self._rastro = None
        try:                                       # SE3: a loja (ou o modo sistema) desta conexão
            _gravar_marca(self._bruta, *marca_atual().valores())
        except Exception:
            self._pool.putconn(self._bruta)
            raise
        # DK3: sem transação até precisar (ver leitura_simples). Somente leitura: como antes.
        self._sob_demanda = not somente_leitura
        if somente_leitura:
            self._bruta.execute("SET TRANSACTION READ ONLY")
        else:
            self._bruta.autocommit = True

    def _antes_do_comando(self, comando: str) -> None:
        """DK3: abre a transação no primeiro comando que não é leitura simples."""
        if self._sob_demanda and self._bruta.autocommit and not leitura_simples(comando):
            self._bruta.autocommit = False          # o psycopg manda o BEGIN junto deste comando

    def _transacao_terminou(self) -> None:
        if self._sob_demanda and not self._bruta.autocommit:
            self._bruta.autocommit = True

    def _tabelas_com_id(self) -> frozenset:
        return _ids_por_tabela(self._url, self._bruta)

    def cursor(self) -> Cursor:
        return Cursor(self)

    def set_trace_callback(self, funcao) -> None:
        """Chama funcao(comando) a cada comando desta conexão (testes que contam consultas)."""
        self._rastro = funcao

    def execute(self, comando: str, parametros=()) -> Cursor:
        return Cursor(self).execute(comando, parametros)

    def executemany(self, comando: str, sequencia) -> Cursor:
        return Cursor(self).executemany(comando, sequencia)

    def commit(self) -> None:
        if self._bruta.autocommit:                 # DK3: nada aberto, nada a confirmar
            return
        self._bruta.commit()
        self._transacao_terminou()

    def rollback(self) -> None:
        if self._bruta.autocommit:
            return
        self._bruta.rollback()
        self._transacao_terminou()

    @property
    def in_transaction(self) -> bool:
        return self._bruta.info.transaction_status != psycopg.pq.TransactionStatus.IDLE

    def close(self) -> None:
        if self._fechada:
            return
        self._fechada = True
        try:
            if self._bruta.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                self._bruta.rollback()          # como o SQLite: fechar sem commit desfaz
        except psycopg.Error:
            pass
        try:
            if self._bruta.autocommit:              # DK3: devolve no jeito de sempre
                self._bruta.autocommit = False
        except psycopg.Error:
            pass
        self._pool.putconn(self._bruta)

    def __enter__(self):
        return self

    def __exit__(self, tipo, valor, rastro):
        # Como o sqlite3: o "with" confirma (ou desfaz, se deu erro), mas não fecha.
        if tipo is None:
            self.commit()
        else:
            self.rollback()
        return False

    def __del__(self):                        # conexão esquecida aberta volta para o pool
        try:
            self.close()
        except Exception:
            pass


def conectar(*, somente_leitura: bool = False) -> Conexao:
    """Empresta uma conexão do banco. Sempre feche (close) no fim.
    somente_leitura=True: a conexão recusa qualquer escrita (telas que só consultam)."""
    return Conexao(url_do_banco(), somente_leitura=somente_leitura)


# ---------------------------------------------------------------- migrações

_TABELA_MIGRACOES = """
CREATE TABLE IF NOT EXISTS migracoes_aplicadas (
    versao INTEGER PRIMARY KEY,
    nome TEXT NOT NULL,
    aplicada_em TEXT NOT NULL DEFAULT to_char(clock_timestamp() AT TIME ZONE 'UTC',
                                              'YYYY-MM-DD HH24:MI:SS')
)
"""
_TRAVA_MIGRACAO = 7_243_001             # número fixo da trava (duas cópias não migram juntas)


def migracoes_disponiveis() -> list[tuple[int, str, Path]]:
    """(número, nome, arquivo) em ordem. Número repetido é erro: nunca se reaproveita número."""
    lista = []
    for arquivo in sorted(PASTA_MIGRACOES.glob("*.sql")):
        m = re.match(r"^(\d+)_(.+)\.sql$", arquivo.name)
        if not m:
            continue
        lista.append((int(m.group(1)), m.group(2), arquivo))
    numeros = [n for n, _, _ in lista]
    if len(numeros) != len(set(numeros)):
        raise RuntimeError("Duas migrações com o mesmo número em migracoes/.")
    if 21 in numeros and not any("instagram" in nome for n, nome, _ in lista if n == 21):
        raise RuntimeError("A migração 21 é reservada ao Instagram.")
    return lista


def versao_schema(conexao=None) -> int:
    propria = conexao is None
    conexao = conexao or conectar()
    try:
        existe = conexao.execute("SELECT to_regclass('migracoes_aplicadas') IS NOT NULL").fetchone()[0]
        if not existe:
            return 0
        return int(conexao.execute("SELECT COALESCE(MAX(versao), 0) FROM migracoes_aplicadas")
                   .fetchone()[0])
    finally:
        if propria:
            conexao.close()


def migrar() -> list[int]:
    """Aplica, em ordem, as migrações que ainda não rodaram. Cada uma é tudo ou nada.
    Devolve os números aplicados agora."""
    aplicadas_agora = []
    if _tudo_aplicado_sem_ser_dono():
        return aplicadas_agora
    with psycopg.connect(url_do_dono(), autocommit=True) as bruta:
        bruta.execute("SELECT pg_advisory_lock(%s)", (_TRAVA_MIGRACAO,))
        try:
            bruta.execute(_TABELA_MIGRACOES)
            feitas = {r[0] for r in bruta.execute("SELECT versao FROM migracoes_aplicadas")}
            for numero, nome, arquivo in migracoes_disponiveis():
                if numero in feitas:
                    continue
                with bruta.transaction():
                    bruta.execute(arquivo.read_text(encoding="utf-8"))
                    bruta.execute("INSERT INTO migracoes_aplicadas (versao, nome) VALUES (%s, %s)",
                                  (numero, nome))
                aplicadas_agora.append(numero)
            _preparar_tabelas_da_memoria(bruta)
            _preparar_usuario_do_app_pelo_ambiente(bruta)
        finally:
            bruta.execute("SELECT pg_advisory_unlock(%s)", (_TRAVA_MIGRACAO,))
    _tabelas_com_id.clear()
    return aplicadas_agora


def _tudo_aplicado_sem_ser_dono() -> bool:
    """Conserto do SE3: o relógio (e os scripts) chamam criar_tabelas() ao ligar. Com o usuário do
    app (leo_app), que não pode criar tabela, isso quebrava. Agora: quem NÃO é dono das tabelas só
    confere; se todas as migrações já estão aplicadas, segue (nada a fazer). Se falta alguma, para
    com uma mensagem clara (quem migra é o serviço "migrar", com o dono)."""
    with psycopg.connect(url_do_dono(), autocommit=True) as bruta:
        dono = bruta.execute(
            "SELECT rolsuper OR pg_has_role(current_user, (SELECT tableowner FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename = 'lojas'), 'USAGE') "
            "FROM pg_roles WHERE rolname = current_user").fetchone()
        if dono is None or dono[0] is None or dono[0]:
            return False                 # banco novo (sem a tabela lojas) ou dono: migra como sempre
        existe = bruta.execute("SELECT to_regclass('migracoes_aplicadas') IS NOT NULL").fetchone()[0]
        feitas = {r[0] for r in bruta.execute("SELECT versao FROM migracoes_aplicadas")} if existe else set()
    faltam = [n for n, _, _ in migracoes_disponiveis() if n not in feitas]
    if faltam:
        raise RuntimeError(f"Faltam as migrações {faltam} e este usuário não é dono das tabelas. "
                           "Rode o serviço migrar (docker compose up -d) ou use o dono (BANCO_URL_DONO).")
    return True


def _preparar_tabelas_da_memoria(bruta: psycopg.Connection) -> None:
    """PG2: as tabelas da memória das conversas (checkpoints...) são da biblioteca do LangGraph,
    que tem a própria lista de mudanças (tabela checkpoint_migrations). Não usam a nossa
    numeração: são criadas e atualizadas pelo setup() dela, aqui, junto com as nossas."""
    from psycopg.rows import dict_row
    from langgraph.checkpoint.postgres import PostgresSaver
    bruta.row_factory = dict_row
    try:
        PostgresSaver(bruta).setup()
    finally:
        bruta.row_factory = psycopg.rows.tuple_row


def criar_tabelas():
    """Cria as tabelas (se ainda não existem) e aplica as migrações."""
    migrar()
    print(f"Tabelas criadas/migradas (schema v{VERSAO_SCHEMA}).")


def tabelas() -> list[str]:
    """Nomes das tabelas do Léo (sem a de controle das migrações)."""
    conexao = conectar()
    try:
        return [r[0] for r in conexao.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE' "
            "AND table_name <> 'migracoes_aplicadas' ORDER BY table_name").fetchall()]
    finally:
        conexao.close()


def colunas(tabela: str) -> list[str]:
    conexao = conectar()
    try:
        return [r[0] for r in conexao.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = current_schema() AND table_name = ? ORDER BY ordinal_position",
            (tabela,)).fetchall()]
    finally:
        conexao.close()


def acertar_contadores(conexao=None) -> None:
    """Depois de gravar linhas com id escolhido (importação, demo), o próximo id automático
    continua depois do maior que existe."""
    propria = conexao is None
    conexao = conexao or conectar()
    try:
        for (tabela,) in conexao.execute(
                "SELECT table_name FROM information_schema.columns WHERE table_schema = "
                "current_schema() AND column_name = 'id' AND is_identity = 'YES'").fetchall():
            nome = _sql.Identifier(tabela)
            conexao._bruta.execute(_sql.SQL(
                "SELECT setval(pg_get_serial_sequence({t}, 'id'), "
                "GREATEST((SELECT COALESCE(MAX(id), 0) FROM {n}), 1), "
                "(SELECT COUNT(*) > 0 FROM {n}))").format(t=_sql.Literal(tabela), n=nome))
        if propria:
            conexao.commit()
    finally:
        if propria:
            conexao.close()


def popular_estoque_exemplo():
    """Insere alguns carros de exemplo, só se a tabela estiver vazia."""
    conexao = conectar()
    try:
        total = conexao.execute("SELECT COUNT(*) FROM estoque").fetchone()[0]
        if total > 0:
            print(f"Estoque já tem {total} carros. Nada a inserir.")
            return
        carros = [
            ("Honda", "Civic", 2019, 48000, "Branco", "Automático", 98000.00, "disponivel"),
            ("Fiat", "Doblò", 2016, 110000, "Prata", "Manual", 52000.00, "disponivel"),
            ("Toyota", "Corolla", 2021, 32000, "Preto", "Automático", 135000.00, "disponivel"),
            ("Volkswagen", "Gol", 2018, 65000, "Branco", "Manual", 42000.00, "disponivel"),
            ("Chevrolet", "Onix", 2020, 40000, "Vermelho", "Automático", 68000.00, "disponivel"),
            ("Hyundai", "HB20", 2019, 55000, "Prata", "Manual", 54000.00, "disponivel"),
            ("Honda", "Civic", 2017, 72000, "Preto", "Automático", 82000.00, "vendido"),
        ]
        conexao.executemany(
            "INSERT INTO estoque (marca, modelo, ano, km, cor, cambio, preco, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", carros)
        conexao.commit()
        print(f"Inseridos {len(carros)} carros de exemplo.")
    finally:
        conexao.close()


if __name__ == "__main__":
    criar_tabelas()
    popular_estoque_exemplo()


# ---------------------------------------------------------------- SE2: backup (só aqui se abre conexão)

def _admin(url: str):
    return psycopg.connect(trocar_nome_do_banco(url, "postgres"), autocommit=True)


def banco_existe(url: str) -> bool:
    with _admin(url) as c:
        return c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome_do_banco(url),)).fetchone() is not None



def contagens_das_tabelas(url: str) -> dict[str, int]:
    """Linhas de cada tabela (esquema public) de QUALQUER banco do servidor (backup restaurado)."""
    from psycopg import sql
    with psycopg.connect(url) as c:
        nomes = [l[0] for l in c.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' "
            "AND table_type = 'BASE TABLE' ORDER BY table_name").fetchall()]
        return {t: c.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(sql.Identifier(t))).fetchone()[0]
                for t in nomes}


# ---------------------------------------------------------------- SE3: a loja da conexão (RLS)
#
# Row Level Security (migração 23): nas tabelas com loja_id, a linha só aparece (e só pode ser
# gravada) se loja_id = a loja MARCADA na conexão, ou se a conexão estiver no modo "sistema".
# Conexão sem marca não vê nada dessas tabelas.
#
# Quem marca é este arquivo, no conectar(), a partir da "marca atual":
# - API do painel: cada pedido começa SEM marca (pedido_do_painel) e, assim que a sessão é lida,
#   recebe a loja da sessão (marcar_loja_do_pedido). Nunca o modo sistema, com UMA exceção
#   explícita e curta: achar a sessão pelo token e a pessoa pelo e-mail ANTES do login (ainda não
#   se sabe a loja). Esses pontos usam como_sistema("motivo") e estão listados no docs/seguranca.md.
# - webhook, relógio, operador, simulador, vigia, bot e scripts: declaram o modo sistema ao ligar
#   (declarar_sistema("quem")). Cada lugar está listado no docs/seguranca.md.
# A marca é da SESSÃO do PostgreSQL (set_config(..., false)), então vale para todas as consultas
# da conexão, dentro ou fora de transação (o DK3 abre transação só quando precisa; um SET LOCAL
# sumiria no fim de cada transação). Ao voltar para o pool a marca é APAGADA (reset do pool) e, ao
# sair do pool, é gravada de novo: nunca vaza de um dono para o outro (teste dedicado).
# A tranca só vale para quem conecta com o usuário do app (BANCO_URL com o leo_app). O dono das
# tabelas (o das migrações) passa por cima de tudo, de propósito.
import contextvars as _contextvars
from contextlib import contextmanager as _contextmanager
from dataclasses import dataclass as _dataclass

SISTEMA = "sistema"
LOJA = "loja"


@_dataclass
class Marca:
    modo: str | None = None          # None (sem marca), "loja" ou "sistema"
    loja: int | None = None
    quem: str = ""

    def valores(self) -> tuple[str, str]:
        if self.modo == SISTEMA:
            return SISTEMA, ""
        if self.modo == LOJA and self.loja is not None:
            return LOJA, str(int(self.loja))
        return "", ""


_marca_do_pedido: _contextvars.ContextVar = _contextvars.ContextVar("leo_marca", default=None)
_marca_do_processo = Marca()


def declarar_sistema(quem: str) -> None:
    """O PROCESSO inteiro (webhook, relógio, operador, scripts...) usa o modo sistema."""
    global _marca_do_processo
    if not str(quem or "").strip():
        raise ValueError("Diga quem está declarando o modo sistema.")
    _marca_do_processo = Marca(SISTEMA, None, str(quem))


def esquecer_declaracao() -> None:
    """Volta o processo para sem marca (testes)."""
    global _marca_do_processo
    _marca_do_processo = Marca()


def marca_atual() -> Marca:
    return _marca_do_pedido.get() or _marca_do_processo


@_contextmanager
def pedido_do_painel():
    """Um pedido da API do painel: começa SEM marca, mesmo que o processo seja 'sistema'."""
    token = _marca_do_pedido.set(Marca(None, None, "painel"))
    try:
        yield
    finally:
        _marca_do_pedido.reset(token)


def marcar_loja_do_pedido(loja_id) -> None:
    """A loja da SESSÃO vale para o resto do pedido (a mesma marca chega às linhas do threadpool)."""
    marca = _marca_do_pedido.get()
    if marca is None:
        raise RuntimeError("marcar_loja_do_pedido fora de um pedido do painel.")
    marca.modo, marca.loja = LOJA, int(loja_id)


def marcar_sistema_do_pedido(quem: str) -> None:
    """M9 (OP1): na API do OPERADOR, depois da sessão conferida, o resto do pedido vê todas as lojas
    (o mesmo modo sistema do Streamlit do operador). Antes disso o pedido não vê nada."""
    marca = _marca_do_pedido.get()
    if marca is None:
        raise RuntimeError("marcar_sistema_do_pedido fora de um pedido do painel.")
    if not str(quem or "").strip():
        raise ValueError("Diga quem está declarando o modo sistema.")
    marca.modo, marca.loja, marca.quem = SISTEMA, None, str(quem)


@_contextmanager
def como_loja(loja_id):
    """Só esta loja, enquanto durar o bloco (testes e conferências)."""
    token = _marca_do_pedido.set(Marca(LOJA, int(loja_id), "bloco"))
    try:
        yield
    finally:
        _marca_do_pedido.reset(token)


@_contextmanager
def como_sistema(quem: str):
    """Modo sistema enquanto durar o bloco. Na API do painel, só onde ainda não há loja (achar a
    sessão pelo token, a pessoa pelo e-mail no login e no link de senha). Depois volta ao que era."""
    marca = _marca_do_pedido.get()
    if marca is None:
        token = _marca_do_pedido.set(Marca(SISTEMA, None, quem))
        try:
            yield
        finally:
            _marca_do_pedido.reset(token)
        return
    antes = (marca.modo, marca.loja, marca.quem)
    marca.modo, marca.loja, marca.quem = SISTEMA, None, quem
    try:
        yield
    finally:
        marca.modo, marca.loja, marca.quem = antes


_SQL_MARCAR = "SELECT set_config('leo.modo', %s, false), set_config('leo.loja', %s, false)"


def _gravar_marca(bruta: psycopg.Connection, modo: str, loja: str) -> None:
    """Grava a marca na sessão do PostgreSQL, fora de transação (vale até ser trocada). Se a
    conexão já está com esta marca (ex.: sem marca, logo depois do reset do pool), não manda nada."""
    if getattr(bruta, "_leo_marca", ("", "")) == (modo, loja):
        return
    estava = bruta.autocommit
    if not estava:
        bruta.autocommit = True
    try:
        bruta.execute(_SQL_MARCAR, (modo, loja))
    finally:
        if not estava:
            bruta.autocommit = False
    bruta._leo_marca = (modo, loja)


def _apagar_marca(bruta: psycopg.Connection) -> None:
    """Reset do pool: a conexão devolvida volta SEM marca."""
    _gravar_marca(bruta, "", "")


def marca_da_conexao(conexao) -> tuple[str, str]:
    """(modo, loja) gravados na conexão agora (testes)."""
    bruta = getattr(conexao, "_bruta", conexao)
    linha = bruta.execute("SELECT current_setting('leo.modo', true), current_setting('leo.loja', true)").fetchone()
    return (linha[0] or "", linha[1] or "")


# ---------------------------------------------------------------- SE3: o usuário do app

USUARIO_DO_APP_PADRAO = "leo_app"
_NOME_DE_USUARIO = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def preparar_usuario_do_app(bruta: psycopg.Connection, usuario: str, senha: str | None) -> None:
    """Cria (ou atualiza) o usuário do APP: entra no banco, lê e grava as tabelas, mas NÃO é dono
    delas e NÃO passa por cima da tranca (NOBYPASSRLS). Roda com o dono (migrar)."""
    from psycopg import sql
    if not _NOME_DE_USUARIO.match(usuario or ""):
        raise ValueError("Nome do usuário do app inválido (use letras minúsculas, números e _).")
    nome = sql.Identifier(usuario)
    existe = bruta.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (usuario,)).fetchone()
    if not existe:
        if not senha:
            return
        bruta.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS "
                              "PASSWORD {}").format(nome, sql.Literal(senha)))
    else:
        bruta.execute(sql.SQL("ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS").format(nome))
        if senha:
            bruta.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(nome, sql.Literal(senha)))
    banco = sql.Identifier(bruta.info.dbname)
    for comando in (
            "GRANT CONNECT ON DATABASE {banco} TO {u}",
            "GRANT USAGE ON SCHEMA public TO {u}",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {u}",
            "GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {u}",
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {u}",
            "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {u}"):
        bruta.execute(sql.SQL(comando).format(banco=banco, u=nome))


def _preparar_usuario_do_app_pelo_ambiente(bruta: psycopg.Connection) -> None:
    """No migrar: BANCO_APP_USUARIO (padrão leo_app) e BANCO_APP_SENHA do .env. Sem senha e sem o
    usuário criado, não faz nada (o jeito de antes: o app usa o dono)."""
    usuario = os.getenv("BANCO_APP_USUARIO") or USUARIO_DO_APP_PADRAO
    preparar_usuario_do_app(bruta, usuario, os.getenv("BANCO_APP_SENHA") or None)


def url_do_usuario(url: str, usuario: str, senha: str) -> str:
    """O mesmo banco, com outro usuário e senha."""
    from urllib.parse import quote
    partes = urlsplit(url)
    host = partes.hostname or "127.0.0.1"
    netloc = f"{quote(usuario)}:{quote(senha)}@{host}" + (f":{partes.port}" if partes.port else "")
    return urlunsplit(partes._replace(netloc=netloc))


def tranca_ligada(conexao=None) -> bool:
    """SE3: este app passa pela tranca (o usuário NÃO é dono nem superusuário)."""
    propria = conexao is None
    conexao = conexao or conectar()
    try:
        linha = conexao.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()
        return not (linha[0] or linha[1])
    finally:
        if propria:
            conexao.close()
