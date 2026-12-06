"""Estoque do operador, Maratona 8 (ES1 e ES2): importar (planilha ou texto colado), fotos em massa e,
em cada carro, a ficha completa, o histórico de preço e "vendido na loja".

A tela só mostra e chama app/ (importar_estoque, fotos_em_massa, estoque). Nada é gravado sem o
botão de confirmar; o texto colado vira só a prévia (a IA nunca grava).
"""
import streamlit as st

from app import estoque
from app import fotos_em_massa as massa
from app import importar_estoque as imp
from app.apresentacao import horario_para_tela
from app.ator import exigir_ator
from paginas.comum import avisar, exigir_operador, para_streamlit
from tools.utils import formatar_brl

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


# ------------------------------------------------------------ fotos em massa (ES2)

def _fotos_em_massa(loja) -> None:
    with st.expander("🖼️ Fotos em massa"):
        st.caption("Dê às fotos o código do carro (da planilha) ou \"marca modelo ano\" no nome, com o número "
                   "da ordem no fim (ex.: ABC123-1.jpg, ABC123-2.jpg). Você confere antes de enviar.")
        arquivos = st.file_uploader("Fotos", type=["jpg", "jpeg", "png", "webp", "heic"],
                                    accept_multiple_files=True, key=f"massa_{loja.id}")
        if not arquivos:
            return
        try:
            feita = massa.previa(loja.id, [a.name for a in arquivos])
        except ValueError as erro:
            st.error(str(erro))
            return
        opcoes = {0: "— não enviar —", **{i["item_id"]: i["item"] for i in feita["itens"]}}
        destinos = []
        for n, (a, linha) in enumerate(zip(arquivos, feita["arquivos"])):
            c1, c2 = st.columns([2, 3])
            c1.write(para_streamlit(a.name))
            atual = linha["item_id"] or 0
            escolha = c2.selectbox("Carro", list(opcoes), format_func=lambda k: opcoes[k],
                                   index=list(opcoes).index(atual), key=f"massa_{loja.id}_{n}_{a.name}",
                                   label_visibility="collapsed")
            if linha["mensagem"] and not escolha:
                c2.caption(linha["mensagem"])
            destinos.append(escolha)
        if st.button(f"Enviar {sum(1 for d in destinos if d)} foto(s)", key=f"massa_ok_{loja.id}",
                     disabled=not any(destinos)):
            with st.spinner("Preparando as fotos..."):
                feito = massa.confirmar(loja.id, [(a.name, a.getvalue()) for a in arquivos], destinos)
            texto = f"{feito['enviadas']} foto(s) enviada(s) para {feito['itens']} carro(s)."
            if feito["recusadas"]:
                texto += " Não entraram: " + "; ".join(f"{n} ({m})" for n, m in feito["recusadas"])
            avisar(texto, "warning" if feito["recusadas"] else "success")
            st.session_state.pop(f"massa_{loja.id}", None)
            st.rerun()


def mostrar_extras(loja) -> None:
    exigir_operador()
    _importar(loja)
    _fotos_em_massa(loja)


# ------------------------------------------------------------ dentro de cada carro (ES2)

def _valor_da_tela(campo: dict, valor, chave: str):
    tipo = campo["tipo"]
    if tipo == "sim_nao":
        rotulos = {None: "Não informado", True: "Sim", False: "Não"}
        return st.selectbox(campo["rotulo"], list(rotulos), format_func=lambda k: rotulos[k],
                            index=list(rotulos).index(valor if valor in rotulos else None), key=chave)
    if tipo == "opcao":
        opcoes = [None, *campo["opcoes"]]
        return st.selectbox(campo["rotulo"], opcoes, format_func=lambda k: k or "Não informado",
                            index=opcoes.index(valor) if valor in opcoes else 0, key=chave)
    if tipo == "texto_longo":
        return st.text_area(campo["rotulo"], value=valor or "", key=chave, height=80)
    return st.text_input(campo["rotulo"], value="" if valor is None else str(valor), key=chave)


def mostrar_no_carro(loja, carro_id: int, vendido: bool, prefixo: str) -> None:
    exigir_operador()
    carro = estoque.buscar_carro(carro_id, loja.id)
    if carro is None:
        return
    balcao = estoque.vendido_na_loja(carro)
    if balcao:
        st.info(f"Vendido na loja {horario_para_tela(loja, balcao['quando'])}, por "
                f"{para_streamlit(balcao['quem'])}: {para_streamlit(balcao['motivo'])}. "
                "Para voltar a vender, mude a situação para Disponível.")
    campos = estoque.campos_da_ficha(loja_id=loja.id)
    if campos:
        ficha = estoque.ler_ficha(carro, loja_id=loja.id)
        with st.form(f"{prefixo}_ficha"):
            st.markdown("**Ficha completa** (tudo opcional; o Léo usa só o que estiver preenchido)")
            dados = {c["campo"]: _valor_da_tela(c, ficha.get(c["campo"]), f"{prefixo}_f_{c['campo']}")
                     for c in campos}
            salvar = st.form_submit_button("💾 Salvar ficha", disabled=vendido)
        if salvar:
            try:
                estoque.salvar_ficha(carro_id, dados, loja_id=loja.id)
            except estoque.FichaInvalida as erro:
                st.error(" ".join(f"{c}: {m}" for c, m in erro.campos.items()))
            else:
                avisar("Ficha salva.")
                st.rerun()
    historico = estoque.historico_de_preco(carro_id, loja_id=loja.id)
    if historico:
        st.markdown("**Histórico de preço**")
        st.dataframe([{"Quando": horario_para_tela(loja, h["quando"]),
                       "Antes": "—" if h["antes"] is None else formatar_brl(h["antes"]),
                       "Depois": formatar_brl(h["depois"]),
                       "Quem": h["quem"]} for h in historico], hide_index=True, use_container_width=True)
    if not vendido and not balcao:
        with st.form(f"{prefixo}_balcao"):
            st.markdown("**Vendido na loja** (venda de balcão, sem conversa com o Léo). Não entra nos resultados; "
                        "venda com cliente é em \"Registrar venda\", na conversa.")
            motivo = st.text_input("Motivo", key=f"{prefixo}_motivo")
            marcar = st.form_submit_button("Marcar como vendido na loja")
        if marcar:
            try:
                estoque.vender_no_balcao(carro_id, motivo, loja_id=loja.id)
            except (estoque.StatusInvalido, estoque.CarroNaoEncontrado) as erro:
                st.error(str(erro))
            else:
                avisar("Marcado como vendido na loja: o Léo não oferece mais este carro.")
                st.rerun()
