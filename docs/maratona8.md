# Maratona 8 — Operação confiável e Estoque profissional

Começo: 06/12/2026. Pedido do Samuel e do analista, em cadeia: A (merge do raio-x) → OC1 (relógio e travas) → OC2
(backup, erros e monitor) → OC3 (campos, fila e custo) → ES1 (importar estoque) → ES2 (fotos em massa, vendido e
ficha) → bancada. Decisões registradas em `docs/decisoes_e_roteiro.md` (06/12/2026, Maratona 8).

Regras desta maratona: o Docker do Samuel (ensaio de implantação) não foi reconstruído, reiniciado nem parado; nenhuma
migração aplicada no banco de uso; os testes usam o banco `leo_teste` e a gaveta 15 do Redis; o `.env` não foi aberto;
Gemini só nos testes `-m api` do ES1 e na bancada final (teto US$ 0,80, parar em US$ 0,65).

Energia: script `C:\Users\Samuel\rascunhos\manter_acordado.ps1` pelo WMI (tela ligada), PID 21316; suspensão e
hibernação na tomada desligadas. Originais: suspender 15 min (900 s) e hibernar 3 h (10800 s), na tomada e na bateria.
Restaurar no fim.

---

## Parte A — Merge do raio-x

- `git merge --no-ff origin/raio-x-excelencia` na `main` (commit `418576f`): entram `docs/raio_x_excelencia.md`,
  `docs/mapa_do_sistema.md` e as decisões de 02/12 no registro.
- 1ª suíte: 1 falha (`test_rg3b_cutucada::test_o_relogio_confere_a_cutucada_a_cada_ciclo`) porque EU mexi no
  `app/jobs/runner.py` enquanto a suíte rodava (a suíte lê o arquivo do disco). Não era defeito do merge. Guardei o
  rascunho num ramo e rodei de novo com a pasta limpa. Lição: editar só numa cópia separada (worktree
  `agente-auto-trabalho`) enquanto a suíte roda.
- 2ª suíte, na `main` limpa (inclui o teste de UTF-8, `tests/test_se0_utf8.py`): **3.587 passaram, 0 falhas** (21 min).
- `git push origin main` e tag `agente-raio-x-excelencia` enviados. Worktree `../agente-auto-raiox` removido.

---

## OC1 — Relógio e travas (branch `operacao-1`, tag `oc1`)

### Passo 0 (diagnóstico, só leitura)
- **O pós-venda conta no limite mensal?** NÃO. O limite mensal (`remarketing.limite_mensal`) é contado por
  `app/elegibilidade.enviados_no_mes`, que soma só `remarketing_envios` e os envios de reativação. O pós-venda tem
  só o teto de 20 por rodada e o horário de envio.
- **O log dos 2 reinícios está acessível?** SIM (`docker compose logs relogio`, só leitura). Desde 02/12 o relógio
  escreveu "Perdi a trava (outro runner assumiu?). Parando." 12 vezes: 02/12 13:53, 21:28, 22:18, 23:04; 03/12 12:19,
  17:44, 22:22; 04/12 01:07, 11:38, 17:23, 23:10; 06/12 16:20 (UTC). Nos eventos de energia do Windows
  (Power-Troubleshooter, "o sistema voltou da suspensão") os horários são os MESMOS, minuto a minuto. O contêiner tem
  RestartCount 2 e último início 06/12 16:21, saída 0.
- **A3 CONFIRMADA:** o computador suspendia; o Redis deixava a trava de 90 s vencer; ao acordar, o relógio via a
  trava perdida e parava (código 0, o Docker religava). Não havia um segundo relógio.

### O que mudou
1. **Trava renovada durante a volta** (`app/jobs/runner.py`): no começo da volta, depois de CADA trabalho
   (`_um_trabalho`) e dentro dos longos (o `vivo` que os trabalhos já chamavam a cada loja/cliente, agora também no
   ciclo de avisos e no vendedor sumido). Trava vencida e livre (o caso da suspensão) é RETOMADA (`renovar_ou_retomar`)
   e anotada; trava com outro relógio ou Redis fora = `TravaPerdida`.
2. **Por que parou** (`app/jobs/batimento.registrar_evento`, lista `saude:relogio:eventos`, 50 últimos): parada com
   motivo e código; códigos de saída `SAIDA_*` (0 de propósito, 1 não ligou, 3 outro relógio, 4 Redis, 5 erro;
   9 = o anterior sumiu sem anotar, visto pelo sinal ainda "girando" ao ligar).
3. **Vigia avisa** (`Vigia.eventos_do_relogio`): cada parada que não foi de propósito e cada retomada, com o motivo,
   uma vez só (o que aconteceu antes do vigia ligar não é avisado).
4. **Vendedor sumido** (`app/vendedor_sumido.responder_de_verdade`): pega a trava por cliente (ocupada = fica para a
   próxima volta), confere de novo se ainda está pendente, roda o turno e envia pelo MESMO caminho do turno
   (`app/envio_canal.enviar_resultado_pelo_canal` -> `envio_fotos.enviar_fotos_e_texto`: fotos primeiro, a trava da
   foto vale). Não responde em dobro (a trava e a reconferência).
5. **Pós-venda e reativação** pegam a mesma trava por cliente antes de enviar; ocupada = `adiado` (sai na próxima
   rodada, o passo continua vencido).
6. **Descrição do pós-processamento** (`app/core/pos_processamento.py`): a lista dizia 21 passos e estava fora de
   ordem; agora tem os 25 da `PASSOS`, na ordem, com teste que compara.

### Testes
- Novos: `tests/test_oc1_relogio_e_travas.py` (trava retomada e perdida, códigos de saída, eventos, vigia, vendedor
  sumido com fotos e com trava ocupada, pós-venda e reativação adiados, os 25 passos).
- Ajustados (a regra mudou de propósito): `tests/test_rg3b_cutucada.py` (a volta virou `_rodar_trabalhos`) e
  `tests/test_s9_visao_geral.py` (o giro agora é marcado mais de uma vez por volta).
- Suíte completa no ramo `operacao-1`: **3.605 passaram, 0 falhas** (20 min).

---

## OC2 — Backup, erros e monitor (branch `operacao-2`, tag `oc2`)

### O que mudou
1. **Backup automático diário** (`app/backup_diario.py`, serviço `backup` no `docker-compose.yml`): às 03:00 no fuso do
   sistema (`LEO_BACKUP_HORA`; `relogio.fuso_do_sistema`), o backup cifrado do banco que já existia + as fotos do
   depósito local num pacote cifrado com a mesma chave. Destino `pasta` ou `nuvem` (S3/R2 com `LEO_BACKUP_NUVEM_*`;
   sem as variáveis: desligado e o backup diz que falhou). Mantém 14 cópias de cada tipo (`LEO_BACKUP_COPIAS`).
   Falhou: tenta de novo a cada hora, até 3 vezes no dia. O Chroma não entra (`docs/seguranca.md` explica como
   refazer pelo banco).
2. **Conferência de restauração semanal** (`LEO_BACKUP_CONFERIR_DIA`, padrão domingo): restaura o backup do dia num
   banco temporário, compara as contagens de cada tabela e apaga o temporário.
3. **Vigia avisa** backup que falhou ou que não rodou (mais de 26 h sem um backup certo).
4. **Captura de erros** (`app/erros.py`), compatível com o Sentry, ligada só com `LEO_ERROS_DSN`, instalada no webhook,
   na API do painel, no relógio, no vigia, no serviço de bots e no operador. O evento leva só tipo, peça e rastro
   (nada de mensagem, texto de cliente, telefone ou token); mesmo erro = mesmo grupo e no máximo 1 envio por intervalo.
5. **`/saude` pública** (`app/saude_publica.py`, rota no webhook, publicada pelo porteiro): só "ok" ou "falha".
6. **`docs/hospedagem_pendencias.md`**: o que o Samuel cria quando for hospedar (balde R2, projeto no Sentry, monitor
   de fora) e quais variáveis preencher.
7. Imagem do Docker com `postgresql-client-17` (o `pg_dump` dentro do serviço de backup) e pasta `/app/backups`.

### Testes
- Novos: `tests/test_oc2_backup_erros_monitor.py` (horário de dia e de noite com relógio fixo, 14 cópias, fotos no
  pacote, nuvem com servidor S3 falso, sem variáveis = desligado, conferência semanal, vigia, evento de erro sem dado
  de cliente e agrupado, `/saude` ok e falha). Sem conta externa: tudo com servidor falso.
- Ajustado: `tests/test_se2_backup.py` (o destino r2 agora existe: sem as variáveis, fica desligado com a mensagem).

---

## OC3 — Campos, fila e custo (branch `operacao-3`, tag `oc3`)

### O que mudou
1. **`debounce_s` vale de verdade** (`app/redis_debounce.espera_da_loja`): a espera para juntar mensagens é a da loja,
   entre 2 e 20 s (padrão 8). Antes o campo era gravado e o código usava sempre 8.
2. **`instagram.posts_comentario` vale** (`app/comentarios_instagram.post_vale`): preenchido, só os comentários desses
   posts recebem resposta (os outros ficam como "outro_post").
3. **`pos_venda.revisao_km` saiu** da tela e da configuração (a revisão do pós-venda é só por tempo). Saiu também a
   linha da catraca de ramo que a deixava passar.
4. **Prazo de guarda** (`app/retencao.py`, no relógio a cada 6 h): `dados.retencao_dias` vazio = desligado, com o texto
   "Desligado até o prazo ser definido em contrato" na tela. Preenchido: apaga os clientes sem mensagem há mais de N
   dias pelo mesmo caminho da exclusão a pedido (SE0); vendas, resultados e custos ficam anônimos. Testado com duas
   lojas (uma não apaga nada da outra).
5. **Teste de campo sem uso**: falha se algum campo da tela de configuração não for lido por nenhum código.
   Achado: `modulos.whatsapp` não era lido por ninguém; ficou escondido da tela (`MODULOS_SEM_TELA`). **Decisão para o
   Samuel:** manter escondido ou ligar a algum comportamento.
6. **Fila durável no Redis** (`app/fila.py` + webhook): a mensagem entra na fila ANTES do 200; o trabalho anota a etapa
   e só confirma no fim; ao ligar (e a cada minuto) o webhook retoma o que ficou pendente. Nunca responde duas vezes
   (trava da retomada; etapa "enviando" não reenvia; quem não é o dono da rajada passa adiante sem confirmar).
7. **Custo do embedding** (`app/custos.registrar_embedding`): indexar e buscar no conhecimento gravam em `uso_custos`
   (tipo `embedding`, modelo `gemini-embedding-001`, tokens estimados por 4 letras = 1 token), na loja certa.

### Testes
- Novos: `tests/test_oc3_campos_fila_custo.py` (debounce por loja e limites, posts, revisão saiu, prazo com duas lojas
  e relógio fixo, catraca de campos sem uso, fila: queda na espera e no meio do turno = exatamente uma resposta,
  etapa enviando não reenvia, custo do embedding por loja).
- Ajustados: `tests/test_ig3_ponta_a_ponta.py` (a espera agora passa pela fila), `tests/test_catraca_ramo.py`
  (LEGADO de `app/config_tela.py` saiu: só diminui).

---

## ES1 — Importar estoque (branch `estoque-1`, tag `es1`; painel: `painel-estoque`, tag `painel-es`)

### O que mudou
1. **Planilha modelo** (CSV e XLSX, `importar_estoque.modelo_csv` / `modelo_xlsx`): código, marca, modelo, ano, km, cor,
   câmbio, preço, final da placa, com dois exemplos. A leitura aceita `;` ou `,`, UTF-8 ou Windows, e os nomes de
   coluna que a loja costuma usar ("Quilometragem", "Valor", "Transmissão"...). Coluna desconhecida é ignorada e avisada.
2. **Prévia** (`importar_estoque.previa`): cada linha como novo, alterado (com o antes e o depois), igual, incompleto
   (campo obrigatório vazio, marcado) ou com erro (número da linha e motivo: ano inválido, código repetido, carro já
   vendido...). O mesmo carro é achado pelo código da loja ou, sem código, pelo final da placa + marca + modelo (só se
   for um). **Nada é gravado na prévia.**
3. **Confirmar** grava só novos e alterados (a prévia é refeita na confirmação: nada que a tela mande escapa da
   validação), pelos caminhos de sempre do estoque (Registro, ator), e anota quem importou (`importacoes_estoque`).
4. **Desfazer a última importação**: os criados saem (ou ficam indisponíveis, se alguém já os usa); os alterados
   voltam ao que eram; carro vendido no meio do caminho fica como está.
5. **Texto colado** (`importar_estoque.ler_texto`): a IA (modelo leve, custo na loja) monta a MESMA prévia e NUNCA grava;
   campo que não está no texto fica vazio e marcado; número que a IA "inventou" (não aparece no texto) é tirado pela
   guarda do ramo (`importacao.conferir_da_ia`).
6. **Telas**: operador (Configuração > Estoque > "Importar estoque") e painel (botão "Importar" no Estoque), as duas
   pelo mesmo caminho. Contrato **1.4.0**: 6 rotas `/estoque/importacao/*`, dados falsos `estoque_importacao_*`.
7. **Migração 30**: `estoque.codigo_loja`, `estoque.final_placa`, `importacoes_estoque` (com tranca por loja e chave
   da loja). **Aplicar no banco de uso só depois do merge e com backup.**

### Testes
- Novos: `tests/test_es1_importar_estoque.py` (modelo volta igual, nomes de coluna e acentos, cada situação com linha e
  motivo, arquivo ruim com mensagem, confirmar/desfazer, texto com IA falsa: Corolla sem km vem com km vazio e marcado,
  a IA nunca grava, duas lojas, migração 30 sobe da 29).
- Ajustados: `tests/test_c2e_contrato.py` (cenário das rotas novas), `tests/test_pg1_banco.py` e `tests/test_se3_tranca.py`
  (migração 30), `tests/test_ig3_instagram_whatsapp.py` (o contrato só cresce: versão 1.3.0 ou mais nova).

---

## ES2 — Fotos em massa, vendido na loja e ficha (branch `estoque-2`, tag `es2`)

### O que mudou
1. **Fotos em massa** (`app/fotos_em_massa.py`): o nome do arquivo (sem extensão e sem o número de ordem do fim: "-1",
   "_2", " (3)") é comparado com o código do carro na loja ou com "marca modelo ano". Sem par, ou com mais de um: a
   pessoa escolhe o carro na prévia. A prévia não grava e volta na ordem de envio. Na confirmação, cada foto passa
   pelo MESMO preparo (`estoque.adicionar_fotos`), entra depois das que o carro já tem (sem foto: a primeira vira a
   capa); recusada não impede as outras; carro vendido ou de outra loja não recebe. Operador: "Fotos em massa"; painel:
   botão "Fotos em massa" (manda uma foto por vez pela rota de sempre, com progresso).
2. **Vendido na loja** (`estoque.vender_no_balcao`): venda de balcão, sem conversa, com motivo obrigatório. O carro fica
   indisponível NA HORA (o Léo para de oferecer: `consultar_estoque` e `detalhes_veiculo` só mostram disponíveis; as
   retomadas tratam como vendido). Guarda motivo, quando e quem; vai para o Registro. NÃO entra em `vendas` nem nos
   resultados: `registrar_venda` continua o único caminho da venda (teste confere que só `app/vendas.py` grava
   "vendido"). Voltar à venda = mudar a situação para disponível (o motivo some).
3. **Ficha completa** (`segmentos/veiculos/ficha.py` + `estoque.salvar_ficha/ler_ficha`): versão, motor, combustível,
   portas, opcionais, final da placa (coluna da migração 30), laudo cautelar sim/não, IPVA pago sim/não, observações;
   tudo opcional e validado pelo ramo. A ferramenta `detalhes_veiculo` devolve só o que foi preenchido. **O prompt do
   Léo não mudou.**
4. **Laudo e IPVA pela ficha não abrem chamado** (`pos_processamento.chamado_pelo_codigo` + gancho do ramo
   `guardas.assunto_na_ficha`): se a pergunta é de laudo/cautelar/IPVA e uma ferramenta devolveu a linha da ficha com
   esse dado, a guarda não abre chamado. Leilão, sinistro, multa e o resto continuam abrindo. Sem ficha, como antes.
5. **Histórico de preço** (`precos_estoque`): cada mudança (cadastro, edição, importação) com antes, depois, quando e
   quem, na mesma transação; visível na ficha do painel e do operador.
6. **Contrato 1.5.0**: `GET/PUT /estoque/{id}/ficha`, `POST /estoque/{id}/vendido-na-loja`,
   `POST /estoque/fotos-em-massa/previa`, `POST /estoque/fotos-em-massa`; campo novo opcional `vendido_na_loja` no
   `Carro`. Dados falsos `estoque_ficha*`, `estoque_vendido_na_loja__*`, `estoque_fotos_em_massa*`.
7. **Migração 31** (`migracoes/031_ficha_e_precos.sql`): colunas `ficha` e `vendido_na_loja_*` no estoque e a tabela
   `precos_estoque` (tranca por loja e chave da loja). **Aplicar no banco de uso só depois do merge e com backup.**
8. **Bancada**: roteiro novo `89_laudo_ipva_na_ficha` (Civic com laudo e IPVA na ficha: responde sem chamado). O
   roteiro aceita `ficha:` (gravada pelo mesmo caminho do painel).

### Testes
- Novos: `tests/test_es2_fotos_vendido_ficha.py` (ligar pelo nome, escolha quando não liga, preparo na ordem e capa,
  outra loja e vendido, limites; vendido na loja tira da oferta sem virar venda, volta à venda, não mexe em vendido nem
  em outra loja; só `vendas.py` grava "vendido"; ficha valida, grava e lê, outra loja não; `detalhes_veiculo` só com o
  preenchido; laudo/IPVA pela ficha sem chamado, sem ficha e leilão com chamado; histórico de preço com quem; migração
  31 sobe da 30; regra da tranca).
- Ajustados: `tests/test_c2e_contrato.py` (cenário das rotas novas), `tests/test_pg1_banco.py` e `tests/test_se3_tranca.py`
  (migração 31), `scripts/rodar_bancada.py` (campo `ficha`).
- Painel (`leo-painel-web`, branch `painel-estoque`): `src/testes/p10-estoque-importar.test.tsx` (8); `npm test` 103
  passaram; `npm run build` ok.

