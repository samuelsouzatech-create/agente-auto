"""
Implantação GUIADA do painel do operador em React (Maratona 9, OP2).

Não cria regra nova: os itens, o que é feito e o "Colocar no ar" continuam em app/implantacao (checklist e
colocar_no_ar). Aqui só se AGRUPAM os itens em passos, na ordem em que o operador faz a implantação
(docs/raio_x_implantacao.md e implantacao.ORDEM_DOS_PASSOS), e se diz onde cada passo é feito no painel.
O estado fica no banco (cada formulário grava na hora); dá para parar e voltar quando quiser.
Um teste confere que todo item do checklist aparece em exatamente um passo.
"""
from __future__ import annotations

from app.chaves import exigir_loja
from app import implantacao

# (chave, título, o que fazer, onde no painel, itens do checklist)
PASSOS = (
    ("dados", "Dados e horário",
     "Nome do assistente, tom de voz, endereço, horário da equipe e taxa do financiamento.",
     "configuracao", ("loja_criada", "identidade", "horario", "taxa_financiamento")),
    ("equipe", "Equipe",
     "Cadastrar quem atende, descobrir o número do Telegram de cada um e gerar o link de senha.",
     "configuracao/equipe", ("equipe",)),
    ("canais", "Canais",
     "Ligar o canal da loja e colar o token. O robô começa a ouvir sozinho em até 1 minuto.",
     "configuracao/canais", ("canal",)),
    ("numeros_teste", "Números de teste",
     "Cadastrar quem vai testar enquanto a loja está em teste (só eles recebem resposta).",
     "configuracao/canais", ("numeros_teste",)),
    ("estoque", "Estoque",
     "Importar a planilha ou cadastrar os itens, com fotos.",
     "estoque", ("estoque",)),
    ("conhecimento", "Conhecimento",
     "Documentos da loja (garantia, documentação, formas de pagamento) e atualizar a consulta do assistente.",
     "conhecimento", ("conhecimento",)),
    ("regua", "Plano, limites e envios",
     "Módulos do plano, limite mensal de mensagens e os passos do pós-venda.",
     "configuracao/plano", ("limite_mensal",)),
    ("base", "Base de clientes",
     "Importar a planilha de clientes antigos, com a autorização da loja (opcional).",
     "clientes", ("base_importada",)),
    ("teste", "Teste e contrato",
     "Fazer uma conversa completa de teste e confirmar o plano no contrato.",
     "implantacao", ("teste_conversa", "plano_contrato", "modelos_meta")),
)
REVISAO = ("revisao", "Revisão final e colocar no ar",
           "Conferir o que falta e colocar a loja no ar (não tem volta). A implantação termina aqui, no \"Colocar no "
           "ar\". É nele que se escolhe começar o período de experiência ou entrar já como cliente.",   # Correções 1 (B4)
           "implantacao")


def itens_dos_passos() -> list[str]:
    return [chave for *_, itens in PASSOS for chave in itens]


def _situacao(do_passo, completo, tudo_feito) -> tuple[str, str]:
    """OPa: "feito" só quando TODOS os itens do passo estão feitos. Passo sem obrigatório faltando, mas com item
    recomendado ou opcional por fazer (ex.: Conhecimento, Base de clientes), é "opcional", nunca "feito"
    (antes ficava verde sem nada feito, porque não tinha obrigatório)."""
    if tudo_feito:
        return "feito", "Feito"
    if not completo:
        return "falta", "Falta"
    if any(not i["feito"] and i["nivel"] == implantacao.RECOMENDADO for i in do_passo):
        return "opcional", "Recomendado, ainda não feito"
    return "opcional", "Opcional, ainda não feito"


def implantacao_guiada(loja_id) -> dict:
    """Os passos com os itens do checklist dentro, o que falta e o próximo passo a fazer."""
    loja_id = exigir_loja(loja_id)
    itens = {i["chave"]: i for i in implantacao.checklist(loja_id)}
    passos = []
    for chave, titulo, descricao, onde, chaves in PASSOS:
        do_passo = [itens[c] for c in chaves if c in itens]
        obrigatorios = [i for i in do_passo if i["nivel"] == implantacao.OBRIGATORIO]
        completo = all(i["feito"] for i in obrigatorios)
        tudo_feito = all(i["feito"] for i in do_passo)
        situacao, rotulo = _situacao(do_passo, completo, tudo_feito)
        passos.append({
            "chave": chave, "titulo": titulo, "descricao": descricao, "onde": onde, "itens": do_passo,
            "completo": completo, "tudo_feito": tudo_feito,
            "situacao": situacao, "situacao_rotulo": rotulo,
        })
    faltando = implantacao.faltando_para_o_ar(loja_id)
    proximo = next((p["chave"] for p in passos if not p["completo"]), REVISAO[0])
    feitos = sum(1 for i in itens.values() if i["feito"])
    return {
        "passos": passos,
        "revisao": {"chave": REVISAO[0], "titulo": REVISAO[1], "descricao": REVISAO[2], "onde": REVISAO[3]},
        "faltando": faltando, "pode_colocar_no_ar": not faltando, "proximo": proximo,
        "feitos": feitos, "total": len(itens),
        "obrigatorios_faltando": len(faltando),
    }
