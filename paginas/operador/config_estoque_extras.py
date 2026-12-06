"""Estoque do operador, Maratona 8 (ES1): importar o estoque (planilha ou texto colado).

A tela só mostra e chama app/ (importar_estoque). Nada é gravado sem o botão de confirmar; o texto
colado vira só a prévia (a IA nunca grava).
"""
import streamlit as st

from app import estoque
from app import importar_estoque as imp
from app.apresentacao import horario_para_tela
from app.ator import exigir_ator
from paginas.comum import avisar, exigir_operador, para_streamlit

SITUACOES = {imp.NOVO: "Novo", imp.ALTERADO: "Alterado", imp.IGUAL: "Igual (nada muda)",
             imp.INCOMPLETO: "Incompleto", imp.ERRO: "Com erro"}


# ------------------------------------------------------------ importar (ES1)

def _mostrar_previa(loja, chave: str, origem: str) -> None:
    feita = st.session_state.get(chave)
    if not feita:
        return
    r = feita["resumo"]
    st.markdown(f"**Prévia:** {r[imp.NOVO]} novos · {r[imp.ALTERADO]} alterados · {r[imp.IGUAL]} iguais · "
                f"{r[imp.INCOMPLETO]} incompletos · {r[imp.ERRO]} com erro. Nada foi gravado ainda.")
    rotulos = {c["campo"]: c["rotulo"] for c in feita["colunas"]}
    tabela = []
    for l in feita["linhas"]:
        valores = {rotulos[c]: ("⚠️ vazio" if c in l["marcados"] and l["valores"].get(c) in (None, "")
                                else l["valores"].get(c)) for c in rotulos}
        mudou = ", ".join(f"{rotulos.get(c, c)}: {m['antes']} → {m['depois']}" for c, m in l["mudancas"].items())
        tabela.append({"Linha": l["linha"], "Situação": SITUACOES[l["situacao"]], **valores,
                       "O que muda": mudou, "Motivo": l.get("motivo") or ""})
    st.dataframe(tabela, hide_index=True, use_container_width=True)
    if any(l["marcados"] for l in feita["linhas"]):
        st.caption("⚠️ = campo que não veio (ou que a leitura do texto não confirmou). Complete na planilha e "
                   "envie de novo, ou cadastre à mão.")
    c1, c2 = st.columns(2)
    if c1.button("✅ Confirmar e gravar os novos e alterados", key=f"{chave}_ok",
                 disabled=not (r[imp.NOVO] or r[imp.ALTERADO])):
        linhas = imp.linhas_dos_valores(loja.id, feita["linhas"])
        try:
            gravada = imp.confirmar(loja.id, linhas, quem=exigir_ator().pessoa, origem=origem)
        except (imp.ImportacaoInvalida, estoque.FotosInvalidas, estoque.StatusInvalido) as erro:
            st.error(str(erro))
        else:
            st.session_state.pop(chave, None)
            g = gravada["resumo"]
            avisar(f"Importação gravada: {g['novos']} novos, {g['alterados']} alterados, {g['ignorados']} ignorados.")
            st.rerun()
    if c2.button("Descartar a prévia", key=f"{chave}_nao"):
        st.session_state.pop(chave, None)
        st.rerun()


def _importar(loja) -> None:
    with st.expander("📥 Importar estoque (planilha ou texto colado)"):
        st.caption("Baixe o modelo, preencha e envie. Você vê a prévia antes de gravar.")
        c1, c2 = st.columns(2)
        c1.download_button("Baixar modelo (Excel)", imp.modelo_xlsx(loja.id), "modelo_estoque.xlsx",
                           key=f"imp_mx_{loja.id}")
        c2.download_button("Baixar modelo (CSV)", imp.modelo_csv(loja.id), "modelo_estoque.csv",
                           key=f"imp_mc_{loja.id}")
        arquivo = st.file_uploader("Planilha preenchida (CSV ou Excel)", type=["csv", "xlsx"],
                                   key=f"imp_arq_{loja.id}")
        if arquivo is not None and st.button("Ver prévia da planilha", key=f"imp_ver_{loja.id}"):
            try:
                linhas, _avisos = imp.ler_arquivo(loja.id, arquivo.name, arquivo.getvalue())
                st.session_state[f"imp_previa_{loja.id}"] = imp.previa(loja.id, linhas)
            except imp.ImportacaoInvalida as erro:
                st.error(str(erro))
        _mostrar_previa(loja, f"imp_previa_{loja.id}", "planilha")

        st.markdown("**Ou cole um texto** (lista do WhatsApp, anúncio): a leitura monta a prévia; nada é "
                    "gravado sem confirmar. O que não estiver no texto fica vazio e marcado.")
        texto = st.text_area("Texto com os carros", key=f"imp_txt_{loja.id}", height=120)
        if st.button("Ler o texto", key=f"imp_ler_{loja.id}", disabled=not texto.strip()):
            with st.spinner("Lendo o texto..."):
                try:
                    st.session_state[f"imp_previa_txt_{loja.id}"] = imp.ler_texto(loja.id, texto)
                except imp.ImportacaoInvalida as erro:
                    st.error(str(erro))
        _mostrar_previa(loja, f"imp_previa_txt_{loja.id}", "texto")

        ultima = imp.ultima(loja.id)
        if ultima:
            r = ultima["resumo"]
            st.caption(f"Última importação: {horario_para_tela(loja, ultima['criado_em'])}, por "
                       f"{para_streamlit(ultima['quem'])} ({r['novos']} novos, {r['alterados']} alterados).")
            if st.button("↩️ Desfazer a última importação", key=f"imp_desf_{loja.id}"):
                try:
                    t = imp.desfazer_ultima(loja.id, quem=exigir_ator().pessoa)
                except imp.ImportacaoInvalida as erro:
                    st.warning(str(erro))
                else:
                    avisar("Importação desfeita: " + ", ".join(f"{v} {k}" for k, v in t.items()) + ".")
                    st.rerun()



def mostrar_extras(loja) -> None:
    exigir_operador()
    _importar(loja)
