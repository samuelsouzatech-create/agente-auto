# Maratona 10 — Painel do operador pronto para a primeira loja

- **Início:** 08/12/2026, 18:48.
- **Cadeia:** A → E2E → OB1 → OB2 → OB3 → OB4 → JORNADA → LEV → FECHAMENTO.
- **Branches:**
  - agente-auto: `opb-1`, `opb-2`… (a partir da main depois da Parte A);
  - leo-painel-web: `operador-web-b1`, `operador-web-b2`…
- **Tags:** uma por parte, criada só no fim de cada uma. Nada de merge na main depois da Parte A.
- **Decisões:** registradas no `docs/decisoes_e_roteiro.md` (Registro de mudanças, 08/12/2026, Samuel e analista).

**Energia.**
- Script de manter acordado (tela ligada): PID 1812. Ele grava um sinal de vida em `rascunhos\acordado.vida`, conferido em cada parte.
- Suspensão e hibernação na tomada: desligadas.
- Valores originais, restaurados no FECHAMENTO: suspender em 15 min e hibernar em 3 h.

**Achado de leitura.** O `docs\tema-carbono.md`, citado na parte OB3, **não existe** no computador. Procurei em todo o `C:\Users\Samuel` e conferi de novo no início da E2E. Será tratado na OB3.

**Contradições com o decisoes_e_roteiro.md:** nenhuma.

---

## Parte A — Merge da OPa na main

| Repositório | O que entrou | Conferências | Envio |
|---|---|---|---|
| leo-painel-web | main `2df91a9` (Merge OPa) | `npm ci`; `npm test` com 147 passando; `build` e `build:operador` ok | push com tag `painel-v1.9` |
| agente-auto | main `813eb13` (Merge OPa) | pytest completo: 3818 passaram, 105 de fora por marca, 0 falhas (23 min) | push com tag `agente-opa` |

Docker: `docker compose ps` mostrou as 12 peças saudáveis (api-operador, api-painel, backup, operador, porteiro, postgres, redis, relogio, simulador, telegram, vigia, webhook). A demo não foi reiniciada.

---

## Parte E2E — Bateria de ponta a ponta

- **Branches:** `opb-1` / `operador-web-b1`.
- **Tags:** `e2e1` / `e2ew1`.
- **Guia em linguagem simples:** `docs/testes_e2e.md`.

### O comando único

```
.venv-teste\Scripts\python scripts\e2e.py
```

Sobe um PostgreSQL 17 e um Redis próprios (contêineres temporários `leo-e2e-pg` na porta 5446 e `leo-e2e-redis` na 6391), compila as duas telas, roda os cenários e derruba tudo, mesmo se falhar.

Rodada completa: **14 testes passaram**, em 5 min 45 s de testes (7 min 32 s com a compilação).

### Como foi montada

- **Pasta `tests_e2e/`**, fora da suíte padrão: o `pytest.ini` ganhou `testpaths = tests`, e a coleta continua 3818. Ela só roda pelo comando. Rodada de outro jeito, ela recusa.
- **Nada do .env:** o `load_dotenv` vira nada antes de qualquer import. As variáveis são todas falsas, postas pelo `scripts/e2e.py` num ambiente limpo.
- **Rede bloqueada para fora do computador:** só 127.0.0.1 e localhost. Se o sistema tentar sair, o cenário reprova.
- **APIs reais em linhas do próprio processo** (uvicorn): operador, painel da loja e webhook (WhatsApp e Instagram).
- **Porteiros de teste:** fazem o papel do Caddy. Servem a tela compilada e mandam `/api/...` para a API de verdade.
- **Banco com o usuário do app (`leo_app`):** a tranca por loja vale como no Docker.
- **Falsos:**
  - IA por regras (`tests_e2e/llm_falso.py`);
  - leitura do texto colado;
  - índice do conhecimento, com a mesma interface do Chroma do LangChain;
  - Meta falsa (`tests/meta_falsa.py`), para WhatsApp e Instagram;
  - Telegram dos avisos, que é guardado e não enviado;
  - endereço público da foto. Só na bateria: a tomada local ganha um endereço `fotos.e2e.invalid`, e a foto continua tendo de existir no depósito da loja.
- **Relógio:** os trabalhos (cutucada, toques, vendedor sumido, avisos da experiência, avisos de chamado) rodam com a hora escolhida pelo teste, numa linha própria, como o processo do relógio.
- **Dados criados pela bateria (`tests_e2e/dados.py`):**
  - xlsx e csv com 10 carros e erros de propósito: preço "94.900", km vazio, linha repetida, preço "barato" e colunas com outro nome (Quilometragem, Valor, Transmissão, mais uma que não existe);
  - texto colado no jeito do WhatsApp;
  - 8 fotos (Pillow) com o nome do carro.
- **Capturas automáticas:** as 24 telas do operador em 1280, 1440 e tablet (768), mais a conferência de acessibilidade com o axe-core (devDependency do leo-painel-web).

### Mudança no código do Léo (só para a bateria poder rodar)

- `app/config.py`: `whatsapp_api_url()`. O endereço da API da Meta para o WhatsApp passa a ser configurável (`WHATSAPP_API_URL`), como o `INSTAGRAM_API_URL` já era. O padrão continua sendo a Meta de verdade.
- `app/api/enviar_whatsapp.py`, `receber_audio.py` e `receber_imagem.py` passam a usar esse endereço.
- Teste novo: `tests/test_m10_e2e.py`, com 5 testes.
- `requirements-dev.txt`: `playwright==1.65.3` e `openpyxl==3.1.5` (só para os testes, não para o servidor).

### Os cenários (todos terminam conferindo o banco)

| Cenário | Resultado |
|---|---|
| (a) Implantação guiada inteira pela tela | Passou. Assuntos salvos em sequência e reabertos, sem nenhum 409. Prévia da planilha com erros ("Preço inválido: barato", linha incompleta); a corrigida grava 10 carros com preço e km certos; 8 fotos no carro certo; taxa vazia e depois 1,99; "Colocar no ar". |
| (a2) De novo com texto colado | Passou. O Civic sem km aparece como "Incompleto"; gravam 4 carros, com preço e km tirados do texto. |
| (b) O Léo usa o importado | Passou. "R$ 94.900,00" e "78.000 km" do banco; a foto importada sai pelo canal; a simulação usa "R$ 94.900" e "1,99% ao mês". |
| (c) Chamado e desconto | Passou. Chamado aberto, sem palavra de prazo; aviso à equipe na volta do relógio; o vendedor responde pelo painel da loja; a mensagem sai pela Meta falsa; o chamado fica `humano_assumiu` com "Bruno Vendedor". Vendedor sumido: 5 min nada, 11 min lembrete, 21 min gestor, 31 min o Léo responde o básico (sem dizer que o vendedor sumiu). |
| (d) Régua | Passou. A cutucada não sai aos 4 min, sai aos 6, uma por silêncio. O 1º toque não sai 2 min antes das 2 h e sai 2 min depois. O toque que cairia às 20h38 não sai, não sai às 08h55 e sai às 09h05. |
| (e) Experiência | Passou. Avisos de 3 dias, 1 dia, último dia e vencida, cada um uma vez. O 2º toque não é nem tentado na experiência; depois de converter, o mesmo toque sai (por modelo aprovado). Prorrogar e converter pela tela (loja A), começar e encerrar pela tela (loja B); cada escolha vai para o Registro; encerrar pausa os envios. O relatório da tela é igual ao do banco: 2 conversas, 0 fora do horário, 1 chamado atendido. |
| (f) Venda e isolamento | Passou. "Vendido na loja": o carro fica indisponível com motivo e quem, não entra em vendas e o Léo deixa de oferecer. A venda registrada pelo vendedor (Compass, financiado 48x) dá baixa no carro. Isolamento: o vendedor da loja A recebe 404 no cliente da loja B (API) e não o vê na tela; o dono da loja B recebe 404 ao ler o Corolla da loja A, a alteração é recusada e o preço continua igual; a tela de estoque dele mostra só os 4 carros dele. |
| (g) Instagram | Passou. O operador liga o canal e cola o token pela tela. Comentário → mensagem privada citando o Corolla (sem "R$") → resposta no direct (o Léo recebe o carro do post) → o cliente passa o telefone, que é gravado, e recebe o link da loja → escreve no WhatsApp → o painel da loja mostra um cliente só, com "Instagram" e "WhatsApp", e o histórico junto. |
| (h) Segurança | Passou. O lojista não entra no painel do operador, nem pela tela de login nem com o cookie dele (401). Sessão vencida volta ao login (operador e lojista). Escrita sem CSRF ou com CSRF errado recebe 403 (operador e lojista), e nada muda. |
| Capturas e axe | Passou, com um defeito conhecido anotado (ver abaixo). Saída em `logs\e2e\capturas\` e `logs\e2e\acessibilidade.json`. |

### Rodada contra o código ATUAL (antes de mudar qualquer coisa): o que apareceu

A bateria foi escrita e rodada contra o código da main (Parte A). Os tropeços foram quase todos do próprio teste (nome de botão, regra que eu não conhecia) e foram corrigidos no teste. Os achados do produto:

1. **Contraste (acessibilidade, painel do operador).**
   - O título das seções do menu lateral ("GERAL", "LOJA…", "OUTROS") estava em `texto-3`, cerca de 2,5:1 de contraste (o mínimo é 4,5:1) e aparecia em todas as telas. **Corrigido** em `operador/src/componentes/Moldura.tsx` (`texto-2`, cerca de 4,8:1). Só no operador.
   - Sobra o contraste das etiquetas de situação (ok sobre verde-claro, neutro sobre cinza-claro, "a confirmar") em 22 telas. **Fica para a OB3**, que refaz a paleta do operador. A conferência do axe reprova qualquer outro problema grave e anota este (`CONTRASTE_PENDENTE` em `tests_e2e/test_z_capturas.py`). A OB3 deixa a conferência estrita.
2. **Texto "1 segundos"** no relatório da experiência (tempo médio de resposta). Deveria ser "1 segundo". Defeito pequeno de texto, anotado para a OB4.
3. **Para o analista (regra):** a tela da Experiência não oferece "Começar" de novo para uma loja que já teve experiência (convertida ou encerrada), mas o servidor deixa. Não decidi. Pergunta: uma loja convertida ou encerrada pode começar outra experiência?
4. **Para o analista:** a Visão geral do operador mostra um comando de terminal ("Para ligar: python -m app.jobs.runner") quando o relógio está parado. O CLAUDE.md diz "nada de comando de terminal nas telas". O painel é do operador, talvez de propósito. Pergunta: vale a regra também no painel do operador?
5. **Não é defeito, foi confirmado:** com a tomada local, a foto pelo WhatsApp falha de forma honesta. O texto não diz que enviou, entra "Vou pedir para a equipe te mandar as fotos" e abre o chamado.

### GitHub Actions

Trabalho novo "bateria de ponta a ponta" em `.github/workflows/testes.yml`, com PostgreSQL e Redis como serviços e `scripts/e2e.py --sem-docker`.

O `leo-painel-web` é privado, então o trabalho precisa do segredo `LEO_PAINEL_WEB_TOKEN`, um token só de leitura que **só o Samuel pode criar** (passo a passo no `docs/testes_e2e.md`). Sem ele, o trabalho avisa e pula. **Não rodado no GitHub ainda** (falta o segredo).

### Suítes da parte E2E

| Suíte | Resultado |
|---|---|
| pytest completo | **3823 passaram** (3818 + 5 novos), 105 de fora por marca, 0 falhas (35 min) |
| npm test (leo-painel-web) | **147 passaram** (15 arquivos) |
| `npm run build` e `npm run build:operador` | ok |
| bateria e2e (`scripts/e2e.py`, com compilação) | **14 passaram** (5 min 50 s de testes) |

Commits e tags: ver o relatório final (agente-auto `opb-1` / tag `e2e1`; leo-painel-web `operador-web-b1` / tag `e2ew1`).

## Parte OB1 — Configurações em 3 níveis

Branches: `opb-2` (agente-auto) e `operador-web-b2` (leo-painel-web), saídas das branches da parte E2E. Tags: `ob1` e `obw1`.

### A lista única
`app/config_tela.py`, dicionário `NIVEL_DO_CAMPO`: cada campo tem um nível, `essencial`, `quando_pede` ou `avancado`.
Mudar um campo de nível = trocar uma palavra ali. O teste `tests/test_ob1_niveis.py::test_todo_campo_tem_nivel_e_so_os_campos_que_existem`
falha se um campo ficar sem nível (ou se um campo sumir do código). Nenhum campo saiu do código; o ajuste por loja continua igual.

- **Essencial** (a implantação guiada mostra só estes): nome do agente, cidade, endereço, fuso, horário e dias da equipe
  (e o horário por dia), taxa, entrada mínima, prazo máximo, os 6 módulos, limite mensal, envio real (retomadas,
  pós-venda, reativação) e dias da experiência. Equipe, Canais, Estoque e Conhecimento já são passos próprios da implantação.
- **Quando a loja pede** (sem "a confirmar"; toda mudança já vai ao Registro pelo histórico da configuração, com Desfazer):
  tom de voz, horário e dias de envio, carência, revisão do pós-venda, palavras do Instagram. Recados do dono e
  prorrogar/converter experiência são telas próprias (Recados, Experiência) e já gravam no Registro.
- **Avançado** (fechado na tela, aviso "Decisão de produto; mude só com motivo."): cutucada, 1º toque, toques 48/48/120 h,
  faixa 09–20, máximo por dia, máximo em 30 dias, juntar mensagens, vendedor sumido 10/20/30, fechar chamado parado 48 h,
  reabordar troca 12 meses, modo sombra. Valor diferente do padrão: etiqueta "Personalizado" e o botão
  "Voltar ao padrão do produto" (põe o padrão no campo; vale ao salvar, como toda mudança: Registro e Desfazer).

**Para o analista: campos que o pedido não citou e onde eu os pus** (mudar = trocar a palavra):
| Campo | Nível que dei | Por quê |
|---|---|---|
| cidade, fuso | essencial | vão junto com endereço e horário |
| aceita troca, aguardando vendedor, reaviso do chamado (min), aviso ao gestor (min) | quando a loja pede | escolha da loja, sem risco de produto |
| máximo de toques (retomadas) | quando a loja pede | a loja pode querer menos toques; o teto em 30 dias continua avançado |
| limite diário da reativação | avançado | par do "máximo por dia" |
| troca financiada (meses restantes) | avançado | par do "reabordar troca 12 meses" |
| Instagram: responder comentários, posts, resposta pública, textos, prazo dos comentários, oferecer WhatsApp, WhatsApp da loja | quando a loja pede | texto e escolhas da loja |
| Instagram: limite de respostas privadas por hora, prazo do "mesmo cliente" | avançado | limite da Meta / regra do produto |
| teto diário de IA, retenção de dados | quando a loja pede | combinado com a loja |
| experiência: cutucada, 1º toque, demais toques, reativação, pós-venda (liga/desliga) | quando a loja pede | o que a experiência ativa |

### "a confirmar" e o "Colocar no ar"
- A marca "a confirmar" só existe em horário (horário, dias e horário por dia), endereço e taxa (`CHAVES_COM_SELO`).
  A taxa nunca informada não tem marca (não há o que confirmar; sem taxa o Léo não simula).
- O horário continua nascendo 09:00–18:00 de segunda a sábado (padrão do produto) e "a confirmar".
- Checklist (`app/implantacao.py`): **Identidade** = cidade + endereço confirmado (antes: nome do agente e tom confirmados);
  **Horário** = horário e dias confirmados (o fuso saiu: nasce confirmado com a loja e não tem mais marca);
  **Taxa**: continua "Recomendado" quando a loja não informou taxa; informada e ainda "a confirmar" vira "Obrigatório" e trava.
  Salvar um campo já o confirma (regra antiga, não mudou).
- O Streamlit do operador (D3) usa a mesma regra para a marca.

### API do operador (contrato 0.7.0, só cresceu)
`?nivel=essencial|quando_pede|avancado` no GET, PUT e desfazer de `/lojas/{id}/configuracao/{slug}` (a versão continua a do
assunto inteiro: salvar pela implantação e depois pela Configuração não dá o aviso de conflito). Campos novos opcionais:
`nivel`, `personalizado`, `valor_padrao` e `aviso_avancado`. Dados de exemplo regenerados e conferidos
(`conferir_mocks_operador.py`: tudo certo); os de outras telas mudaram só nos horários.

### Tela do operador
`AssuntoForm`: blocos "Essencial", "Quando a loja pede" e "Avançado" (fechado, com o aviso); etiqueta "Personalizado";
botão "Voltar ao padrão do produto". Na implantação (passos "Dados e horário" e "Plano"), `nivel="essencial"`.
A marca passou de "padrão, a confirmar" para "a confirmar".

### Testes antigos ajustados
- `tests/test_s2_implantacao.py::_preparar`: confirmava nome e tom; agora confirma endereço (regra nova da Identidade).
- `tests/test_op2/op4/op5/opa` falhavam pelo contrato (campos novos não declarados): resolvido declarando-os no contrato 0.7.0, sem mudar os testes.
- `operador/src/testes/opa-conserto.test.tsx`: o servidor falso aceita `?nivel=essencial` no caminho.
- Nenhum teste antigo exigia campo fora do essencial na tela da implantação; a bateria e2e (cenário a) só preenche essenciais.

### Defeito à parte (não é da OB1)
- `tests/test_es2_fotos_vendido_ficha.py` (2 testes, `KeyError: 'app.core.turno'`) falha quando o arquivo roda sozinho
  ou num subconjunto (depende da ordem em que os módulos são importados); falha igual sem as mudanças da OB1 (conferido com
  `git stash`) e passa na suíte completa (passou na parte E2E). Defeito de teste, anotado; não mexi (fora do escopo).

### Defeito da bateria e2e achado na OB1 (consertado)
- **Tela:** nenhuma (relógio da bateria). **Passo:** rodar `scripts/e2e.py` entre 23:00 e 00:00.
  **Efeito:** cenário e falhava (aviso de "3 dias" um dia antes: o teste somava 1 hora ao "agora" e virava o dia);
  cenário c falhava nos ciclos de +20/+30 min (passavam da meia-noite, e o produto recomeça a contagem na abertura do
  dia seguinte, regra H13 aceita). Repetiu igual em 3 rodadas (não era oscilação). O código do Léo está certo.
- **Conserto:** cenário e usa meio-dia de hoje no fuso da loja; cenário c, se faltar menos de 35 min para a meia-noite,
  espera o dia virar (avisa na saída). Na parte E2E, rodada de dia, os dois tinham passado.

### Suítes da parte OB1
| Suíte | Resultado |
|---|---|
| pytest (agente-auto) | 3862 passaram, 0 falhas (22 min) |
| npm test (leo-painel-web) | 150 passaram (16 arquivos) |
| npm run build / build:operador | ok / ok |
| scripts/e2e.py | 14 passaram (17 min; rodada entre 23:45 e 00:03, o cenário c esperou a meia-noite) |

## Parte OB2 — Situação da loja numa linha só

Branches: `opb-3` (agente-auto) e `operador-web-b3` (leo-painel-web). Tags: `ob2` e `obw2`.

Na tela: **Em teste → Experiência (dia X de 14) → Cliente**; ou **Pausada** / **Encerrada** (fora da linha, só o nome e
uma frase curta). A regra interna não mudou: `app/linha_da_loja.py` só LÊ os estados que já existem. A lista de lojas,
o Resumo (ficha) da loja e a Visão geral recebem da API o mesmo campo `linha` (teste:
`test_lista_ficha_resumo_e_visao_geral_mandam_a_mesma_linha`). O cabeçalho e a busca de loja mostram o passo atual.

### Tabela do mapeamento (vale o primeiro que bater)
| Estado que existe hoje | Onde | Na linha |
|---|---|---|
| loja desligada (`lojas.ativo` falso) | tabela lojas | Encerrada ("Loja desligada.") |
| experiência encerrada | `experiencias.situacao = encerrada` | Encerrada ("Experiência encerrada sem virar cliente.") |
| em teste | `estado_lojas.estado = em_teste` (ou sem linha) | Em teste (passo 1) |
| envios pausados, loja no ar | `pausas_envio` (app/pausa.py) | Pausada ("Envios automáticos pausados. O assistente continua respondendo.") |
| no ar + experiência em andamento | `experiencias.situacao = em_andamento` | Experiência (dia X de N) (passo 2) |
| no ar + experiência vencida (sem escolha) | em andamento, passou do último dia | Experiência (venceu; escolher) (passo 2) |
| no ar + experiência convertida | `experiencias.situacao = convertida` | Cliente (passo 3) |
| no ar, nunca teve experiência | sem linha em experiencias | Cliente (passo 3) |

**Para o analista (escolhas minhas, fáceis de trocar em `app/linha_da_loja.py`):**
1. Não existe "pausar a loja". O único "pausar" do sistema é **pausar os envios automáticos** (o assistente continua
   respondendo). Usei isso para "Pausada". Se "Pausada" deve ser outra coisa (ex.: atendimento desligado), é regra nova.
2. Não existe tela nem função para desligar uma loja (`ativo` só muda direto no banco); se acontecer, aparece como Encerrada.
3. Experiência encerrada aparece como Encerrada já no dia em que o operador encerra, mesmo que o atendimento só desligue
   na data escolhida (`encerrar_em`); a frase do Resumo da experiência continua dizendo quando desliga.
4. Ordem: Encerrada vence Pausada; Em teste vence Pausada (em teste nada sai mesmo).

### "Colocar no ar"
A janela (nome digitado, como antes) pergunta **"Começar a experiência de 14 dias"** (o número vem de
`experiencia.dias_padrao` da loja) ou **"Já como cliente"**; sem escolha o botão fica desligado. No Registro:
`colocar_no_ar` leva `"como"` (o texto vira "Saiu de Em teste e passou a No ar, começando a experiência" / ", já como
cliente"); com experiência, também `experiencia_iniciar`. Antes de entrar no ar o sistema confere o que faria a
experiência ser recusada (modo sombra ligado, experiência já em andamento): recusa sem deixar a loja no ar pela metade.
O Streamlit (D3) chama sem a escolha e continua igual.

### API do operador (contrato 0.8.0, só cresceu)
`LinhaDaLoja` (etapa, rotulo, texto, passos, atual, detalhe) como campo opcional `linha` em LojaCurta, LojaDaVisao,
FichaDaLoja e Resumo; `como` opcional no POST `/no-ar`; `opcoes_no_ar` na Implantação. Dados de exemplo refeitos e conferidos.

### Testes antigos ajustados
- `operador/src/testes/op5-experiencia.test.tsx`: o contador da experiência na Visão geral agora é o texto da linha
  ("Experiência (dia 13 de 21)" no lugar de "Experiência: dia 13 de 21").
- Bateria e2e, cenário a: escolhe "Já como cliente" (o cenário e começa a experiência pela tela de Experiência) e confere
  a escolha no Registro e a linha "Cliente" no Resumo.

### Defeito de teste achado na OB2 (consertado)
- **Tela:** nenhuma (suíte pytest). **Passo:** suíte completa. **Efeito:** `test_op1_api_operador::test_visao_geral_mostra_as_duas_lojas_e_obedece_ao_contrato`
  falhou só na suíte inteira (sozinho passa): a lista de lojas não trazia "Loja B Operador". Causa: o cache curto da
  Visão geral (`app/visao_geral.py`, chave = loja, versão da configuração e estado) não era limpo entre os testes; com o
  banco limpo os números das lojas se repetem e a loja nova herdava o nome da loja de um teste anterior. Defeito antigo,
  exposto pela ordem nova dos arquivos. **Conserto:** `tests/conftest.py` limpa esse cache antes de cada teste.
- Em produção o mesmo cache pode mostrar o nome antigo por alguns segundos depois de renomear uma loja (o nome não
  entra na chave). É curto e some sozinho; anotado, não mexi.

### Suítes da parte OB2
| Suíte | Resultado |
|---|---|
| pytest (agente-auto) | 3871 passaram, 0 falhas (2ª rodada, depois do conserto do cache; a 1ª teve 1 falha, explicada acima) |
| npm test (leo-painel-web) | 152 passaram (17 arquivos) |
| npm run build / build:operador | ok / ok |
| scripts/e2e.py | 14 passaram (5 min) |

## Parte OB3 — Tema carbono: INCOMPLETA (parada da maratona)

Branches: `opb-4` (agente-auto) e `operador-web-b4` (leo-painel-web), saídas das da OB2. Tags: `ob3-incompleto` e `obw3-incompleto`.

**Por que parou:** a parte manda "seguir `docs\tema-carbono.md` à risca e fazer commit dele na branch". O arquivo **não
existe**. Procurei no leo-painel-web (raiz e `docs\`), no agente-auto e em toda a pasta `C:\Users\Samuel` (nomes com
"carbono" ou "carbon"): nada além de bibliotecas Python sem relação. Sem ele não há paleta, tokens (ok/warn/exp/err),
lista de "cores antigas" nem a seção 8 de conferência. Inventar o tema seria improvisar (CLAUDE.md: "não improvise").
Pela regra da maratona ("falha sem conserto: tag com sufixo -incompleto, explicar no diário, PARE"), **parei aqui**.

**Nada da OB3 foi feito no código.** As decisões do analista que valem por cima do arquivo estão anotadas para quando ele
chegar: só o build do operador (teste de que o painel do cliente não muda); fontes Geist e Geist Mono pelo npm
(@fontsource), nunca pelo Google; plano e opinião sobre o Tailwind no diário; situação neutra (círculo vazado, cor muted)
para Pausada e Encerrada, com Cliente=ok, Em teste=warn, Experiência=exp, Com erro=err; todas as telas do operador;
teste de zero cores antigas, axe sem falha de contraste, capturas novas e `CONTRASTE_PENDENTE = False` em
`tests_e2e/test_z_capturas.py`.

**O que ficou sem fazer, na ordem do pedido:** OB3, OB4, JORNADA (Gemini real; nenhum centavo gasto nesta maratona),
LEV, FECHAMENTO (backup, `docker compose up -d --build` a partir das últimas branches, capturas) e o RELATÓRIO FINAL.
A demo e as lojas do banco de uso não foram tocadas; o Docker não foi reiniciado.

**Para retomar:** salvar `docs\tema-carbono.md` no leo-painel-web e pedir para continuar da OB3 (branches `opb-4` /
`operador-web-b4`, já criadas a partir da OB2).

## Parte OB3 — Tema carbono: RETOMADA e FEITA (09/12/2026, manhã)

O Samuel salvou `leo-painel-web/docs/tema-carbono.md` (293 linhas) e pediu para terminar. Retomei nas mesmas branches
(`opb-4`, `operador-web-b4`); as tags `ob3-incompleto` / `obw3-incompleto` ficam como registro da parada. Tags finais:
`ob3` e `obw3`. O arquivo do tema entrou no Git na branch `operador-web-b4`.

### O que achei sobre o Tailwind e as cores (decisão 3 do analista: escrever e seguir)
- Tailwind **v3.4** (`tailwind.config.ts`), com config SEPARADO para o operador (`operador/tailwind.config.ts`), usado só
  pelo `vite.operador.config.ts`. Por isso o tema pôde mudar só o operador: o config do lojista nem é lido no build dele.
- O operador já usava só tokens (bg-superficie, text-marca...); o azul-petróleo era `marca` (#0F5C6E). Cor solta só em
  7 lugares (`bg-black/30` nos fundos de janela, `text-white` em botão e círculos de etapa).
- O lojista já citava a fonte Geist antes (pelo link do Google no `index.html` dele). Não mexi (o painel do cliente não muda);
  anoto para o analista: o painel do CLIENTE depende do Google Fonts.

### O plano (seguido)
1. Cores como variáveis CSS (`operador/src/estilo.css`, seção 4.1) ligadas ao Tailwind com os nomes semânticos (seção 4.2):
   bg, surface, elevated, line, field, fg, muted, accent (fg, soft), ok, warn, err, exp (soft). Raio 5/6 px, tamanhos de
   fonte da seção 4.2.
2. Fontes **Geist e Geist Mono pelo npm** (`@fontsource/geist`, `@fontsource/geist-mono`), importadas no CSS e empacotadas
   no build (57 arquivos de fonte em `dist-operador/assets`). O `@import` do Google do arquivo NÃO foi usado (decisão 2).
3. Troca das classes antigas pelas novas em todas as telas com UM script de mapeamento (27 arquivos), depois revisão à mão.
4. Componentes da seção 6: botão principal (limão), secundário (borda field), destrutivo (contorno vermelho); campo/select
   (fundo bg, borda field, foco limão); cartão sem sombra; menu (item ativo accent-soft/limão); tabela (cabeçalho muted,
   números mono à direita, rolagem horizontal); barra de progresso fina; passo a passo (feito = círculo ok com visto,
   atual = limão com faixa à esquerda, pendente = contorno field); selos Obrigatório/Opcional; gráfico de barras accent-soft.
5. **Situação = forma + cor + nome** (seção 6): ok = círculo, warn = triângulo, err = quadrado, exp = losango; **neutro =
   círculo vazado, cor muted** (decisão 4): Pausada, Encerrada, "Sem dados", "Sem como saber", loja desativada.
   Mapeamento: Cliente / No ar / Certo = ok; Em teste / Atenção = warn; Experiência = exp; Com erro / Problema = err.
6. Números (contagens, horários) em Geist Mono (classe `numero`).
7. Seção 8: em tela estreita o menu lateral agora EMPILHA acima do conteúdo (antes era uma gaveta com botão "Menu").
8. Ajuste meu: na linha da situação (OB2) os passos anteriores ficavam riscados; numa loja que foi direto a Cliente isso
   parecia dizer que a experiência aconteceu. Agora ficam só apagados (muted).

### Conferência (seção 8) em teste automático
- `operador/src/testes/ob3-carbono.test.ts`: zero cores antigas no código do operador (tokens velhos, classes soltas do
  Tailwind como bg-white/text-gray-*/teal, azul-petróleo, preto e branco puros); as cores do CSS são as da seção 3; fontes
  do npm e nenhum link do Google; campos e botão secundário com borda `field`; selo com forma; neutro vazado.
- Painel do cliente: teste de que o tema e as fontes não entram no build do lojista; e `git diff obw2 -- src
  tailwind.config.ts index.html` vazio.
- Bateria e2e: `CONTRASTE_PENDENTE = False` em `tests_e2e/test_z_capturas.py`. As 24 telas passaram no axe-core
  **sem nenhuma violação** (nem as leves). Capturas novas: `docs/capturas_maratona10/ob3/` (24 telas em 1280 e 3 em tablet).
- Foco pelo teclado: contorno limão (`:focus-visible`) em tudo.

### Fica para o analista
- Ícones de traço (lucide-react) da seção 6 não foram instalados: as faixas de aviso usam só cor + texto (e os selos têm
  forma). Instalar um pacote novo só para o triângulo do aviso pareceu fora do necessário; fácil de pôr depois.
- O painel do cliente carrega fontes do Google (antigo, fora do escopo "o cliente não muda").

### Suítes da parte OB3
| Suíte | Resultado |
|---|---|
| pytest (agente-auto) | 3871 passaram, 0 falhas (24 min) |
| npm test (leo-painel-web) | 156 passaram (18 arquivos) |
| npm run build / build:operador | ok / ok |
| scripts/e2e.py | 14 passaram (6 min), com contraste estrito: axe sem nenhuma violação nas 24 telas |

## Parte OB4 — Pendências e acabamento (branches opb-5 / operador-web-b5)

### O que foi feito
1. **"Voltou" em 48 h.** `JANELA_DA_VOLTA` em `app/experiencia_relatorio.py` passou de 7 dias para 48 horas. Os textos de ajuda do relatório agora dizem "em até 48 horas". Teste: uma resposta 47 h depois conta, uma 49 h depois não conta.
2. **Trocar o nome da loja vai ao Registro.** `lojas_admin.renomear_loja` grava `renomear_loja` com o nome antigo e o novo, na mesma transação; sem quem fez, nada muda. A ação entrou em `ACOES_RELEVANTES` com cenário em `test_p6b_acoes`. Na tela aparece como "Trocou o nome da loja", com detalhe "Nome antigo → Nome novo".
3. **Ajuda do Conhecimento.** O texto curto da tela foi reescrito: diz o que pôr e o que **não** pôr. A versão antiga citava "horário", o que contradiz o CLAUDE.md: horário e endereço vêm da Configuração, carros e preços do Estoque.
4. **"Veio do Léo" na venda.**
   - **O que já existia:** nada. A tabela `vendas` não guardava a origem, e o relatório dizia isso em "não medido".
   - **Banco:** migração **34** (`034_venda_veio_do_leo.sql`) acrescenta a coluna `vendas.veio_do_leo`, que pode ficar vazia (vendas antigas = "sem essa informação"). Tem teste de subida a partir da 33, sem perder dado.
   - **Regra (`app/vendas.py`):** a sugestão vem de `sugestao_veio_do_leo`: marcado quando o assistente respondeu aquele cliente. `registrar_venda` (o único caminho da venda) grava o que a loja marcou; sem resposta (Streamlit, telas antigas), vale a sugestão.
   - **Painel do cliente (só este acréscimo):** caixinha "Veio do Léo" em Registrar venda, já marcada quando o assistente atendeu; a loja pode desmarcar.
   - **Contrato do cliente 1.6.0:** campos opcionais `VendaEntrada.veio_do_leo`, `VendaRegistrada.veio_do_leo` e `CarrosParaVenda.veio_do_leo_sugerido`. Dados de exemplo atualizados; `conferir_mocks.py` ok.
   - **Operador:** o Registro mostra "veio do Léo" ou "não veio do Léo" no detalhe da venda.
   - **Relatório da experiência:** linha nova "Vendas que vieram do Léo: X de Y venda(s) registrada(s)", com aviso quando há vendas sem a informação. O item de "não medido" passou a ser "Vendas que a loja fechou sem registrar no painel."
5. **"O que pedir à loja antes da implantação"** (operador, página para imprimir).
   - **Lista:** endereço e horário; equipe com telefones; taxa, entrada e prazos; planilha de estoque; fotos; troca; garantia; documentos; test-drive.
   - **Código:** a lista está em `app/pedido_a_loja.py`. As colunas do modelo são as mesmas que a importação aceita (do ramo da loja), marcadas como obrigatórias ou opcionais.
   - **Planilha:** o link baixa o modelo .xlsx que já existia em `estoque/importacao/modelo?formato=xlsx` (mesmas colunas, com exemplos).
   - **Rota e contrato:** rota nova `GET /lojas/{id}/implantacao/o-que-pedir`; contrato do operador 0.9.0; dados de exemplo gerados de novo.
   - **Tela:** a Implantação ganhou o link "O que pedir à loja (para imprimir)". Na impressão somem o menu, o topo e os botões, e o papel sai branco com letra preta (cores do sistema, sem cor fixa).
   - **Ainda não feito:** imprimir de verdade em papel. A tela foi conferida na captura e pelo axe.
6. **"1 segundos" → "1 segundo"** (e "1 minuto"), pelo `_plural` do relatório.

### Revisão como usuário (item 6)
Percorri as 26 telas da bateria (1280, 1440 e tablet; a página nova entrou nas capturas) olhando como um operador novo.

**Consertado (texto ou visual):**

| Tela | O que confundia | Conserto |
|---|---|---|
| Registro e Resumo ("Últimas mudanças") | Ações com o nome cru: `token_guardado_no_cofre`, `vendido_na_loja`, `alterar_ficha`, `apagar_carro`, `importar_estoque`, `numero_telegram_descoberto`, `reativar_contato` | Nomes em português. Teste novo impede ação gravada sem nome. |
| Registro | Detalhe da experiência em "chave: valor" ("dias: 14, inicio: 2026-12-09, situacao: em_andamento"; "dias: 19, mais: 5") | "14 dias, a partir de 09/12/2026"; "Mais 5 dia(s); agora são 19 dias" |
| Registro | Carro vendido na loja: "carro: ..., motivo: ..., status: indisponivel" | "Renault Kwid 2022 · Motivo: ..." |
| Mensagens automáticas | "Máximo de toques por **lead**" (termo técnico) | "por cliente" |
| Visão geral (Precisa de atenção) | "avisos de **handoff**" | "avisos de chamado" |
| Configuração > Passar ao vendedor | "avisar o **gestor**" na tela que fala "gerente" | "avisar o gerente" |
| Experiência | Loja já convertida em cliente ainda mostrava a barra dos dias (parecia "dia 1") | Barra só enquanto a experiência corre |
| Estoque (Desfazer) | "Fiat Argo 2020: volta Fotos alteradas" | "Fiat Argo 2020 (Fotos alteradas). Desfazer devolve como estava" |
| Canais e Resumo | "encontrada no servidor Última mensagem..." (frase sem sujeito e sem ponto) | "Chave encontrada no servidor." |
| Instagram | "Chave: Chave encontrada..." | Rótulo "Conferência da chave" |
| Custos e preços | Loja **Encerrada** aparecia como "No ar" | Usa a mesma linha da situação das outras telas |
| Visão geral e Custos (tablet) | "R$ 0,00" quebrava em duas linhas na tabela | Números não quebram (`.numero`) |

**Para o analista decidir (não mexi):**
1. **Visão geral, cartões "Lojas ativas" e "No ar":** contam a loja com experiência Encerrada (3 no ar, mas a lista mostra 1 Encerrada). Regra de contagem, não é texto.
2. **"Ligue com: python -m app.jobs.runner"** na Visão geral é comando de terminal na tela (regra 7). Pergunta antiga, ainda aberta.
3. **Palavras técnicas que ficaram:** "Colar o **token**" (botão em Canais; usado pelos testes e2e), "**Webhook** no servidor", "Conta e webhook", "Respondido no **direct**", "**Remarketing**" (Plano e limites), "IA: **tokens** de entrada" (Custos), "Redis (memória rápida)". Trocar mexe em nomes que aparecem em vários lugares e testes; proponho um glossário único antes.
4. **Caixinha de confirmação com três textos diferentes:** "Valores confirmados com a loja ou no contrato", "Confirmado no contrato" e "O cliente confirmou estes valores". Um texto só?
5. **"Atualizar a consulta do assistente"** (Conhecimento): não diz quando usar.
6. **Custos, coluna "Dias incompletos":** não explica o que é.
7. **Escolher arquivo (Clientes, Estoque):** o botão do navegador aparece em inglês ("Choose File") no navegador da bateria. Em navegador em português sai em português. Trocar por botão próprio?
8. **"Mudou aqui, vale na próxima rodada do relógio"** (Mensagens): "relógio" é nome interno.
9. **Resumo, "Últimas mudanças":** mostra mudanças da "Bateria e2e" sem papel ("—"). Só acontece no ambiente de teste.

### Defeito achado na suíte (consertado)
- **Tela:** Custos e preços, tabela "Últimos 12 meses". **Passo:** a bateria passa o axe na tela. **Efeito:** com os números sem quebrar, a tabela rola de lado e o axe acusou "área rolável sem acesso pelo teclado" (grave). **Conserto:** a área da tabela comum (`tabela.tsx`) recebe foco e nome.
- Na primeira rodada do pytest, três conferências ficaram para trás com a migração 34 e o contrato 1.6.0: `openapi.json` exportado de novo; a coluna `vendas.veio_do_leo` e a migração 34 entraram nas listas de `test_pg1_banco` e `test_se3_tranca`. Esses três arquivos rodaram de novo e passaram (87).

### Suítes da parte OB4
| Suíte | Resultado |
|---|---|
| pytest (agente-auto) | 3880 passaram e 3 falharam (conferências da migração 34 e do contrato; consertadas, os 3 arquivos rodaram de novo: 87 passaram), 29 min |
| npm test (leo-painel-web) | 159 passaram (19 arquivos) |
| npm run build / build:operador | ok / ok |
| scripts/e2e.py | 1ª rodada 13 passaram e 1 falhou (axe em Custos, acima); 2ª rodada 14 passaram, axe sem violação nas 25 telas |

## Parte JORNADA — Gemini real (branch opb-6)

**Como rodou:** uma vez, 09/12/2026 às 11:43 (hora da loja), com
`scripts/e2e.py --sem-compilar --ia-real -k "test_a or test_b or test_c or test_e"`.
- **O que foi real:** só o modelo do atendimento (Gemini `gemini-3.1-flash-lite`). Meta, canais, e-mail, Telegram, índice do conhecimento e a leitura do texto colado continuaram falsos. Nenhum canal real, nenhum túnel.
- **Permissão:** a 1ª tentativa foi barrada pelo auto mode (o script lê a chave do `.env`). Rodou depois que o Samuel mandou o comando na conversa. A chave não aparece em nenhum arquivo nem na saída (conferido: `docs/jornada_maratona10/` não tem a chave).

**Custo:** 11 chamadas; 67.420 tokens de entrada e 597 de saída; **US$ 0,0178** (preços da bancada). Ficou longe da parada em US$ 0,40 e do teto de US$ 0,50.

**Texto completo:** `docs/jornada_maratona10/conversas.md` (as conversas do banco da bateria), `chamadas.jsonl` (cada chamada, com ferramentas e tokens) e `saida_da_bateria.txt`.

### Resultado por cenário
| Cenário | Resultado | O que o Léo fez |
|---|---|---|
| a (implantação pela tela) | passou | (sem IA: só telas) |
| a2 (texto colado) | passou | (leitura do texto continua falsa) |
| b (Léo usa o que foi importado) | **reprovou no teste, sem erro do Léo** | Corolla com preço e km do banco (consultou o estoque); mandou 1 foto do depósito desta loja; simulou pela ferramenta (R$ 2.436,91 em 48x, a conta confere com 1,99% sobre R$ 74.900) e avisou que é estimativa sujeita ao banco. O teste espera que a frase repita "R$ 94.900" e "1,99%"; o Gemini real não repetiu. |
| c (chamado; vendedor responde) | passou | Pedido de desconto: chamou `acionar_handoff` ANTES de dizer que a equipe vai falar; sem palavra de tempo; sem prometer desconto. Depois da fala do vendedor, disse que o Bruno segue com o cliente. |
| e (experiência) | 1ª metade passou (sem IA); **2ª metade pulada** | Pulada porque depende do cenário d (1º toque), que não estava no comando. A parte com IA (frases do relógio) não rodou. |

### Erros do Léo que a guarda não pegou
**GRAVE: nenhum** nestas 11 respostas.

Pontos para o analista olhar (não mexi no prompt):
1. **"Pronto, acabei de enviar as fotos"** com 1 foto só: plural para uma foto. A foto saiu de fato (a Meta falsa recebeu).
2. **"Posso te passar a ficha técnica completa"**: o prompt permite passar a ficha. Se o carro não tiver ficha cadastrada, é oferta de algo que a loja pode não ter. Na bateria não conferi se o Corolla importado tinha ficha.
3. **Simulação sem repetir a taxa e o preço:** a conta está certa e o aviso de estimativa está lá; o cliente só não vê a taxa usada. Regra de negócio: mostrar a taxa sempre?
4. **Teste b:** a conferência "R$ 94.900 e 1,99% na frase" vale para o modelo falso, não para o real. Proposta: com IA real, conferir o valor da parcela vindo da ferramenta, não a frase.

### 2ª rodada: cenários d e e (o Samuel autorizou na conversa)
Comando: `scripts/e2e.py --sem-compilar --ia-real -k "test_a_implantacao_guiada or test_d or test_e"`.
- **Custo:** 8 chamadas; 26.656 tokens de entrada e 333 de saída; **US$ 0,0072**.
- **Texto completo:** `docs/jornada_maratona10/conversas_d_e.md`, `chamadas_d_e.jsonl`, `saida_da_bateria_d_e.txt`.

| Cenário | Resultado | O que o Léo fez |
|---|---|---|
| a | passou | (sem IA) |
| d (relógio: cutucada, 1º toque, horário) | passou | Atendeu Onix e Polo com preço e km do banco. Frases do relógio, geradas pelo Gemini: "Quer que eu te envie as fotos do Onix ou prefere agendar uma visita...?", "Olá Mário, tudo bem? Gostaria de ver as fotos do Onix...?", "Bom dia, Telma! Ontem à noite você perguntou do Polo...". Sem preço inventado, sem promessa, sem palavra de tempo. |
| e (experiência) | **a parte com IA passou; o fim reprovou por dependência do teste** | Contador, avisos e relatório na tela; convertida, o 2º toque saiu pelo modelo aprovado. O fim (encerrar) usa a loja "Loja E2E Texto Colado", criada pelo cenário a2, que não estava no comando: `IndexError` na consulta da loja. Não é erro do Léo. A bateria normal (14) passa com o a2. |

**Erros do Léo que a guarda não pegou, nas 19 chamadas das duas rodadas:** nenhum GRAVE.

**Custo total da JORNADA: US$ 0,0250** (19 chamadas; 94.076 tokens de entrada, 930 de saída). Teto US$ 0,50; parada US$ 0,40.

### Suítes da parte JORNADA
| Suíte | Resultado |
|---|---|
| scripts/e2e.py (sem IA real, depois da ferramenta nova) | 14 passaram (7 min) |
| pytest, npm test, builds | sem mudança de código de `app/` nem do painel nesta parte; rodam completos no fim da LEV |

## Parte LEV — Roteiro até a primeira loja (branch opb-7)

- `docs/roteiro_ate_primeira_loja.md`: uma tabela por área (Painel do operador, Painel do lojista, Léo, Banco,
  Segurança, Hospedagem, Meta/canais, LGPD/documentos), com o que falta, a gravidade (GRAVE ou pode esperar), quem faz,
  se depende do servidor e a origem. No fim, a ordem recomendada e o que o analista precisa decidir. Os segredos
  aparecem só pelo nome. Conferido contra o código: o e-mail só tem os provedores `arquivo` e `nenhum`; não há CSP no
  Caddyfile; o TOTP não existe; o id de webhook fica 24 h no Redis (`app/dedup.py`); a retenção existe e está
  desligada. Também entrou o resultado da JORNADA.
- **Defeito achado (consertado):**
  - **Onde:** os arquivos `docs/jornada_maratona10/saida_da_bateria*.txt`.
  - **Passo:** `tests/test_se0_utf8.py`.
  - **Efeito:** não eram UTF-8, porque a saída do `e2e.py` mistura a página de código do Windows.
  - **Conserto:** foram regravados em UTF-8 sem mudar o texto. O conserto entra nesta branch, e a tag `jornada` não foi movida.

### Suítes da parte LEV
| Suíte | Resultado |
|---|---|
| pytest (agente-auto) | 3883 passaram, 0 falhas (30 min) |
| npm test (leo-painel-web) | 159 passaram (19 arquivos) |
| npm run build / build:operador | ok / ok |
| scripts/e2e.py | 14 passaram (6 min) |
| tests/test_se0_utf8.py | 2 passaram |

## FECHAMENTO (09/12/2026, tarde)

- **Antes:** `docker compose ps` com 12 peças "healthy", perfis **demo** e **telegram** (api-operador, api-painel,
  backup, operador, porteiro, postgres, redis, relogio, simulador, telegram, vigia, webhook). Banco **v33**: 6 lojas,
  361 mensagens, 38 carros, 156 linhas no Registro, 17 usuários, 7 vendas. A Capibaribe e a Capibaribe 2 ficaram
  intactas.
- **Backup cifrado:** `backups\leo_2026-12-09_155224.dump.cifrado` (280 KB). Conferido com `scripts/backup.py conferir`:
  restaurado num banco temporário, todas as tabelas com contagens iguais, "Tudo igual"; o banco temporário foi apagado.
- **Docker:** `docker compose --profile demo --profile telegram up -d --build` a partir de `opb-7` e `operador-web-b5`.
  O `migrar` aplicou a **34** ("Tabelas criadas/migradas (schema v34)"). Postgres e redis não foram recriados.
  **12 peças "healthy"** de primeira, sem o problema da rede da Maratona 9.
- **Depois:** banco **v34**; as contagens são **iguais** às de antes (6 lojas, 361 mensagens, 38 carros, 156 no Registro,
  17 usuários, 7 vendas).
- **Conferências no ar:**
  - `https://localhost:8503` responde 200;
  - a rota nova `.../implantacao/o-que-pedir` sem login responde 401;
  - `app.pedido_a_loja` existe dentro do contêiner `api-operador`.
- **Capturas finais:** `docs/capturas_maratona10/final/`, 75 imagens (25 telas em 1280, 1440 e tablet), 8 MB. Vêm da
  bateria final, com dados fictícios e sem senha na tela.
- **Energia:** o script de manter acordado (PID 14332) foi parado. Na tomada, a suspensão voltou a 15 min (900 s) e a
  hibernação a 3 h (10.800 s), conferidas no `powercfg /query`. O PC não suspendeu durante o trabalho: o sinal de vida
  foi conferido em cada parte.

## RELATÓRIO FINAL da Maratona 10

### Branches, commits e tags
| Parte | agente-auto | leo-painel-web |
|---|---|---|
| E2E | `opb-1` acff9b5, tag `e2e1` | (bateria no agente-auto) |
| OB1 | `opb-2` ce81657, tag `ob1` | `operador-web-b2` 0a7412f, tag `obw1` |
| OB2 | `opb-3` 7299fcc, tag `ob2` | `operador-web-b3` 3a87196, tag `obw2` |
| OB3 | `opb-4` 377ce60 (`ob3-incompleto`), dd1c5c2, tag `ob3` | `operador-web-b4` 0cdac0a (`obw3-incompleto`), b8ebca8, tag `obw3` |
| OB4 | `opb-5` 725b952, tag `ob4` | `operador-web-b5` d00d4c8, tag `obw4` |
| JORNADA | `opb-6` 9484395 e 30fa39e, tag `jornada` | — |
| LEV | `opb-7` 809420f, tag `lev1` (+ commit do fechamento, sem tag) | — |

### Totais das suítes na última parte
pytest 3883 passaram (0 falhas); npm test 159; build e build:operador ok; e2e 14 passaram; axe sem violação nas 25
telas.

### Defeitos
**Consertados nesta maratona:**
- e2e c e e perto da meia-noite (OB1);
- cache da Visão geral sujando outro teste (OB2);
- conferências da migração 34 e do contrato (OB4);
- área rolável de Custos sem teclado (OB4);
- os 12 itens da revisão como usuário (OB4);
- saída da JORNADA fora de UTF-8 (LEV).

**Para decidir:** as listas das partes OB1 a OB4 neste diário e a seção "O que o analista precisa decidir" de
`docs/roteiro_ate_primeira_loja.md`.

**Já existente, só anotado:** `test_es2_fotos_vendido_ficha` falha quando roda sozinho e passa na suíte inteira.

### Revisão como usuário e mapeamento
A lista da revisão como usuário está na parte OB4 (12 consertos e 9 pontos para o analista). A tabela de mapeamento
das cores está na parte OB3.

### Custo do Gemini
US$ 0,0250 no total, só na JORNADA: 19 chamadas, 94.076 tokens de entrada e 930 de saída. Teto US$ 0,50; parada
US$ 0,40.

### Banco e Docker
Banco na versão **34**. `docker compose ps`: 12 peças "healthy" (perfis demo e telegram).

### Documentos
- `docs/roteiro_ate_primeira_loja.md`: 14,0 KB (14.312 bytes).
- `docs/testes_e2e.md`: 6,8 KB (6.951 bytes).

### Comando único da bateria
`.venv-teste\Scripts\python scripts\e2e.py` (com IA real, só sob demanda: `--ia-real`).

### Comandos de merge (NÃO executados; só depois da validação do analista)
```
cd C:\Users\Samuel\agente-auto
git checkout main
git merge --no-ff opb-7 -m "Merge Maratona 10: painel do operador pronto para a primeira loja"
git push origin main
git tag agente-maratona10 && git push origin agente-maratona10
```
leo-painel-web: pela regra do repositório (CLAUDE.md), a `main` fica só com o primeiro commit; a branch em uso é
`operador-web-b5` (tag `obw4`).

## Merge e OB5 (09/12/2026, noite)

Pedido do Samuel e do analista: merge da Maratona 10 e o bloco OB5 (acabamento antes do teste do Samuel). Branches:
`ob5` (agente-auto, saiu da `main` depois do merge) e `operador-web-b6` (leo-painel-web, saiu da `operador-web-b5`,
ver a Parte 1). Energia: PC na tomada, script de manter acordado com a tela ligada, suspensão e hibernação desligadas na
tomada durante o trabalho; no fim, script parado e os valores de antes de volta (15 min / 3 h).

### Parte 1 — Merge

**agente-auto: FEITO.** `git fetch`, `git checkout main`, `git pull`, `git merge --no-ff origin/opb-7 -m "Merge Maratona
10: painel do operador pronto para a primeira loja"` -> commit **9a19227** (inclui o 134e2d6, conferido com
`git merge-base --is-ancestor`). pytest completo: **3883 passed, 0 falhas** (30 min; nenhum teste de horário instável
desta vez). `scripts\e2e.py`: **14 passed**. Então `git push origin main` (813eb13..9a19227), `git tag
agente-maratona10` e `git push origin agente-maratona10` (comandos separados).

**leo-painel-web: PARADA (só esta parte), como o pedido manda.** O CLAUDE.md desse repositório diz:

> - `main` só tem o primeiro commit (README, .gitignore, CLAUDE.md). Nada mais vai na `main`.

Sem merge, sem push, sem a tag `painel-v2.0`. Por isso a `operador-web-b6` saiu da `operador-web-b5` (a cadeia de
branches que o CLAUDE.md pede), e não da `main`. **Para o analista:** corrigir essa linha do CLAUDE.md do leo-painel-web
(ou confirmar a regra) e então mesclar a `operador-web-b5` e a `operador-web-b6`.

**Docker (Parte 1), só `docker compose ps`:** as 12 peças "Up (healthy)": api-operador, api-painel, backup, operador,
porteiro, postgres, redis, relogio, simulador, telegram, vigia, webhook.

### Parte 2 — OB5

**Item 0 — a resposta das 14:46:06 da JORNADA: NÃO é defeito.** No cenário c, o cliente manda a mensagem por volta das
14:45:52; o turno espera a rajada (debounce padrão de 8 s, `app/redis_debounce.py`) e grava às 14:46:00 com a conversa
em silêncio (o teste confere 12 s sem envio, de propósito). Por volta das 14:46:04 o teste roda o "vendedor sumido" em
ciclos de +5, +11, +21 e +31 minutos com o RELÓGIO SIMULADO; a resposta do ciclo de +31 min é gravada com a hora real do
computador (14:46:06). Ou seja: para o sistema se passaram 31 minutos; só a hora gravada é a do relógio de parede. A
loja da bateria atende das 00:00 às 23:59 todos os dias, então "fora do expediente" não entra. Reproduzido em
`tests/test_ob5_acabamento.py` (teste 0).

**1. Sem artigo antes do nome do agente.** Os 22 modelos de mensagem: "Aqui é o {agente}" -> "Aqui é {agente}". Teste:
nenhum modelo tem "é o {" nem "é a {".

**2. Foto no singular ou no plural pelo que de fato saiu.** `app/envio_fotos.py`: depois do envio, se nada falhou, a
frase que fala da foto ("seguem as fotos", "acabei de enviar as fotos") é ajustada ao número enviado; a ferramenta
`enviar_fotos` também diz ao Léo "UMA foto" ou "N fotos". Mudam só as frases com foto + verbo de envio.

**3. 1º toque do relógio não repete a cutucada.** O redator recebe o texto da cutucada desta conversa (a última enviada
depois da última mensagem do cliente) e o pedido de trazer outro ângulo. Guarda em código (`parecido_com_a_cutucada`): as
ofertas do texto novo (fotos, visita, test-drive, simulação, ficha) são só as da cutucada, ou alguma frase tem
semelhança acima de 0,60 -> escreve de novo 1 vez; se ainda parecido, sai o texto reserva. Rodada `-m api` (1 vez,
`tests/test_ob5_redator_api.py`, caso real da JORNADA), cutucada: "Quer que eu te envie as fotos do Onix ou prefere
agendar uma visita para conhecer o carro de perto?". Textos que sairiam:
- Rodada 1: "Oi Mário, o Onix 2021 segue disponível aqui na loja. Se tiver alguma dúvida sobre o carro ou quiser fazer um test-drive, é só me falar."
- Rodada 2: "Olá Mário, o Onix 2021 segue disponível aqui na loja. Se tiver alguma dúvida sobre o carro ou quiser fazer um test-drive, estou à disposição."
- Rodada 3: igual à rodada 2.
Nenhuma precisou ser escrita de novo. Gasto US$ 0,0007. Relatório: `logs/testes_api/ob5_redator_20261209_2123.txt`.

**4. Simulação com frase pronta e taxa sempre.** `simular_financiamento` devolve, além dos números, "Frase pronta para o
cliente": valor financiado, taxa ao mês, prazo, parcela e o aviso de estimativa. Passo novo no fim do pós-processamento
(`taxa_da_simulacao`, o 26º): se o turno simulou e a resposta não tem a taxa, a frase pronta entra (antes da pergunta
final). No cenário b da bateria a conferência agora usa a parcela que a FERRAMENTA calculou, não a frase do modelo.

**5. Ficha técnica só se o carro tem ficha.** `consultar_estoque`, `detalhes_veiculo` e `enviar_fotos` dizem ao Léo "Sem
ficha técnica cadastrada pela loja: não ofereça ficha técnica" quando a ficha está vazia (`estoque.tem_ficha`).

**6. Meta falsa no formato real.** WhatsApp: `{"messaging_product", "contacts", "messages": [{"id": "wamid..."}]}`;
Instagram continua `{"recipient_id", "message_id"}` (é o formato real do Instagram). Onde o código usa o id: no WhatsApp o
id só volta no resultado do envio (não é gravado em lugar nenhum); no Instagram vai para `mensagens.id_externo` (para
reconhecer o eco). Resposta sem id: uma linha de aviso no log, sem o rastro inteiro.

**7. Uma experiência por loja.** O servidor recusa a 2ª (loja convertida ou encerrada): "Esta loja já teve o período de
experiência (ele ...). Não dá para começar outro." A tela mostra o mesmo e não oferece "Começar hoje". Cenário e da
bateria: depois de converter, confere a recusa na tela e no servidor; o "encerrar" usa outra loja. Contrato do operador
0.9.1 (só a descrição da rota; nada renomeado).

**8. Visão geral.** "Lojas ativas" e "No ar" não contam loja com experiência encerrada. Relógio parado: "Relógio parado.
Reinicie a peça 'relogio' no servidor." Os passos (docker compose ps / logs / restart relogio) foram para
`docs/hospedagem_pendencias.md`, seção "Relógio parado".

**9. Nível Avançado:** reaviso, aviso ao gestor, teto diário de IA e retenção de dados.

**10. Glossário único da tela** (`operador/src/textos.ts`): "Colar a chave (token)", "Ligação com a Meta", "Mensagem
direta (direct)", "Mensagens automáticas", "Volume de texto da IA"; "Redis (memória rápida)" fica; caixa "Confirmado com
a loja"; "vale em até 1 minuto"; ajuda curta na coluna "Dias incompletos" dos Custos. Os textos que vêm prontos do
servidor passam pelo mesmo glossário. O servidor também mudou: "Canal ligado. Agora cole a chave (token) dele.", "Chave
(token) guardada no cofre...", "Confirmado com a loja", "Mudou aqui, vale em até 1 minuto."

**11. Conhecimento:** botão discreto "Refazer a consulta (use se o assistente não achar um documento)" embaixo da lista
(saiu o botão grande do alto).

**12. Visual:** Situação só com o selo atual (Lojas e Visão geral; o Resumo da loja continua com a linha de passos);
rótulos dos gráficos em texto-sm/xs; Desativar (pessoa, canal, número de teste) e Apagar em vermelho com confirmação;
botão próprio "Escolher arquivo" (Clientes e Estoque); lucide-react instalado e o triângulo de traço nos avisos.

**13. "O que pedir à loja":** seção Canais (número do WhatsApp + app WhatsApp Business; acesso à conta da Meta;
Instagram profissional; telefone da loja no dia, para o código); entrada mínima "em porcentagem do valor do carro".

**14. Painel do cliente com fontes locais** (@fontsource Geist e Geist Mono), sem link do Google. O teste da OB3 que
proibia @fontsource no lojista foi ajustado (continua proibindo o tema e o código do operador). As fontes vêm do próprio
servidor do painel (como antes, do Google, não ficam guardadas para uso sem internet).

**15. Preço do gemini-3.1-flash-lite: SIM, cadastrado** (lido só para leitura no banco de uso): a tabela não tem preço por
modelo; tem o preço genérico da IA, ia.entrada 0,25 e ia.saida 1,50 US$ por milhão (desde 01/10/2026), ia.audio 0,50 e
câmbio 5,3951 (29/10/2026), que batem com o flash-lite. Na bateria, preços fictícios cadastrados na subida
(entrada 0,25, saída 1,50, áudio 0,50, câmbio 5,00).

**16.** `tests/test_es2_fotos_vendido_ficha.py` passa sozinho (20 passed): ele não carregava o módulo do turno, que as
guardas procuram já carregado.

**17. Capturas** em `docs/capturas_maratona10/ob5/` (1280, 1440, tablet; 75 arquivos) e `acessibilidade.json`: axe em 25
telas, **0 violações** de qualquer nível.

Testes antigos que conferiam o comportamento anterior e foram ajustados ao novo (itens 2, 4, 7, 10, 12, 14): test_fotos_f1
(2), test_l7_fotos_rajada, test_m3_n4_ordem, test_sg1_pacote_de_ramo, test_s4a_configuracao, test_oc1 (26 passos),
test_rg3, test_etapa2_bloco5; na tela, op1, op2, op4, ob1 (a tela do Plano não tem mais "Quando a loja pede"; o teste usa
Regras), ob2, ob3; na bateria, cenários a, b, e, g. O gerador dos dados falsos do operador usa uma 3ª loja para o
"encerrar" (uma experiência por loja).

### Suíte no fim

- **pytest** (agente-auto, `ob5`): **3900 passed, 0 falhas**, 106 fora (api/carga), 24 min. (A 1ª rodada completa achou 6
  testes que conferiam o comportamento antigo; ajustados e a suíte rodada de novo inteira.)
- **npm test** (leo-painel-web, `operador-web-b6`): **168 passed** (159 + 9 novos). **build** e **build:operador**: ok.
- **scripts\e2e.py**: **14 passed** (modelo falso). Rodada final com **`--ia-real`: 14 passed**. Nela, a foto saiu no
  singular ("Aqui está a foto do Corolla.") e a simulação com a taxa ("...com a taxa de 1,99% ao mês, a parcela fica em
  torno de R$ 2.436,91. É uma estimativa..."). Texto completo: `logs/e2e/jornada/conversas.md`.
- **axe:** 25 telas, 0 violações.

### Gemini real (custo)

| Rodada | Gasto (US$) |
|---|---|
| `-m api` do redator (item 3) | 0,0007 |
| `--ia-real`, 1ª vez (13 passed; o cenário g lia o modelo falso, ver a lista do analista) | 0,0314 |
| `--ia-real`, rodada final (14 passed) | 0,0361 |
| **Total** | **0,0682** (teto 0,30; parar em 0,25) |

### Para o analista

- Linha da `main` no CLAUDE.md do leo-painel-web (Parte 1) e o merge da `operador-web-b5`/`b6`.
- Modelos aprovados na Meta teriam de ser reenviados depois do item 1 (nenhum foi enviado de verdade ainda).
- "Dias incompletos" conta usos sem preço (custo_completo = 0), não dias (item 10); a ajuda diz isso, o nome é da API.
- No WhatsApp o id da mensagem enviada não é guardado; só o Instagram guarda (item 6). Se o relatório de entrega
  precisar dele, é um pedido novo.
- A bateria com `--ia-real` nunca tinha rodado o cenário g (as rodadas da M10 usavam `-k`); ele lia o que o modelo FALSO
  recebeu. Agora, com IA real, confere que a resposta fala do Corolla.
- O freio da bateria com IA real fica em US$ 0,40: o `scripts/e2e.py` roda com ambiente LIMPO e não deixa passar
  `LEO_API_TETO_USD` nem `E2E_PARAR_USD` (as duas foram postas, 0,30 e 0,25, e o gasto.json ainda diz 0,40). O gasto
  real ficou muito abaixo (US$ 0,036 por rodada). Não mudei; decidir se a bateria deve aceitar o teto de fora.

### FECHAMENTO (10/12/2026, madrugada)

- **Antes:** 12 peças "healthy"; banco **v34**: 6 lojas, 361 mensagens, 38 carros, 156 no Registro, 17 usuários, 7 vendas
  (contado só para leitura). Capibaribe e Capibaribe 2 intactas.
- **Backup cifrado:** `backups\leo_2026-12-10_011806.dump.cifrado` (280 KB). `scripts/backup.py conferir`: restaurado num
  banco temporário, todas as tabelas iguais, "Tudo igual"; o temporário foi apagado.
- **Docker:** `docker compose --profile demo --profile telegram up -d --build` a partir de `ob5` e `operador-web-b6`.
  `migrar`: "Tabelas criadas/migradas (schema v34)" (nenhuma migração nova; a próxima livre continua 35). Postgres e
  redis não foram recriados. **12 peças "healthy".**
- **Depois:** banco **v34**, contagens **iguais** (6, 361, 38, 156, 17, 7). `https://localhost:8503` responde 200. O código
  novo está nos contêineres ("Confirmado com a loja" na api-operador, a guarda da cutucada no relógio, "Colar a chave
  (token)" na tela; nenhum link do Google).
- **Energia:** script de manter acordado parado; na tomada, suspensão 15 min e hibernação 3 h de volta.
