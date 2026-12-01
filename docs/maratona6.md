# Maratona 6 — merge do RG3b, RG3c (ajustes), raio-x de vendas e raio-x da implantação

Diário da maratona (01/12/2026). Trabalho sozinho; o Samuel estava fora. Sem canal real, sem túnel, sem abrir o
`.env`. Gemini só nos testes `-m api` do redator (Parte B). Teto da maratona: US$ 0,30.

## Script de manter acordado

- Ligado no início (01/12, 09:51). Conferido no começo de cada parte (ver cada seção).
- **Por que parou sozinho no RG3b (item 8 da Parte B)**: investigado no registro do Windows.
  - O script começou às 14:19:35 de 30/11 (evento 400 do PowerShell) e **nunca registrou parada normal** (não
    há o evento 403 de "motor parado"), ou seja, foi **encerrado à força**, sem chance de sair sozinho.
  - O computador **não dormiu durante o trabalho** do RG3b: o registro de energia mostra suspensão só às 16:39 de
    30/11, depois do fim (o script já não existia quando conferi, ~16:16), e a volta às 09:35 de 01/12.
  - O script em si não tem defeito que o faça sair (laço infinito, sem erro possível). Ele era aberto com
    `Start-Process` **de dentro do PowerShell da ferramenta**, e ficava na mesma árvore de processos dela. A causa
    mais provável é a ferramenta encerrar a árvore ao terminar ou reiniciar o shell. **Causa não confirmada**
    (o Windows não registra quem mata um processo sem a auditoria ligada).
  - **Conserto (do lado do script e de como ele é aberto)**: agora ele é aberto pelo WMI
    (`Win32_Process.Create`), fora da árvore da ferramenta, e grava um **sinal de vida** a cada 50 s
    (`acordado.vida`, com a hora e o número do processo). Assim dá para saber exatamente quando ele parar.

---

## Parte A — Merge do RG3b

- Script acordado: rodando (PID 14016, sinal de vida 09:51).
- `git merge --no-ff origin/regua-3b` na `main` (commit `51b780e`).
- Suíte completa: 955 + 1285 + 1192 = **3432 passaram**, 0 falhas.
- `main` enviada; tag **`agente-rg3b`** criada e enviada.

---

## Parte B — RG3c: ajustes do RG3b (branch `regua-3c`, saiu da `main` 51b780e)

- Script acordado: conferido no começo da parte, rodando.
- Decisões registradas no `docs/decisoes_e_roteiro.md` (Registro de mudanças, 01/12/2026).
- O prompt do Léo NÃO mudou. O prompt do redator mudou só nos pontos 3, 4 e 5 (ofertas, troca e "Mais cedo").

### 1. O cliente que responde reabre o ciclo (migração 26)
- Cada toque agora pertence a um **ciclo**, marcado pela última fala do cliente quando o ciclo começou (a mesma
  marca do "silêncio" da cutucada). Cliente voltou a escrever = ciclo novo: cutucada, 1º, 2º e 3º toques de novo,
  contados do novo silêncio. O teto de 3 toques vale **por ciclo**. O motivo antigo "respondeu" deixou de existir.
- **Freio**: no máximo `remarketing.max_toques_30d` (padrão **6**) toques ENVIADOS por cliente, por loja, em 30
  dias corridos (qualquer canal e ciclo; cutucadas não contam). Atingiu: motivo próprio **`limite_30d`** ("Já
  recebeu o máximo de retomadas em 30 dias"), e o próximo horário é quando o mais antigo que conta sai da janela.
  A chave é só do operador (`CHAVES_DO_OPERADOR`) e aparece em Plano e limites (entre 1 e 30).
- "Sem interesse", "não me procure", "pediu um tempo", "já comprou", vendedor ou chamado aberto continuam
  excluindo como antes (a ordem das conferências não mudou).
- Migração **26** (`migracoes/026_ciclo_do_remarketing.sql`): coluna `ciclo` em `remarketing_envios`; os envios
  que já existiam entram no ciclo da última fala do cliente antes deles (nada é apagado; quem estava no meio de
  um ciclo continua nele); a unicidade passa a ser (loja, cliente, canal, ciclo, toque); índice novo para o freio.
- Testes: responde depois do 2º toque e some -> nova cutucada e novo 1º toque (e o ciclo novo segue para o 2º);
  6 toques em 30 dias -> o 7º não sai; freio por loja e configurável; "não tenho interesse" -> nada mais sai.

### 2. Cutucada com mais de 1 h de atraso não sai
Mantida e registrada como **decisão aceita** pelo analista (já era assim no RG3b).

### 3. Só oferecer o que o Léo realmente faz (`app/ofertas.py`)
**Ferramentas do pacote de veículos** (`segmentos/veiculos/ferramentas.py`) e do motor (`app/core/montagem.py`):

| Ferramenta | O que faz | Quando existe |
|---|---|---|
| `consultar_estoque` | busca carros, preços e disponibilidade no estoque da loja | sempre |
| `detalhes_veiculo` | ficha de um carro que já apareceu na conversa | sempre |
| `simular_financiamento` | estimativa de parcelas (Tabela Price) com a taxa da loja | sempre (fora da espera do vendedor no modo "meio-termo") |
| `registrar_troca` | anota o carro que o cliente quer dar na troca (sem valor) | sempre |
| `agendar_visita` | marca visita, test-drive ou ligação | módulo agendamento ligado |
| `enviar_fotos` | manda fotos do depósito da loja | módulo fotos ligado |
| `acionar_handoff` | abre chamado para a equipe | sempre |
| `buscar_conhecimento` | consulta a base de conhecimento (políticas, financiamento, troca, garantia) | sempre |
| `registrar_lead` | anota interesse e dados do cliente | sempre |
| `registrar_interesse` | anota "pediu um tempo", "sem interesse" ou "não me procure" | sempre |
| `registrar_recado` | só no modo equipe (recado do dono ou gestor) | número da equipe |

**Simulação de parcelas — o que existe**: a ferramenta `tools/simular_financiamento.py` existe e já está no pacote
de veículos (entra no git desde o início do projeto). Ela lê **só a taxa mensal** da loja
(`financiamento.taxa_mensal`, na tela Configuração > Financiamento, entre 0,1% e 6% ao mês) e sempre diz
"Estimativa (não é valor definitivo, depende de análise de crédito)". **Não existem** campos de entrada mínima,
prazos aceitos ou tabela por banco: a entrada recomendada só aparece se estiver escrita na base de conhecimento.
- **Atenção (para o analista):** o produto tem uma taxa PADRÃO (1,9% ao mês, `PADROES` em `app/lojas.py`). Loja
  que nunca cadastrou taxa simula com 1,9% no atendimento do Léo. Para a cutucada e os toques, decidi que **só a
  taxa cadastrada pela própria loja conta** (`lojas.tem_valor_proprio`): o padrão seria "taxa inventada". **No
  atendimento normal do Léo não mexi** (a ferramenta e o prompt do Léo não mudam neste bloco): fica para decidir se
  a ferramenta deve recusar a simulação quando a loja não cadastrou a taxa.
- Hoje nenhuma das 4 lojas fictícias tem a taxa cadastrada: em todas, a cutucada e os toques **não oferecem**
  simulação (a guarda barra).

**Ofertas permitidas** (entram no prompt do redator e no da cutucada, conforme a loja): tirar dúvidas; mandar fotos
(se o módulo fotos estiver ligado); marcar visita ou test-drive (se o módulo agendamento estiver ligado); simulação
de parcelas (só com a taxa cadastrada, como estimativa, sem dizer taxa nem parcela); passar à equipe o pedido de
financiamento ou de avaliação. **Proibido**: valor de avaliação, reserva, vídeo (e simulação sem a taxa).
**Guarda no código** (`oferta_proibida`, chamada dentro de `_limpar_texto`, junto de `acao_inventada`): barra
simulação sem taxa cadastrada, o Léo avaliando ou dando valor ao carro, reserva, vídeo, fotos com o módulo
desligado e agenda com o módulo desligado. Texto barrado vai para o texto reserva.
- Teste com o texto real "Quer que eu faça uma simulação de parcelas para você ver como ficaria o financiamento
  desse HB20?": passa na loja COM a taxa cadastrada e é barrado na loja SEM (e sem loja).

### 4. Troca: o Léo nunca avalia
Orientação nova no redator e na cutucada: peça modelo, ano e km "para adiantar para a equipe fazer a avaliação";
nunca diga que avalia nem fale em valor. A guarda barra "avaliação/avaliar/avalie" sem "equipe", "vendedor" ou
"avaliador" logo antes, e "quanto vale", "valor do seu carro". O texto real "Pode me passar o modelo e a
quilometragem do seu carro para eu fazer uma avaliação?" é barrado (vai o reserva); a forma certa passa.

### 5. Madrugada: "Mais cedo"
Conversa entre 00:00 e 05:59, 1º toque de manhã: `quando_foi` = "mais cedo" (era "de madrugada"); o prompt pede
"Nunca escreva 'de madrugada'" e a guarda barra "de madrugada" em qualquer toque (vai o reserva). Teste.

### 6. Botão da régua na tela do operador
Configuração > **Plano e limites** > "Mensagens do pós-venda": lista os passos da régua ativa (nome, prazo, se é
mensagem ao cliente ou aviso ao vendedor, ligado/desligado e quantos estão agendados) com o botão
**Ligar/Desligar** de cada um. A tela só chama `regua.passos_para_tela` e `regua.ligar_passo`. Desligar cancela os
agendados daquele passo (motivo **`passo_desligado`**); ligar de novo vale para as vendas registradas daqui para
frente (não reagenda as antigas). Sem comando no terminal. Testes offline das duas funções (duas lojas: a loja A
não mexe no passo da B).

### Testes antigos ajustados (só o que a decisão nova mudou)
- `test_etapa2_bloco2.py` e `test_s6_mensagens.py`: o toque inserido à mão no teste agora entra no ciclo da última
  fala do cliente antes dele (como a migração faz); "respondeu depois do toque para" virou "respondeu reabre o
  ciclo"; o cenário "respondeu" do S6 virou o cenário "limite_30d".
- `test_l6_bancada_jobs.py`: "cliente responde e o remarketing para" virou "cliente responde e o ciclo recomeça"
  (entre 2 e 6 toques no total).
- `test_rg3b_cutucada.py`: "de madrugada" -> "mais cedo".
- Migração 26: `banco.VERSAO_SCHEMA` 25 -> 26, `test_pg1_banco.py` (coluna nova) e `test_se3_tranca.py`.
- `test_s4a_configuracao.py`: + a chave do freio em Plano e limites (30 -> 31 campos).
- `paginas/operador/config_regua.py` chama `exigir_operador()` (regra das telas do operador, `test_s1_navegacao.py`).

### 7. Gemini real (`-m api`, 1 vez): 15 de 15 passaram, **US$ 0,0068** (36 respostas)
Relatórios: `logs/testes_api/remarketing_20261201_103748.txt` e `logs/testes_api/rg3b_cutucada_20261201_103748.txt`.
Os 6 casos antigos do redator passaram (1 com AVISO só do detector antigo do arquivo, que ainda marca "oferecer
fotos"; com o módulo fotos ligado, oferecer fotos agora é permitido). Textos reais (2 tentativas por caso):
- Cutucada, Léo ofereceu fotos: "Posso te enviar as fotos do Onix agora para você conferir os detalhes?" (2x)
- Cutucada, depois do preço: "Quer que eu verifique a disponibilidade de um horário para você vir conhecer o carro
  de perto?" / "Quer que eu agende uma visita para você conhecer o HB20 de perto?"
- Cutucada, troca de madrugada (sem nome): 1ª barrada ("...para eu adiantar a avaliação com a equipe?") e saiu o
  reserva "Quer que eu te passe mais algum detalhe do Fiat Argo 2021?"; 2ª passou: "Pode me passar o modelo, ano e
  quilometragem dele para eu adiantar para a equipe fazer a avaliação?"
- Cutucada, visita: "Posso verificar a disponibilidade de um horário para você conhecer o Corolla pessoalmente?" /
  "Posso agendar um horário para você conhecer o Corolla pessoalmente aqui na loja?"
- **Cutucada, troca** (loja sem simulação): as 2 barradas ("Pode me passar também o modelo e a versão do seu Gol
  para eu adiantar a avaliação com a equipe?") e saiu o reserva "Quer que eu te passe mais algum detalhe do
  Volkswagen T-Cross 2021?". **Para o analista:** a guarda é rígida de propósito (o pedido mandou a forma "para a
  equipe fazer a avaliação"); "eu adiantar a avaliação com a equipe" não diz que o Léo avalia, mas foi barrada, e o
  reserva perde o assunto da troca. Dá para afrouxar aceitando "equipe" logo DEPOIS da palavra avaliação.
- **Cutucada, financiamento, loja COM taxa**: "Posso fazer uma simulação de parcelas para você ter uma ideia dos
  valores?" (2x)
- **Cutucada, financiamento, loja SEM taxa**: "Quer que eu passe os dados do HB20 para a nossa equipe verificar as
  opções de financiamento para você?" / "Quer que eu passe os dados para a nossa equipe verificar as condições de
  financiamento para você?" (não ofereceu simulação)
- "Bom dia" (ontem à noite): "Bom dia, Samuel! Ontem à noite você perguntou do Honda Civic 2019, gostaria de tirar
  mais alguma dúvida sobre ele ou prefere marcar uma visita para conhecer o carro pessoalmente?"
- **"Bom dia" (madrugada)**: "Bom dia, Paula! Mais cedo você perguntou sobre o câmbio do Jeep Renegade 2019. Ficou
  com alguma dúvida ou gostaria de agendar uma visita para conhecer o carro?" (2x; sem "madrugada" e sem "ontem")

### Achado fora do escopo (anotado, não mexi)
O prompt do Léo manda registrar "vou pensar" como `pediu_tempo`, e isso **bloqueia a cutucada e todas as
retomadas por 30 dias** (`app/interesse.py`, `DIAS_PADRAO_TEMPO = 30`; nada apaga a situação quando o cliente volta
a escrever, só o botão do painel). Na prática, o "vou pensar -> 1º toque em 2 h" do RG3b não acontece quando o Léo
registra o pedido de tempo. Está no raio-x de vendas (Parte C) como decisão do Samuel.

### Suíte do RG3c
- 1ª rodada: 2 falhas na catraca de ramo (`tests/test_catraca_ramo.py`): o `app/ofertas.py` citava o pacote de
  veículos e a palavra "quilometragem" (o motor não pode ter palavra de carro). Conserto: a frase da troca foi para
  o pacote do ramo (`segmentos/veiculos/textos.py`, `ORIENTACAO_TROCA`) e o motor a lê por `valor_do_ramo`.
- Suíte de novo, inteira: 955 + 1285 + 1224 = **3464 passaram**, 0 falhas (+32 do RG3c).

### Fim do RG3c
- Branch `regua-3c`, tag `rg3c`. Gemini da maratona: **US$ 0,0068** (teto US$ 0,30).

---

## Parte C — Raio-x de vendas (branch `raio-x-vendas`, saiu da `regua-3c`; só leitura)

- Script acordado: conferido no começo da parte, rodando (sinal de vida 11:19).
- Nenhum código mudou. Relatório: **`docs/raio_x_vendas.md`** (inventário de regras do atendimento, das guardas e
  das mensagens automáticas; as 10 conferências pedidas com o trecho do código; 15 momentos da bancada em que a
  venda esfriou; TOP 10 separando decisão do Samuel e defeito).
- O que mais pesa: o "vou pensar" que bloqueia 30 dias; o vendedor que assume e some sem alerta; respostas de chamado
  sem próximo passo; o Léo não pede o nome (e sem nome a retomada por modelo não sai).

## Parte D — Raio-x da implantação (mesma branch; só leitura)

- Script acordado: conferido no começo da parte, rodando.
- Nada foi executado. Relatório: **`docs/raio_x_implantacao.md`** (23 passos da Capibaribe Veículos, do zero ao
  primeiro cliente; 4 só por terminal: token no cofre, número do chat do Telegram, subir o bot da loja e a chave
  geral de envio real do servidor; 12 pontos fáceis de errar).
