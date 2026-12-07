"""
Maratona 8, OC2: backup automático, captura de erros e monitor de fora. OFFLINE (a nuvem e o serviço de
erros são servidores falsos), relógio fixo, duas lojas.

1. Backup diário: banco + fotos do depósito local, cifrados, no destino (pasta ou nuvem S3/R2 falsa);
   guarda N cópias de cada tipo e apaga as velhas; roda no horário (03:00 no fuso do sistema); falhou ->
   tenta de novo a cada hora (até 3); conferência de restauração aos domingos; o vigia avisa backup que
   falhou ou não rodou. Um teste DE VERDADE faz o pg_dump do banco de teste e confere a restauração.
2. Erros: desligado sem LEO_ERROS_DSN; ligado, o evento leva só tipo, peça e rastro (arquivo, função,
   linha): NUNCA texto de cliente, telefone, token ou senha; erro repetido agrupado.
3. /saude pública: responde só "ok" ou "falha" (sem dados) e o porteiro a publica.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fakeredis
import httpx
import pytest

import banco
from app import backup, backup_diario as bd, erros

RAIZ = Path(__file__).resolve().parents[1]
RECIFE = timezone(timedelta(hours=-3))


def R(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=RECIFE).astimezone(timezone.utc)


@pytest.fixture
def chave(monkeypatch):
    monkeypatch.setenv("LEO_CHAVE_BACKUP", backup.nova_chave())
    for var in ("LEO_BACKUP_HORA", "LEO_BACKUP_COPIAS", "LEO_BACKUP_CONFERIR_DIA"):
        monkeypatch.delenv(var, raising=False)


def _fotos(pasta: Path) -> Path:
    (pasta / "1").mkdir(parents=True)
    (pasta / "2").mkdir(parents=True)
    (pasta / "1" / "onix.jpg").write_bytes(b"FOTO-LOJA-1")
    (pasta / "2" / "civic.jpg").write_bytes(b"FOTO-LOJA-2")
    return pasta


# ================================================================== 1. backup
def test_backup_do_dia_guarda_banco_e_fotos_cifrados_e_volta_igual(chave, tmp_path):
    alvo = bd.DestinoPasta(tmp_path / "backups")
    fotos = _fotos(tmp_path / "fotos")
    r = bd.fazer_backup_do_dia(R(6, 3), url="postgresql://x@h/leo", alvo=alvo,
                               despejar=lambda url: b"PGDMP-banco-de-mentira", pasta_fotos=fotos)
    assert r.ok, r.detalhe
    nomes = alvo.listar()
    assert len(nomes) == 2 and nomes[0].startswith("banco_") and nomes[1].startswith("fotos_")
    for nome in nomes:                                   # cifrado: nada legível no disco
        bruto = alvo.ler(nome)
        assert b"PGDMP" not in bruto and b"FOTO-LOJA" not in bruto
    assert backup.decifrar(alvo.ler(nomes[0])) == b"PGDMP-banco-de-mentira"
    volta = tmp_path / "restauradas"
    assert bd.restaurar_fotos(alvo.ler(nomes[1]), volta) == 2
    assert (volta / "1" / "onix.jpg").read_bytes() == b"FOTO-LOJA-1"
    assert (volta / "2" / "civic.jpg").read_bytes() == b"FOTO-LOJA-2"


def test_fotos_na_nuvem_nao_entram_no_pacote(chave, tmp_path, monkeypatch):
    monkeypatch.setenv("FOTOS_DEPOSITO", "nuvem")
    assert bd.pasta_das_fotos() is None
    alvo = bd.DestinoPasta(tmp_path / "b")
    r = bd.fazer_backup_do_dia(R(6, 3), url="postgresql://x@h/leo", alvo=alvo, despejar=lambda u: b"x")
    assert r.ok and r.fotos == "" and len(alvo.listar()) == 1


def test_guarda_14_copias_de_cada_tipo_e_apaga_as_mais_velhas(chave, tmp_path):
    alvo = bd.DestinoPasta(tmp_path / "backups")
    for dia in range(1, 17):
        for prefixo, sufixo in ((bd.PREFIXO_BANCO, backup.SUFIXO), (bd.PREFIXO_FOTOS, bd.SUFIXO_FOTOS)):
            alvo.guardar(f"{prefixo}2026-11-{dia:02d}_030000{sufixo}", b"x")
    assert bd.limpar_antigos(alvo, 14) == 4
    nomes = alvo.listar()
    assert len([n for n in nomes if n.startswith("banco_")]) == 14
    assert "banco_2026-11-01_030000" + backup.SUFIXO not in nomes        # as mais velhas saíram
    assert "banco_2026-11-16_030000" + backup.SUFIXO in nomes


def test_sem_chave_o_backup_falha_e_avisa(tmp_path, monkeypatch):
    monkeypatch.delenv("LEO_CHAVE_BACKUP", raising=False)
    r = bd.fazer_backup_do_dia(R(6, 3), url="postgresql://x@h/leo", alvo=bd.DestinoPasta(tmp_path),
                               despejar=lambda u: b"x")
    assert not r.ok and "LEO_CHAVE_BACKUP" in r.detalhe


class NuvemFalsa:
    """Servidor S3 falso: PUT, GET, DELETE e a lista (ListObjectsV2). Confere a assinatura v4."""

    def __init__(self):
        self.objetos: dict[str, bytes] = {}
        self.pedidos = []

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        assert pedido.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=ID/")
        self.pedidos.append((pedido.method, pedido.url.path, str(pedido.url.query, "utf-8")))
        caminho = pedido.url.path.split("/", 2)[2] if pedido.url.path.count("/") >= 2 else ""
        if pedido.method == "PUT":
            self.objetos[caminho] = pedido.content
            return httpx.Response(200)
        if pedido.method == "GET" and not caminho:
            prefixo = pedido.url.params.get("prefix", "")
            itens = "".join(f"<Contents><Key>{k}</Key></Contents>" for k in sorted(self.objetos)
                            if k.startswith(prefixo))
            return httpx.Response(200, text=f"<ListBucketResult>{itens}<IsTruncated>false</IsTruncated>"
                                            "</ListBucketResult>")
        if pedido.method == "GET":
            return httpx.Response(200, content=self.objetos[caminho]) if caminho in self.objetos \
                else httpx.Response(404)
        if pedido.method == "DELETE":
            self.objetos.pop(caminho, None)
            return httpx.Response(204)
        return httpx.Response(400)


def _nuvem(servidor):
    from app.deposito import DepositoNuvem
    return DepositoNuvem("https://conta.r2.exemplo", "leo-backups", "ID", "SEGREDO", "",
                         transporte=httpx.MockTransport(servidor))


def test_backup_na_nuvem_falsa_guarda_lista_e_apaga(chave, tmp_path, monkeypatch):
    servidor = NuvemFalsa()
    alvo = bd.DestinoNuvem(_nuvem(servidor), "backups")
    monkeypatch.setenv("LEO_BACKUP_COPIAS", "2")
    for dia in (4, 5, 6):
        r = bd.fazer_backup_do_dia(R(dia, 3), url="postgresql://x@h/leo", alvo=alvo,
                                   despejar=lambda u: b"PGDMP", pasta_fotos=_fotos(tmp_path / f"f{dia}"))
        assert r.ok, r.detalhe
    nomes = alvo.listar()
    assert len(nomes) == 4 and all(n.startswith(("banco_2026-12-05", "banco_2026-12-06", "fotos_2026-12-05",
                                                 "fotos_2026-12-06")) for n in nomes)
    assert all(k.startswith("backups/") for k in servidor.objetos)
    assert backup.decifrar(alvo.ler(nomes[0])) == b"PGDMP"


def test_nuvem_sem_as_variaveis_fica_desligada(chave, monkeypatch):
    monkeypatch.setenv("LEO_BACKUP_DESTINO", "nuvem")
    for var in bd.VARIAVEIS_NUVEM:
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(backup.ErroBackup, match="desligado"):
        bd.destino()


def test_script_antigo_com_destino_r2_usa_a_mesma_nuvem(chave, monkeypatch):
    monkeypatch.setenv("LEO_BACKUP_DESTINO", "r2")
    for var in bd.VARIAVEIS_NUVEM:
        monkeypatch.delenv(var, raising=False)
    with pytest.raises(backup.ErroBackup, match="faltam variáveis"):
        backup.guardar("banco_x" + backup.SUFIXO, b"x")


class Fazer:
    def __init__(self, *resultados):
        self.resultados, self.chamadas = list(resultados), []

    def __call__(self, agora):
        self.chamadas.append(agora)
        return self.resultados.pop(0) if self.resultados else bd.Resultado(ok=True, banco="pasta/banco_x")


def test_roda_as_3h_uma_vez_por_dia(chave):
    cliente = fakeredis.FakeRedis(decode_responses=True)
    fazer = Fazer()
    assert bd.rodar_se_for_a_hora(cliente, R(3, 2, 59), fazer=fazer, conferir=lambda n: (True, "")) is None
    assert bd.rodar_se_for_a_hora(cliente, R(3, 3, 0), fazer=fazer, conferir=lambda n: (True, ""))["ok"]
    assert bd.rodar_se_for_a_hora(cliente, R(3, 3, 1), fazer=fazer, conferir=lambda n: (True, "")) is None
    assert bd.rodar_se_for_a_hora(cliente, R(3, 23, 0), fazer=fazer, conferir=lambda n: (True, "")) is None
    assert bd.rodar_se_for_a_hora(cliente, R(4, 3, 0), fazer=fazer, conferir=lambda n: (True, ""))["ok"]
    assert len(fazer.chamadas) == 2


def test_horario_configuravel(chave, monkeypatch):
    monkeypatch.setenv("LEO_BACKUP_HORA", "01:30")
    cliente = fakeredis.FakeRedis(decode_responses=True)
    assert bd.rodar_se_for_a_hora(cliente, R(3, 1, 29), fazer=Fazer()) is None
    assert bd.rodar_se_for_a_hora(cliente, R(3, 1, 30), fazer=Fazer(), conferir=lambda n: (True, ""))["ok"]


def test_falhou_tenta_de_novo_de_hora_em_hora_ate_3_vezes(chave):
    cliente = fakeredis.FakeRedis(decode_responses=True)
    falha = bd.Resultado(ok=False, detalhe="pg_dump falhou")
    fazer = Fazer(falha, falha, falha, falha)
    assert bd.rodar_se_for_a_hora(cliente, R(3, 3, 0), fazer=fazer)["ok"] is False
    assert bd.rodar_se_for_a_hora(cliente, R(3, 3, 30), fazer=fazer) is None       # espera 1 h
    assert bd.rodar_se_for_a_hora(cliente, R(3, 4, 0), fazer=fazer)["tentativas"] == 2
    assert bd.rodar_se_for_a_hora(cliente, R(3, 5, 0), fazer=fazer)["tentativas"] == 3
    assert bd.rodar_se_for_a_hora(cliente, R(3, 6, 0), fazer=fazer) is None          # desiste no dia
    assert len(fazer.chamadas) == 3


def test_conferencia_de_restauracao_so_no_domingo(chave):
    cliente = fakeredis.FakeRedis(decode_responses=True)
    conferidos = []

    def conferir(nome):
        conferidos.append(nome)
        return True, ""
    bd.rodar_se_for_a_hora(cliente, R(5, 3), fazer=Fazer(), conferir=conferir)       # sábado 05/12
    assert conferidos == []
    estado = bd.rodar_se_for_a_hora(cliente, R(6, 3), fazer=Fazer(), conferir=conferir)   # domingo 06/12
    assert conferidos == ["banco_x"] and estado["conferencia_ok"] is True


def test_vigia_avisa_backup_que_falhou_ou_nao_rodou(chave):
    agora = R(6, 10)
    assert bd.problemas({"dia": "2026-12-06", "ok": True, "ultimo_ok_em": R(6, 3).isoformat()}, agora) == {}
    falhou = bd.problemas({"dia": "2026-12-06", "ok": False, "tentativas": 3, "detalhe": "pg_dump falhou",
                           "ultimo_ok_em": R(5, 3).isoformat()}, agora)
    assert "falhou" in falhou["backup"] and "pg_dump falhou" in falhou["backup"]
    velho = bd.problemas({"dia": "2026-12-04", "ok": True, "ultimo_ok_em": R(4, 3).isoformat()}, agora)
    assert "não rodou" in velho["backup"]
    assert bd.problemas({}, agora) == {}                            # a peça de backup nunca ligou aqui
    nunca = bd.problemas({"ligado_em": R(5, 20).isoformat()}, agora)
    assert "nenhuma vez" in nunca["backup"]
    assert bd.problemas({"ligado_em": R(5, 20).isoformat()}, R(6, 3, 10)) == {}   # antes das 03:30: cedo
    conf = bd.problemas({"dia": "2026-12-06", "ok": True, "ultimo_ok_em": R(6, 3).isoformat(),
                         "conferencia_ok": False, "conferencia_detalhe": "tabelas vazias"}, agora)
    assert "conferência" in conf["backup_conferencia"]


def test_vigia_le_o_estado_do_backup_no_redis(chave):
    from app import vigia
    cliente = fakeredis.FakeRedis(decode_responses=True)
    cliente.set(bd.CHAVE_SAUDE, json.dumps({"dia": "2026-12-06", "ok": False, "tentativas": 1,
                                            "detalhe": "disco cheio"}))
    problemas = vigia.conferir(R(6, 10), cliente_redis=cliente, banco_ok=lambda: True, pecas={})
    assert "disco cheio" in problemas["backup"]


def test_backup_de_verdade_e_conferencia_automatica_da_restauracao(chave, tmp_path, monkeypatch):
    """pg_dump do banco de teste -> pasta -> restaura num banco temporário -> contagens batem -> apaga."""
    from app.lojas import criar_loja
    c = banco.conectar()
    for loja in (1, criar_loja("Loja B OC2")):
        c.execute("INSERT INTO mensagens (lead_id, loja_id, canal, direcao, conteudo) VALUES "
                  "('5581900000001', ?, 'whatsapp', 'cliente', 'oi')", (loja,))
    c.commit()
    c.close()
    banco.fechar_pools()
    url = banco.url_do_dono()
    alvo = bd.DestinoPasta(tmp_path / "backups")
    r = bd.fazer_backup_do_dia(R(6, 3), url=url, alvo=alvo, pasta_fotos=_fotos(tmp_path / "fotos"))
    assert r.ok, r.detalhe
    certo, detalhe = bd.conferir_restauracao(Path(r.banco).name, url=url, alvo=alvo)
    assert certo, detalhe
    temporario = banco.trocar_nome_do_banco(url, banco.nome_do_banco(url) + "_conferencia_auto")
    assert not banco.banco_existe(temporario)                       # o temporário foi apagado


def test_servico_de_backup_no_docker_compose():
    texto = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    bloco = texto.split("\n  backup:\n", 1)[1].split("\n\n", 1)[0]
    assert "app.backup_diario" in bloco and "BANCO_URL_DONO" in bloco
    assert "leo_fotos:/app/fotos_deposito:ro" in bloco             # só lê as fotos
    dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert "postgresql-client-17" in dockerfile


# ================================================================== 2. erros
DSN = "https://chavepublica@erros.exemplo/42"
SEGREDOS = ("5581988887777", "EAAG-token-secreto-123", "quero o onix do meu cunhado", "senha-forte-1")


def _quebra_com_dados_de_cliente():
    telefone, token, texto = SEGREDOS[0], SEGREDOS[1], SEGREDOS[2]       # variáveis locais: não podem sair
    senha = SEGREDOS[3]
    raise ValueError(f"falhou para {telefone} com {token}: {texto} ({senha})")


class ServicoDeErrosFalso:
    def __init__(self):
        self.recebidos = []

    def __call__(self, pedido: httpx.Request) -> httpx.Response:
        self.recebidos.append(pedido)
        return httpx.Response(200)


@pytest.fixture
def erros_ligado(monkeypatch):
    monkeypatch.setenv("LEO_ERROS_DSN", DSN)
    erros._estado["ultimos"].clear()
    servico = ServicoDeErrosFalso()
    return servico


def test_sem_dsn_nada_e_mandado(monkeypatch):
    monkeypatch.delenv("LEO_ERROS_DSN", raising=False)
    try:
        _quebra_com_dados_de_cliente()
    except ValueError as e:
        assert erros.capturar(e) is None
    assert erros.instalar("teste") is False


def test_evento_sem_texto_de_cliente_telefone_token_ou_senha(erros_ligado):
    try:
        _quebra_com_dados_de_cliente()
    except ValueError as e:
        evento = erros.capturar(e, onde="teste", transporte=httpx.MockTransport(erros_ligado),
                                em_segundo_plano=False)
    assert evento is not None and len(erros_ligado.recebidos) == 1
    pedido = erros_ligado.recebidos[0]
    corpo = pedido.content.decode("utf-8")
    for segredo in SEGREDOS:
        assert segredo not in corpo and segredo not in json.dumps(evento)
    assert "ValueError" in corpo and "_quebra_com_dados_de_cliente" in corpo
    assert "test_oc2_backup_erros_monitor.py" in corpo
    assert str(pedido.url) == "https://erros.exemplo/api/42/envelope/"
    assert "sentry_key=chavepublica" in pedido.headers["x-sentry-auth"]
    valor = evento["exception"]["values"][0]
    assert valor["value"] == "" and all(set(p) == {"filename", "function", "lineno", "in_app"}
                                        for p in valor["stacktrace"]["frames"])


def test_erro_repetido_e_agrupado(erros_ligado):
    eventos = []
    for _ in range(3):
        try:
            _quebra_com_dados_de_cliente()
        except ValueError as e:
            eventos.append(erros.capturar(e, transporte=httpx.MockTransport(erros_ligado), em_segundo_plano=False))
    assert eventos[0] is not None and eventos[1] is None and eventos[2] is None     # 1 por minuto
    assert len(erros_ligado.recebidos) == 1
    assert eventos[0]["fingerprint"] == ["ValueError",
                                         "tests/test_oc2_backup_erros_monitor.py:_quebra_com_dados_de_cliente"]


def test_servico_de_erros_fora_do_ar_nao_derruba(erros_ligado):
    def fora(_pedido):
        raise httpx.ConnectError("fora")
    try:
        _quebra_com_dados_de_cliente()
    except ValueError as e:
        assert erros.capturar(e, transporte=httpx.MockTransport(fora), em_segundo_plano=False) is not None


def test_log_exception_vira_evento(erros_ligado, monkeypatch):
    import logging
    mandados = []
    monkeypatch.setattr(erros, "enviar", lambda evento, transporte=None: mandados.append(evento) or True)
    gancho = erros._GanchoDoRegistro()
    log = logging.getLogger("leo.teste_oc2")
    log.addHandler(gancho)
    try:
        try:
            _quebra_com_dados_de_cliente()
        except ValueError:
            log.exception("deu ruim para %s", SEGREDOS[0])
    finally:
        log.removeHandler(gancho)
    import time
    for _ in range(50):
        if mandados:
            break
        time.sleep(0.02)
    assert mandados and SEGREDOS[0] not in json.dumps(mandados[0])


def test_toda_peca_liga_a_captura_de_erros():
    for arquivo, peca in (("app/api/webhook.py", "webhook"), ("app/api_painel/main.py", "api-painel"),
                          ("app/jobs/runner.py", "relogio"), ("app/vigia.py", "vigia"),
                          ("app/servico_bots.py", "telegram"), ("app/backup_diario.py", "backup"),
                          ("operador.py", "operador")):
        texto = (RAIZ / arquivo).read_text(encoding="utf-8")
        assert f'erros.instalar("{peca}")' in texto, arquivo


# ================================================================== 3. /saude pública
def test_saude_publica_responde_so_ok_ou_falha(monkeypatch):
    from fastapi.testclient import TestClient
    from app import saude_publica
    from app.api import webhook
    cliente = TestClient(webhook.app)
    monkeypatch.setattr(saude_publica, "tudo_certo", lambda: True)
    r = cliente.get("/saude")
    assert r.status_code == 200 and r.text == "ok"
    monkeypatch.setattr(saude_publica, "tudo_certo", lambda: False)
    r = cliente.get("/saude")
    assert r.status_code == 503 and r.text == "falha"
    assert r.headers["content-type"].startswith("text/plain")


def test_saude_publica_confere_banco_redis_e_relogio(monkeypatch):
    from app import saude_publica
    from app.jobs import batimento
    redis = fakeredis.FakeRedis(decode_responses=True)
    batimento.marcar_giro(redis)
    assert saude_publica.tudo_certo(cliente_redis=redis, banco_ok=lambda: True) is True
    assert saude_publica.tudo_certo(cliente_redis=redis, banco_ok=lambda: False) is False
    batimento.marcar_parado(redis)
    assert saude_publica.tudo_certo(cliente_redis=redis, banco_ok=lambda: True) is False


def test_porteiro_publica_a_saude_no_webhook():
    caddy = (RAIZ / "docker" / "Caddyfile").read_text(encoding="utf-8")
    assert re.search(r"handle /saude \{\s*reverse_proxy webhook:8000", caddy)


def test_como_cadastrar_o_monitor_esta_documentado():
    texto = (RAIZ / "docs" / "hospedagem_pendencias.md").read_text(encoding="utf-8")
    assert "/saude" in texto and "UptimeRobot" in texto and "LEO_ERROS_DSN" in texto


def test_balde_do_backup_so_aceita_nome_de_backup_e_o_de_fotos_continua_so_foto():
    """O balde do backup aceita "<prefixo>/banco_..." e "<prefixo>/fotos_..."; nada de ".." nem outro nome.
    O depósito de FOTOS continua aceitando só a chave de foto da loja."""
    from app.deposito import FotoNaoEncontrada
    servidor = NuvemFalsa()
    alvo = bd.DestinoNuvem(_nuvem(servidor), "backups")
    alvo.guardar("banco_2026-12-06_0300.leo", b"x")
    assert alvo.listar() == ["banco_2026-12-06_0300.leo"]
    for ruim in ("../loja-1/abc.jpg", "senhas.txt", "banco_../../x"):
        with pytest.raises(FotoNaoEncontrada):
            alvo.ler(ruim)
    fotos = _nuvem(NuvemFalsa())                          # sem DestinoNuvem: regra de foto
    with pytest.raises(FotoNaoEncontrada):
        fotos.guardar("backups/banco_2026-12-06.leo", b"x")
