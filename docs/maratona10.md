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
