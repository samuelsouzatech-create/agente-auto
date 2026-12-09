-- Migração 34: "Veio do Léo" na venda (Maratona 10, OB4). Não apaga nem muda dado.
--
-- Uma coluna nova em vendas: veio_do_leo. Verdadeiro = o cliente foi atendido pelo assistente antes da venda;
-- falso = a loja disse que não veio do assistente; NULL = venda antiga, registrada antes desta migração (não
-- informado). Quem preenche é app/vendas.registrar_venda (o único caminho da venda). A tabela já está na tranca
-- por loja (migração 23); coluna nova não muda a regra.

ALTER TABLE vendas ADD COLUMN IF NOT EXISTS veio_do_leo BOOLEAN;
