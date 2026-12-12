"""
"Tratar como cliente durante o teste" (Correções 1, A5; decisão do Samuel, 12/12/2026; migração 36).

Um número de teste que também é de alguém da Equipe é tratado como EQUIPE (assistente da equipe). Para testar o
atendimento de cliente com esse mesmo número, o operador liga "Tratar como cliente durante o teste" na tela Números
de teste. Enquanto ligado, a pessoa conversa com o robô da loja COMO CLIENTE (app/core/turno.py `_quem_da_equipe`);
os avisos da equipe continuam chegando para ela pelo robô de avisos (o cadastro da pessoa não muda, então o item
Equipe da implantação também não muda).

- Vence sozinho em VALIDADE (24 h): o relógio desliga e anota no Registro (`vencer_os_passados`). Mesmo antes do
  relógio passar, o vencido já não vale (a conferência compara com a hora atual).
- Ligar, desligar e vencer vão para o Registro. Só o operador liga ou desliga.
Toda função recebe loja_id: a loja A nunca mexe no número da B.
"""
from __future__ import annotations

from datetime import timedelta

from app.chaves import exigir_loja
from app.relogio import agora_utc, do_banco, para_banco
from banco import conectar

VALIDADE = timedelta(hours=24)
TEXTO_AVISO = "Esta pessoa é da equipe e será tratada como equipe."
ROTULO_OPCAO = "Tratar como cliente durante o teste"


class NaoPode(ValueError):
    pass


def _numero(conexao, loja_id: int, numero_id: int):
    return conexao.execute("SELECT * FROM numeros_de_teste WHERE id = ? AND loja_id = ?",
                           (int(numero_id), loja_id)).fetchone()


def pessoa_da_equipe(loja_id, tipo_de_canal: str, id_externo) -> dict | None:
    """A pessoa ATIVA da equipe desta loja que tem este número (mesma regra do modo equipe), ou None."""
    from app.recados import membro_da_equipe
    return membro_da_equipe(exigir_loja(loja_id), tipo_de_canal, id_externo)


def ligar(loja_id, numero_id: int, agora=None) -> str:
    """Liga por 24 h. Devolve o fim (UTC, texto do banco). Só o operador; só número ativo desta loja e da equipe."""
    from app.estado_loja import _exigir_operador
    from app.registro import registrar
    loja_id = exigir_loja(loja_id)
    _exigir_operador(loja_id, "Só o operador muda como um número de teste é tratado.")
    agora = agora or agora_utc()
    conexao = conectar()
    try:
        linha = _numero(conexao, loja_id, numero_id)
        if linha is None or not linha["ativo"]:
            raise NaoPode("Número de teste não encontrado nesta loja.")
        pessoa = pessoa_da_equipe(loja_id, linha["tipo_de_canal"], linha["id_externo"])
        if pessoa is None:
            raise NaoPode("Este número não é de ninguém da equipe: ele já é atendido como cliente.")
        fim = para_banco(agora + VALIDADE)
        conexao.execute("UPDATE numeros_de_teste SET cliente_ate = ? WHERE id = ? AND loja_id = ?",
                        (fim, int(numero_id), loja_id))
        registrar("tratar_como_cliente_ligar", loja_id, {"cliente_ate": linha["cliente_ate"]},
                  {"cliente_ate": fim, "pessoa": pessoa["nome"], "canal": linha["tipo_de_canal"]},
                  conexao=conexao, alvo=f"numero_teste:{int(numero_id)}")
        conexao.commit()
        return fim
    finally:
        conexao.close()


def desligar(loja_id, numero_id: int) -> bool:
    """Desliga (volta a ser tratado como equipe). False se já estava desligado. Só o operador."""
    from app.estado_loja import _exigir_operador
    from app.registro import registrar
    loja_id = exigir_loja(loja_id)
    _exigir_operador(loja_id, "Só o operador muda como um número de teste é tratado.")
    conexao = conectar()
    try:
        linha = _numero(conexao, loja_id, numero_id)
        if linha is None:
            raise NaoPode("Número de teste não encontrado nesta loja.")
        if not linha["cliente_ate"]:
            return False
        conexao.execute("UPDATE numeros_de_teste SET cliente_ate = NULL WHERE id = ? AND loja_id = ?",
                        (int(numero_id), loja_id))
        registrar("tratar_como_cliente_desligar", loja_id, {"cliente_ate": linha["cliente_ate"]},
                  {"cliente_ate": None, "canal": linha["tipo_de_canal"]},
                  conexao=conexao, alvo=f"numero_teste:{int(numero_id)}")
        conexao.commit()
        return True
    finally:
        conexao.close()


def ligado_para(loja_id, tipo_de_canal: str, id_externo, agora=None) -> bool:
    """Este número (desta loja) está sendo tratado como cliente agora? (O turno trata erro de leitura como cliente,
    a mesma regra de quando não consegue ler a equipe.)"""
    from app.estado_loja import normalizar_id_externo
    loja_id = exigir_loja(loja_id)
    numero = normalizar_id_externo(tipo_de_canal, id_externo)
    if not numero:
        return False
    agora = agora or agora_utc()
    conexao = conectar()
    try:
        linha = conexao.execute(
            "SELECT cliente_ate FROM numeros_de_teste WHERE loja_id = ? AND tipo_de_canal = ? AND id_externo = ? "
            "AND ativo = 1 AND cliente_ate IS NOT NULL", (loja_id, tipo_de_canal, numero)).fetchone()
    finally:
        conexao.close()
    return bool(linha) and do_banco(linha["cliente_ate"]) > agora


def vencer_os_passados(agora=None) -> dict:
    """Relógio (modo sistema, todas as lojas): desliga os vencidos e anota "venceu" no Registro de cada loja."""
    from app.ator import como_sistema
    from app.registro import registrar
    agora = agora or agora_utc()
    conexao = conectar()
    vencidos = 0
    try:
        linhas = conexao.execute("SELECT id, loja_id, tipo_de_canal, cliente_ate FROM numeros_de_teste "
                                 "WHERE cliente_ate IS NOT NULL").fetchall()
        for linha in linhas:
            if do_banco(linha["cliente_ate"]) > agora:
                continue
            mudou = conexao.execute("UPDATE numeros_de_teste SET cliente_ate = NULL WHERE id = ? AND cliente_ate = ?",
                                    (linha["id"], linha["cliente_ate"]))
            if getattr(mudou, "rowcount", 1) == 0:
                continue
            with como_sistema("Relógio", "job"):
                registrar("tratar_como_cliente_venceu", linha["loja_id"], {"cliente_ate": linha["cliente_ate"]},
                          {"cliente_ate": None, "canal": linha["tipo_de_canal"]},
                          conexao=conexao, alvo=f"numero_teste:{linha['id']}")
            vencidos += 1
        conexao.commit()
    finally:
        conexao.close()
    return {"vencidos": vencidos}
