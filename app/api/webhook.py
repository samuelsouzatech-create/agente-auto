"""
Servidor web (FastAPI) do webhook do WhatsApp - só a "porta".

POST /webhook: valida assinatura -> lê TODAS as mensagens do pacote ->
descobre a loja -> deduplica -> agenda o processamento e responde 200.
O atendimento em si é o executar_turno() (app/core/turno.py).

Revisão da Etapa 1: toda função daqui exige a loja (nada de "loja 1 por
reserva") e todo envio sai pelo número da loja (app/credenciais.py).

P7c: áudio de quem não é número de teste, numa loja em teste, nem é
transcrito (a transcrição custa). A porta grava o evento no Registro.
"""
import hashlib
import hmac
import json

from fastapi import FastAPI, Request, Response, Query, BackgroundTasks

from app.config import WHATSAPP_VERIFY_TOKEN, WHATSAPP_APP_SECRET
from app.core.agent import agente_grafo
from app.core.turno import (
    executar_turno, aguardar_vez, porta_fechada, turno_midia_nao_suportada, turno_audio_falhou,
    executar_turno_imagem, aguardar_vez_na_fila,
)
from app import fila
from app.api.enviar_whatsapp import enviar_resposta_humanizada, enviar_foto_whatsapp
from app import fotos
from app.envio_fotos import enviar_fotos_e_texto
from app.api.receber_audio import transcrever_audio, pegar_uso_da_transcricao
from app.console import id_no_console, texto_no_console   # N1
from app.limites_midia import MidiaGrandeDemais   # N2
from app.core.turno import turno_midia_grande   # N2
from app.api.receber_imagem import baixar_imagem_whatsapp
from app.redis_lock import adquirir_lock_esperando
from app.custos import registrar_uso
from app.channels.whatsapp import CanalWhatsApp
from app.redis_lock import liberar_lock
from app.redis_atraso import calcular_atraso
from app.dedup import ja_processada
from app.canais import resolver_loja
from app.chaves import exigir_loja
from app.logs import registrar_canal_desconhecido
from app.log import logger as _logger   # N3: registro técnico (logs/leo.log)
from app.recebidas import anotar as anotar_recebida, avisar_ao_ligar as avisar_sem_resposta   # N3
_log = _logger("webhook")

CANAL = "whatsapp"
# SE5 (item 10): sem /docs, /redoc e /openapi.json. O porteiro já não repassa esses caminhos; agora nem a rede
# interna do Docker vê o mapa das rotas.
app = FastAPI(title="Agente Léo - Webhook WhatsApp", docs_url=None, redoc_url=None, openapi_url=None)

# SE3 (Maratona Segurança): o webhook atende TODAS as lojas (descobre a loja pelo canal de cada
# mensagem), então o processo dele usa o modo sistema da tranca por loja do banco.
import banco as _banco  # noqa: E402
_banco.declarar_sistema("webhook (app/api/webhook.py)")
from app import erros as _erros  # noqa: E402
_erros.instalar("webhook")       # OC2: erros vão ao serviço de erros (desligado sem LEO_ERROS_DSN)
from app.api_painel import logs as _logs_de_acesso  # noqa: E402
_logs_de_acesso.instalar()       # Correções 1 (B11): o log de acesso não mostra o hub.verify_token
canal_whatsapp = CanalWhatsApp()   # só lê o webhook; quem envia diz a loja a cada chamada

# Última mensagem recebida de cada cliente (para marcar como lida antes de responder).
_ultima_recebida: dict[tuple[int, str], str] = {}
_LIMITE_ULTIMAS = 5000


def _lembrar_ultima(loja_id: int, lead_id: str, id_mensagem: str) -> None:
    if len(_ultima_recebida) > _LIMITE_ULTIMAS:
        _ultima_recebida.clear()
    _ultima_recebida[(loja_id, lead_id)] = id_mensagem


async def sinalizar_leitura(loja_id: int, lead_id: str) -> None:
    """Checks azuis + 'digitando...' na última mensagem do cliente (pelo número da loja)."""
    id_mensagem = _ultima_recebida.pop((loja_id, lead_id), None)
    if id_mensagem:
        await canal_whatsapp.marcar_lida(id_mensagem, digitando=True, loja_id=loja_id)


def avisar_configuracao() -> list[str]:
    """N1: o que falta configurar para o webhook do WhatsApp aceitar algo (avisa ao ligar)."""
    faltando = [nome for nome, valor in (("WHATSAPP_VERIFY_TOKEN", WHATSAPP_VERIFY_TOKEN),
                                         ("WHATSAPP_APP_SECRET", WHATSAPP_APP_SECRET)) if not valor]
    for nome in faltando:
        _log.error(f"[WhatsApp] AVISO: {nome} não está no .env. O webhook vai recusar (falha fechada).")
    return faltando


avisar_configuracao()      # ao ligar o servidor (o módulo é carregado uma vez)
try:
    avisar_sem_resposta()  # N3: mensagens das últimas 24 h sem resposta (só lista; não responde)
except Exception:
    _log.exception("[WhatsApp] Não consegui listar as mensagens sem resposta ao ligar.")


@app.on_event("startup")
async def _ligar_a_retomada():
    """OC3: ao ligar, retoma o que ficou na fila; depois confere a cada minuto (entrada travada)."""
    import asyncio

    async def laco():
        while True:
            try:
                await retomar_pendentes()
            except Exception:
                _log.exception("[Fila] Erro na retomada.")
            await asyncio.sleep(60)

    app.state.retomada = asyncio.create_task(laco())


@app.get("/")
def raiz():
    return {"status": "ok", "mensagem": "Servidor do Léo está no ar 🚗"}


@app.get("/saude")
def saude_publica():
    """OC2: para o monitor de fora (UptimeRobot). Só "ok" (200) ou "falha" (503), sem nenhum dado."""
    from app import saude_publica as _saude
    certo = _saude.tudo_certo()
    return Response(content="ok" if certo else "falha", status_code=200 if certo else 503,
                    media_type="text/plain")


@app.get("/webhook")
def verificar_webhook(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
):
    # N1: sem token configurado, nunca aceita (falha fechada); comparação em tempo constante.
    if (hub_mode == "subscribe" and WHATSAPP_VERIFY_TOKEN
            and hmac.compare_digest(hub_verify_token, WHATSAPP_VERIFY_TOKEN)):
        return Response(content=hub_challenge, media_type="text/plain")
    return Response(content="Token de verificação inválido", status_code=403)


def assinatura_valida(corpo: bytes, cabecalho: str, segredo: str) -> bool:
    """HMAC-SHA256 do corpo cru com o App Secret. Falha FECHADA sem segredo."""
    if not segredo:
        return False
    if not cabecalho or not cabecalho.startswith("sha256="):
        return False
    enviado = cabecalho.split("=", 1)[1]
    esperado = hmac.new(segredo.encode("utf-8"), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(enviado, esperado)


# --- Compatibilidade com código antigo (lê só a 1ª mensagem) ---
def extrair_mensagem(dados: dict):
    entradas = canal_whatsapp.ler_webhook(dados)
    if not entradas:
        return None, None, None, None
    e = entradas[0]
    return e.id_externo, e.lead_id, (e.texto or None), (e.id_midia or None)


def extrair_id_canal(dados: dict):
    entradas = canal_whatsapp.ler_webhook(dados)
    return entradas[0].id_canal if entradas else None


async def processar_mensagem(numero: str, texto: str, id_audio: str = None,
                             loja_id: int | None = None):
    """Segundo plano: (áudio) -> debounce + lock -> executar_turno -> envio.
    OC3: a chave da fila durável (app/fila.py) vem do contexto (fila.trabalhar). Cada etapa é anotada;
    a entrada só sai quando o trabalho terminou. Se o processo morrer no meio, a retomada termina."""
    loja_id = exigir_loja(loja_id)
    chave_fila = fila.CHAVE_ATUAL.get()
    if id_audio:
        # P7c: loja em teste e não é número de teste: nem transcreve (custo).
        if porta_fechada(loja_id, CANAL, numero):
            return
        from app.limites_ia import ia_bloqueada
        if ia_bloqueada(loja_id, numero):          # SE6: limite ou teto de IA: nem transcreve (custo)
            texto, id_audio = "[áudio]", None
    if id_audio:
        _log.info(f"[WhatsApp][loja {loja_id}] Cliente {id_no_console(numero, CANAL)} mandou um áudio. Transcrevendo...")
        try:
            texto = await transcrever_audio(id_audio, loja_id=loja_id)
        except MidiaGrandeDemais:                                         # N2
            aviso = turno_midia_grande(loja_id, CANAL, numero, "audio")
            if aviso.texto:
                await enviar_resposta_humanizada(numero, aviso.texto, loja_id=loja_id)
            return
        uso_audio = pegar_uso_da_transcricao(id_audio)
        if uso_audio is not None and not uso_audio.vazio:
            registrar_uso(loja_id, numero, CANAL, uso_audio,
                          tipo="transcricao", ferramentas=["transcricao_audio"])
        if not texto:
            aviso = turno_audio_falhou(loja_id, CANAL, numero)
            if aviso.texto:
                await enviar_resposta_humanizada(numero, aviso.texto, loja_id=loja_id)
            return
        _log.info(f"[WhatsApp][loja {loja_id}] Áudio transcrito: {texto_no_console(texto, CANAL)}")

    texto_juntado, token, chaves = await aguardar_vez_na_fila(loja_id, numero, texto, chave_fila)
    if texto_juntado is None:
        # A execução dona da rajada confirma esta mensagem (ou, sem trava, ela fica para a retomada).
        return fila.PASSOU_ADIANTE

    try:
        await fila.marcar(chaves, "no_turno", texto_juntado=texto_juntado,
                          ultimo_id=str(_ultimo_id_da_conversa(loja_id, numero)))
        atraso = await calcular_atraso(numero, loja_id=loja_id)
        resultado = await executar_turno(loja_id, CANAL, numero, texto_juntado, grafo=agente_grafo)
        await _responder_e_confirmar(numero, resultado, atraso, loja_id, chaves)
    finally:
        await liberar_lock(numero, token, loja_id=loja_id)


async def _responder_e_confirmar(numero: str, resultado, atraso: float, loja_id: int, chaves) -> None:
    """OC3: guarda a resposta na fila ANTES de enviar (se o processo morrer, a retomada envia a
    resposta guardada sem rodar o turno de novo); anota "enviando"; envia; confirma."""
    if resultado.silenciado or not resultado.texto:
        await fila.confirmar(chaves)
        return
    await fila.marcar(chaves, "respondida", resposta=resultado.texto, midias=list(resultado.midias or []))
    await sinalizar_leitura(loja_id, numero)
    await fila.marcar(chaves, "enviando")
    await _enviar_resultado(numero, resultado, atraso, loja_id)
    await fila.confirmar(chaves)


def _ultimo_id_da_conversa(loja_id: int, lead_id: str) -> int:
    """O id da última mensagem gravada da conversa (0 = nenhuma). A retomada olha o que veio depois."""
    from banco import conectar
    try:
        conexao = conectar()
        try:
            linha = conexao.execute("SELECT MAX(id) AS m FROM mensagens WHERE loja_id = ? AND lead_id = ?",
                                    (loja_id, lead_id)).fetchone()
        finally:
            conexao.close()
        return int((linha["m"] if linha else 0) or 0)
    except Exception:
        return 0


def _depois_de(loja_id: int, lead_id: str, ultimo_id: int) -> list[dict]:
    from banco import conectar
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT id, direcao, conteudo FROM mensagens WHERE loja_id = ? AND lead_id = ? AND id > ? "
            "ORDER BY id", (loja_id, lead_id, ultimo_id)).fetchall()
    finally:
        conexao.close()
    return [dict(l) for l in linhas]


async def retomar_pendentes(*, agora: float | None = None) -> dict[str, int]:
    """OC3: termina o que um processo do webhook que MORREU deixou na fila (ao ligar e a cada minuto).
    Nunca responde duas vezes: uma trava por mensagem; "enviando" não é reenviado; o turno não roda de
    novo se o Léo já respondeu no banco; a fala do cliente já gravada não é gravada de novo.
    Cada entrada é tentada UMA vez (depois sai da fila, com o motivo no log)."""
    from collections import Counter
    totais = Counter()
    try:
        entradas = await fila.para_retomar(agora=agora)
    except Exception as erro:
        _log.warning(f"[Fila] Não consegui ler a fila ({type(erro).__name__}).")
        return {}
    for e in entradas:
        if e.get("canal") != CANAL or not await fila.pegar_para_retomar(e["chave"]):
            continue
        try:
            totais[await _retomar_uma(e)] += 1
        except Exception:
            _log.exception("[Fila] Erro ao retomar uma mensagem.")
            totais["erro"] += 1
        finally:
            await fila.confirmar(e["chave"])
    if totais:
        _log.info(f"[Fila] Retomadas: {dict(totais)}")
    return dict(totais)


async def _retomar_uma(e: dict) -> str:
    loja_id, dados, etapa = e["loja_id"], e["dados"], e.get("etapa")
    numero = dados.get("lead_id")
    if not loja_id or not numero:
        return "invalida"
    _log.info(f"[Fila][loja {loja_id}] Retomando mensagem de {id_no_console(numero, CANAL)} (etapa {etapa}).")
    if etapa == "enviando":
        return "enviando_sem_reenvio"            # podia sair em dobro: não reenvia
    if etapa == "respondida":
        from app.core.turno import ResultadoTurno
        resultado = ResultadoTurno(texto=e.get("resposta") or "", midias=list(e.get("midias") or []))
        await _enviar_resultado(numero, resultado, 0, loja_id)
        return "enviada_guardada"
    if etapa == "no_turno":
        return await _retomar_no_turno(e, loja_id, numero)
    tipo = dados.get("tipo")                     # recebida: refaz do começo
    if tipo == "texto":
        await fila.trabalhar(e["chave"], processar_mensagem, numero, dados.get("texto"), None, loja_id)
    elif tipo == "audio":
        await fila.trabalhar(e["chave"], processar_mensagem, numero, None, dados.get("id_midia"), loja_id)
    elif tipo == "imagem":
        await fila.trabalhar(e["chave"], processar_imagem, numero, dados.get("id_midia"),
                             dados.get("texto") or "", loja_id)
    else:
        await fila.trabalhar(e["chave"], responder_midia_nao_suportada, numero,
                             dados.get("tipo_original") or "", loja_id)
    return "refeita"


async def _retomar_no_turno(e: dict, loja_id: int, numero: str) -> str:
    from app.core.turno import ResultadoTurno, _turno, em_linha_do_turno
    token = await adquirir_lock_esperando(numero, loja_id=loja_id)
    if token is None:
        return "ocupado"
    try:
        depois = _depois_de(loja_id, numero, int(e.get("ultimo_id") or 0))
        do_leo = [m for m in depois if m["direcao"] == "leo"]
        if do_leo:                               # o turno terminou: só falta enviar
            resultado = ResultadoTurno(texto=do_leo[-1]["conteudo"])
            await _enviar_resultado(numero, resultado, 0, loja_id)
            return "enviada_do_banco"
        gravada = any(m["direcao"] == "cliente" for m in depois)
        texto = e.get("texto_juntado") or e["dados"].get("texto") or ""
        resultado = await em_linha_do_turno(_turno, loja_id, CANAL, numero, texto,
                                            grafo=agente_grafo, ja_gravada=gravada)
        await _responder_e_confirmar(numero, resultado, 0, loja_id, [e["chave"]])
        return "turno_refeito"
    finally:
        await liberar_lock(numero, token, loja_id=loja_id)


async def _enviar_resultado(numero: str, resultado, atraso: float, loja_id: int) -> list[str]:
    """Maratona Fotos: fotos primeiro (só do depósito, pelo endereço https público, que só a
    tomada nuvem tem; sem ele, é falha honesta), depois o texto. Foto falhada: a trava de
    app/envio_fotos.py corrige o texto e abre o chamado."""
    async def _foto(ref: str) -> bool:
        url = fotos.endereco_publico(loja_id, ref)
        if not url:
            return False
        return await enviar_foto_whatsapp(numero, url, loja_id=loja_id)

    async def _texto(texto: str) -> None:
        await enviar_resposta_humanizada(numero, texto, atraso, loja_id=loja_id)

    return await enviar_fotos_e_texto(loja_id=loja_id, lead_id=numero, texto=resultado.texto,
                                      refs=list(resultado.midias or []), enviar_foto=_foto,
                                      enviar_texto=_texto)


async def processar_imagem(numero: str, id_midia: str, legenda: str = "",
                           loja_id: int | None = None):
    """L5: foto do cliente -> lock -> executar_turno_imagem -> envio.
    Sem debounce: a foto é um turno sozinha. A imagem não é guardada."""
    loja_id = exigir_loja(loja_id)
    if porta_fechada(loja_id, CANAL, numero):           # P7: nem baixa (custo)
        return
    token = await adquirir_lock_esperando(numero, loja_id=loja_id)
    if token is None:
        return
    try:
        try:
            baixada = await baixar_imagem_whatsapp(id_midia, loja_id=loja_id)
        except MidiaGrandeDemais:                                         # N2
            aviso = turno_midia_grande(loja_id, CANAL, numero, "imagem")
            if aviso.texto:
                await enviar_resposta_humanizada(numero, aviso.texto, loja_id=loja_id)
            return
        imagem, mime = baixada if baixada else (b"", "")
        atraso = await calcular_atraso(numero, loja_id=loja_id)
        resultado = await executar_turno_imagem(
            loja_id, CANAL, numero, imagem, mime, legenda, grafo=agente_grafo,
            leitor=None if imagem else _leitura_falhou)
        if resultado.silenciado or not resultado.texto:
            return
        await sinalizar_leitura(loja_id, numero)
        await _enviar_resultado(numero, resultado, atraso, loja_id)
    finally:
        await liberar_lock(numero, token, loja_id=loja_id)


def _leitura_falhou(imagem, mime):
    """Foto que não deu para baixar: o turno segue como leitura que falhou."""
    from app.imagens import LeituraImagem
    return LeituraImagem(ok=False)


async def responder_midia_nao_suportada(numero: str, tipo_original: str,
                                        loja_id: int | None = None):
    loja_id = exigir_loja(loja_id)
    resultado = turno_midia_nao_suportada(loja_id, CANAL, numero, tipo_original)
    if resultado.texto:
        await sinalizar_leitura(loja_id, numero)
        await enviar_resposta_humanizada(numero, resultado.texto, loja_id=loja_id)


@app.post("/webhook")
async def receber_mensagem(request: Request, tarefas: BackgroundTasks):
    corpo = await request.body()

    if not assinatura_valida(corpo, request.headers.get("X-Hub-Signature-256"), WHATSAPP_APP_SECRET):
        _log.warning("[WhatsApp] Assinatura inválida no POST. Rejeitado (403).")
        return Response(status_code=403)

    try:
        dados = json.loads(corpo)
    except Exception:
        _log.exception("[WhatsApp] POST com corpo que não é JSON. Ignorado (200).")
        return Response(status_code=200)

    for entrada in canal_whatsapp.ler_webhook(dados):
        loja_id = resolver_loja(CANAL, entrada.id_canal)
        if loja_id is None:
            registrar_canal_desconhecido(CANAL, entrada.id_canal)
            continue
        if await ja_processada(CANAL, entrada.id_externo):
            _log.info(f"[WhatsApp] Mensagem {entrada.id_externo} já processada. Ignorando duplicata.")
            continue

        _lembrar_ultima(loja_id, entrada.lead_id, entrada.id_externo)
        try:                                   # IG3: o telefone que um lead do Instagram passou?
            from app.instagram_whatsapp import vincular_mesmo_cliente
            vincular_mesmo_cliente(loja_id, CANAL, entrada.lead_id)
        except Exception:
            _log.exception("[WhatsApp] Não consegui conferir o mesmo cliente do Instagram.")
        anotar_recebida(loja_id, CANAL, entrada.lead_id, entrada.id_externo)   # N3: antes do 200
        if entrada.nome_perfil:                # RG1: nome do perfil, só se a ficha está sem nome
            try:
                from app.nome_do_perfil import gravar_nome_do_perfil
                gravar_nome_do_perfil(loja_id, entrada.lead_id, entrada.nome_perfil)
            except Exception:
                _log.exception("[WhatsApp] Não consegui gravar o nome do perfil.")
        # OC3: a mensagem vai para a fila durável ANTES do "200" (se o processo morrer, é retomada).
        chave = await fila.registrar(CANAL, loja_id, entrada.id_externo, {
            "tipo": entrada.tipo, "lead_id": entrada.lead_id, "texto": entrada.texto,
            "id_midia": entrada.id_midia, "tipo_original": entrada.tipo_original})
        if entrada.tipo == "texto":
            tarefas.add_task(fila.trabalhar, chave, processar_mensagem, entrada.lead_id, entrada.texto,
                             None, loja_id)
        elif entrada.tipo == "audio":
            tarefas.add_task(fila.trabalhar, chave, processar_mensagem, entrada.lead_id, None,
                             entrada.id_midia, loja_id)
        elif entrada.tipo == "imagem":
            tarefas.add_task(fila.trabalhar, chave, processar_imagem, entrada.lead_id, entrada.id_midia,
                             entrada.texto, loja_id)
        else:
            tarefas.add_task(fila.trabalhar, chave, responder_midia_nao_suportada, entrada.lead_id,
                             entrada.tipo_original, loja_id)

    return Response(status_code=200)


# IG1 (Maratona 4): GET/POST /webhook/instagram no MESMO servidor (app/api/webhook_instagram.py).
from app.api.webhook_instagram import rotas as _rotas_instagram  # noqa: E402
app.include_router(_rotas_instagram)

# IG3 (I6): exclusão de dados a pedido da Meta (app/api/dados.py).
from app.api.dados import rotas as _rotas_dados  # noqa: E402
app.include_router(_rotas_dados)
