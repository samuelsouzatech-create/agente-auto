-- Migração 27: chamado parado fecha sozinho (Maratona 7, V1). Não apaga dado.
-- Decisão do Samuel e do analista (01/12/2026): chamado aguardando ou assumido sem nenhuma mensagem
-- (cliente, vendedor ou Léo) há handoff.fechar_parado_h horas (padrão 48) fecha sozinho com motivo
-- próprio. A coluna guarda o motivo do encerramento ('parado'); os chamados que já existiam ficam
-- com o motivo vazio (encerramento normal).
ALTER TABLE handoffs ADD COLUMN IF NOT EXISTS encerrado_motivo TEXT;
