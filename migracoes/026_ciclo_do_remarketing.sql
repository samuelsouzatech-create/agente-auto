-- Migração 26: ciclo do remarketing (Maratona 6, RG3c). Não apaga dado.
-- Decisão do analista: o cliente que volta a escrever reabre o ciclo inteiro (cutucada, 1º, 2º e 3º
-- toques), contado do novo silêncio. Cada ciclo é marcado pela última fala do cliente quando ele começou
-- (ciclo = mesma marca do silêncio da cutucada).
-- A unicidade passa a ser por ciclo: (loja, cliente, canal, ciclo, toque).
ALTER TABLE remarketing_envios ADD COLUMN IF NOT EXISTS ciclo TEXT NOT NULL DEFAULT '';

-- Os envios que já existiam entram no ciclo da última fala do cliente ANTES deles (a mesma marca que o
-- código usa: os 19 caracteres do horário do banco). Sem fala do cliente antes: ciclo ''.
UPDATE remarketing_envios r SET ciclo = COALESCE((
    SELECT LEFT(MAX(m.criado_em), 19) FROM mensagens m
    WHERE m.loja_id = r.loja_id AND m.lead_id = r.lead_id AND m.canal = r.canal AND m.direcao = 'cliente'
      AND m.criado_em <= COALESCE(r.enviado_em, r.criado_em)), '')
WHERE r.ciclo = '';

DO $$
DECLARE
    c RECORD;
BEGIN
    -- tira a unicidade antiga (loja_id, lead_id, canal, toque), qualquer que seja o nome dela
    FOR c IN
        SELECT con.conname
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        WHERE rel.relname = 'remarketing_envios' AND con.contype = 'u'
          AND (SELECT array_agg(att.attname::text ORDER BY att.attname)
               FROM unnest(con.conkey) k JOIN pg_attribute att ON att.attrelid = rel.oid AND att.attnum = k)
              = ARRAY['canal', 'lead_id', 'loja_id', 'toque']
    LOOP
        EXECUTE format('ALTER TABLE remarketing_envios DROP CONSTRAINT %I', c.conname);
    END LOOP;
END
$$;

ALTER TABLE remarketing_envios DROP CONSTRAINT IF EXISTS remarketing_envios_ciclo_toque_unico;
ALTER TABLE remarketing_envios ADD CONSTRAINT remarketing_envios_ciclo_toque_unico
    UNIQUE (loja_id, lead_id, canal, ciclo, toque);
-- o freio de 30 dias conta os toques ENVIADOS de cada cliente na loja
CREATE INDEX IF NOT EXISTS idx_remarketing_envios_lead_enviado
    ON remarketing_envios (loja_id, lead_id, enviado_em) WHERE estado = 'enviado';
