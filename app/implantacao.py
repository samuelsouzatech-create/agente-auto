"""
Checklist de implantação e "Colocar no ar" (S2 da Fase 3; decisão A6).

Cada item é:
- AUTOMÁTICO: o sistema confere sozinho, na hora, olhando o banco e o
  servidor (nada fica gravado);
- MANUAL: o operador marca, com autor e data (tabela checklist_implantacao,
  migração 13).
E tem um nível: OBRIGATÓRIO (bloqueia o "Colocar no ar"), RECOMENDADO ou OPCIONAL.

A regra fica AQUI, não na tela: colocar_no_ar() deste arquivo recusa
(ChecklistIncompleto) enquanto faltar item obrigatório e pede o nome da loja
digitado (ConfirmacaoErrada). Passando, chama app/estado_loja.colocar_no_ar,
que grava o estado e o Registro na mesma transação.

Marcar e desmarcar item manual: só o operador, com Registro na mesma
transação. Sem Streamlit: a tela Resumo só mostra e chama.
"""
from __future__ import annotations

from dataclasses import dataclass

from banco import conectar
from app.chaves import exigir_loja
from app.conhecimento import listar_documentos
from app.credenciais import SemCredencial, credencial_whatsapp, token_telegram
from app.estado_loja import SoOperador, esta_no_ar, listar_numeros_de_teste
from app.estado_loja import colocar_no_ar as _colocar_no_ar_no_estado
from app.lojas import LojaNaoEncontrada, carregar_loja
from app.relogio import agora_utc, para_banco
from app.usuarios import listar_usuarios

AUTOMATICO = "automatico"
MANUAL = "manual"
OBRIGATORIO = "obrigatorio"
RECOMENDADO = "recomendado"
OPCIONAL = "opcional"
ROTULOS_NIVEL = {OBRIGATORIO: "Obrigatório", RECOMENDADO: "Recomendado", OPCIONAL: "Opcional"}
MAX_OBSERVACAO = 200
SEGMENTO_COM_ESTOQUE = "veiculos"

# M10 (OB1, decisão do Samuel e do analista, 08/12/2026): a marca "a confirmar" só existe em horário, endereço e
# taxa (app/config_tela.CHAVES_COM_SELO). "Colocar no ar" fica travado enquanto horário ou endereço estiverem
# "a confirmar", e a taxa também se a loja simula (taxa informada). Antes: nome do assistente, tom e fuso.
CHAVES_IDENTIDADE = ("endereco",)
CHAVES_HORARIO = ("atendimento.horario_humano", "atendimento.dias_humano")
ROTULOS_CAMPO = {
    "endereco": "endereço confirmado",
    "atendimento.horario_humano": "horário de atendimento confirmado",
    "atendimento.dias_humano": "dias de atendimento confirmados",
}


@dataclass(frozen=True)
class Item:
    chave: str
    rotulo: str
    como: str
    nivel: str
    ajuda: str


ITENS = (
    Item("loja_criada", "Loja criada", AUTOMATICO, OBRIGATORIO,
         "A loja existe e começou em teste."),
    Item("identidade", "Identidade preenchida", AUTOMATICO, OBRIGATORIO,
         "Cidade preenchida e endereço confirmado com a loja, em Configuração > Identidade."),
    Item("horario", "Horário de atendimento", AUTOMATICO, OBRIGATORIO,
         "Horário e dias da equipe confirmados com a loja, em Configuração > Atendimento."),
    Item("equipe", "Equipe", AUTOMATICO, OBRIGATORIO,
         "Ao menos uma pessoa ativa que recebe aviso (com Telegram), em Configuração > Equipe "
         "(botão \"Descobrir o número do Telegram\")."),                                   # M7 IM
    Item("estoque", "Estoque", AUTOMATICO, OBRIGATORIO,
         "Ao menos um carro disponível, em Estoque."),
    Item("canal", "Canal conectado", AUTOMATICO, OBRIGATORIO,
         "Canal ativo e chave guardada no cofre (\"Colar o token\"), em Configuração > Canais."),
    Item("numeros_teste", "Números de teste", AUTOMATICO, OBRIGATORIO,
         "Ao menos um número de teste ativo, em Configuração > Canais."),
    # M7 IM: limite mensal (sem ele as retomadas não rodam) e a taxa da simulação (sem ela o Léo não simula).
    Item("limite_mensal", "Limite mensal de mensagens", AUTOMATICO, OBRIGATORIO,
         "Limite mensal do contrato, em Configuração > Plano e limites. Sem ele as retomadas não saem."),
    Item("taxa_financiamento", "Taxa do financiamento", AUTOMATICO, RECOMENDADO,
         "Taxa mensal da loja, em Configuração > Financiamento. Sem ela o assistente não simula parcelas. "
         "Taxa informada e ainda a confirmar trava o \"Colocar no ar\"."),
    Item("teste_conversa", "Teste de conversa completo", MANUAL, OBRIGATORIO,
         "Marque depois de conversar do começo ao fim com um número de teste."),
    Item("plano_contrato", "Plano confirmado em contrato", MANUAL, OBRIGATORIO,
         "Marque quando o plano e os limites estiverem confirmados no contrato."),
    Item("conhecimento", "Conhecimento", AUTOMATICO, RECOMENDADO,
         "Ao menos um documento em Configuração > Conhecimento (e o botão de atualizar a consulta)."),
    Item("base_importada", "Base de clientes importada", MANUAL, OPCIONAL,
         "Marque se a loja importou a base de clientes."),
    Item("modelos_meta", "Modelos da Meta aprovados", MANUAL, OPCIONAL,
         "Só é exigido para ligar o envio proativo real."),
)
_POR_CHAVE = {i.chave: i for i in ITENS}
assert len(_POR_CHAVE) == len(ITENS), "chave repetida no checklist"


class ItemInvalido(ValueError):
    pass


class ConfirmacaoErrada(ValueError):
    pass


class ChecklistIncompleto(ValueError):
    def __init__(self, faltando: list[str]):
        self.faltando = list(faltando)
        super().__init__("Ainda falta: " + ", ".join(self.faltando) + ".")


def _exigir_operador(loja_id, mensagem: str):
    from app.registro import conferir_ator     # aqui dentro: evita import circular
    ator = conferir_ator(loja_id)
    if ator.papel != "operador":
        raise SoOperador(mensagem)
    return ator


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


def _falta(nomes: list[str]) -> tuple[bool, str]:
    if not nomes:
        return True, ""
    return False, "Falta: " + ", ".join(nomes) + "."


def _canal_conectado(loja_id: int) -> bool:
    for conferir in (credencial_whatsapp, token_telegram):
        try:
            conferir(loja_id)
            return True
        except SemCredencial:
            continue
    return False


def _carros_disponiveis(loja_id: int) -> int:
    conexao = conectar()
    try:
        return conexao.execute(
            "SELECT COUNT(*) FROM estoque WHERE loja_id = ? AND status = 'disponivel'",
            (loja_id,)).fetchone()[0]
    finally:
        conexao.close()


def _horario_pendente(loja, pendente) -> list[str]:
    """H13: com o horário de cada dia confirmado, ele vale no lugar do horário único."""
    if loja.get("atendimento.horario_semana") and "atendimento.horario_semana" not in pendente:
        return []
    return [ROTULOS_CAMPO[c] for c in CHAVES_HORARIO if c in pendente]


def _taxa_a_confirmar(loja, pendente) -> bool:
    """A loja simula (taxa informada) e a taxa ainda está "a confirmar": trava o "Colocar no ar"."""
    return "financiamento.taxa_mensal" in pendente


def _equipe(loja_id: int) -> tuple[bool, str]:
    """Correções 1 (B4): o item Equipe diz o porquê ("4 pessoas cadastradas; falta ligar o Telegram de pelo menos 1")."""
    pessoas = listar_usuarios(loja_id)
    com_telegram = sum(1 for u in pessoas if u["contato_telegram"])
    if not pessoas:
        return False, "Nenhuma pessoa cadastrada; cadastre quem atende e ligue o Telegram de pelo menos 1."
    cadastradas = _plural(len(pessoas), "pessoa cadastrada", "pessoas cadastradas")
    if not com_telegram:
        return False, f"{cadastradas}; falta ligar o Telegram de pelo menos 1."
    return True, f"{cadastradas}; " + _plural(com_telegram, "com Telegram ligado (recebe aviso).",
                                               "com Telegram ligado (recebem aviso).")


def _automaticos(loja) -> dict[str, tuple[bool, str]]:
    """(feito, detalhe) de cada item automático."""
    from app.config_tela import chaves_a_confirmar
    pendente = chaves_a_confirmar(loja)
    identidade = [] if str(loja.get("cidade") or "").strip() else ["cidade"]
    identidade += [ROTULOS_CAMPO[c] for c in CHAVES_IDENTIDADE if c in pendente]
    horario = _horario_pendente(loja, pendente)

    numeros = len(listar_numeros_de_teste(loja.id))
    documentos = len(listar_documentos(loja.id))
    if loja.segmento != SEGMENTO_COM_ESTOQUE:
        estoque = (True, "Não se aplica a este segmento.")
    else:
        carros = _carros_disponiveis(loja.id)
        estoque = (carros > 0, _plural(carros, "carro disponível", "carros disponíveis") + ".")
    canal = _canal_conectado(loja.id)

    return {
        "loja_criada": (True, ""),
        "identidade": _falta(identidade),
        "horario": _falta(horario),
        "equipe": _equipe(loja.id),                                                      # Correções 1 (B4)
        "estoque": estoque,
        "canal": (canal, "Canal ativo e chave encontrada." if canal
                  else "Nenhum canal ativo com a chave encontrada no servidor."),
        "numeros_teste": (numeros > 0, _plural(numeros, "número de teste ativo",
                                               "números de teste ativos") + "."),
        "conhecimento": (documentos > 0, _plural(documentos, "documento", "documentos") + "."),
        "limite_mensal": (loja.get("remarketing.limite_mensal") is not None,
                          f"{loja.get('remarketing.limite_mensal')} por mês."
                          if loja.get("remarketing.limite_mensal") is not None else "Ainda não definido."),
        "taxa_financiamento": ((False, "Taxa informada, ainda a confirmar com a loja.")
                               if _taxa_a_confirmar(loja, pendente) else _taxa(loja)),
    }


def _taxa(loja) -> tuple[bool, str]:
    from app.lojas import tem_valor_proprio
    if not tem_valor_proprio(loja.id, "financiamento.taxa_mensal"):
        return False, "Sem a taxa da loja: o assistente não simula parcelas."
    return True, f"{float(loja.get('financiamento.taxa_mensal')) * 100:.2f}% ao mês.".replace(".", ",", 1)


# M7 IM: a ordem dos passos (o Resumo mostra). Fazer fora de ordem trava: o canal só fica verde com o
# token no cofre, e o token só entra depois de ligar o canal; o número do chat vem do bot de avisos.
ORDEM_DOS_PASSOS = (
    "Criar a loja (botão Nova loja).",
    "Configuração > Identidade, Atendimento (horário da equipe) e Financiamento (taxa).",
    "Configuração > Equipe: cadastrar as pessoas, \"Descobrir o número do Telegram\" e o link de senha.",
    "Estoque e fotos; Conhecimento (e atualizar a consulta).",
    "Configuração > Canais: ligar o canal e \"Colar o token\" (o bot liga sozinho em até 1 minuto).",
    "Configuração > Canais: números de teste (\"Descobrir o número do Telegram\").",
    "Configuração > Plano e limites: módulos e limite mensal.",
    "Teste de conversa completo e plano confirmado em contrato (marcar aqui).",
    "Colocar no ar. O envio real das mensagens automáticas depende também da chave geral do servidor.",
)


def _marcados(loja_id: int) -> dict[str, dict]:
    conexao = conectar()
    try:
        linhas = conexao.execute(
            "SELECT item, marcado_por, marcado_em, observacao FROM checklist_implantacao "
            "WHERE loja_id = ?", (loja_id,)).fetchall()
    finally:
        conexao.close()
    return {l["item"]: dict(l) for l in linhas}


def checklist(loja_id) -> list[dict]:
    """Os itens na ordem da tela, cada um dizendo se está feito.
    marcado_em vem em UTC (formato do banco); a tela converte."""
    loja_id = exigir_loja(loja_id)
    loja = carregar_loja(loja_id)
    automaticos = _automaticos(loja)
    marcados = _marcados(loja_id)
    from app.config_tela import chaves_a_confirmar
    taxa_trava = _taxa_a_confirmar(loja, chaves_a_confirmar(loja))
    saida = []
    for item in ITENS:
        nivel = OBRIGATORIO if item.chave == "taxa_financiamento" and taxa_trava else item.nivel
        marca = marcados.get(item.chave) if item.como == MANUAL else None
        if item.como == MANUAL:
            feito, detalhe = marca is not None, ""
        else:
            feito, detalhe = automaticos[item.chave]
        saida.append({
            "chave": item.chave, "rotulo": item.rotulo, "como": item.como,
            "nivel": nivel, "nivel_rotulo": ROTULOS_NIVEL[nivel],
            "ajuda": item.ajuda, "feito": bool(feito), "detalhe": detalhe,
            "marcado_por": marca["marcado_por"] if marca else None,
            "marcado_em": marca["marcado_em"] if marca else None,
            "observacao": marca["observacao"] if marca else None,
        })
    return saida


def faltando_para_o_ar(loja_id) -> list[str]:
    """Rótulos dos itens obrigatórios que ainda não estão feitos."""
    return [i["rotulo"] for i in checklist(loja_id)
            if i["nivel"] == OBRIGATORIO and not i["feito"]]


def pode_colocar_no_ar(loja_id) -> bool:
    return not faltando_para_o_ar(loja_id)


def _item_manual(item) -> Item:
    achado = _POR_CHAVE.get(item)
    if achado is None:
        raise ItemInvalido(f"O item '{item}' não existe no checklist.")
    if achado.como != MANUAL:
        raise ItemInvalido(f"'{achado.rotulo}' é conferido sozinho pelo sistema.")
    return achado


def marcar_item(loja_id, item, observacao="", agora=None) -> bool:
    """Só o operador. True se marcou; False se já estava marcado (nada gravado)."""
    loja_id = exigir_loja(loja_id)
    ator = _exigir_operador(loja_id, "Só o operador marca itens do checklist.")
    _item_manual(item)
    texto = " ".join(str(observacao or "").split())
    if len(texto) > MAX_OBSERVACAO:
        raise ItemInvalido(f"Observação com mais de {MAX_OBSERVACAO} caracteres.")
    from app.registro import registrar          # aqui dentro: evita import circular
    momento = para_banco(agora or agora_utc())
    conexao = conectar()
    try:
        if not conexao.execute("SELECT 1 FROM lojas WHERE id = ?", (loja_id,)).fetchone():
            raise LojaNaoEncontrada(f"Loja {loja_id} não existe.")
        cursor = conexao.execute(
            "INSERT INTO checklist_implantacao (loja_id, item, marcado_por, marcado_em, observacao) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT (loja_id, item) DO NOTHING",
            (loja_id, item, ator.pessoa, momento, texto or None))
        if cursor.rowcount == 0:
            return False                         # já estava marcado
        registrar("marcar_item_implantacao", loja_id, None,
                  {"item": item, "observacao": texto or None},
                  conexao=conexao, alvo=f"item:{item}", agora=agora)
        conexao.commit()
    finally:
        conexao.close()
    return True


def desmarcar_item(loja_id, item, agora=None) -> bool:
    """Só o operador. True se desmarcou; False se não estava marcado."""
    loja_id = exigir_loja(loja_id)
    _exigir_operador(loja_id, "Só o operador desmarca itens do checklist.")
    _item_manual(item)
    from app.registro import registrar          # aqui dentro: evita import circular
    conexao = conectar()
    try:
        linha = conexao.execute(
            "SELECT marcado_por, marcado_em, observacao FROM checklist_implantacao "
            "WHERE loja_id = ? AND item = ?", (loja_id, item)).fetchone()
        if linha is None:
            return False
        conexao.execute("DELETE FROM checklist_implantacao WHERE loja_id = ? AND item = ?",
                        (loja_id, item))
        registrar("desmarcar_item_implantacao", loja_id,
                  {"item": item, "marcado_por": linha["marcado_por"],
                   "marcado_em": linha["marcado_em"], "observacao": linha["observacao"]},
                  {"item": item}, conexao=conexao, alvo=f"item:{item}", agora=agora)
        conexao.commit()
    finally:
        conexao.close()
    return True


COMO_EXPERIENCIA, COMO_CLIENTE = "experiencia", "cliente"
COMO_NO_AR = (COMO_EXPERIENCIA, COMO_CLIENTE)


def opcoes_no_ar(loja) -> list[dict]:
    """M10 (OB2): as duas escolhas do "Colocar no ar", com o texto pronto para a tela."""
    dias = int(loja.get("experiencia.dias_padrao") or 14)
    return [{"valor": COMO_EXPERIENCIA, "rotulo": f"Começar a experiência de {dias} dias",
             "ajuda": f"A loja entra no ar e a experiência começa hoje ({dias} dias). Depois: converter em cliente, "
                      "prorrogar ou encerrar."},
            {"valor": COMO_CLIENTE, "rotulo": "Já como cliente",
             "ajuda": "A loja entra no ar já como cliente, sem experiência."}]


def colocar_no_ar(loja_id, nome_digitado, agora=None, como: str | None = None) -> bool:
    """Só o operador, com o nome da loja digitado e TODOS os obrigatórios feitos.
    True se colocou; False se a loja já estava no ar.
    M10 (OB2): como = "experiencia" (entra no ar e a experiência começa hoje, os dois no Registro) ou "cliente".
    Sem 'como' (Streamlit, D3): como antes, só entra no ar."""
    loja_id = exigir_loja(loja_id)
    _exigir_operador(loja_id, "Só o operador coloca a loja no ar.")
    loja = carregar_loja(loja_id)
    digitado = " ".join(str(nome_digitado or "").split()).casefold()
    if digitado != " ".join(loja.nome.split()).casefold():
        raise ConfirmacaoErrada("O nome digitado não é o nome da loja. Nada foi mudado.")
    if esta_no_ar(loja_id):
        return False
    if como is not None and como not in COMO_NO_AR:
        raise ConfirmacaoErrada("Escolha: começar a experiência ou já como cliente. Nada foi mudado.")
    faltando = faltando_para_o_ar(loja_id)
    if faltando:
        raise ChecklistIncompleto(faltando)
    if como == COMO_EXPERIENCIA:
        # confere ANTES de entrar no ar o que faria a experiência ser recusada (a loja não fica no ar pela metade)
        from app import experiencia
        if loja.get("modo_sombra"):
            raise experiencia.ExperienciaInvalida(
                "Desligue o modo sombra antes: na experiência o assistente responde de verdade. Nada foi mudado.")
        if experiencia.em_experiencia(loja_id):
            raise experiencia.ExperienciaInvalida("Esta loja já está em experiência. Nada foi mudado.")
    mudou = _colocar_no_ar_no_estado(loja_id, agora=agora, como=como)
    if mudou and como == COMO_EXPERIENCIA:
        from app import experiencia
        experiencia.iniciar(loja_id, agora=agora)
    return mudou
