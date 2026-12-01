"""Passos do pós-venda (régua) na Configuração do operador (Maratona 6, RG3c).

Lista os passos da régua ATIVA da loja (nome, prazo, ligado ou desligado) com um botão para ligar ou
desligar cada um. A tela só mostra e chama app/regua.py (passos_para_tela e ligar_passo). Desligar
cancela o que já estava agendado daquele passo.
"""
import streamlit as st

from app.regua import ReguaInexistente, ligar_passo, passos_para_tela
from paginas.comum import avisar, exigir_operador, para_streamlit


def mostrar_regua(loja) -> None:
    exigir_operador()
    st.divider()
    st.subheader("Mensagens do pós-venda")
    st.caption("Os passos que saem depois de cada venda. Desligar um passo cancela o que já estava "
               "agendado dele. Ligar de novo vale para as vendas registradas daqui para frente.")
    try:
        passos = passos_para_tela(loja.id)
    except Exception:
        st.error("Não consegui ler os passos do pós-venda desta loja.")
        return
    for passo in passos:
        nome, prazo, acao = (para_streamlit(passo[k]) for k in ("nome", "prazo", "acao"))
        coluna_texto, coluna_botao = st.columns([4, 1])
        with coluna_texto:
            situacao = "🟢 ligado" if passo["ligado"] else "⚪ desligado"
            extra = f" · {passo['agendados']} agendado(s)" if passo["agendados"] else ""
            st.markdown(f"**{nome}** · {prazo} · {acao} · {situacao}{extra}")
        with coluna_botao:
            rotulo = "Desligar" if passo["ligado"] else "Ligar"
            if st.button(rotulo, key=f"regua_passo_{loja.id}_{passo['id']}"):
                try:
                    cancelados = ligar_passo(loja.id, passo["id"], not passo["ligado"])
                except ReguaInexistente:
                    avisar("Este passo não existe mais nesta loja. Recarregue a tela.", "error")
                else:
                    if passo["ligado"]:
                        avisar(f"{passo['nome']} desligado. {cancelados} agendado(s) cancelado(s).")
                    else:
                        avisar(f"{passo['nome']} ligado.")
                st.rerun()
