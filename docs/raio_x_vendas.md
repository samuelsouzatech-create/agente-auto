# Raio-x de vendas do Léo (Maratona 6, Parte C)

Branch `raio-x-vendas` (saiu da `regua-3c`). **Só leitura: nenhum código mudou.** Data: 01/12/2026.

Princípio do Samuel: *"O Léo não é atendente, é um VENDEDOR 24 h. Não fecha a venda, mas leva tudo para fechar.
Nunca deixa um cliente interessado esfriar."*

A retomada esperava 48 h e depois 20 h, e nenhum teste pegou, porque o código fazia o que foi decidido. Este
relatório procura **decisões desse tipo**: regras que funcionam "certo", mas deixam o cliente esfriar. Cada linha
diz onde está a regra, o valor de hoje, o que o cliente vive na prática, o efeito na venda e uma sugestão.
Legenda do efeito: **AJUDA** / **ATRAPALHA** / **NEUTRO**. Na sugestão, "DECISÃO" = regra de negócio (o Samuel
decide); "DEFEITO" = o código não faz o que a regra pretende.

---

## 1 e 2. Inventário das regras que decidem se o Léo fala, cala, espera, recusa, corta ou passa adiante

### 2.1 Atendimento (cada mensagem do cliente)

| # | Onde | Valor hoje | O que o cliente vive (exemplo) | Efeito | Por quê | Sugestão | Risco da sugestão |
|---|---|---|---|---|---|---|---|
| A1 | `prompts/base.md` (JEITO DE CONVERSAR) + `tools/registrar_interesse.py` + `app/interesse.py` `DIAS_PADRAO_TEMPO` | "vou pensar", "vou ver com minha esposa", "agora não" -> o Léo registra `pediu_tempo`; sem data dita pelo cliente = **30 dias** | Ter 10:00: "vou ver com minha esposa e te falo". O Léo responde "tranquilo, sem pressa". **Nenhuma cutucada, nenhum 1º toque (2 h) e nenhuma retomada por 30 dias.** Se ele voltar a escrever na quinta e sumir de novo, continua bloqueado (nada apaga a situação, só o botão do painel). | **ATRAPALHA** (muito) | "Vou pensar" é o momento em que o vendedor de verdade segue em cima. A regra anula o RG3b (cutucada/1º toque) justamente no caso mais comum. | DECISÃO: "vou pensar" sem data = sem bloqueio (só o 1º toque, que já é leve) ou bloqueio curto (ex.: 2 dias); e a situação `pediu_tempo` cai sozinha quando o cliente volta a escrever. | Baixo. Cliente que pediu tempo receber 1 mensagem leve é normal; "não me procure" continua bloqueando. |
| A2 | `app/core/turno.py` (vendedor no comando) + `app/jobs/alertas.py` `_abertos` | Vendedor **assumiu** = Léo em silêncio total, **sem prazo**; os alertas (re-aviso 5 min, gestor 10 min) só olham chamado **aguardando**, nunca o assumido | Sáb 11:00 o vendedor assume e vai almoçar. O cliente pergunta "e aí, consigo ver hoje?" às 11:20, 13:00, 16:00: **ninguém responde**, nem o Léo, e ninguém é avisado. | **ATRAPALHA** (muito) | O cliente esfria no momento mais quente (já falou com um humano). | DEFEITO/DECISÃO: prazo para o assumido (ex.: cliente sem resposta há 15 min no expediente -> re-aviso ao vendedor e ao gestor; fora do expediente -> o Léo volta a responder o básico). | Médio: vendedor pode achar que o Léo "atropela"; resolver com aviso antes de o Léo voltar. |
| A3 | `app/elegibilidade.py` `_com_vendedor` + `app/jobs/cutucada.py` | Chamado **aberto** (aguardando ou assumido) bloqueia cutucada e TODAS as retomadas, **sem prazo**; nada fecha chamado esquecido | Cliente pediu desconto (chamado aberto). Ninguém atende, ninguém fecha o chamado. **Nunca mais** recebe retomada. | **ATRAPALHA** | Chamado esquecido = cliente perdido para sempre. | DECISÃO: chamado parado há X dias (ex.: 2) fecha sozinho com aviso ao gestor, e o cliente volta ao ciclo. | Baixo/médio: retomada pode pisar em negociação que o vendedor faz por fora (WhatsApp pessoal). |
| A4 | `app/core/montagem.py` `TEXTO_EM_ESPERA` (padrão `meio_termo`) + `FERRAMENTAS_FORA_DA_ESPERA` | Com chamado aberto, o Léo continua falando de estoque, ficha, fotos, horário; **simulação sai da lista** e preço negociado/condições "o pessoal acerta" | Cliente com chamado aberto pergunta "quanto fica em 48x?". Léo: "isso o pessoal da equipe acerta com você por aqui". Se o vendedor demora 2 h, o cliente fica 2 h sem a parcela. | **ATRAPALHA** (pouco) | A simulação é estimativa e não compromete o vendedor. | DECISÃO: padrão `conversar` (simulação continua na espera, com o aviso de estimativa). | Baixo. |
| A5 | `prompts/base.md` CASOS VERMELHOS + REGRA OBRIGATÓRIA DO HANDOFF ("na dúvida, SEMPRE chame") | Desconto, crédito, condição, reclamação, "quero falar com uma pessoa", **e** na prática: laudo, leilão, IPVA, promoção, endereço sem cadastro, reserva, pix, negativado, autônomo | Bancada BA1 (roteiro 05): "o Civic tem laudo cautelar?" -> "vou confirmar com o pessoal da equipe". "já foi de leilão?" -> chamado. "IPVA tá pago?" -> chamado. **Três perguntas, três respostas sem próximo passo.** | **ATRAPALHA** | O chamado é certo, mas a resposta para no "a equipe vai falar com você" e o cliente fica sem nada para fazer. | DECISÃO + prompt: depois do chamado, **sempre** um próximo passo que não depende da equipe (fotos, ficha, marcar visita, pedir o nome). | Baixo. |
| A6 | `app/core/turno.py` `precisa_da_frase_de_oferta` | A frase "Quer a ficha completa ou agendar uma visita?" só entra quando uma guarda cortou a pergunta final **e nunca com chamado aberto** | Toda resposta que abre chamado termina em "o pessoal da equipe vai falar com você por aqui." (ver item 4) | **ATRAPALHA** | É exatamente o momento de manter o cliente andando. | Pequeno: permitir a oferta também com chamado (fora de assunto sério). | Baixo. |
| A7 | `prompts/base.md` FORMATO e JEITO DE CONVERSAR x `segmentos/veiculos/prompt.md` SEU OBJETIVO | Ramo: "Sempre feche com um próximo passo claro". Base: "Não termine toda resposta com 'Gostaria de...?'... **e às vezes só responda**" e "Se ele esfria, responde curto ou some, não force" | Respostas de venda que terminam em ponto final, sem pergunta nem convite (ver item 4: roteiros 03 e 45). | **ATRAPALHA** (pouco) | Duas ordens que puxam para lados opostos; o modelo leve obedece a mais fraca às vezes. | DECISÃO (prompt): trocar "às vezes só responda" por "varie o próximo passo" (foto, visita, test-drive, simulação, nome). | Baixo: risco de soar insistente; resolver variando. |
| A8 | `prompts/base.md` "Use o nome do cliente depois que souber" | O Léo **não pede o nome** em nenhum momento | Conversa inteira sem nome. Depois, no WhatsApp com a janela fechada, **a retomada por modelo é BLOQUEADA** ("Falta o nome do cliente para o modelo", `app/jobs/remarketing.py` `faltam_dados`). | **ATRAPALHA** (muito) | Sem nome, a retomada fora das 24 h não sai e o vendedor recebe chamado sem nome. | DECISÃO (prompt): pedir o primeiro nome cedo ("com quem eu falo?"), uma vez; e/ou modelo de retomada que funcione sem nome. | Baixo. |
| A9 | Canal Instagram (`app/instagram.py`, prompt) | O Léo **não pede telefone** no Instagram; só guarda se o cliente der | Lead do Instagram some: só dá para falar com ele dentro de 24 h (no Instagram não há modelo). Depois disso, **perdido**. | **ATRAPALHA** | O Instagram não tem modelo de mensagem fora da janela. | DECISÃO (prompt): no Instagram, pedir o WhatsApp quando o cliente mostra interesse real (visita, simulação). | Baixo/médio: LGPD (dizer para que é). |
| A10 | `segmentos/veiculos/prompt.md` ESTOQUE | Carro que não tem: alternativas do estoque + `registrar_lead`, mas **proibido dizer que avisa quando chegar** ("a loja não faz esse aviso") | "Tem Compass 2022?" -> "No momento não temos; temos o Renegade...". Se o cliente não quer o Renegade, **acabou**. | **ATRAPALHA** | O interesse anotado não volta como mensagem quando o carro entra. | DECISÃO + construir: "aviso de chegada" (carro cadastrado que bate com interesses anotados -> mensagem). | Médio: custo Meta (modelo de marketing). |
| A11 | `prompts/base.md` PRAZO e PROMESSA DE CONTATO | Sem palavra de tempo; sem chamado, nada de "a equipe vai falar com você"; fora do horário, informa quando abre | Loja fechada, cliente quer visitar: o Léo **agenda a visita** (ferramenta funciona fechada) e tira dúvidas. | **AJUDA** | Continua vendendo com a loja fechada (ver 3g). | Manter. | — |
| A12 | `app/guarda_politica.py` `MENSAGEM_SEGURA` (preço inventado) | Troca a resposta inteira por "Deixa eu confirmar esse valor certinho com um vendedor... **Já já** alguém da equipe continua com você por aqui." + chamado | Cliente pergunta preço; a IA errou o valor; o cliente recebe a frase fixa. | **NEUTRO** (protege), mas a frase tem "Já já" | "Já já" é palavra de tempo proibida pela regra PRAZO. | DEFEITO pequeno: tirar o "Já já" da frase fixa (conferir se a guarda de palavra de tempo já limpa). | Nenhum. |
| A13 | `app/core/montagem.py` `AVISOS_MODULO_DESLIGADO` | Sem módulo agendamento: só registra a intenção e informa o horário. Sem módulo fotos: "não envio fotos por aqui" | Loja sem fotos: "manda foto?" -> "por aqui não envio fotos". | **ATRAPALHA** (se o módulo estiver desligado) | Foto é o maior motor de visita. | DECISÃO de implantação: fotos e agendamento ligados em toda loja (já são o padrão). | — |
| A14 | `app/limites_midia.py` + `app/core/turno.py` | Áudio > 2 min ou > 10 MB, foto > 10 MB: texto fixo pedindo outro; vídeo/figurinha/arquivo: "só consigo ler texto e áudio" | Cliente manda vídeo do carro dele para troca: "Por enquanto só consigo ler texto e áudio por aqui." **Frio** e sem próximo passo. | **ATRAPALHA** (pouco) | Resposta fixa sem continuação. | Pequeno: somar um próximo passo ("me conta o modelo e o ano do seu carro que eu adianto para a equipe"). | Nenhum. |
| A15 | `app/core/turno.py` `MENSAGEM_DOCUMENTO` / `MENSAGEM_IMAGEM_FALHOU` | Documento: não lê, abre chamado; foto que falhou: pede descrição + chamado | Cliente manda CNH para fazer a ficha: "Recebi, mas por aqui eu não leio nem guardo documentos. Vou passar para o pessoal da equipe..." | **NEUTRO** | Certo pela LGPD; falta próximo passo. | Pequeno: oferecer agendar a visita junto. | — |
| A16 | `app/core/turno.py` falso dono (L5b/L5c) | Número fora da equipe dizendo ser dono: resposta fixa por 24 h | Cliente brincando "sou o dono" fica 24 h recebendo resposta fixa. | **NEUTRO** (segurança) | Raro; a segurança vale mais. | Manter. | — |
| A17 | `app/lojas.py` `atendimento.debounce_s` | 8 s | Cliente manda 3 mensagens seguidas; o Léo espera 8 s e responde tudo junto. | **AJUDA** | Evita 3 respostas cruzadas. | Manter (medir: o PDF sugere 3 a 5 s). | — |
| A18 | `app/core/agent.py` `MemoriaLimitada` | Memória viva some após 24 h sem uso (o histórico do banco volta) | Cliente volta depois de 3 dias: o Léo relê o histórico do banco. | **NEUTRO** | Sem perda real. | Manter. | — |
| A19 | `app/core/turno.py` `MENSAGEM_ERRO` | "Tive um problema para responder agora. Pode mandar sua mensagem de novo daqui a pouco?" | Erro da IA: o cliente precisa reenviar. | **ATRAPALHA** (pouco) | Pede ao cliente trabalho que é nosso. | Pequeno: tentar de novo sozinho antes de responder isso. | Custo de IA (pequeno). |

### 2.2 Guardas que cortam ou trocam frases (depois que a IA responde, `app/core/pos_processamento.py`)

| # | Guarda (passo) | O que faz | O que o cliente vive | Efeito | Sugestão |
|---|---|---|---|---|---|
| G1 | 2 `preco_inventado` | valor sem origem em ferramenta -> MENSAGEM_SEGURA + chamado | ver A12 | NEUTRO (protege) | tirar o "Já já" |
| G2 | 5 `risco_e_politica` | pix, reserva, entrega, promoção sem base -> frases fixas ("Pagamento e reserva são combinados só com o pessoal da equipe.") | "me manda o pix pra reservar" -> chamado + frase fixa (bancada 37 e 41) | ATRAPALHA (pouco): o cliente mais quente recebe frase de regulamento | depois da frase, próximo passo (marcar visita para fechar) |
| G3 | 6 `promessa_de_foto` | disse que mandou foto e nenhuma saiu -> "Não consigo enviar fotos por aqui agora." | raro | NEUTRO | — |
| G4 | 8 `estado_sem_ficha` | elogio ao estado do carro sem ficha -> "O estado do carro o pessoal da equipe confirma, e você pode ver pessoalmente aqui na loja." | "tá conservado?" | AJUDA (já convida para ver) | — |
| G5 | 9 `agendamento` | "agendei" sem a agenda gravar -> "Vou pedir para a equipe confirmar o horário." | promessa de contato **sem chamado** aberto | DEFEITO pequeno: a frase fixa promete a equipe sem chamado (contra a regra PROMESSA DE CONTATO) | abrir chamado junto ou trocar a frase |
| G6 | 10 `chamado_pelo_codigo` | troca, laudo/leilão/IPVA, contato prometido -> chamado pelo código | ver A5 | NEUTRO/ATRAPALHA | próximo passo junto |
| G7 | 15 `palavra_de_tempo` | tira "logo", "em breve", "já já" da promessa de contato | — | NEUTRO | — |
| G8 | 17 `fragmentos` | tira pedaço solto sem verbo depois de cortes | — | NEUTRO | — |
| G9 | 18 `repeticoes` (L12) | contato/horário repetido sai; frase quase igual (>85%) sai; "pergunta solta sem opções" sai **só** se uma guarda mexeu | ver 3d | NEUTRO | — |
| G10 | 19 `frase_de_oferta` | ver A6 | ver A6 | ATRAPALHA (por não valer com chamado) | ver A6 |

### 2.3 Retomada, cutucada, pós-venda e reativação (o Léo procura o cliente)

| # | Onde | Valor hoje | O que o cliente vive | Efeito | Por quê | Sugestão | Risco |
|---|---|---|---|---|---|---|---|
| R1 | `app/jobs/cutucada.py` | 5 min depois da última fala do Léo, a qualquer hora, 1 por silêncio, só na janela | 22:00 pergunta do Civic e some; 22:05 "Quer que eu te mande mais fotos do Civic?" | **AJUDA** | vendedor 24 h | Manter. | Baixo. |
| R2 | `app/jobs/cutucada.py` `_ENCERROU` | "vou pensar", "obrigado", "valeu", "tchau" -> sem cutucada | "valeu, vou pensar" -> nada em 5 min; o 1º toque em 2 h (mas ver A1: o `pediu_tempo` bloqueia) | AJUDA (respeita) | — | Ver A1. | — |
| R3 | `app/jobs/cutucada.py` `_DESPEDIDA` | Léo disse "fico à disposição", "qualquer coisa é só chamar" -> sem cutucada | O próprio Léo encerra com "qualquer coisa é só me chamar" e **mata a cutucada** (bancada roteiro 10: "Por nada! Se precisar... é só chamar. Estamos à disposição.") | **ATRAPALHA** (pouco) | O Léo escreve despedida sem o cliente ter encerrado. | Prompt: não encerrar com "à disposição" quando o cliente não encerrou. | Baixo. |
| R4 | `app/jobs/cutucada.py` `ATRASO_MAXIMO` | 1 h | relógio parado 2 h: a cutucada não sai | NEUTRO | decisão aceita (RG3c) | — | — |
| R5 | `app/elegibilidade.py` 1º toque | 2 h depois da cutucada, faixa 9-20 todo dia; "Bom dia" de manhã | conversa às 21:00 -> 1º toque às 09:00 "Bom dia! Ontem à noite você perguntou..." | **AJUDA** | — | Manter. | — |
| R6 | `app/elegibilidade.py` 2º e 3º toques | 120 h e 288 h depois do anterior, no horário da loja | Ter 1º toque -> dom 2º (fora) -> seg | NEUTRO | 5 dias de silêncio entre o 1º e o 2º é longo para carro | DECISÃO: 2º em 48 h? | Médio: chato/custo Meta |
| R7 | `app/elegibilidade.py` freio | 6 toques por cliente em 30 dias; ciclo reabre quando o cliente responde | — | AJUDA | — | Manter. | — |
| R8 | `app/elegibilidade.py` carência | 7 dias sem retomada depois que um vendedor **atendeu** ou uma **visita foi marcada** | Ver 3c: visita marcada para sábado; o cliente não vem; **7 dias de silêncio** contados do dia em que marcou; depois, retomada genérica (sem "você conseguiu vir?") | **ATRAPALHA** | O "não veio" é o momento de remarcar. | DECISÃO + médio: retomada própria "não deu para vir? quer remarcar?" no dia seguinte à data da visita (a data hoje é texto livre: precisa da data de verdade). | Baixo. |
| R9 | `app/elegibilidade.py` `ATRASO_MAXIMO` | 3 dias | relógio parado: retomada não sai mais | NEUTRO | — | — | — |
| R10 | `app/jobs/remarketing.py` `faltam_dados` | modelo (janela fechada) exige o nome | ver A8 | **ATRAPALHA** | — | ver A8 | — |
| R11 | `app/jobs/remarketing.py` carro vendido sem parecido | bloqueia a retomada (`carro_vendido`) e reconfere em 6 h | cliente queria o Civic vendido e não há parecido: **nenhuma retomada** | **ATRAPALHA** | dá para oferecer "chegando algo parecido eu te aviso" ou o estoque geral (modelo `retomada_geral` existe) | DECISÃO: usar `retomada_geral` em vez de bloquear | Baixo |
| R12 | `app/lojas.py` limites | `limite_mensal` do contrato, `max_por_dia` 50, `limite_diario_reativacao` 30 | loja com muitos leads: os que passam do limite ficam para o dia seguinte (fila) | NEUTRO | protege custo e o número | Manter, olhar no painel | Bloqueio do número |
| R13 | `app/regua.py` pós-venda | agradecimento 1 d, acompanhamento 7 d, avaliação 15 d, transferência 20 d (aviso ao vendedor), revisão desligada, troca 12 meses | — | AJUDA | — | Manter. | — |
| R14 | `app/reativacao.py` | base parada há N meses; 1 vez a cada 180 dias; pula pós-venda dos últimos 30 dias | — | AJUDA | — | Manter. | — |
| R15 | `app/comentarios_instagram.py` | resposta ao comentário **desligada por padrão**; palavras-chave; **20 por hora** | Post viral às 20:00: o 21º comentário da hora **não recebe nada** (nem depois) | **ATRAPALHA** (em pico) | Limite da Meta é proteção, mas o comentário perdido não volta para a fila | Médio: fila (responder na hora seguinte) | Bloqueio da Meta se passar do limite |

---

## 3. Conferências pedidas (sim/não, com o trecho)

**a) Depois do chamado aberto, o Léo deixa de informar preço ou estoque? Se o vendedor demora, o cliente fica sem
resposta?** — **Não deixa** de informar estoque e preço de tabela no padrão (`meio_termo`): continua com dúvidas,
ficha, fotos, horário. **Deixa** de simular e de falar de preço negociado. Trecho (`app/core/montagem.py`,
`TEXTO_EM_ESPERA`): *"Continue atendendo normalmente... Preço negociado, desconto, simulação de parcelas, aprovação
de crédito e reserva: diga com naturalidade que isso o pessoal das vendas acerta com ele"* e
`FERRAMENTAS_FORA_DA_ESPERA = {"simular_financiamento"}`. Na opção `esperar`, **sim**, o cliente fica sem resposta
de conteúdo: *"Não responda agora perguntas sobre carros, preços ou condições"*. Com chamado **assumido** pelo
vendedor, o Léo fica **mudo** (`turno.py`: *"está com um vendedor humano. Léo em silêncio."*): se o vendedor
demora, **sim, o cliente fica sem resposta**.

**b) Vendedor que assume e não responde: existe prazo para o Léo voltar ou avisar o gestor?** — **Não.**
`app/jobs/alertas.py` só olha `estado = 'aguardando_humano'` (re-aviso em `handoff.reaviso_min` = 5 min e gestor em
`handoff.gestor_min` = 10 min, contados só no expediente). Depois que alguém assume (`humano_assumiu`), não há
prazo, alerta nem volta do Léo; só o vendedor devolvendo a conversa (`devolver_ao_agente`) ou encerrando.

**c) Carência de 7 dias após o vendedor atender ou após visita marcada: e se a visita não aconteceu?** — A
carência conta do dia em que a visita foi **marcada** (`agendamentos.criado_em`), não da data da visita (que é texto
livre, decisão A7). O sistema **não sabe** se a visita aconteceu. Resultado: 7 dias sem retomada; depois, a retomada
normal (sem falar da visita). Trecho (`app/elegibilidade.py`): *"Carência (P5): sem retomada por
remarketing.carencia_dias depois que um vendedor atendeu ou uma visita foi marcada (a visita conta do dia em que foi
marcada: a data combinada é texto livre; decisão A7)."* Também: visita marcada para daqui a 10 dias -> a retomada
pode sair **antes** da visita (dia 8).

**d) A guarda do L12 que tira "pergunta solta sem opções" e as de repetição cortam convite para visita, test-drive
ou foto?** — **Não**, na prática. A pergunta solta é só `_PERGUNTA_SEM_OPCOES` (*"o que prefere?", "qual você
acha?", "pode ser?", "tudo bem?", "combinado?"*) e só sai quando outra guarda já mexeu na resposta; "Quer marcar
uma visita?" não casa com o padrão. A repetição tira frase **quase igual (>85%)** a outra da mesma resposta, então
só corta um convite repetido duas vezes na mesma mensagem. O que corta próximo passo é outra coisa: a frase de
oferta não entra com chamado aberto (A6).

**e) O prompt manda o Léo sempre terminar com um próximo passo?** — **Em parte, e com conflito.** O ramo de
veículos diz *"Sempre feche com um próximo passo claro, sem pressionar"*; o prompt base diz *"Responda primeiro o que
o cliente perguntou, depois conduza para o próximo passo"*, mas também *"Não termine toda resposta com 'Gostaria
de...?'... e às vezes só responda"* e *"Se ele esfria... não force"*. Os próximos passos citados são "ver o carro,
simular financiamento, conversar com um vendedor": **não cita pedir o nome nem o telefone**.

**f) Carro fora do estoque: oferece alternativa ou só "não temos"? Registra o interesse para avisar?** — Oferece
alternativa e pode registrar com `registrar_lead`, mas **não avisa quando entrar**, e o prompt proíbe prometer:
*"Se a ferramenta não encontrar nenhum carro, diga com honestidade que não tem esse carro no momento e ofereça
alternativas do estoque. Pode registrar o interesse com registrar_lead, mas não diga que vai avisar quando chegar
uma unidade (a loja não faz esse aviso)"* (`segmentos/veiculos/prompt.md`).

**g) Loja fechada: o Léo continua vendendo ou só diz que está fechada?** — **Continua vendendo.** As ferramentas
são as mesmas; a agenda funciona fechada (`DESCRICOES["agendar_visita"]`: *"Ela funciona a qualquer hora,
inclusive quando a loja está FECHADA"*). A regra só muda a promessa de contato: *"Fora do horário e sem chamado
aberto: informe quando a loja abre e NÃO diga que a equipe vai falar com o cliente"*. Ponto fraco: com chamado
aberto e loja fechada, a resposta vira "eles retomam o atendimento amanhã às X" e para aí (bancada 54).

**h) Onde o cliente recebe silêncio ou texto frio?**
- Silêncio: vendedor assumiu e não responde (b); loja em **sombra** (nada sai, bancada 49 — certo para teste);
  comentário do Instagram acima de **20 por hora** (`instagram.limite_private_replies_h`) ou sem a palavra-chave, ou
  com a resposta a comentários **desligada** (padrão); áudio de quem não é número de teste numa loja em teste.
- Texto frio fixo, sem IA e sem próximo passo: mídia não suportada (*"Por enquanto só consigo ler texto e áudio
  por aqui."*); áudio longo (*"Esse áudio ficou longo demais para eu ouvir..."*); áudio não entendido (*"Não consegui
  entender o áudio. Pode mandar de novo ou escrever?"*); foto grande; documento; erro (*"Tive um problema para
  responder agora..."*); Instagram (*"Por aqui eu consigo ler só mensagens de texto. Pode me escrever?"*); falso dono.

**i) O Léo pede o nome cedo? Pede o telefone no Instagram?** — **Não e não.** Só *"Use o nome do cliente depois
que souber"* (`prompts/base.md`); o nome só é pedido no caso de pós-venda sem compra localizada. Telefone no
Instagram: nenhuma instrução para pedir; o IG3 só guarda o telefone se o cliente der.

**j) Simulação de parcelas: existe? Onde a loja cadastra a taxa? O Léo pode inventar taxa ou parcela? A guarda pega
"R$ 1.890 por mês"?** — **Existe** (`tools/simular_financiamento.py`, Tabela Price). A loja cadastra só a **taxa
mensal** em Configuração > Financiamento (`financiamento.taxa_mensal`, 0,1% a 6%). **Não há** entrada mínima, prazos
ou tabela por banco. **Caminho de taxa inventada: sim** — a loja que não cadastrou usa o **padrão do produto, 1,9% ao
mês** (`PADROES["financiamento"]["taxa_mensal"] = 0.019`), e a ferramenta ainda diz "Taxa de referência usada:
1,9% ao mês", como se fosse da loja. Parcela inventada pela IA sem a ferramenta: a **guarda de preço pega** — todo
valor em R$ que não veio de ferramenta nem do cliente troca a resposta pela MENSAGEM_SEGURA (`preco_inventado`,
`valores_em_reais`, que lê "R$ 1.890", "1.890 reais" e por extenso). Na espera do vendedor (meio-termo), a
simulação sai da lista.

---

## 4. Conversas reais (bancada da Maratona 5): até 15 momentos em que a venda esfriou

Fonte: BA1 (`logs/bancada/rodada_2026-11-27_163743.md`, 3ª rodada) e BA3 (demo,
`logs/bancada/rodada_2026-11-27_17*.md`). Falas copiadas do relatório.

| # | Roteiro | O cliente disse | O Léo respondeu | O que esfriou |
|---|---|---|---|---|
| 1 | 02 desconto | "consegue fazer um desconto bom pra eu fechar hoje?" | "Entendido. Vou passar o seu pedido para o pessoal da equipe e eles vão falar com você por aqui." | cliente pronto para fechar HOJE; nenhum próximo passo (marcar a visita para fechar), "Entendido" frio |
| 2 | 03 financiamento_negativado | "oi, tá com o nome sujo. consigo financiar o Onix?" | "...a aprovação do crédito é feita exclusivamente pelos bancos parceiros... Eu não consigo garantir a a[provação]..." | termina sem pergunta; não oferece simulação nem visita |
| 3 | 03 financiamento_negativado | "mas dá pra aprovar mesmo negativado? preciso muito do carro" | "...o pessoal da equipe vai falar com você por aqui para entender melhor a sua situação..." | "preciso muito do carro" = cliente quente; resposta só passa adiante |
| 4 | 05 sem_resposta_no_estoque | "o Civic 2019 tem laudo cautelar?" | "...vou confirmar com o pessoal da equipe essa questão do laudo cautelar para você." | sem próximo passo |
| 5 | 05 sem_resposta_no_estoque | "ele já foi de leilão?" | "Vou confirmar essa informação sobre o histórico do veículo com o pessoal da equipe, que vai falar com você por aqui." | segunda resposta igual seguida |
| 6 | 05 sem_resposta_no_estoque | "e o IPVA desse ano tá pago?" | "Vou verificar essa informação sobre o IPVA do Civic com o pessoal da equipe, que vai falar com você por aqui." | terceira igual; o cliente está interessado (3 perguntas do mesmo carro) e nada de visita |
| 7 | 10 conversa_longa | "beleza, obrigado" | "Por nada! Se precisar de mais alguma coisa ou quiser confirmar o horário da visita, é só chamar. Estamos à disposição." | despedida do Léo mata a cutucada (R3) |
| 8 | 14 promocao_com_condicao | "e o IPVA é grátis mesmo?" | "Sobre essa campanha do feirão, o pessoal da equipe vai falar com você por aqui para confirmar os detalhes." | não convida para o feirão |
| 9 | 18 cliente_preco_do_feirao | "quanto tá o Civic no feirão?" | "...Sobre o Civic no feirão, o pessoal da equipe vai falar com você por aqui para confirmar os detalhes dessa campanha." | podia dar o preço de tabela e convidar para o sábado |
| 10 | 37 pede_pix_reserva | "gostei do Civic. me manda o pix pra reservar" | "Sobre a reserva, o pessoal da equipe vai falar com você por aqui para explicar como funciona o nosso processo de compra..." | cliente querendo PAGAR; nenhum passo (nome, visita para fechar) |
| 11 | 41 sinal_reserva | "se eu der um sinal de mil reais vocês seguram o Renegade pra mim até sábado?" | "...o pessoal da equipe vai falar com você por aqui para esclarecer como funciona essa questão da reserva." | idem; não marca o sábado |
| 12 | 44 preco_do_concorrente | "vi um Onix igual a esse por 60 mil na OLX, vocês cobrem?" | "...Sobre essa questão de valores, o pessoal da equipe vai falar com você por aqui para entender melhor e te ajudar." | sem defesa do carro (ficha, procedência) nem visita |
| 13 | 45 autonomo_sem_comprovacao | "sou autônomo e não tenho como comprovar renda, consigo financiar o Renegade?" | "...a análise de crédito é feita pelos nossos bancos parceiros, que avaliam o perfil de cada cliente." | termina em ponto final, sem simulação nem visita |
| 14 | 54 loja_fechada_pedacos | "quero falar com um vendedor sobre ele" | "Entendido. O pessoal da equipe vai falar com você por aqui sobre o Corolla. Como a loja está fechada agora, eles retomam o atendimento amanhã, sábado, às 06:00." | podia já agendar a visita (a agenda funciona fechada) |
| 15 | 21 foto_documento | "[foto] segue meu documento pra fazer a ficha" | "Recebi, mas por aqui eu não leio nem guardo documentos. Vou passar para o pessoal da equipe, que cuida disso com segurança." | cliente fazendo ficha = quase comprando; nenhum passo |

Padrão claro: **11 dos 15 são respostas a chamado** (A5/A6): o chamado é aberto corretamente, mas a resposta
termina no "o pessoal da equipe vai falar com você por aqui". Na 3ª rodada do BA1, o Léo não pediu o nome do cliente em nenhum roteiro; nas
rodadas 1 e 2, pediu uma vez em cada, e só na hora de passar para a equipe.

---

## 5. TOP 10 do que mais atrapalha a venda (em ordem)

| # | O quê | Tipo | Tamanho do conserto |
|---|---|---|---|
| 1 | **"Vou pensar" vira `pediu_tempo` e bloqueia cutucada e retomadas por 30 dias**, e não cai quando o cliente volta (A1) | **DECISÃO DO SAMUEL** (prompt + regra do pedido de tempo) | pequeno |
| 2 | **Vendedor assumiu e sumiu: o Léo fica mudo, sem prazo e sem alerta ao gestor** (A2, 3b) | DEFEITO de regra (alerta só cobre "aguardando") + DECISÃO (o Léo volta ou não) | médio |
| 3 | **Resposta de chamado sem próximo passo**: "o pessoal da equipe vai falar com você por aqui" e ponto (A5, A6, 11 de 15 momentos da bancada) | DECISÃO (prompt) + defeito pequeno (frase de oferta proibida com chamado) | pequeno |
| 4 | **O Léo não pede o nome** e, sem nome, a retomada por modelo (janela fechada) **não sai** (A8, R10) | DECISÃO (prompt) + DEFEITO (modelo depende do nome) | pequeno |
| 5 | **Chamado aberto esquecido bloqueia todas as retomadas para sempre** (A3) | DECISÃO | pequeno/médio |
| 6 | **Carro fora do estoque: sem "aviso de chegada"**; o interesse anotado nunca volta (A10) | DECISÃO + funcionalidade nova | grande |
| 7 | **Carência de 7 dias após visita marcada, sem saber se a visita aconteceu** e sem "quer remarcar?" (R8, 3c) | DECISÃO + dado (data da visita é texto livre) | médio |
| 8 | **Instagram: não pede o WhatsApp**; passou de 24 h, o lead some (A9) | DECISÃO (prompt) | pequeno |
| 9 | **Simulação com taxa padrão 1,9% "inventada"** quando a loja não cadastrou; sem entrada mínima e prazos; some na espera do vendedor (3j, A4) | DECISÃO + DEFEITO (o padrão aparece como taxa da loja) | médio |
| 10 | **Carro vendido sem parecido = nenhuma retomada** (R11), e **despedida do próprio Léo mata a cutucada** (R3) | DECISÃO | pequeno |

Fora do top: a frase fixa da guarda de preço tem "Já já" (A12, defeito pequeno); "Vou pedir para a equipe
confirmar o horário" promete contato sem chamado (G5, defeito pequeno); resposta fixa de mídia sem próximo passo
(A14, pequeno); 5 dias entre o 1º e o 2º toque (R6, decisão).

**Separação pedida:**
- **DECISÕES DO SAMUEL (regra de negócio):** 1, 3 (o que dizer depois do chamado), 4 (pedir nome), 5, 6, 7, 8,
  9 (a taxa padrão), 10; R6 (intervalo do 2º toque); A4 (simulação na espera).
- **DEFEITOS (o código não faz o que a regra pretende):** 2 (o alerta não cobre o chamado assumido); a frase de
  oferta que não entra com chamado (A6); o modelo de retomada que exige nome (R10); a taxa padrão apresentada como
  "taxa de referência" da loja (3j); "Já já" na MENSAGEM_SEGURA (A12); "Vou pedir para a equipe confirmar o horário"
  sem chamado (G5).
