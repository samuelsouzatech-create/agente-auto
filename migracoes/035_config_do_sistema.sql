-- Migração 35: configuração GERAL do sistema (SE6, decisão do Samuel e do analista, 10/12/2026). Não apaga dado.
--
-- Uma tabela de chave e valor para o que vale para TODAS as lojas e só o operador muda. A primeira chave é o teto
-- diário de IA somando todas as lojas ("custos.teto_geral_diario_usd", padrão US$ 15 no código: sem linha = padrão).
-- Quem grava é app/config_sistema.py (com o Registro, sem loja). Sem loja_id: não entra na tranca por loja (como
-- sessoes_operador e precos). O valor fica em JSON (texto), como a configuração da loja.

CREATE TABLE IF NOT EXISTS config_sistema (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL,
    atualizado_em TEXT NOT NULL DEFAULT agora_texto(),
    atualizado_por TEXT
);
