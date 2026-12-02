# Raio-x da implantação (Maratona 6, Parte D)

Branch `raio-x-vendas`. **Só leitura: nada foi executado nem mudado.** Descrito a partir do código e das telas
(01/12/2026).

**Cenário:** o Samuel implanta sozinho a "Capibaribe Veículos": endereço, horário, tom, 5 carros com fotos, regras
de troca, financiamento, garantia e documentação na base de conhecimento, dono e vendedora com acesso ao painel, um
bot do Telegram e a revisão desligada.

Quem faz: **O** = operador (o Samuel, no painel do operador, Streamlit, porta 8502, só no computador/túnel);
**L** = lojista (painel da loja, React, `leo-painel-web`). TELA = dá para fazer pela interface; TERMINAL = só por
comando, script ou editando arquivo.

---

## 1 e 2. Os passos, em ordem (do zero ao primeiro cliente atendido)

| # | Passo | Onde | Quem | Tempo | TELA/TERMINAL | Para virar tela |
|---|---|---|---|---|---|---|
| 1 | Criar o bot no Telegram (BotFather) e guardar o token | app do Telegram | O | 5 min | fora do sistema | — |
| 2 | Guardar o token do bot **cifrado no cofre**: `python scripts/cofre.py cadastrar --loja <n> --canal telegram --conta <id do bot>` (pede o token sem mostrar). Alternativa antiga: pôr o token no `.env` como `TELEGRAM_TOKEN_LOJAx` | terminal (dentro do Docker: `docker compose exec api-painel python scripts/cofre.py ...`) | O | 5 min | **TERMINAL** | **médio**: campo "colar o token" na tela Canais (só gravar, nunca mostrar), com a mesma conferência do id do bot. Depende do passo 3 (precisa do número da loja), então hoje a ordem é: criar a loja, ver o número, e só então rodar o cofre. |
| 3 | **Criar a loja**: botão "Nova loja" na lateral (nome, cidade, fuso, segmento "veículos"). Nasce **Em teste** e abre no Resumo com o checklist | painel do operador | O | 2 min | TELA | — |
| 4 | **Identidade**: nome do assistente, tom de voz, cidade, **endereço**, se aceita troca | Configuração > Identidade | O (ou L, no painel) | 5 min | TELA | — |
| 5 | **Horário e fuso**: horário de atendimento, dias, horário por dia da semana (sábado diferente) | Configuração > Atendimento | O/L | 5 min | TELA | — |
| 6 | **Financiamento**: taxa mensal da loja (para a simulação) | Configuração > Financiamento | O/L | 2 min | TELA | — |
| 7 | **Equipe**: cadastrar o dono (papel Dono) e a vendedora (Vendedor), com WhatsApp e Telegram de aviso | Configuração > Equipe | O | 10 min | TELA | — |
| 8 | **Número do chat do Telegram de cada pessoa** (para receber os avisos de chamado): cada um manda "oi" para o bot de avisos e o operador roda `python scripts/pegar_chat_id.py` | terminal | O + dono + vendedora | 10 min | **TERMINAL** | **médio**: botão "Descobrir meu número" (link do bot com código; o bot grava o chat da pessoa sozinho). Sem isto, o item obrigatório "Equipe" do checklist não fica verde. |
| 9 | **Acesso ao painel** do dono e da vendedora: "Gerar link de senha" de cada um, copiar e mandar (vale 24 h, uso único) | Configuração > Equipe | O | 5 min | TELA | — |
| 10 | **Estoque**: cadastrar os 5 carros (marca, modelo, ano, km, cor, câmbio, preço) | Configuração > Estoque (operador) ou aba Estoque do painel (lojista) | O ou L | 15 min | TELA | — |
| 11 | **Fotos dos 5 carros**: pelo painel da loja (enviar arquivo) ou colando link na tela do operador; toda foto passa pelo preparo e vai para o depósito | painel da loja / Configuração > Estoque | L ou O | 15 min | TELA | — |
| 12 | **Base de conhecimento**: um documento para troca, financiamento (entrada recomendada, prazos), garantia e documentação | Configuração > Conhecimento | O | 20 min | TELA | — |
| 13 | **Atualizar a consulta do assistente** (indexação): botão "🔄 Atualizar a consulta do assistente" no fim da tela | Configuração > Conhecimento | O | 1 min | TELA | — |
| 14 | **Canal**: cadastrar o canal Telegram da loja (id do bot = parte do token antes dos ":"; nome da chave vazio quando o token está no cofre) e "Testar conexão" | Configuração > Canais | O | 3 min | TELA | — |
| 15 | **Subir o bot do Telegram** da loja. O Docker só tem o serviço `telegram` (perfil "telegram") para o bot da variável padrão `TELEGRAM_TOKEN`; para um bot de outra loja: `python -m app.api.telegram_bot TELEGRAM_TOKEN_LOJAx` num terminal, ou editar o `docker-compose.yml` com um serviço novo | terminal / arquivo | O | 10 min | **TERMINAL** | **grande**: um serviço único que liga TODOS os bots cadastrados em Canais (lendo o cofre), sem um processo por loja; ou trocar polling por webhook. |
| 16 | **Números de teste**: o Telegram do Samuel (número do chat) como número de teste | Configuração > Canais (números de teste) | O | 2 min | TELA | (o número do chat vem do passo 8: TERMINAL) |
| 17 | **Módulos e limites**: ligar remarketing e pós-venda, conferir fotos e agendamento ligados, **limite mensal do contrato** (sem ele o remarketing não roda: "Limite mensal do contrato ainda não definido") | Configuração > Plano e limites | O | 5 min | TELA | — |
| 18 | **Revisão desligada**: já vem desligada por padrão (RG3); conferir em Plano e limites > "Mensagens do pós-venda" (botão Ligar/Desligar, RG3c) | Configuração > Plano e limites | O | 1 min | TELA | — |
| 19 | **Teste de conversa completo** com o número de teste (perguntar carro, foto, simulação, troca, visita) e marcar o item manual do checklist | Telegram + Resumo | O | 20 min | TELA | — |
| 20 | **Plano confirmado em contrato**: marcar o item manual | Resumo (checklist) | O | 1 min | TELA | — |
| 21 | **Colocar no ar**: botão no Resumo (só com os obrigatórios verdes; pede o nome da loja digitado) | Resumo | O | 1 min | TELA | — |
| 22 | **Envio real** das mensagens automáticas (retomada, pós-venda, reativação): chave da loja em Plano e limites > Envios **e** chave geral do servidor no `.env` (`REMARKETING_ENVIO_REAL=1`, `POS_VENDA_ENVIO_REAL=1`, `REATIVACAO_ENVIO_REAL=1`) + reiniciar o relógio | Configuração + `.env` + terminal | O | 5 min | **TELA + TERMINAL** | **pequeno**: a chave geral já existe por loja na tela; a do servidor é proteção de propósito (decisão). Só documentar na tela que ela existe. |
| 23 | **Primeiro cliente** fala com o bot | Telegram | cliente | — | — | — |

**Total estimado:** ~2 h 30 de trabalho do operador, se nada der errado; o passo 12 (escrever a base) é o mais
demorado. **4 passos são TERMINAL** (2, 8, 15 e a parte de servidor do 22); sem eles a loja não fica no ar.

Observações por passo:
- O checklist do Resumo (`app/implantacao.py`) confere sozinho: loja criada, identidade, horário, **equipe com
  Telegram**, estoque, **canal com a chave encontrada**, números de teste (obrigatórios); conhecimento
  (recomendado). Manuais: teste de conversa e plano em contrato (obrigatórios), base importada e modelos da Meta
  (opcionais).
- A régua do pós-venda nasce na primeira venda (`regua.garantir_regua`) com o modelo padrão; a tela de passos do
  RG3c já cria a régua ao abrir.
- Modelos da Meta não se aplicam ao Telegram (só WhatsApp).

---

## 3. O que é fácil de errar

1. **Ordem obrigatória sem aviso**: o cofre (passo 2) precisa do número da loja, que só existe depois do passo 3; o
   canal (passo 14) só fica verde se o token já estiver no cofre ou no `.env`; o bot (passo 15) só atende depois
   do canal cadastrado. Nenhuma tela mostra essa ordem.
2. **Nomes de tela velhos nas ajudas do checklist**: "Ao menos uma pessoa ativa que recebe aviso (com Telegram),
   em **Usuários**" e "Canal ativo e chave encontrada no servidor, em **Lojas e canais**" — essas telas hoje são
   Configuração > Equipe e Configuração > Canais. O bot também diz, no erro, "Cadastre em: painel do operador >
   Lojas e canais".
3. **Campo "nome da chave"** em Canais: pede o NOME da variável do `.env` (ex.: `WHATSAPP_TOKEN_LOJA2`) e avisa
   "Nunca cole a chave aqui". Fácil colar o token ali. Com o cofre, o certo é deixar vazio, mas a ajuda não fala do
   cofre.
4. **Id do bot do Telegram**: é "a parte antes dos dois-pontos da chave" — exige abrir o token para ler o número;
   erro comum: colar o @nome do bot.
5. **Número do chat do Telegram** (equipe e números de teste) só sai por script (passo 8); quem não sabe usa o
   telefone, e o aviso não chega (o checklist pede "com Telegram", sem dizer como achar o número).
6. **Limite mensal vazio** = remarketing não roda, e a mensagem só aparece na lista de motivos ("Limite mensal do
   contrato ainda não definido"), não no checklist (o item é manual: "Plano confirmado em contrato").
7. **Taxa do financiamento**: sem preencher, a simulação usa 1,9% (padrão) sem avisar o operador; e a cutucada e os
   toques não oferecem simulação (RG3c). Não há campo de entrada mínima nem de prazos: isso tem de ir para a base
   de conhecimento, e nada avisa.
8. **Base de conhecimento sem atualizar a consulta**: o texto grava, mas o Léo só consulta depois do botão "Atualizar
   a consulta do assistente" (a tela avisa quando falha, mas é fácil esquecer em edições seguidas).
9. **Horário de atendimento x horário do Léo**: o horário da tela é o dos vendedores; o Léo atende 24 h. O campo não
   explica isso, e muda os avisos de chamado (só contam minutos no expediente) e o 2º/3º toques.
10. **Bot de uma segunda loja no Docker**: o serviço `telegram` do Docker só liga o bot do `TELEGRAM_TOKEN` padrão; o
    bot da nova loja precisa de outro processo, e nada na tela diz se ele está rodando (o "Testar conexão" confere
    o token, não se o bot está ouvindo).
11. **Colocar no ar não tem volta pela tela** (pede o nome digitado, de propósito) e o envio real depende de duas
    chaves (loja na tela + servidor no `.env`); com uma só ligada, a tela mostra "loja em teste" ou "teste do
    servidor", mas só na tela de envios.
12. **Link de senha vale 24 h**: se o dono abrir no dia seguinte, precisa de outro (a tela gera de novo).

---

## Resumo

- 23 passos; **4 só por terminal** (cofre do token, número do chat do Telegram, subir o bot da loja e a chave geral
  de envio real do servidor). Os dois que mais pesam para o Samuel implantar sozinho, sem terminal, são **subir o
  bot da loja (grande)** e o **token no cofre (médio)**.
- O resto (identidade, horário, equipe, links de senha, estoque, fotos, conhecimento, canal, módulos, régua,
  checklist e colocar no ar) já é tela.

---

## Atualização da Maratona 7, parte V3 (01/12/2026)

### Regra de implantação (M7, V3): a equipe responde PELO PAINEL
- O vendedor responde o cliente pelo painel da loja (Atender > conversa). A **primeira resposta pelo painel assume
  a conversa sozinha**, com o nome de quem respondeu (ninguém precisa clicar em "Assumir").
- **Resposta pelo WhatsApp pessoal (ou pelo celular da loja fora do sistema) o sistema NÃO VÊ**: para o Léo, o
  cliente continua sem resposta. Aí valem os avisos do "vendedor sumido" (lembrete ao vendedor em 10 min e ao gestor
  em 20 min, no horário da equipe) e, em 30 min (ou na hora, fora do horário da equipe), o Léo responde o básico ao
  cliente. Isso precisa ser dito à equipe no treinamento. (No Instagram, a resposta pelo app da Meta aparece.)


---

## Atualização da Maratona 7, parte IM (01/12/2026): nova contagem

### Passos que eram TERMINAL e viraram TELA (parte IM)
| # | Passo | Antes | Agora |
|---|---|---|---|
| 2 | Token do bot no cofre | `python scripts/cofre.py cadastrar ...` | **TELA**: Configuração > Canais > cartão do canal > "Colar o token" (só grava, cifrado; confere o id do bot no Telegram). Ordem: ligar o canal, depois colar o token. |
| 8 | Número do chat do Telegram de cada pessoa | `python scripts/pegar_chat_id.py` | **TELA**: Configuração > Equipe > "Descobrir o número do Telegram" (link do bot de avisos com código; a pessoa toca em Começar e o número entra sozinho). |
| 15 | Subir o bot da loja | um processo por loja no terminal ou editar o compose | **TELA/automático**: o serviço único de bots (Docker `telegram`, perfil "telegram", `app/servico_bots.py`) liga TODOS os bots dos canais Telegram ativos e confere a cada minuto: loja nova entra sozinha. A tela Canais mostra "Bot ouvindo" ou "Bot parado: <motivo>". |
| 16 | Número de teste do Telegram | número do chat via script | **TELA**: Configuração > Canais > "Descobrir o número do Telegram de quem vai testar". |
| 22 | Chave geral de envio real do servidor | `.env` + reiniciar o relógio, e só a tela de Envios dizia | Continua no `.env` **de propósito** (proteção), mas a tela de Envios e o Resumo mostram claramente se ela está ligada ou desligada, por tipo. |

Também na IM: as ajudas do checklist usam os nomes de tela de hoje (Configuração > Equipe / Canais), a ajuda do
"nome da chave" fala do cofre ("deixe vazio"), o checklist ganhou **Limite mensal de mensagens (obrigatório)** e
**Taxa do financiamento (recomendado)**, o Resumo mostra a **ordem dos passos** e o campo de horário explica que é o
horário da EQUIPE (o Léo atende 24 h).

### Nova contagem
- **23 passos; 22 TELA (ou fora do sistema, como criar o bot no BotFather) e 1 TERMINAL**: a chave geral de envio
  real do servidor (passo 22), que fica no `.env` por decisão (proteção contra disparo por engano), agora visível nas
  telas.
- Uma vez por SERVIDOR (não por loja): subir o Docker com o perfil do Telegram (`docker compose --profile telegram
  up -d`) e configurar no `.env` o bot de avisos (`TELEGRAM_AVISOS_TOKEN`, e opcionalmente `TELEGRAM_AVISOS_BOT_NOME`).
  Depois disso, implantar uma loja nova não precisa de terminal.
