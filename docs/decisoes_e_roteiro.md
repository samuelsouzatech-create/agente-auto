# Decisões e roteiro do projeto Léo

Data: 23/11/2026 (texto do Samuel com o analista; o índice e o "Registro de mudanças" foram
acrescentados no PG0 da Maratona Postgres, sem mudar o texto original).

Memória oficial das decisões. Antes de qualquer bloco, leia este arquivo. Se o seu trabalho
contradizer uma decisão daqui, PARE e avise o Samuel.

## Índice
1. Hospedagem e Docker: Docker com tudo num "docker compose"; Hostinger em São Paulo, fotos no Cloudflare R2.
2. Banco de dados: PostgreSQL antes da primeira loja real, com a memória das conversas; Chroma por enquanto.
3. Arquitetura e multissegmentos: monólito modular; o pacote de ramo só quando o segundo segmento for real.
4. Engenharia: faltam testes automáticos no GitHub (CI) e alerta quando algo cai.
5. Segurança: camadas (servidor, HTTPS, criptografia, login, tranca por loja no banco), LGPD e revisão OWASP.
6. A ordem: Fotos → PostgreSQL → Docker → Segurança e práticas → Servidor → Pacote de ramo.
7. Recapitulação do plano mestre: o que foi feito, o que falta (E2-1, E2-4, aposentar o Streamlit do
   cliente, teste ponta a ponta, e-mail de senha) e o caminho até a primeira loja (técnico e de negócio).

---

 "Resposta curta: os quatro pontos que você levantou precisam de atenção antes de vender. Nenhum deles exige jogar o projeto fora. São três mudanças de estrutura, que viram blocos de trabalho:

Banco: a troca para PostgreSQL não foi feita e precisa ser feita antes da primeira loja real, não só quando passarmos de 10 lojas.
Docker: seguir com ele é a decisão certa.
Segmentos: a base é boa, mas o "cérebro" ficou com muita coisa de carro. Isso se separa quando o segundo ramo chegar.
O resto do projeto está bem encaminhado.

O que conferi
Li o arquivo do banco inteiro (banco.py) e o README, na main. Antes já tinha lido o cérebro do Léo e o arquivo de segmentos.

Não verifiquei duas coisas:

se o projeto tem um arquivo Docker próprio. O README só menciona o Redis rodando em Docker;
se existe teste automático rodando no GitHub a cada envio.
1. Hospedagem e Docker
O Docker é como uma marmita fechada. Cada peça do Léo vai numa caixa com tudo o que precisa para funcionar. A mesma caixa roda no seu computador e em qualquer servidor. Para o Léo, isso é ainda mais útil, porque ele tem várias peças rodando juntas:

a porta que recebe as mensagens do WhatsApp;
a API do painel;
o relógio das retomadas e do pós-venda;
o Redis;
o banco;
o painel em React;
o "porteiro" que cuida do HTTPS.
Com o Docker, o servidor só precisa saber abrir as caixas. Trocar de empresa de hospedagem vira questão de horas, não de semanas. Decisão: seguimos com Docker, com todas as peças descritas num arquivo só (o "docker compose").

As opções que fazem sentido para o nosso caso:

Opção	Onde fica	Preço aproximado	Para nós
Hostinger VPS KVM 2 (4 GB)	tem data center em São Paulo Source	R$ 42,99/mês na promoção, R$ 108,99 na renovação Source	melhor custo com servidor no Brasil
Magalu Cloud	Brasil, cobrança em reais	não achei o preço exato Source	boa para LGPD, mas é nova no mercado
Hetzner	Europa e EUA	a partir de € 5,49/mês, depois do aumento de junho de 2026 Source	barata, mas longe e com dados fora do país
DigitalOcean / AWS Lightsail	EUA (a AWS tem São Paulo, com tabela de preço própria)	cerca de US$ 24/mês por 4 GB Source	mais maduras, custam 2 a 3 vezes mais
Minha recomendação: Hostinger em São Paulo para começar, com as fotos no Cloudflare R2. No Brasil, o Léo responde mais rápido e os dados dos clientes ficam no país, e isso ajuda na conversa sobre LGPD com o lojista.

Dois cuidados. Primeiro, faça a conta pelo preço de renovação, não pela promoção. Segundo, há reclamações de clientes sobre a localização real dos servidores da Hostinger Source. Por isso, o primeiro passo do bloco é medir de onde o servidor responde de fato. E como tudo vai estar no Docker, se a Hostinger decepcionar, a mudança é rápida.

2. Banco de dados
Hoje o banco é SQLite: um arquivo único, o loja.db, com 20 migrações numeradas escritas no "jeito SQLite" Source. A troca para PostgreSQL nunca foi feita. Além disso:

a memória das conversas do Léo fica na memória do programa. O próprio código anota que, em produção, ela vai para o PostgreSQL;
a base de conhecimento (o RAG) fica em outro arquivo, o do Chroma.
O SQLite funcionou muito bem para construir e testar, mas não serve para produção, por três motivos:

Várias peças escrevendo no mesmo arquivo. O webhook, a API e o relógio escrevem ao mesmo tempo. O ajuste da Maratona 3 alivia isso, mas o SQLite foi feito para um programa por vez.
Backup e recuperação. O PostgreSQL tem cópia contínua e permite voltar o banco para um minuto exato do passado. No SQLite, isso tudo seria feito à mão.
Segurança por loja. O PostgreSQL tem um recurso que tranca cada linha por loja dentro do próprio banco. Mesmo que um código novo esqueça o filtro de loja, o banco recusa mostrar dados de outra loja. É uma segunda tranca, além da catraca que já temos nos testes.
Decisão: migrar para PostgreSQL antes da primeira loja real. É um bloco médio para grande. As migrações usam comandos que só o SQLite entende, e existe uma função de busca sem acento feita dentro dele. Os mais de 2.800 testes são a nossa rede de segurança: a troca está pronta quando todos passarem rodando no PostgreSQL. A memória das conversas vai junto para o PostgreSQL.

O Chroma pode continuar por enquanto. Mais tarde, o próprio PostgreSQL pode guardar a base de conhecimento (com uma extensão chamada pgvector), e assim fica uma peça a menos para cuidar.

3. Arquitetura e multissegmentos
Hoje o Léo é o que se chama de monólito modular: um programa só, organizado em partes bem separadas. Para o nosso tamanho, esse é o desenho certo. Separar em vários programas pequenos, os "microsserviços", só traria custo e complicação agora. Empresas bem maiores que a nossa trabalham assim.

O que precisa mudar, quando chegar a hora, é o que fica no motor e o que fica no ramo:

O motor, que serve para qualquer ramo: canais, conversa, chamado ao humano, painel, login, retomadas, pós-venda, custos e a trava de não inventar.
O pacote do ramo, uma pasta para cada segmento: a personalidade, as ferramentas, as travas próprias e as conversas de teste da bancada.
Hoje muita coisa de carro está no motor: as travas de estado do carro, de valor da troca e de categoria (SUV, sedã). O banco também é de carro. O estoque tem km e câmbio, e a venda aponta para um veículo.

Cada ramo vai pedir uma coisa diferente:

Imobiliária: um "catálogo" de imóveis no lugar do estoque.
Clínica: não tem estoque, tem agenda.
Consórcio: tem cotas e simulação.
Decisão: isso não se faz agora. Quando o segundo ramo for real, o primeiro bloco dele será exatamente esse: mover as travas de carro para o pacote de veículos e trocar "estoque" por um conceito de "catálogo" que cada ramo preenche do seu jeito. Faz sentido fazer isso com um ramo real na mão, porque desenhar para um ramo imaginário costuma errar.

4. Engenharia: está correto e escalável?
O que está bem feito, de nível profissional:

testes automáticos em grande quantidade;
a catraca que impede código de cair na loja errada;
a API escrita a partir de um contrato;
as migrações versionadas;
as regras importantes travadas no código, e não só na instrução da IA;
a tela separada da regra de negócio.
Para escalar, faltam três mudanças de estrutura: o PostgreSQL, o Docker com o servidor, e o pacote de ramo, que vem mais tarde.

Também faltam duas práticas:

Testes rodando sozinhos no GitHub a cada envio (o chamado CI). Hoje quem roda é o Claude Code ou você. Com isso, nenhum código quebrado entra sem alguém perceber.
Alerta automático quando algo cai. Se o Léo parar às 3 da manhã, você recebe um aviso antes de o lojista reclamar.
5. Segurança
Pense numa loja de verdade. A segurança vem em camadas, como portão, porta, cofre e câmera. Nenhuma camada sozinha basta.

O portão (o servidor):

Só a porta do HTTPS fica aberta para a internet.
O banco e o Redis nunca ficam expostos, só as peças internas falam com eles.
O acesso de administração ao servidor é feito por chave digital, não por senha.
Um bloqueador automático barra quem tenta entrar à força.
O caminho (criptografia em trânsito): tudo passa por HTTPS. Quem estiver "escutando" a rede vê só embaralhado. Isso vale para o painel, o webhook e as fotos.

O cofre (criptografia em repouso):

O disco do servidor e os backups ficam criptografados.
Os backups vão para outro lugar, fora do servidor.
O token do WhatsApp de cada loja é guardado criptografado.
As chaves (senhas): aqui o projeto já está certo. Li no banco que a senha nunca é guardada como texto, só a versão embaralhada, que não tem volta. O mesmo vale para as sessões, os links do vendedor e os links de senha Source.

Uma diferença ajuda a entender esses termos. A criptografia é um cadeado com chave: quem tem a chave abre. O hash, usado nas senhas, é como moer a senha: não tem volta, só dá para comparar.

Quem entra:

login por pessoa;
papel de cada um;
isolamento por loja, que já é testado;
a tranca por loja do PostgreSQL, como segunda barreira.
O risco próprio de IA: alguém conversar com o Léo para arrancar dados de outro cliente. Isso já está bem protegido. A IA não escolhe de qual loja nem de qual cliente busca os dados, o código carimba isso.

LGPD:

guardar só o necessário;
apagar o que vence (a sombra já apaga depois de 30 dias);
respeitar o "não quero mais contato", que já existe;
um contrato com o lojista dizendo quem é responsável por quê.
Esse contrato é para um advogado revisar. Eu não sou advogado.

Antes de lançar: uma revisão de segurança dedicada, testando como um invasor testaria. Pode ser um bloco do Claude Code seguindo uma lista conhecida de ataques comuns a sites, a OWASP. Quando houver dinheiro, vale contratar alguém de fora para isso.

A ordem que eu decido
Maratona Fotos, que já está pronta para rodar.
PostgreSQL, com a memória das conversas e todos os testes passando nele.
Docker no seu computador: todas as peças subindo com um comando só, com o porteiro do HTTPS.
Segurança e práticas: os testes automáticos no GitHub, os alertas, o token criptografado, a tranca por loja no banco e a revisão de segurança.
Servidor de verdade: contratar, publicar, fazer o teste de carga com 10 lojas e rodar as 2 bancadas que faltam, já com crédito do Gemini.
Pacote de ramo, quando o segundo segmento existir.
Cada etapa usa a anterior. O Docker já sobe com o PostgreSQL, e a segurança é aplicada sobre o desenho final. Quando a Maratona Fotos voltar e for aprovada, eu monto o pedido do bloco do PostgreSQL.





CLAUDE.md
5.09 KB
estado_do_projeto_2026-11-16.md
6.71 KB
Plano Mestre de Execução — Léo painéis, pendências da Etapa 2, Etapas 3 e 4.md
69.02 KB
Antes de vc aprovar a maratona de fotos e montar  o pedido do bloco do PostgreSQL, vamos recaptular onde estamos o que tinhamos a fazer e como esses novos blocos se encaixam com tudo aquilo que ainda temos que implementar...
Análise e Pré-processamento de Documento
https://www.genspark.ai/api/files/s/5KaRY5Px
Visualizar
Buscar e Responder do Documento
O que diz a parte final do documento: Fase 8 (demo), Etapa 4, Etapa 5, seção 16, seção 17 (numeração de migrações), marcos e trilha sem código? Liste cada bloco e o que falta. (+3)
Visualizar
Resumo: o plano mestre de 1º/11 está quase todo cumprido, e fizemos bastante coisa além dele, principalmente a Fase Cérebro. Para a primeira loja real faltam três frentes, que andam juntas:

Técnica: fotos, PostgreSQL, Docker, segurança e servidor.
Produto: ensaiar a demo e fechar algumas pontas soltas do plano.
Negócio, que é sua: MEI, Meta, contrato e preço.
A frente de negócio é a que mais demora, porque a verificação da Meta leva semanas.

Montei este resumo a partir dos três arquivos que você mandou e do que fizemos nesta conversa. Uma ressalva: a ferramenta não conseguiu ler o fim do plano mestre, cerca de 6 mil letras. A parte da Etapa 5 e a seção 17, com a numeração oficial das migrações, não apareceram para mim.

1. O plano mestre: o que já foi feito
Fase do plano	O que era	Situação
0 a 2	limpar o código, segurança, login, "loja em teste"	feito
3	painel do operador em Streamlit	feito
4	testes com o Gemini real	feito, e depois ampliado pela Fase Cérebro
5	contrato e API do painel do cliente	feito
6	painel do cliente em React	feito: versão 1 na main e a 1.1 esperando merge
7	Instagram	não começou, depende do MEI e da Meta
8	demo	construída; falta o ensaio, que precisa de crédito do Gemini
2. O que fizemos fora do plano
A Fase Cérebro inteira, com a bancada de conversas e mais de 2.800 testes.
Áudio do cliente.
Leitura de foto do cliente.
Recados da equipe para o Léo.
Regra dos emojis.
Limites de tamanho de mídia.
Modo sombra: construído e guardado, sem uso por enquanto.
A demo no painel novo.
3. O que ainda falta do plano
Limite diário da reativação (bloco E2-1). Ele impede que uma base importada dispare centenas de mensagens num dia só e queime o número da loja. Não sei se foi feito. Decisão: o Claude Code confere no próximo bloco e, se não existir, constrói. Ele precisa estar pronto antes do primeiro envio real.
Revisão da régua e do job de envio (E2-4). Era tarefa do analista e ninguém fez. Decisão: eu faço antes do primeiro envio real.
Aposentar o painel Streamlit do cliente. É o último critério do painel novo. Decisão: sai junto com a etapa do Docker, porque não vale empacotar uma peça que vai ser jogada fora. O painel do operador continua em Streamlit.
Teste de ponta a ponta com canal de verdade (bot real, Redis e IA juntos). O estado do projeto de 16/11 marca isso como nunca feito. Decisão: entra na etapa do servidor, numa loja fictícia, pelo Telegram.
E-mail para o link de senha. Hoje o link sai no terminal. Para o piloto, você mesmo pode redefinir a senha do lojista. O e-mail entra na etapa de segurança.
Demo:
o ensaio e o vídeo de reserva ficam para quando houver crédito;
a proposta de uma página e a ficha de perguntas da reunião, não sei se existem.
Contrato com o lojista, incluindo LGPD e o consentimento da base importada. Isso é com advogado.
4. Decisões antigas que mudaram
Os documentos que o Claude Code lê antes de cada bloco ficaram para trás:

O plano dizia fotos só por endereço de internet. Agora é envio pelo painel, com depósito próprio.
O plano é todo em SQLite e não fala de Docker nem de hospedagem. Agora vamos para PostgreSQL, com Docker.
O CLAUDE.md diz "18 é do Instagram, 19 dos recados". Hoje a 21 está reservada ao Instagram e a 22 já foi usada. Isso é perigoso: o Claude Code pode criar uma migração com o número errado.
O plano e o estado do projeto dizem que a tela seria feita por uma "plataforma". Quem fez foi o Claude Code.
Decisão: o primeiro passo do bloco do PostgreSQL será atualizar o CLAUDE.md, escrever um estado do projeto novo e anotar no plano mestre as decisões que mudaram. É pequeno, e evita que o Claude Code trabalhe com regras velhas.

5. O caminho até a primeira loja
Na frente técnica, em ordem:

Maratona Fotos. Esperando a minha validação.

PostgreSQL, junto com a atualização dos documentos e a conferência do limite diário da reativação.

Docker no seu computador. Todas as peças sobem com um comando, e o Streamlit do cliente é aposentado.

Segurança e práticas:

testes rodando sozinhos no GitHub;
alertas;
token criptografado;
tranca por loja no banco;
e-mail de senha;
revisão de segurança.
Eu faço, em paralelo, a revisão da régua.

Servidor: contratar, publicar, fazer o teste de carga com 10 lojas, o teste de ponta a ponta pelo Telegram e as 2 bancadas que faltam.

Demo ensaiada e proposta, quando houver crédito. Dá para fazer em qualquer momento a partir daqui.

Loja piloto: carregar os dados reais, uma semana de ensaio com a equipe e depois o piloto vigiado.

Depois da primeira loja vêm:

o Instagram;
a comparação do Gemini com o Claude Haiku;
o Estoque refeito, com a integração de CRM;
o pacote de ramo, quando surgir o segundo segmento.
Na frente de negócio, que é sua e anda em paralelo, desde já:

Abrir o MEI e pedir a verificação da Meta. Sem isso, não existe WhatsApp real, e sem WhatsApp real a etapa 7 não acontece.
Decidir entre a conta da Meta direto ou um provedor, como o 360dialog. Eu pesquiso e te trago a comparação quando você quiser.
Advogado para o contrato e para a política de privacidade.
O preço da proposta. Depende do custo real que vamos medir no servidor.
O domínio, o endereço do painel.
Se a parte técnica terminar antes da Meta aprovar, a loja piloto pode começar pelo Telegram ou pelo simulador, para a equipe ir treinando. O atendimento de clientes de verdade só começa com o WhatsApp aprovado.

O próximo passo é você me mandar o diário da Maratona Fotos e os nomes das branches. Eu valido e depois monto o pedido do PostgreSQL, já com a atualização dos documentos dentro."

---

## Registro de mudanças
Cada bloco anota aqui, em 1 ou 2 linhas, o que mudou nas decisões (ou "nada mudou").

- 23/11/2026, PG0 (Maratona Postgres): E2-1 conferido: não existia; construído (limite diário da
  reativação, padrão 30, número final na decisão A8). Aviso: o texto acima diz que "a 22 já foi
  usada"; no repositório não existe migração 22 (usadas: 1 a 17, 19, 20; 21 reservada ao
  Instagram). A próxima livre é a 22.
- 23/11/2026, PG1: banco = PostgreSQL 17 (docker compose só com o banco), camada única de
  conexão, base equivalente à v20 registrada como versão 20; próxima migração livre: 22. Datas
  seguem texto UTC e sem chaves estrangeiras (como no SQLite); a tranca por loja fica para Segurança.
- 24/11/2026, PG2: memória das conversas no PostgreSQL (PostgresSaver, limite do L12 mantido);
  importação do loja.db conferida (40 tabelas). Chroma segue como está. Nenhuma decisão mudou.
- 24/11/2026, PG3: 10 lojas ao mesmo tempo sem perder nem cruzar mensagem (depois de 2 consertos
  no Redis). Nova pendência para decidir: o turno fica lento com muitas lojas (acesso ao banco
  síncrono). Pedido para o bloco Docker: Redis só em 127.0.0.1.
- 24/11/2026, DK0 (Maratona Docker): mapa das peças em `docs/docker.md`. Nada mudou. Vistos: portas
  desencontradas na documentação (operador 8501 × 8502) e o webhook sem comando escrito.
- 24/11/2026, DK1: tudo sobe com `docker compose up -d` (Caddy na frente; só a porta dele aberta,
  em 127.0.0.1 no PC; Redis com senha e só em 127.0.0.1, como pedido no PG3). Nenhuma decisão mudou.
  Operador e simulador (sem login) ficam sempre só no computador (no servidor: túnel SSH).
- 24/11/2026, DK2: o Streamlit do cliente **não** foi aposentado: o painel novo não tem
  Configuração, Conhecimento nem Usuários (existem no operador). Decidir se o operador cobre isso no
  piloto (o plano mestre aceita "no painel novo ou no operador"). A suíte passou a usar a gaveta 15
  do Redis (não suja mais o Redis de uso).
- 24/11/2026, DK3: turno numa linha separada (thread, não banco assíncrono), memória das conversas
  sem a trava única e transação só quando precisa no banco.py. Turno médio −33%, espera do cliente
  −50%, 0 perdidas e 0 cruzadas. Nenhuma decisão mudou. Pendência resolvida: "turno lento com
  muitas lojas" (PG3).
- 24/11/2026, AR (Maratona 4): **Streamlit do cliente aposentado** (decisão do analista pela D11:
  no piloto o operador faz Configuração, Conhecimento e Equipe pelo lojista). Teste de carga na
  gaveta 14 do Redis (nunca na 0). Portas documentadas: operador 8502, simulador 8501, webhook 8000.
- 24/11/2026, SG1: **muda a seção 3** ("isso não se faz agora"): por este pedido, o motor foi separado
  do pacote de veículos já (contrato em `docs/pacote_de_ramo.md`, catraca de ramo). O comportamento das
  lojas de carro não mudou (prompt igual letra por letra). Ainda de carro no motor: lista LEGADO.
- 24/11/2026, SG2: "catálogo" do ramo no motor (veículos = estoque; tabela, API /estoque e painel iguais;
  sem migração). Ramo de teste oculto `_exemplo_imoveis` (nunca opção para loja real; não é produto).
- 24/11/2026, IG0: tabela da Meta no `docs/maratona4.md`. **Recomendação para decidir: login do Facebook**
  (legenda do post e comentário de anúncio só existem nele). D13 continua: o não confirmado é "a confirmar".
- 24/11/2026, IG1: **migração 21 usada** (Instagram, como reservado; próxima livre: 22). Retomada no
  Instagram só dentro da janela de 24 h (fora dela não sai nada: não há modelo aprovado no Instagram).
- 24/11/2026, IG2: comentário -> UMA mensagem privada que cita o carro do post (Opção B do Samuel), sem
  preço; chaves de comentário e de resposta pública nascem desligadas. Sem emoji (o plano tinha 🙂: L10 vale).
- 24/11/2026, IG3: contrato da API **1.3.0** (canais e "como chegou"); o mesmo cliente do Instagram e do
  WhatsApp vira um cartão só, nunca entre lojas. `/dados/excluir` pronto; textos da Meta em rascunho.
- 25/11/2026, SE0 (Maratona Segurança): "mesmo cliente" só junta com contato NOVO no WhatsApp (já
  tinha conversa: não junta e vai para o Registro). Exclusão a pedido da Meta anonimiza venda, resultado
  e custo (a linha fica) e apaga o resto. **Para decidir:** números do Resultado que vêm das mensagens
  diminuem na exclusão; a conversa do WhatsApp vinculada fica. Diário: `docs/seguranca.md`.
- 25/11/2026, SE1: testes no GitHub Actions a cada push (suíte em 4 partes, pip-audit, gitleaks, UTF-8) nos
  dois repositórios; pillow 13 e streamlit 1.67 (falhas conhecidas). Vigia novo no Docker avisa o operador.
  **Para decidir:** o repositório agente-auto está PÚBLICO no GitHub.
- 25/11/2026, SE2: **migração 22 usada** (cofre dos tokens, AES-256-GCM, chave só no .env; token_ref vira reserva;
  próxima livre: 23). Backup cifrado com restauração conferida. Link de senha por e-mail (provedor falso até o servidor).
- 26/11/2026, SE3: **migrações 23 (tranca por loja, RLS) e 24 (chaves da loja) usadas; próxima livre: 25**. O app
  conecta com o usuário `leo_app` (não é dono das tabelas); o painel só vê a loja da sessão até no banco. Nova
  variável obrigatória no `.env`: `BANCO_APP_SENHA`.
- 26/11/2026, SE4: revisão como invasor (OWASP): nenhum GRAVE; consertados foto-bomba, brecha do link de foto e
  corpo sem limite no porteiro. Lista "o que falta antes do primeiro cliente real" no fim do `docs/seguranca.md`.
- 27/11/2026, fechamento da Maratona Segurança: conserto do relógio (o `leo_app` não migra ao ligar; só
  confere) e chave do backup sem o `=` do fim aceita. Nada mudou nas decisões.
- 27/11/2026, BA1 (Maratona 5): bancada com o Gemini real 3 vezes na main atual, sem GRAVE: **a ressalva da
  Fase Cérebro sai**. 2 roteiros novos de loja fechada (itens 8 e 9 do N5b). Diário: `docs/maratona5.md`.
- 27/11/2026, BA2: bancada pelo Instagram pelo caminho do webhook (Meta falsa, Gemini real), 3 rodadas sem GRAVE:
  1 privada por comentário, até 1.000 bytes, Opção B sem preço, mesmo cliente nos dois canais. Nada mudou nas decisões.
- 27/11/2026, BA3: demo pronta (preço no jeito brasileiro no formulário, "Esperando vendedor" no cartão, foto 4:3
  com o nome inteiro); ensaio 3x sem GRAVE; vídeo não gravado (roteiro no docs/demo.md). Nada mudou nas decisões.
- 27/11/2026, RG1: revisão da régua. Relógio renova a trava no meio da rodada; régua trocada e venda desfeita
  cancelam o pós-venda; nome do perfil do WhatsApp entra na ficha vazia; retomada com mais de 3 dias de atraso não
  sai; trava por cliente no remarketing; régua de veículos com avaliação em 15 dias e "conferir a transferência"
  (aviso ao vendedor da venda); guarda do endereço da loja. Sem migração (próxima livre continua 25).
- 27/11/2026, RG2: limite diário do remarketing (`remarketing.max_por_dia`, padrão 50, dia da loja); copiar a régua
  só com confirmação (cancela os agendados com `regua_trocada`); régua nova copiada para as 4 lojas fictícias.
  Acompanhamento de 7 dias fica "marketing" até a Meta decidir (o sistema guarda a categoria da Meta, mas nada a grava sozinho ainda).
- 30/11/2026, RG3: textos de 5 modelos trocados; revisão desligada por padrão; reativação pula quem recebeu
  pós-venda nos últimos 30 dias. (A decisão das 20 h para o 1º toque, deste bloco, foi SUBSTITUÍDA no RG3b, abaixo.)
- 30/11/2026, RG3b: **DECISÃO NOVA do Samuel (substitui a das 20 h do RG3): "O Léo é um vendedor 24 h. Cliente que
  para de responder recebe uma cutucada rápida a qualquer hora; mensagem nova nunca começa depois das 20 h."**
  Cutucada 5 min depois da última fala do Léo sem resposta, a qualquer hora, só dentro da janela de 24 h (redator,
  nunca modelo), uma por silêncio, fora dos 3 toques e dos limites. 1º toque 2 h depois da cutucada (ou da última
  fala do Léo), só começando entre 09:00 e 20:00, todos os dias, sem depender do horário da loja; de manhã depois
  da conversa da noite, começa com "Bom dia". 2º e 3º toques sem mudança. Migração 25 (tabela da cutucada).
- 01/12/2026, RG3c: **DECISÕES do analista sobre o RG3b.** (1) Cliente que volta a escrever, mesmo depois de toques
  já enviados, reabre o ciclo inteiro (cutucada, 1º, 2º e 3º toques), contado do novo silêncio; o teto de 3 toques
  passa a valer por ciclo (substitui o "respondeu = o remarketing para" e o teto de 3 para sempre por cliente).
  Freio: no máximo 6 toques (sem as cutucadas) por cliente, por loja, em 30 dias corridos
  (`remarketing.max_toques_30d`, só do operador, motivo `limite_30d`). "Sem interesse", "não me procure", "já
  comprou", vendedor ou chamado aberto continuam excluindo. Migração 26 (coluna `ciclo`). (2) Cutucada com mais de
  1 h de atraso não sai: decisão aceita. (3) Cutucada e toques só oferecem o que o Léo faz; simulação de parcelas só
  na loja que CADASTROU a taxa (o padrão do produto não conta), sempre como estimativa; proibido oferecer valor de
  avaliação, reserva e vídeo (guarda em `app/ofertas.py`). (4) Troca: o Léo nunca avalia ("para adiantar para a
  equipe fazer a avaliação"). (5) Conversa de madrugada (00:00-05:59): "Mais cedo você perguntou...", nunca "De
  madrugada". (6) Botão da régua na Configuração do operador (desligar um passo cancela os agendados dele).
- 01/12/2026, Maratona 6 (Partes C e D, só leitura): `docs/raio_x_vendas.md` (regras que deixam o cliente esfriar,
  TOP 10 com decisão x defeito) e `docs/raio_x_implantacao.md` (passos para implantar uma loja nova; 4 só por terminal).
  Nenhuma decisão nova: as sugestões esperam o Samuel.
- 01/12/2026, M7 Parte A (Maratona 7): merge do RG3c e dos raio-x na `main` (3464 testes); tags `agente-rg3c` e
  `agente-raio-x`. Nada mudou.
- 01/12/2026, M7 V1: **DECISÕES do Samuel e do analista.** (1) "Vou pensar" sem prazo NÃO registra `pediu_tempo`
  (vale o ciclo normal: sem cutucada, 1º toque em 2 h); só com o prazo do cliente ("mês que vem", "depois do dia
  10", "daqui a 15 dias"), até a data dele; o `pediu_tempo` cai sozinho quando o cliente volta a escrever (substitui
  o "30 dias sem data" do Bloco 7A). (2) Chamado aguardando ou assumido sem nenhuma mensagem há 48 h fecha sozinho
  (motivo `parado`, migração **27**), avisa o gestor, e o cliente volta ao ciclo (`handoff.fechar_parado_h`, só do
  operador). (3) Carro vendido sem parecido: retomada geral em vez de bloquear. (4) 2º toque 48 h depois do 1º e 3º
  120 h depois do 2º (eram 120 e 288; `intervalos_h` passa a ser só do operador); freio de 6 em 30 dias mantido.
  (5) Simulação só com a taxa CADASTRADA pela loja (sem ela, a ferramenta manda passar à equipe; o 1,9% do produto
  não é mais usado); campos opcionais `financiamento.entrada_minima_pct` e `financiamento.prazo_maximo_meses`; a
  simulação continua na espera do vendedor (sempre como estimativa). (6) Guarda da troca aceita "a avaliação com a
  equipe". Próxima migração livre: 28.
- 01/12/2026, M7 V2: **DECISÕES do Samuel e do analista.** Toda resposta que abre ou cita o chamado termina com um
  próximo passo que não depende da equipe (visita, fotos, ficha, nome), variando; cliente quente (pix, sinal,
  reserva, "fechar hoje", "preciso muito") = marcar a visita para fechar; reclamação/assunto sério sem oferta; frase
  de oferta permitida com chamado; nunca "Entendido." seco. O Léo pede o primeiro nome cedo, uma vez; modelos
  "_sem_nome" de retomada e pós-venda em vez de bloquear (precisam de aprovação na Meta). Instagram: interesse real
  = pedir o WhatsApp dizendo para que é. Sem "fico à disposição" se o cliente não se despediu. "Já já" sai da frase
  segura; a guarda de agenda abre o chamado; frases fixas com próximo passo; a IA tenta de novo 1 vez antes do erro.
  Sem migração (próxima livre continua 28).
- 01/12/2026, M7 V3: **DECISÕES do Samuel e do analista.** O Léo decide pela CONVERSA, não pelo status do chamado:
  a 1ª resposta do vendedor pelo painel assume sozinha (com o nome); cliente sem resposta de humano numa conversa com
  vendedor -> lembrete ao vendedor em 10 min, gestor em 20 min e o Léo responde só o básico em 30 min (na hora fora do
  horário da equipe), sem negociar e sem dizer que o vendedor sumiu; o chamado continua com o vendedor
  (`handoff.assumido_*`, só do operador). Vendedor falou por último e o cliente sumiu -> régua normal (cutucada, toques)
  mesmo com chamado aberto, citando a fala dele sem repetir valores. A equipe responde pelo painel (WhatsApp pessoal o
  sistema não vê). Visita com data de verdade (**migração 28**): carência até o dia da visita; no dia seguinte, 10:00,
  "Conseguiu vir? Quer remarcar?" (modelo `visita_remarcar`). Leitura do Claude a confirmar: chamado AGUARDANDO
  continua com o Léo respondendo na hora (os 10/20/30 min valem com um vendedor na conversa). Próxima livre: 29.
- 01/12/2026, M7 IM: implantação sem terminal. Token no cofre pela tela Canais ("Colar o token", só grava), "Descobrir
  o número do Telegram" (link do bot de avisos com código), serviço ÚNICO de bots do Telegram no Docker (serviço
  `telegram`, perfil "telegram": liga todos os bots dos canais ativos e confere a cada minuto), a chave geral de envio
  real continua no `.env` (proteção) mas aparece nas telas; checklist com limite mensal (obrigatório) e taxa
  (recomendado). **Migração 29 usada** (códigos do Telegram e "bot ouvindo"); próxima livre: 30. Implantar uma loja
  nova: 22 passos de tela e 1 de terminal (a chave geral, de propósito).
- 01/12/2026, M7 bancada final: guardas novas em código achadas na bancada (cliente quente troca a pergunta final pela
  visita para fechar; a condição de recado comercial só a equipe confirma; o nome é pedido uma vez por resposta) e
  roteiros antigos ajustados ao RG3c/V1. Nada mudou nas decisões. Gemini na maratona: US$ 1,0216.
- 02/12/2026, Merge da Maratona 7 (main `80b263f`, tag `agente-maratona7`; painel `f79e15c`, tag `painel-v1.6`);
  migrações 27, 28 e 29 aplicadas no Docker. Nada mudou nas decisões.
- 02/12/2026, M7b: **DECISÕES do Samuel e do analista.** (1) Vendedor ativo à noite não é atropelado: fora do horário da
  equipe, com vendedor na conversa e a última mensagem do cliente, o Léo responde na hora SÓ se o vendedor falou há mais
  de `handoff.assumido_leo_volta_min` (30) min; senão espera completar 30 min da primeira fala do cliente sem resposta;
  vendedor escrevendo nesse meio-tempo, o Léo não fala; dentro do horário, nada muda (ajusta a V3). (2) O nome conhecido
  e o "já perguntou o nome" valem nos dois canais quando o cliente do Instagram e o do WhatsApp são o mesmo (ligação do
  IG3/SE0), nunca entre lojas. Prompt não mudou. Sem migração (próxima livre: 30).
- 02/12/2026, **M7b aprovado pelo analista**; merge na `main` (`dff7254`, tag `agente-m7b`), Docker religado com o código
  final (banco segue na v29). Nada mudou nas decisões.
- 02/12/2026, Raio-x de excelência (só documentos, branch `raio-x-excelencia`): **DECISÕES do Samuel e do analista.**
  (1) **Antes da hospedagem** (a etapa "Servidor" da seção 6 passa a vir DEPOIS destes) entram: **importação de
  estoque** (planilha padrão, texto colado conferido por um humano antes de gravar, fotos em massa, feed/CRM da loja);
  **Instagram com seção própria** no painel (sai de "Outros ajustes"); **painel do operador em React substituindo o
  Streamlit** (substitui o "o painel do operador continua em Streamlit" da seção 7, item 3); **e-mail de verdade**
  (provedor real no lugar do provedor falso de arquivo). O "Estoque refeito, com a integração de CRM" deixa de ser
  "depois da primeira loja" (seção 7, item 5) e vem antes da hospedagem. (2) **Painel do operador = a central das
  lojas clientes** (implantar, configurar, acompanhar e dar suporte a todas as lojas). **CRM de prospecção** (vender o
  Léo para novas lojas) = **ferramenta pronta de fora; não construir.** (3) **Padrão do projeto: nada fica abaixo do
  padrão de mercado de um SaaS profissional sem estar listado e decidido** (a lista e as gravidades estão em
  `docs/raio_x_excelencia.md`; o mapa do sistema para o analista, em `docs/mapa_do_sistema.md`). Sem migração.
- 06/12/2026, Maratona 8 (Operação confiável e Estoque profissional): **DECISÕES do Samuel e do analista.**
  (1) Ordem: merge do raio-x, depois OC1 (relógio e travas), OC2 (backup, erros e monitor), OC3 (campos sem efeito,
  fila e custo), ES1 (importar estoque), ES2 (fotos em massa, vendido e ficha), bancada; branches em cadeia, tags
  `oc1`, `oc2`, `oc3`, `es1`, `es2`. (2) Relógio: a trava é renovada também durante o ciclo; ao parar, grava o motivo
  (log e Redis) e sai com código diferente de 0 quando não foi de propósito; o vigia avisa o reinício com o motivo.
  (3) Vendedor sumido, pós-venda e reativação usam a trava por cliente antes de enviar; o vendedor sumido manda as
  fotos pelo mesmo caminho do turno (fotos primeiro, guarda da foto valendo) e não responde em dobro. (4) Backup
  automático diário (padrão 03:00 no fuso do sistema, 14 cópias), destino pasta ou nuvem S3/R2 (desligada sem as
  variáveis), com as fotos do depósito local; o Chroma não entra (refaz-se pelo banco); vigia avisa backup que falhou
  ou não rodou; restauração conferida automaticamente 1 vez por semana. (5) Erros de qualquer peça vão para um
  serviço de erros (Sentry ou compatível), desligado sem a variável, **sem texto de cliente, telefone ou token**.
  (6) Rota pública `/saude` pelo porteiro, que responde só "ok" ou "falha", para um monitor de fora. (7) Campos:
  `atendimento.debounce_s` passa a valer (2 a 20 s, padrão 8, por loja); `instagram.posts_comentario` passa a valer
  (vazio = todos); `pos_venda.revisao_km` sai (a revisão é por tempo); `dados.retencao_dias` vira um trabalho do
  relógio que apaga conversas e dados pessoais de clientes sem mensagem há N dias, deixando vendas, resultados e custos
  anônimos (mesmo caminho da exclusão da Meta); **padrão vazio = desligado** ("Desligado até o prazo ser definido em
  contrato"); teste que reprova campo da tela sem uso. (8) Fila durável no Redis antes do "200" à Meta, confirmada
  só no fim; o webhook retoma o pendente ao voltar; nunca responde duas vezes. (9) Custo do embedding do conhecimento
  entra em `uso_custos` na loja certa. (10) Estoque: importação por planilha padrão (CSV e XLSX) e por texto colado
  lido pela IA, sempre com PRÉVIA e confirmação humana; campo que a IA não achou fica vazio e marcado (nunca inventar
  km, preço ou ano); desfazer a última importação; vale para o operador e para o dono. (11) Fotos em massa ligadas ao
  carro pelo nome do arquivo, com prévia; o operador aceita arquivo. (12) "Vendido na loja" (balcão) com motivo, sem
  conversa; `registrar_venda` continua o caminho único da venda com cliente. (13) Ficha completa opcional (versão,
  motor, combustível, portas, opcionais, final da placa, laudo cautelar, IPVA pago, observações) no pacote do ramo;
  laudo/IPVA vindos da ficha não abrem chamado. (14) Histórico de preço guardado e visível. Prompt do Léo não muda;
  palavra de carro só no pacote do ramo. Próxima migração livre: 30.
- 07/12/2026, Maratona 9 (Painel do operador profissional): **DECISÕES do Samuel e do analista.** (D1) O painel do
  operador vira um produto em React (não é cópia do Streamlit: mesmos fluxos e regras, design novo, dados visuais).
  (D2) A API do operador só chama as funções de `app/` que o Streamlit chama (mesmas validações, Registro, ator e
  `exigir_pode_agir`); regra nova só no período de experiência. (D3) O Streamlit do operador continua até o Samuel
  aprovar o React. (D4) Login próprio do operador (e-mail + senha Argon2, sessão HttpOnly + CSRF, bloqueio por
  tentativas), só em 127.0.0.1 (porta própria no porteiro; no servidor, túnel SSH); primeiro operador por script.
  (D5) Código no leo-painel-web, pasta própria, build separado (nada do operador no pacote do lojista). (D6) Telas de
  catálogo/estoque/ficha desenham os campos que a API manda a partir do pacote do ramo; o painel do cliente não muda.
  (D7) **Período de experiência** (diferente de "loja em teste"): atende cliente de verdade, sem modo sombra, padrão
  14 dias; cutucada e 1º toque ligados; 2º e 3º toques, reativação e pós-venda desligados; tudo configurável por loja,
  só pelo operador; no fim nada é cortado sozinho: avisos 3 dias, 1 dia e no dia; "experiência vencida"; o operador
  converte, prorroga (N dias) ou encerra (pausa os envios e desliga o atendimento numa hora escolhida, sem cortar
  conversa respondida nas últimas 2 h); cada escolha no Registro. (D8) Relatório do período com números reais do banco,
  a origem de cada número e "não medido" no que o sistema não sabe; página para imprimir/PDF. OP0: porteiro com
  `ip_range` (o IP fixo dele não vai mais para outra peça). Próxima migração livre: 32.
- 08/12/2026, Maratona 9 (Samuel e analista, depois do merge `497f9b7`, tag `agente-maratona9`):
  1. Sem vínculo manual post -> item por enquanto. Regra de implantação: o modelo do item vai na legenda do post.
     Reavaliar depois do teste com a conta real da Meta.
  2. Encerrar a experiência desliga também a resposta aos comentários do Instagram (mesma porta): aceito.
  3. "Voltou depois da cutucada/1º toque" (relatório da experiência) passa a contar 48 h (antes 7 dias).
     **PENDENTE**: entra no próximo bloco.
  4. Defeito das fotos em massa no Streamlit: não consertar; usar só no painel novo. O Streamlit do operador sai depois
     da aprovação do Samuel.
  5. Renomear a loja vai para o Registro. **PENDENTE**: próximo bloco.
  6. Texto de ajuda do Conhecimento (versão curta) no painel novo. **PENDENTE**: próximo bloco.
  7. Registro de venda simples com "veio do assistente" no painel do lojista. **PENDENTE**: próximo bloco (antes,
     levantar o que o "registrar venda" já tem).
  8. Teste grátis sem resumo diário ao dono e sem degustação (decisão do Samuel).
  Banco na versão 33; próxima migração livre: 34.
- 08/12/2026, Maratona 10 (Painel do operador pronto para a primeira loja): **DECISÕES do Samuel e do analista.**
  (1) Bateria de ponta a ponta (Playwright) contra as APIs reais (operador, painel da loja, webhook), banco e Redis
  próprios da bateria; IA, Meta e Telegram falsos; relógio controlado pelo teste; um comando só (`scripts/e2e.py`,
  `docs/testes_e2e.md`); entra na suíte padrão de cada parte e no GitHub Actions. (2) Configuração em 3 grupos
  (essencial / quando a loja pede / avançado) a partir de UMA lista; a implantação mostra só o essencial; avançado
  fechado, com aviso "decisão de produto; mude só com motivo", etiqueta "Personalizado" e "Voltar ao padrão do produto";
  "a confirmar" só em horário, endereço e taxa; horário já vem 09:00-18:00 seg-sáb, mas "Colocar no ar" fica travado
  com horário, endereço ou taxa (se a simulação estiver ligada) "a confirmar". (3) A situação da loja numa linha só:
  Em teste -> Experiência (dia X de 14) -> Cliente; ou Pausada / Encerrada; a mesma linha na lista, na ficha e na visão
  geral; "Colocar no ar" pergunta "Começar a experiência de 14 dias" ou "Já como cliente". (4) Tema carbono só no
  painel do operador (o do cliente não muda), fontes Geist pelo npm; Cliente=ok, Em teste=atenção,
  Experiência=exp, Com erro=erro, Pausada/Encerrada=círculo vazio neutro. (5) "Voltou" do relatório da experiência:
  48 h; renomear a loja vai para o Registro; ajuda curta do Conhecimento; "Veio do Léo" no registro de venda (painéis
  e relatório); página para imprimir "O que pedir à loja antes da implantação" e planilha modelo. (6) Uma rodada com
  o Gemini real só na parte JORNADA (teto US$ 0,50, parar em US$ 0,40). O Streamlit do operador continua (D3).
  O prompt do Léo não muda. Próxima migração livre: 34.
- 09/12/2026, Merge da Maratona 10 e bloco OB5 (decisões do Samuel e do analista, acabamento antes do teste do
  Samuel): (1) os modelos de mensagem não têm artigo fixo antes do nome do assistente, inclusive os *_sem_nome
  ("Aqui é {agente}, da {loja}"). (2) A confirmação de foto usa singular ou plural pela quantidade que SAIU (pela
  ferramenta e pela guarda do envio; o prompt principal não muda). (3) O 1º toque do relógio não repete a oferta nem a
  estrutura da cutucada: o redator recebe o texto dela e traz outro ângulo; se ficar parecido, gera de novo 1 vez,
  senão usa o texto reserva. (4) A simulação devolve a frase pronta (valor financiado, taxa ao mês, prazo, parcela e o
  aviso de estimativa) e o Léo mostra sempre a taxa (guarda em código). (5) "Ficha técnica" só é oferecida se o carro
  tiver ficha cadastrada (a ferramenta diz). (6) A Meta falsa dos testes responde no formato da Meta real; resposta
  sem id = uma linha de aviso. (7) Uma experiência por loja: o servidor recusa começar outra numa loja que já teve uma
  (convertida ou encerrada). (8) Visão geral: "Lojas ativas" e "No ar" não contam loja Encerrada; o relógio parado
  diz "Relógio parado. Reinicie a peça 'relogio' no servidor." (o passo a passo fica em docs/hospedagem_pendencias.md).
  (9) Reaviso do chamado, aviso ao gestor, teto diário de IA e retenção de dados passam a "avançado". (10) Glossário
  único na tela do operador (operador/src/textos.ts): "Colar a chave (token)", "Ligação com a Meta", "Mensagem direta
  (direct)", "Mensagens automáticas", "Volume de texto da IA"; "Redis (memória rápida)" fica; caixinha "Confirmado com
  a loja"; "vale em até 1 minuto". (11) "Refazer a consulta" vira botão discreto (salvar já atualiza). (12) Situação só
  com o selo atual nas listas; rótulos dos gráficos no tamanho do tema; Desativar/Apagar destrutivos com confirmação;
  botão próprio "Escolher arquivo"; triângulo de traço (lucide-react) nos avisos. (13) "O que pedir à loja" ganha a
  seção Canais; entrada mínima só em porcentagem. (14) Painel do cliente com as fontes pelo npm (@fontsource), sem
  link do Google; nada mais muda nele. O prompt principal do Léo não muda. Próxima migração livre: 35.
- 10/12/2026, Merge do OB5 e do SE5 e bloco SE6 (decisões de segurança do Samuel e do analista): (1) Limite por
  cliente, por loja: no máximo 30 respostas do Léo por hora e 100 por dia (chaves `custos.respostas_cliente_hora` e
  `custos.respostas_cliente_dia`, grupo Avançado, só o operador). Passou: o cliente recebe UMA vez por janela "Vou
  pedir para a equipe continuar com você por aqui.", a IA não é chamada para esse número até a janela virar, a equipe
  ganha um chamado "limite de mensagens" (no máximo 1 por dia por cliente) e o operador é avisado; a fala do cliente
  continua gravada e o vendedor responde normal. Contador no Redis com expiração, sem texto. (2) Teto diário de IA que
  PARA: `custos.teto_diario_llm` (padrão US$ 3 por loja) e teto geral de todas as lojas (US$ 15, só o operador, na
  tela Custos e preços, com o gasto de hoje ao lado, Registro e Desfazer). Chegou: o mesmo texto fixo até a virada do
  dia, as mensagens automáticas pausam, o operador é avisado no painel e no Telegram (1 aviso por dia). (3) Login: 20
  erros em 1 hora na mesma conta (somando origens) travam a conta por 15 minutos e avisam o operador; "Esqueci a
  senha" continua e a senha nova destrava; a mensagem do login é a mesma em todos os casos. (4) Guarda de saída de
  desconto (%, "condição especial", "consigo fazer por", brinde, "abaixo do preço"): texto seguro e chamado; juros,
  entrada e a frase da simulação passam. (5) Promessa de contato sem chamado: o código abre o chamado (motivo
  "Promessa sem chamado"). (6) Texto do cliente nunca entra no prompt de sistema como instrução (inventário com
  filtro por campo e catraca; regra no CLAUDE.md). (7) `execucoes.jsonl` guarda 90 dias (prazo final: advogado); log
  do Docker 10 MB x 5 em todos os serviços; Postgres com log de erro curto e sem o comando. (8) Entradas das APIs do
  painel e do operador recusam campo a mais. (9) Foto por link: prazo total de 20 s e sem proxy do ambiente; mídia da
  Meta só de domínio oficial da Meta (lista conferida no bloco da Meta real). (11) Custos: "Dias incompletos" vira
  "Usos sem preço". Git: a `main` recebe merge só depois da validação do analista, sempre com --no-ff e tag. O
  prompt principal do Léo não muda. Migração 35 usada (configuração geral do sistema). Próxima migração livre: 36.
  Teste que falha por tempo dentro da suíte completa (regra antiga das maratonas, reafirmada pelo analista em
  10/12/2026, vale daqui em diante): rodar SÓ esse teste, isolado, até 2 vezes. Passou isolado: é oscilação de tempo
  e o trabalho segue. Falhou as 2 vezes: NÃO afrouxar o limite; anotar os tempos no diário e parar.
- 10/12/2026, Merge do SE6 e bloco SE6b (decisões do analista): (1) O teto de IA nunca falha aberto: o gasto do teto
  (por loja e geral) é calculado em US$ direto dos tokens x preço em US$; a cotação do dólar serve só para mostrar
  em reais. Sem preço cadastrado (ou preço zero), vale o preço padrão do modelo (entrada US$ 0,25 e saída US$ 1,50
  por milhão) e o operador é avisado uma vez por dia. Nunca conta como zero. (2) A guarda de desconto deixa passar
  RECUSA ("não posso dar desconto", "não tenho autonomia para conceder descontos", "quem decide é a equipe"), sem
  troca e sem chamado; promessa continua barrada (percentual ou valor em R$ de desconto nunca passa). (3) Relógio:
  ao desligar (SIGTERM) solta a trava no Redis (tentando de novo se o Redis piscar); ao ligar com a trava ocupada,
  espera com calma (nova tentativa a cada 15 s até o prazo da trava), sem sair com erro e sem o Docker reiniciar a
  peça; durante a espera a Visão geral mostra "Ligando" (amarelo), o vigia não avisa "relógio parado" e a saúde do
  Docker fica verde. A prova no Docker real fica para o HS0. Próxima migração livre continua 36 (o SE6b não usa
  migração).
- 11/12/2026, Merge do SE6b (validado pelo analista): merge `31898cd` na `main`, tag `agente-se6b`; suíte 4102
  passed, e2e 16 passed. Filtro do bloco8 ignora só o aviso de tipo `preco_ia_padrao` (sem mudança). Docker subiu
  da `main`: relógio ligou de primeira e RestartCount ficou 0 por 3 min (soltou a trava no SIGTERM); a espera da
  trava ocupada não aconteceu no Docker real e segue para o HS0. 12 peças healthy, banco v35, 8503 responde 200,
  contagens iguais ao backup. Energia restaurada (15 min / 3 h).
- 12/12/2026, Correções 1 (branch `correcoes-1`, a validar pelo analista): (1) Assistente da equipe: o modo equipe
  do robô da loja conversa como colega (prompt próprio `prompts/equipe.md`; o prompt do Léo que atende cliente não
  mudou), responde nome, endereço, horário, data e hora da loja, regras (Conhecimento) e estoque, só com ferramentas
  de leitura; recado só dono/gerente; números do negócio e dados de cliente nunca (o código confere número sem
  origem e troca por um texto que aponta o painel); limite por pessoa 50 respostas/dia (campo avançado
  `custos.respostas_equipe_dia`); falha ou limite = texto fixo humano. O robô de avisos continua sem IA (só muda a
  frase para quem é da equipe e manda texto que não é código). (2) "Tratar como cliente durante o teste": migração
  **36** (`numeros_de_teste.cliente_ate`), vale 24 h e vence sozinho; ligar/desligar/vencer no Registro. **Próxima
  migração livre: 37.** (3) Um lugar só para começar a experiência: o "Colocar no ar" da implantação (segue a decisão
  M10 OB2); a página Período de experiência fica só leitura com link. (4) Os dois horários das mensagens automáticas
  continuam (faixa do 1º toque e horário de envio dos outros envios): só os rótulos ficaram claros; juntar é decisão
  em aberto. (5) Desfazer do Estoque desfaz o envio de fotos em massa inteiro (todos os lotes); foto repetida no
  mesmo carro é recusada.
- 12/12/2026, Merge do Correções 1 (validado pelo analista): merge `7acec75` na `main`, tag `agente-cr1` (suíte
  4169 passed, e2e 18 passed); leo-painel-web `fa0bbed`, tag `painel-v2.2`. Decisões das 7 perguntas: (1) os dois
  horários das mensagens automáticas ficam como estão; (2) pós-venda vale para as réguas novas, com frase na tela;
  (3) loja que entrou como cliente não volta para experiência (certo); (4) robô de avisos sem IA aceito, a frase cita
  o @usuário do robô da loja; (5) limpeza dos arquivos de foto desfeitos vai para o HS0; (6) "Tudo bem?" repetido:
  corrigir; (7) taxa "1,99" na API: corrigir. (2), (4), (6) e (7) entram no SE7 (B14). Banco v36; próxima migração
  livre: 37.
