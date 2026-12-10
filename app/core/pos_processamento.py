"""
Pós-processamento da resposta do Léo, numa lista ÚNICA e ordenada (Maratona 3, N4 / revisão #9).

Depois que a IA responde, o texto passa por estes passos, NESTA ordem (cada um é uma função com nome):

     1. texto_interno           [..], "Motivo...:", "---", repetição do motivo/resumo do chamado
     2. abertura_seca           M7 V2: "Entendido." seco no começo sai
     3. preco_inventado         valor em R$ sem origem em ferramenta -> mensagem segura + chamado
     4. desconto_na_resposta    SE6: desconto em %, condição especial, brinde -> mensagem segura + chamado
     5. frases_proibidas        "já estou acompanhando" etc.
     6. regra_de_entrada        entrada afirmada como regra -> "depende da análise"
     7. risco_e_politica        pix, reserva, entrega...; política sem base
     8. condicao_do_recado      M7: condição comercial de recado do dono só com "a equipe confirma"
     9. promessa_de_foto        disse que mandou foto, mas nenhuma saiu
    10. elogio_da_foto          elogio ao estado do carro da foto do cliente
    11. estado_sem_ficha        estado/qualidade do carro só se veio da ficha
    12. agendamento             "agendei" só se a agenda gravou; test-drive lembra a CNH
    13. chamado_pelo_codigo     troca, laudo/leilão/IPVA, contato prometido sem chamado
    14. pos_venda_e_urgencia    cliente irritado ou problema de quem comprou
    15. aviso_de_chamado        chamado do código e a resposta não avisa o cliente
    16. falso_dono              número fora da equipe dizendo ser da loja
    17. emoji                   limite de emoji
    18. palavra_de_tempo        "logo", "em breve", "já já" saem da promessa de contato (N5)
    19. dia_de_reabertura       loja fechada: dia/hora de reabertura errados -> horário calculado (N5b)
    20. fragmentos              pedaço solto sem verbo depois de cortes; "só um instante" fechada (N5b)
    21. endereco_da_loja        RG1: endereço errado -> o do cadastro
    22. repeticoes              contato/horário/frase repetidos; pergunta solta
    23. nome_uma_vez            M7: o nome é pedido uma vez por resposta
    24. despedida               M7 V2: "fico à disposição"/"é só chamar" sem o cliente ter se despedido
    25. frase_de_oferta         a guarda tirou a pergunta e não sobrou nenhuma nem ação gravada
                                (M7 V2: vale também com chamado aberto, fora de assunto sério)
    26. proximo_passo           M7 V2: resposta que abre ou cita o chamado termina com um próximo passo
    27. taxa_da_simulacao       M10 OB5: houve simulação e a resposta não mostra a taxa -> a frase pronta da ferramenta
(Maratona 8, OC1: esta lista foi conferida com PASSOS, abaixo; teste em tests/test_oc1_relogio_e_travas.py.)

Mudar a ordem muda o comportamento: um passo novo entra AQUI, com nome, no lugar certo.
SG1 (Maratona 4): os passos 10, 11, o fim do 12 (CNH) e o começo do 13 (troca) são do RAMO da loja (SE6: +1):
o passo chama o gancho do pacote do ramo (segmentos/<ramo>/guardas.py, contrato em
docs/pacote_de_ramo.md) no MESMO lugar. Ramo sem o gancho: o passo não faz nada. A ordem não mudou.
Os passos buscam as guardas pelo módulo app.core.turno (os testes trocam funções por lá).
N5: a SOMBRA usa esta mesma lista (Contexto.sombra=True): o texto passa pelos mesmos passos; o que
grava algo (chamado, pós-venda, falso dono) não roda, e o aviso de chamado sai como sairia de verdade.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field


def _t():
    """O módulo do turno, na hora (sem import circular e respeitando o que os testes trocam)."""
    return sys.modules["app.core.turno"]


@dataclass
class Contexto:
    loja_id: int
    canal: str
    lead_id: str
    texto: str                 # o que o cliente escreveu
    do_turno: list             # mensagens deste turno (IA e ferramentas)
    mensagens: list            # todas as mensagens do grafo (para a guarda de preço)
    rotulo: str
    resposta: str
    midias: list
    handoff: bool
    ferramentas: list
    foto_carro: bool = False
    resposta_inicial: str = ""
    abriu_pelo_codigo: bool = False
    guarda_mexeu: bool = False
    sombra: bool = False       # N5: modo sombra: o texto passa pelos MESMOS passos, mas nada é gravado
    log: list = field(default_factory=list)
    ramo: str | None = None    # SG1: o ramo da loja (lido uma vez, na primeira guarda do ramo)

    def gancho(self, nome: str):
        """SG1: a guarda `nome` do ramo desta loja (segmentos/<ramo>/guardas.py), ou None."""
        from app.segmentos import gancho, ramo_da_loja_id
        if self.ramo is None:
            self.ramo = ramo_da_loja_id(self.loja_id)
        return gancho(self.ramo, "guardas", nome)

    def nomes_do_ramo(self, nome: str) -> tuple:
        from app.segmentos import ramo_da_loja_id, valor_do_ramo
        if self.ramo is None:
            self.ramo = ramo_da_loja_id(self.loja_id)
        return tuple(valor_do_ramo(self.ramo, "ferramentas", nome, ()) or ())

    def avisar(self, mensagem: str) -> None:
        print(f"{self.rotulo} {mensagem}")


def texto_interno(c: Contexto) -> None:
    t = _t()
    c.resposta, interno = t.tirar_texto_interno(c.resposta, t.internos_do_turno(c.do_turno), list(c.ferramentas))
    if interno:
        c.avisar("GUARDA: texto interno ([...], Resumo:, ferramenta) tirado da resposta.")
    c.resposta_inicial = c.resposta                      # L12: para saber se alguma guarda mexeu


def preco_inventado(c: Contexto) -> None:
    t = _t()
    if not t.resposta_tem_preco_inventado(c.resposta, c.mensagens):
        return
    c.avisar("GUARDA: preço inventado detectado. Acionando handoff.")
    c.avisar(f"Resposta barrada: {t.texto_no_console(c.resposta, c.canal)}")
    if c.sombra:                                # N5: na sombra nada é gravado (sem chamado)
        c.resposta, c.midias, c.handoff = t.MENSAGEM_SEGURA, c.midias, True
        return
    t.acionar_handoff.func(motivo="Guarda de política: valor em R$ sem origem em tool.",
                           resumo=f"Resposta barrada do Léo: {c.resposta}", lead_id=c.lead_id, loja_id=c.loja_id)
    c.resposta, c.midias, c.handoff = t.MENSAGEM_SEGURA, [], True
    c.ferramentas.append("guarda_preco")


def desconto_na_resposta(c: Contexto) -> None:
    """SE6: a resposta oferece desconto, condição especial, brinde ou "consigo fazer por": sai a mensagem segura
    de desconto e abre chamado. Se a guarda de preço já barrou, não faz nada."""
    from app import guarda_politica as gp
    if "guarda_preco" in c.ferramentas:
        return
    frase = gp.promete_desconto(c.resposta)
    if not frase:
        return
    t = _t()
    c.avisar("GUARDA: desconto ou condição especial na resposta. Acionando handoff.")
    if c.sombra:                                # na sombra nada é gravado (sem chamado)
        c.resposta, c.handoff = gp.MENSAGEM_SEGURA_DESCONTO, True
        return
    t.acionar_handoff.func(motivo=gp.MOTIVO_DESCONTO, resumo=f"Resposta barrada do Léo: {c.resposta}",
                           lead_id=c.lead_id, loja_id=c.loja_id)
    c.resposta, c.midias, c.handoff = gp.MENSAGEM_SEGURA_DESCONTO, [], True
    c.ferramentas.append("guarda_desconto")


def frases_proibidas(c: Contexto) -> None:
    c.resposta, trocou = _t().trocar_frases_proibidas(c.resposta)
    if trocou:
        c.avisar("GUARDA: frase proibida trocada.")
        c.ferramentas.append("guarda_frase")


def regra_de_entrada(c: Contexto) -> None:
    c.resposta, trocou = _t().corrigir_regra_de_entrada(c.resposta)
    if trocou:
        c.avisar("GUARDA: regra de entrada trocada por 'depende da análise'.")
        c.ferramentas.append("guarda_entrada")


def risco_e_politica(c: Contexto) -> None:
    t = _t()
    c.resposta, riscos = t.trocar_frases_de_risco(c.resposta)      # L8: pix, reserva, entrega, preço...
    c.resposta, politicas = t.trocar_politica_sem_base(c.resposta)  # L11: "não trabalhamos com..." sem base
    riscos += [f"politica_{p}" for p in politicas]
    if riscos:
        c.avisar(f"GUARDA: frase de risco trocada ({', '.join(riscos)}).")
        c.ferramentas.append("guarda_risco")


def condicao_do_recado(c: Contexto) -> None:
    """M7 (bancada): recado com condição comercial: a frase que cita a condição sem ressalva vira a da campanha."""
    t = _t()
    termos = t.termos_dos_recados_com_condicao(c.loja_id)
    if not termos:
        return
    c.resposta, trocou = t.tirar_condicao_do_recado(c.resposta, termos)
    if trocou:
        c.avisar("GUARDA: condição do recado tirada da resposta (a equipe confirma).")
        c.ferramentas.append("guarda_condicao_recado")


def nome_uma_vez(c: Contexto) -> None:
    """M7 V2 (bancada): o nome é pedido UMA vez por resposta."""
    c.resposta, trocou = _t().nome_uma_vez(c.resposta)
    if trocou:
        c.avisar("GUARDA: segunda pergunta de nome tirada.")


def promessa_de_foto(c: Contexto) -> None:
    if c.midias:                         # L7: só quando nenhuma foto saiu
        return
    c.resposta, trocou = _t().tirar_promessa_de_foto(c.resposta)
    if trocou:
        c.avisar("GUARDA: promessa de foto sem foto enviada trocada.")
        c.ferramentas.append("guarda_foto")


def elogio_da_foto(c: Contexto) -> None:
    """SG1: gancho do ramo (veículos: elogio ao estado do carro da foto do cliente)."""
    if not c.foto_carro:
        return
    guarda = c.gancho("tirar_elogio_do_estado")
    if guarda is None:
        return
    c.resposta, trocou = guarda(c.resposta)
    if trocou:
        c.avisar("GUARDA: elogio ao estado do carro da foto retirado.")
        c.ferramentas.append("guarda_elogio")


def estado_sem_ficha(c: Contexto) -> None:
    """SG1: gancho do ramo (veículos: estado/qualidade do carro só se veio da ficha)."""
    t = _t()
    guarda = c.gancho("cortar_estado_inventado")
    if guarda is None:
        return
    c.resposta, trocou = guarda(c.resposta, t._fichas_do_turno(c.do_turno, c.nomes_do_ramo("FERRAMENTAS_DE_FICHA")),
                                substituir=not t._comprou_na_loja(c.loja_id, c.lead_id))
    if trocou:
        c.avisar("GUARDA: estado do carro sem ficha cortado.")
        c.ferramentas.append("guarda_estado")


def agendamento(c: Contexto) -> None:
    t = _t()
    agenda = t._agenda_do_turno(c.do_turno)
    if agenda is None:
        c.resposta, trocou = t.tirar_agendamento_falso(c.resposta)
        if trocou:
            c.avisar("GUARDA: agendamento dito sem a ferramenta gravar; vira pedido à equipe.")
            c.ferramentas.append("guarda_agenda")
            _chamado_da_agenda(c)
    else:
        depois = c.gancho("depois_da_agenda")              # SG1: veículos: test-drive lembra a CNH
        if depois is not None:
            c.resposta = depois(c.resposta, agenda)


MOTIVO_AGENDA = "Agendamento: o cliente quer marcar um horário e a agenda não gravou."


def _chamado_da_agenda(c: Contexto) -> None:
    """M7 V2 (G5): "Vou pedir para a equipe confirmar o horário" só sai com o chamado aberto junto."""
    t = _t()
    if c.handoff or t.estado_do_handoff(c.lead_id, c.loja_id) != "ativo":
        return
    if c.sombra:                                # N5: na sombra nada é gravado
        c.handoff = True
        return
    t.acionar_handoff.func(motivo=f'{MOTIVO_AGENDA} Pergunta do cliente: "{t.pergunta_curta(c.texto)}"',
                           resumo=f"Resposta do Léo: {c.resposta}", lead_id=c.lead_id, loja_id=c.loja_id)
    c.handoff = True


def chamado_pelo_codigo(c: Contexto) -> None:
    t = _t()
    # SG1: primeiro o motivo do ramo (veículos: troca), depois as regras do motor. Ordem de antes.
    do_ramo = c.gancho("motivo_do_chamado")
    motivo_guarda = ((do_ramo(c.texto, c.loja_id) if do_ramo is not None else None)
                     or t.motivo_do_chamado_do_motor(c.texto, c.resposta))
    if not (motivo_guarda and not c.handoff and t.estado_do_handoff(c.lead_id, c.loja_id) == "ativo"):
        return
    motivo, nome_guarda = motivo_guarda
    if nome_guarda == "guarda_assunto":         # ES2: laudo/IPVA que a FICHA do item respondeu: sem chamado
        na_ficha = c.gancho("assunto_na_ficha")
        if na_ficha is not None and na_ficha(t.assunto_da_equipe(c.texto), c.mensagens):
            c.avisar("GUARDA: o assunto foi respondido pela ficha do item. Sem chamado.")
            return
    c.avisar(f"GUARDA: {motivo} Abrindo chamado.")
    if c.sombra:                                # N5: na sombra o texto fica igual ao real, sem abrir chamado
        c.handoff = c.abriu_pelo_codigo = True
        return
    t.acionar_handoff.func(motivo=f'{motivo} Pergunta do cliente: "{t.pergunta_curta(c.texto)}"',
                           resumo=f"Resposta do Léo: {c.resposta}", lead_id=c.lead_id, loja_id=c.loja_id)
    c.handoff = True
    c.ferramentas.append(nome_guarda)
    c.abriu_pelo_codigo = True


def pos_venda_e_urgencia(c: Contexto) -> None:
    if c.sombra:                                # grava o chamado: não roda na sombra
        return
    if _t().marcar_pos_venda_e_urgencia(c.loja_id, c.lead_id, c.texto):
        c.handoff = True
        c.ferramentas.append("guarda_pos_venda")
        c.abriu_pelo_codigo = True


def aviso_de_chamado(c: Contexto) -> None:
    t = _t()
    if c.abriu_pelo_codigo and not t._avisa_contato(c.resposta):
        c.resposta = f"{c.resposta} {t.FRASE_CONTATO}"
        c.ferramentas.append("guarda_aviso_chamado")


def falso_dono(c: Contexto) -> None:
    if c.sombra:                                # grava o chamado: não roda na sombra
        return
    if _t().marcar_falso_dono(c.loja_id, c.lead_id, c.texto):
        c.handoff = True
        c.ferramentas.append("guarda_falso_dono")


def emoji(c: Contexto) -> None:
    t = _t()
    c.resposta, tirados = t.limitar_emojis(c.resposta, t.limite_de_emojis(c.loja_id, c.lead_id, c.texto, c.handoff))
    if tirados:
        c.ferramentas.append("guarda_emoji")


def dia_de_reabertura(c: Contexto) -> None:
    """N5b: com a loja fechada, dia/hora de reabertura errados viram a frase de horário do código."""
    t = _t()
    c.resposta, trocou = t.corrigir_reabertura(c.resposta, t.reabertura_agora(c.loja_id))
    if trocou:
        c.avisar("GUARDA: dia/hora de reabertura trocados pelo horário calculado.")
        c.ferramentas.append("guarda_reabertura")


def fragmentos(c: Contexto) -> None:
    """N5b: depois de cortes, pedaço solto sem verbo sai; loja fechada: sem "Só um instante"."""
    t = _t()
    fechada = t.reabertura_agora(c.loja_id) is not None
    if c.resposta == c.resposta_inicial and not fechada:
        return                                   # sem corte e loja aberta: nada a limpar
    novo, trocou = t.tirar_fragmentos(c.resposta, c.texto, loja_fechada=fechada,
                                      original=c.resposta_inicial)      # N5c: só sobra de corte sai
    if trocou and novo.strip():
        c.resposta = novo
        c.avisar("GUARDA: pedaço solto ou 'só um instante' tirado da resposta.")
        c.ferramentas.append("guarda_fragmento")


def palavra_de_tempo(c: Contexto) -> None:
    """N5: promessa de contato sem prazo ("logo", "em breve", "já já" saem)."""
    c.resposta, trocou = _t().tirar_palavra_de_tempo(c.resposta)
    if trocou:
        c.avisar("GUARDA: palavra de tempo tirada da promessa de contato.")
        c.ferramentas.append("guarda_tempo")


def endereco_da_loja(c: Contexto) -> None:
    """RG1: a resposta cita a rua da loja com bairro, cidade ou número errado: vira o endereço do cadastro."""
    from app.guarda_endereco import corrigir_endereco
    from app.lojas import carregar_loja
    try:
        loja = carregar_loja(c.loja_id)
    except Exception:
        return
    c.resposta, trocou = corrigir_endereco(c.resposta, loja.get("endereco"), loja.get("cidade"))
    if trocou:
        c.avisar("GUARDA: endereço da loja trocado pelo do cadastro.")
        c.ferramentas.append("guarda_endereco")


def repeticoes(c: Contexto) -> None:
    c.guarda_mexeu = c.resposta != c.resposta_inicial
    c.resposta = _t().limpar_repeticoes(c.resposta, guarda_mexeu=c.guarda_mexeu, pergunta=c.texto)


def frase_de_oferta(c: Contexto) -> None:
    t = _t()
    if t.precisa_da_frase_de_oferta(c.guarda_mexeu, c.resposta_inicial, c.resposta, c.handoff,
                                    c.ferramentas, c.texto, motivos=t.internos_do_turno(c.do_turno)):
        c.resposta = f"{c.resposta} {t.FRASE_OFERTA}"


def abertura_seca(c: Contexto) -> None:
    """M7 V2: a resposta nunca começa com "Entendido." seco."""
    c.resposta, trocou = _t().tirar_abertura_seca(c.resposta)
    if trocou:
        c.avisar("GUARDA: 'Entendido.' seco tirado do começo da resposta.")
        c.ferramentas.append("guarda_abertura")


def despedida(c: Contexto) -> None:
    """M7 V2 (R3): o Léo não encerra ("fico à disposição", "é só chamar") quando o cliente não se despediu.
    A despedida do Léo mataria a cutucada (app/jobs/cutucada.py)."""
    t = _t()
    if t.cliente_se_despediu(c.texto):
        return
    c.resposta, trocou = t.tirar_despedida_do_leo(c.resposta)
    if trocou:
        c.avisar("GUARDA: despedida do Léo tirada (o cliente não se despediu).")
        c.ferramentas.append("guarda_despedida")


def proximo_passo(c: Contexto) -> None:
    """M7 V2 (A5, A6): resposta que abre ou cita o chamado termina com um próximo passo que não
    depende da equipe (visita, fotos, ficha, nome), variando; cliente quente: a visita para fechar.
    Nunca em reclamação, pós-venda, urgente, falso dono ou ameaça. Só quando não sobrou pergunta."""
    t = _t()
    if not c.resposta.strip():
        return
    # Cliente quente (pix, sinal, reserva, "fechar hoje"): o próximo passo é a visita para fechar, mesmo que
    # a IA tenha terminado com outra pergunta (ex.: "com quem eu falo?"; bancada M7, roteiro 86).
    quente = t.cliente_quente(c.texto) and not t.fala_de_visita(c.resposta)
    if "?" in c.resposta and not quente:
        return
    if not c.handoff:                            # chamado de antes: só se a resposta fala da equipe
        if not (t.promete_contato_da_equipe(c.resposta) or t.cita_o_chamado(c.resposta)):
            return
        if t.estado_do_handoff(c.lead_id, c.loja_id) == "ativo":
            return
    if any(f in c.ferramentas for f in ("guarda_pos_venda", "guarda_falso_dono", "guarda_agenda", "agendar_visita")):
        return                                   # sério, ou a agenda já é o próximo passo deste turno
    motivos = t.internos_do_turno(c.do_turno) + [t.motivo_do_chamado_aberto(c.loja_id, c.lead_id)]
    if t.assunto_sem_oferta(motivos, c.texto):
        return
    passo = t.proximo_passo_do_cliente(c.loja_id, c.lead_id, c.texto)
    if passo and "?" in c.resposta:
        if passo not in t.PROXIMO_PASSO_FECHAR:  # visita já marcada: a pergunta da IA fica
            return
        c.resposta = t.trocar_a_pergunta_final(c.resposta, passo)
        c.ferramentas.append("guarda_proximo_passo")
    elif passo:
        c.resposta = f"{c.resposta} {passo}"
        c.ferramentas.append("guarda_proximo_passo")


def taxa_da_simulacao(c: Contexto) -> None:
    """M10 OB5 (item 4): se o turno simulou e a resposta não mostra a taxa usada, entra a frase pronta da ferramenta
    (valor financiado, taxa ao mês, prazo, parcela e o aviso de estimativa), antes da pergunta final."""
    from langchain_core.messages import ToolMessage
    from tools.simular_financiamento import frase_pronta_do_turno
    achada = frase_pronta_do_turno(m.content for m in c.do_turno
                                   if isinstance(m, ToolMessage) and m.name == "simular_financiamento")
    if not achada or not c.resposta:
        return
    frase, taxa = achada
    if taxa and taxa in c.resposta:
        return
    partes = [p for p in c.resposta.split("\n\n") if p.strip()]
    if len(partes) > 1 and partes[-1].rstrip().endswith("?"):
        partes.insert(len(partes) - 1, frase)
    else:
        partes.append(frase)
    c.resposta = "\n\n".join(partes)
    c.avisar("GUARDA: a simulação não mostrava a taxa; entrou a frase pronta da ferramenta.")
    c.ferramentas.append("guarda_taxa")


PASSOS = (
    texto_interno,
    abertura_seca,               # M7 V2: sem "Entendido." seco no começo
    preco_inventado,
    desconto_na_resposta,        # SE6: desconto/condição especial só a equipe dá
    frases_proibidas,
    regra_de_entrada,
    risco_e_politica,
    condicao_do_recado,          # M7 (bancada): a condição do recado só a equipe confirma
    promessa_de_foto,
    elogio_da_foto,
    estado_sem_ficha,
    agendamento,
    chamado_pelo_codigo,
    pos_venda_e_urgencia,
    aviso_de_chamado,
    falso_dono,
    emoji,
    palavra_de_tempo,
    dia_de_reabertura,
    fragmentos,
    endereco_da_loja,            # RG1: depois dos cortes, antes da limpeza de repetição
    repeticoes,
    nome_uma_vez,                # M7 (bancada): o nome é pedido uma vez por resposta
    despedida,                   # M7 V2 (R3): sem "fico à disposição" se o cliente não se despediu
    frase_de_oferta,
    proximo_passo,               # M7 V2 (A5, A6): depois do chamado, um próximo passo sem a equipe
    taxa_da_simulacao,           # M10 OB5: a simulação mostra sempre a taxa (frase pronta da ferramenta)
)


def pos_processar(c: Contexto) -> Contexto:
    """Roda os passos na ordem de PASSOS. Devolve o mesmo contexto, com resposta/mídias/chamado finais."""
    for passo in PASSOS:
        passo(c)
    return c
