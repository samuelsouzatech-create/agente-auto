"""Resumo da loja (nível Loja), S2 da Fase 3.

Em teste: o checklist de implantação e o botão Colocar no ar.
No ar: números de hoje e do mês, alertas da loja e as últimas mudanças.

A tela só mostra e chama app/: a regra do checklist e do "Colocar no ar"
fica em app/implantacao.py (a tela não decide nada sozinha).
"""
import streamlit as st

from app.apresentacao import horario_para_tela, nome_do_canal
from app.estado_loja import (
    NO_AR, TIPOS_DE_CANAL, NumeroInvalido, SoOperador, cadastrar_numero_de_teste,
    listar_numeros_de_teste, situacao_da_loja,
)
from app.implantacao import (
    MANUAL, ChecklistIncompleto, ConfirmacaoErrada, ItemInvalido, checklist,
    colocar_no_ar, desmarcar_item, faltando_para_o_ar, marcar_item,
)
from app.lojas import carregar_loja
from app.resumo_loja import alertas_da_loja, resumo_hoje_e_mes, ultimas_mudancas
from app.telefone import formatar_telefone_br
from paginas.comum import avisar, exigir_operador, loja_atual, mostrar_aviso, para_streamlit

exigir_operador()
loja = carregar_loja(loja_atual())
situacao = situacao_da_loja(loja.id)

st.title("🏁 Resumo")
st.caption(f"{para_streamlit(loja.nome)} · {situacao['rotulo']}")
mostrar_aviso()


# ------------------------------------------------------------ em teste
def _numero_na_tela(n) -> str:
    numero = n["id_externo"]
    if n["tipo_de_canal"] == "whatsapp":
        numero = formatar_telefone_br(numero)
    partes = [nome_do_canal(n["tipo_de_canal"]), numero]
    if n["nome"]:
        partes.append(n["nome"])
    return " · ".join(partes)


def _numeros_de_teste() -> None:
    for n in listar_numeros_de_teste(loja.id):
        st.write(f"📱 {para_streamlit(_numero_na_tela(n))}")
    with st.expander("Cadastrar número de teste"):
        st.caption("Só estes números conversam com o assistente enquanto a loja está "
                   "em teste. No Telegram, use o número do chat da pessoa.")
        with st.form("numero_de_teste", clear_on_submit=True):
            canal = st.selectbox("Canal", TIPOS_DE_CANAL, format_func=nome_do_canal)
            numero = st.text_input("Número (WhatsApp) ou número do chat (Telegram)")
            nome = st.text_input("De quem é (opcional)", max_chars=80)
            if st.form_submit_button("Cadastrar"):
                try:
                    cadastrar_numero_de_teste(loja.id, canal, numero, nome)
                except (NumeroInvalido, SoOperador) as erro:
                    st.error(str(erro))
                else:
                    avisar("Número de teste cadastrado.")
                    st.rerun()


def _item_manual(item) -> None:
    chave = item["chave"]
    if item["feito"]:
        texto = (f"Marcado por {item['marcado_por']} · "
                 f"{horario_para_tela(loja, item['marcado_em'])}.")
        if item["observacao"]:
            texto += f" Observação: {item['observacao']}"
        st.caption(para_streamlit(texto))
        if st.button("Desmarcar", key=f"desmarcar_{chave}"):
            try:
                desmarcar_item(loja.id, chave)
            except (ItemInvalido, SoOperador) as erro:
                st.error(str(erro))
            else:
                avisar(f"{item['rotulo']}: desmarcado.")
                st.rerun()
        return
    with st.form(f"marcar_{chave}", clear_on_submit=True):
        observacao = st.text_input("Observação (opcional)", max_chars=200, key=f"obs_{chave}")
        if st.form_submit_button("Marcar como feito"):
            try:
                marcar_item(loja.id, chave, observacao)
            except (ItemInvalido, SoOperador) as erro:
                st.error(str(erro))
            else:
                avisar(f"{item['rotulo']}: marcado.")
                st.rerun()

def _ordem_dos_passos() -> None:
    from app.implantacao import ORDEM_DOS_PASSOS                 # M7 IM
    with st.expander("Ordem dos passos para implantar", expanded=False):
        st.markdown("\n".join(f"{i}. {p}" for i, p in enumerate(ORDEM_DOS_PASSOS, 1)))


def _checklist() -> None:
    st.subheader("Implantação")
    st.caption("A loja está em teste: só os números de teste conversam com o assistente "
               "e nada é enviado sozinho para clientes.")
    for item in checklist(loja.id):
        with st.container(border=True):
            icone = "✅" if item["feito"] else "⬜"
            st.markdown(f"{icone} **{item['rotulo']}** · {item['nivel_rotulo']}")
            texto = item["ajuda"] + (f" {item['detalhe']}" if item["detalhe"] else "")
            st.caption(para_streamlit(texto))
            if item["como"] == MANUAL:
                _item_manual(item)
            if item["chave"] == "numeros_teste":
                _numeros_de_teste()


def _botao_no_ar() -> None:
    st.subheader("Colocar no ar")
    faltando = faltando_para_o_ar(loja.id)
    if faltando:
        st.warning("Para colocar no ar, ainda falta: " + ", ".join(faltando) + ".")
        st.button("🚀 Colocar no ar", disabled=True)
        return
    st.success("Todos os itens obrigatórios estão prontos.")
    with st.form("colocar_no_ar"):
        st.write("Depois de colocar no ar, a loja passa a atender todos os clientes. "
                 "Não dá para voltar para teste.")
        digitado = st.text_input(f"Para confirmar, digite o nome da loja: {loja.nome}")
        if st.form_submit_button("🚀 Colocar no ar"):
            try:
                colocou = colocar_no_ar(loja.id, digitado)
            except (ConfirmacaoErrada, SoOperador) as erro:
                st.error(str(erro))
            except ChecklistIncompleto as erro:
                st.error(str(erro))
            else:
                avisar("A loja está no ar." if colocou else "A loja já estava no ar.")
                st.rerun()


# ------------------------------------------------------------ no ar
def _no_ar() -> None:
    dados = resumo_hoje_e_mes(loja.id)
    for titulo, chave in (("Hoje", "hoje"), ("Este mês", "mes")):
        r = dados[chave]
        st.subheader(titulo)
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Conversas", r["conversas_atendidas"])
        c2.metric("Passados ao vendedor", r["passados_ao_vendedor"])
        c3.metric("Visitas marcadas", r["visitas_marcadas"])
        c4.metric("Vendas registradas", r["vendas_registradas"])
    st.subheader("Alertas")
    alertas = alertas_da_loja(loja.id)
    if not alertas:
        st.caption("Nenhum alerta agora.")
    for a in alertas:
        st.warning(a["texto"])
    st.subheader("Últimas mudanças")
    mudancas = ultimas_mudancas(loja.id)
    if not mudancas:
        st.info("Nenhuma mudança registrada ainda.")
    else:
        st.dataframe([{"Quando": m["quando"], "Quem": m["pessoa"], "O quê": m["o_que"]}
                      for m in mudancas], hide_index=True)


from app.modo_envio import chave_geral_na_tela          # M7 IM: a chave geral do servidor, à vista
_chave = chave_geral_na_tela()
(st.success if not _chave["desligadas"] else st.warning)(_chave["texto"])

if situacao["estado"] == NO_AR:
    _no_ar()
else:
    _ordem_dos_passos()
    _checklist()
    _botao_no_ar()

# N3 (revisão #15): o que chegou nas últimas 24 h e ficou sem resposta (ex.: o servidor caiu no meio).
# O Léo não responde sozinho: alguém da loja decide. A lista e as horas vêm prontas de app/.
from app.recebidas import sem_resposta

_pendentes = sem_resposta(loja.id)
st.divider()
st.subheader("Mensagens sem resposta (últimas 24 h)")
if not _pendentes:
    st.caption("Nenhuma mensagem ficou sem resposta.")
else:
    st.warning(f"{len(_pendentes)} cliente(s) mandaram mensagem e não receberam resposta. "
               "O assistente não responde sozinho: avise a equipe da loja.")
    for _p in _pendentes:
        _quem = formatar_telefone_br(_p["lead_id"]) or "cliente"
        st.write(f"- {horario_para_tela(loja, _p['quando'])} · {nome_do_canal(_p['canal'])} · {_quem}")


# M2 (Demo, D3): só aparece na loja marcada como demo. Apaga e recria o estado inicial dela.
if loja.get("demo"):
    from app.demo import LojaNaoEDemo, reiniciar_demo
    from app.pessoas_de_teste import LojaComCanalReal, criar_pessoas_de_teste

    st.divider()
    st.subheader("Loja de demonstração")
    st.caption("Volta a loja de demonstração ao estado inicial: apaga as conversas, chamados e vendas "
               "feitos durante a demonstração e recria o histórico. Só vale para esta loja.")
    confirmar = st.checkbox("Entendi: as conversas desta demonstração serão apagadas.", key=f"demo_conf_{loja.id}")
    # Maratona Fotos, F2: as senhas novas aparecem UMA vez (ficam só na memória desta sessão
    # da tela até serem mostradas; nunca em arquivo nem no log).
    _chave_senhas = f"demo_senhas_{loja.id}"
    _senhas = st.session_state.pop(_chave_senhas, None)
    if _senhas:
        st.success("Pessoas de teste do painel novo (anote agora: estas senhas não aparecem de novo):")
        for _p in _senhas:
            st.code(f"{_p['nome']}: {_p['email']}  senha: {_p['senha']}" if _p["senha"]
                    else f"{_p['nome']}: {_p['email']}  (já existia; a senha não mudou)", language=None)
    if st.button("Reiniciar demo", disabled=not confirmar, key=f"demo_reiniciar_{loja.id}"):
        try:
            with st.spinner("Recriando a loja de demonstração..."):
                reiniciar_demo(loja.id)
                pessoas = criar_pessoas_de_teste(loja.id, "Painel do operador (reiniciar demo)")
        except LojaNaoEDemo:
            st.error("Esta loja não é de demonstração. Nada foi apagado.")
        except LojaComCanalReal:
            st.error("A demo foi reiniciada, mas esta loja tem WhatsApp, Telegram ou Instagram ligado: "
                     "as pessoas de teste não foram criadas.")
        else:
            st.session_state[_chave_senhas] = pessoas
            avisar("Demo reiniciada: a loja voltou ao estado inicial.")
            st.rerun()
