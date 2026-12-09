# Bateria de ponta a ponta (E2E)

Maratona 10, parte E2E (08/12/2026).

## O que é

É um robô que usa o sistema do jeito que uma pessoa usaria. Ele abre o navegador, entra no painel do operador, monta uma loja do zero, faz o cliente escrever no WhatsApp e no Instagram, faz o vendedor responder no painel da loja e, no fim, confere no banco se tudo ficou gravado certo.

Ele usa as peças de verdade: as APIs do operador e do painel da loja, o webhook do WhatsApp e do Instagram, o banco e o Redis. Tudo roda num ambiente separado, só da bateria.

## O comando (um só)

No PowerShell, na pasta `agente-auto`:

```
.venv-teste\Scripts\python scripts\e2e.py
```

Esse comando faz tudo sozinho:

1. Sobe um PostgreSQL e um Redis próprios, em contêineres temporários (portas 5446 e 6391). Os contêineres da demo não são tocados.
2. Compila as duas telas (painel da loja e painel do operador) a partir de `..\leo-painel-web`.
3. Roda os cenários.
4. Derruba o banco e o Redis da bateria, mesmo se algum cenário falhar.

Leva cerca de 8 minutos.

Opções:

| Opção | Para que serve |
|---|---|
| `--sem-compilar` | Usa as telas já compiladas na rodada anterior. É mais rápido quando só o teste mudou. |
| `-k implantacao` | Roda só os cenários com essa palavra no nome. |
| `--manter` | Não derruba o banco no fim, para olhar o que ficou gravado. |
| `--sem-docker` | Usa um banco e um Redis que já existem. É o modo do GitHub Actions. |

Para ver o navegador trabalhando, rode antes no PowerShell: `$env:E2E_VER = "1"`.

## O que fica de fora (para nunca gastar nem vazar)

- **O .env nunca é lido.** A bateria usa só valores falsos, montados pelo próprio comando.
- **A rede para fora do computador fica bloqueada.** Nada sai para a Meta, o Telegram ou o Gemini, nem por engano. Se o sistema tentar sair, o cenário reprova.
- **A IA é falsa** (`tests_e2e/llm_falso.py`). Ela decide a ferramenta pela mensagem do cliente e responde com o texto que a ferramenta devolveu. As guardas de preço e km são as de verdade.
- **A Meta é falsa** (`tests/meta_falsa.py`). Ela recebe as mensagens do WhatsApp e do Instagram e guarda tudo para o teste conferir.
- **O Telegram dos avisos é falso.** O aviso à equipe e ao operador é guardado, não enviado.
- **O relógio é do teste.** Os trabalhos do relógio (cutucada, toques, vendedor sumido, avisos da experiência) rodam com a hora que o cenário escolhe.
- **A foto pelo WhatsApp:** a Meta só aceita um endereço https público. Só nesta bateria, o endereço público da tomada local vira um endereço que não leva a lugar nenhum (`fotos.e2e.invalid`). A foto continua tendo de existir no depósito da loja.

## Os cenários

| Arquivo | O que prova |
|---|---|
| `test_00_fumaca.py` | O ambiente liga, o operador entra e as duas telas abrem. |
| `test_a_implantacao.py` (a) | Implantação guiada inteira pela tela: os assuntos salvos em sequência sem 409; a planilha com erros mostra os erros e a corrigida grava 10 carros; 8 fotos em massa, cada uma no carro certo; a taxa começa vazia e vai para 1,99; equipe, canal com token no cofre, número de teste, conhecimento, plano; "Colocar no ar". De novo com texto colado do WhatsApp. Confere preço, km, fotos, taxa e estado no banco. |
| `test_a_implantacao.py` (b) | O Léo usa o que foi importado: preço e km do banco, a foto importada e a simulação com 1,99%. |
| `test_c_chamado.py` (c) | Pedido de desconto: chamado aberto sem prometer prazo e aviso à equipe. O vendedor responde pelo painel da loja, a mensagem sai pelo canal e o chamado fica "em atendimento" com o nome dele. Vendedor sumido: lembrete aos 10 min, gestor aos 20 e o Léo responde o básico aos 30. |
| `test_d_regua.py` (d) | A cutucada sai aos 5 min e não aos 4, uma por silêncio. O 1º toque sai 2 h depois da cutucada. O toque nunca começa depois das 20 h e espera as 09 h. |
| `test_e_experiencia.py` (e) | Experiência de 14 dias: avisos de 3 dias, 1 dia, último dia e vencida (uma vez cada). O 2º toque não sai na experiência e sai depois de converter. Prorrogar, converter e encerrar pela tela vão para o Registro. O relatório da tela é igual ao banco. |
| `test_f_venda_isolamento.py` (f) | "Vendido na loja" tira o carro da oferta e não conta como venda. A venda registrada pelo vendedor dá baixa no carro. Isolamento: a loja B não vê nem altera nada da loja A, nem chutando o endereço. |
| `test_g_instagram.py` (g) | Comentário → mensagem privada citando o carro (sem preço) → conversa no direct → o cliente passa o telefone → escreve no WhatsApp → o painel mostra um cliente só, com os dois canais. |
| `test_h_seguranca.py` (h) | O lojista não entra no painel do operador. A sessão vencida volta ao login. Escrita sem o token CSRF é recusada. |
| `test_z_capturas.py` | Captura de todas as telas do operador em 1280, 1440 e tablet, e a conferência de acessibilidade (axe-core). |

Os cenários b a h usam a loja montada no cenário (a), em ordem. Rodados sozinhos com `-k`, eles pulam com o aviso "depende do cenário (a)".

## Onde ficam os resultados

Tudo fica em `logs\e2e\`, que nunca vai para o Git:

- `capturas\1280\`, `capturas\1440\` e `capturas\tablet\`: as telas do operador;
- `acessibilidade.json`: o que o axe achou em cada tela;
- `falhas\`: a captura da tela no momento em que um cenário falhou;
- `emails\`: os e-mails que o sistema "mandaria".

## GitHub Actions

O trabalho "bateria de ponta a ponta" (em `.github/workflows/testes.yml`) roda a mesma bateria a cada push.

Como o repositório `leo-painel-web` é privado, falta um passo que só o Samuel pode fazer: criar no GitHub do `agente-auto` o segredo `LEO_PAINEL_WEB_TOKEN`. Ele é um token só de leitura do `leo-painel-web`, criado em Settings > Developer settings > Fine-grained tokens, com permissão Contents: Read-only.

Sem esse segredo, o trabalho avisa e pula, sem reprovar.

## Rodada com o Gemini de verdade (Maratona 10, JORNADA)

`python scripts/e2e.py --ia-real -k "test_a or test_b or test_c or test_e"` (no ambiente `.venv-teste`).

- Só o modelo do atendimento é real. Meta, canais, e-mail, Telegram e o índice do conhecimento continuam falsos. A
  leitura do texto colado também continua falsa.
- A chave `GOOGLE_API_KEY` é lida do `.env` pelo próprio `scripts/e2e.py` e passada ao pytest. Não aparece na tela nem
  em arquivo.
- A rede para fora continua bloqueada, menos `generativelanguage.googleapis.com` (`tests_e2e/conftest.py`).
- O gasto é contado pelos tokens que o Gemini devolve, com os preços da bancada (`tests_e2e/ia_real.py`). A rodada
  **para** antes de passar de US$ 0,40 (`E2E_PARAR_USD`); o teto é US$ 0,50 (`LEO_API_TETO_USD`).
- Saída em `logs/e2e/jornada/`: `chamadas.jsonl` (cada chamada, com pedido, resposta e tokens), `conversas.md`
  (todas as conversas do banco da bateria, texto completo) e `gasto.json`.
- Gasta dinheiro: só sob demanda, nunca a cada commit.
