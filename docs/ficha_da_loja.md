# Ficha da loja: o que pedir ao lojista (levantamento FICHA-1, 11/12/2026)

Só leitura do código: nada foi mudado, nada foi executado contra o banco de uso. Base: `main` em `d731cf8`
(agente-auto) e o painel do operador em `leo-painel-web/operador/` (branch `main`). O objetivo: mandar UMA
mensagem pelo WhatsApp à loja, receber as respostas e cadastrar tudo no painel do operador
(https://localhost:8503) sem ligar para o lojista no meio.

**Onde a regra mora (conferido no código):**
- O que trava o "Colocar no ar": `app/implantacao.py` (`ITENS`, `_automaticos`, `faltando_para_o_ar`).
- Os passos da Implantação guiada: `app/implantacao_guiada.py` (`PASSOS`).
- Os campos da Configuração, nível (essencial / quando a loja pede / avançado) e a marca "a confirmar":
  `app/config_tela.py` (`CAMPOS`, `NIVEL_DO_CAMPO`, `CHAVES_COM_SELO`).
- Limites e padrões: `app/lojas.py` (`PADROES`, `EDITAVEIS`).
- Equipe: `app/usuarios.py`; e-mail de acesso: `app/autenticacao.py` e `scripts/login.py`; link de senha:
  `app/links_senha.py`.
- Canais: `app/equipe_canais.py`, `app/canais.py`, `app/credenciais.py`, `app/estado_loja.py`.
- Estoque: `app/importar_estoque.py` e `segmentos/veiculos/importacao.py` / `cadastro.py`; fotos: `app/fotos.py`
  e `app/fotos_em_massa.py`.
- Conhecimento: `app/conhecimento.py`, `app/estoque_conhecimento.py`. Base de clientes: `app/importacao.py`.
- A página que já existe, "O que pedir à loja" (`app/pedido_a_loja.py`, tela `OQuePedir.tsx`), foi comparada com o
  código (ver Confusões).

**Legenda da coluna "Para o ar":**
- **sim**: sem isso o botão "Colocar no ar" fica travado.
- **recomendado**: aparece como recomendado no checklist, mas não trava.
- **opcional**: não entra no checklist.

**Legenda da coluna "Quem":**
- **LOJA**: pedir ao lojista.
- **SAMUEL**: decisão sua, não perguntar à loja.
- **SISTEMA**: já vem pronto (padrão do produto).

## Tabela de campos

| # | Tela / passo | Campo (nome na tela) | Para o ar | Quem | Formato, limite, exemplo | Se faltar |
|---|---|---|---|---|---|---|
| 1 | Lojas > Nova loja | Nome da loja | sim | LOJA | texto de 1 a 80 caracteres. Ex.: "Capibaribe Veículos" | não cria a loja |
| 2 | Lojas > Nova loja (e Identidade) | Cidade | sim | LOJA | texto de até 80 caracteres, não pode ficar vazio. Ex.: "Recife" | não cria a loja; item "Identidade" falta |
| 3 | Lojas > Nova loja (e Identidade) | Fuso horário | sim | SISTEMA | lista dos fusos do Brasil. Padrão "America/Recife" | não cria a loja |
| 4 | Lojas > Nova loja | Ramo | sim | SAMUEL | lista; hoje "Veículos" | não cria a loja |
| 5 | Configuração > Identidade (passo 1) | Nome do agente | opcional (nível "Essencial") | SISTEMA | 1 a 40 caracteres. Padrão "Léo" | fica "Léo" |
| 6 | Configuração > Identidade (passo 1) | Endereço da loja | sim (precisa estar confirmado) | LOJA | até 200 caracteres. Ex.: "Av. Caxangá, 1234, Madalena, Recife (em frente ao posto X)" | trava "Colocar no ar" enquanto "a confirmar"; vazio: o Léo não informa endereço e passa para a equipe |
| 7 | Configuração > Identidade | Aceita carro na troca? | opcional | LOJA | Sim / Não / Não informado | fica "Não informado": o Léo diz que vai confirmar e chama a equipe |
| 8 | Configuração > Identidade | Tom de voz | opcional | SISTEMA | 1 a 200 caracteres. Padrão "simples, cordial e direto" | fica o padrão |
| 9 | Configuração > Atendimento (passo 1) | Horário do atendimento humano | sim (confirmado; ou o campo 11) | LOJA | "HH:MM-HH:MM", início antes do fim. Ex.: "08:00-18:00". É o horário da EQUIPE; o Léo atende 24 h | trava "Colocar no ar" enquanto "a confirmar" (padrão 09:00-18:00) |
| 10 | Configuração > Atendimento (passo 1) | Dias do atendimento humano | sim (confirmado; ou o campo 11) | LOJA | botões Seg a Dom, ao menos um. Padrão Seg a Sáb | trava enquanto "a confirmar" |
| 11 | Configuração > Atendimento (passo 1) | Horário de cada dia | sim (alternativa aos campos 9 e 10) | LOJA | "Seg 08:00-18:00; Ter 08:00-18:00; ...; Sáb 08:00-13:00". Dia que não aparece = fechado. Expediente depois da meia-noite é recusado. Preenchido e confirmado, vale no lugar dos campos 9 e 10 | vale o horário único |
| 12 | Configuração > Atendimento | Espera para juntar mensagens seguidas (segundos) | opcional (avançado) | SISTEMA | 2 a 20. Padrão 8 | fica 8 s |
| 13 | Configuração > Atendimento | O que o agente faz enquanto espera o vendedor | opcional | SAMUEL | Continua conversando / Mensagem de espera / Meio-termo. Padrão meio-termo | fica meio-termo |
| 14 | Configuração > Passar ao vendedor | Minutos até o re-aviso ao vendedor | opcional (avançado) | SISTEMA | 1 a 120. Padrão 5 | fica 5 |
| 15 | Configuração > Passar ao vendedor | Minutos até avisar o gerente | opcional (avançado) | SISTEMA | 1 a 240. Padrão 10 | fica 10 |
| 16 | Configuração > Financiamento (passo 1) | Taxa da simulação (% ao mês) | recomendado (vira **sim** se informada e não confirmada) | LOJA | número de 0,1 a 6. Ex.: "1,99". O 1,9 que aparece apagado é só exemplo, nunca é usado | o Léo não simula parcelas e passa o pedido para a equipe |
| 17 | Configuração > Financiamento (passo 1) | Entrada mínima (% do valor do carro) | opcional | LOJA | inteiro de 0 a 90, ou vazio. Ex.: "20" | sem mínimo: o Léo não avisa entrada baixa |
| 18 | Configuração > Financiamento (passo 1) | Prazo máximo (meses) | opcional | LOJA | inteiro de 6 a 120, ou vazio. Ex.: "60" | sem limite de prazo na simulação |
| 19 | Configuração > Plano e limites (passo 7) | Instagram (módulo) | opcional | SAMUEL | ligado/desligado. Padrão desligado | sem Instagram |
| 20 | Configuração > Plano e limites (passo 7) | Agendamento de visita e test-drive | opcional | SAMUEL | ligado/desligado. Padrão ligado | o Léo não agenda |
| 21 | Configuração > Plano e limites (passo 7) | Envio de fotos | opcional | SAMUEL | ligado/desligado. Padrão ligado | o Léo não manda fotos |
| 22 | Configuração > Plano e limites (passo 7) | Remarketing | opcional | SAMUEL | ligado/desligado. Padrão desligado | sem retomadas |
| 23 | Configuração > Plano e limites (passo 7) | Pós-venda | opcional | SAMUEL | ligado/desligado. Padrão desligado | sem pós-venda |
| 24 | Configuração > Plano e limites (passo 7) | Aba Estoque no painel da loja | opcional | SAMUEL | ligado/desligado. Padrão ligado | a loja não vê o estoque no painel dela |
| 25 | Configuração > Plano e limites (passo 7) | Limite mensal de envios | **sim** | SAMUEL | inteiro de 0 a 100.000 (do contrato) | trava "Colocar no ar"; as retomadas não saem |
| 26 | Configuração > Plano e limites | Limite diário do remarketing | opcional (avançado) | SISTEMA | 0 a 5.000. Padrão 50 | fica 50 |
| 27 | Configuração > Plano e limites | Limite diário da reativação da base | opcional (avançado) | SISTEMA | 0 a 5.000. Padrão 30 | fica 30 |
| 28 | Configuração > Plano e limites | Minutos até a cutucada | opcional (avançado) | SISTEMA | 1 a 60. Padrão 5 | fica 5 |
| 29 | Configuração > Plano e limites | Horas até o 1º toque | opcional (avançado) | SISTEMA | 1 a 72. Padrão 2 | fica 2 |
| 30 | Configuração > Plano e limites | 1º toque: começa a partir de (hora) | opcional (avançado) | SISTEMA | 0 a 23. Padrão 9 | fica 9 |
| 31 | Configuração > Plano e limites | 1º toque: não começa a partir de (hora) | opcional (avançado) | SISTEMA | 1 a 24. Padrão 20 | fica 20 |
| 32 | Configuração > Plano e limites | Máximo de retomadas por cliente em 30 dias | opcional (avançado) | SISTEMA | 1 a 30. Padrão 6 | fica 6 |
| 33 | Configuração > Plano e limites | Limite de respostas privadas por hora (Instagram) | opcional (avançado) | SISTEMA | 1 a 200. Padrão 20 | fica 20 |
| 34 | Configuração > Plano e limites | Horas até fechar um chamado parado | opcional (avançado) | SISTEMA | 1 a 720. Padrão 48 | fica 48 |
| 35 | Configuração > Plano e limites | Minutos até lembrar o vendedor (cliente sem resposta) | opcional (avançado) | SISTEMA | 1 a 240. Padrão 10 | fica 10 |
| 36 | Configuração > Plano e limites | Minutos até avisar o gerente (cliente sem resposta) | opcional (avançado) | SISTEMA | 1 a 480. Padrão 20 | fica 20 |
| 37 | Configuração > Plano e limites | Minutos até o assistente responder o básico | opcional (avançado) | SISTEMA | 1 a 720. Padrão 30 | fica 30 |
| 38 | Configuração > Plano e limites | Teto diário de gasto com IA (US$) | opcional (avançado) | SISTEMA | 0,1 a 1.000. Padrão 3 | fica US$ 3 |
| 39 | Configuração > Plano e limites | Respostas do assistente por cliente, por hora | opcional (avançado) | SISTEMA | 1 a 500. Padrão 30 | fica 30 |
| 40 | Configuração > Plano e limites | Respostas do assistente por cliente, por dia | opcional (avançado) | SISTEMA | 1 a 5.000. Padrão 100 | fica 100 |
| 41 | Configuração > Plano e limites (passo 7) | Passos do pós-venda (ligar/desligar cada um) | opcional | SAMUEL | botão por passo. Padrões da régua | ficam os padrões |
| 42 | Mensagens automáticas > Regras | Modo sombra | opcional (avançado) | SAMUEL | ligado/desligado. Padrão desligado | — |
| 43 | Mensagens automáticas > Regras | Retomadas: envio real | opcional | SAMUEL | ligado/desligado. Padrão desligado (TESTE). Precisa também da chave do servidor | só simula |
| 44 | Mensagens automáticas > Regras | Pós-venda: envio real | opcional | SAMUEL | idem | só simula |
| 45 | Mensagens automáticas > Regras | Reativação da base: envio real | opcional | SAMUEL | idem | só simula |
| 46 | Mensagens automáticas > Regras | Intervalos entre toques (horas) | opcional (avançado) | SISTEMA | números separados por vírgula, cada um de 20 a 720 (a ajuda diz "no mínimo 24"). Padrão "48, 48, 120" | fica o padrão |
| 47 | Mensagens automáticas > Regras | Máximo de toques por cliente | opcional | SISTEMA | 1 a 3. Padrão 3 | fica 3 |
| 48 | Mensagens automáticas > Regras | Horário de envio | opcional | SISTEMA | "HH:MM-HH:MM" entre 08:00 e 21:00. Padrão 09:00-19:00 | fica o padrão |
| 49 | Mensagens automáticas > Regras | Dias de envio | opcional | SISTEMA | Seg a Dom. Padrão Seg a Sáb | fica o padrão |
| 50 | Mensagens automáticas > Regras | Dias sem retomada depois do atendimento | opcional | SAMUEL | 0 a 90. Padrão 7 | fica 7 |
| 51 | Mensagens automáticas > Regras | Revisão: a cada quantos meses | opcional | LOJA | 1 a 24. Padrão 6 | fica 6 (ver Confusões: nenhum código lê) |
| 52 | Mensagens automáticas > Regras | Reabordar troca (compra à vista) após quantos meses | opcional (avançado) | SISTEMA | 3 a 60. Padrão 12 | fica 12 (ver Confusões) |
| 53 | Mensagens automáticas > Regras | Reabordar troca (financiada) quando faltarem quantos meses | opcional (avançado) | SISTEMA | 1 a 60. Padrão 12 | fica 12 (ver Confusões) |
| 54 | Configuração > Dados | Guardar conversas por quantos dias | opcional (avançado) | SAMUEL | 30 a 3.650, ou vazio (= nada é apagado). Prazo do contrato/advogado | as conversas ficam guardadas sem prazo |
| 55 | Instagram > Configuração | Responder comentários com mensagem privada | opcional | LOJA | Sim/Não. Padrão Não. Só funciona com a Meta real | não responde comentários |
| 56 | Instagram > Configuração | Palavras que disparam a resposta | opcional | SISTEMA | até 30 palavras separadas por vírgula, até 40 letras cada. Padrão "quero, valor, preço, ..." | fica a lista padrão |
| 57 | Instagram > Configuração | Posts que valem | opcional | SISTEMA | "todos" ou códigos dos posts separados por vírgula. Padrão "todos" | todos os posts |
| 58 | Instagram > Configuração | Responder também em público | opcional | LOJA | Sim/Não. Padrão Não | só responde no privado |
| 59 | Instagram > Configuração | Texto da resposta privada | opcional | SISTEMA | 1 a 300 caracteres | fica o texto padrão |
| 60 | Instagram > Configuração | Resposta privada quando o post é de um carro disponível | opcional | SISTEMA | 1 a 300 caracteres; {item} vira o carro | fica o padrão |
| 61 | Instagram > Configuração | Resposta privada quando o carro do post já foi vendido | opcional | SISTEMA | 1 a 300 caracteres | fica o padrão |
| 62 | Instagram > Configuração | Resposta pública no comentário | opcional | SISTEMA | 1 a 80 caracteres, sem preço. Padrão "Te chamei no direct." | fica o padrão |
| 63 | Instagram > Configuração | Responder comentários de até quantos dias | opcional | SISTEMA | 1 a 7. Padrão 7 | fica 7 |
| 64 | Instagram > Configuração | Oferecer o WhatsApp no Instagram | opcional | SISTEMA | "Quando o cliente pedir ou o vendedor for chamado" / "Nunca" | fica o padrão |
| 65 | Instagram > Configuração | WhatsApp da loja (para o link) | opcional | LOJA | celular com DDD. Ex.: "(81) 99999-8888" | o Léo não oferece o link do WhatsApp no Instagram |
| 66 | Instagram > Configuração | Juntar Instagram e WhatsApp do mesmo cliente por até quantos dias | opcional (avançado) | SISTEMA | 1 a 30. Padrão 7 | fica 7 |
| 67 | Experiência > O que fica ligado | Dias da experiência | opcional (nível "Essencial") | SAMUEL | 1 a 90. Padrão 14 | fica 14 |
| 68 | Experiência > O que fica ligado | Cutucada durante a experiência | opcional | SAMUEL | ligado/desligado. Padrão ligado | — |
| 69 | Experiência > O que fica ligado | 1º toque durante a experiência | opcional | SAMUEL | Padrão ligado | — |
| 70 | Experiência > O que fica ligado | 2º e 3º toques durante a experiência | opcional | SAMUEL | Padrão desligado | — |
| 71 | Experiência > O que fica ligado | Reativação da base durante a experiência | opcional | SAMUEL | Padrão desligado | — |
| 72 | Experiência > O que fica ligado | Pós-venda durante a experiência | opcional | SAMUEL | Padrão desligado | — |
| 73 | Configuração > Equipe (passo 2), por pessoa | Nome | sim (ao menos 1 pessoa) | LOJA | 1 a 80 caracteres. Ex.: "Ana Souza" | não cadastra a pessoa |
| 74 | Configuração > Equipe, por pessoa | Papel | recomendado | LOJA | Vendedor / Gerente / Dono. Padrão Vendedor | todo mundo vira Vendedor; o aviso de "gerente" não tem destino certo |
| 75 | Configuração > Equipe, por pessoa | Número do Telegram | **sim** (ao menos 1 pessoa ativa com ele) | LOJA (a pessoa abre o link) | número do chat, só dígitos (5 a 20). Não é o telefone. Sai do botão "Descobrir o Telegram": a pessoa abre o link e toca em Começar | item "Equipe" falta, trava; a pessoa não recebe avisos de cliente esperando |
| 76 | Configuração > Equipe, por pessoa | WhatsApp (opcional) | opcional | LOJA | 10 a 15 dígitos com DDI e DDD. Ex.: "5581999998888" | se a pessoa escrever para o número da loja, é tratada como cliente |
| 77 | (fora da tela: `scripts/login.py email`) | E-mail de acesso | opcional | LOJA | e-mail único no sistema | o "Link de senha" recusa: a pessoa não entra no painel da loja |
| 78 | Configuração > Canais (passo 3) | Tipo de canal | **sim** | SAMUEL | WhatsApp / Telegram / Instagram. Só WhatsApp ou Telegram contam para o checklist | item "Canal conectado" falta |
| 79 | Configuração > Canais (passo 3) | Identificador do canal | **sim** | SAMUEL | Telegram: o número antes dos dois-pontos do token do robô. WhatsApp: o código do número na Meta (não é o telefone) | item "Canal conectado" falta |
| 80 | Configuração > Canais (passo 3) | Nome da chave no servidor (opcional) | opcional | SISTEMA | deixar vazio (a chave vai ao cofre) | — |
| 81 | Configuração > Canais > Colar o token (passo 3) | Chave do canal (token) | **sim** | SAMUEL | sem espaços, até 1.000 caracteres; Telegram: tem de ser do mesmo robô do campo 79 | item "Canal conectado" falta |
| 82 | Configuração > Canais > Números de teste (passo 4) | Canal | **sim** | SAMUEL | WhatsApp / Telegram / Instagram | — |
| 83 | Configuração > Canais > Números de teste (passo 4) | Número (WhatsApp) ou número do chat (Telegram) | **sim** (ao menos 1) | SAMUEL | WhatsApp: celular com DDD; Telegram: número do chat (botão "Descobrir o número do Telegram de quem vai testar") | item "Números de teste" falta |
| 84 | Configuração > Canais > Números de teste | De quem é (opcional) | opcional | SAMUEL | texto curto | — |
| 85 | Estoque (passo 5), por carro | Marca | **sim** (ao menos 1 carro disponível completo) | LOJA | até 60 caracteres. Ex.: "Chevrolet" | sem carro disponível, item "Estoque" falta |
| 86 | Estoque, por carro | Modelo | sim | LOJA | até 60 caracteres, com a versão. Ex.: "Onix LT 1.0" | linha incompleta na importação |
| 87 | Estoque, por carro | Ano | sim | LOJA | 1950 até o ano que vem. Ex.: "2021" (em "2020/2021" vale o primeiro) | linha incompleta |
| 88 | Estoque, por carro | Km | sim | LOJA | 0 a 2.000.000. Ex.: "45000", "45.000", "45 mil" | linha incompleta |
| 89 | Estoque, por carro | Cor | sim | LOJA | até 60 caracteres. Ex.: "Prata" | linha incompleta |
| 90 | Estoque, por carro | Câmbio | sim | LOJA | Automático ou Manual (aceita "aut", "AT", "CVT", "man", "MT", "mecânico") | erro na linha |
| 91 | Estoque, por carro | Preço (R$) | sim | LOJA | até 10 milhões. Ex.: "69900", "69.900", "R$ 69.900,00", "69,9 mil" | linha incompleta |
| 92 | Estoque > Importar (planilha) | Código da loja (coluna "codigo") | opcional (muito recomendado) | LOJA | até 60 caracteres, sem repetir. Ex.: "A101" | a importação seguinte não reconhece o carro pelo código; as fotos em massa ficam sem par |
| 93 | Estoque > Importar (planilha) | Final da placa | opcional | LOJA | o último caractere. Ex.: "3" | sem código, não reconhece o mesmo carro numa reimportação |
| 94 | Estoque, por carro | Situação | sim (Disponível) | SISTEMA | Disponível / Reservado / Indisponível (Vendido só pela venda). Padrão Disponível | carro não disponível não conta |
| 95 | Estoque, por carro / Fotos em massa | Fotos | opcional | LOJA | arquivos JPEG, PNG, WEBP ou HEIC, até 15 MB cada; até 20 por carro | o Léo não tem foto para mandar |
| 96 | Conhecimento (passo 6) | Título | recomendado | SAMUEL (escreve) | 1 a 120 caracteres. Ex.: "Troca" | item "Conhecimento" fica por fazer |
| 97 | Conhecimento (passo 6) | Texto | recomendado | LOJA (conteúdo) | 1 a 50.000 caracteres; um assunto por documento | o Léo não sabe as regras da loja e passa para a equipe |
| 98 | Base de clientes (passo 8) | Planilha de clientes | opcional | LOJA | CSV (ver seção 4) | sem reativação de clientes antigos |
| 99 | Base de clientes (passo 8) | Declaração de autorização | opcional | LOJA | caixinha ao importar: a loja tem autorização dos clientes | contatos ficam, mas a loja não manda mensagem por iniciativa própria |
| 100 | Implantação > Teste e contrato (passo 9) | Teste de conversa completo | **sim** | SAMUEL | marcar como feito, com observação de até 200 caracteres | trava "Colocar no ar" |
| 101 | Implantação > Teste e contrato (passo 9) | Plano confirmado em contrato | **sim** | SAMUEL | marcar como feito | trava |
| 102 | Implantação > Teste e contrato (passo 9) | Base de clientes importada | opcional | SAMUEL | marcar | — |
| 103 | Implantação > Teste e contrato (passo 9) | Modelos da Meta aprovados | opcional | SAMUEL | marcar (só para envio real no WhatsApp) | — |
| 104 | Implantação > Revisão final | Nome da loja digitado + "Como a loja entra no ar?" | **sim** | SAMUEL | o nome igual ao cadastro; Experiência de N dias ou Já como cliente | não coloca no ar |

**Resumo da tabela:**
- **104 campos**: **32 LOJA**, **34 SAMUEL** e **38 SISTEMA**.
- **27 travam o "Colocar no ar"**: 15 da loja, 10 seus e 2 do sistema (fuso e situação Disponível).
- Dos 27, contei como um só cada alternativa e cada exigência de "ao menos um": horário único **ou** horário de
  cada dia, e os campos de "ao menos 1 carro completo".
- Mais **4 recomendados** e **73 opcionais**.

## 1. Estoque por planilha

- **Arquivo:** CSV ou XLSX, até **2 MB**, até **500 carros** por importação (o XLSX também até 20 MB depois de
  aberto e até 60 colunas).
- **CSV:** separador `;` ou `,` (o que mais aparece na primeira linha), em UTF-8 ou Windows (cp1252).
- **Cabeçalho:** a **primeira linha** é o cabeçalho; linhas vazias são puladas. Coluna com nome desconhecido é
  ignorada e avisada.
- **Colunas** (com os nomes que o importador reconhece, sem acento e sem maiúscula):

| Coluna padrão | Obrigatória | Nomes aceitos | Formato |
|---|---|---|---|
| codigo | não | codigo, cod, codigo da loja, id, ref, referencia | até 60 caracteres; não pode repetir na planilha |
| marca | sim | marca, fabricante | até 60 caracteres |
| modelo | sim | modelo, versao | até 60 caracteres, com a versão |
| ano | sim | ano, ano modelo, ano/modelo | 4 dígitos, 1950 até o ano que vem; vale o primeiro ano que aparece |
| km | sim | km, quilometragem, kms | "45000", "45.000", "45 mil" |
| cor | sim | cor | até 60 caracteres |
| cambio | sim | cambio, transmissao | Automático/Manual (aut, AT, CVT, man, MT, mecânico) |
| preco | sim | preco, valor, preco (r$) | "69900", "69.900", "R$ 69.900,00", "69,9 mil" |
| final_placa | não | final da placa, final_placa, placa | guarda só o último caractere |

- **Cuidado com o preço:** "69.9" vira R$ 69,90 (é lido como número com ponto decimal). Peça o valor inteiro.
- **Como reconhece o mesmo carro** numa reimportação:
  - pelo **código**;
  - sem código, pelo **final da placa** com a mesma marca e o mesmo modelo.
  - Carro vendido nunca é alterado.
- **Prévia:** nada é gravado antes de confirmar. A prévia mostra os carros novos, os alterados, os iguais, os
  incompletos e os com erro.
- **Texto colado** ("Cole a lista"): a IA lê o texto, até 20.000 caracteres. Exige o Gemini, então não foi
  testado aqui. A guarda tira qualquer número que não esteja no texto.

**Modelo de cabeçalho pronto** (o mesmo do botão "Baixar o modelo da planilha"):

```
codigo;marca;modelo;ano;km;cor;cambio;preco;final_placa
A101;Chevrolet;Onix LT 1.0;2021;45000;Prata;Manual;69900;3
A102;Toyota;Corolla XEi;2020;62000;Branco;Automático;112000;8
```

## 2. Fotos em massa

- **Ligação pelo nome do arquivo**, sem extensão e sem o número de ordem do fim ("-1", "_2", " (3)"). A comparação
  é sem acento, sem maiúscula e sem espaço ou traço. O nome é comparado:
  - com o **código do carro** (o da planilha): `A101-1.jpg`, `A101-2.jpg`;
  - ou com "marca modelo ano" completo: `Chevrolet Onix LT 1.0 2021-1.jpg`. Só "onix-2020-1.jpg" **não** liga.
- **O mais seguro é o código.** Por isso vale pedir a coluna `codigo` na planilha e as fotos com esse código no
  nome.
- **Nome que serve a mais de um carro, ou a nenhum:** fica "sem par" e você escolhe o carro na prévia.
- **Ordem:** segue o número do fim do nome; sem número, vem antes. As fotos novas entram depois das que o carro já
  tem. Carro sem foto: a primeira vira a capa.
- **Limites:**
  - **200 fotos por vez**; **20 por carro**; **15 MB cada**; até 50 megapixels.
  - Formatos: JPEG, PNG, WEBP e HEIC/HEIF (foto de iPhone; o pacote `pillow-heif` está no `requirements.txt`).
  - Cada foto é limpa (sem dados do celular) e reduzida.
- **Limite do porteiro:** cada envio cabe em **20 MB no total** (Caddy, `request_body max_size 20MB` em
  `/api/operador/*`), e a tela manda todas as fotos escolhidas num envio só. Na prática: mande em lotes de poucas
  fotos (por exemplo, um ou dois carros por vez). Conferido no código, **não testado** de verdade.
- **Fotos por link** (no formulário do carro): links separados por vírgula; cada foto é baixada e passa pelo mesmo
  preparo.
- **Carro vendido** não recebe foto.

## 3. Conhecimento

- **Não existe modelo pronto** de documento no código (a tela só tem Título e Texto).
- **Assuntos** que a ajuda da tela pede (`NOTA_CONHECIMENTO`): **financiamento, troca, garantia, test-drive e
  documentos**.
  - A página "O que pedir" detalha: troca (aceita? como avalia?), garantia (quanto tempo e o que cobre), documentos
    para comprar e para financiar, test-drive (quando, o que levar, se precisa marcar).
  - A descrição do passo 6 também cita "formas de pagamento".
- **Regras:**
  - Um assunto por documento.
  - Não pôr horário nem endereço (vêm da Configuração), nem carros e preços (vêm do Estoque).
  - Entrada mínima e prazo máximo agora têm campo próprio (Financiamento); o resto do financiamento (bancos,
    aprovação) vai no texto.
- **Limite:** título de 1 a 120 caracteres; texto de 1 a 50.000 caracteres por documento.
- **Validade:** o texto salvo vale na próxima mensagem do cliente.

## 4. Base de clientes

- **Formato:** só **CSV** (veja a Confusão 1), separador `;`, `,` ou tabulação, em UTF-8, Windows ou Latin-1.
- **Limites:** até **5 MB** e **20.000 linhas**.
- **Colunas** (nomes aceitos, sem acento e sem maiúscula):
  - **telefone** (obrigatória): telefone, celular, whatsapp, fone, telefone celular, telefone 1, phone, tel.
    Precisa ser **celular**: fixo é recusado. No Excel, formate a coluna como Texto, senão vira notação
    científica.
  - nome: nome, cliente, nome do cliente, nome completo, name (até 80 caracteres).
  - carro: carro, veiculo, veiculo comprado, carro comprado, modelo, produto, item.
  - data_compra: data da compra, data compra, data da venda, data venda, data. Formatos: dd/mm/aaaa, dd/mm/aa,
    aaaa-mm-dd, dd-mm-aaaa, dd.mm.aaaa ou o número de data do Excel.
  - pagamento: pagamento, forma de pagamento, forma pagamento ("financiado", "parcelado", "CDC", "à vista", "pix",
    "dinheiro").
  - meses: meses, parcelas, prazo, meses financiamento (1 a 120).
- **Modelo:**

```
nome;telefone;carro;data_compra;pagamento;meses
Ana Souza;(81) 99999-8888;Honda Civic 2019;15/03/2025;financiado;48
Carlos Lima;(81) 98888-7777;;;;
```

- **Autorização:** uma caixinha para a importação inteira. Sem ela, o contato fica guardado e é reconhecido, mas a
  loja não manda mensagem por iniciativa própria.
- **Importar nunca envia mensagem**, e dá para desfazer a importação.

## 5. Canais: o que a loja fornece hoje

O item "Canal conectado" só conta **WhatsApp ou Telegram** com a chave encontrada. O Instagram sozinho **não**
destrava o "Colocar no ar".

| Canal | Funciona sem a Meta real? | O que a loja fornece | O que é seu (SAMUEL) |
|---|---|---|---|
| Telegram | **sim** | nada obrigatório. Opcional: nome e foto que querem no robô | criar o robô no BotFather; "Ligar canal" (id do robô = número antes dos dois-pontos do token); "Colar o token" (vai ao cofre); o robô liga sozinho em até 1 minuto |
| WhatsApp | **não** (depende do app da Meta aprovado, do webhook no domínio real e do modelo de mensagem para retomadas) | o número do WhatsApp da loja e se usa o app WhatsApp Business; quem tem acesso à conta da Meta (Facebook) da loja; o celular disponível no dia, para o código de confirmação | "Ligar canal" com o código do número na Meta; colar o token; modelos de mensagem |
| Instagram | **não** (mesma dependência da Meta) | o @ do Instagram e se é conta profissional; acesso à conta da Meta; o celular do WhatsApp da loja, para o link (campo 65) | ligar o módulo Instagram (Plano e limites), "Ligar canal" tipo Instagram e o token |

O passo a passo exato da Meta (conta Business, página do Facebook ligada ao Instagram etc.) **não está no código**:
fica para o teste com a Meta real (roteiro, seção 7).

## 6. Equipe: o que cada pessoa precisa ter

| O quê | Obrigatório? | Para que serve | Como entra |
|---|---|---|---|
| Nome | sim | aparecer no painel e nos avisos | você digita |
| Papel: Dono, Gerente ou Vendedor | recomendado | o "avisar o gerente" vai para quem é Gerente/Dono | você escolhe |
| **Telegram instalado no celular** | sim (ao menos 1 pessoa) | receber o aviso de "cliente esperando" | você manda o link do botão "Descobrir o Telegram"; a pessoa abre e toca em Começar |
| WhatsApp (celular) | opcional | o sistema reconhece a pessoa como da equipe se ela escrever para o número da loja | você digita |
| E-mail | opcional (sem ele, não entra no painel da loja) | entrar no painel da loja | **só pelo terminal**: `python scripts/login.py email <número da pessoa> <e-mail>`; depois o botão "Link de senha" (aparece uma vez; você manda à pessoa) |

## 7. SAMUEL DECIDE (não vai na mensagem para a loja)

- **Criação da loja:** ramo e fuso (Recife, pela cidade).
- **Plano e limites:**
  - módulos (Instagram, agendamento, fotos, remarketing, pós-venda, aba Estoque);
  - **limite mensal de envios** (do contrato; obrigatório);
  - os passos do pós-venda;
  - todos os avançados (limites diários, cutucada, 1º toque, faixa de horário, máximo em 30 dias, chamado parado,
    vendedor sumido, teto de IA, respostas por cliente).
- **Mensagens automáticas:** modo sombra; envio real de retomadas, pós-venda e reativação (e a chave do servidor);
  intervalos; máximo de toques; horário e dias de envio; carência; reabordagem de troca.
- **Experiência:**
  - dias (padrão 14) e o que fica ligado nela;
  - "Como a loja entra no ar" (experiência ou já cliente).
- **Configuração:**
  - nome do assistente e tom de voz (padrões do produto; mudar só se a loja pedir);
  - o que o assistente faz enquanto espera o vendedor;
  - tempos de re-aviso e de aviso ao gerente;
  - espera para juntar mensagens.
- **Dados:** prazo de guarda das conversas (contrato/advogado).
- **Canais:** criar o robô do Telegram, identificador, token (cofre), números de teste.
- **Instagram:** palavras, posts, textos, prazos (padrões do produto).
- **Implantação:** teste de conversa completo, plano confirmado em contrato, marcar base importada / modelos da
  Meta, "Colocar no ar".
- **Conhecimento:** a redação dos documentos (você escreve a partir das respostas da loja).

## 8. Confusões achadas (só listadas, nada consertado)

1. **Base de clientes aceita Excel na tela, mas o código só lê CSV.**
   - A tela `Clientes.tsx` aceita `.csv,.xlsx`.
   - `app/importacao.ler_planilha` só decodifica texto CSV, então um `.xlsx` deve cair em "Não achei a coluna de
     telefone" (pelo código, não testado).
   - Pedir a base em CSV.
2. **E-mail de acesso não tem campo no painel do operador.**
   - Só `scripts/login.py email` (terminal) grava o e-mail.
   - Sem e-mail, o botão "Link de senha" recusa ("Esta pessoa ainda não tem e-mail de acesso").
   - A ajuda do passo Equipe fala em "gerar o link de senha", sem citar o e-mail.
3. **"O que pedir à loja" pede coisas que o sistema não guarda do jeito pedido:**
   - "Prazos aceitos (12, 24, 36, 48 e 60 meses)": o sistema só tem **prazo máximo**.
   - "Horário de atendimento ... incluindo sábado, domingo e **feriados**": não existe campo de feriado.
   - "Horário em que há alguém da equipe para assumir": é o único horário que existe. O horário da loja aberta e o
     da equipe são o mesmo campo, e o Léo atende 24 h.
   - "**Quem pode registrar venda**": não há campo nem permissão por pessoa; `registrar_venda` vale para todos
     (`app/api_painel/conversa.py`, `_acao(None)`).
   - "Nome e **telefone** de cada pessoa que vai atender pelo painel": o que destrava os avisos é o **Telegram** e o
     que destrava o painel é o **e-mail**; o telefone só serve para reconhecer a pessoa.
4. **Fotos não são exigidas** para "Colocar no ar": basta 1 carro disponível, mesmo sem foto.
5. **Endereço vazio pode ser "confirmado"** e passa no checklist: o validador aceita texto de 0 a 200 caracteres e a
   caixinha "Confirmado com a loja" grava o vazio como confirmado. Pelo código, não testado.
6. **"Essencial" na tela não quer dizer obrigatório.** Nome do agente, fuso, módulos, envio real, entrada mínima,
   prazo máximo e dias da experiência são "Essencial" e não travam nada. A taxa é "Recomendado", mas trava se foi
   informada e não confirmada.
7. **Dois jeitos de dar o horário:** "Horário do atendimento humano" + "Dias", ou "Horário de cada dia". Preenchido
   e confirmado, o segundo manda. Fácil preencher os dois e ficar em dúvida.
8. **Nome do limite muda:** "Limite mensal de envios" na tela, "Limite mensal de mensagens" no checklist.
9. **Instagram não conta como canal** para o checklist (só WhatsApp ou Telegram).
10. **"Identificador do canal" do WhatsApp** é o código do número na Meta, não o telefone. O nome não diz isso
    (a ajuda diz "o número do aparelho na Meta").
11. **"Nome da chave no servidor (opcional)"**: com o cofre, o certo é deixar vazio; o nome sugere preencher.
12. **Campos que nenhum código lê:** "Revisão: a cada quantos meses", "Reabordar troca (compra à vista)" e
    "Reabordar troca (financiada)". Busca em `app/` e `segmentos/`: só aparecem em `config_tela.py` e `lojas.py`;
    a régua do pós-venda tem os próprios passos. Conferir com o analista antes de pedir isso à loja.
13. **"Intervalos entre toques":** a ajuda diz "no mínimo 24", e o validador aceita a partir de 20
    (`MIN_HORAS_SEM_RESPOSTA`).
14. **Dias da experiência em dois lugares:** "Dias da experiência" (O que fica ligado) e "Dias" em "Começar a
    experiência" (vazio = o primeiro).
15. **Fotos em massa:** o limite do porteiro (20 MB por envio) não aparece na tela; a tela fala só em 200 fotos.
16. **Taxa "a confirmar":** a taxa digitada e não confirmada trava o "Colocar no ar"; a taxa nunca informada não
    trava. Quem salva a taxa sem marcar "Confirmado com a loja" trava a loja sem perceber.

## 9. Texto pronto para mandar à loja (WhatsApp)

```
Olá! Para colocar o assistente da loja no ar, preciso de algumas informações. Pode responder por aqui mesmo, no seu tempo. O que está marcado (opcional) pode ficar para depois.

*1. Sobre a loja*
1.1 Nome da loja como vocês querem que apareça.
1.2 Endereço completo, com bairro e um ponto de referência.
1.3 Cidade.

*2. Horário da equipe*
2.1 Horário em que tem gente da loja para atender, dia por dia. Exemplo: "segunda a sexta 8h às 18h, sábado 8h às 13h, domingo fechado".
(O assistente responde os clientes a qualquer hora; esse horário é o de vocês assumirem a conversa.)

*3. Financiamento*
3.1 Taxa de juros ao mês que vocês usam para simular. Exemplo: 1,99% ao mês. Sem ela, o assistente não faz simulação e passa o cliente para vocês.
3.2 (opcional) Entrada mínima, em % do valor do carro. Exemplo: 20%.
3.3 (opcional) Prazo máximo em meses. Exemplo: 60 meses.

*4. Troca*
4.1 Vocês aceitam carro na troca? Sim ou não.
4.2 (opcional) Como funciona a avaliação do carro da troca.

*5. Regras da loja (o assistente explica isso aos clientes)*
5.1 Garantia: quanto tempo e o que cobre.
5.2 Documentos que o cliente precisa trazer para comprar à vista e para financiar.
5.3 Test-drive: quando pode, o que precisa levar e se precisa marcar.
5.4 (opcional) Formas de pagamento e bancos com que trabalham.

*6. Equipe*
Para cada pessoa que vai atender os clientes:
6.1 Nome.
6.2 Função: dono, gerente ou vendedor.
6.3 Celular com WhatsApp.
6.4 Se tem o Telegram instalado. Pelo menos uma pessoa precisa ter: é por ele que chega o aviso de "cliente esperando". Depois eu mando um link para cada um tocar em "Começar".
6.5 (opcional) E-mail, para quem vai entrar no painel da loja.

*7. Estoque (mandar em anexo)*
7.1 Planilha com os carros disponíveis, uma linha por carro, com estas colunas:
código, marca, modelo (com a versão), ano, km, cor, câmbio (automático ou manual) e preço.
(opcional) final da placa.
Pode ser Excel ou CSV. Exemplo de linha: A101 | Chevrolet | Onix LT 1.0 | 2021 | 45000 | Prata | Manual | 69900
O preço é o valor cheio, sem centavos: 69900 (não 69,9).
7.2 Fotos de cada carro, boas e com luz do dia. Coloque no nome de cada foto o código do carro e a ordem: A101-1.jpg, A101-2.jpg, A101-3.jpg. A foto 1 é a capa. Até 20 fotos por carro.

*8. WhatsApp e Instagram da loja*
8.1 Número do WhatsApp da loja e se ele usa o app WhatsApp Business.
8.2 Quem tem acesso à conta do Facebook (Meta) da loja.
8.3 (opcional) Instagram da loja e se é conta profissional.
8.4 Ter o celular da loja por perto no dia da ligação, para receber um código de confirmação.

*9. Clientes antigos (opcional)*
9.1 Se quiserem que o assistente reconheça clientes antigos: planilha em CSV com nome, celular, carro comprado, data da compra, forma de pagamento (à vista ou financiado) e número de parcelas. O celular só com números ou no formato (81) 99999-8888.
9.2 Confirmar que esses clientes autorizaram a loja a mandar mensagem.

Obrigado! Com isso eu deixo tudo pronto e combino com vocês o dia do teste.
```

## O que não foi conferido no código

- **Envios e telas reais:**
  - Os campos foram lidos no código; nenhuma tela foi aberta e nenhuma importação, foto ou link foi enviada de
    verdade.
  - O limite de 20 MB por envio de fotos e o `.xlsx` na base de clientes são conclusões do código, não testes.
  - A leitura do "texto colado" do estoque precisa do Gemini (proibido aqui).
- **Meta:** o passo a passo da Meta (WhatsApp Business, conta profissional do Instagram, página do Facebook) não está
  no código; depende da Meta real.
- **Campos de pós-venda sem uso:** a busca foi por texto em `app/` e `segmentos/` (sem `demo.py`). Um uso indireto
  (chave montada em tempo de execução) não apareceria nela.
- **Taxa no navegador:** aceitar "1,99" com vírgula depende do campo numérico do navegador; o servidor guarda o
  número.
