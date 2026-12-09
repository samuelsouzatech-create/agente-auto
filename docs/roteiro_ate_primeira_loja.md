# Roteiro até a primeira loja

Maratona 10, parte LEV (09/12/2026). Lista do que ainda falta para a primeira loja real, por área. Conferido contra o
código (branches `opb-5`/`opb-6` e `operador-web-b5`), não só contra os diários. Banco na versão 34.

**Como ler cada linha:**
- **Gravidade:** GRAVE = não dá para pôr a loja real sem isso; pode esperar = dá para começar e fazer depois.
- **Quem faz:** código (o ajudante, num bloco), Samuel, analista, advogado, Meta, loja.
- **Servidor?** depende do servidor (hospedagem) existir.
- **Origem:** onde o item nasceu.

Segredos: aqui vão **só os nomes**, nunca valores.

## 1. Painel do operador

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| Aprovar o painel React e desligar o Streamlit do operador (D3: continua até a aprovação do Samuel) | pode esperar | Samuel (aprovar), código (desligar) | não | decisões 07/12 (D3), 08/12 item 4 |
| Decidir o nível (essencial / quando pede / avançado) dos 32 campos que o pedido não listou (hoje com nível provisório em `app/config_tela.py` `NIVEL_DO_CAMPO`) | pode esperar | analista | não | `maratona10.md`, OB1 |
| Comando de terminal na Visão geral ("Ligue com: python -m app.jobs.runner"; regra 7) | pode esperar | analista decide, código faz | não | `maratona10.md`, OB2 e OB4 |
| Cartões "Lojas ativas" e "No ar" da Visão geral contam a loja com experiência Encerrada | pode esperar | analista (regra de contagem) | não | `maratona10.md`, OB4 (revisão como usuário) |
| Palavras técnicas que ficaram na tela: "Colar o token", "Webhook", "direct", "Remarketing", "tokens" (Custos), "Redis"; glossário único antes de trocar | pode esperar | analista (glossário), código | não | `maratona10.md`, OB4 |
| Textos que confundem: três textos para a caixinha "a confirmar"; "Atualizar a consulta do assistente" sem dizer quando usar; "Dias incompletos" em Custos; "próxima rodada do relógio" | pode esperar | analista, código | não | `maratona10.md`, OB4 |
| Reiniciar uma experiência pela tela (hoje não dá) | pode esperar | analista | não | `maratona10.md`, perguntas da OB2 |
| Painel do operador nunca rodou no servidor: só em `127.0.0.1` e na bateria; no servidor, por túnel SSH (porta 8503 só local) | GRAVE | Samuel (servidor), código (conferir) | sim | `seguranca.md`, Maratona 9 |
| 2 fatores (TOTP) para o operador: não construído (`app/autenticacao.py`: "TOTP não é construído agora"); hoje vale o túnel SSH | pode esperar (enquanto o operador for só por túnel) | analista decide, código | sim | raio-x L1/O2 |
| "Sair de todos os aparelhos" na tela (a função `revogar_todas_da_pessoa` existe; não há botão) | pode esperar | código | não | `seguranca.md` SE4 BAIXA 7; raio-x L2 |

## 2. Painel do lojista

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| O lojista não se configura sozinho (horário, textos, equipe, convites): tudo pelo operador | pode esperar (a 1ª loja vai com o operador fazendo) | código | não | raio-x C1 |
| Conversa atualiza por consulta periódica, sem tempo real nem notificação no celular (push) | pode esperar | código | sim (push precisa de https) | raio-x C2, N1, X1 |
| Avisos à equipe só pelo Telegram (equipe de loja usa WhatsApp) | pode esperar | analista decide, código | sim | raio-x N1 |
| Respostas prontas, enviar ficha/fotos do estoque num clique | pode esperar | código | não | raio-x C4 |
| Resultado com funil, origem e comparação; exportar planilha; resumo semanal ao dono | pode esperar | código (o resumo depende do e-mail) | parte | raio-x R1, R2, R3 |
| Central de ajuda / guia do vendedor ("responda pelo painel, não pelo WhatsApp pessoal") | pode esperar | Samuel, código | não | raio-x D1 |
| "Veio do Léo": venda antiga fica "sem essa informação" (sem preenchimento retroativo) | pode esperar | analista | não | `maratona10.md`, OB4 |

## 3. Léo (o assistente)

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| JORNADA (09/12, Gemini real, cenários a, b, c, d, e; US$ 0,025): **nenhum erro GRAVE**. Para o analista: "enviei as fotos" com 1 foto; oferta de "ficha técnica completa" que o carro pode não ter; simulação sem mostrar a taxa usada (`docs/jornada_maratona10/`) | pode esperar | analista (prompt só muda com decisão e rodada real) | não | `maratona10.md`, JORNADA |
| Bateria de ponta a ponta com IA real: o cenário b confere a frase do modelo falso ("R$ 94.900", "1,99%"); com IA real, conferir o valor vindo da ferramenta | pode esperar | código | não | `maratona10.md`, JORNADA |
| Erro de ferramenta vai para a IA com o texto do erro ("Erro ao executar a ferramenta: ..."); a IA pode repetir pedaço técnico ao cliente | pode esperar | código, com rodada de IA real | não | `seguranca.md` SE4 BAIXA 4 |
| Conhecimento: só texto colado (sem PDF/Word), sem "testar uma pergunta", sem relatório do que a base não tinha | pode esperar | código | não | raio-x K1, K2, K3 |
| Índice do conhecimento (Chroma): uma coleção para todas as lojas, só o filtro como tranca, sem backup (refeito do banco) | pode esperar | código (pgvector) | não | raio-x K4; decisão 2 |
| Custo do embedding por loja: conferir na tela de Custos com preço cadastrado (na bateria, "Falta preço cadastrado") | pode esperar | Samuel (cadastrar preços), código (conferir) | não | raio-x K5; decisões 06/12 (9) |
| Prompt do Léo não muda nesta maratona; qualquer mudança exige rodada com IA real | regra | analista | não | CLAUDE.md |

## 4. Banco

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| Migração 34 (`vendas.veio_do_leo`) ainda não aplicada no banco de uso (sobe no FECHAMENTO desta maratona) | GRAVE (sem ela a API nova falha) | código (FECHAMENTO) | não | OB4 |
| Prazo de guarda das conversas (`dados.retencao_dias`): o trabalho existe (`app/retencao.py`), padrão vazio = desligado até o prazo do contrato | GRAVE (o prazo é obrigação; o número sai do advogado/contrato) | advogado (prazo), operador (preencher) | não | raio-x G1; decisões 06/12 (7) |
| `leo_app_teste` (usuário dos testes, senha fixa) é criado no PostgreSQL onde a suíte roda: nunca rodar a suíte contra o banco do servidor | GRAVE (regra no servidor) | Samuel | sim | `seguranca.md` SE4 BAIXA 6 |
| Restauração periódica com tempo medido no servidor (no PC: semanal automática, conferida) | pode esperar | Samuel | sim | raio-x K-4 |

## 5. Segurança

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| Trocar os segredos que passaram pela conversa (incidente do SE1). **Nomes:** `WHATSAPP_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`, `TELEGRAM_TOKEN`, `TELEGRAM_AVISOS_TOKEN`, `POSTGRES_SENHA`, `REDIS_SENHA`, `BANCO_APP_SENHA`; conferir também `GOOGLE_API_KEY`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_VERIFY_TOKEN`, `LEO_CHAVE_MESTRA`, `LEO_CHAVE_BACKUP` | GRAVE | Samuel | não | `seguranca.md` SE4 MÉDIA 6; "Depende do Samuel" |
| Passar os tokens dos canais para o cofre (`scripts/cofre.py`) e apagá-los do `.env` | GRAVE | Samuel (com o script) | sim | `seguranca.md` SE4 |
| Repositório `agente-auto` público no GitHub (sem segredo no histórico, mas o desenho fica à vista) | GRAVE (decisão do Samuel) | Samuel | não | `seguranca.md` SE4 MÉDIA 5 |
| Download de foto por link: fixar o endereço resolvido na conexão (hoje o GET ainda sai antes da recusa) | pode esperar | código | sim | `seguranca.md` SE4 MÉDIA 2 |
| Content-Security-Policy na tela (não existe no `docker/Caddyfile`): primeiro em "só relatar", depois valendo | pode esperar | código | sim | `seguranca.md` SE4 BAIXA 2 |
| Repetição de webhook depois de 24 h (`app/dedup.py` `TTL_DEDUP` = 24 h no Redis): guardar o id no banco | pode esperar | código | sim | `seguranca.md` SE4 BAIXA 3 |
| `/dados/excluir` sem limite por origem (só pedido assinado pela Meta passa) | pode esperar | código (porteiro) | sim | `seguranca.md` SE4 BAIXA 5 |

## 6. Hospedagem (bloco do servidor)

Tudo aqui foi testado **só com servidor falso** ou no PC; o código está pronto e desligado sem as variáveis
(`docs/hospedagem_pendencias.md`).

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| Contratar o servidor; domínio em `LEO_DOMINIO`, `PORTEIRO_IP=0.0.0.0`, certificado Let's Encrypt | GRAVE | Samuel | sim | `seguranca.md` SE4 |
| Firewall: só 80/443; banco, Redis, operador e simulador nunca na internet (operador por túnel SSH) | GRAVE | Samuel | sim | `seguranca.md` SE4 |
| Backup diário cifrado indo para fora do servidor (R2: `LEO_BACKUP_DESTINO=nuvem` e as variáveis `LEO_BACKUP_NUVEM_*`); `LEO_CHAVE_BACKUP` guardada fora | GRAVE | Samuel | sim | raio-x K-2; `hospedagem_pendencias.md` 1 |
| Serviço de erros (`LEO_ERROS_DSN`, Sentry ou compatível) | GRAVE | Samuel | sim | raio-x V2; `hospedagem_pendencias.md` 2 |
| Monitor de fora em `https://<domínio>/saude` (UptimeRobot) e vigia com o Telegram de avisos | GRAVE | Samuel | sim | raio-x V3; `hospedagem_pendencias.md` 3 |
| Depósito de fotos na nuvem (`FOTOS_DEPOSITO=nuvem`, R2 público): sem ele, foto do estoque NÃO sai no WhatsApp | GRAVE | Samuel | sim | raio-x A7; `hospedagem_pendencias.md` 5 |
| E-mail de verdade: o código só tem os provedores `arquivo` e `nenhum` (`app/email_envio.py` `PROVEDORES`); falta o provedor real (SES, Resend ou Brevo) e SPF/DKIM/DMARC; sem isso "esqueci a senha" e convite por e-mail não chegam | GRAVE | código (provedor), Samuel (conta e domínio) | sim | raio-x M1; decisões 02/12 (1) |
| Contorno conhecido: rede interna recriada faz o `migrar` não achar o `postgres` (`hospedagem_pendencias.md` 4.1) | pode esperar (contorno escrito) | Samuel | sim | Maratona 9 |

## 7. Meta e canais

Tudo testado **só com a Meta falsa** (bateria e2e, `tests_e2e`), nunca com a Meta real.

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| App da Meta aprovado (revisão de permissões do Instagram e do WhatsApp) | GRAVE | Samuel, Meta | sim | `seguranca.md` SE4 "Depende da Meta" |
| Webhook apontando para o domínio real; URL de exclusão de dados (`/dados/excluir`) cadastrada | GRAVE | Samuel | sim | idem |
| Modelo de mensagem aprovado para a retomada no WhatsApp (fora da janela de 24 h) | GRAVE | Samuel, Meta | sim | idem |
| Conta da loja ligada (WhatsApp Business da loja e Instagram profissional) e o token colado pelo painel (vai ao cofre) | GRAVE | loja, operador | sim | `pedido_a_loja`; implantação |
| Vínculo post -> carro do Instagram: hoje pela legenda; reavaliar com a conta real | pode esperar | analista | sim | decisões 08/12 item 1 |
| Telegram de avisos: bot real só usado no PC (demo); na bateria é falso | pode esperar | Samuel | sim | `seguranca.md` SE1 |

## 8. LGPD e documentos

| O que falta | Gravidade | Quem faz | Servidor? | Origem |
|---|---|---|---|---|
| Política de privacidade e termos (o que o Léo guarda, por quanto tempo, a loja como controladora e o Léo como operador, pedido de exclusão) | GRAVE | advogado | não | raio-x G3; `seguranca.md` "Depende do advogado" |
| Contrato com cada loja, com o tratamento de dados (DPA) e o que acontece quando a loja sai | GRAVE | advogado, Samuel | não | idem |
| Prazo de guarda das conversas (alimenta `dados.retencao_dias`) | GRAVE | advogado | não | raio-x G1 |
| Confirmar a decisão do SE0 sobre a exclusão (a conversa vinculada do WhatsApp fica; os números diminuem) | GRAVE | advogado | não | `seguranca.md` SE0 |
| Direitos do titular pelo painel (exportar e apagar os dados de uma pessoa; hoje só a exclusão pedida pela Meta) | pode esperar | código | não | raio-x G2 |
| Texto para o lojista sobre privacidade (`docs/privacidade_lojista.md`) revisado pelo advogado | pode esperar | advogado | não | `privacidade_lojista.md` |
| Cobrança (plano, fatura, Pix/boleto recorrente): não existe no sistema; a 1ª loja pode ser cobrada por fora | pode esperar | Samuel (por fora), código depois | não | raio-x F1 |

## Ordem recomendada

1. **Agora, sem servidor:** trocar os segredos (lista de nomes acima); decidir o repositório privado; mandar o advogado
   começar (política, termos, contrato, prazo de guarda), que é o caminho mais longo.
2. **Pedir a revisão do app da Meta e o modelo de mensagem da retomada** (demora dias; corre junto com o resto).
3. **Bloco do e-mail de verdade** (código: provedor real; Samuel: conta e domínio com SPF/DKIM).
4. **Bloco do servidor:** contratar, domínio, firewall, porteiro com certificado, Docker, migração 34, cofre com os
   tokens, backup no R2 com restauração conferida, depósito de fotos no R2, Sentry, monitor de fora, vigia, CSP em
   "só relatar". Conferir o painel do operador pelo túnel.
5. **Teste com a Meta real** numa loja de teste (WhatsApp e Instagram), com a bateria de ponta a ponta adaptada.
6. **Implantação da 1ª loja** com a página "O que pedir à loja antes da implantação" e o modelo de planilha; começar
   pelo período de experiência de 14 dias.
7. Depois da 1ª loja: os itens "pode esperar" (lojista se configurar, push, respostas prontas, relatórios,
   conhecimento 2.0, pgvector, 2 fatores do operador, cobrança).

## O que o analista precisa decidir

1. O nível dos 32 campos sem lista e o glossário de palavras técnicas da tela (token, webhook, direct, remarketing).
2. Se a Visão geral conta loja com experiência Encerrada em "No ar" e "Lojas ativas".
3. Se o comando de terminal sai da Visão geral (e o que aparece no lugar).
4. Se reiniciar uma experiência passa a existir na tela.
5. Quando desligar o Streamlit do operador (depende da aprovação do Samuel, D3).
6. Se o operador precisa de 2 fatores antes do servidor ou se o túnel SSH basta para a 1ª loja.
7. Provedor de e-mail (SES, Resend ou Brevo) e se o aviso à equipe continua no Telegram ou passa ao WhatsApp.
8. Os 3 pontos da JORNADA (plural de "fotos" com 1 foto, oferta de ficha técnica, taxa na simulação): mudar o prompt
   ou não (só com rodada de IA real).
