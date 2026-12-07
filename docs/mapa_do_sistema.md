# Mapa do sistema Léo, de ponta a ponta

Para quem: o analista (que não tem acesso ao repositório) e qualquer pessoa que precise entender o sistema sem ler
o código. Escrito em linguagem simples, mas **cada passo cita o arquivo e a função** onde ele acontece.

Data: 06/12/2026. Branch `raio-x-excelencia`, saída da `main` em `3a42ecd` (banco na versão 29). **Tudo foi conferido
no código, não nos diários.** O que não deu para confirmar só lendo o código está marcado **NÃO CONFIRMADO**.
Regras deste trabalho: só leitura; Docker, banco, demo e `.env` não foram abertos.

Documento irmão: `docs/raio_x_excelencia.md` (o que está abaixo do padrão de mercado e a ordem sugerida).

Sumário: 1. As peças · 2. O caminho de uma mensagem · 3. O relógio · 4. O chamado e o vendedor · 5. Os painéis ·
6. O banco · 7. Conhecimento (RAG) · 8. Segredos e segurança · 9. Pacote do ramo · 10. Onde mexer para...

---

## 1. As peças

### 1.1 Os serviços do Docker (`docker-compose.yml`)

Todas as peças Python usam a **mesma imagem** (`Dockerfile`: Python 3.13, usuário sem poder de administrador, uid
1000); muda só o comando. Rede interna própria (`leo_interna`, 172.28.0.0/24). O `.env` é lido por todas as peças
Python (`env_file`).

| Serviço | O que faz | Comando | Depende de | Porta | Exposto? |
|---|---|---|---|---|---|
| `postgres` | Banco de dados (PostgreSQL 17.12) | imagem oficial | — | 5432 | **só 127.0.0.1** do computador (para testes e scripts), nunca na rede |
| `redis` | Memória rápida: juntar mensagens, travas, dedup, sinal do relógio | `redis-server --requirepass` (senha do `.env`) | — | 6379 | **só 127.0.0.1** |
| `migrar` | Aplica as migrações e sai (roda a cada `up`) | `banco.criar_tabelas()` com o usuário **dono** das tabelas | postgres saudável | — | não |
| `webhook` | Porta de entrada do WhatsApp e do Instagram (e `/dados/excluir` da Meta) | `uvicorn app.api.webhook:app` | postgres, redis, migrar | 8000 | **interno**; o mundo chega pelo porteiro (`/webhook`, `/webhook/instagram`) |
| `api-painel` | API do painel do cliente (`/api/v1`) | `uvicorn app.api_painel.main:app` | postgres, redis, migrar | 8001 | **interno**; pelo porteiro em `/api/*` |
| `relogio` | Trabalhos de tempo: avisos, cutucada, retomadas, pós-venda, reativação, chamados parados, vendedor sumido | `python -m app.jobs.runner` | postgres, redis, migrar | — | não |
| `vigia` | Confere a saúde de tudo a cada minuto e avisa o operador no Telegram | `python -m app.vigia` | **nada** (de propósito) | — | não |
| `backup` (OC2) | Backup diário às 03:00 (fuso do sistema): banco + fotos do depósito local, cifrados; 14 cópias; conferência de restauração 1 vez por semana | `python -m app.backup_diario` | postgres | — | não |
| `operador` | Painel do operador (Streamlit, sem login) | `streamlit run operador.py` | postgres, redis, migrar | 8502 | **só 127.0.0.1:8502** pelo porteiro; no servidor, túnel SSH |
| `simulador` | Simulador da loja demo (perfil `demo`) | `streamlit run app.py` | postgres, redis, migrar | 8501 | **só 127.0.0.1:8501**; só sobe com o perfil `demo` |
| `telegram` | Serviço único de bots do Telegram (perfil `telegram`): liga o bot de cada canal Telegram ativo e o bot de avisos | `python -m app.servico_bots` | postgres, redis, migrar | — | não (o Telegram é consultado "de dentro para fora", polling) |
| `porteiro` | HTTPS (Caddy) + a tela do painel do cliente já compilada | imagem `docker/porteiro.Dockerfile` | api-painel e webhook saudáveis | 443, 80 (+ 8502/8501 locais) | **a única porta pública**: `PORTEIRO_IP` (127.0.0.1 no PC, 0.0.0.0 no servidor) |

Volumes (os dados que sobrevivem): `leo_banco`, `leo_redis`, `leo_chroma` (índice do conhecimento, montado em
**todas** as peças Python), `leo_fotos` (depósito local de fotos), `leo_logs`, `leo_caddy_dados`, `leo_caddy_config`.

### 1.2 Os dois repositórios e como se falam

```
agente-auto  (Python: Léo, webhook, API, relógio, operador)      leo-painel-web  (React + Vite: tela do lojista)
   docs/api/openapi.yaml  ───── cópia ─────────────────────────────►  contrato/openapi.yaml (tipos gerados: npm run contrato)
   docs/api/mocks/        ───── cópia ─────────────────────────────►  mocks/ (dados falsos para a tela sem a API)
   docker-compose (porteiro) ◄── compila a tela (additional_contexts: tela=../leo-painel-web)

No navegador:  celular do lojista ──HTTPS──► porteiro (Caddy) ──► /           → arquivos da tela (React)
                                                             └──► /api/*     → api-painel:8001 (/api/v1/...)
```

- A tela só fala com a API por `src/api/` (cookie `leo_sessao` HttpOnly + cabeçalho `X-CSRF-Token`); nunca manda
  `loja_id` (`leo-painel-web/CLAUDE.md`). A loja vem da sessão (`app/api_painel/dependencias.py` `loja_da_sessao`).
- O contrato só cresce (regra 6 do `CLAUDE.md`); `tests/test_c2e_contrato.py` falha se a API mudar sem o arquivo.
- Em desenvolvimento, o Vite repassa `/api` para `127.0.0.1:8001`.

---

## 2. O caminho de uma mensagem

### 2.1 Visão geral

```
 CLIENTE ESCREVE
   │  WhatsApp  → Meta → POST /webhook            (app/api/webhook.py  receber_mensagem)
   │  Instagram → Meta → POST /webhook/instagram  (app/api/webhook_instagram.py  receber)
   │  Telegram  → bot da loja (polling)           (app/servico_bots.py → app/api/telegram_bot.py  ao_receber)
   ▼
 PORTA  (cada canal)
   1. confere a assinatura (WhatsApp/Instagram: HMAC-SHA256 com o App Secret; sem segredo = recusa)
   2. descobre a LOJA pelo canal (app/canais.py resolver_loja; desconhecido = Registro e ignora)
   3. deduplica (app/dedup.py ja_processada: Redis 24 h; sem Redis, memória local)
   4. ANOTA a chegada sem o texto (app/recebidas.py anotar → logs/recebidas.jsonl)
   5. extras: "mesmo cliente" do Instagram (app/instagram_whatsapp.py vincular_mesmo_cliente), nome do perfil
      do WhatsApp (app/nome_do_perfil.py), origem do Instagram (app/instagram.py anotar_origem)
   6. OC3: ANTES do 200, a mensagem entra na fila durável do Redis (app/fila.py; fila:msg:<canal>:<id>);
      responde 200 à Meta e agenda o trabalho em segundo plano (FastAPI BackgroundTasks; no Telegram, na hora).
      O trabalho anota a etapa (recebida, no_turno, respondida, enviando) e só confirma no fim; se o webhook
      reiniciar, ele RETOMA o pendente ao ligar e a cada minuto (webhook.retomar_pendentes), sem responder 2 vezes
   ▼
 REDIS
   7. junta mensagens seguidas: espera `debounce_s` da loja (OC3: 2 a 20 s, padrão 8) sem mensagem nova
      (app/redis_debounce.py espera_da_loja e acumular_e_esperar;
      chave buffer:{loja}:{cliente}); só a última execução da rajada segue, com o texto juntado
   8. trava por cliente: uma execução por vez por loja+cliente (app/redis_lock.py adquirir_lock_esperando;
      lock:{loja}:{cliente}, vale 60 s, espera até 90 s)
   9. atraso "humano": 1-3 s se o cliente está ativo, 10-30 s se voltou depois de 2 min (app/redis_atraso.py)
   ▼
 TURNO  (app/core/turno.py executar_turno → _turno, numa linha separada do servidor)
  10. loja em teste e não é número de teste? silêncio, nada gravado, evento no Registro (porta_fechada)
  11. é alguém da EQUIPE cadastrada? modo equipe (dono/gerente: só anota recados; vendedor: frase fixa)
  12. loja em SOMBRA? gera a sugestão e não envia (_turno_sombra)
  13. lê o que a equipe falou enquanto o Léo estava fora; grava a fala do cliente (app/mensagens.py)
  14. "para de me mandar mensagem"? gravado pelo CÓDIGO antes da IA (app/pedido_parada.py)
  15. vendedor na conversa? silêncio (ou "só o básico", ver 2.4)
  16. diz ser dono sem estar na equipe? frase fixa + chamado (falso dono)
  ▼
 CÉREBRO  (app/core/agent.py: grafo LangGraph "agente" ⇄ "ferramentas")
  17. monta o prompt da loja em camadas (app/core/montagem.py montar_prompt, 2.2)
  18. Gemini (gemini-3.1-flash-lite, temperatura 0,2) responde ou pede ferramentas; o código executa as
      ferramentas injetando loja, cliente e canal (no_ferramentas); volta ao Gemini até responder (2.3)
  19. a memória da conversa fica no PostgreSQL (MemoriaLimitada: sai após 24 h sem uso; o histórico do banco
      volta se a memória estiver vazia)
   ▼
 PÓS-PROCESSAMENTO  (app/core/pos_processamento.py pos_processar: 25 guardas NA ORDEM, 2.5)
   ▼
 GRAVA E ENVIA
  20. grava a resposta (mensagens) e o custo (uso_custos, app/custos.py registrar_uso)
  21. WhatsApp: marca como lida + "digitando"; FOTOS PRIMEIRO, depois o texto (app/envio_fotos.py
      enviar_fotos_e_texto); texto em até 3 bolhas (app/humanizador.py dividir_em_bolhas), 2 s entre bolhas
  22. foto que falhou: o texto perde as frases sobre foto, ganha "Vou pedir para a equipe te mandar as fotos."
      e abre chamado
  23. libera a trava do cliente
```

### 2.2 As camadas do prompt (ordem real de `montar_prompt`)

| # | Camada | Função | O que leva |
|---|---|---|---|
| 1 | Identidade da loja | `_camada_da_loja` | nome do agente, loja, cidade, tom, **endereço do cadastro** (sem cadastro: "não invente, chame a equipe"), linhas do ramo (aceita troca), horário dos vendedores e **STATUS AGORA** calculado por `app/relogio.py` |
| 2 | Regras duras | `prompts/base.md` com os trechos do ramo (`base_do_ramo`) | iguais para todas as lojas |
| 3 | Ramo | `segmentos/veiculos/prompt.md` | persona e objetivo do vendedor de carros |
| 4 | Ferramentas | `_guia_ferramentas` | só as ligadas nesta loja + "LIMITES DESTA LOJA" (módulo desligado) |
| 5 | Momento | `_camada_do_momento` | PRIMEIRO CONTATO (se nunca respondeu) e/ou VENDEDOR A CAMINHO (chamado aguardando; 3 jeitos: conversar, meio-termo, esperar) |
| 6 | Vendedor sumido | `TEXTO_VENDEDOR_SUMIDO` | só o básico, sem negociar (ver 4) |
| 7 | Nome | `_camada_do_nome` | sabe o nome / já perguntou / pergunte o primeiro nome (vale nos dois canais do mesmo cliente) |
| 8 | Cliente da casa | `_camada_do_cliente_da_casa` | já comprou aqui (até 3 compras) |
| 9 | Retomada | `_camada_da_retomada` | a mensagem de retomada que o relógio mandou |
| 10 | Recados | `app/recados.py` `camada_dos_recados` | recados ativos do dono/gerente |
| 11 | Tom | `_camada_do_tom` | tom da loja (formal: "o senhor/a senhora" só com gênero claro) |
| 12 | Data e hora | linha final | data e hora no fuso da loja |

Não entra no prompt: o texto da base de conhecimento (só pela ferramenta, seção 7).

### 2.3 As ferramentas: o que cada uma lê e grava

| Ferramenta | Onde | Quando existe | Lê | Grava |
|---|---|---|---|---|
| `consultar_estoque` | `segmentos/veiculos/consultar_estoque.py` | sempre (veículos) | `estoque` (disponíveis, da loja) | nada |
| `detalhes_veiculo` | `segmentos/veiculos/detalhes_veiculo.py` | sempre | `estoque` | nada |
| `simular_financiamento` | `tools/simular_financiamento.py` | sempre | taxa, entrada mínima e prazo **cadastrados pela loja** (sem taxa: manda passar à equipe) | nada |
| `registrar_troca` | `segmentos/veiculos/registrar_troca.py` | sempre | `trocas` | `trocas` |
| `agendar_visita` | `tools/agendar_visita.py` | módulo agendamento | horário da loja (`app/relogio.py`) | `agendamentos` (texto + `data_marcada` UTC) |
| `enviar_fotos` | `tools/enviar_fotos.py` | módulo fotos | catálogo do ramo (`app/catalogo.py`) + depósito | nada (devolve as fotos para o envio) |
| `registrar_lead` | `tools/registrar_lead.py` | sempre | `leads` | `leads` |
| `acionar_handoff` | `tools/acionar_handoff.py` | sempre (some no "vendedor sumido") | `handoffs` | `handoffs` (abre ou junta o motivo) |
| `buscar_conhecimento` | `tools/buscar_conhecimento.py` | sempre | Chroma (filtrado pela loja) | nada |
| `registrar_interesse` | `tools/registrar_interesse.py` → `app/interesse.py` | sempre | — | `situacao_lead` (pediu tempo com data / sem interesse / não contatar) e `optouts` |
| `registrar_recado` | `tools/registrar_recado.py` | **só no modo equipe** (dono/gerente) | — | `recados` |

Em sombra, as que gravam não rodam (respondem um texto falso: `app/sombra.py`). Ferramenta fora da loja: erro
educado que manda não contar ao cliente (`app/core/agent.py` `FERRAMENTA_FORA`).

### 2.4 Os desvios

| Situação | O que acontece | Onde |
|---|---|---|
| Loja **em teste** | Só números de teste e o simulador são atendidos; o resto: silêncio, nada gravado, evento no Registro. Áudio e foto nem são baixados (custo). Nada proativo sai de verdade. | `app/core/turno.py` `porta_fechada`; `app/estado_loja.py` `pode_responder`; `app/modo_envio.py` `real_para` |
| Loja em **sombra** | O Léo gera a resposta, passa pelas mesmas guardas e guarda como sugestão (`sombra_sugestoes`, apagadas após 30 dias); nada é enviado nem gravado como atendimento | `_turno_sombra`; `app/sombra.py` |
| Loja **pausada** | Para só o que a loja manda por iniciativa própria (cutucada, retomadas, pós-venda, reativação). **O atendimento de quem escreve continua.** Dono ou operador pausam e retomam. | `app/pausa.py`; checado em cada trabalho do relógio |
| **Vendedor na conversa** (chamado assumido) | O Léo fica em silêncio. Exceção (M7 V3/M7b): fora do horário da equipe ele responde "só o básico" na hora, se o vendedor não falou nos últimos 30 min; no horário, o relógio cobre (4.3). Se o vendedor assumir enquanto a IA pensa, a resposta é descartada. | `_turno` (passo 15); `app/vendedor_sumido.py` |
| **Chamado aberto** (aguardando) | O Léo continua atendendo com a camada VENDEDOR A CAMINHO (padrão "meio-termo": preço negociado, desconto, crédito e reserva ficam com o vendedor; simulação continua). Não abre outro chamado pelo mesmo assunto. | `app/core/montagem.py` `TEXTOS_EM_ESPERA` |
| **Áudio** | Baixa e transcreve (Gemini); > 2 min ou > 10 MB: frase fixa; não entendeu: frase fixa. O texto transcrito segue o caminho normal. | `app/api/receber_audio.py`; `app/limites_midia.py` |
| **Foto** | Sem juntar mensagens (a foto é um turno sozinha), com a trava. Uma chamada de IA lê a foto; **a imagem nunca é guardada**, só a descrição curta. Documento (CNH etc.): frase fixa + chamado. Não leu: frase fixa + chamado. Foto de carro: chamado de avaliação + troca anotada. | `_turno_imagem`; `app/imagens.py` |
| **Vídeo, figurinha, arquivo, localização** | Frase fixa "só consigo ler texto e áudio" + próximo passo | `turno_midia_nao_suportada` |
| **Instagram** | Só texto (anexo = frase fixa). Pode oferecer o WhatsApp da loja e guarda o telefone dado. Eco da própria resposta é descartado; resposta do vendedor pelo app da Meta = o Léo fica quieto. | `app/api/webhook_instagram.py` |
| **Erro do Gemini** | Tenta de novo **uma vez** sozinho; falhou de novo: "Tive um problema para responder agora. Pode mandar sua mensagem de novo daqui a pouco?" (gravada) e custo tipo "erro" | `invocar_com_nova_tentativa`, `MENSAGEM_ERRO` |
| **Webhook reiniciou no meio** | Fila durável (M8 OC3): antes do "200" a mensagem entra no Redis com a etapa em que está; ao religar (e a cada minuto), o webhook retoma o que ficou pendente: refaz do começo, envia a resposta já pronta ou, se o envio já tinha começado, NÃO reenvia. Nunca responde duas vezes (trava por mensagem + deduplicação da Meta). Confirmada, a entrada sai do Redis; sem confirmar, some sozinha em 3 dias. | `app/fila.py`, `app/api/webhook.py` `retomar_pendentes` |

### 2.5 As guardas, na ordem em que rodam (`PASSOS` em `app/core/pos_processamento.py`)

Cada guarda é uma função com nome. As que gravam (abrem chamado) não rodam na sombra.

1. `texto_interno` — tira colchetes, "Motivo:", "---" e o resumo do chamado que vazou na resposta.
2. `abertura_seca` — tira "Entendido." seco do começo.
3. `preco_inventado` — valor em R$ sem origem em ferramenta ou na conversa → frase segura + chamado.
4. `frases_proibidas` — troca frases como "já estou acompanhando".
5. `regra_de_entrada` — entrada dita como regra → "depende da análise".
6. `risco_e_politica` — pix, reserva, entrega, promoção e "não trabalhamos com..." sem base → frases fixas.
7. `condicao_do_recado` — condição comercial de recado do dono só com ressalva ("a equipe confirma").
8. `promessa_de_foto` — disse que mandou foto e nenhuma saiu → corta.
9. `elogio_da_foto` — (ramo) elogio ao estado do carro da foto do cliente sai.
10. `estado_sem_ficha` — (ramo) estado/qualidade do carro só se veio da ficha.
11. `agendamento` — "agendei" sem a agenda gravar → vira pedido à equipe + chamado; test-drive lembra a CNH (ramo).
12. `chamado_pelo_codigo` — troca (ramo), laudo/leilão/IPVA, pedido de pessoa, promessa de contato → abre chamado.
13. `pos_venda_e_urgencia` — irritado/ameaça (URGENTE) ou problema de quem comprou (PÓS-VENDA) → chamado marcado.
14. `aviso_de_chamado` — o código abriu chamado e a resposta não avisa → acrescenta a frase de contato.
15. `falso_dono` — marca/abre o chamado do falso dono.
16. `emoji` — 0 emoji; 1 se o cliente usou; 0 em assunto sério.
17. `palavra_de_tempo` — tira "logo", "em breve", "já já" da promessa de contato.
18. `dia_de_reabertura` — loja fechada: dia/hora de reabertura errados → horário calculado.
19. `fragmentos` — pedaço solto que sobrou dos cortes; "só um instante" com a loja fechada.
20. `endereco_da_loja` — endereço errado → o do cadastro.
21. `repeticoes` — contato/horário/frase repetidos; pergunta solta depois de corte.
22. `nome_uma_vez` — o nome é pedido uma vez por resposta.
23. `despedida` — "fico à disposição" sai se o cliente não se despediu (não matar a cutucada).
24. `frase_de_oferta` — a guarda tirou a pergunta e não sobrou nenhuma → "Quer a ficha completa ou agendar uma visita?".
25. `proximo_passo` — resposta que abre ou cita o chamado termina com um próximo passo sem a equipe (visita, fotos,
    ficha, nome); cliente quente → a visita para fechar. Nunca em reclamação, pós-venda, urgente ou falso dono.

Depois das guardas: alerta de naturalidade só no log (`app/naturalidade.py`).

### 2.6 O que fica gravado de cada mensagem

`mensagens` (fala do cliente e do Léo, texto puro; foto vira a descrição), `uso_custos` (tokens, latência, custo,
ferramentas), memória da conversa (`checkpoints*` do LangGraph), o que as ferramentas gravaram (leads, trocas,
agendamentos, handoffs, situacao_lead), `logs/recebidas.jsonl` (chegada, sem texto), `logs/leo.log` (registro
técnico; texto do cliente mascarado por `app/console.py`), `registro_acoes` (eventos: loja em teste recusou, foto
falhou).

---

## 3. O relógio (`app/jobs/runner.py`)

Um processo só para o sistema inteiro: pega a trava `trava:runner` no Redis (90 s; outro relógio ligado = este sai)
e grava o sinal de vida `saude:relogio` a cada volta (`app/jobs/batimento.py`). **OC1 (Maratona 8):** a trava é
renovada no começo da volta, depois de CADA trabalho e dentro dos longos (a cada loja e a cada cliente); se venceu e
ninguém a tem (computador suspenso), o relógio pega de novo e anota "retomou" (`saude:relogio:eventos`). Sem Redis, não liga. A volta é a
cada **30 s**; o remarketing, o pós-venda e a reativação rodam a cada **5 min** dentro dela.

**Três travas para enviar de verdade** (`app/modo_envio.py` `real_para`): a chave geral do servidor no `.env`
(`REMARKETING_ENVIO_REAL`, `POS_VENDA_ENVIO_REAL`, `REATIVACAO_ENVIO_REAL`), a chave da loja (Configuração >
Envios) e a loja **no ar** (e fora da sombra). Com qualquer uma fechada: grava "simulado" com o texto e não envia.

| Trabalho | De quanto em quanto | Lê | Decide | Envia | Travas e limites |
|---|---|---|---|---|---|
| Avisos de chamado (`app/jobs/alertas.py` `verificar_handoffs`) | 30 s | `handoffs` aguardando, equipe (`usuarios`) | aviso na hora; re-aviso em `handoff.reaviso_min` (5) e gestor em `handoff.gestor_min` (10), **contando só minutos no horário da equipe** | Telegram (bot de avisos) com link do vendedor (12 h) | etiqueta anti-repetição (`avisos`) |
| Alerta de gasto (`verificar_gastos`) | 30 s | `uso_custos` do dia | 80% e 100% do teto diário da loja | Telegram do operador | 1 vez por dia por faixa; não bloqueia o Léo |
| Chamado parado (`fechar_parados`) | 30 s | `handoffs` abertos + última mensagem | 48 h (`handoff.fechar_parado_h`) sem nenhuma mensagem → fecha com motivo `parado`; o cliente volta ao ciclo | Telegram do gestor | — |
| Vendedor sumido (`app/vendedor_sumido.py` `cuidar_dos_sumidos`) | 30 s | conversas com chamado assumido cuja última fala é do cliente | no horário: lembrete ao vendedor em 10 min, gestor em 20, **o Léo responde o básico em 30**; fora do horário: o Léo responde (respeitando os 30 min do M7b) | Telegram (avisos) e a resposta do Léo pelo canal da loja, pelo **mesmo envio do turno** (fotos primeiro, trava da foto; `app/envio_canal.py`) | **trava por cliente** (OC1); cliente sendo atendido = fica para a próxima volta |
| Cutucada (`app/jobs/cutucada.py` `rodar_cutucadas`) | 30 s | última fala (do Léo, de conversa) sem resposta | 5 min (`remarketing.cutucada_min`), a qualquer hora, 1 por silêncio, só dentro da janela de 24 h, texto do redator (nunca modelo); não sai se o cliente encerrou, o Léo se despediu, chamado/vendedor, não quer contato, comprou, bloqueada, pausada, sombra, ou atraso > 1 h | pelo canal da loja | trava por cliente; fora dos 3 toques e dos limites (tabela própria) |
| Retomadas / toques (`app/jobs/remarketing.py` `rodar_remarketing` + `app/elegibilidade.py`) | 5 min | `elegiveis` (fotografia da loja) e reconferência antes de cada envio | 1º toque 2 h após a cutucada/última fala, **só começando entre 9 h e 20 h** (todo dia); 2º 48 h depois; 3º 120 h depois (no horário de envio da loja, padrão 09:00-19:00, seg-sáb); teto de 3 por **ciclo** (o cliente que volta a falar reabre o ciclo); carência 7 dias após atendimento/visita (até o dia da visita, se tem data); atrasou > 3 dias: não sai | janela aberta: texto do redator (Gemini); WhatsApp fechado: modelo aprovado pela Meta (`retomada_interesse`, `retomada_alternativa`, `retomada_geral`, variantes "_sem_nome") | trava por cliente; 10 por loja por rodada, 3 s entre envios; `remarketing.max_por_dia` (50); `remarketing.limite_mensal` (obrigatório: sem ele não roda); **6 toques em 30 dias** por cliente (`max_toques_30d`); 3 falhas = bloqueado, nova tentativa após 6 h |
| Visita: "Conseguiu vir? Quer remarcar?" | 5 min (dentro do remarketing) | `agendamentos` com `data_marcada`, sem venda | dia seguinte à visita, 10:00 | modelo `visita_remarcar` | uma por visita (`remarcar_em`) |
| Pós-venda (`app/jobs/pos_venda.py` `rodar_pos_venda`) | 5 min | `regua_execucoes` vencidas (régua nasce na venda) | agradecimento, acompanhamento 7 d, avaliação 15 d, conferir transferência (aviso ao vendedor), revisão por tempo (desligada; a por distância rodada saiu no OC3), troca; cancela se não quer contato ou chamado PÓS-VENDA; adia com vendedor; só no horário de envio | texto ou modelo aprovado | 20 por rodada; **trava por cliente** (OC1: ocupado = `adiado`, sai na próxima rodada); **não conta no limite mensal** (o limite conta só remarketing e reativação: `elegibilidade.enviados_no_mes`) |
| Reativação da base (`app/jobs/reativacao.py` `rodar_reativacao`) | 5 min | fila `reativacao` montada no painel | contato da base parado há N meses; 1 vez a cada 180 dias; pula quem teve pós-venda nos últimos 30 dias | modelo `reativacao_cliente`/`reativacao_contato` | 10 por rodada; `remarketing.limite_diario_reativacao` (30); conta no **limite mensal**; **trava por cliente** (OC1: ocupado = `adiado`) |

Fora do relógio, mas também "do tempo": resposta a comentário do Instagram (no webhook, `app/comentarios_instagram.py`,
desligada por padrão, até `instagram.limite_private_replies_h` por hora; OC3: com `instagram.posts_comentario`
preenchido, só os comentários desses posts recebem resposta); limpeza da sombra após 30 dias
(`app/sombra.py`); a memória das conversas sai após 24 h sem uso (`app/core/agent.py` `MemoriaLimitada.podar`).
**Prazo de guarda (OC3, `app/retencao.py`, no relógio a cada 6 h):** com `dados.retencao_dias` preenchido, apaga os
clientes sem mensagem há mais de N dias pelo MESMO caminho da exclusão a pedido (SE0); vendas, resultados e custos
ficam anônimos. Vazio = desligado ("Desligado até o prazo ser definido em contrato").

**Saída do relógio (OC1):** o código de saída diz o porquê: 0 parado de propósito (Ctrl+C, Docker), 1 não ligou
(outro relógio ou Redis fora), 3 outro relógio assumiu a trava, 4 o Redis falhou ao renovar, 5 erro inesperado. O
motivo fica no log e no Redis (`saude:relogio:eventos`, os 50 últimos); se o anterior sumiu sem anotar, o novo anota
código 9. O vigia avisa o operador de cada parada que não foi de propósito e de cada retomada, com o motivo. Os
reinícios de 02 a 06/12 (A3) eram o computador suspendendo: CONFIRMADO no log do relógio e nos eventos de energia do
Windows (mesmos minutos), ver `docs/maratona8.md`.

---

## 4. O chamado e o vendedor

```
ABRIR ─► AVISAR ─► (assumir) ─► CONVERSA COM VENDEDOR ─► FECHAR
  │         │            │                 │                  │
  │         │            │                 │                  ├─ à mão: devolver ao assistente (painel)
  │         │            │                 │                  └─ sozinho: 48 h sem nenhuma mensagem (parado)
  │         │            │                 └─ vendedor sumido: 10/20/30 min (no horário) ou na hora (fora)
  │         │            └─ 1ª resposta pelo painel assume sozinha, com o nome
  │         └─ Telegram: na hora; re-aviso 5 min; gestor 10 min (minutos do expediente)
  └─ o Léo (acionar_handoff) ou o código (guardas, foto, documento, preço inventado, falso dono)
```

1. **Abrir.** Pela ferramenta `acionar_handoff` (o Léo, em caso vermelho) ou pelo código: `chamado_pelo_codigo`,
   `pos_venda_e_urgencia`, `preco_inventado`, `agendamento`, foto/documento (`_chamado_da_foto`), foto do estoque
   que falhou (`app/envio_fotos.py`), falso dono. Grava em `handoffs` com estado `aguardando_humano`; se já existe um
   aberto, o motivo novo é somado ao antigo (`juntar_motivos`). Toda resposta que abre ou cita o chamado termina com
   um próximo passo (guarda 25).
2. **Aviso no Telegram.** Relógio, a cada 30 s (`app/jobs/alertas.py`): para vendedores com Telegram (sem vendedor,
   o gestor), com um link de uso único que abre só aquela conversa no painel por 12 h (`app/links_vendedor.py`).
3. **Painel do cliente.** Aba Atender (`GET /api/v1/atender`) lista as conversas; a conversa (`GET
   /api/v1/conversas/{lead}`) mostra o histórico e as ações permitidas.
4. **Assumir / responder.** `POST /conversas/{lead}/assumir` ou a **primeira resposta** (`/responder` →
   `app/envio_painel.py` `enviar_pelo_painel`), que assume sozinha com o nome de quem respondeu (estado
   `humano_assumiu`) e envia pelo canal da loja. A resposta do vendedor fica em `mensagens` (direção `vendedor`). O
   que o vendedor responde pelo WhatsApp pessoal o sistema não vê.
5. **Vendedor sumido** (`app/vendedor_sumido.py`): a última fala é do cliente e nenhum humano respondeu → lembrete
   ao vendedor (10 min), aviso ao gestor (20 min) e o Léo responde **só o básico** (30 min), dizendo que passa para
   quem está cuidando, sem negociar e sem dizer que o vendedor sumiu; o chamado continua com o vendedor. Fora do
   horário da equipe, o Léo responde na hora (se o vendedor não falou nos últimos 30 min, M7b). Quando a última fala
   é do vendedor e o cliente sumiu: régua normal (cutucada e toques), mesmo com chamado aberto.
6. **Fechar à mão:** `POST /conversas/{lead}/devolver` (`app/handoff.py` `devolver_ao_agente`). **Fechar sozinho:**
   48 h sem mensagem nenhuma (motivo `parado`, aviso ao gestor, o cliente volta ao ciclo das retomadas).
7. **Carência:** depois que um vendedor atendeu, 7 dias sem retomada (`remarketing.carencia_dias`); com visita
   marcada com data, até o dia da visita; chamado fechado por "parado" não conta (`app/elegibilidade.py`).

---

## 5. Os painéis

### 5.1 Painel do operador (Streamlit, `operador.py`)

- **Login:** não tem. Abre só em `127.0.0.1:8502` (no servidor, por túnel SSH). Quem está agindo vem do `.env`
  (`OPERADOR_NOME`); sem ele a tela não abre. Toda tela começa com `exigir_operador()` (`paginas/comum.py`).
- **Vê todas as lojas** (modo sistema da tranca por loja: `banco.declarar_sistema`). Com a loja **no ar**, o operador
  só vê; quem age é a equipe da loja (`app/permissoes.py` `exigir_pode_agir`). Pausar envios é sempre liberado.
- **Telas, o que gravam e quem usa depois:** diagrama completo em `docs/raio_x_excelencia.md`, seção 6. Resumo:

| Tela | Lê | Grava |
|---|---|---|
| Visão geral | saúde (banco, Redis, sinal do relógio, erros de IA), lojas | nada |
| Custos e preços | `precos`, `uso_custos` | `precos` (+ recálculo), Registro |
| Nova loja | — | `lojas`, Registro |
| Resumo | checklist (`app/implantacao.py`), números, `recebidas.jsonl` | `checklist_implantacao`, `estado_lojas` (colocar no ar) |
| Ver como a loja | as mesmas leituras do painel do cliente | (só em teste) `handoffs`, `mensagens`, `vendas`, `resultados`, `estoque`, `regua_execucoes`, `bloqueios_envio`; `pausas_envio` sempre |
| Configuração | `lojas.config`, `usuarios`, `canais`, `estoque`, `conhecimento` | `lojas.config` + `config_historico`; `usuarios`, `links_senha`, `codigos_telegram`; `canais`, `cofre_credenciais`, `numeros_de_teste`; `estoque` + depósito; `conhecimento` + Chroma; `regua_passos` |
| Mensagens automáticas | elegibilidade, envios, resultado | `lojas.config` (Regras), fila `reativacao`, pós-venda da base (`regua_execucoes`) |
| Base de clientes | importações | `importacoes`, `contatos`, `compras_anteriores` |
| Recados do dono | `recados` | `recados` (desativar) |
| Registro | `registro_acoes`, `config_historico`, `pausas_envio` | nada |

### 5.1b Painel do operador em React (Maratona 9; o Streamlit continua)
- Tela em `leo-painel-web/operador/` (build separado, `npm run build:operador`), servida pelo porteiro em
  `https://localhost:8503` (publicada só em 127.0.0.1; no servidor, só por túnel SSH). API `app/api_operador/`
  (peça `api-operador`, prefixo `/api/operador/v1`, contrato `docs/api/operador.yaml`, dados falsos
  `docs/api/mocks_operador/`). Login por e-mail e senha (Argon2), cookie `leo_operador` + CSRF, bloqueio por
  tentativas; primeiro login com `scripts/criar_operador.py`.
- A API só chama as mesmas funções de `app/` que o Streamlit (regra nova só a da experiência).
- Período de experiência: `app/experiencia.py` (regra, avisos), `app/experiencia_relatorio.py` (relatório). Liga na
  cutucada, nos toques (`elegibilidade`), na reativação, no pós-venda e na porta (`estado_loja.pode_responder`).

### 5.2 Painel do cliente (React `leo-painel-web` + API `app/api_painel`, prefixo `/api/v1`)

- **Login:** e-mail + senha (Argon2; 5 erros por e-mail + origem bloqueiam por um tempo: `app/autenticacao.py`).
  Sessão no cookie `leo_sessao` (HttpOnly), 7 dias (`app/sessoes.py`), CSRF em toda escrita. Criar/redefinir senha
  por link de uso único (24 h quando o operador gera; 1 h no "esqueci") — o e-mail ainda é **falso** (grava arquivo).
  Sem 2 fatores.
- **Tranca:** cada pedido marca a loja da sessão na conexão (`banco.marcar_loja_do_pedido`); o usuário `leo_app` do
  banco só vê as linhas dessa loja (RLS, migração 23).

| Papel | Escopo | Abas | Pode fazer |
|---|---|---|---|
| Operador | (não usa este painel) | — | tudo pelo Streamlit |
| Dono | completo | Atender, Leads, Resultado, + Acompanhamento (se retomadas ou pós-venda ligados), + Estoque (se o módulo estiver ligado) | ler/assumir/responder/devolver conversa, registrar venda, reativar contato; pausar/retomar envios e "não enviar" (Acompanhamento); cadastrar e editar carros e fotos (Estoque) |
| Gerente (`gestor`) | completo | iguais ao dono | iguais ao dono |
| Vendedor | atendimento | Atender, Leads | ler/assumir/responder/devolver conversa e registrar venda; **não** vê Resultado nem reativa contato |
| Vendedor pelo link do aviso | link (12 h) | só a conversa do link | as ações da conversa, só nela |

Tabelas por tela: Atender e conversa leem `mensagens`, `handoffs`, `leads`, `trocas`, `agendamentos`, `vendas` e
gravam `handoffs`, `mensagens`, `vendas`, `resultados`, `estoque` (vendido), `regua_execucoes`; Leads e Resultado só
leem (`app/painel_leitura.py`); Acompanhamento lê os envios e grava `pausas_envio` e `bloqueios_envio`; Estoque lê e
grava `estoque` e o depósito de fotos. **Importar o estoque (ES1, `app/importar_estoque.py`, operador e painel):**
planilha modelo CSV/XLSX ou texto colado (a IA monta a MESMA prévia e nunca grava; o que não veio fica vazio e
marcado; número que não está no texto sai); prévia com novo/alterado/igual/incompleto/erro, linha e motivo; grava
só ao confirmar (a prévia é refeita); desfazer a última; quem importou fica registrado. Regras de carro (colunas,
obrigatórios, como achar o mesmo carro) em `segmentos/veiculos/importacao.py`. O Léo só lê a tabela `estoque`.
**ES2:** fotos em massa (`app/fotos_em_massa.py`: o nome do arquivo liga ao carro pelo código ou "marca modelo ano",
com prévia; sem par = a pessoa escolhe; mesmo preparo das fotos); "vendido na loja" (`estoque.vender_no_balcao`:
venda de balcão com motivo, o carro fica indisponível na hora, NÃO é venda registrada; `registrar_venda` continua
o caminho da venda com cliente); ficha completa (`estoque.salvar_ficha`, campos do ramo em `segmentos/veiculos/ficha.py`;
o Léo lê pela ferramenta `detalhes_veiculo` e, com até 3 carros, também pela `consultar_estoque`; laudo e IPVA respondidos pela ficha não abrem chamado); histórico de preço
(`estoque.historico_de_preco`), visível na ficha do painel e do operador.

---

## 6. O banco (PostgreSQL 17, versão 33)

### 6.1 As tabelas por assunto

**Loja e configuração**
- `lojas` — cada loja: nome, ativo, `config` (JSON com tudo da Configuração), `versao_config`.
- `config_historico` — cada campo salvo: quem, antes, depois (base do Desfazer).
- `estado_lojas` — em teste ou no ar, e desde quando.
- `numeros_de_teste` — quem a loja em teste atende.
- `checklist_implantacao` — itens manuais do checklist.
- `canais` — WhatsApp/Telegram/Instagram de cada loja (id externo, ativo).
- `registro_acoes` — quem fez o quê, quando, antes e depois.

**Pessoas e login**
- `usuarios` — equipe e operador: nome, papel, e-mail, WhatsApp, Telegram, recebe avisos.
- `acessos` — tentativas de login (para o bloqueio).
- `sessoes` — sessões do painel (só o hash do token).
- `links_senha` — links de criar/redefinir senha (hash).
- `links_vendedor` — links do aviso ao vendedor (hash, 12 h, uso único).

**Conversas e mensagens**
- `mensagens` — toda fala (cliente, Léo, vendedor), canal, tipo, autor.
- `leads` — ficha do cliente (nome, interesse, pagamento, troca, prazo, origem).
- `situacao_lead` — pediu tempo / sem interesse / não contatar.
- `optouts` — pedido de não receber mais mensagens.
- `interesse_veiculo` — carros de interesse do cliente.
- `trocas` — carro do cliente para a troca.
- `agendamentos` — visitas, test-drives, ligações (texto + data de verdade).
- `recados` — recados do dono/gerente para o Léo.
- `sombra_sugestoes` — o que o Léo diria em modo sombra (30 dias).
- `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations` — memória do LangGraph (criadas
  pelo `PostgresSaver.setup()` em `banco._preparar_tabelas_da_memoria`, fora da nossa numeração). **Não têm
  `loja_id`**: a loja vai dentro da chave da conversa (`thread_id` = `"<loja>:<canal>:<cliente>"`,
  `app/chaves.py`), então **ficam fora da tranca por loja** do banco.

**Chamados**
- `handoffs` — chamados: estado, motivo, resumo, vendedor, avisos (avisado/reavisado/gestor), encerramento e motivo.
- `avisos` — cada aviso do bot de avisos (etiqueta anti-repetição).

**Estoque e fotos**
- `estoque` — carros (marca, modelo, ano, km, cor, câmbio, preço, situação, fotos = referências do depósito). As
  fotos em si ficam no depósito (volume `leo_fotos` ou nuvem S3/R2), não no banco. ES1: `codigo_loja` (o código
  da planilha da loja) e `final_placa`.
- `importacoes_estoque` (ES1) — cada importação confirmada: quem, origem (planilha ou texto), resumo e o que
  desfazer (criados e o "antes" dos alterados).
- ES2: `estoque.ficha` (JSON com os campos opcionais do ramo), `estoque.vendido_na_loja_em/_motivo/_por` (venda de
  balcão) e `precos_estoque` (cada mudança de preço: antes, depois, quando, quem; gravada na mesma transação).

**Régua e envios**
- `remarketing_envios` — cada toque (ciclo, toque, estado, texto, modelo).
- `remarketing_cutucadas` — uma cutucada por silêncio.
- `reguas`, `regua_passos`, `regua_execucoes` — réguas de pós-venda, seus passos e cada passo agendado/enviado.
- `modelos_loja` — situação dos modelos da Meta por loja.
- `pausas_envio` — pausar/retomar envios da loja.
- `bloqueios_envio` — "não enviar"/"não procurar mais" escolhidos pela loja.
- `importacoes`, `contatos`, `compras_anteriores` — base antiga da loja (planilha).
- `reativacao` — fila de reativação da base.

**Vendas**
- `vendas` — a venda (cliente, carro, data, forma de pagamento) — caminho único `registrar_venda`.
- `resultados` — o resultado da conversa (para os números).

**Custos**
- `uso_custos` — cada turno/transcrição/foto/erro: tokens, latência, custo, ferramentas. OC3: também o
  embedding do conhecimento (tipo `embedding`, ao indexar e ao buscar), na loja certa.
- `precos` — preços da IA e das mensagens (valem para todas as lojas).

**Instagram**
- `instagram_comentarios` — comentários tratados (dedup e limite por hora).
- `instagram_legendas` — legendas dos posts (carro citado).
- `clientes_vinculados` — "mesmo cliente" no Instagram e no WhatsApp (nunca entre lojas).
- `pedidos_exclusao` — pedidos de exclusão de dados da Meta.

**Cofre**
- `cofre_credenciais` — token de cada canal, cifrado (AES-256-GCM; a chave fica só no `.env`).

**Códigos do Telegram**
- `codigos_telegram` — códigos de uso único do "Descobrir o número do Telegram" (hash).
- `bots_ouvindo` — sinal de cada bot ligado pelo serviço de bots.

Controle: `migracoes_aplicadas` (versão e nome de cada migração).

### 6.2 A tranca por loja

- **Onde vale:** em toda tabela com `loja_id` (migração 23, função `leo_pode_ver`), para o usuário do app
  (`leo_app`), que não é dono das tabelas. A conexão só vê a loja marcada nela (`leo.loja`). Na API do painel cada
  pedido marca a loja da sessão. Também há chave estrangeira de `loja_id` para `lojas` (migração 24). O teste
  `tests/test_se3_tranca.py` reprova tabela nova com `loja_id` sem a tranca.
- **Onde não vale (modo sistema, vê todas as lojas, de propósito):** o webhook, o serviço de bots, o relógio e os
  trabalhos, o vigia, o painel do operador, o simulador e os scripts (`banco.declarar_sistema`, lista no
  `docs/seguranca.md`). Nesses, quem protege é a catraca de `loja_id` no código (`tests/test_catraca_loja.py`) e o
  `loja_id` injetado nas ferramentas. O usuário **dono** (só o serviço `migrar`) passa por cima.
- **Fora do banco:** o Chroma (conhecimento) e o depósito de fotos separam por loja no código (metadado `loja_id`;
  pasta/chave por loja), sem tranca própria.

### 6.3 As migrações (1 a 33)

1 a 19 foram escritas no SQLite (lista recuperada do `banco.py` anterior ao PostgreSQL, commit `994c680^`); no
PostgreSQL elas viraram **uma só**, a 20 (`migracoes/020_base_postgres.sql`).

| # | O que fez |
|---|---|
| 1 | Base multi-loja: `lojas`, `canais`, `usuarios`, `optouts`, `uso_custos`, `precos`, `conhecimento`, `config_historico`; `leads` refeita com loja |
| 2 | `uso_custos` ganha tipo (turno, transcrição, erro), modelo e "custo completo" |
| 3 | `situacao_lead`; motivo no opt-out; autor na mensagem; origem e re-aviso/gestor no chamado |
| 4 | `avisos` (bot de avisos sem repetir) |
| 5 | Etapa 2: `remarketing_envios`, `vendas`, `reguas`, `regua_passos`, `regua_execucoes`, `modelos_loja`, `interesse_veiculo` |
| 6 | Base antiga da loja: `importacoes`, `contatos`, `compras_anteriores` |
| 7 | `reativacao` |
| 8 | `pausas_envio` |
| 9 | `bloqueios_envio` ("não enviar" da loja) |
| 10 | `registro_acoes` |
| 11 | `estado_lojas` e `numeros_de_teste` (em teste / no ar) |
| 12 | Login: `usuarios` refeita com e-mail e papéis; `acessos` (em Python) |
| 13 | `checklist_implantacao` |
| 14 | Índices para as telas do operador |
| 15 | `sessoes` |
| 16 | `links_senha` |
| 17 | `links_vendedor` |
| 18 | **Não existe** (nunca será usada) |
| 19 | `recados` |
| 20 | Modo sombra (`sombra_sugestoes`) no SQLite; no PostgreSQL, a **migração-base** que equivale a 1-20 |
| 21 | Instagram: id da mensagem no canal, `instagram_comentarios`, `instagram_legendas`, `clientes_vinculados`, `pedidos_exclusao`, origem |
| 22 | Cofre: `cofre_credenciais` |
| 23 | Tranca por loja (RLS) em toda tabela com `loja_id` |
| 24 | Chaves estrangeiras de `loja_id` |
| 25 | `remarketing_cutucadas` |
| 26 | Ciclo do remarketing (coluna `ciclo`, unicidade por ciclo) |
| 27 | Motivo de encerramento do chamado (`parado`) |
| 28 | Visita com data (`data_marcada`, `remarcar_em`) |
| 29 | `codigos_telegram` e `bots_ouvindo` |
| 30 | Importar estoque (M8 ES1): `estoque.codigo_loja`, `estoque.final_placa`, tabela `importacoes_estoque` (desfazer) |
| 31 | Ficha, balcão e preço (M8 ES2): `estoque.ficha`, `estoque.vendido_na_loja_em/_motivo/_por`, tabela `precos_estoque` |
| 32 | Sessões do painel do operador em React (M9 OP1): tabela `sessoes_operador` (sem `loja_id`) |
| 33 | Período de experiência (M9 OP5): tabela `experiencias` (uma por loja; na tranca) |

Próxima livre: **32**.

---

## 7. Conhecimento (RAG): do texto da loja até a resposta do Léo

```
OPERADOR (Configuração > Conhecimento)
  │  título (até 120) + texto (até 50.000 caracteres), só texto colado
  ▼
app/conhecimento.py salvar_documento
  ├─ gravar: tabela conhecimento (fonte da verdade) + registro_acoes (texto inteiro, para o Desfazer) → COMMIT
  └─ indexar (logo depois, no mesmo clique):
       1. apaga do Chroma todos os pedaços deste documento ("doc:<id>")
       2. corta o texto em pedaços de 500 caracteres (sobreposição 100)
       3. cada pedaço vira vetor pelo Google (gemini-embedding-001)
       4. grava no Chroma (volume leo_chroma) com loja_id e documento_id
     falhou? o texto está salvo; a tela avisa e o "Atualizar a consulta do assistente" refaz a loja inteira
  ▼
CLIENTE pergunta "como funciona a troca?"
  ▼
Gemini (o prompt NÃO tem o texto; diz para usar buscar_conhecimento em dúvidas de política)
  ▼  pede a ferramenta
tools/buscar_conhecimento.py buscar_conhecimento(pergunta, loja_id injetado pelo código)
  1. índice mudou desde que este processo abriu? reabre (O9)
  2. a pergunta vira vetor (Google)
  3. busca os 3 pedaços mais parecidos SÓ desta loja (filtro loja_id)
  4. devolve os 3 pedaços (ou "Não encontrei essa informação nas políticas da loja.")
  ▼
Gemini escreve a resposta com os pedaços → 25 guardas → cliente
```

Respostas pontuais (o que vai para onde, quando indexa, Gemini, PDF/Word, editar/apagar, outra loja): ver
`docs/raio_x_excelencia.md`, seção 1. Resumo: **só índice, na hora de salvar, com o Gemini (embedding), sem arquivo,
o índice velho sai (com duas brechas), uma loja não vê a outra pelo filtro (tranca única).**

---

## 8. Segredos e segurança

### 8.1 Nomes das variáveis do `.env` (só os nomes; tirados do código e do `docker-compose.yml`)

| Assunto | Variáveis |
|---|---|
| Banco | `POSTGRES_SENHA`, `BANCO_APP_USUARIO`, `BANCO_APP_SENHA`, `BANCO_URL`, `BANCO_URL_DONO`, `BANCO_PORTA`, `BANCO_POOL_MIN`, `BANCO_POOL_MAX`, `BANCO_POOL_MEMORIA_MAX`, `BANCO_POOL_ESPERA_S` |
| Redis | `REDIS_SENHA`, `REDIS_URL`, `REDIS_PORTA`, `REDIS_MAX_CONEXOES`, `REDIS_ESPERA_S` |
| IA | `GOOGLE_API_KEY`, `LEO_API_TETO_USD`, `LEO_JUIZ_MODELO`, `LEO_JUIZ_TETO_USD`, `LEO_TURNO_THREADS` |
| WhatsApp | `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID` (e tokens por loja no padrão `WHATSAPP_TOKEN_LOJAx`, reserva do cofre) |
| Instagram | `INSTAGRAM_VERIFY_TOKEN`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_API_URL`, `INSTAGRAM_API_VERSAO`, `INSTAGRAM_TOKEN_LOJAx` |
| Telegram | `TELEGRAM_TOKEN` (e `TELEGRAM_TOKEN_LOJAx`), `TELEGRAM_AVISOS_TOKEN`, `TELEGRAM_AVISOS_BOT_NOME`, `TELEGRAM_AVISOS_OPERADOR_CHAT_ID` |
| Envio real (chave geral) | `REMARKETING_ENVIO_REAL`, `POS_VENDA_ENVIO_REAL`, `REATIVACAO_ENVIO_REAL` |
| Cofre e backup | `LEO_CHAVE_MESTRA`, `LEO_CHAVE_MESTRA_NOVA` (troca de chave), `LEO_CHAVE_BACKUP`, `LEO_BACKUP_DESTINO`, `LEO_BACKUP_PASTA`, `LEO_PG_FERRAMENTAS`, `LEO_PG_CONTEINER`; OC2: `LEO_BACKUP_HORA`, `LEO_BACKUP_COPIAS`, `LEO_BACKUP_CONFERIR_DIA`, `LEO_BACKUP_NUVEM_ENDPOINT`, `LEO_BACKUP_NUVEM_BALDE`, `LEO_BACKUP_NUVEM_CHAVE_ID`, `LEO_BACKUP_NUVEM_SEGREDO`, `LEO_BACKUP_NUVEM_REGIAO`, `LEO_BACKUP_NUVEM_PREFIXO` |
| Erros (OC2) | `LEO_ERROS_DSN` (vazio = desligado), `LEO_ERROS_AMBIENTE` |
| Fotos | `FOTOS_DEPOSITO`, `FOTOS_PASTA`, `FOTOS_NUVEM_ENDPOINT`, `FOTOS_NUVEM_BALDE`, `FOTOS_NUVEM_CHAVE_ID`, `FOTOS_NUVEM_SEGREDO`, `FOTOS_NUVEM_REGIAO`, `FOTOS_NUVEM_URL_PUBLICA` |
| E-mail | `LEO_EMAIL_PROVEDOR`, `LEO_EMAIL_PASTA`, `LEO_EMAIL_REMETENTE` |
| Endereços e porteiro | `LEO_DOMINIO`, `PORTEIRO_IP`, `PORTEIRO_PORTA`, `PORTEIRO_PORTA_HTTP`, `PAINEL_ORIGEM`, `PAINEL_URL`, `API_PUBLICA_URL`, `LEO_ENDERECO_PUBLICO`, `TELA_PASTA` |
| Operação | `OPERADOR_NOME`, `PAINEL_NOME`, `VIGIA_PECAS`, `VIGIA_SINAL`, `COMPOSE_PROFILES`, `LEO_ENV_ARQUIVO` |

Regra: chaves só no `.env` do projeto (nunca variável do sistema); `.env`, `*.db`, `logs/` fora do Git.

### 8.2 As camadas

- **Cofre** (`app/cofre.py`, migração 22): o token de cada canal de cada loja é cifrado com AES-256-GCM; a chave
  mestra fica só no `.env`. A tela Canais só grava ("Colar o token"), nunca mostra. Reserva antiga: o nome de uma
  variável do `.env` em `canais.token_ref`.
- **Backup cifrado** (`app/backup.py`, `scripts/backup.py`): `pg_dump` → cifrado (Fernet) com uma chave separada →
  pasta. Restauração num banco separado, com contagem conferida. **OC2:** automático todo dia (`app/backup_diario.py`,
  serviço `backup`), com as fotos do depósito local; destino pasta ou nuvem S3/R2 (desligada sem as variáveis);
  14 cópias; conferência de restauração semanal; o Chroma não entra (refaz-se pelo banco). O vigia avisa backup que
  falhou ou não rodou (26 h sem backup certo).
- **Captura de erros (OC2)** (`app/erros.py`): compatível com o Sentry, desligada sem `LEO_ERROS_DSN`. O evento leva
  só o tipo do erro, a peça e o rastro (arquivo, função, linha); nunca a mensagem, variáveis, texto de cliente,
  telefone ou token. Mesmo erro = mesmo grupo, e no máximo 1 envio a cada intervalo.
- **Saúde pública (OC2)** (`app/saude_publica.py`, `GET /saude` pelo porteiro): responde só "ok" (200) ou "falha"
  (503), para um monitor de fora ver o servidor inteiro cair. Cadastro: `docs/hospedagem_pendencias.md`.
- **Vigia** (`app/vigia.py`): a cada minuto confere banco, Redis, sinal do relógio, canal parado, erros de IA e a
  saúde das peças; avisa o operador no Telegram (1 por problema a cada 30 min e "voltou ao normal"). Não vê o
  servidor inteiro cair: para isso, o monitor de fora consulta `/saude` (OC2). Também avisa backup com problema
  (OC2) e cada parada/retomada do relógio (OC1).
- **Porteiro** (`docker/Caddyfile`): HTTPS (certificado local no PC; Let's Encrypt com domínio de verdade);
  cabeçalhos HSTS, `nosniff`, `Referrer-Policy`, `X-Frame-Options`, `Permissions-Policy`, sem `Server`; limite de
  corpo 20 MB na API e 1 MB no webhook; o IP real vem só do porteiro (a API confia só em 172.28.0.10).
- **Webhooks:** assinatura HMAC conferida em tempo constante, falha fechada sem segredo
  (`app/api/webhook.py` `assinatura_valida`).
- **Senhas e tokens:** Argon2 para senha; só o hash de sessão, links e códigos no banco.
- **CI do GitHub** (`.github/workflows/testes.yml`): a cada push e pull request, a suíte inteira em 4 partes com
  PostgreSQL 17 e Redis 7 descartáveis e chave de IA falsa; `pip-audit` (pacotes com falha conhecida), `gitleaks`
  (segredo no histórico) e teste de UTF-8. Sem testes com Gemini (`-m api`) no CI.

---

## 9. Pacote do ramo: o que é motor e o que é de veículos

**Motor (serve para qualquer ramo):** `app/` (canais, turno, guardas gerais, chamado, painéis, login, relógio,
retomadas, pós-venda, custos), `tools/` (fotos, simulação, agenda, lead, chamado, conhecimento, interesse, recado),
`prompts/base.md` (com trechos `{{ramo:...}}`), `app/api_painel/`, `paginas/`, o banco.

**Ramo de veículos (`segmentos/veiculos/`):**

| Arquivo | O que é |
|---|---|
| `prompt.md` | persona e objetivo (camada 3 do prompt) |
| `ferramentas.py` | ferramentas do ramo (`consultar_estoque`, `detalhes_veiculo`, `registrar_troca`) e quais do motor entram por módulo |
| `consultar_estoque.py`, `detalhes_veiculo.py`, `registrar_troca.py` | as ferramentas de carro |
| `catalogo.py` | o catálogo do ramo = a tabela `estoque` (`app/catalogo.py` pergunta a ele) |
| `guardas.py` | ganchos de guarda (elogio da foto, estado sem ficha, CNH no test-drive, chamado por troca, descrição da foto) |
| `categorias.py`, `comprador.py` | SUV/sedã/hatch e perfil do comprador |
| `textos.py` | linhas da identidade (aceita troca) e trechos do `base.md` |
| `modelos.json` | modelos de mensagem da Meta do ramo |
| `reguas.json` | régua de pós-venda do ramo |

**Ainda de carro no motor (lista LEGADO de `tests/test_catraca_ramo.py`):** `app/estoque.py`, `app/api_painel/carros.py`
e `rotas_estoque.py` (km, câmbio), `app/guarda_politica.py` (km, SUV, picape), `app/imagens.py` (placa), `app/demo.py`,
`app/estoque_conhecimento.py`, `app/painel_leitura.py`,
`app/custos.py`/`app/precos.py`; e no banco: `estoque` (km, câmbio) e `vendas.veiculo_id`. Os roteiros da bancada de
carro continuam em `bancada/roteiros/`.

**O que uma imobiliária precisaria trazer** (contrato em `docs/pacote_de_ramo.md`; existe um ramo de teste oculto
`segmentos/_exemplo_imoveis/` com prompt, catálogo em JSON, ferramentas e guardas): `prompt.md` de corretor;
`catalogo.py` de imóveis (com uma tabela própria ou o "catálogo" genérico que ainda não existe no banco: tipo,
bairro, quartos, área, valor de venda/aluguel); ferramentas (buscar imóvel, agendar visita já existe no motor,
simulação de financiamento imobiliário); guardas (não prometer aprovação, não inventar condomínio/IPTU);
`modelos.json` e `reguas.json` próprios (pós-locação/pós-venda); roteiros de bancada; e tirar do motor o que é de
carro (LEGADO), o que a decisão 3 manda fazer só com um 2º ramo real.

---

## 10. Onde mexer para...

| Para... | Onde | Teste que protege |
|---|---|---|
| mudar o texto de um modelo da Meta | `segmentos/veiculos/modelos.json` (e aprovar de novo na Meta) | `tests/test_etapa2_bloco1.py`, `tests/test_rg3_textos_e_prazos.py` |
| mudar um prazo da régua de pós-venda | `segmentos/veiculos/reguas.json` (lojas existentes: `scripts/copiar_regua.py` com confirmação) | `tests/test_rg1_regua.py`, `tests/test_rg2_regua.py` |
| mudar o prazo de um toque/cutucada | padrão em `app/elegibilidade.py` / `app/jobs/cutucada.py`; por loja na Configuração (`remarketing.*`) | `tests/test_rg3b_cutucada.py`, `tests/test_rg3c_ajustes.py`, `tests/test_m7_v1_retomada.py` |
| criar uma guarda | função em `app/guarda_politica.py` + passo com nome em `PASSOS` (`app/core/pos_processamento.py`), no lugar certo | `tests/test_m3_n4_ordem.py` (a ordem) + teste novo; rodada `-m api` |
| criar uma guarda só de carro | `segmentos/veiculos/guardas.py` (gancho) | `tests/test_sg1_pacote_de_ramo.py`, `tests/test_catraca_ramo.py` |
| criar uma ferramenta do motor | `tools/<nome>.py` + `app/core/montagem.py` (`FERRAMENTAS_UNIVERSAIS`/`TODAS_AS_FERRAMENTAS`, `DESCRICOES`) + `app/core/agent.py` (injeção de loja/cliente) | `tests/test_p0_tools_sem_loja_padrao.py`, `tests/test_tools.py`, `tests/test_catraca_loja.py` |
| criar uma ferramenta só de carro | `segmentos/veiculos/ferramentas.py` | `tests/test_sg1_pacote_de_ramo.py` |
| mudar o prompt | `prompts/base.md` ou `segmentos/veiculos/prompt.md` (vale na próxima mensagem) | `tests/prompt_de_referencia.py` + bancada com Gemini real (obrigatória) |
| criar um campo de configuração | `app/lojas.py` (padrão e validação) + `app/config_tela.py` (`Campo` e assunto) + quem usa em `app/` | `tests/test_s4a_configuracao.py`, `tests/test_s10a_funcoes.py` (todo campo num lugar só) |
| criar uma tela no operador | `paginas/operador/<tela>.py` + `paginas/menu.py`; regra em `app/` | `tests/test_s10b_limpeza.py`, `tests/test_separar_painel.py` |
| criar uma tela/rota no painel do cliente | rota em `app/api_painel/rotas_*.py` + `docs/api/openapi.yaml` + mocks; tela em `leo-painel-web/src/modulos/<aba>/` + `registro.ts` | `tests/test_c2e_contrato.py`, `docs/api/conferir_mocks.py`, `npm test` |
| criar uma migração | `migracoes/034_<nome>.sql` (próxima livre: 34); tabela com `loja_id` entra na tranca | `tests/test_pg1_banco.py`, `tests/test_se3_tranca.py` |
| criar um canal novo | `app/channels/<canal>.py` (classe `Canal`) + porta em `app/api/` + `app/canais.py` + `app/estado_loja.py` `TIPOS_DE_CANAL` | `tests/test_ig1_instagram.py` (modelo de como foi o Instagram), `tests/test_p7b_porta.py` |
| mudar quem recebe aviso de chamado | `app/jobs/alertas.py` `_handoffs_da_loja`; tempos na Configuração (`handoff.*`) | `tests/test_etapa1_bloco7b.py`, `tests/test_p6c_handoff_config.py` |
| mudar o "vendedor sumido" | `app/vendedor_sumido.py` | `tests/test_m7_v3_vendedor_e_visita.py`, `tests/test_m7b_ajustes.py` |
| mudar o horário/fuso | só `app/relogio.py` (fonte única) | `tests/test_h13_horario.py`, `tests/test_h14_horario.py`, `tests/test_horario_por_dia.py` |
| mudar a guarda de preço | `app/guarda_politica.py` `resposta_tem_preco_inventado` (testar km, ano, "mil", por extenso) | `tests/test_s1_guarda_preco.py`, `tests/test_guarda_formatos.py` |
| mudar o envio de fotos | `app/envio_fotos.py`, `app/fotos.py`, `app/deposito.py` (caminho único) | `tests/test_fotos_f1.py`, `tests/test_fotos_f2.py`, `tests/test_l7_fotos_rajada.py` |
| mudar o checklist de implantação | `app/implantacao.py` `ITENS` | `tests/test_m7_im_implantacao.py` |
| mudar o que a loja em teste deixa passar | `app/estado_loja.py`, `app/modo_envio.py` | `tests/test_p7a_estado_loja.py`, `tests/test_p7b_porta.py` |
| mudar o e-mail | `app/email_envio.py` (provedor novo = classe nova) | `tests/test_se2_email.py` |
| mudar o backup | `app/backup.py`, `scripts/backup.py` | `tests/test_se2_backup.py` |
| mudar o vigia | `app/vigia.py` | `tests/test_se1_vigia.py` |

Testes: `python -m pytest -q` (158 arquivos de teste); com o Gemini real só sob demanda (`-m api`, bancada).
