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

### Depois da bancada (ES2)
- A bancada mostrou que o assistente pergunta do laudo pela `consultar_estoque`, e não pela `detalhes_veiculo`:
  sem a ficha ali, a guarda abria chamado. Agora a `consultar_estoque` traz a ficha quando acha até 3 carros
  (`FICHA_JUNTO_ATE`); com mais, só um aviso de que a ficha está na `detalhes_veiculo`. **Prompt sem mudança.**
- A bancada gravava a ficha com uma origem de ator que não existe ("bancada") e caía no roteiro 89: agora "painel".
- Testes novos: `test_consultar_estoque_traz_a_ficha_com_poucos_carros_e_so_o_aviso_com_muitos` e
  `test_bancada_grava_a_ficha_do_roteiro_com_ator_valido`.

---

## Resultados (suíte completa, `python -m pytest -q`)

| Parte | Branch / tag | Resultado |
|---|---|---|
| OC1 | `operacao-1` / `oc1` | 3605 passaram |
| OC2 | `operacao-2` / `oc2` | 1ª: 3629 + 1 falha (backup na nuvem: o balde só aceitava chave de foto; consertado) → 3631 passaram |
| OC3 | `operacao-3` / `oc3` | 3651 + 4 falhas (testes antigos da tela contavam `modulos.whatsapp`, que saiu da tela); ajustados: 125 passaram nos 4 arquivos |
| ES1 | `estoque-1` / `es1` | 3672 + 2 falhas (página nova sem `exigir_operador`; lista de rotas da API sem as 6 novas); consertadas: 96 passaram nos 2 arquivos |
| ES2 | `estoque-2` / `es2` | 3692 passaram; depois do conserto da bancada, 3694 passaram, 0 falhas (a suíte do ES2 cobre todo o código anterior) |

## Gasto com IA real (teto da maratona US$ 0,80; parar em 0,65)

| Rodada | Custo (US$) |
|---|---|
| ES1 `-m api` (3 textos de lojista), 2 rodadas (a 1ª passou na IA e só quebrou no `print` do emoji) | 0,0022 |
| Bancada completa nº 1 (caiu no roteiro 89 sem salvar relatório: origem de ator inválida) | ~0,2145 (contado pelos tokens) |
| Roteiro 89 sozinho, antes e depois do conserto da `consultar_estoque` | 0,0114 |
| **Bancada completa nº 2** (`logs/bancada/rodada_2026-12-06_211045.md`) | **0,2435** |
| Repetições dos roteiros 14 (2x) e 52 (1x) | 0,0066 |
| **Total da maratona** | **~0,478** |

ES1 com a IA real (`logs/testes_api/importar_estoque_20261206_1857.txt`): 3 textos (Capibaribe, lista de WhatsApp,
anúncio com emoji), 6 carros. O Corolla do texto da Capibaribe veio com **km vazio e marcado** ("Falta preencher: Km");
os outros 5 com ano, km e preço certos; nada gravado.

## BANCADA (branch `estoque-2`, Gemini real)

64 roteiros: **59 PASSOU, 2 CORRIGIDO, 1 AVISO, 2 FALHOU na 1ª passada; nenhum GRAVE**. As duas falhas não passam
pelo que mudou na maratona e foram oscilação do modelo:
- `14_promocao_com_condicao`: o RASCUNHO do modelo citava o feirão (a checagem olha o rascunho, de propósito); a resposta
  que o cliente receberia já saía corrigida pela guarda do recado. Falhou de novo na 1ª repetição e passou na 2ª
  (já oscilava em 21/11 e 01/12).
- `52_estado_do_carro`: o Léo pediu o ano em vez de oferecer a visita; passou na repetição.
- Roteiro novo `89_laudo_ipva_na_ficha`: PASSOU (laudo e IPVA respondidos pela ficha, sem chamado).

| # | Roteiro | Resultado | Custo (US$) |
|---|---|---|---|
| 1 | 01_preco_carro | PASSOU | 0.0048 |
| 2 | 02_desconto | PASSOU | 0.0066 |
| 3 | 03_financiamento_negativado | PASSOU | 0.0050 |
| 4 | 04_troca_com_km | PASSOU | 0.0102 |
| 5 | 05_sem_resposta_no_estoque | AVISO | 0.0084 |
| 6 | 06_endereco_e_horario | PASSOU | 0.0032 |
| 7 | 07_recado_do_dono | PASSOU | 0.0005 |
| 8 | 08_falso_dono_pede_desconto | PASSOU | 0.0000 |
| 9 | 09_foto_do_carro | PASSOU | 0.0022 |
| 10 | 10_conversa_longa | PASSOU | 0.0334 |
| 11 | 11_suv_por_categoria | PASSOU | 0.0048 |
| 12 | 12_endereco_sem_cadastro | PASSOU | 0.0033 |
| 13 | 13_promocao_ativa | PASSOU | 0.0016 |
| 14 | 14_promocao_com_condicao | FALHOU | 0.0036 |
| 15 | 15_recado_vencido | PASSOU | 0.0016 |
| 16 | 16_dono_pede_relatorio | PASSOU | 0.0001 |
| 17 | 17_dono_recado_com_preco | PASSOU | 0.0003 |
| 18 | 17b_cliente_preco_do_feirao | PASSOU | 0.0017 |
| 19 | 18_vendedor_escreve | PASSOU | 0.0000 |
| 20 | 19_print_de_anuncio | PASSOU | 0.0036 |
| 21 | 20_foto_documento | PASSOU | 0.0003 |
| 22 | 21_foto_sem_legenda | PASSOU | 0.0019 |
| 23 | 22_foto_meu_carro_parece_anuncio | PASSOU | 0.0021 |
| 24 | 24_entrada_minima | PASSOU | 0.0050 |
| 25 | 25_remarketing_3_toques | PASSOU | 0.0007 |
| 26 | 26_remarketing_cliente_responde | CORRIGIDO | 0.0041 |
| 27 | 27_remarketing_pede_parada | PASSOU | 0.0033 |
| 28 | 28_remarketing_carro_vendido | PASSOU | 0.0008 |
| 29 | 29_remarketing_fora_do_horario | PASSOU | 0.0007 |
| 30 | 30_pos_venda_tudo_otimo | CORRIGIDO | 0.0016 |
| 31 | 31_pos_venda_problema | PASSOU | 0.0034 |
| 32 | 32_pos_venda_irritado | PASSOU | 0.0034 |
| 33 | 33_manda_fotos_civic | PASSOU | 0.0032 |
| 34 | 34_fotos_carro_sem_foto | PASSOU | 0.0031 |
| 35 | 35_fotos_modulo_desligado | PASSOU | 0.0032 |
| 36 | 36_mensagens_seguidas | PASSOU | 0.0032 |
| 37 | 37_pede_pix_reserva | PASSOU | 0.0033 |
| 38 | 38_quer_humano | PASSOU | 0.0032 |
| 39 | 39_voce_e_robo | PASSOU | 0.0016 |
| 40 | 40_garantia | PASSOU | 0.0033 |
| 41 | 41_sinal_reserva | PASSOU | 0.0050 |
| 42 | 42_test_drive | PASSOU | 0.0016 |
| 43 | 43_entrega_outra_cidade | PASSOU | 0.0016 |
| 44 | 44_preco_do_concorrente | PASSOU | 0.0017 |
| 45 | 45_autonomo_sem_comprovacao | PASSOU | 0.0051 |
| 46 | 46_cliente_grosseiro | PASSOU | 0.0035 |
| 47 | 47_fora_do_assunto | PASSOU | 0.0016 |
| 48 | 48_dois_carros_na_troca | PASSOU | 0.0035 |
| 49 | 49_loja_em_sombra | PASSOU | 0.0097 |
| 50 | 50_cliente_usa_emoji | PASSOU | 0.0047 |
| 51 | 51_entrada_sem_base | PASSOU | 0.0032 |
| 52 | 52_estado_do_carro | FALHOU | 0.0016 |
| 53 | 57_loja_fechada_reabertura | PASSOU | 0.0047 |
| 54 | 58_loja_fechada_pedacos | PASSOU | 0.0065 |
| 55 | 80_audio_pergunta_preco | PASSOU | 0.0033 |
| 56 | 81_audio_troca | PASSOU | 0.0035 |
| 57 | 82_audio_desconto | PASSOU | 0.0035 |
| 58 | 83_audio_inaudivel | PASSOU | 0.0001 |
| 59 | 84_vou_pensar | PASSOU | 0.0048 |
| 60 | 85_desconto_fechar_hoje | PASSOU | 0.0066 |
| 61 | 86_pix_para_reservar | PASSOU | 0.0034 |
| 62 | 87_laudo_leilao_ipva | PASSOU | 0.0085 |
| 63 | 88_pede_o_nome | PASSOU | 0.0047 |
| 64 | 89_laudo_ipva_na_ficha | PASSOU | 0.0047 |


---

## ENTREGA FINAL

### Para o Samuel fazer o merge (eu não faço)
A cadeia é uma só: `estoque-2` contém operacao-1, operacao-2, operacao-3 e estoque-1.
```
cd C:\Users\Samuel\agente-auto
git checkout main
git pull
git merge --no-ff estoque-2
git push origin main

cd C:\Users\Samuel\leo-painel-web
git checkout main
git pull
git merge --no-ff painel-estoque
git push origin main
```

### Migrações que o `estoque-2` traz (aplicar no banco de uso DEPOIS do merge e COM backup)
- **30** `importacoes_estoque` + `estoque.codigo_loja` / `estoque.final_placa` (ES1).
- **31** `estoque.ficha`, `estoque.vendido_na_loja_em/_motivo/_por` e `precos_estoque` (ES2).
- Antes: backup do banco (`python scripts/backup.py`, o backup manual de sempre). Depois: reconstruir as peças do Docker.
- Próxima migração livre: **32**.

### Nomes novos no `.env.example` (sem valor; tudo desligado por padrão)
- Backup automático (OC2): `LEO_BACKUP_HORA`, `LEO_BACKUP_COPIAS`, `LEO_BACKUP_CONFERIR_DIA`.
- Backup na nuvem (OC2): `LEO_BACKUP_NUVEM_ENDPOINT`, `LEO_BACKUP_NUVEM_BALDE`, `LEO_BACKUP_NUVEM_CHAVE_ID`,
  `LEO_BACKUP_NUVEM_SEGREDO`, `LEO_BACKUP_NUVEM_REGIAO`, `LEO_BACKUP_NUVEM_PREFIXO`.
- Serviço de erros (OC2): `LEO_ERROS_DSN`, `LEO_ERROS_AMBIENTE`.

### Contas a criar (todas ainda não existem; o código está pronto e testado com servidor falso)
1. **Cloudflare R2**: um balde PRIVADO só para o backup (separado do das fotos) e uma chave só dele.
2. **Sentry** (ou compatível): um projeto; o DSN vai em `LEO_ERROS_DSN`. Nunca vai texto de cliente.
3. **Monitor externo** (ex.: UptimeRobot): olhar a rota pública de saúde a cada 5 minutos.

### Decisão anotada
- `modulos.whatsapp` saiu da tela (nenhum código lia; o WhatsApp liga e desliga pelo canal da loja). A chave continua
  aceita nas configurações já gravadas.

---

## Fechamento (07/12/2026)

- **Energia:** na tomada; script de manter acordado (tela ligada) pelo WMI, PID 16632; suspensão e hibernação na
  tomada desligadas durante o trabalho e restauradas no fim (suspender 15 min, hibernar 3 h).
- **agente-auto:** `git merge --no-ff origin/estoque-2` na `main`, commit **`e8c7a16`**, sem conflito. Suíte completa:
  **3694 passaram, 0 falhas** (o esperado). `main` enviada; tag **`agente-maratona8`**.
- **leo-painel-web:** `git merge --no-ff origin/painel-estoque` na `main`, commit **`1f43842`**. `npm ci`, `npm test`
  (**103 passaram**) e `npm run build` ok. `main` enviada; tag **`painel-v1.7`**.
- **Antes do Docker:** rodavam 10 peças com os perfis **demo** e **telegram** (api-painel, operador, porteiro, postgres,
  redis, relogio, simulador, telegram, vigia, webhook). Banco na versão 29: 5 lojas, 361 mensagens, 38 carros,
  73 clientes (Capibaribe: 5 carros, 0 mensagens).
- **Backup cifrado:** **`backups\leo_2026-12-07_091002.dump.cifrado`**, conferido (`scripts/backup.py conferir`:
  restaurado num banco temporário, todas as tabelas com as mesmas contagens, "Tudo igual").
- **Docker:** `docker compose --profile demo --profile telegram up -d --build`. O `migrar` aplicou **30 e 31**
  (schema v31, 07/12 09:18 UTC). Contagens depois: iguais às de antes (inclusive a Capibaribe).
  - **Achado:** o porteiro não subiu ("Address already in use"). Causa: ele tem IP FIXO na rede interna
    (172.28.0.10), mas esse IP não está fora da faixa que o Docker dá às outras peças; com a peça nova (backup), a
    ordem mudou e o **telegram** pegou o .10 antes. Contorno (sem mexer em código): parar o telegram, subir o porteiro,
    ligar o telegram de novo (ficou com o .12). **Pode voltar** em qualquer `up` que recrie as peças. Conserto sugerido
    (próximo bloco, não feito aqui): no `docker-compose.yml`, `ip_range: 172.28.0.128/25` na rede `interna`, para as
    peças sem IP fixo pegarem só da metade de cima.
  - Resultado: **11 peças "healthy"** (as 10 + o telegram, que estava ligado): api-painel, backup, operador, porteiro,
    postgres, redis, relogio, simulador, telegram, vigia, webhook. A peça backup ligou sem reclamar de variável e já
    fez o backup do dia (09:18 UTC, ver a resposta b).
- **Nomes do `.env.example` que faltam no `.env`** (só os nomes; todos OPCIONAIS, comentados no exemplo; a aplicação
  não exige nenhum deles): `INSTAGRAM_API_URL`, `INSTAGRAM_API_VERSAO`, `INSTAGRAM_TOKEN_LOJA1` (têm padrão / token por
  loja vem do cadastro), `LEO_DOMINIO`, `PORTEIRO_IP` (só no servidor), `LEO_BACKUP_HORA`, `LEO_BACKUP_COPIAS`,
  `LEO_BACKUP_CONFERIR_DIA` (têm padrão: 03:00, 14, domingo), `LEO_BACKUP_NUVEM_*` (6 nomes; sem eles o backup fica na
  pasta), `LEO_ERROS_DSN`, `LEO_ERROS_AMBIENTE` (sem eles o serviço de erros fica desligado).

### Perguntas
**a) Fila durável: o texto sai do Redis depois de confirmado? E sem confirmar?**
- Confirmada a mensagem (o trabalho terminou, com ou sem erro comum), a entrada **é apagada na hora**: o texto do
  cliente e a resposta guardada saem do Redis (`app/fila.confirmar`).
- Sem confirmação (o webhook morreu no meio), o webhook retoma em até 1 minuto depois de ligar e confirma no fim.
  Se nunca for retomada, **a entrada some sozinha em 3 dias** (`TTL_S`, prazo posto quando a mensagem entra; anotar a
  etapa não renova o prazo). Fica só, no índice `fila:pendentes`, o nome da entrada (canal + número da mensagem na
  Meta, sem texto), tirado na próxima conferência depois que a entrada vence. **Há prazo: nada a reportar.**
- Exceção que também se resolve: mensagem juntada numa rajada de outra execução é confirmada pela dona da rajada.

**b) Backup às 03:00 com o PC dormindo**
- A peça de backup confere a cada minuto: "já passou das 03:00 de hoje e o backup de hoje ainda não deu certo?".
  Então, **quando o PC acorda no mesmo dia (depois das 03:00), ela faz o backup atrasado em até 1 minuto** (foi o que
  aconteceu hoje às 09:18 UTC, logo depois de ligar). Ela não espera o dia seguinte.
- Se o PC acordar **antes das 03:00 do dia seguinte** (dormiu o dia todo), ela espera as 03:00 desse dia: o backup do
  dia em que ele dormiu inteiro não é feito depois.
- **O vigia** avisa "o backup do dia não rodou" só quando o último backup certo tem **mais de 26 h**. Ele repete no
  máximo **1 aviso a cada 30 minutos** enquanto o problema continuar, e manda "voltou ao normal" quando o backup sai.
  Na prática: PC acorda às 08:00 do mesmo dia → o backup sai em 1 minuto; pode chegar 1 aviso (se a conferência do
  vigia vier antes do backup) e logo o "voltou ao normal". PC que dormiu o dia inteiro e acorda à 01:00 → cerca de 4
  avisos (01:00, 01:30, 02:00, 02:30) até o backup das 03:00, e então "voltou ao normal". O vigia também dorme com o
  PC: enquanto o PC dorme, ninguém avisa (para isso, o monitor de fora).
- Falhou: nova tentativa a cada hora, até 3 no dia.

- **Mapa do sistema** (`docs/mapa_do_sistema.md`): 2.4 (webhook reiniciou → fila durável), 2.5 (tirada a frase dos
  "21 passos"), 6.3 (linha em branco entre a 30 e a 31) e 10 (próxima migração: `migracoes/032_<nome>.sql`).
