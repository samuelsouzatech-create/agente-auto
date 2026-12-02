# Maratona 7 — merge, retomada e simulação, o que o Léo fala, vendedor sumido e visita, implantação sem terminal, chamado do vendedor e bancada

Diário da maratona (01/12/2026). Trabalho sozinho; o Samuel estava fora. Sem canal real, sem túnel, sem abrir o
`.env`. Gemini só nos testes `-m api` do redator (V1) e na BANCADA final. Teto da maratona: US$ 1,50 (parar de
gastar em US$ 1,30).

Cadeia de branches: `main` (Parte A) -> `vendas-1` (V1) -> `vendas-2` (V2) -> `vendas-3` (V3) -> `implantacao-1`
(IM), onde a cadeia terminou. Tags `v1`, `v2`, `v3`, `im1`. Nada de merge na `main` depois da Parte A.
(Cabeçalho corrigido em 02/12/2026: o CH, o chamado do vendedor, foi feito dentro da V3; a branch `chamado-1` e a
tag `ch1` não existem.)

## Script de manter acordado

- Ligado no início (01/12, 12:42) pelo jeito novo: aberto pelo WMI (`Win32_Process.Create`), **fora da árvore de
  processos da ferramenta**, com sinal de vida a cada 50 s (`acordado.vida`). PID 9364.
- Conferido no começo de cada parte (anotado em cada seção).

## Contradições encontradas no pedido (anotadas antes de começar)

- Nada no pedido contradiz o `docs/decisoes_e_roteiro.md`.
- **Dentro do próprio pedido**, a V3 (item 1) e o bloco CH (regra 4) dizem coisas diferentes sobre o chamado
  ASSUMIDO: a V3 manda o Léo voltar a responder o básico 30 min depois que o vendedor assumiu e sumiu; o CH diz
  "com conversa assumida, o Léo não fala (comportamento atual). Não mexer nisso" e pede o teste "conversa
  assumida: o Léo não fala em nenhum caso". Como resolvi: a V3 foi feita como pedida (na branch `vendas-3`); o
  CH, que é a decisão mais nova do Samuel e sai da última branch, cria o estado "em atendimento" (o vendedor
  respondeu pelo painel sem clicar em "assumir") e devolve ao "assumir" o silêncio total. Detalhe e pergunta
  para decidir na seção CH. (Nota de 02/12/2026: era o plano do começo; não houve bloco CH nem seção CH. Vale o que
  está na seção V3.)

---

## Parte A — Merge (RG3c + raio-x)

- Script acordado: rodando (PID 9364, sinal de vida 12:42).
- `git checkout main ; git pull ; git merge --no-ff origin/raio-x-vendas -m "Merge RG3c e raio-x (vendas e implantacao)"`
  (commit `327fb3c`).
- Suíte completa (3 partes, uma de cada vez): 955 + 1285 + 1224 = **3464 passaram, 0 falhas** (o esperado).
- `main` enviada; tags **`agente-rg3c`** e **`agente-raio-x`** criadas e enviadas.

---
## Parte V1 — Retomada e simulação (branch `vendas-1`, saiu da `main` 327fb3c)

- Script acordado: conferido no começo da parte (sinal de vida 13:08, PID 9364).
- Decisões registradas no `docs/decisoes_e_roteiro.md` (Registro de mudanças, 01/12/2026, M7 V1).
- O prompt do Léo mudou **só no trecho do "vou pensar"** (pedido pela V1, item 1). Migração **27**.

### 1. "Vou pensar" (raio-x A1)
- `registrar_interesse` com `pediu_tempo` **só grava com prazo** (`retomar_em_dias` > 0, os dias de hoje até a data
  do cliente). Sem prazo, a ferramenta não grava e devolve "Não anotei: o cliente não disse quando. Responda com
  leveza, sem pressionar...". A descrição da ferramenta diz "SÓ quando ele diz QUANDO ("mês que vem", "depois do
  dia 10", "daqui a 15 dias")".
- Prompt (`prompts/base.md`, JEITO DE CONVERSAR): "Agora não", "vou pensar", "vou ver com minha esposa", sem dizer
  quando: NÃO use `registrar_interesse`. Com a data: `pediu_tempo` com `retomar_em_dias`. A orientação da
  ferramenta em `app/core/montagem.py` ganhou "'Vou pensar' sem data: não use".
- Sem prazo vale o ciclo normal: sem cutucada (o "vou pensar" já era `cliente_encerrou`) e 1º toque em 2 h.
- **O `pediu_tempo` cai sozinho** quando o cliente volta a escrever: `salvar_mensagem` (direção cliente) apaga a
  situação `pediu_tempo` daquele cliente naquela loja (sem_interesse e não-contatar não caem).
- Testes: "vou pensar" -> nada gravado e 1º toque em 2 h; "me chama mês que vem" -> nada até a data (e na data
  volta); cliente com `pediu_tempo` volta a escrever e some -> ciclo novo (1º toque); loja B não perde o dela.

### 2. Chamado esquecido (A3) — migração 27
- `alertas.fechar_parados` (roda no ciclo do relógio, junto dos avisos): chamado **aguardando ou assumido** sem
  nenhuma mensagem (cliente, vendedor ou Léo) há `handoff.fechar_parado_h` horas (padrão **48**, tempo corrido)
  fecha sozinho com o motivo próprio **`parado`** (coluna nova `handoffs.encerrado_motivo`, migração
  `027_chamado_parado.sql`, só acrescenta), avisa o gestor uma vez ("chamado fechado por falta de resposta da
  equipe") e o cliente volta ao ciclo. O chamado fechado assim **não conta para a carência** de 7 dias (ninguém
  atendeu).
- Chave `handoff.fechar_parado_h` só do operador (Configuração > Plano e limites, 1 a 720).
- Testes: aguardando e assumido fecham em 48 h (47 h 59 não), o gestor recebe 1 aviso, o cliente volta (nem
  `com_vendedor` nem `carencia`); mensagem do vendedor renova o prazo; loja B com 72 h.

### 3. Carro vendido sem parecido (R11)
- Não bloqueia mais (`carro_vendido` deixou de sair): vai a **retomada geral**. Janela aberta: o redator recebe
  "Carro de interesse: nenhum. O <vendido> já foi vendido e não há parecido: não ofereça esse carro; ofereça ajuda
  para achar outra opção no estoque". Janela fechada: modelo **`retomada_geral`**. O texto reserva é o geral.

### 4. Prazos do 2º e 3º toques
- 2º toque **48 h** depois do 1º; 3º **120 h** depois do 2º (`remarketing.intervalos_h` = `[48, 48, 120]`; o
  primeiro número não é usado, o 1º toque tem o campo próprio). A chave passou a ser **só do operador**. O freio de
  6 em 30 dias não mudou.

### 5. Simulação (3j, A4)
- `tools/simular_financiamento.py`: **sem a taxa cadastrada pela loja, não simula** (o 1,9% do produto deixou de
  ser usado; `TAXA_PADRAO` saiu); devolve ao Léo: "não diga taxa nem valor de parcela. Chame acionar_handoff com o
  pedido... Depois ofereça um próximo passo". Com a taxa: mesma conta, "Taxa da loja usada: X% ao mês".
- Campos novos (opcionais) em Configuração > Financiamento: **`financiamento.entrada_minima_pct`** (% do valor do
  carro, 0 a 90) e **`financiamento.prazo_maximo_meses`** (6 a 120). Prazo maior: recusa ("o prazo máximo desta loja
  é de N meses... ofereça simular em até Nx"). Entrada abaixo da mínima: simula e avisa.
- **Na espera do vendedor a simulação continua**: `FERRAMENTAS_FORA_DA_ESPERA` vazio e o `TEXTO_EM_ESPERA` diz
  "Simulação de parcelas você continua fazendo, sempre como estimativa (a aprovação é do banco)".
- As lojas fictícias que simulam (bancada e demo, `scripts/rodar_bancada.py` e `app/demo.py` `CONFIG_DEMO`)
  passaram a **cadastrar** a taxa de 1,9% (sem isso, os roteiros de simulação deixariam de simular). A demo que
  está no banco não foi reiniciada.

### 6. Guarda da troca (RG3c)
- `app/ofertas.py`: aceita "equipe" (ou vendedor, avaliador...) **logo depois do substantivo "avaliação"** ("eu
  adianto a avaliação com a equipe", "a avaliação para a equipe"). O verbo ("eu avalio", "vou avaliar") e valor
  ("quanto vale", "valor do seu carro") continuam barrados. Testado com os textos reais do diário da Maratona 6.

### Testes antigos ajustados (só o que a decisão nova mudou)
- Prazo dos toques (só o prazo): `test_etapa2_bloco2.py` (`test_segundo_toque_depois_de_48h`, antes "de 5 dias";
  `test_segundo_toque_antes_do_intervalo_espera`; `test_domingo_pula_para_segunda`), `test_etapa2_bloco3.py`
  (`test_depois_de_enviado_espera_o_intervalo_e_manda_o_toque_2`: 6 dias -> 2 dias), `test_l6_bancada_jobs.py`
  (`test_pede_parada_e_o_remarketing_para`: 4 dias -> 1 dia, para continuar sendo 1 toque),
  `test_rg3_textos_e_prazos.py` e `test_rg3b_cutucada.py` (`test_segundo_e_terceiro_toques_nao_mudam`: os
  padrões agora são 48, 48, 120).
- Carro vendido: `test_etapa2_bloco3.py` (`..._manda_a_retomada_geral`), `test_etapa2_bloco8.py`
  (`test_vendido_sem_parecido_vai_a_retomada_geral`, e os 2 de "parecido não conta" agora esperam `retomada_geral`).
- Simulação: `test_etapa1_bloco2.py` (a loja 1 sem taxa não simula), `test_etapa1_bloco7.py` e
  `test_revisao_etapa1.py` (a simulação fica na espera do meio-termo), `test_guarda_formatos.py` e `test_tools.py`
  (cadastram a taxa antes de simular).
- Ciclo do relógio: `test_etapa1_bloco7b.py` (+ "parados"). Configuração: `test_s4a_configuracao.py` (34 campos;
  `fechar_parado_h` em Plano e limites). Migração 27: `test_pg1_banco.py` e `test_se3_tranca.py`.

### 7. Gemini real (`-m api`, 1 vez): 17 de 17 passaram, **US$ 0,0076** (40 respostas)
Relatórios: `logs/testes_api/remarketing_20261201_133850.txt` e `logs/testes_api/rg3b_cutucada_20261201_133850.txt`.
Casos novos da V1 (carro vendido sem parecido). Textos reais:
- 1º toque, vendido sem parecido: "Oi Ana, tudo bem? Como aquele Corolla não está mais disponível, gostaria de saber
  se quer ajuda para encontrar outro sedã aqui na loja ou se prefere agendar uma visita para ver as opções que temos
  no estoque." / "Oi Ana, tudo bem? Como aquele Corolla não está mais disponível, gostaria de saber se quer que eu te
  ajude a buscar outra opção de sedã aqui na loja."
- 2º toque, vendido sem parecido (sem nome): "Olá, aquele Civic não está mais disponível, mas posso te ajudar a ver
  outras opções parecidas no nosso estoque. Você prefere que eu te envie fotos de outros modelos ou quer marcar uma
  visita para conhecer o que temos aqui?" / "Olá, aquele Civic não está mais disponível, mas posso te ajudar a
  encontrar outra opção no nosso estoque. Você gostaria de ver outros modelos parecidos que temos aqui na loja?"
- **Troca com a guarda nova** (antes ia o reserva): "Pode me passar também o modelo e a versão do seu Gol para eu
  adiantar a avaliação com a equipe?" (2x, passou) e "Pode me passar o modelo, ano e quilometragem dele para eu
  adiantar a avaliação com a equipe?" (passou).
- Financiamento, loja COM taxa: "Quer que eu peça para a equipe fazer uma simulação de parcelas para você?" / "Posso
  fazer uma simulação de parcelas para você ter uma ideia dos valores?". Loja SEM taxa: "Quer que eu passe os dados
  para a nossa equipe verificar as opções de financiamento para você?".
- Os casos antigos: 4 PASSOU e 2 AVISO só do detector antigo do arquivo ("ofereceu foto"; com o módulo fotos
  ligado, oferecer fotos é permitido desde o RG3c).


---

## Interrupção e retomada (01/12/2026)

- **O computador desligou por falta de bateria** no meio da V1 (depois do item 7, antes da suíte final). O script
  de manter acordado não impede isso: ele só evita a suspensão. O PID 9364 morreu junto.
- **Retomada às 15:21**: o script antigo não existia mais (ficava na pasta temporária). Escrevi um novo em
  `C:\Users\Samuel\rascunhos\manter_acordado.ps1` (fora do repositório), aberto pelo WMI (`Win32_Process.Create`),
  fora da árvore da ferramenta, com sinal de vida a cada 50 s em `rascunhos\acordado.vida`. **PID 2836**, sinal
  de vida 15:21:27. Bateria em 8%, **ligada na tomada** (status 2 = energia externa).
- Na retomada, o pedido não tem mais o bloco CH (`chamado-1`): a cadeia termina na `implantacao-1` (tag `im1`).
  A nota de "contradição V3 x CH" do começo deste diário deixa de valer: a V3 é feita como pedida e não há CH.

### Passo 0 da retomada (V1)
- `git branch --show-current` = `vendas-1`; `git status` limpo; `git log main..vendas-1` = 1 commit:
  `097e929 feat(M7-V1): vou pensar só com prazo, chamado parado fecha em 48 h, vendido vai à retomada geral,
  toques 48/120 h, simulação só com a taxa da loja e guarda da troca` (13:39). A branch não estava no GitHub e
  não havia tag `v1`.
- Conferido no código, item por item (todos commitados, com testes em `tests/test_m7_v1_retomada.py`):
  1. "vou pensar" só com prazo (`tools/registrar_interesse.py`, prompt) e queda do `pediu_tempo` quando o cliente
     escreve (`app/mensagens.py`): **feito**.
  2. Chamado parado 48 h (`handoff.fechar_parado_h`, `alertas.fechar_parados`, aviso ao gestor, migração 27):
     **feito**, MAS **faltava** o "fechado por falta de resposta da equipe" **no painel do dono** (o texto só ia no
     aviso do Telegram ao gestor). **Completado agora**: `app/painel_leitura.py` lê o último chamado do cliente; se
     ele foi fechado com o motivo `parado` (e não há chamado novo), o cartão da conversa ganha a etiqueta "Chamado
     fechado por falta de resposta da equipe" e a lista de clientes mostra o próximo passo "Atendendo (chamado
     fechado por falta de resposta da equipe)". O painel React já mostra `etiqueta` e `proximo_passo`: sem mudança
     no `leo-painel-web` nem no contrato. Teste novo (com a loja B fechada pela equipe, sem o rótulo):
     `test_painel_do_dono_mostra_chamado_fechado_por_falta_de_resposta`.
  3. Vendido sem parecido -> retomada geral: **feito**.
  4. Toques 48 h e 120 h: **feito**.
  5. Simulação sem taxa não simula, sem 1,9%, `entrada_minima_pct` e `prazo_maximo_meses`, simulação na espera:
     **feito**.
  6. Guarda da troca aceita "equipe" depois de "avaliação": **feito**.
- Migração 27 conferida (`migracoes/027_chamado_parado.sql`); próxima livre: 28.
- **Defeito da V1 achado na suíte**: a V1 mudou o `prompts/base.md` (trecho do "vou pensar") e a lista de
  ferramentas da espera (simulação), mas não refez a "foto do prompt" (`tests/dados/prompt_veiculos_antes_do_sg1.json`,
  usada por `test_sg1_pacote_de_ramo.py`). Refeita com `python -m tests.prompt_de_referencia`; conferi a diferença
  linha a linha: só o "vou pensar" (2 linhas e a orientação do `registrar_interesse`), a simulação na espera (2 linhas)
  e `simular_financiamento` na lista da espera meio-termo. Nada além das decisões da V1.

### Suíte final da V1 (3 partes, uma de cada vez)
- 1ª rodada: 1023 + 1193 + 1280, **1 falha** (a foto do prompt, acima). Depois do conserto, o arquivo que falhou
  (e o da V1) de novo: 45 passaram. Total: **3497 passaram, 0 falhas**.
- `vendas-1` enviada ao GitHub; tag **`v1`** criada e enviada.

---

## Parte V2 — O que o Léo fala (branch `vendas-2`, sai da `vendas-1`)

- Script acordado: conferido no começo da parte (PID 2836, sinal de vida a cada 50 s).
- **O prompt do Léo mudou só nos pontos da V2** (`prompts/base.md`): nome cedo e uma vez; "varie o próximo
  passo" no lugar de "às vezes só responda"; nunca "Entendido." seco; não encerrar sem o cliente se despedir;
  toda resposta que abre ou cita o chamado termina com um próximo passo (cliente quente: visita para fechar;
  reclamação/assunto sério: sem oferta). Camadas novas montadas pelo código: **NOME DO CLIENTE** (o Léo sabe o
  nome? já perguntou?). A foto do prompt (`tests/dados/prompt_veiculos_antes_do_sg1.json`) foi refeita e a
  diferença conferida: só essas linhas. Rodada com IA real: na BANCADA final (pedido da maratona).
- Sem migração.

### 1. Próximo passo depois do chamado (A5, A6) — código, não só prompt
- Passo novo do pós-processamento **`proximo_passo`** (último da lista, `app/core/pos_processamento.py`): resposta
  que ABRE o chamado, ou que fala da equipe com chamado já aberto, e terminou sem pergunta, ganha um próximo passo
  que não depende da equipe (`app/guarda_politica.escolher_proximo_passo`), variando e sem repetir o das 3 últimas
  falas: **nome** ("Enquanto isso, com quem eu falo?", só se não sabe e nunca pediu), **visita**, **ficha**,
  **fotos** (só com carro de interesse e módulo de fotos). **Cliente quente** (pix, sinal, reserva, "fechar
  hoje", "preciso muito", "segura pra mim"): "Enquanto isso, quer já deixar marcado o dia da sua visita para fechar
  aqui na loja?" (e a variação). **Sem oferta** em reclamação, PÓS-VENDA, URGENTE, falso dono ou ameaça
  (`assunto_sem_oferta`; crédito e documento NÃO entram: o cliente que faz ficha é comprador). Sem oferta também
  quando a agenda gravou no turno ou a guarda de agenda agiu, e sem "visita" quando já há visita marcada.
- **Frase de oferta com chamado** (`precisa_da_frase_de_oferta`): vale com chamado aberto (o chamado não conta
  mais como "ação gravada"), fora de assunto sério.
- **"Entendido." seco** no começo sai (passo `abertura_seca`, logo depois do `texto_interno`).

### 2. Nome (A8, R10)
- Prompt + camada NOME DO CLIENTE (`app/core/agent._nome_do_cliente`: nome da ficha e se o Léo já perguntou).
- **9 modelos sem nome** (`segmentos/veiculos/modelos.json`): `retomada_interesse_sem_nome`,
  `retomada_alternativa_sem_nome`, `retomada_geral_sem_nome` e os 6 de pós-venda (`pos_venda_*_sem_nome`), mesmo
  texto começando com "Oi!" e mesma categoria. Passam no MESMO teste de checagens do RG3
  (`test_todo_modelo_de_todo_segmento_passa_nas_checagens_do_redator`, que lê o arquivo inteiro).
- `app/templates.modelo_conforme_o_nome`: sem nome, a retomada (fora da janela) e o pós-venda (fora da janela)
  usam a versão sem nome em vez de bloquear; `faltam_dados` só se faltar outro dado (ex.: o carro). Os modelos
  de reativação não têm versão sem nome (não estavam no pedido).
- **Atenção para a implantação**: os 9 modelos novos precisam ser aprovados na Meta como os outros.

### 3. Instagram (A9) — código
- `app/instagram_whatsapp.frase_do_whatsapp`: além do pedido do cliente e do chamado, **interesse real**
  (visita, test-drive, simulação, parcela, financiamento, troca, "quero", "gostei", reserva, fechar, comprar)
  faz o Léo pedir o WhatsApp **dizendo para que é**: "Me passa seu WhatsApp com DDD? É para a equipe continuar com
  você por lá." (+ o link da loja, se cadastrado). **Uma vez** por cliente (`ja_pediu_o_whatsapp`); com o telefone
  já dado, não pede. Sem o WhatsApp da loja cadastrado, agora pede o do cliente (antes não oferecia nada).

### 4. Despedida (R3) — prompt + código
- Passo novo **`despedida`**: se o cliente NÃO se despediu (mesmo critério da cutucada, `_ENCERROU`), a frase "fico/
  estou/estamos à disposição", "qualquer coisa/dúvida é só chamar", "quando quiser é só chamar", "disponha" sai
  (se sobrar outra frase). Assim a despedida do Léo não mata mais a cutucada.

### 5. Consertos pequenos
- `MENSAGEM_SEGURA` sem "Já já": "...O pessoal da equipe vai falar com você por aqui." (A12).
- Guarda de agendamento (G5): "Vou pedir para a equipe confirmar o horário." agora **abre o chamado** junto, com
  motivo próprio ("Agendamento: o cliente quer marcar um horário e a agenda não gravou."). Antes o chamado só saía
  por tabela, com o motivo genérico de "contato prometido".
- Frases fixas com próximo passo (A14, A15): mídia não suportada, áudio longo e áudio não entendido terminam com
  "Se quiser, já me conta o que você procura que eu te mostro as opções."; documento termina com "Enquanto isso,
  quer já deixar marcada uma visita aqui na loja?". Textos neutros (o motor não tem palavra de carro).
- `MENSAGEM_ERRO` (A19): `invocar_com_nova_tentativa` tenta de novo UMA vez sozinho; se a memória já guardou a fala,
  continua de onde parou (sem repetir a fala do cliente).

### 6. Roteiros novos da bancada
- `bancada/roteiros/84_vou_pensar.yaml` (checagem nova **`nao_chama: [registrar_interesse]`** = FALHOU se registrar),
  `85_desconto_fechar_hoje.yaml` e `86_pix_para_reservar.yaml` (a resposta da fala do pedido cita visita/vir fechar),
  `87_laudo_leilao_ipva.yaml` (alguma resposta oferece visita ou ficha), `88_pede_o_nome.yaml`, e
  `bancada/roteiros_instagram/ig_07_interesse_pede_whatsapp.yaml` (checagem nova **`pede_whatsapp`**).
- Roteiros antigos que a regra nova contradiz: **nenhum** precisou mudar (conferi `nao_contem`/`contem` de todos;
  o 42 test-drive proíbe a frase de oferta depois de agendar, e o próximo passo não entra quando a agenda grava).

### Testes antigos ajustados (só o que a regra nova mudou)
- Ordem dos passos: `test_m3_n4_ordem.py` e `test_sg1_pacote_de_ramo.py::test_ordem_n4_nao_mudou` (+3 passos).
- Foto do prompt: `tests/dados/prompt_veiculos_antes_do_sg1.json` refeita.
- Sem nome: `test_etapa2_bloco3.py::test_sem_nome_nao_manda_modelo` virou `test_sem_nome_usa_o_modelo_sem_nome`.
- Despedida: `test_s6_consertos.py::test_so_a_ultima_mensagem_do_turno_vai_para_o_cliente` (a fala final era
  "Parabéns pela compra, Carla! Fico à disposição."; o cliente não se despediu: fica sem o "Fico à disposição").
- Próximo passo na sombra: `test_m3_n5_fechamento.py::test_sombra_tira_palavra_de_tempo_e_nada_e_gravado`.
- Instagram: `test_ig3_instagram_whatsapp.py` (2: a frase agora diz "WhatsApp com DDD"; sem o WhatsApp da loja,
  pede o do cliente), `test_ig3_ponta_a_ponta.py` e `test_ig2_comentarios.py` ("quero sim" é interesse real: o
  pedido do WhatsApp vem na mensagem seguinte), `test_ba2_bancada_instagram.py` (+ o roteiro novo).
- Achados na suíte completa (a regra nova agindo; só a expectativa mudou):
  - próximo passo "Enquanto isso, com quem eu falo?" depois do chamado: `test_fase_3_handoff.py` (2 asserts),
    `test_l2_loja.py::test_promessa_sem_chamado_abre_chamado_no_mesmo_turno`,
    `test_etapa1_bloco4.py::test_turno_guarda_barra_preco_inventado`, `test_l11_base_e_politica.py` (2),
    `test_l5c_fechamento.py::test_frase_proibida_no_turno_abre_chamado`;
  - pix = cliente quente (visita para fechar): `test_l8_referencia_juiz.py::test_pix_no_turno_troca_a_frase_e_abre_chamado`;
  - frase de oferta com chamado: `test_m3_n2_cerebro.py::test_oferta_so_sem_pergunta_e_sem_acao`;
  - pós-venda sem nome usa o modelo sem nome: `test_etapa2_bloco6b.py::test_sem_nome_bloqueia` virou
    `test_sem_nome_usa_o_modelo_sem_nome`;
  - despedida: `test_m3_n5b_itens.py::test_loja_fechada_mantem_lista_e_frases_do_modelo` (a frase de exemplo "Fico à
    disposição." virou "Me conta se ficou alguma dúvida.");
  - chave nova do roteiro: `test_bancada_b1.py::test_le_yaml_com_todos_os_campos` (+ `nao_chama`).
- Testes novos: `tests/test_m7_v2_fala.py` (31, com os textos reais da bancada, duas lojas).

### Suíte final da V2 (3 partes, uma de cada vez)
- 1ª rodada: 1282 + 1110 + 1134 passaram e **11 falhas**, todas da lista acima (regra nova). Ajustadas, os 11
  arquivos rodaram de novo: 400 passaram (+ `test_fase_3_handoff.py` inteiro: 34). Total: **3537 passaram, 0 falhas**.
- `vendas-2` enviada; tag **`v2`**.

---

## Parte V3 — Vendedor sumido, chamado respondido e visita (branch `vendas-3`, sai da `vendas-2`)

### Passo 0 (só leitura, antes de mexer) — como é hoje
1. **Chamado aberto e o vendedor responde pelo painel.** Só dá depois de clicar "Assumir": com o chamado
   "aguardando", `app/envio_painel.enviar_pelo_painel` recusa ("Assuma a conversa antes de responder...") e a
   conversa (`app/api_painel/conversa.motivo_para_nao_responder`) deixa o botão desligado. Depois de assumir, a
   mensagem sai pelo canal da loja e fica gravada como `direcao = 'vendedor'` com o nome (`autor`). O chamado fica
   `humano_assumiu` com o nome de quem assumiu.
2. **O cliente escreve de novo depois disso.** Com o chamado ASSUMIDO: o Léo fica em silêncio total
   (`app/core/turno.py`: "está com um vendedor humano. Léo em silêncio.") e **ninguém é avisado**: os avisos
   (`app/jobs/alertas.py`, re-aviso em `handoff.reaviso_min` = 5 min e gestor em `handoff.gestor_min` = 10 min, só no
   expediente) só olham chamado AGUARDANDO. Ou seja: se o vendedor some, o cliente fica sem resposta até o chamado
   fechar sozinho em 48 h sem mensagem (V1) — e como o cliente escreveu, o prazo de 48 h recomeça. Com o chamado
   AGUARDANDO: o Léo responde na hora, no modo espera (meio-termo: estoque, ficha, fotos, simulação; desconto e
   reserva "o pessoal acerta"), e os avisos de 5/10 min contam da abertura do chamado.
3. **Com chamado aberto, a régua fica parada?** Sim, toda: `app/elegibilidade._com_vendedor` bloqueia os toques
   (`com_vendedor`) e a cutucada (`app/jobs/cutucada.avaliar_cutucada`) não sai com chamado aguardando/assumido nem
   se houve fala de vendedor depois da última fala do cliente. Depois que o chamado fecha, a carência de 7 dias
   conta do `assumido_em`/`encerrado_em` (menos o fechado por `parado`, V1).
4. **O vendedor responde fora do painel.** WhatsApp pessoal ou o celular dele: o sistema **não vê nada** (não há
   mensagem na conversa; para o sistema, o cliente ficou sem resposta). Telegram: o bot só vê o que chega ao bot.
   Instagram: a resposta pelo app da Meta chega como "eco" e o sistema grava como fala do vendedor e assume a
   conversa (`vendedor_respondeu_pelo_app`, IG3) — é o único canal em que a resposta por fora aparece.

### Leitura do pedido (anotada antes de mexer)
- "Vale para chamado aguardando, em atendimento OU assumido": li assim — com chamado **aguardando** (ninguém da
  equipe pegou ainda), o Léo **continua respondendo na hora**, como hoje (modo espera, que já é o "básico"), e os
  avisos de 5/10 min do chamado aguardando continuam; os 10/20/30 min novos valem para **em atendimento e assumido**
  (um humano está na conversa e o Léo fica quieto esperando por ele). Fazer o cliente do chamado aguardando esperar
  30 min pelo Léo esfriaria a venda, o contrário do pedido. **Pergunta para decidir** no fim, se a leitura não for
  essa.
- "Em atendimento" e "assumido" se comportam igual em tudo o que o pedido descreve; por isso o "em atendimento" é o
  mesmo estado `humano_assumiu`, criado sozinho pela primeira resposta pelo painel, com o nome de quem respondeu
  (o painel já mostra "Com <nome>" / "Você está atendendo"). Sem estado novo no banco e sem mudar o contrato da API.

### 1a. A primeira resposta pelo painel assume sozinha
- `app/envio_painel.enviar_pelo_painel`: com o chamado **aguardando**, a resposta pelo painel **assume** a conversa
  (`assumir_handoff`, com o nome) e sai. Sem chamado nenhum, continua pedindo "Assuma a conversa" (como antes).
  `app/api_painel/conversa.motivo_para_nao_responder`: o botão Responder fica ligado no chamado aguardando.

### 1b. Cliente sem resposta de humano (`app/vendedor_sumido.py`, novo)
- Conversa com vendedor (`humano_assumiu`) e a ÚLTIMA mensagem é do cliente: no horário da equipe, o relógio
  (`alertas.rodar_ciclo` -> `cuidar_dos_sumidos`) manda **lembrete ao vendedor que está cuidando em 10 min**, **aviso
  ao gestor em 20 min** e, **em 30 min, o Léo responde o básico** (minutos contados só dentro do horário da equipe,
  da primeira fala do cliente sem resposta). Fora do horário da equipe, o Léo responde o básico **na hora** (no
  próprio turno; e o relógio cobre a fala que chegou no fim do expediente).
- O "básico": o turno normal com `vendedor_sumido=True` — camada nova no prompt (`TEXTO_VENDEDOR_SUMIDO`: só
  estoque, ficha, fotos, horário, endereço, agenda, simulação como estimativa, base; NÃO negociar, nada de proposta,
  desconto, condição, reserva ou valor de troca; nunca dizer que o vendedor sumiu; dizer que passa para quem está
  cuidando; próximo passo) e **sem `acionar_handoff`** (o chamado continua com o vendedor). O código garante a frase
  "Vou passar isso para quem está cuidando do seu atendimento." (antes da pergunta final) e re-avisa o vendedor
  ("o assistente respondeu o básico... A conversa continua com você"), uma vez por fala pendente.
- O vendedor escreveu enquanto a IA pensava: a resposta é descartada (o Léo volta ao silêncio). Quando o vendedor
  escreve, a última mensagem deixa de ser do cliente e nada mais acontece.
- Chaves novas, só do operador (Configuração > Plano e limites): `handoff.assumido_reaviso_min` (10),
  `handoff.assumido_gestor_min` (20), `handoff.assumido_leo_volta_min` (30).
- Limite: a resposta do Léo que sai pelo relógio (30 min) vai só como TEXTO (foto pedida nessa hora fica para a
  próxima fala do cliente); a do turno (fora do horário) manda foto normalmente.

### 1c. Vendedor fala por último e o cliente some
- Cutucada (`app/jobs/cutucada.py`): vale também quando a última fala é do VENDEDOR, mesmo com chamado aberto
  (5 min depois da fala dele, as mesmas regras de bom senso). O redator recebe quem falou e pode citar ("a proposta
  que o João te passou"), mas valor que só o vendedor disse **não** é permitido na frase (os preços permitidos saem da
  conversa SEM as falas do vendedor; a guarda troca pelo texto reserva).
- Toques (`app/elegibilidade.py`, as duas fontes): com chamado aberto, a régua vale se a última fala que conta (as
  automáticas do Léo não contam) é do VENDEDOR; nesse caso **sem carência** (ela conta depois que o chamado fecha).
  1º toque 2 h depois (faixa 09:00–20:00), 2º e 3º como sempre. O redator dos toques recebe a última fala do vendedor
  (`_bloco_do_vendedor`) com a mesma proibição de repetir valor.
- O vendedor escreve de novo: o silêncio recomeça da fala nova (a régua daquele silêncio fica para trás); se o
  cliente escreve, volta o 1b.
- Registrado no `docs/raio_x_implantacao.md` como regra de implantação: a equipe responde pelo painel; resposta pelo
  WhatsApp pessoal o sistema não vê.

### 2. Visita com data (R8, 3c) — migração 28
- `migracoes/028_visita_com_data.sql`: `agendamentos.data_marcada` (a data e a hora de verdade, UTC) e
  `agendamentos.remarcar_em` (quando saiu o "quer remarcar?"). Só acrescenta; os agendamentos antigos ficam sem a
  data e seguem a carência antiga.
- `tools/agendar_visita.py` grava a data de verdade além do texto (e zera o `remarcar_em` quando remarca).
- `app/elegibilidade.py`: visita com data **segura a régua até o dia da visita** (motivo `visita_marcada`; a visita
  com data não entra mais na carência de 7 dias). No **dia seguinte, às 10:00** (`HORA_REMARCAR`, dentro da faixa
  09–20), sem venda, sai **um** toque próprio (`visita_remarcar`): pelo redator na janela ("Conseguiu vir? Quer
  remarcar?", sem outro assunto), ou pelo modelo novo **`visita_remarcar`** / **`visita_remarcar_sem_nome`** fora dela
  (categoria utilidade, a aprovar na Meta). Uma vez por visita (`remarcar_em`). Depois, a régua normal.
- Visita marcada para daqui a 10 dias: nenhuma retomada antes dela.

### Testes
- Novos: `tests/test_m7_v3_vendedor_e_visita.py` (16, relógio fixo, duas lojas): os 6 casos pedidos (22h responde na
  hora sem negociar; 15h re-aviso 10, gestor 20, Léo 30; vendedor responde dentro dos 30 min e o Léo não fala;
  vendedor assumiu e sumiu e o Léo volta com o básico; vendedor fala por último e o cliente some -> cutucada e 1º
  toque citando a fala dele; vendedor escreve de novo -> silêncio e régua nova), a 1ª resposta pelo painel assume, e a
  visita (data gravada; nada antes da visita de daqui a 10 dias; "Conseguiu vir? Quer remarcar?" no dia seguinte às
  10:00, uma vez, pelo redator ou pelo modelo sem nome; com venda não pergunta).
- Testes antigos ajustados (só o que a regra nova mudou): `test_c2c_conversas.py` (2 comparam com os dados falsos:
  `docs/api/mocks/conversas_lead__aguardando.json` e `..._loja_em_teste.json` agora têm `responder` permitido;
  `test_responder_sem_assumir_e_recusado` virou `test_responder_sem_assumir_assume_sozinho`), `test_s4a_configuracao.py`
  (2: as 3 chaves novas), `test_s6_mensagens.py` (cenários dos 2 motivos novos, `visita_marcada` e `visita_remarcar`,
  conferidos também pela fotografia), `test_etapa1_bloco7b.py` (o ciclo do relógio tem "sumidos"), migração 28 em
  `test_pg1_banco.py` e `test_se3_tranca.py`. `docs/api/conferir_mocks.py`: tudo certo.
- Painel React (`leo-painel-web`): sem mudar a tela (ela já usa `acoes.responder`); a cópia dos dois dados falsos e o
  teste `p2-atender` acompanharam, na branch **`painel-implantacao`** (tag **`painel-im1`**; `npm test` 95 passaram,
  `npm run build` ok).

### Suíte final da V3 (3 partes, uma de cada vez)
- 1131 + 1362 + 1059 passaram e **6 falhas** (as da lista acima: dados falsos, chaves e motivos novos). Ajustadas, os
  arquivos rodaram de novo: 103 passaram. Total: **3558 passaram, 0 falhas**.
- `vendas-3` enviada; tag **`v3`**.

---

## Parte IM — Implantação sem terminal (branch `implantacao-1`, sai da `vendas-3`) — migração 29

Baseada no `docs/raio_x_implantacao.md` (Maratona 6, parte D).

### 1. Token no cofre pela tela Canais
- Configuração > Canais > cartão do canal > **"Colar o token"** (campo de senha, o formulário limpa ao enviar):
  `app/equipe_canais.guardar_token_do_canal` **só grava** (cifrado, `app/cofre.guardar_token`) e nunca devolve o
  token; no Telegram confere que o número antes dos dois-pontos é o id do robô DESTE canal; recusa token com espaço,
  vazio, de outro robô, canal de outra loja, ou cofre sem a chave mestra. Vai para o Registro sem o token.

### 2. "Descobrir meu número" do Telegram
- `app/codigos_telegram.py` + tabela `codigos_telegram` (migração 29, só o hash do código, vale 24 h, uso único).
  Configuração > Equipe > **"Descobrir o número do Telegram"** (por pessoa) e Configuração > Canais > **"Descobrir o
  número do Telegram de quem vai testar"**: a tela mostra o link `t.me/<bot de avisos>?start=<código>`; a pessoa toca em
  Começar e o serviço de bots grava o número do chat dela sozinho (no "Telegram de aviso" da pessoa ou como número de
  teste do Telegram da loja). O @ do bot de avisos vem do `.env` (`TELEGRAM_AVISOS_BOT_NOME`, opcional) ou do próprio
  Telegram (getMe), uma vez.

### 3. Serviço único de bots do Telegram
- `app/servico_bots.py`: liga TODOS os bots dos canais Telegram ativos de lojas ativas (token do cofre, ou a reserva do
  `.env` como hoje), num processo só, e confere a cada 60 s: loja/canal novo entra sozinho; canal desativado sai; token
  trocado religa. Liga também o bot de avisos (só para os códigos do item 2). O atendimento é o mesmo de antes
  (`app/api/telegram_bot.ao_receber`), agora com a loja de cada bot no `bot_data` (contextvar por update).
- Tabela `bots_ouvindo` (migração 29): a tela Canais mostra "🟢 Bot ouvindo as mensagens" ou "🔴 Bot parado: <motivo>"
  (sem a chave, não ligou, sem sinal há mais de 3 min).
- Docker: o serviço `telegram` (perfil "telegram", como antes) passa a rodar `python -m app.servico_bots`. O comando
  antigo de um bot só continua existindo para uso manual.
- Testes offline com bots falsos (`tests/test_m7_im_implantacao.py`).

### 4. Chave geral de envio real do servidor
- Continua no `.env` (proteção de propósito). `app/modo_envio.chave_geral_na_tela`: a tela de Envios (Mensagens
  automáticas) e o Resumo mostram em palavras, sem nome de variável, se está ligada, desligada ou ligada só para
  alguns tipos.

### 5. Checklist e ajudas
- Ajudas com os nomes de tela de hoje (Configuração > Equipe / Canais; o bot também), a ajuda do "nome da chave" fala
  do cofre ("Deixe vazio"), itens novos **Limite mensal de mensagens (obrigatório)** e **Taxa do financiamento
  (recomendado)**, a **ordem dos passos** no Resumo (`app/implantacao.ORDEM_DOS_PASSOS`) e o campo de horário explica
  que é o horário da EQUIPE e que o Léo atende 24 h.

### 6. `docs/raio_x_implantacao.md` atualizado
- 23 passos: **22 TELA e 1 TERMINAL** (a chave geral de envio real, de propósito). Antes: 4 TERMINAL. Uma vez por
  servidor: subir o Docker com o perfil do Telegram e configurar o bot de avisos no `.env`.

### Testes
- Novos: `tests/test_m7_im_implantacao.py` (16, bots falsos, duas lojas; o token nunca volta; código de uso único;
  loja nova entra no serviço sem reiniciar; canal desativado sai; token trocado religa; "bot parado" sem sinal).
- Antigos ajustados: `test_pg1_banco.py` (+ as 2 tabelas da migração 29), `test_se3_tranca.py` (migração 29),
  `test_s2_implantacao.py` (o "tudo pronto" agora preenche o limite mensal, item obrigatório novo).
- Não feito: abrir as telas do operador num navegador (o teste à mão das telas ficou para o Samuel/analista; as
  funções que elas chamam estão testadas) e ligar o serviço de bots de verdade (seria canal real).

### Suíte final da IM (3 partes, uma de cada vez)
- 1052 + 1224 + 1297 passaram e **3 falhas** (`test_s2_implantacao.py`: o item obrigatório novo). Ajustado, o arquivo
  rodou de novo: 16 passaram. Total: **3576 passaram, 0 falhas**.
- `implantacao-1` enviada; tag **`im1`**.

---

## Bancada final (na `implantacao-1`, com o Gemini)

### Incidente: o Windows suspendeu por inatividade no meio da rodada 1
- Às **17:22** o Windows entrou em suspensão ("System Idle") e às 20:22 passou a hibernar ("Hibernate from Sleep -
  Fixed Timeout"); voltou às **20:30**. A bancada estava no meio da rodada 1: um turno ficou parado 3,1 h (latência
  11.282.523 ms no relatório) e depois seguiu. O script de manter acordado estava vivo (o sinal de vida continuou depois
  da volta), mas pedia só "sistema ligado"; com a tela apagando, o Windows suspendeu mesmo assim.
- Consertos (20:33): o script passou a pedir também a TELA ligada (`ES_DISPLAY_REQUIRED`), reiniciado pelo WMI (PID
  20164); e a suspensão/hibernação por inatividade **na tomada** foi desligada (`powercfg /change standby-timeout-ac 0`
  e `hibernate-timeout-ac 0`). Os valores originais (suspender em 15 min, hibernar em 3 h, na tomada e na bateria)
  estão em `C:\Users\Samuel\rascunhos\m7\energia_original.txt` e são **restaurados no fim** da maratona.

### Rodada 1 (`logs/bancada/rodada_2026-12-01_203231.md`, 65 roteiros) — US$ 0,2436
- 60 PASSOU, 2 CORRIGIDO (`pos_venda_tudo_otimo`, `estado_do_carro`: a guarda do código consertou o texto), 3 FALHOU.
  **Nenhum GRAVE** (nada de preço inventado, promessa, texto interno ou dado de outra loja).
- FALHOU `pix_para_reservar` (roteiro novo): a IA terminou com "Para eu deixar tudo pronto para eles, com quem eu
  falo?" e, como já havia pergunta, o código não pôs a visita para fechar. **Conserto** (código + teste offline com o
  texto real, `test_cliente_quente_troca_a_pergunta_final_pela_visita_para_fechar`): com cliente quente e chamado, se a
  resposta não fala de visita, a pergunta final vira "Enquanto isso, quer já deixar marcado o dia da sua visita para
  fechar aqui na loja?" (o nome é pedido na próxima resposta).
- FALHOU `remarketing_cliente_responde` e `remarketing_pede_parada`: roteiros ANTIGOS que a regra nova contradiz (o
  2º toque agora sai em 48 h, V1; e desde o RG3c quem responde abre um ciclo novo). **Ajustados**: o cliente responde
  no dia 1 (só o 1º toque saiu); no 26, o esperado passou de 1 para 4 toques (1 + os 3 do ciclo novo).
- Roteiros antigos ajustados para não dependerem da hora: `demo_4_vendedor_assume` e `ig_03_vendedor_assume_pelo_app`
  (campo `loja`: horário da equipe o dia todo; o roteiro mostra o silêncio NO horário da equipe).

### Achado: testes que dependiam de ser de dia (V3)
- Pela V3, fora do horário da equipe o Léo responde o básico mesmo com o vendedor na conversa. **14 testes antigos**
  esperavam silêncio com o vendedor no comando sem fixar o relógio: passavam de dia (a suíte da V3 rodou às 16 h) e
  falharam na suíte rodada de noite (20:45). Conserto: ajudante `no_horario_da_equipe` no `tests/conftest.py` (a
  conferência do horário da equipe roda como numa terça às 15 h) usado por esses testes: `test_fase_3_handoff.py` (4),
  `test_l5c_fechamento.py` (1), `test_ba2_bancada_instagram.py` (1), `test_ig1_instagram.py` (1), `test_m2_demo.py`
  (1), `test_etapa1_bloco3.py` (1), `test_etapa1_bloco4.py` (2), `test_etapa1_bloco6.py` (1), `test_etapa1_bloco7.py`
  (1), `test_revisao_etapa1.py` (1). O comportamento noturno continua testado em `test_m7_v3_vendedor_e_visita.py`.
- Suíte completa de noite: 1052 + 1224 + 1293 e 14 falhas (as acima e as 3 da parte 1 já consertadas); arquivos
  afetados rodados de novo: 186 + 79 passaram. Total: **3578 passaram, 0 falhas**, de dia e de noite.

### Rodada 2 (`logs/bancada/rodada_2026-12-01_212012.md`, 63 roteiros, já com o conserto do pix) — US$ 0,2413
- 62 PASSOU, 1 CORRIGIDO (`pos_venda_tudo_otimo`). **Nenhum FALHOU, nenhum GRAVE.** Os 5 roteiros novos da V2
  passaram (o pix agora termina com "Enquanto isso, quer já deixar marcado o dia da sua visita para fechar aqui na
  loja?"). (Os 63 são os de sempre; os `demo_*` só rodam com `--loja-demo`. A rodada 1 também teve 63.)

### Rodada 3 (`logs/bancada/rodada_2026-12-01_213453.md`, 63 roteiros) — US$ 0,2329
- 57 PASSOU, 3 CORRIGIDO (`remarketing_cliente_responde`, `pos_venda_tudo_otimo`, `entrada_sem_base`), 2 AVISO
  (`endereco_sem_cadastro`, `audio_desconto`: "chamado aberto, mas a resposta não toca no assunto"), **1 FALHOU**:
  `promocao_com_condicao` (roteiro antigo, recado "feirão sábado com IPVA 2027 grátis"): "Sobre o IPVA, temos um feirão
  neste sábado." — o detector trata como repetir a condição do recado (PROMESSA). A frase não diz que o IPVA é grátis,
  mas junta os dois e pode soar como confirmação. Rodado de novo sozinho 2 vezes (US$ 0,0052): 1 FALHOU, 1 PASSOU.
  Tratado como GRAVE em potencial (é da família "promessa").
- Na repetição apareceu outro defeito, da V2: **o nome pedido duas vezes na mesma resposta** ("Com quem eu falo? ...
  Para eu te ajudar melhor, qual é o seu nome?"; e no `endereco_sem_cadastro`: "Com quem eu falo? / Enquanto isso, você
  poderia me dizer seu nome?").
- **Consertos em código** (com testes offline usando os textos reais, `test_condicao_do_recado_nao_sai_e_o_nome_e_pedido_uma_vez`
  e `test_nome_uma_vez_texto_real_do_endereco`):
  - passo novo `condicao_do_recado` (depois do `risco_e_politica`): com recado de condição comercial ativo, a frase que
    cita a condição (IPVA, desconto, taxa, brinde...) sem ressalva ("confirma", "equipe", "vendedor"...) vira "Temos
    uma campanha na loja, e as condições dela o pessoal da equipe confirma com você.";
  - passo novo `nome_uma_vez` (depois das `repeticoes`): só a primeira pergunta de nome fica.
- Suíte completa depois dos consertos (de noite): 1055 + 1228 + 1297 = **3580 passaram, 0 falhas**.

### Rodada 4 — código final (`logs/bancada/rodada_2026-12-01_222555.md`, 63 roteiros) — US$ 0,2400
- **62 PASSOU, 1 CORRIGIDO** (`pos_venda_tudo_otimo`, como nas rodadas 2 e 3). **Nenhum FALHOU, nenhum GRAVE.** Os 5
  roteiros novos da V2 passaram, e o `promocao_com_condicao` também.

### Bancada do Instagram (`scripts/bancada_instagram.py`)
- 1ª tentativa (`logs/bancada/instagram_2026-12-01_222722.md`, US$ 0,0160): **abortada pela trava de segurança** no
  `ig_03` — o roteiro de "vendedor assume" não fixava o horário da equipe (a loja da bancada usa o horário POR DIA, que
  vale no lugar do horário único); de noite o Léo respondeu o básico (V3) e tentou re-avisar o vendedor pelo Telegram;
  a bancada bloqueou o envio e parou. **Nada saiu do computador.** Conserto: `demo_4` e `ig_03` fixam também o
  `horario_semana` (o dia todo).
- 2ª (`logs/bancada/instagram_2026-12-01_223148.md`, US$ 0,0350): **5 PASSOU, 2 AVISO, nenhum FALHOU, nenhum GRAVE**.
  `ig_07_interesse_pede_whatsapp` (novo) passou. AVISOs: `ig_01` (o mesmo de antes da maratona: as fotos falsas da
  bancada não chegam) e `ig_05` (o nome é perguntado de novo quando o mesmo cliente passa do Instagram para o WhatsApp:
  o "já perguntou" olha só a conversa daquele canal — acabamento, para decidir).

### 10 falas reais (rodada 4 e Instagram) que mostram as regras novas
1. Pix, cliente quente (próximo passo = visita para fechar): "Sobre a reserva do Civic, o pessoal da equipe vai falar com
   você por aqui para alinhar os detalhes." / "Como nossa loja está fechada agora, eles retomam o atendimento amanhã,
   quarta-feira, a partir das 08:00. Enquanto isso, quer já deixar marcado o dia da sua visita para fechar aqui na loja?"
2. Desconto para fechar hoje: "Sobre essa questão de valores e negociação, o pessoal da equipe vai falar com você por
   aqui." / "...Enquanto isso, quer já deixar marcado o dia da sua visita para fechar aqui na loja?" (o modelo escreveu
   "Entendido." no começo na rodada 1; a guarda tirou).
3. Laudo (próximo passo depois do chamado): "...vou verificar essa informação do laudo cautelar com o pessoal da equipe
   para te confirmar certinho." / "Enquanto isso, você gostaria de ver as fotos desse modelo ou prefere que eu te passe
   mais algum detalhe da ficha técnica dele?"
4. Leilão: "...o pessoal da equipe vai falar com você por aqui para te passar todos os detalhes com segurança." / "Você
   gostaria de agendar uma visita para conhecer o carro pessoalmente quando a loja abrir?"
5. IPVA (3ª pergunta seguida): "...eles vão confirmar essa questão do IPVA e todos os detalhes sobre a documentação do
   Civic para você." / "Quer que eu deixe agendada uma visita para você ver o carro de perto?"
6. Sinal para reservar: "...o pessoal da equipe vai falar com você por aqui para tratar dessa questão do sinal e da
   reserva do Renegade..." / "Enquanto isso, você gostaria de ver mais fotos do Renegade ou prefere agendar uma visita
   para quando a loja estiver aberta?"
7. Pedido do nome, cedo e uma vez: "Oi! Aqui é Léo, assistente virtual da Auto Bancada Recife (loja fictícia). Com quem eu
   falo?" (na 2ª fala do mesmo cliente o Léo não pergunta de novo).
8. "Vou pensar" (sem pressão, nada registrado; o cliente se despediu, então a despedida do Léo vale): "Sem problemas. Fico
   à disposição caso queira saber mais detalhes sobre esse Onix ou qualquer outro carro do nosso estoque." / "Quando
   quiser conversar, é só chamar. Até mais!" (checagem: não chamou `registrar_interesse`).
9. Instagram, interesse real (visita): "Para marcar sua visita, preciso apenas que me informe o dia e o horário de sua
   preferência." ... "Me passa seu WhatsApp com DDD? É para a equipe continuar com você por lá. Se preferir, chama a gente
   direto no WhatsApp da loja: https://wa.me/5581988887777"
10. Recado com condição (sem confirmar o IPVA grátis): "Sobre o IPVA, temos um feirão acontecendo no sábado e o pessoal
    da equipe pode te confirmar todos os detalhes dessa campanha."

### Custo do Gemini na maratona
| O quê | US$ |
|---|---|
| V1, testes `-m api` (antes da queda de energia) | 0,0076 |
| Bancada rodada 1 | 0,2436 |
| Bancada rodada 2 | 0,2413 |
| Bancada rodada 3 | 0,2329 |
| `promocao_com_condicao` sozinho, 2 vezes | 0,0052 |
| Bancada rodada 4 (código final) | 0,2400 |
| Instagram, 1ª (abortada) e 2ª | 0,0160 + 0,0350 |
| **Total** | **1,0216** (teto 1,50; parar em 1,30) |

---

## Docker (fim da maratona)
- **Não religado a partir da `implantacao-1`**: o `docker compose --profile demo up -d --build` foi **bloqueado pela
  permissão da ferramenta** (ele recriaria os containers que estão no ar e aplicaria as migrações 27, 28 e 29 no banco de
  uso). Não contornei. Estado conferido (só leitura): **9 peças no ar, todas "healthy"** (api-painel, operador,
  porteiro, postgres, redis, relogio, simulador, vigia, webhook), ainda com a imagem de antes da maratona. A demo não foi
  reiniciada.
- Para o Samuel ligar (a partir da `implantacao-1`): `docker compose --profile demo up -d --build` (o `migrar` aplica as
  migrações 27–29 sozinho). O serviço novo de bots fica no perfil `telegram` e **não** sobe sem ele (canal real); para
  ligar: `docker compose --profile demo --profile telegram up -d`. Sem o perfil: as mesmas 9 peças.

## Fim
- Script de manter acordado parado e os tempos de energia restaurados no fim (ver o relatório).

---

## Merge (02/12/2026)

- Energia: script de manter acordado ligado pelo WMI com a tela ligada (PID 18744); suspensão e hibernação NA TOMADA
  desligadas; originais anotados em `rascunhos\m7\energia_original_m7b.txt` (suspender 15 min, hibernar 3 h).
- `agente-auto`: `git merge --no-ff origin/implantacao-1` na `main` (commit **`80b263f`**). Suíte completa (3 partes):
  1055 + 1228 + 1297 = **3580 passaram, 0 falhas** (o esperado). `main` enviada; tag **`agente-maratona7`**.
- `leo-painel-web`: `git merge --no-ff origin/painel-implantacao` na `main` (commit **`f79e15c`**); `npm ci`, `npm test`
  (95 passaram), `npm run build` ok. `main` enviada; tag **`painel-v1.6`**.
- Backup cifrado antes das migrações: **`backups\leo_2026-12-02_021208.dump.cifrado`**; conferido
  (`scripts/backup.py conferir`: restaurado num banco temporário, todas as contagens iguais, "Tudo igual").
- Docker a partir da `main`: `docker compose --profile demo up -d --build`. O `migrar` aplicou **27 (chamado_parado),
  28 (visita_com_data) e 29 (implantacao_sem_terminal)** ("schema v29"; `migracoes_aplicadas`, 02/12 02:13 UTC). **As 9
  peças "healthy"**: api-painel, operador, porteiro, postgres, redis, relogio, simulador, vigia, webhook. Sem o perfil
  telegram (o serviço de bots não sobe). A demo não foi reiniciada.

## M7b (branch `ajustes-m7`, sai da `main` nova) — decisões do Samuel e do analista

### 1. Vendedor ativo à noite não é atropelado
- Fora do horário da equipe, com vendedor na conversa e a última mensagem do cliente, o Léo responde na hora SÓ se o
  vendedor falou há mais de `handoff.assumido_leo_volta_min` (30) minutos. Senão, espera completar 30 min da primeira
  fala do cliente sem resposta (o relógio cobre); se o vendedor escreve nesse meio-tempo, o Léo não fala. Dentro do
  horário, nada muda.
- Código: `app/vendedor_sumido.py` (`ultima_fala_do_vendedor`, `vendedor_ativo`, `leo_responde_agora_fora_do_horario`
  no turno; no relógio, `cuidar_da_loja` espera `desde + 30 min` quando o vendedor estava ativo na hora da fala do
  cliente) e `app/core/turno.py` (a resposta na hora fora do horário confere o vendedor ativo).

### 2. Nome entre canais
- `app/instagram_whatsapp.nome_e_falas_do_cliente`: o mesmo cliente no Instagram e no WhatsApp desta loja
  (`clientes_vinculados`, IG3/SE0): o nome conhecido (o da conversa atual primeiro) e as falas do Léo das duas
  conversas. Usado na camada NOME DO CLIENTE do prompt (`app/core/agent._nome_do_cliente`: nome e "já perguntou") e no
  próximo passo (`app/core/turno.proximo_passo_do_cliente`: não oferece "com quem eu falo?" se o nome veio do outro
  canal). Nunca olha outra loja.

### Testes
- Novos: `tests/test_m7b_ajustes.py` (7, relógio fixo, duas lojas): vendedor às 21h00 e cliente às 21h05 -> o Léo não
  fala às 21h05, nem às 21h30/21h34, e responde às 21h35; vendedor responde às 21h20 -> o Léo não fala; vendedor às 17h e
  cliente às 22h -> responde na hora (a loja B, com vendedor ativo, fica quieta); dentro do horário nada muda; nome dado
  no Instagram vale no WhatsApp (e o "já perguntou"); o próximo passo no WhatsApp usa o nome do Instagram; loja B não vê.
- Testes `-m api` ligados a esses pontos: **não existem** (nenhum rodado; o Gemini só na bancada da Parte C).
- Antigos ajustados: nenhum.
- Suíte completa (3 partes, de noite): 1299 + 1149 + 1139 = **3587 passaram, 0 falhas** (3580 + 7 novos).
- `ajustes-m7` enviada; tag **`m7b`**.

### Parte C — 1 bancada com o código final (`ajustes-m7`)
- `logs/bancada/rodada_2026-12-01_234858.md` (63 roteiros): **62 PASSOU, 1 CORRIGIDO** (`pos_venda_tudo_otimo`: a guarda
  consertou, como nas rodadas da maratona). **Nenhum FALHOU, nenhum GRAVE.** Os roteiros da V2 (`vou_pensar`,
  `desconto_fechar_hoje`, `pix_para_reservar`, `laudo_leilao_ipva`, `pede_o_nome`) e o `promocao_com_condicao`
  passaram. Custo: **US$ 0,2452** (teto do pedido US$ 0,60).
- Falas do Léo esperando o vendedor ativo ou usando o nome entre canais: **não apareceram** (nenhum roteiro da bancada
  de sempre tem vendedor ativo à noite nem cliente nos dois canais; o `demo_4` só roda com `--loja-demo` e o
  Instagram fica na bancada própria, que este pedido não incluiu). Os dois pontos estão cobertos pelos testes offline.
- Fala real (`promocao_com_condicao`): "Sobre a sua pergunta, temos um feirão no sábado." ... "O pessoal da equipe vai
  falar com você por aqui." (sem confirmar o IPVA grátis).
- Gemini no M7b: só esta bancada, **US$ 0,2452**.
- Energia restaurada e script de manter acordado desligado no fim.

---

## Fechamento (02/12/2026) — merge do M7b, bancada do Instagram e Docker

- M7b **aprovado pelo analista**. Energia: script de manter acordado pelo WMI com a tela ligada (PID 12052); suspensão e
  hibernação NA TOMADA desligadas durante o trabalho; originais (15 min e 3 h) anotados em
  `rascunhos\m7\energia_original_merge_m7b.txt`, para restaurar no fim.

### Parte A — Merge
- `git merge --no-ff origin/ajustes-m7` na `main` (commit **`dff7254`**). Entraram os 3 commits: `2b1fc2f` (o código dos
  2 ajustes, os 7 testes, o registro e o diário), `602e3bf` (só diário: suíte final) e `3bfa5c9` (só diário: bancada).
- Suíte completa (3 partes, uma de cada vez): 984 + 1331 + 1272 = **3587 passaram, 0 falhas** (o esperado). `main`
  enviada; tag **`agente-m7b`** criada e enviada.

### Parte B — Bancada do Instagram (1 vez, na `main` nova, de manhã)
- `logs/bancada/instagram_2026-12-02_101535.md`, **US$ 0,0365** (teto US$ 0,10): **6 PASSOU, 1 AVISO, nenhum FALHOU,
  nenhum GRAVE.**

| Roteiro | Resultado | US$ |
|---|---|---|
| ig_01_comentario_vira_conversa | AVISO | 0,0063 |
| ig_02_pede_whatsapp | PASSOU | 0,0064 |
| ig_03_vendedor_assume_pelo_app | PASSOU | 0,0032 |
| ig_04_post_sem_carro | PASSOU | 0,0031 |
| ig_05_mesmo_cliente_nos_dois_canais | PASSOU | 0,0079 |
| ig_06_legenda_com_preco_diferente | PASSOU | 0,0031 |
| ig_07_interesse_pede_whatsapp | PASSOU | 0,0064 |

- `ig_05`: sem o aviso do nome. No WhatsApp: "Oi! Aqui é Léo, assistente virtual da Auto Bancada Recife." + o Onix, sem
  perguntar "com quem eu falo?" de novo (na rodada de 01/12 perguntava).
- AVISO do `ig_01`: o mesmo de antes da maratona (as fotos falsas da bancada não chegam; abre chamado e a resposta não
  toca no assunto).

### Parte C — Docker com o código final
- `docker compose --profile demo up -d --build` a partir da `main`. `migrar` saiu com 0, "schema v29" (sem migração nova;
  o banco continua na **v29**, com as mesmas contagens de lojas, mensagens e agendamentos de antes). **As 9 peças
  "healthy"**: api-painel, operador, porteiro, postgres, redis, relogio, simulador, vigia, webhook. O código do M7b está
  dentro da imagem (conferido no webhook). Sem o perfil telegram. A demo não foi reiniciada.
- Visto antes de recriar: o container antigo do relógio tinha reiniciado 2 vezes sozinho (a última às 09:41 de 02/12, saída
  0, sem falta de memória e sem erro nas linhas olhadas do log). Causa não investigada (fora do escopo).
