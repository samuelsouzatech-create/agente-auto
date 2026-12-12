"""
Configuração por loja (Arquitetura 4.0, seção 4 e item 1.2).

Três tipos de variável:
- REGRA DE PRODUTO: constante neste arquivo; a loja nunca altera.
- PREFERÊNCIA DA LOJA: tem padrão em PADROES e é editável via salvar_config().
- MEDIÇÃO: vem do piloto (fica em PADROES até ser medida).

Cada chave editável tem um DONO:
- "cliente": a própria loja pode mudar pelo painel dela.
- "operador": só você muda (plano, módulos contratados, limites, custos).

A tabela lojas guarda só o que a loja MUDOU. carregar_loja() completa o
resto com PADROES, e por isso uma loja nova nunca quebra.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from banco import conectar
from app.segmentos import segmento_existe, segmentos_disponiveis

# ---------------------------------------------------------------------
# Regras de produto (não aparecem na tela, não são editáveis)
# ---------------------------------------------------------------------
MAX_BOLHAS = 3
TETO_TOQUES_REMARKETING = 3
# Mínimo dos intervalos do 2º e do 3º toques (horas). RG3b: o 1º toque não usa mais este mínimo (ele sai
# 2 h depois da cutucada, na faixa 9-20; ver app/elegibilidade.py).
MIN_HORAS_SEM_RESPOSTA = 20
MODULOS = ("whatsapp", "instagram", "agendamento", "fotos", "remarketing", "pos_venda",
           "estoque")   # C2a (D2): estoque = a aba Estoque do painel da loja
TIPOS_ENVIO = ("remarketing", "pos_venda", "reativacao")

# Chaves que alguém pode tentar editar, mas que são regra de produto.
REGRAS_DE_PRODUTO = {
    "atendimento.max_bolhas",
    "remarketing.parar_ao_responder",
    "remarketing.respeitar_optout",
    "financiamento.aviso_estimativa",
    "identificacao_virtual",
    "preco_so_por_tool",
}

# ---------------------------------------------------------------------
# Papéis: quem pode mexer em quê
# ---------------------------------------------------------------------
PAPEIS = ("cliente", "operador")

# Chaves que só o operador altera (fazem parte do plano / contrato / custo).
# Todo o resto do EDITAVEIS pertence ao cliente.
CHAVES_DO_OPERADOR = frozenset({
    *(f"modulos.{m}" for m in MODULOS),
    *(f"envio_real.{t}" for t in TIPOS_ENVIO),
    "custos.teto_diario_llm",
    # SE6 (10/12/2026): limite de respostas do assistente por cliente (por hora e por dia), só o operador
    "custos.respostas_cliente_hora", "custos.respostas_cliente_dia",
    "custos.respostas_equipe_dia",                # Correções 1 (A4): assistente da equipe, por pessoa
    "remarketing.limite_mensal", "remarketing.carencia_dias",
    "remarketing.limite_diario_reativacao",
    "remarketing.max_por_dia",                    # RG2: só o operador (o lojista não aumenta o próprio limite)
    # RG3b: cutucada e 1º toque (decisão do Samuel), só o operador
    "remarketing.cutucada_min", "remarketing.primeiro_toque_h",
    "remarketing.faixa_inicio", "remarketing.faixa_fim",
    "remarketing.max_toques_30d",                 # RG3c: freio de retomadas por cliente em 30 dias
    "remarketing.intervalos_h",                   # M7 (V1): 2º em 48 h e 3º em 120 h, só o operador
    "handoff.fechar_parado_h",                    # M7 (V1): chamado parado fecha sozinho (padrão 48 h)
    # M7 (V3): vendedor sumido (cliente falou por último e nenhum humano respondeu), só o operador
    "handoff.assumido_reaviso_min", "handoff.assumido_gestor_min", "handoff.assumido_leo_volta_min",
    "instagram.limite_private_replies_h",
    "modo_sombra",                                   # L9: só o operador liga/desliga
    # M9 (OP5, D7): período de experiência; o que fica ligado durante ele é escolha do operador, por loja
    "experiencia.dias_padrao", "experiencia.cutucada", "experiencia.primeiro_toque",
    "experiencia.demais_toques", "experiencia.reativacao", "experiencia.pos_venda",
})

# ---------------------------------------------------------------------
# Padrões do produto (tabela da seção 4)
# ---------------------------------------------------------------------
PADROES: dict = {
    "nome_agente": "Léo",
    "cidade": "",
    "endereco": "",                               # L2: vazio = o Léo não sabe e passa para a equipe
    "aceita_troca": "nao_informado",              # L5c: sim | nao | nao_informado (passa para a equipe)
    "modo_sombra": False,                         # L9: True = gera a resposta, NÃO envia nada (só sugestão)
    "tom": "simples, cordial e direto",
    "fuso": "America/Recife",
    "atendimento": {
        "horario_humano": "09:00-18:00",
        "horario_semana": None,                   # H13: {"0": "08:00-18:00", ...}; None = vale o horário único
        "dias_humano": [0, 1, 2, 3, 4, 5],        # 0 = segunda ... 6 = domingo
        "debounce_s": 8.0,                        # medição: o PDF sugere 3 a 5 s
        "aguardando_vendedor": "meio_termo",      # decisão 1.12
    },
    "modulos": {
        "whatsapp": True, "instagram": False, "agendamento": True,
        "fotos": True, "remarketing": False, "pos_venda": False,
        "estoque": True,                          # C2a (D2): nenhuma loja perde a aba
    },
    "handoff": {"reaviso_min": 5, "gestor_min": 10,
                "fechar_parado_h": 48,            # M7 (V1): sem mensagem de ninguém há 48 h: fecha sozinho
                # M7 (V3): cliente sem resposta de humano: re-aviso 10, gestor 20, o Léo volta em 30 min
                "assumido_reaviso_min": 10, "assumido_gestor_min": 20, "assumido_leo_volta_min": 30},
    "remarketing": {
        "cutucada_min": 5,                        # RG3b: cutucada 5 min depois da última fala do Léo
        "primeiro_toque_h": 2,                    # RG3b: 2 h depois da cutucada (era 20 no RG3, 48 antes)
        "faixa_inicio": 9, "faixa_fim": 20,       # RG3b: o 1º toque só começa entre 9 h e 20 h, todo dia
        "max_toques_30d": 6,                      # RG3c: no máximo 6 retomadas por cliente em 30 dias
        "intervalos_h": [48, 48, 120],            # M7 (V1): 2º 48 h depois do 1º; 3º 120 h depois do 2º
        "max_toques": 3,
        "horario_envio": "09:00-19:00",
        "dias_envio": [0, 1, 2, 3, 4, 5],
        "carencia_dias": 7, "limite_mensal": None,                # definido no contrato
        "limite_diario_reativacao": 30,           # E2-1: valor inicial baixo (decisão A8 fecha o número)
        "max_por_dia": 50,                        # RG2: toques de remarketing por dia (dia da loja)
    },
    "pos_venda": {
        "revisao_meses": 6,                       # OC3: a revisão é só por tempo (a por distância rodada saiu)
        "troca_avista_meses": 12, "troca_financiado_meses_restantes": 12,
    },
    # M7 (V1): a taxa só vale se a LOJA cadastrou (o 0.019 é só o valor que a tela sugere, nunca usado
    # na simulação: app/ofertas.tem_simulacao). Entrada mínima e prazo máximo: opcionais.
    "financiamento": {"taxa_mensal": 0.019, "entrada_minima_pct": None, "prazo_maximo_meses": None},
    "instagram": {
        "responder_comentarios": False,
        # SE0: lista maior (sem acento e sem maiúscula na comparação; máximo de 30 palavras).
        "palavras_comentario": ["quero", "valor", "preço", "quanto", "info", "tem", "ainda tem", "disponível",
                                "interesse", "financia", "parcela", "troca", "zap", "whatsapp"],
        "posts_comentario": "todos",
        "resposta_publica": False,
        "limite_private_replies_h": 20,
        "texto_private_reply": "Oi! Vi seu comentário, te chamei por aqui para te ajudar.",
        # IG2 (Opção B): {item} vira o nome do item do post (modelo e ano). Nunca preço.
        "texto_comentario_item": ("Oi! Vi seu comentário no post do {item}. Ele está disponível. "
                                  "Quer que eu te mande mais fotos?"),
        "texto_comentario_vendido": ("Oi! Vi seu comentário. Esse {item} já saiu, mas tenho opções "
                                     "parecidas. Quer que eu te mostre?"),
        "texto_resposta_publica": "Te chamei no direct.",
        "comentarios_prazo_dias": 7,
        # IG3: levar para o WhatsApp (pedido_ou_vendedor | nunca) e juntar o mesmo cliente.
        "oferecer_whatsapp": "pedido_ou_vendedor",
        "whatsapp_da_loja": "",
        "prazo_mesmo_cliente_dias": 7,
    },
    # SE6 (decisão do Samuel e do analista, 10/12/2026): o teto diário de IA PARA o assistente (US$ 3 por padrão);
    # cada cliente recebe no máximo 30 respostas da IA por hora e 100 por dia.
    "custos": {"teto_diario_llm": 3.0, "respostas_cliente_hora": 30, "respostas_cliente_dia": 100,
               "respostas_equipe_dia": 50},      # Correções 1 (A4): assistente da equipe, por pessoa
    "envio_real": {"remarketing": False, "pos_venda": False, "reativacao": False},
    "dados": {"retencao_dias": None},            # a definir com o advogado
    # M9 (OP5, D7): na experiência ficam ligados só a cutucada e o 1º toque (clientes reais, sem modo sombra)
    "experiencia": {"dias_padrao": 14, "cutucada": True, "primeiro_toque": True, "demais_toques": False,
                    "reativacao": False, "pos_venda": False},
}


# ---------------------------------------------------------------------
# Validadores
# ---------------------------------------------------------------------
_HORARIO = re.compile(r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$")


def _int(minimo: int, maximo: int) -> Callable:
    def validar(v):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("precisa ser um número inteiro")
        if not minimo <= v <= maximo:
            raise ValueError(f"precisa estar entre {minimo} e {maximo}")
        return v
    return validar


def _float(minimo: float, maximo: float) -> Callable:
    def validar(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("precisa ser um número")
        if not minimo <= v <= maximo:
            raise ValueError(f"precisa estar entre {minimo} e {maximo}")
        return float(v)
    return validar


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("precisa ser verdadeiro ou falso")
    return v


def _opcao_whatsapp(v):
    """IG3: quando o Léo oferece o WhatsApp no Instagram."""
    if v not in ("pedido_ou_vendedor", "nunca"):
        raise ValueError("use pedido_ou_vendedor ou nunca")
    return v


def _telefone_ou_vazio(v):
    """IG3: o WhatsApp da loja (só para montar o link wa.me). Vazio = não oferece."""
    from app.telefone import normalizar_telefone_br
    texto = str(v or "").strip()
    if not texto:
        return ""
    fone = normalizar_telefone_br(texto)
    if not fone:
        raise ValueError("precisa ser um celular com DDD")
    return fone


def _texto(minimo: int, maximo: int) -> Callable:
    def validar(v):
        if not isinstance(v, str):
            raise ValueError("precisa ser texto")
        v = v.strip()
        if not minimo <= len(v) <= maximo:
            raise ValueError(f"precisa ter entre {minimo} e {maximo} caracteres")
        return v
    return validar


def _opcao(*opcoes: str) -> Callable:
    def validar(v):
        if v not in opcoes:
            raise ValueError(f"opções válidas: {', '.join(opcoes)}")
        return v
    return validar


def _faixa_horario(inicio_min: str = "00:00", fim_max: str = "23:59") -> Callable:
    def validar(v):
        if not isinstance(v, str) or not _HORARIO.match(v):
            raise ValueError('use o formato "HH:MM-HH:MM", ex.: "09:00-19:00"')
        inicio, fim = v.split("-")
        if inicio >= fim:
            raise ValueError("o início precisa ser antes do fim")
        if inicio < inicio_min or fim > fim_max:
            raise ValueError(f"precisa ficar entre {inicio_min} e {fim_max}")
        return v
    return validar


def _dias(v):
    if (not isinstance(v, list) or not v
            or any(isinstance(d, bool) or not isinstance(d, int) or not 0 <= d <= 6 for d in v)):
        raise ValueError("lista de dias de 0 (segunda) a 6 (domingo), com ao menos um dia")
    return sorted(set(v))


def _lista_int(minimo: int, maximo: int, max_itens: int) -> Callable:
    def validar(v):
        if not isinstance(v, list) or not 1 <= len(v) <= max_itens:
            raise ValueError(f"lista com 1 a {max_itens} valores")
        return [_int(minimo, maximo)(x) for x in v]
    return validar


def _lista_texto(max_itens: int = 30, max_len: int = 40) -> Callable:
    def validar(v):
        if not isinstance(v, list) or not 1 <= len(v) <= max_itens:
            raise ValueError(f"lista com 1 a {max_itens} palavras")
        return [_texto(1, max_len)(x) for x in v]
    return validar


def _todos_ou_lista(v):
    if v == "todos":
        return v
    return _lista_texto(max_itens=200, max_len=64)(v)


def _opcional(validador: Callable) -> Callable:
    def validar(v):
        return None if v is None else validador(v)
    return validar


_NOME_DIA = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")


def _semana(v):
    """H13: horário de cada dia. {"0": "08:00-18:00", ..., "5": "08:00-13:00"};
    0 = segunda, dia ausente = fechado. None = volta a valer o horário único.
    Expediente que passa da meia-noite é recusado."""
    if v is None:
        return None
    if not isinstance(v, dict) or not v:
        raise ValueError('informe ao menos um dia aberto, ex.: {"0": "08:00-18:00", "5": "08:00-13:00"}')
    saida = {}
    for dia, faixa in v.items():
        try:
            n = None if isinstance(dia, bool) else int(dia)
        except (TypeError, ValueError):
            n = None
        if n is None or not 0 <= n <= 6:
            raise ValueError(f"dia '{dia}' não existe: use 0 (segunda) a 6 (domingo)")
        texto = faixa.strip() if isinstance(faixa, str) else faixa
        if not isinstance(texto, str) or not _HORARIO.match(texto):
            raise ValueError(f'{_NOME_DIA[n]}: use o formato "HH:MM-HH:MM", ex.: "08:00-18:00"')
        inicio, fim = texto.split("-")
        if inicio >= fim:
            raise ValueError(f"{_NOME_DIA[n]}: a loja precisa abrir e fechar no mesmo dia. "
                             "Expediente que passa da meia-noite não é aceito.")
        saida[str(n)] = texto
    return {d: saida[d] for d in sorted(saida, key=int)}


def _fuso(v):
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValueError('fuso inválido (ex.: "America/Recife")')
    return v


# Tudo o que a tela de Configuração pode alterar. O que não está aqui é recusado.
EDITAVEIS: dict[str, Callable] = {
    "nome_agente": _texto(1, 40),
    "cidade": _texto(0, 80),
    "endereco": _texto(0, 200),
    "aceita_troca": _opcao("sim", "nao", "nao_informado"),
    "modo_sombra": _bool,
    "tom": _texto(1, 200),
    "fuso": _fuso,
    "atendimento.horario_humano": _faixa_horario(),
    "atendimento.dias_humano": _dias,
    "atendimento.horario_semana": _semana,
    "atendimento.debounce_s": _float(2, 20),      # OC3: vale de verdade (app/redis_debounce.py)
    "atendimento.aguardando_vendedor": _opcao("conversar", "esperar", "meio_termo"),
    "handoff.reaviso_min": _int(1, 120),
    "handoff.gestor_min": _int(1, 240),
    "handoff.fechar_parado_h": _int(1, 720),                       # M7 (V1)
    "handoff.assumido_reaviso_min": _int(1, 240),                  # M7 (V3)
    "handoff.assumido_gestor_min": _int(1, 480),                   # M7 (V3)
    "handoff.assumido_leo_volta_min": _int(1, 720),                # M7 (V3)
    "remarketing.cutucada_min": _int(1, 60),                       # RG3b
    "experiencia.dias_padrao": _int(1, 90),                        # M9 (OP5)
    "experiencia.cutucada": _bool, "experiencia.primeiro_toque": _bool, "experiencia.demais_toques": _bool,
    "experiencia.reativacao": _bool, "experiencia.pos_venda": _bool,
    "remarketing.primeiro_toque_h": _int(1, 72),                   # RG3b: era _int(20, 720)
    "remarketing.faixa_inicio": _int(0, 23),                       # RG3b
    "remarketing.faixa_fim": _int(1, 24),                          # RG3b
    "remarketing.max_toques_30d": _int(1, 30),                     # RG3c
    "remarketing.intervalos_h": _lista_int(MIN_HORAS_SEM_RESPOSTA, 720, TETO_TOQUES_REMARKETING),
    "remarketing.max_toques": _int(1, TETO_TOQUES_REMARKETING),
    "remarketing.horario_envio": _faixa_horario("08:00", "21:00"),
    "remarketing.dias_envio": _dias,
    "remarketing.limite_mensal": _opcional(_int(0, 100_000)),
    "remarketing.carencia_dias": _int(0, 90),
    "remarketing.limite_diario_reativacao": _int(0, 5_000),
    "remarketing.max_por_dia": _int(0, 5_000),                     # RG2
    "pos_venda.revisao_meses": _int(1, 24),
    "pos_venda.troca_avista_meses": _int(3, 60),
    "pos_venda.troca_financiado_meses_restantes": _int(1, 60),
    "financiamento.taxa_mensal": _float(0.001, 0.06),
    "financiamento.entrada_minima_pct": _opcional(_int(0, 90)),             # M7 (V1): % do valor do carro
    "financiamento.prazo_maximo_meses": _opcional(_int(6, 120)),            # M7 (V1)
    "instagram.responder_comentarios": _bool,
    "instagram.palavras_comentario": _lista_texto(),
    "instagram.posts_comentario": _todos_ou_lista,
    "instagram.resposta_publica": _bool,
    "instagram.limite_private_replies_h": _int(1, 200),
    "instagram.texto_private_reply": _texto(1, 300),
    "instagram.texto_comentario_item": _texto(1, 300),
    "instagram.texto_comentario_vendido": _texto(1, 300),
    "instagram.texto_resposta_publica": _texto(1, 80),
    "instagram.comentarios_prazo_dias": _int(1, 7),
    "instagram.oferecer_whatsapp": _opcao_whatsapp,
    "instagram.whatsapp_da_loja": _telefone_ou_vazio,
    "instagram.prazo_mesmo_cliente_dias": _int(1, 30),
    "custos.teto_diario_llm": _float(0.1, 1_000),
    "custos.respostas_cliente_hora": _int(1, 500),
    "custos.respostas_cliente_dia": _int(1, 5_000),
    "custos.respostas_equipe_dia": _int(1, 5_000),
    "dados.retencao_dias": _opcional(_int(30, 3650)),
    **{f"modulos.{m}": _bool for m in MODULOS},
    **{f"envio_real.{t}": _bool for t in TIPOS_ENVIO},
}

# Garantia: toda chave do operador precisa existir no EDITAVEIS.
assert CHAVES_DO_OPERADOR <= set(EDITAVEIS), "CHAVES_DO_OPERADOR tem chave fora do EDITAVEIS"


def dono_da_chave(chave: str) -> str:
    """Quem pode alterar a chave: "operador" ou "cliente".
    Chave desconhecida ou regra de produto levanta KeyError."""
    if chave not in EDITAVEIS:
        raise KeyError(chave)
    return "operador" if chave in CHAVES_DO_OPERADOR else "cliente"


def chaves_do(papel: str) -> list[str]:
    """Chaves que pertencem a um papel (na ordem do EDITAVEIS)."""
    _validar_papel(papel)
    return [c for c in EDITAVEIS if dono_da_chave(c) == papel]


# ---------------------------------------------------------------------
# Erros
# ---------------------------------------------------------------------
class LojaNaoEncontrada(LookupError):
    pass


class ConfigInvalida(ValueError):
    def __init__(self, erros: list[str]):
        self.erros = erros
        super().__init__("; ".join(erros))


class SemPermissao(ConfigInvalida):
    """Quem salvou não tem papel para alterar uma das chaves (ex.: cliente mexendo no plano)."""


class ConflitoDeVersao(RuntimeError):
    """Outra pessoa salvou a configuração ao mesmo tempo. Recarregue e tente de novo."""


def _validar_papel(papel: str) -> None:
    if papel not in PAPEIS:
        raise ConfigInvalida([f"papel '{papel}' não existe (válidos: {', '.join(PAPEIS)})"])


# ---------------------------------------------------------------------
# Modelo
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class Loja:
    id: int
    nome: str
    segmento: str
    config: dict
    versao_config: int
    ativo: bool

    def get(self, chave: str, padrao: Any = None) -> Any:
        """Lê por caminho com ponto: loja.get("remarketing.max_toques")."""
        try:
            return _ler_chave(self.config, chave)
        except KeyError:
            return padrao


def _mesclar(base: dict, custom: dict) -> dict:
    """Completa custom com base. Dicts se mesclam; listas e valores substituem."""
    resultado = copy.deepcopy(base)
    for chave, valor in custom.items():
        if isinstance(valor, dict) and isinstance(resultado.get(chave), dict):
            resultado[chave] = _mesclar(resultado[chave], valor)
        else:
            resultado[chave] = copy.deepcopy(valor)
    return resultado


def _ler_chave(d: dict, caminho: str) -> Any:
    atual = d
    for parte in caminho.split("."):
        if not isinstance(atual, dict) or parte not in atual:
            raise KeyError(caminho)
        atual = atual[parte]
    return atual


def _gravar_chave(d: dict, caminho: str, valor: Any) -> None:
    partes = caminho.split(".")
    atual = d
    for parte in partes[:-1]:
        atual = atual.setdefault(parte, {})
    atual[partes[-1]] = valor


def _ler_json(texto: str | None, loja_id: int) -> dict:
    try:
        dados = json.loads(texto or "{}")
        return dados if isinstance(dados, dict) else {}
    except json.JSONDecodeError:
        print(f"[Lojas] AVISO: config da loja {loja_id} corrompida; usando padrões.")
        return {}


# ---------------------------------------------------------------------
# Cache: (loja_id, versao_config) -> config mesclada.
# Mudou a versão, a próxima leitura remonta. Sem reiniciar o servidor.
# ---------------------------------------------------------------------
_cache_config: dict[tuple[int, int], dict] = {}


def limpar_cache() -> None:
    _cache_config.clear()


def tem_valor_proprio(loja_id: int, chave: str) -> bool:
    """RG3c: a LOJA cadastrou esta chave (não é só o padrão do produto)? Ex.: a taxa do financiamento."""
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT config FROM lojas WHERE id = ?", (loja_id,)).fetchone()
    finally:
        conexao.close()
    if linha is None:
        return False
    try:
        _ler_chave(_ler_json(linha["config"], loja_id), chave)
    except KeyError:
        return False
    return True


def carregar_loja(loja_id: int) -> Loja:
    conexao = conectar()
    try:
        linha = conexao.execute("SELECT * FROM lojas WHERE id = ?", (loja_id,)).fetchone()
    finally:
        conexao.close()
    if linha is None:
        raise LojaNaoEncontrada(f"Loja {loja_id} não existe.")

    chave_cache = (linha["id"], linha["versao_config"])
    if chave_cache not in _cache_config:
        _cache_config[chave_cache] = _mesclar(PADROES, _ler_json(linha["config"], loja_id))

    return Loja(
        id=linha["id"],
        nome=linha["nome"],
        segmento=linha["segmento"],
        config=copy.deepcopy(_cache_config[chave_cache]),
        versao_config=linha["versao_config"],
        ativo=bool(linha["ativo"]),
    )


def modulo_ativo(loja: Loja, nome: str) -> bool:
    """O 'disjuntor'. Módulo desconhecido conta como desligado."""
    return bool(loja.config.get("modulos", {}).get(nome, False))


# Correções 1 (B7): chaves que, vazias, não contam como confirmadas com a loja (vazio = "a loja não informou").
SEM_CONFIRMAR_VAZIO = ("endereco",)


def pendentes(loja: Loja, papel: str | None = None) -> list[str]:
    """Variáveis ainda no padrão do produto, não confirmadas com o cliente
    (a marca 'padrão, a confirmar' da tela).
    Com papel, devolve só as pendências daquele dono."""
    confirmados = set(loja.config.get("_confirmados", []))
    chaves = EDITAVEIS if papel is None else chaves_do(papel)
    return [chave for chave in chaves if chave not in confirmados]


def salvar_config(loja_id: int, mudancas: dict[str, Any], usuario: str,
                  papel: str = "operador", versao_esperada: int | None = None) -> Loja:
    """Valida TUDO antes de gravar (ou grava tudo, ou nada), registra cada
    mudança em config_historico e incrementa versao_config.
    Salvar o mesmo valor do padrão é válido e marca a chave como confirmada.

    papel: "operador" pode tudo; "cliente" só as chaves dele. Se o cliente
    tentar mexer em chave do operador, NADA é gravado (SemPermissao).
    O padrão é "operador" para scripts e testes antigos; as páginas do
    painel sempre passam o papel explicitamente.

    P6: exige o ator (app/ator.py). Sem ator, ou ator de outra loja, nada é
    gravado. Ator do painel da loja (papel 'cliente') salva SEMPRE como
    cliente, mesmo que alguém passe papel="operador". O histórico continua
    só em config_historico (não duplica no registro_acoes)."""
    _validar_papel(papel)
    from app.registro import conferir_ator   # aqui dentro: evita import circular
    if conferir_ator(loja_id).papel == "cliente":
        papel = "cliente"
    if not mudancas:
        raise ConfigInvalida(["nenhuma mudança enviada"])

    # 1) Permissão primeiro: cliente mexendo no plano recusa tudo.
    if papel == "cliente":
        negadas = [
            f"{chave}: só o operador pode alterar"
            for chave in mudancas
            if chave in CHAVES_DO_OPERADOR
        ]
        if negadas:
            raise SemPermissao(negadas)

    # 2) Validação dos valores.
    erros, validadas = [], {}
    for chave, valor in mudancas.items():
        if chave in REGRAS_DE_PRODUTO:
            erros.append(f"{chave}: é regra do produto e não pode ser alterada")
            continue
        validador = EDITAVEIS.get(chave)
        if validador is None:
            erros.append(f"{chave}: configuração desconhecida")
            continue
        try:
            validadas[chave] = validador(valor)
        except ValueError as e:
            erros.append(f"{chave}: {e}")
    if erros:
        raise ConfigInvalida(erros)

    # 3) Gravação (tudo ou nada).
    conexao = conectar()
    try:
        linha = conexao.execute(
            "SELECT config, versao_config FROM lojas WHERE id = ?", (loja_id,)
        ).fetchone()
        if linha is None:
            raise LojaNaoEncontrada(f"Loja {loja_id} não existe.")
        # S4a: a tela manda a versão que ela MOSTROU. Se outra pessoa salvou
        # depois disso, recusa em vez de passar por cima sem avisar.
        # Sem versao_esperada (telas antigas, scripts), tudo continua igual.
        if versao_esperada is not None and linha["versao_config"] != versao_esperada:
            raise ConflitoDeVersao("Outra pessoa salvou esta configuração enquanto "
                                   "você editava. Nada foi gravado.")

        custom = _ler_json(linha["config"], loja_id)
        efetiva_antes = _mesclar(PADROES, custom)
        confirmados = set(custom.get("_confirmados", []))
        historico = []
        for chave, valor in validadas.items():
            try:
                antigo = _ler_chave(efetiva_antes, chave)
            except KeyError:
                antigo = None
            _gravar_chave(custom, chave, valor)
            if chave in SEM_CONFIRMAR_VAZIO and not str(valor or "").strip():
                confirmados.discard(chave)      # Correções 1 (B7): endereço vazio nunca fica "confirmado"
            else:
                confirmados.add(chave)
            historico.append((
                loja_id, usuario, chave,
                json.dumps(antigo, ensure_ascii=False),
                json.dumps(valor, ensure_ascii=False),
            ))
        custom["_confirmados"] = sorted(confirmados)

        # Trava otimista: só grava se ninguém salvou entre a leitura e aqui.
        cursor = conexao.execute(
            "UPDATE lojas SET config = ?, versao_config = versao_config + 1 "
            "WHERE id = ? AND versao_config = ?",
            (json.dumps(custom, ensure_ascii=False), loja_id, linha["versao_config"]),
        )
        if cursor.rowcount == 0:
            conexao.rollback()
            raise ConflitoDeVersao("A configuração mudou enquanto você editava. Recarregue.")

        conexao.executemany(
            "INSERT INTO config_historico (loja_id, usuario, chave, valor_antigo, valor_novo) "
            "VALUES (?, ?, ?, ?, ?)",
            historico,
        )
        conexao.commit()
    finally:
        conexao.close()

    return carregar_loja(loja_id)


def criar_loja(nome: str, segmento: str = "veiculos",
               config: dict[str, Any] | None = None, usuario: str = "operador") -> int:
    """Cria uma loja nova (config vazia = todos os padrões). Se vier config,
    ela passa pela mesma validação da tela. Só o operador cria lojas."""
    if not segmento_existe(segmento):
        raise ConfigInvalida([f"segmento '{segmento}' não existe "
                              f"(disponíveis: {segmentos_disponiveis()})"])
    _texto(1, 80)(nome)
    conexao = conectar()
    try:
        cursor = conexao.execute(
            "INSERT INTO lojas (nome, segmento, config) VALUES (?, ?, '{}')",
            (nome.strip(), segmento),
        )
        loja_id = cursor.lastrowid
        conexao.commit()
    finally:
        conexao.close()
    if config:
        salvar_config(loja_id, config, usuario, papel="operador")
    return loja_id


def historico_config(loja_id: int, limite: int = 50) -> list[dict]:
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT usuario, chave, valor_antigo, valor_novo, criado_em "
            "FROM config_historico WHERE loja_id = ? ORDER BY id DESC LIMIT ?",
            (loja_id, limite),
        ).fetchall()
    finally:
        conexao.close()
    return [dict(l) for l in linhas]


def __getattr__(nome: str):
    """Compatibilidade: SEGMENTOS deixou de ser lista fixa (Etapa 2, Bloco 1).
    Quem ainda importa SEGMENTOS recebe os segmentos lidos das pastas."""
    if nome == "SEGMENTOS":
        return set(segmentos_disponiveis())
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")
