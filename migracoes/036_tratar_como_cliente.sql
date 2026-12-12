-- Migração 36: "Tratar como cliente durante o teste" (Correções 1, A5; decisão do Samuel, 12/12/2026). Não apaga dado.
--
-- Um número de teste que também é de alguém da Equipe é tratado como equipe (assistente da equipe). O operador pode
-- ligar "Tratar como cliente durante o teste": até `cliente_ate` (UTC, texto como as outras datas), essa pessoa
-- conversa com o robô da loja como cliente. Vence sozinho em 24 h (app/tratar_como_cliente.py); ligar, desligar e
-- vencer vão para o Registro. NULL = desligado. A tabela já está na tranca por loja (migração 23); coluna nova não
-- muda a regra. Os avisos da equipe não mudam (saem pelo robô de avisos, pelo cadastro da pessoa).

ALTER TABLE numeros_de_teste ADD COLUMN IF NOT EXISTS cliente_ate TEXT;
