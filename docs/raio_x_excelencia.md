# Raio-x de excelência: o que está abaixo do padrão de mercado

Data: 06/12/2026 (decisões registradas como 02/12/2026, a pedido). Branch `raio-x-excelencia`, saída da `main`
(`3a42ecd`). **Só leitura: nenhum código, banco, Docker, demo ou `.env` foi aberto ou mudado. Sem Gemini.**

Como foi feito: tudo o que está em "Como está hoje" foi conferido **no código** (arquivo e função citados). A coluna
"O que o mercado faz" vem do conhecimento geral de como SaaS profissionais de atendimento, CRM e revenda de veículos
funcionam (Intercom/Zendesk/HubSpot para atendimento e contas; RD Station/Kommo/Octadesk/Blip no Brasil; sistemas de
revenda com integração a portais); **não foi feita pesquisa nova hoje**. Onde o texto diz "NÃO CONFIRMADO", a
afirmação não deu para provar só lendo o código.

Legenda de gravidade: **BLOQUEIA** = bloqueia a 1ª loja; **IMPORTANTE** = precisa existir logo depois; **ESPERA** =
pode esperar. Tamanho: **P** (até 1 dia), **M** (2 a 5 dias), **G** (mais de uma semana).

Companheiro deste documento: `docs/mapa_do_sistema.md` (o sistema de ponta a ponta, para o analista).

---

## 1. Resposta com certeza: o texto da Configuração > Conhecimento

| Pergunta | Resposta | Onde (arquivo e função) |
|---|---|---|
| Vai para o índice (RAG/Chroma), para o prompt ou para os dois? | **Só para o índice.** O texto é gravado na tabela `conhecimento` (a fonte da verdade) e cortado em pedaços que vão para o Chroma. **O prompt NÃO leva o texto**: `montar_prompt` não tem camada de conhecimento; o prompt só manda o Léo usar a ferramenta (`DESCRICOES["buscar_conhecimento"]` e a linha da entrada no `segmentos/veiculos/prompt.md`). O Léo só "vê" o texto quando chama `buscar_conhecimento`, que devolve os **3 pedaços mais parecidos** com a pergunta (pedaço de 500 caracteres, 100 de sobreposição). | Tela: `paginas/operador/config_conhecimento.py` `_salvar`. Gravação: `app/conhecimento.py` `salvar_documento` → `gravar` (tabela + Registro) → `indexar` (Chroma). Prompt: `app/core/montagem.py` `montar_prompt` (sem camada). Busca: `tools/buscar_conhecimento.py` `buscar_conhecimento` (`similarity_search(k=3)`). |
| Quando é indexado? | **Na hora de salvar**, no mesmo clique, logo depois de o texto ser gravado no banco (commit primeiro, índice depois). Se o índice falhar, o texto não se perde: a tela avisa "O texto foi gravado, mas o assistente ainda não consegue consultá-lo" e o botão "🔄 Atualizar a consulta do assistente" (dentro de "Se o assistente não estiver achando um texto") refaz o índice da loja inteira. O bot de atendimento, em outro processo, percebe a mudança do arquivo do índice e reabre antes da próxima busca (decisão O9). | `app/conhecimento.py` `salvar_documento`, `reindexar_loja`; `tools/buscar_conhecimento.py` `_get_banco_conhecimento` (confere `_assinatura` do `chroma.sqlite3`). Também por terminal: `ingestao_rag.py --loja N` (importa `.txt` e reindexa). |
| Usa o Gemini? | **Sim, duas vezes.** Para indexar, cada pedaço vira um vetor pelo modelo de embeddings do Google (`models/gemini-embedding-001`, chave `GOOGLE_API_KEY`). Para buscar, **cada pergunta do cliente** também vira vetor pelo mesmo modelo. Depois, os pedaços achados entram na conversa do Gemini que responde (`gemini-3.1-flash-lite`). O custo do embedding **não é anotado** em `uso_custos` (nenhuma menção a embedding em `app/custos.py`/`app/precos.py`). | `tools/buscar_conhecimento.py` `_get_banco_conhecimento` (`GoogleGenerativeAIEmbeddings`); `app/config.py` `MODELO_LLM`. |
| Documento em arquivo (PDF/Word) é aceito? | **Não.** A tela só tem caixa de texto (`st.text_area`), título até 120 caracteres e texto até 50.000. Não existe envio de PDF, Word nem imagem. O único caminho "por arquivo" é o script de terminal, e só aceita `.txt` em `conhecimento/loja_<n>/`. | `paginas/operador/config_conhecimento.py` `_novo`; `app/conhecimento.py` `_validar`; `ingestao_rag.py` `arquivos_da_loja`. |
| Editou o texto: o índice velho sai? | **Sai.** `indexar` apaga primeiro todos os pedaços daquele documento (marcados `documento_id = "doc:<id>"`) e depois grava os novos. Duas brechas: (a) se o Google falhar **depois** de apagar, o documento fica fora do índice (o Léo responde "Não encontrei") até alguém clicar em Atualizar; a tela avisa. (b) **NÃO CONFIRMADO por teste, mas é o que o código faz:** numa conversa que já está acontecendo, os pedaços que o Léo buscou ANTES ficam na memória daquela conversa (`MemoriaLimitada`, até 24 h sem uso), então ele pode repetir o texto antigo nessa conversa. | `app/conhecimento.py` `indexar`, `remover_do_indice`; `app/core/agent.py` `MemoriaLimitada`. |
| Apagou o texto: o índice velho sai? | **Sai**, depois de apagar a linha do banco (`remover_do_indice`). Se a remoção do índice falhar, **o texto apagado continua sendo achado pelo Léo** até o "Atualizar" (a tela avisa com a mesma mensagem). O "Desfazer" recria o documento e indexa de novo. | `app/conhecimento.py` `apagar_documento`; `app/estoque_conhecimento.py` `desfazer_ultima`. |
| Uma loja pode ver o conhecimento de outra? | **Pelo caminho normal, não.** Cada pedaço leva `loja_id`; a busca filtra `{"loja_id": loja}` e o `loja_id` é injetado pelo código (o modelo não escolhe). O "Atualizar" apaga e refaz só os pedaços da loja. Há teste com duas lojas (`tests/test_s4c_estoque_conhecimento.py::test_duas_lojas_no_conhecimento`). **Mas é uma tranca só:** o Chroma é **uma coleção única para todas as lojas**, sem a "tranca por loja" do banco (RLS vale só no PostgreSQL); um código novo que esqueça o filtro mistura lojas. A tabela `conhecimento` tem RLS (migração 23). O painel do cliente não tem tela de conhecimento; só o operador (que vê todas as lojas). | `tools/buscar_conhecimento.py` (`filtro = {"loja_id": ...}`); `app/core/agent.py` `no_ferramentas` (sobrescreve `loja_id`); `app/conhecimento.py` `reindexar_loja`. |

Outros fatos do caminho do conhecimento: o Chroma fica num volume do Docker (`leo_chroma`) **montado em todas as
peças Python** e aberto por vários processos ao mesmo tempo (webhook, bots, relógio, operador); o próprio Chroma
recomenda um processo só por pasta (risco ver item C4). O backup (`app/backup.py`) **não copia o Chroma** (dá para
refazer pelo banco com o Atualizar, loja por loja).

---

## 2. Achados no código que nenhum documento listava

Achados durante a leitura (são defeitos ou descompassos, não decisões). Nenhum foi corrigido (só leitura).

| # | O que | Onde | Efeito |
|---|---|---|---|
| A1 | **Quatro campos da Configuração são gravados e nada no código os lê**: "Espera para juntar mensagens seguidas" (`atendimento.debounce_s`; o código usa a constante 8 s), "Guardar conversas por quantos dias" (`dados.retencao_dias`), "Posts que valem" do Instagram (`instagram.posts_comentario`) e "Revisão: a cada quantos km" (`pos_venda.revisao_km`). | `app/config_tela.py` `CAMPOS`; `app/redis_debounce.py` `DEBOUNCE_SEGUNDOS`; busca no código inteiro sem uso | O operador muda, a tela diz que salvou, nada muda. O da retenção é o pior: parece que existe apagamento por prazo (LGPD) e não existe. (O `raio_x_vendas.md` A17 citava `atendimento.debounce_s` como a regra; a regra real é a constante.) |
| A2 | **O "vendedor sumido" responde pelo relógio sem a trava por cliente** e **sem mandar as fotos** que o Léo escolheu. | `app/vendedor_sumido.py` `responder_de_verdade` (chama `_turno` e `EnviadorReal().texto`, ignora `resultado.midias`, não chama `adquirir_lock_sincrono`) | Cliente escrevendo na mesma hora pode receber duas respostas cruzadas; se o Léo disser "te mandei as fotos", nenhuma foto sai e a guarda da foto não pega (ela só corta quando a lista de fotos está vazia). NÃO CONFIRMADO em teste. |
| A3 | **Hipótese para o relógio que reiniciou 2 vezes** (`docs/maratona7.md`, saída 0): o laço só renova a trava do Redis (90 s) no começo de cada volta; `rodar_ciclo` (avisos, gasto, chamados parados e **vendedor sumido, que chama o Gemini**) não renova no meio. Se uma volta passar de 90 s, ou o PC suspender, a trava vence, `renovar()` falha, o laço faz `break` e o processo **sai com código 0**; o Docker religa. | `app/jobs/runner.py` `main` (ramo "Perdi a trava... Parando" → `return 0`); `app/jobs/alertas.py` `rodar_ciclo` (sem `vivo`) | Dois sintomas esperados batem com o visto (saída 0, sem erro). **NÃO CONFIRMADO**: o log da hora não foi lido (fora do Docker/logs por regra deste pedido). Também: sair com 0 esconde o motivo; o vigia só vê se o sinal ficar vermelho por 2 min. |
| A4 | **Mensagem pode se perder se o webhook reiniciar** nos 8 s de espera (juntar mensagens) ou durante o turno: o trabalho roda em `BackgroundTasks` dentro do processo, sem fila durável. Fica só a linha em `logs/recebidas.jsonl` e a lista "sem resposta" no Resumo (ninguém responde sozinho). | `app/api/webhook.py` `receber_mensagem`; `app/recebidas.py` | A Meta recebeu "200", então não reenvia. |
| A5 | **Backup só à mão** (script), só do PostgreSQL, só para pasta local; o destino R2 ainda responde "não existe". Fotos do depósito local (`leo_fotos`) e o Chroma não entram. | `scripts/backup.py`, `app/backup.py` | Sem cópia automática diária fora do servidor. |
| A6 | No painel do operador, a foto do estoque **só entra por link** (caixa de texto com links); o envio de arquivo existe só no painel do cliente. | `paginas/operador/config_estoque.py` (`st.text_area("Fotos (links separados por vírgula)")`) | O operador, implantando, depende do lojista ou de links. |
| A7 | No WhatsApp, foto do estoque **só sai com o depósito na nuvem** (endereço https público). Com o depósito local (o de hoje no PC), toda foto falha de forma honesta e abre chamado. | `app/api/webhook.py` `_enviar_resultado` (`fotos.endereco_publico`) | Bloqueia fotos no WhatsApp até o R2 existir. |
| A8 | A lista de guardas descrita no topo de `pos_processamento.py` está desatualizada (21 itens; a lista real `PASSOS` tem 25: faltam `condicao_do_recado`, `endereco_da_loja`, `nome_uma_vez` na descrição). | `app/core/pos_processamento.py` | Só documentação; a ordem real está em `docs/mapa_do_sistema.md`, seção 2. |

---

## 3. Tudo o que não está no padrão de mercado, por área

### 3.1 Painel do operador

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| O1 | Tecnologia | Streamlit (`operador.py`), cada clique recarrega a página inteira, estado na sessão do navegador | Painel administrativo em app web de verdade (React/Vue), rápido, com URLs por tela e filtros que ficam | IMPORTANTE (decidido: antes da hospedagem) | G | B2 Central das lojas |
| O2 | Acesso | **Sem login**, só em `127.0.0.1:8502`, quem usa vem de `OPERADOR_NOME` do `.env`; no servidor, túnel SSH (`docker/Caddyfile`, `paginas/operador_sessao.py`) | Login com SSO ou senha + 2 fatores, papéis (suporte, financeiro, admin), registro de acesso, "entrar como a loja" com motivo e prazo | BLOQUEIA (no servidor, um túnel por pessoa e nenhum registro de quem entrou) | M | B2 |
| O3 | Instagram | Os 12 campos do Instagram ficam em Configuração > "Outros ajustes", misturados com o prazo de guarda (`app/config_tela.py` `GRUPOS_FORA_DA_CONFIGURACAO` = "A decidir"); comentário, legenda e "mesmo cliente" não têm tela | Canal com seção própria: conectar a conta (login do Facebook), status da conexão, regras de comentário, posts, mensagens prontas, métricas do canal | IMPORTANTE (decidido: antes da hospedagem) | M | B2 |
| O4 | Campos que não fazem nada | 4 campos gravados sem uso (achado A1) | Campo na tela = efeito no sistema; o que não existe não aparece | BLOQUEIA (o de retenção engana sobre LGPD) | P | B4 Operação confiável |
| O5 | Visão das lojas | "Visão geral" com saúde e tabela de lojas (`app/visao_geral.py`); sem busca, sem filtro por situação, sem "saúde do cliente" (uso, chamados parados, envios bloqueados) por loja ao longo do tempo | Lista de contas com saúde (health score), alertas por conta, linha do tempo, notas internas e tarefas de suporte | IMPORTANTE | M | B2 |
| O6 | Implantação | Checklist no Resumo com 23 passos, 1 de terminal (`app/implantacao.py`); cópia de configuração entre lojas só por script (`scripts/copiar_regua.py`) | Modelo de loja ("clonar configuração"), assistente passo a passo, importações em massa | IMPORTANTE | M | B2 |
| O7 | Ações em massa | Tudo uma loja por vez | Mudar um ajuste ou publicar um texto padrão para várias lojas, com prévia | ESPERA | M | B2 |
| O8 | Desfazer | Desfazer só da última alteração por assunto (`app/config_assunto.py`) | Histórico com "voltar para esta versão" | ESPERA | P | B2 |

### 3.2 Painel do cliente (React, `leo-painel-web`)

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| C1 | O lojista não se configura | Abas: Atender, Leads, Resultado, Acompanhamento, Estoque (`app/api_painel/eu.py` `abas`). Configuração, Conhecimento, Equipe e Canais **só pelo operador** (decisão D11 do piloto) | O dono edita horário, textos da loja, equipe, convites e políticas sozinho, com o suporte vendo o histórico | IMPORTANTE (a 1ª loja pode ir com o operador fazendo) | G | B6 Valor para o lojista |
| C2 | Atualização | A conversa se atualiza por consulta periódica (`atualizar_em_segundos`, `src/modulos/atender/Conversa.tsx`) | Tempo real (websocket) e notificação no celular | IMPORTANTE | M | B6 |
| C3 | Busca e filtros | Leads com busca e etapas (`app/api_painel/leads.py`, períodos 7/30/90 dias) | Busca global, filtros salvos, etiquetas, atribuição a vendedor | ESPERA | M | B6 |
| C4 | Respostas prontas | Vendedor digita tudo; sem modelos de resposta, sem anexar foto do estoque pelo painel | Respostas rápidas, enviar ficha/fotos do estoque num clique, nota interna na conversa | IMPORTANTE | M | B6 |

### 3.3 Estoque

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| E1 | Entrada de dados | Um carro por vez, à mão (operador: `paginas/operador/config_estoque.py`; lojista: `POST /estoque`). **Nenhuma importação de estoque** (a importação que existe, `app/importacao.py`, é da base de CLIENTES, CSV) | Importar planilha padrão, colar texto/anúncio com leitura automática **e conferência humana antes de gravar**, integração com o sistema da revenda (feed XML/API dos portais e CRMs de revenda) | **BLOQUEIA** (decidido: antes da hospedagem; uma loja real tem 30 a 150 carros) | G | B1 Estoque profissional |
| E2 | Fotos | Painel do cliente: envio de arquivo e por link, ordem, apagar (`rotas_estoque.py`); operador: só link (A6); todas passam pelo preparo único (`app/fotos.py`) | Envio em massa (arrastar 30 fotos, separar por carro), capa, marca d'água opcional, compressão no navegador | **BLOQUEIA** (decidido) | M | B1 |
| E3 | Histórico de preço | Só o preço atual na tabela `estoque`; a mudança fica no Registro como antes/depois (`app/estoque.py` `atualizar_carro` → `alterar_carro`) | Histórico de preço consultável, "baixou o preço" como gatilho de oferta para interessados | IMPORTANTE | P | B1 |
| E4 | Vendido | Só `registrar_venda` marca vendido (regra 5, `app/vendas.py`); não há "vendido fora do Léo" (venda de balcão sem conversa) nem baixa automática pelo feed | Baixa pelo feed/CRM ou "vendido" com motivo (sem conversa), mantendo o caminho único da venda com cliente | **BLOQUEIA** (sem isso o Léo oferece carro vendido no balcão) | P/M (decisão) | B1 |
| E5 | Dados do carro | Marca, modelo, ano, km, cor, câmbio, preço, situação, fotos (`CAMPOS_DO_CARRO`); sem versão, combustível, opcionais, placa final, laudo | Ficha completa (versão, motor, combustível, opcionais, portas, laudo cautelar, IPVA pago) usada nas respostas | IMPORTANTE (o Léo hoje abre chamado para laudo/IPVA) | M | B1 |

### 3.4 Conhecimento (RAG)

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| K1 | Formato | Só texto colado; sem PDF/Word (item 1) | Upload de PDF/Word/página da web, com prévia do que foi lido | IMPORTANTE | M | B8 Conhecimento 2.0 |
| K2 | Teste da base | Não há "perguntar à base" na tela; só se vê o efeito conversando | Campo "teste uma pergunta" mostrando os trechos achados | IMPORTANTE | P | B8 |
| K3 | Lacunas | Perguntas sem resposta ("Não encontrei...") não são contadas | Relatório "o que os clientes perguntaram e a base não tinha" | IMPORTANTE | P | B8 |
| K4 | Onde fica | Chroma num volume compartilhado por vários processos; sem backup; uma coleção para todas as lojas; filtro como única tranca | Vetores no mesmo banco (pgvector) com a tranca por loja, ou serviço de vetores com isolamento por cliente | IMPORTANTE (a decisão 2 já previa pgvector) | M | B8 |
| K5 | Custo | Embedding não entra no custo por loja | Custo de IA completo por cliente | ESPERA | P | B4 |

### 3.5 E-mail

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| M1 | Transacional | Provedor **falso**: grava `.eml` em `logs/emails/` (`app/email_envio.py`, `LEO_EMAIL_PROVEDOR`); só o link de senha usa e-mail | Provedor real (SES, Resend, Brevo), domínio com SPF/DKIM/DMARC, registro de entrega e rejeição | **BLOQUEIA** (decidido; "esqueci a senha" não funciona sem isso) | P/M | B3 Contas e e-mail |
| M2 | Avisos por e-mail | Nenhum (avisos só no Telegram) | Resumo diário/semanal ao dono, alerta de chamado parado por e-mail | IMPORTANTE | P | B3 |
| M3 | Marketing | Não existe (e não deve existir dentro do Léo agora) | Ferramenta pronta de e-mail marketing para a prospecção | ESPERA (CRM de prospecção = ferramenta pronta, decidido) | — | fora do produto |

### 3.6 Login e contas

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| L1 | 2 fatores | Não existe no painel do cliente nem no do operador | 2FA por aplicativo (TOTP), obrigatório para dono e para o operador | **BLOQUEIA para o operador** (O2); IMPORTANTE para o dono | M | B3 |
| L2 | Sessões | Sessão de 7 dias (`app/sessoes.py` `DURACAO`), cookie HttpOnly + CSRF, "sair"; sem lista de sessões abertas nem "sair de todos" | Lista de aparelhos conectados, encerrar sessões, aviso de novo acesso | IMPORTANTE | P | B3 |
| L3 | Convites | O operador gera um link de senha (24 h) e manda por fora (`app/links_senha.py` `gerar_link_pelo_operador`) | Convite por e-mail enviado pelo sistema, o dono convida a própria equipe | IMPORTANTE (depende de M1) | P | B3 |
| L4 | Senha | Argon2, bloqueio após 5 erros por e-mail + origem (`app/autenticacao.py`) | Igual, mais conferência de senha vazada | ESPERA | P | B3 |

### 3.7 Notificações

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| N1 | Canal | Só o bot de avisos no Telegram (`app/avisos.py`), com etiqueta anti-repetição; a equipe precisa instalar e falar com o bot | Notificação no celular pelo próprio app (push do PWA), WhatsApp para o vendedor, e-mail; a pessoa escolhe | IMPORTANTE (equipe de loja usa WhatsApp, não Telegram) | M | B6 |
| N2 | Preferências | Só "recebe avisos sim/não" por pessoa | Horário de silêncio, tipos de aviso, escala para o gestor | ESPERA | P | B6 |

### 3.8 Relatórios e métricas para o lojista

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| R1 | Resultado | Aba Resultado por semana/mês (`app/api_painel/resultado.py` → `app/painel_leitura.py` `resultado_do_periodo`) | Funil (conversa → interesse → visita → venda), tempo de resposta, origem (anúncio, Instagram), carros mais procurados, comparação com o mês anterior | IMPORTANTE (é o que prova o valor do Léo na renovação) | M | B6 |
| R2 | Exportar | Nada exporta (o `exportar.py` é do contrato da API, não de dados) | Exportar leads/conversas em planilha | IMPORTANTE | P | B6 |
| R3 | Resumo automático | Não existe | Relatório semanal no e-mail/WhatsApp do dono | IMPORTANTE | P (depois de M1) | B6 |

### 3.9 Cobrança e planos

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| F1 | Cobrança | Não existe no sistema. Há "plano" só como limites (`remarketing.limite_mensal`, teto de gasto) e item manual "Plano confirmado em contrato" | Plano, fatura, boleto/Pix recorrente (Asaas, Iugu, Stripe), suspensão por falta de pagamento, nota fiscal | IMPORTANTE (a 1ª loja pode ser cobrada por fora) | M | B7 Cobrança |
| F2 | Custo por loja | Custo de IA por turno em `uso_custos` e tela Custos e preços (sem o embedding, K5); custo de mensagem da Meta estimado | Margem por cliente visível | ESPERA | P | B7 |

### 3.10 Observabilidade

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| V1 | Logs | Arquivo `logs/leo.log` (5 x 5 MB) por peça + `print` na saída do Docker (`app/log.py`); sem busca central, sem identificador da conversa ligando as peças | Logs centralizados e pesquisáveis (Loki, Better Stack, Datadog), com id de requisição | IMPORTANTE | M | B4 |
| V2 | Erros | Erro vira `traceback.print_exc()`; o vigia conta "3 erros de IA na última hora" | Captura de erro com alerta e agrupamento (Sentry) | **BLOQUEIA** (com loja real, erro calado = cliente sem resposta) | P | B4 |
| V3 | Alertas | Vigia a cada minuto pelo Telegram (`app/vigia.py`); não vê o servidor inteiro cair | Monitor externo (UptimeRobot/Better Stack) + o vigia | **BLOQUEIA** (P, já previsto no SE1) | P | B4 |
| V4 | Relógio | Reiniciou 2 vezes com saída 0 sem causa registrada (A3); sair por trava perdida não deixa motivo | O processo grava o motivo da saída, o vigia avisa reinício, renovação no meio do ciclo | **BLOQUEIA** (o relógio manda retomadas e avisos) | P | B4 |
| V5 | Fila | Mensagem processada dentro do processo do webhook (A4) | Fila durável (Redis Streams/fila) com nova tentativa | IMPORTANTE | M | B4 |

### 3.11 Backup e recuperação

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| K-1 | Agenda | Backup cifrado bom, mas **só à mão** (`scripts/backup.py`) | Backup automático diário + cópia contínua (ponto no tempo) | **BLOQUEIA** | P | B4 |
| K-2 | Fora do servidor | Destino R2 "ainda não existe" (`app/backup.py`) | Cópia em outro provedor/região | **BLOQUEIA** | P | B4 |
| K-3 | Tudo junto | Fotos locais e Chroma fora do backup (A5) | Todo dado do cliente coberto | IMPORTANTE (fotos vão para o R2) | P | B4 |
| K-4 | Ensaio | Restauração conferida uma vez (SE2) | Teste de restauração periódico com tempo medido | IMPORTANTE | P | B4 |

### 3.12 LGPD

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| G1 | Retenção | Campo existe e **não faz nada** (A1); conversas e mensagens ficam para sempre (só a sombra apaga em 30 dias, `app/sombra.py`) | Prazo de guarda aplicado por um trabalho automático | **BLOQUEIA** (prazo é obrigação; o número sai do advogado) | P | B5 LGPD |
| G2 | Direitos do titular | Só a exclusão a pedido da Meta (`app/api/dados.py`, `/dados/excluir`); sem "exportar meus dados" nem exclusão pedida pelo lojista para um cliente | Exportar e apagar os dados de uma pessoa pelo painel, com registro | IMPORTANTE | M | B5 |
| G3 | Documentos | Contrato e política com advogado (pendente, decisão 5) | Termos, política de privacidade, contrato de operador de dados (DPA) assinados | **BLOQUEIA** (fora do código) | — | negócio |
| G4 | Registro de acesso | Registro de ações (`registro_acoes`) bom; acesso do operador não registrado (sem login) | Quem viu dados de quem | IMPORTANTE (resolve com O2) | P | B2 |

### 3.13 Documentação para o cliente

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| D1 | Ajuda | Não há central de ajuda, manual do vendedor nem "como funciona o Léo" para o lojista; a regra "responda pelo painel, não pelo WhatsApp pessoal" existe só no `docs/raio_x_implantacao.md` | Central de ajuda curta, vídeo de 2 min, guia de primeiro dia para a equipe | **BLOQUEIA** (sem isso a equipe responde pelo celular e o Léo atropela) | P | B5 |
| D2 | Novidades | Nada | Página de novidades e aviso de manutenção | ESPERA | P | B5 |

### 3.14 Acessibilidade e celular

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| X1 | Celular | Painel do cliente pensado para celular, com PWA (`vite-plugin-pwa`) e botões com área de toque (`min-h-toque`) | Igual, mais notificação push | IMPORTANTE (push, N1) | M | B6 |
| X2 | Acessibilidade | Há atributos de acessibilidade (≈90 `aria-`/`role` nos `.tsx`), sem teste automático | Verificação automática (axe) no CI e contraste conferido | ESPERA | P | B6 |
| X3 | Operador no celular | Streamlit não é bom no celular | Central responsiva | ESPERA (resolve com O1) | — | B2 |

### 3.15 Multissegmento

| # | Item | Como está hoje | O que o mercado faz | Gravidade | Tam. | Bloco |
|---|---|---|---|---|---|---|
| S1 | Pacote do ramo | Motor separado do ramo (SG1/SG2), catálogo do ramo, ramo de teste `_exemplo_imoveis`; ainda há palavras de carro no motor (lista LEGADO em `tests/test_catraca_ramo.py`) e o banco do estoque é de carro | Produto vertical por segmento com catálogo configurável | ESPERA (decisão 3: só com o 2º ramo real) | G | depois |

---

## 4. TOP 10 para antes da primeira loja

Ordenado por risco para a loja real (o que machuca primeiro).

| # | O que | Por quê | Tam. | Bloco |
|---|---|---|---|---|
| 1 | **Importação de estoque + fotos em massa + "vendido" fora da conversa** (E1, E2, E4) | Sem isso a loja de 80 carros não entra, e o Léo oferece carro já vendido no balcão. Decidido para antes da hospedagem. | G | B1 |
| 2 | **Backup automático diário, cifrado, fora do servidor, com fotos** (K-1, K-2, K-3) | Perder o banco de uma loja real é o pior cenário possível. | P | B4 |
| 3 | **Relógio confiável**: motivo de saída gravado, renovação da trava no meio do ciclo, aviso de reinício (V4, A3) e **trava por cliente + fotos no "vendedor sumido"** (A2) | O relógio manda retomadas, cutucadas e avisos de chamado; reiniciar calado ou responder em dobro aparece para o cliente final. | P | B4 |
| 4 | **Captura de erros e monitor externo** (V2, V3) | Hoje um erro vira texto num arquivo; ninguém fica sabendo. | P | B4 |
| 5 | **E-mail de verdade** (M1) + convites por e-mail (L3) | "Esqueci a senha" não funciona; decidido para antes da hospedagem. | P/M | B3 |
| 6 | **Acesso do operador com login e 2 fatores** (O2, L1, G4) | No servidor, o painel que vê todas as lojas não pode depender só de túnel e de um nome no `.env`. | M | B2 (pode vir antes do React, na API) |
| 7 | **Campos que não fazem nada** (A1/O4) + **retenção aplicada** (G1) | A tela não pode mentir; a guarda de dados é obrigação de LGPD. | P | B4/B5 |
| 8 | **Guia da equipe da loja** (D1) | A regra "responda pelo painel" decide se o vendedor sumido funciona ou atropela. | P | B5 |
| 9 | **Fotos no WhatsApp: depósito na nuvem (R2)** (A7) | Sem o R2, nenhuma foto do estoque sai pelo WhatsApp. (Já era parte do servidor; vira pré-requisito.) | P | B9 Hospedagem |
| 10 | **Painel do operador em React com seção do Instagram** (O1, O3) | Decidido para antes da hospedagem; é o maior item da lista. | G | B2 |

Fora do TOP 10, mas com data marcada: relatórios do lojista (R1, R3), notificação no celular (N1), conhecimento por
arquivo e teste da base (K1, K2), cobrança (F1).

---

## 5. Proposta de ordem de maratonas

Cada maratona usa a anterior. Estimativa em dias de trabalho do Claude Code (sem contar validação).

1. **Maratona Operação confiável (B4), ~4 dias.** Backup automático diário com R2 e fotos; relógio (motivo de saída,
   trava renovada no meio, aviso de reinício); trava por cliente e fotos no vendedor sumido; captura de erros
   (Sentry ou parecido) e monitor externo; os 4 campos sem uso (ligar o debounce, tirar ou ligar os outros, e a
   retenção aplicada assim que o advogado der o número). *Pequena, barata e tira os riscos mais graves.*
2. **Maratona Estoque profissional (B1), ~2 semanas.** Planilha padrão (modelo + prévia + conferência), texto colado
   lido pela IA com **conferência humana obrigatória antes de gravar**, fotos em massa (separar por carro), "vendido
   fora da conversa", ficha completa, histórico de preço; feed/CRM por último (precisa de um sistema real de uma
   loja para não desenhar no escuro).
3. **Maratona Contas e e-mail (B3), ~4 dias.** Provedor real com domínio (SPF/DKIM/DMARC), convites por e-mail,
   lista de sessões, 2 fatores (obrigatório para o operador). Pode correr junto com a 2 (outra branch).
4. **Maratona Central das lojas (B2), ~3 semanas.** Painel do operador em React sobre a mesma API (novo prefixo só do
   operador, login com 2FA), começando pelas telas de implantação (Resumo, Configuração por assunto, Canais, Equipe,
   Estoque, Conhecimento), **Instagram com seção própria**, depois Mensagens automáticas, Registro e Visão geral;
   o Streamlit sai quando a última tela passar.
5. **Maratona LGPD e guia (B5), ~3 dias.** Exportar/apagar dados de uma pessoa pelo painel, guia da equipe, central
   de ajuda curta (depende do advogado para os textos legais).
6. **Hospedagem (B9)**, como na seção 6 das decisões: servidor, teste de carga, ponta a ponta pelo Telegram, bancadas.
7. **Depois da 1ª loja:** Valor para o lojista (B6: relatórios, resumo semanal, push, respostas prontas,
   configuração pelo dono), Conhecimento 2.0 (B8), Cobrança (B7), multissegmento quando houver o 2º ramo.

---

## 6. Diagrama do painel do operador: cada tela, o que grava, onde, e quem usa depois

Conferido no código (`operador.py`, `paginas/menu.py`, `paginas/operador/*.py` e as funções de `app/` que cada tela
chama). O painel roda em modo sistema da tranca por loja (vê todas as lojas). Legenda de quem usa: **LÉO** = o turno
de atendimento (prompt, ferramentas, guardas); **RELÓGIO** = `app/jobs/runner.py`; **AVISOS** = bot de avisos do
Telegram; **CLIENTE** = painel do cliente (API `/api/v1` + `leo-painel-web`).

```
PAINEL DO OPERADOR (Streamlit, operador.py, 127.0.0.1:8502, sem login)
│
├── GERAL
│   ├── Visão geral ............ só lê (app/visao_geral.py): saúde (banco, Redis, sinal do relógio
│   │                            "saude:relogio" no Redis, erros de IA em uso_custos, canal parado) e a
│   │                            tabela de lojas. Grava: nada.
│   ├── Custos e preços ........ grava precos (+ recalcula uso_custos) e registro_acoes (sem loja)
│   │                            → LÉO (custo de cada turno, app/custos.py) · RELÓGIO (alerta de gasto 80/100%)
│   │                            · Resumo/Custos
│   └── [➕ Nova loja] ......... grava lojas (config padrão) + registro_acoes; a loja nasce "Em teste"
│                                (sem linha em estado_lojas) → todos
│
└── LOJA (a escolhida na lateral)
    ├── Resumo ................. grava checklist_implantacao (itens manuais) e estado_lojas ("Colocar no ar")
    │                            + registro_acoes. Lê logs/recebidas.jsonl (mensagens sem resposta).
    │                            → LÉO (porta da loja em teste: app/estado_loja.pode_responder)
    │                            · RELÓGIO (3ª trava do envio real: app/modo_envio.real_para)
    │                            · CLIENTE (estado da loja em /auth/eu; Resultado conta desde o "no ar")
    ├── Ver como a loja ........ abas Atender, Leads, Resultado, Acompanhamento. Só com a loja EM TESTE
    │                            (app/permissoes.exigir_pode_agir) grava: handoffs (assumir/devolver),
    │                            mensagens (resposta do vendedor, enviada pelo canal: app/envio_painel),
    │                            vendas + resultados + estoque.status='vendido' + regua_execucoes
    │                            (app/vendas.registrar_venda), bloqueios_envio; pausas_envio em qualquer estado.
    │                            → LÉO (vendedor no comando = silêncio; "já comprou" no prompt)
    │                            · RELÓGIO (elegibilidade: bloqueio, pausa, compra; pós-venda)
    │                            · AVISOS (o chamado assumido para de ser avisado) · CLIENTE (mesmas tabelas)
    ├── Configuração (um assunto por vez)
    │   ├── Identidade, Atendimento, Handoff, Financiamento, Plano e limites
    │   │                        grava lojas.config (JSON) + config_historico + versao_config
    │   │                        (app/lojas.salvar_config); Plano e limites também liga/desliga passos da
    │   │                        régua (regua_passos; cancela regua_execucoes do passo).
    │   │                        → LÉO (nome, tom, cidade, endereço, aceita troca, horário/STATUS AGORA,
    │   │                          o que fazer na espera do vendedor, módulos = ferramentas, taxa da simulação)
    │   │                        · RELÓGIO (handoff.* nos avisos, no vendedor sumido e no chamado parado;
    │   │                          remarketing.* limites e faixas) · CLIENTE (horário e módulos → abas)
    │   │                        · NÃO USADO: atendimento.debounce_s (o código usa 8 s fixos)
    │   ├── Equipe ............. grava usuarios (nome, papel, WhatsApp, Telegram, recebe avisos),
    │   │                        links_senha (só o hash) e codigos_telegram ("Descobrir o número")
    │   │                        → LÉO (número da equipe = modo equipe/recados, não vira cliente)
    │   │                        · AVISOS e RELÓGIO (quem recebe chamado, lembrete, gestor)
    │   │                        · CLIENTE (login do dono, gerente e vendedor)
    │   ├── Canais ............. grava canais, cofre_credenciais (token cifrado; "Colar o token"),
    │   │                        numeros_de_teste, codigos_telegram
    │   │                        → webhook e bots (resolver_loja: qual loja é a mensagem)
    │   │                        · serviço de bots (liga o bot da loja em até 60 s; bots_ouvindo)
    │   │                        · LÉO (porta da loja em teste) · RELÓGIO (envio pelo canal da loja)
    │   ├── Estoque ............ grava estoque + fotos no depósito (volume leo_fotos ou nuvem) + registro_acoes
    │   │                        (fotos só por link nesta tela)
    │   │                        → LÉO (consultar_estoque, detalhes_veiculo, enviar_fotos)
    │   │                        · RELÓGIO (carro de interesse/parecido nas retomadas)
    │   │                        · Instagram (carro citado na legenda) · CLIENTE (aba Estoque)
    │   ├── Conhecimento ....... grava conhecimento + registro_acoes e indexa no Chroma (volume leo_chroma,
    │   │                        com embeddings do Google) → LÉO (só pela ferramenta buscar_conhecimento)
    │   │                        · Resumo (item "recomendado" do checklist)
    │   └── Outros ajustes ..... grava lojas.config: instagram.* (12 campos) e dados.retencao_dias
    │                            → webhook do Instagram (comentários, oferecer o WhatsApp, "mesmo cliente")
    │                            · NÃO USADOS: instagram.posts_comentario e dados.retencao_dias
    ├── Mensagens automáticas .. abas Agora, No mês, Resultado e histórico (só leem); Base da loja grava a fila
    │                            de reativacao e o pós-venda da base (regua_execucoes, app/base_pos_venda.py);
    │                            Regras grava lojas.config (envio_real.*, remarketing.*, pos_venda.*, carência)
    │                            → RELÓGIO (cutucada, toques, pós-venda, reativação) · CLIENTE (Acompanhamento)
    │                            · NÃO USADO: pos_venda.revisao_km
    ├── Base de clientes ....... grava importacoes, contatos, compras_anteriores (+ registro_acoes; desfazer apaga
    │                            o lote) → RELÓGIO (reativação, pós-venda da base) · LÉO ("cliente que já
    │                            comprou" no prompt)
    ├── Recados do dono ........ grava recados (só desativar; quem cria é o dono/gerente falando com o Léo)
    │                            → LÉO (camada de recados no prompt + guarda da condição do recado)
    └── Registro ............... só lê registro_acoes, config_historico e pausas_envio
```

Correções em relação ao que os documentos diziam: o Instagram não está em "Configuração > Instagram" e sim em
"Outros ajustes"; a foto do estoque no operador é só por link (o envio de arquivo é do painel do cliente); a espera
de 8 s não sai da Configuração.
