"""
Como cada variável da loja aparece na tela (Etapa 1, item 1.8; separação de painel).

Separado do Streamlit para dar para testar a conversão
"valor da tela" <-> "valor da configuração" sem abrir o painel.
Regras (testes cobram):
  - toda chave de EDITAVEIS (app/lojas.py) tem um Campo aqui;
  - os Campos com dono="operador" são exatamente CHAVES_DO_OPERADOR.

S4a (Fase 3): a Configuração do operador é organizada por ASSUNTO
(ASSUNTOS, GRUPOS_DO_ASSUNTO, campos_do_assunto). O DONO do campo continua
aqui e continua valendo no salvar_config; ele só deixa de organizar a tela.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.lojas import MODULOS, PADROES, SEM_CONFIRMAR_VAZIO, Loja, pendentes

DIAS = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")
DONOS = ("cliente", "operador")

GRUPOS = ("Identidade", "Atendimento", "Módulos", "Envios", "Handoff", "Financiamento",
          "Remarketing", "Pós-venda", "Instagram", "Custos", "Dados", "Experiência")

NOTAS_GRUPO = {
    "Módulos": "É o plano contratado. Agendamento e fotos já ligam e desligam as ferramentas "
               "do agente. WhatsApp, Instagram, remarketing e pós-venda valem na etapa de cada um.",
    "Envios": "Desligado = TESTE: o sistema faz tudo, menos enviar. Ligado = envio real, mas só "
              "se a chave geral do servidor (.env) também estiver ligada. Loja nova começa em teste.",
    "Remarketing": "Pode configurar desde já. Os envios começam na Etapa 2.",
    "Pós-venda": "Pode configurar desde já. O pós-venda começa na Etapa 2.",
    "Instagram": "Pode configurar desde já. O Instagram chega na Etapa 3.",
    "Custos": "Teto de gasto com IA por dia e limite de respostas por cliente. Ao chegar no teto, o assistente "
              "para de responder até a virada do dia e o operador é avisado.",
    "Dados": "Prazo de guarda das conversas, a definir com o advogado.",
    "Experiência": "Durante o período de experiência a loja atende clientes reais. Aqui fica o que pode sair "
                   "sozinho nesse período. Só o operador altera.",
}

ROTULO_OPCAO = {
    "pedido_ou_vendedor": "Quando o cliente pedir ou o vendedor for chamado",   # IG3
    "nunca": "Nunca",
    "conversar": "Continua conversando",
    "esperar": "Manda uma mensagem de espera e fica quieto",
    "meio_termo": "Meio-termo: segue em assuntos simples, recusa preço e crédito",
    "sim": "Sim", "nao": "Não",
    "nao_informado": "Não informado (o assistente diz que vai confirmar e chama a equipe)",
}

MODULOS_SEM_TELA = ("whatsapp",)
_ROTULO_MODULO = {
    "whatsapp": "WhatsApp", "instagram": "Instagram",
    "agendamento": "Agendamento de visita e test-drive", "fotos": "Envio de fotos",
    "remarketing": "Remarketing", "pos_venda": "Pós-venda",
    "estoque": "Aba Estoque no painel da loja",
}


@dataclass(frozen=True)
class Campo:
    chave: str
    rotulo: str
    tipo: str       # texto, texto_longo, inteiro, decimal, percentual, sim_nao, horario, dias,
                    # opcao, lista_numeros, lista_palavras, todos_ou_lista,
                    # inteiro_opcional, decimal_opcional
    grupo: str
    ajuda: str = ""
    opcoes: tuple = ()
    dono: str = "cliente"   # quem edita: "cliente" ou "operador"
    # OPa: o padrão do produto NÃO vale sem a loja informar (ex.: a taxa da simulação: sem taxa da loja, o
    # assistente não simula). A tela mostra o campo vazio, com o padrão só como exemplo apagado; vazio ao salvar
    # = "ainda não informado" (não grava nem confirma o padrão).
    so_da_loja: bool = False


CAMPOS: tuple[Campo, ...] = (
    Campo("nome_agente", "Nome do agente", "texto", "Identidade"),
    Campo("cidade", "Cidade", "texto", "Identidade"),
    Campo("endereco", "Endereço da loja", "texto", "Identidade",
          "Rua, número e bairro. O assistente só informa o endereço escrito aqui."),
    Campo("aceita_troca", "Aceita carro na troca?", "opcao", "Identidade",
          "O assistente só diz que a loja aceita troca se aqui estiver Sim.",
          ("sim", "nao", "nao_informado")),
    Campo("tom", "Tom de voz", "texto_longo", "Identidade",
          "Como o agente fala, ex.: 'simples, cordial e direto'."),
    Campo("fuso", "Fuso horário", "texto", "Identidade",
          'Ex.: "America/Recife", "America/Sao_Paulo".'),
    Campo("atendimento.horario_humano", "Horário do atendimento humano", "horario",
          "Atendimento", 'Formato "09:00-18:00". É o horário da EQUIPE (vendedores): os avisos de chamado '
          "contam só dentro dele. O assistente atende 24 h, todos os dias."),         # M7 IM
    Campo("atendimento.dias_humano", "Dias do atendimento humano", "dias", "Atendimento"),
    Campo("atendimento.horario_semana", "Horário de cada dia", "semana", "Atendimento",
          'Ex.: "Seg 08:00-18:00; Ter 08:00-18:00; Qua 08:00-18:00; Qui 08:00-18:00; '
          'Sex 08:00-18:00; Sáb 08:00-13:00". Dia que não aparece fica fechado. '
          'Preenchido, vale no lugar do horário e dos dias acima. Expediente que passa '
          'da meia-noite não é aceito.'),
    Campo("atendimento.debounce_s", "Espera para juntar mensagens seguidas (segundos)",
          "decimal", "Atendimento",
          "De 2 a 20 segundos (padrão 8). O assistente espera este tempo sem mensagem nova antes de "
          "responder, para juntar uma rajada numa resposta só."),
    Campo("atendimento.aguardando_vendedor", "O que o agente faz enquanto espera o vendedor",
          "opcao", "Atendimento",
            "Vale na próxima mensagem do cliente que estiver esperando o vendedor.",
          ("conversar", "esperar", "meio_termo")),
    # OC3 (Maratona 8): "modulos.whatsapp" saiu da tela: nenhum código lia (o WhatsApp liga e desliga
    # pelo canal da loja). A chave continua aceita em app/lojas.py (configurações antigas gravadas).
    *(Campo(f"modulos.{m}", _ROTULO_MODULO[m], "sim_nao", "Módulos", dono="operador")
      for m in MODULOS if m not in MODULOS_SEM_TELA),
    Campo("modo_sombra", "Modo sombra: o assistente só sugere, não envia nada", "sim_nao", "Envios",
          "Ligado: o assistente lê as mensagens e guarda a resposta que daria, mas não manda nada ao "
          "cliente (nem retomada, pós-venda ou fotos). As sugestões somem depois de 30 dias.",
          dono="operador"),
    Campo("envio_real.remarketing", "Retomadas: envio real", "sim_nao", "Envios",
          "Desligado: só simula e mostra na tela o que sairia.", dono="operador"),
    Campo("envio_real.pos_venda", "Pós-venda: envio real", "sim_nao", "Envios",
          "Desligado: só simula e mostra na tela o que sairia.", dono="operador"),
    Campo("envio_real.reativacao", "Reativação da base: envio real", "sim_nao", "Envios",
          "Desligado: só simula e mostra na tela o que sairia.", dono="operador"),
    Campo("handoff.reaviso_min", "Minutos até o re-aviso ao vendedor", "inteiro", "Handoff",
          "Já define a cor amarela da fila."),
    Campo("handoff.gestor_min", "Minutos até avisar o gerente", "inteiro", "Handoff",
          "Já define a cor vermelha da fila."),
    Campo("handoff.fechar_parado_h", "Horas até fechar um chamado parado", "inteiro", "Handoff",
          "Chamado sem nenhuma mensagem (cliente, vendedor ou assistente) por este tempo fecha sozinho, "
          "o gestor é avisado e o cliente volta às retomadas. Padrão 48.", dono="operador"),
    Campo("handoff.assumido_reaviso_min", "Minutos até lembrar o vendedor (cliente sem resposta)", "inteiro",
          "Handoff", "Com um vendedor na conversa, o cliente escreveu e ninguém respondeu: o vendedor recebe "
          "um lembrete depois destes minutos do horário da equipe. Padrão 10.", dono="operador"),
    Campo("handoff.assumido_gestor_min", "Minutos até avisar o gerente (cliente sem resposta)", "inteiro",
          "Handoff", "Mesma situação: o gestor é avisado depois destes minutos. Padrão 20.", dono="operador"),
    Campo("handoff.assumido_leo_volta_min", "Minutos até o assistente responder o básico", "inteiro",
          "Handoff", "Mesma situação: depois destes minutos (ou na hora, fora do horário da equipe) o "
          "assistente responde só o básico e passa para quem está cuidando. A conversa continua com o "
          "vendedor. Padrão 30.", dono="operador"),
    Campo("financiamento.taxa_mensal", "Taxa da simulação", "percentual", "Financiamento",
          "Usada nas simulações do agente. Entre 0,1% e 6% ao mês. Sem a taxa salva pela loja, o "
          "assistente não simula: passa o pedido para a equipe.", so_da_loja=True),
    Campo("financiamento.entrada_minima_pct", "Entrada mínima (% do valor do carro)", "inteiro_opcional",
          "Financiamento", "Opcional, de 0 a 90. Abaixo dela, o assistente avisa o cliente na simulação. "
          "Vazio = sem mínimo."),
    Campo("financiamento.prazo_maximo_meses", "Prazo máximo (meses)", "inteiro_opcional", "Financiamento",
          "Opcional. O assistente não simula prazo maior. Vazio = sem limite."),
    Campo("remarketing.cutucada_min", "Minutos até a cutucada", "inteiro", "Remarketing",
          "Depois da última fala do Léo sem resposta, a qualquer hora, só dentro da janela de 24 h. "
          "Entre 1 e 60.", dono="operador"),
    Campo("remarketing.primeiro_toque_h", "Horas até o 1º toque", "inteiro", "Remarketing",
          "Contadas da cutucada (ou da última fala do Léo). Entre 1 e 72.", dono="operador"),
    Campo("remarketing.faixa_inicio", "1º toque: começa a partir de (hora)", "inteiro", "Remarketing",
          "Vale todos os dias, sem depender do horário da loja nem do horário de envio. Padrão 9.",
          dono="operador"),
    Campo("remarketing.faixa_fim", "1º toque: não começa a partir de (hora)", "inteiro", "Remarketing",
          "Padrão 20: depois das 20:00, fica para as 09:00 seguintes.", dono="operador"),
    Campo("remarketing.max_toques_30d", "Máximo de retomadas por cliente em 30 dias", "inteiro", "Remarketing",
          "Cliente que responde recomeça as retomadas; este é o freio. Cutucadas não contam. Entre 1 e 30.",
          dono="operador"),
    Campo("remarketing.intervalos_h", "Intervalos entre toques (horas)", "lista_numeros",
          "Remarketing", 'Separados por vírgula: o 2º e o 3º números são as horas até o 2º e o 3º toques '
          '(padrão "48, 48, 120"; o 1º toque usa o campo próprio). Cada um com no mínimo 24.', dono="operador"),
    Campo("remarketing.max_toques", "Máximo de toques por cliente", "inteiro", "Remarketing",
          "No máximo 3 (regra do produto)."),
    # Correções 1 (B6): os dois horários valem no código, para mensagens diferentes (app/elegibilidade.py): o 1º
    # toque usa a faixa acima (todo dia); este vale para o 2º e o 3º toques, o pós-venda, a reativação e a régua,
    # cortado pelo horário da loja. Só os rótulos ficaram claros; o comportamento não mudou.
    Campo("remarketing.horario_envio", "Horário de envio (2º e 3º toques, pós-venda e reativação)", "horario",
          "Remarketing", "Entre 08:00 e 21:00. Vale só nos dias de envio e dentro do horário da loja. O 1º toque "
          "não usa este campo: usa a faixa própria acima."),
    Campo("remarketing.dias_envio", "Dias de envio (2º e 3º toques, pós-venda e reativação)", "dias", "Remarketing"),
    Campo("remarketing.limite_mensal", "Limite mensal de envios", "inteiro_opcional",
"Remarketing", "Do contrato. Vazio enquanto não estiver definido.", dono="operador"),
    Campo("remarketing.max_por_dia", "Limite diário do remarketing", "inteiro", "Remarketing",
          "Quantos contatos de retomada podem sair por dia (dia da loja). 0 = não envia.", dono="operador"),
    Campo("remarketing.limite_diario_reativacao", "Limite diário da reativação da base",
          "inteiro", "Remarketing", "Quantas mensagens de reativação podem sair por dia (dia da "
          "loja). Suba aos poucos. 0 = não envia.", dono="operador"),
    Campo("remarketing.carencia_dias", "Dias sem retomada depois do atendimento", "inteiro",
          "Remarketing", "Conta do dia em que o vendedor atendeu ou a visita foi marcada. "
          "0 = sem pausa.", dono="operador"),
    Campo("pos_venda.revisao_meses", "Revisão: a cada quantos meses", "inteiro", "Pós-venda"),
    Campo("pos_venda.troca_avista_meses", "Reabordar troca (compra à vista) após quantos meses",
          "inteiro", "Pós-venda"),
    Campo("pos_venda.troca_financiado_meses_restantes",
          "Reabordar troca (financiada) quando faltarem quantos meses", "inteiro", "Pós-venda"),
    Campo("instagram.responder_comentarios", "Responder comentários com mensagem privada",
          "sim_nao", "Instagram"),
    Campo("instagram.palavras_comentario", "Palavras que disparam a resposta",
          "lista_palavras", "Instagram", "Separadas por vírgula."),
    Campo("instagram.posts_comentario", "Posts que valem", "todos_ou_lista", "Instagram",
          '"todos" ou os ids dos posts separados por vírgula.'),
    Campo("instagram.resposta_publica", "Responder também em público", "sim_nao", "Instagram"),
    Campo("instagram.limite_private_replies_h", "Limite de respostas privadas por hora",
          "inteiro", "Instagram", "Limite de uso do plano.", dono="operador"),
    Campo("instagram.texto_private_reply", "Texto da resposta privada", "texto_longo", "Instagram"),
    Campo("instagram.texto_comentario_item", "Resposta privada quando o post é de um carro disponível "
          "({item} vira o carro)", "texto_longo", "Instagram"),
    Campo("instagram.texto_comentario_vendido", "Resposta privada quando o carro do post já foi vendido",
          "texto_longo", "Instagram"),
    Campo("instagram.texto_resposta_publica", "Resposta pública no comentário (curta, sem preço)",
          "texto", "Instagram"),
    Campo("instagram.comentarios_prazo_dias", "Responder comentários de até quantos dias", "inteiro",
          "Instagram"),
    Campo("instagram.oferecer_whatsapp", "Oferecer o WhatsApp no Instagram", "opcao", "Instagram",
          "O assistente manda o link do WhatsApp da loja quando o cliente pede ou quando chama o vendedor.",
          ("pedido_ou_vendedor", "nunca")),
    Campo("instagram.whatsapp_da_loja", "WhatsApp da loja (para o link)", "texto", "Instagram"),
    Campo("instagram.prazo_mesmo_cliente_dias", "Juntar Instagram e WhatsApp do mesmo cliente por até "
          "quantos dias", "inteiro", "Instagram"),
    Campo("custos.teto_diario_llm", "Teto diário de gasto com IA (US$)",
          "decimal", "Custos", "Ao chegar nele, o assistente para de responder nesta loja até a virada do dia "
          "(responde uma mensagem fixa) e as mensagens automáticas pausam. O operador é avisado.",
          dono="operador"),
    Campo("custos.respostas_cliente_hora", "Respostas do assistente por cliente, por hora", "inteiro", "Custos",
          "Passou disso, o cliente recebe uma mensagem fixa, a equipe ganha um chamado e o assistente só volta "
          "a responder esse cliente quando a hora virar.", dono="operador"),
    Campo("custos.respostas_cliente_dia", "Respostas do assistente por cliente, por dia", "inteiro", "Custos",
          "O mesmo limite, contado no dia da loja.", dono="operador"),
    Campo("custos.respostas_equipe_dia", "Respostas do assistente por pessoa da equipe, por dia", "inteiro",
          "Custos", "Quantas respostas o assistente dá, no dia da loja, a cada pessoa da equipe que conversa com ele "
          "(estoque, horário, regras da loja). Passou disso, a pessoa recebe uma mensagem fixa até o dia virar.",
          dono="operador"),
    Campo("experiencia.dias_padrao", "Dias da experiência", "inteiro", "Experiência",
          "Quantos dias vale o período de experiência quando ele começa. Entre 1 e 90.", dono="operador"),
    Campo("experiencia.cutucada", "Cutucada durante a experiência", "sim_nao", "Experiência",
          "A mensagem curta minutos depois da última fala do assistente sem resposta.", dono="operador"),
    Campo("experiencia.primeiro_toque", "1º toque durante a experiência", "sim_nao", "Experiência",
          dono="operador"),
    Campo("experiencia.demais_toques", "2º e 3º toques durante a experiência", "sim_nao", "Experiência",
          dono="operador"),
    Campo("experiencia.reativacao", "Reativação da base durante a experiência", "sim_nao", "Experiência",
          dono="operador"),
    Campo("experiencia.pos_venda", "Pós-venda durante a experiência", "sim_nao", "Experiência", dono="operador"),
    Campo("dados.retencao_dias", "Guardar conversas por quantos dias", "inteiro_opcional",
          "Dados", "Desligado até o prazo ser definido em contrato. Preenchido (30 a 3650), o "
          "relógio apaga as conversas e os dados de clientes sem nenhuma mensagem há mais dias que "
          "isso; vendas, resultados e custos ficam, sem o nome do cliente.")
)

ROTULO = {c.chave: c.rotulo for c in CAMPOS}
_POR_CHAVE = {c.chave: c for c in CAMPOS}


def campo(chave: str) -> Campo:
    return _POR_CHAVE[chave]


def campos_do(dono: str) -> list[Campo]:
    """Campos que um painel mostra: 'cliente' (Configuração) ou 'operador' (Plano e limites)."""
    if dono not in DONOS:
        raise ValueError(f"dono '{dono}' não existe")
    return [c for c in CAMPOS if c.dono == dono]


def grupos_do(dono: str) -> list[str]:
    """Só os grupos que têm ao menos um campo daquele dono (sem aba vazia)."""
    presentes = {c.grupo for c in campos_do(dono)}
    return [g for g in GRUPOS if g in presentes]


# ---------------------------------------------------------------------
# M10 (OB1, decisão do Samuel e do analista, 08/12/2026): cada campo tem um NÍVEL, que diz quando ele aparece.
#   essencial   : o que toda loja precisa para entrar no ar. A implantação guiada mostra só estes.
#   quando_pede : o que muda quando a loja pede. Sem a marca "a confirmar"; toda mudança vai ao Registro
#                 (config_historico) e tem Desfazer.
#   avancado    : decisão de produto. Na tela fica fechado, com aviso; valor diferente do padrão mostra
#                 "Personalizado" e o botão "Voltar ao padrão do produto".
# Esta é a ÚNICA lista: mudar um campo de nível = trocar uma palavra aqui. Um teste confere que todo campo
# tem nível. Nenhum campo sai do código; o ajuste por loja continua igual (salvar_config).
# ---------------------------------------------------------------------
ESSENCIAL, QUANDO_PEDE, AVANCADO = "essencial", "quando_pede", "avancado"
NIVEIS = (ESSENCIAL, QUANDO_PEDE, AVANCADO)
ROTULOS_NIVEL = {ESSENCIAL: "Essencial", QUANDO_PEDE: "Quando a loja pede", AVANCADO: "Avançado"}
AVISO_AVANCADO = "Decisão de produto; mude só com motivo."

NIVEL_DO_CAMPO: dict[str, str] = {
    # --- Identidade
    "nome_agente": ESSENCIAL,
    "cidade": ESSENCIAL,                          # não estava na lista do pedido: vai com o endereço
    "endereco": ESSENCIAL,
    "aceita_troca": QUANDO_PEDE,                  # não estava na lista do pedido
    "tom": QUANDO_PEDE,
    "fuso": ESSENCIAL,                            # não estava na lista do pedido: faz parte do horário
    # --- Atendimento
    "atendimento.horario_humano": ESSENCIAL,
    "atendimento.dias_humano": ESSENCIAL,
    "atendimento.horario_semana": ESSENCIAL,
    "atendimento.debounce_s": AVANCADO,           # juntar mensagens
    "atendimento.aguardando_vendedor": QUANDO_PEDE,   # não estava na lista do pedido
    # --- Módulos contratados
    "modulos.instagram": ESSENCIAL,
    "modulos.agendamento": ESSENCIAL,
    "modulos.fotos": ESSENCIAL,
    "modulos.remarketing": ESSENCIAL,
    "modulos.pos_venda": ESSENCIAL,
    "modulos.estoque": ESSENCIAL,
    # --- Envios
    "modo_sombra": AVANCADO,
    "envio_real.remarketing": ESSENCIAL,
    "envio_real.pos_venda": ESSENCIAL,
    "envio_real.reativacao": ESSENCIAL,
    # --- Chamado (handoff)
    "handoff.reaviso_min": AVANCADO,              # M10 OB5 (09/12/2026): reaviso do chamado
    "handoff.gestor_min": AVANCADO,               # M10 OB5 (09/12/2026): aviso ao gestor
    "handoff.fechar_parado_h": AVANCADO,
    "handoff.assumido_reaviso_min": AVANCADO,     # vendedor sumido 10
    "handoff.assumido_gestor_min": AVANCADO,      # vendedor sumido 20
    "handoff.assumido_leo_volta_min": AVANCADO,   # vendedor sumido 30
    # --- Financiamento
    "financiamento.taxa_mensal": ESSENCIAL,
    "financiamento.entrada_minima_pct": ESSENCIAL,
    "financiamento.prazo_maximo_meses": ESSENCIAL,
    # --- Retomadas (remarketing)
    "remarketing.cutucada_min": AVANCADO,
    "remarketing.primeiro_toque_h": AVANCADO,
    "remarketing.faixa_inicio": AVANCADO,
    "remarketing.faixa_fim": AVANCADO,
    "remarketing.max_toques_30d": AVANCADO,
    "remarketing.intervalos_h": AVANCADO,         # toques 48/48/120 h
    "remarketing.max_toques": QUANDO_PEDE,        # não estava na lista do pedido
    "remarketing.horario_envio": QUANDO_PEDE,
    "remarketing.dias_envio": QUANDO_PEDE,
    "remarketing.limite_mensal": ESSENCIAL,
    "remarketing.max_por_dia": AVANCADO,
    "remarketing.limite_diario_reativacao": AVANCADO,
    "remarketing.carencia_dias": QUANDO_PEDE,
    # --- Pós-venda
    "pos_venda.revisao_meses": QUANDO_PEDE,
    "pos_venda.troca_avista_meses": AVANCADO,     # reabordar troca 12 meses
    "pos_venda.troca_financiado_meses_restantes": AVANCADO,   # não estava na lista: par do de cima
    # --- Instagram
    "instagram.responder_comentarios": QUANDO_PEDE,   # não estava na lista do pedido
    "instagram.palavras_comentario": QUANDO_PEDE,
    "instagram.posts_comentario": QUANDO_PEDE,        # não estava na lista do pedido
    "instagram.resposta_publica": QUANDO_PEDE,        # não estava na lista do pedido
    "instagram.limite_private_replies_h": AVANCADO,   # não estava na lista do pedido (limite da Meta)
    "instagram.texto_private_reply": QUANDO_PEDE,     # não estava na lista do pedido
    "instagram.texto_comentario_item": QUANDO_PEDE,   # não estava na lista do pedido
    "instagram.texto_comentario_vendido": QUANDO_PEDE,    # não estava na lista do pedido
    "instagram.texto_resposta_publica": QUANDO_PEDE,  # não estava na lista do pedido
    "instagram.comentarios_prazo_dias": QUANDO_PEDE,  # não estava na lista do pedido
    "instagram.oferecer_whatsapp": QUANDO_PEDE,       # não estava na lista do pedido
    "instagram.whatsapp_da_loja": QUANDO_PEDE,        # não estava na lista do pedido
    "instagram.prazo_mesmo_cliente_dias": AVANCADO,   # não estava na lista do pedido (regra do "mesmo cliente")
    # --- Custos, Dados
    "custos.teto_diario_llm": AVANCADO,           # M10 OB5 (09/12/2026): teto diário de IA
    "custos.respostas_cliente_hora": AVANCADO,    # SE6: limite por cliente (30 por hora)
    "custos.respostas_cliente_dia": AVANCADO,     # SE6: limite por cliente (100 por dia)
    "custos.respostas_equipe_dia": AVANCADO,      # Correções 1 (A4): assistente da equipe (50 por dia)
    "dados.retencao_dias": AVANCADO,              # M10 OB5 (09/12/2026): retenção de dados
    # --- Experiência
    "experiencia.dias_padrao": ESSENCIAL,
    "experiencia.cutucada": QUANDO_PEDE,          # não estava na lista do pedido
    "experiencia.primeiro_toque": QUANDO_PEDE,    # não estava na lista do pedido
    "experiencia.demais_toques": QUANDO_PEDE,     # não estava na lista do pedido
    "experiencia.reativacao": QUANDO_PEDE,        # não estava na lista do pedido
    "experiencia.pos_venda": QUANDO_PEDE,         # não estava na lista do pedido
}

# A marca "a confirmar" só vale nestes campos (horário, endereço e taxa). "Colocar no ar" fica travado enquanto
# horário ou endereço estiverem "a confirmar", e a taxa também, se a loja simula (taxa informada).
CHAVES_COM_SELO = ("endereco", "atendimento.horario_humano", "atendimento.dias_humano",
                   "atendimento.horario_semana", "financiamento.taxa_mensal")


def nivel(chave: str) -> str:
    return NIVEL_DO_CAMPO[campo(chave).chave]


def chaves_a_confirmar(loja: Loja) -> set[str]:
    """As chaves que mostram a marca "a confirmar" (só horário, endereço e taxa, ainda não confirmados).
    A taxa que a loja nunca informou não conta: sem taxa o assistente não simula, não há o que confirmar."""
    faltam = set(pendentes(loja)) & set(CHAVES_COM_SELO)
    taxa = campo("financiamento.taxa_mensal")
    if taxa.chave in faltam and not informado_pela_loja(loja, taxa):
        faltam.discard(taxa.chave)
    return faltam


def personalizado(loja: Loja, c: Campo) -> bool:
    """O valor da loja é diferente do padrão do produto (a etiqueta "Personalizado" dos campos avançados)."""
    try:
        return loja.get(c.chave) != padrao(c)
    except KeyError:
        return False


# ---------------------------------------------------------------------
# S4a (Fase 3): Configuração por ASSUNTO, no painel do operador.
# Mapa: assunto -> grupos inteiros, mais alguns campos avulsos. Os avulsos
# existem porque a regra do Plano Mestre separa campos DENTRO do mesmo
# grupo: limites vão para "Plano e limites"; intervalos e réguas vão para
# "Mensagens automáticas" (S6). O que ainda não tem assunto fica "A decidir"
# (pergunta ao analista) e continua nas telas antigas.
# ---------------------------------------------------------------------
ASSUNTOS = ("Identidade", "Atendimento", "Equipe", "Handoff", "Financiamento",
            "Conhecimento", "Estoque", "Canais", "Plano e limites")
PLANO_E_LIMITES = "Plano e limites"
MENSAGENS_AUTOMATICAS = "Mensagens automáticas"
A_DECIDIR = "A decidir"

GRUPOS_DO_ASSUNTO = {
    "Identidade": ("Identidade",),
    "Atendimento": ("Atendimento",),
    "Handoff": ("Handoff",),
    "Financiamento": ("Financiamento",),
    PLANO_E_LIMITES: ("Módulos", "Custos"),
}
CAMPOS_AVULSOS_DO_ASSUNTO = {
    PLANO_E_LIMITES: ("remarketing.limite_mensal", "remarketing.max_por_dia", "remarketing.limite_diario_reativacao",
                      "remarketing.cutucada_min", "remarketing.primeiro_toque_h",          # RG3b
                      "remarketing.faixa_inicio", "remarketing.faixa_fim", "remarketing.max_toques_30d",
                      "instagram.limite_private_replies_h",
                      "handoff.fechar_parado_h",                                          # M7 (V1): só o operador
                      "handoff.assumido_reaviso_min", "handoff.assumido_gestor_min",       # M7 (V3)
                      "handoff.assumido_leo_volta_min"),
}
GRUPOS_FORA_DA_CONFIGURACAO = {
    "Envios": MENSAGENS_AUTOMATICAS,
    "Remarketing": MENSAGENS_AUTOMATICAS,
    "Pós-venda": MENSAGENS_AUTOMATICAS,
    "Instagram": A_DECIDIR,
    "Dados": A_DECIDIR,
    "Experiência": A_DECIDIR,          # M9 (OP5): fica na tela da experiência
}
CAMPOS_A_DECIDIR = ("remarketing.carencia_dias",)

# Assuntos que já têm campos no S4a (os outros chegam no S4b e no S4c).
ASSUNTOS_COM_CAMPOS = tuple(a for a in ASSUNTOS if a in GRUPOS_DO_ASSUNTO)

NOTAS_ASSUNTO = {
    "Identidade": "Como o assistente se apresenta e fala com os clientes.",
    "Atendimento": "Quando a equipe atende e o que o assistente faz enquanto o cliente "
                   "espera o vendedor.",
    "Handoff": "Quanto tempo esperar antes de avisar o vendedor de novo e antes de chamar "
               "o gerente.",
    "Financiamento": "Taxa usada nas simulações de financiamento que o assistente faz.",
    PLANO_E_LIMITES: "O que a loja contratou e os limites de uso. Só o operador altera.",
}

_CONFIRMAR_CLIENTE = "Confirmado com a loja"        # M10 OB5: um texto só para a caixinha
_CONFIRMAR_CONTRATO = "Confirmado com a loja"


def _exigir_assunto(assunto: str) -> str:
    if assunto not in ASSUNTOS:
        raise ValueError(f"assunto '{assunto}' não existe")
    return assunto


def destino_do_campo(chave: str) -> str:
    """Para onde o campo vai: um assunto da Configuração, 'Mensagens
    automáticas' (S6) ou 'A decidir'. Chave desconhecida: KeyError."""
    c = campo(chave)
    for assunto, chaves in CAMPOS_AVULSOS_DO_ASSUNTO.items():
        if chave in chaves:
            return assunto
    if chave in CAMPOS_A_DECIDIR:
        return A_DECIDIR
    for assunto, grupos in GRUPOS_DO_ASSUNTO.items():
        if c.grupo in grupos:
            return assunto
    return GRUPOS_FORA_DA_CONFIGURACAO[c.grupo]


def grupos_do_assunto(assunto: str) -> list[str]:
    """Grupos inteiros que formam o assunto (na ordem de GRUPOS)."""
    grupos = GRUPOS_DO_ASSUNTO.get(_exigir_assunto(assunto), ())
    return [g for g in GRUPOS if g in grupos]


def campos_do_assunto(assunto: str) -> list[Campo]:
    """Campos de um assunto, SEM filtrar por dono (na ordem de CAMPOS).
    Assunto que ainda não tem campos (Equipe, Canais...) devolve lista vazia."""
    _exigir_assunto(assunto)
    return [c for c in CAMPOS if destino_do_campo(c.chave) == assunto]


def texto_confirmar(assunto: str) -> str:
    _exigir_assunto(assunto)
    return _CONFIRMAR_CONTRATO if assunto == PLANO_E_LIMITES else _CONFIRMAR_CLIENTE


# ---------------------------------------------------------------------
# S10a: o que só existia nas telas antigas ganha lugar no painel novo, sem
# mudar o destino de cada campo (o mapa do S4a continua igual):
#   - "Mensagens automáticas" > Regras: campos de destino Mensagens
#     automáticas, mais a carência (é regra da retomada);
#   - "Configuração" > Outros ajustes: o resto do "A decidir" (Instagram e
#     prazo de guarda das conversas).
# Um teste confere que todo campo aparece em exatamente um lugar.
# ---------------------------------------------------------------------
REGRAS_DAS_MENSAGENS = "Regras das mensagens"
OUTROS_AJUSTES = "Outros ajustes"


def campos_das_regras() -> list[Campo]:
    """Mensagens automáticas > Regras (na ordem de CAMPOS)."""
    return [c for c in CAMPOS if destino_do_campo(c.chave) == MENSAGENS_AUTOMATICAS
            or c.chave in CAMPOS_A_DECIDIR]


def campos_de_outros_ajustes() -> list[Campo]:
    """Configuração > Outros ajustes (na ordem de CAMPOS)."""
    return [c for c in CAMPOS if destino_do_campo(c.chave) == A_DECIDIR
            and c.chave not in CAMPOS_A_DECIDIR]


_DIA_DA_TELA = {"seg": 0, "ter": 1, "qua": 2, "qui": 3, "sex": 4, "sab": 5, "sáb": 5, "dom": 6}


def semana_para_texto(valor) -> str:
    """{"0": "08:00-18:00", "5": "08:00-13:00"} -> "Seg 08:00-18:00; Sáb 08:00-13:00"."""
    if not isinstance(valor, dict) or not valor:
        return ""
    return "; ".join(f"{DIAS[int(d)]} {valor[d]}" for d in sorted(valor, key=int))


def semana_da_tela(valor):
    """"Seg 08:00-18:00; Sáb 08:00-13:00" -> dict. Vazio = None (vale o horário único).
    A conferência final (formato, meia-noite) é do validador em app/lojas.py."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    saida = {}
    for parte in texto.replace("\n", ";").split(";"):
        pedacos = parte.split()
        if not pedacos:
            continue
        dia = pedacos[0].lower().rstrip(".:")
        if len(pedacos) != 2 or dia not in _DIA_DA_TELA:
            raise ValueError('use "Seg 08:00-18:00; Sáb 08:00-13:00" (dia que não aparece fica fechado)')
        saida[str(_DIA_DA_TELA[dia])] = pedacos[1]
    return saida


def padrao(c: Campo):
    valor = PADROES
    for parte in c.chave.split("."):
        valor = valor[parte]
    return valor


def formatar(c: Campo, valor) -> str:
    """Texto amigável de um valor (usado para mostrar o padrão)."""
    if valor is None:
        return "vazio"
    if c.tipo == "sim_nao":
        return "ligado" if valor else "desligado"
    if c.tipo == "percentual":
        return f"{valor * 100:.2f}% ao mês".replace(".", ",")
    if c.tipo == "dias":
        return ", ".join(DIAS[d] for d in valor)
    if c.tipo in ("lista_numeros", "lista_palavras"):
        return ", ".join(str(v) for v in valor)
    if c.tipo == "todos_ou_lista":
        return valor if isinstance(valor, str) else ", ".join(valor)
    if c.tipo == "semana":
        return semana_para_texto(valor) or "vazio"
    if c.tipo == "opcao":
        return ROTULO_OPCAO.get(valor, str(valor))
    return str(valor) if valor != "" else "vazio"


def para_tela(c: Campo, valor):
    """Valor da configuração -> valor que o widget mostra."""
    if c.tipo == "semana":
        return semana_para_texto(valor)
    if c.tipo == "percentual":
        return round(float(valor) * 100, 4)
    if c.tipo == "dias":
        return [DIAS[d] for d in valor]
    if c.tipo in ("lista_numeros", "lista_palavras"):
        return ", ".join(str(v) for v in valor)
    if c.tipo == "todos_ou_lista":
        return valor if isinstance(valor, str) else ", ".join(valor)
    if c.tipo == "inteiro_opcional":
        return "" if valor is None else str(valor)
    if c.tipo == "decimal_opcional":
        return "" if valor is None else str(valor).replace(".", ",")
    return valor


def _separar(texto) -> list[str]:
    return [p.strip() for p in str(texto).split(",") if p.strip()]


def da_tela(c: Campo, valor):
    """Valor do widget -> valor da configuração. Erro de digitação vira ValueError."""
    t = c.tipo
    if t == "semana":
        return semana_da_tela(valor)
    if t == "percentual":
        return round(float(valor) / 100, 6)
    if t == "dias":
        return [DIAS.index(d) for d in valor]
    if t == "lista_numeros":
        try:
            return [int(p) for p in _separar(valor)]
        except ValueError:
            raise ValueError('use números inteiros separados por vírgula, ex.: "48, 120, 288"')
    if t == "lista_palavras":
        return _separar(valor)
    if t == "todos_ou_lista":
        texto = str(valor).strip()
        return "todos" if texto.lower() == "todos" else _separar(texto)
    if t == "inteiro_opcional":
        texto = str(valor).strip()
        if not texto:
            return None
        try:
            return int(texto)
        except ValueError:
            raise ValueError("use um número inteiro ou deixe vazio")
    if t == "decimal_opcional":
        texto = str(valor).strip().replace(",", ".")
        if not texto:
            return None
        try:
            return float(texto)
        except ValueError:
            raise ValueError("use um número ou deixe vazio")
    if t == "inteiro":
        return int(valor)
    if t == "decimal":
        return float(valor)
    if t == "sim_nao":
        return bool(valor)
    if t in ("texto", "texto_longo", "horario"):
        return str(valor).strip()
    return valor


def _vazio(valor) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def informado_pela_loja(loja: Loja, c: Campo) -> bool:
    """A loja cadastrou este valor (não é só o padrão do produto)?"""
    from app.lojas import tem_valor_proprio
    return tem_valor_proprio(loja.id, c.chave)


def valor_para_tela(loja: Loja, c: Campo):
    """O valor que o formulário mostra. Campo 'so_da_loja' sem valor da loja: vazio (None), nunca o padrão."""
    if c.so_da_loja and not informado_pela_loja(loja, c):
        return None
    return para_tela(c, loja.get(c.chave))


def exemplo(c: Campo) -> str | None:
    """O padrão do produto como exemplo apagado (placeholder) dos campos 'so_da_loja'."""
    if not c.so_da_loja:
        return None
    return formatar(c, padrao(c))


def mudancas_da_tela(loja: Loja, valores: dict, confirmar: bool = False) -> tuple[dict, list[str]]:
    """Compara o que está na tela com a configuração atual.
    Entra em 'mudancas' o que mudou, e também o que ainda estava 'a confirmar'
    quando o usuário marca que o cliente confirmou."""
    faltam = set(pendentes(loja))
    mudancas, erros = {}, []
    for chave, valor_tela in valores.items():
        c = _POR_CHAVE[chave]
        if c.so_da_loja and _vazio(valor_tela):
            # vazio = a loja ainda não informou: não grava o padrão nem tira o "a confirmar"
            if informado_pela_loja(loja, c):
                erros.append(f"{c.rotulo}: preencha o valor (a loja já tinha informado; não dá para deixar vazio)")
            continue
        try:
            novo = da_tela(c, valor_tela)
        except (ValueError, TypeError) as erro:
            erros.append(f"{c.rotulo}: {erro}")
            continue
        if chave in SEM_CONFIRMAR_VAZIO and not str(novo or "").strip() and novo == loja.get(chave):
            continue    # Correções 1 (B7): endereço vazio não é marcado "Confirmado com a loja" (fica a confirmar)
        if novo != loja.get(chave) or (confirmar and chave in faltam):
            mudancas[chave] = novo
    return mudancas, erros


AVISO_TAXA_SEM_CONFIRMAR = ("A taxa de juros foi salva sem marcar \"Confirmado com a loja\". Confira com a loja se "
                            "ela está certa antes de colocar no ar.")
AVISO_ENDERECO_VAZIO = ("O endereço está vazio, então não foi marcado como confirmado com a loja. Escreva o "
                        "endereço para confirmar.")


def aviso_ao_salvar(valores: dict, mudancas: dict, confirmar: bool) -> str | None:
    """Correções 1 (B7): o que foi salvo, mas pede atenção (taxa sem confirmar; endereço vazio não confirmado)."""
    avisos = []
    if "financiamento.taxa_mensal" in mudancas and not confirmar:
        avisos.append(AVISO_TAXA_SEM_CONFIRMAR)
    if confirmar and any(chave in valores and not str(valores[chave] or "").strip() for chave in SEM_CONFIRMAR_VAZIO):
        avisos.append(AVISO_ENDERECO_VAZIO)
    return " ".join(avisos) or None


def traduzir_erro(mensagem: str) -> str:
    """'remarketing.max_toques: ...' -> 'Máximo de toques por cliente: ...'"""
    chave, separador, resto = mensagem.partition(":")
    if separador and chave in ROTULO:
        return f"{ROTULO[chave]}:{resto}"
    return mensagem
