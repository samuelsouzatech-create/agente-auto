-- Migração 28: visita com data de verdade (Maratona 7, V3, item 2). Não apaga dado.
-- A ferramenta agendar_visita passa a gravar, além do texto ("sábado, 14/11, às 10:00"), a data e a
-- hora resolvidas em UTC (data_marcada, mesmo formato das outras datas do banco). A carência vale até
-- o dia da visita; no dia seguinte, às 10:00, sem venda, sai o "Conseguiu vir? Quer remarcar?"
-- (remarcar_em = quando essa mensagem saiu: uma por visita marcada). Os agendamentos que já existiam
-- ficam com as duas colunas vazias e seguem a regra antiga (carência contada do dia em que marcou).
ALTER TABLE agendamentos ADD COLUMN IF NOT EXISTS data_marcada TEXT;
ALTER TABLE agendamentos ADD COLUMN IF NOT EXISTS remarcar_em TEXT;
