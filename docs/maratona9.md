# Maratona 9 — Painel do operador profissional (React), implantação guiada, Instagram e período de experiência

Início: 07/12/2026. Cadeia: OP0 → OP1 → OP2 → OP3 → OP4 → OP5 → FECHAMENTO. Branches `operador-0` … `operador-5`
(agente-auto) e `operador-web-1` … `operador-web-5` (leo-painel-web); tags `op0` … `op5` e `opw1` … `opw5`.
Decisões D1 a D8 (07/12/2026): registradas no `docs/decisoes_e_roteiro.md` (Registro de mudanças).

**Energia:** script de manter acordado (tela ligada) pelo WMI, PID 17752; suspensão e hibernação NA TOMADA
desligadas; originais: suspender 15 min, hibernar 3 h (tomada e bateria), restaurados no fim.

---

## OP0 — Estudo e desenho (branch `operador-0`, tag `op0`)

### 1. Conserto do porteiro
- `docker-compose.yml`: a rede `leo_interna` ganhou `ip_range: 172.28.0.128/25`. As peças sem IP fixo pegam endereço
  só da metade de cima; o IP fixo do porteiro (172.28.0.10) fica fora. Em 07/12 o telegram tinha pegado o .10 e o
  porteiro não subia.
- Teste novo `tests/test_op0_rede_do_porteiro.py`: a faixa fica dentro da rede, nenhum IP fixo cai na faixa, e a API
  confia no mesmo IP fixo do porteiro. O Docker NÃO foi subido agora (só no FECHAMENTO).

### 2 e 3. Estudo e desenho
- `docs/operador_react.md`: cada tela e aba do Streamlit conferida no código (o que mostra, cada botão, o que grava, as
  funções de `app/`, as regras); 12 pontos confusos/escondidos/repetidos/lentos; mapa de navegação; cada tela nova;
  **tabela de paridade com 75 linhas**; design system; bibliotecas (as mesmas do leo-painel-web; gráficos em SVG
  próprio, sem biblioteca nova); lista da API do operador com a função de `app/` de cada rota; segurança (D4).
- Decisões de arquitetura tomadas aqui (dentro de D2, D4 e D5):
  - login: `usuarios` com papel `operador` (já existia, sem loja) e `autenticacao.autenticar` (Argon2, bloqueio por
    tentativas); sessão numa tabela PRÓPRIA `sessoes_operador` (migração 32), porque a de lojista exige loja;
  - API num processo próprio (`app/api_operador/`, serviço Docker `api-operador`), prefixo `/api/operador/v1`, modo
    sistema do banco (como o Streamlit), ator `operador`/`painel` com o nome de quem entrou;
  - porteiro: bloco próprio na porta 8503, publicada só em `127.0.0.1` (escrita fixa no compose);
  - React em `leo-painel-web/operador/`, com `vite` e `tailwind` próprios e build separado (`dist-operador/`).

### 4. Ideias de otimização
Listadas no `docs/operador_react.md` (seção 9). As construídas entram no diário de cada parte.

### Suíte do OP0
`python -m pytest -q`: **3697 passaram**, 105 de fora por marca (api/carga), 24 min. Commit `205ca6e`.

---

## OP1 — API do operador e esqueleto (branches `operador-1` e `operador-web-1`, tags `op1` e `opw1`)

### agente-auto
- **Migração 32** (`migracoes/032_sessoes_operador.sql`): tabela `sessoes_operador` (hash do token, pessoa, criada,
  vence, revogada, origem). Sem `loja_id` (não entra na tranca: o operador vê todas as lojas). Sobe da 31 sem apagar dado.
- `app/sessoes_operador.py`: criar (só operador ativo e sem loja), ler (None sem motivo), sair, derrubar todas, CSRF.
- `app/api_operador/` (FastAPI separado, prefixo `/api/operador/v1`): `POST /auth/entrar`, `POST /auth/sair`,
  `GET /auth/eu`, `GET /visao-geral`, `GET /lojas`, `GET /saude`. Sem /docs. Erro no formato de sempre, mais o
  código `recusado` (422, mensagem da própria função de `app/`) para as próximas partes.
- `app/visao_operador.py`: monta a Visão geral a partir de `app/visao_geral` (as mesmas contas do Streamlit) e acrescenta
  vigia, backup e fila durável na saúde e o gasto de IA do DIA por loja (mesma tabela `uso_custos` de Custos e preços).
- `app/vigia.py`: a cada conferência grava no Redis quando foi e quais problemas achou (`vigia:ultima_rodada`, some em
  10 min se o vigia parar). É assim que o painel sabe se o vigia está vivo (ele roda em outro container).
- `banco.marcar_sistema_do_pedido`: o pedido do operador vira modo sistema só depois da sessão conferida.
- `scripts/criar_operador.py`: primeiro operador e nova senha (senha mostrada uma vez).
- **Contrato** `docs/api/operador.yaml` + dados falsos `docs/api/mocks_operador/` + `docs/api/conferir_mocks_operador.py`.
  O teste confere que as rotas da API são exatamente as do contrato e que as respostas reais obedecem a ele.
- **Docker:** peça nova `api-operador` (8003, sem porta publicada, confia só no IP fixo do porteiro, saúde em
  `/api/operador/v1/saude`, conferida pelo vigia); porteiro com o bloco `:8503` (tela `/srv/operador` + `/api/operador`)
  e a porta `127.0.0.1:8503:8503`; o Dockerfile do porteiro compila o operador num build separado. Docker não subido.

### leo-painel-web
- Pasta `operador/` com build separado (`npm run build:operador` -> `dist-operador/`); detalhes no `docs/diario.md`
  de lá. Telas: Entrar, moldura (menu, busca de loja Ctrl+K, troca de loja no endereço, Sair) e Visão geral.

### Suíte do OP1
- agente-auto: `python -m pytest -q` -> **3727 passed**, 105 deselected (27 min).
- leo-painel-web: `npm test` -> 115 passed; `npm run build` e `npm run build:operador` ok.

### Ideias novas construídas (sem mudar regra)
- Busca de loja com Ctrl+K ou "/", setas e Enter; a loja no endereço (link direto, duas lojas em duas abas).
- Visão geral com números de relance, gráfico das conversas de hoje por loja e filtro da tabela por situação e nome.
- Saúde com vigia, backup e fila (o Streamlit não mostrava).

## OP2 — Lojas, implantação guiada e configuração (branches `operador-2` e `operador-web-2`, tags `op2` e `opw2`)

### agente-auto
- `app/implantacao_guiada.py`: agrupa os itens do checklist de `app/implantacao` em 9 passos, na ordem do trabalho
  (dados e horário, equipe, canais, números de teste, estoque, conhecimento, plano/limites/envios, base de clientes,
  teste e contrato) mais a revisão final. Não cria regra: o que é feito e o "Colocar no ar" continuam em
  `app/implantacao`. Teste: todo item do checklist está em exatamente um passo.
- API do operador (contrato `operador.yaml` 0.2.0, 30 rotas novas, todas com dado falso de sucesso):
  - Lojas: opções da nova loja, criar loja (nasce em teste), ficha, resumo, reiniciar a demo (senhas uma vez).
  - Implantação: passos com o que falta e por quê, marcar/desmarcar item manual, colocar no ar (nome digitado).
  - Configuração por assuntos (Identidade, Atendimento, Passar ao vendedor, Financiamento, Plano e limites, Dados):
    os campos de `app/config_tela`, a mesma conversão e validação, salvar com a versão vista (conflito = nada
    gravado), "a confirmar", última alteração e Desfazer com a prévia (`app/config_assunto`). Nome da loja e
    passos do pós-venda.
  - Equipe, canais e números de teste: as funções de `config_equipe`/`config_canais` do Streamlit; "Colar o
    token" só grava no cofre e nunca volta; canal de outra loja recusado; "Descobrir o número do Telegram".
- `tests/gerar_mocks_operador.py` (fora da suíte): gera os dados falsos com respostas REAIS da API numa loja
  fictícia do banco de teste. O conferidor agora barra campo `token` e valor com cara de token, não a palavra
  "token" num texto ("Colar o token" é o nome do botão pedido).
- `tests/test_op2_api_operador.py`: 17 testes, duas lojas (a A nunca recebe nada da B), respostas conferidas com o
  contrato, Registro unificado com o nome do operador, papel operador e origem painel.

### leo-painel-web
- Telas: Lojas (busca, filtro, ordem, "Nova loja" que abre a implantação), Implantação guiada (passos com barra
  de andamento, cada passo com o formulário dele, revisão e "Colocar no ar" com o nome digitado), Resumo (ficha da
  loja, números de hoje e do mês, gráfico, alertas, mudanças, sem resposta, reiniciar a demo) e Configuração por
  abas (assuntos, Equipe, Canais e números de teste, Nome da loja; Plano traz os passos do pós-venda).
- Componentes comuns: campo de configuração pelo tipo que a API manda, janela (Esc fecha; o foco vai ao primeiro
  campo e não pula durante a digitação), confirmação digitando, "mostrado uma vez" com Copiar.

### Suíte do OP2
- agente-auto: `python -m pytest -q` -> **3744 passed**, 105 deselected (24 min).
- leo-painel-web: `npm test` -> 123 passed; `npm run build` e `npm run build:operador` ok.

### Paridade e lacunas explicadas
- Estoque, Conhecimento e Base de clientes: na implantação, o passo leva à tela própria, que chega no OP3.
- Campos do Instagram ficam na tela do Instagram (OP4). Envios, Remarketing e Pós-venda (prazos e textos) ficam em
  Mensagens automáticas (OP3), como no Streamlit; "carência" continua "a decidir".
- Trocar o nome da loja não vai para o Registro, igual ao Streamlit (`lojas_admin.renomear_loja` não registra).
  Não mudei a regra (D2); fica como pergunta para o Samuel.

### Energia
- O script de manter acordado (PID 17752) parou depois das 14:23 sem aviso; religado às 14:39 (PID 2128). O log do
  Windows mostra uma suspensão curta às 12:42–12:45, antes disso. Sinal de vida conferido em seguida.

## OP3 — Estoque, conhecimento, mensagens, clientes, recados, registro, custos e ver como a loja (branches `operador-3` e `operador-web-3`, tags `op3` e `opw3`)

### agente-auto
- API do operador (contrato `operador.yaml` 0.3.0, 55 rotas novas). Cada rota chama as MESMAS funções de `app/` que o
  Streamlit chama (D2); nenhuma regra nova:
  - `rotas_estoque.py`: lista (com ou sem vendidos), cadastrar, editar com a versão vista (conflito = nada
    gravado), Desfazer, ficha do ramo, vendido na loja, foto do depósito, fotos em massa (prévia + envio com o
    destino de cada arquivo NA ORDEM DO ENVIO), planilha modelo (CSV/Excel), prévia da planilha, prévia do texto
    colado (lido pela IA; nunca grava sozinho), confirmar e desfazer a importação.
  - `rotas_conteudo.py`: Conhecimento (criar, editar com conflito, apagar, Desfazer, "Atualizar a consulta do
    assistente"; quando o texto grava mas a consulta não, a resposta diz `consulta_atualizada: false`), Recados
    (ver e desativar) e Registro (da loja e de todas, filtros por pessoa, ação e período).
  - `rotas_mensagens.py`: Mensagens automáticas (Agora, No mês, Resultado, Base da loja, agendar o pós-venda da
    base, montar e cancelar a fila de reativação; as Regras são o assunto `regras` da configuração) e Base de
    clientes (modelo, prévia, importar com ou sem a declaração de autorização, desfazer com confirmação).
  - `rotas_custos.py`: custo por loja no mês, implantação, 12 meses (todas ou uma loja), recalcular, cadastrar e
    apagar preço (os dois já recalculam).
  - `rotas_ver_como.py`: Atender (conversas, histórico, cartão do cliente, assumir, devolver, responder pelo número
    da loja, registrar venda pelo único caminho `registrar_venda`), Leads, Resultado e Acompanhamento (pausar,
    retomar, fila, "Não enviar", "Não procurar mais", Desfazer, quem pausou). Loja no ar: só leitura, menos
    pausar e retomar; quem recusa é `app/permissoes` (teste chama a rota com a loja no ar e recebe 422).
- O formulário do item vem do pacote do ramo (`segmentos/veiculos/cadastro.py`: campos, rótulos, tipos, opções e
  obrigatórios; D6). `app/` e `app/api_operador/` não têm palavra de carro (catraca de ramo passa).
- Rótulos de estado das conversas sem o ícone do Streamlit (L10), na própria API.
- `tests/test_op3_api_operador.py`: 15 testes, duas lojas (a A nunca recebe nada da B), IA falsa para o texto
  colado, índice do conhecimento falso, envio falso, respostas conferidas com o contrato, nada com emoji.
- Dados falsos de todas as rotas novas gerados de respostas REAIS (`tests/gerar_mocks_operador.py`, loja fictícia
  com pós-venda e retomada ligados). O conferidor não exige dado falso para rota que devolve arquivo (foto e
  planilha modelo: a tela usa o link direto). Conferidor: tudo certo.

### leo-painel-web
- Telas novas: Estoque (lista, detalhe com fotos, ficha, histórico de preço e vendido na loja; novo e editar com
  os campos do ramo; importar planilha ou texto com prévia; fotos em massa com o destino de cada foto),
  Conhecimento, Mensagens automáticas (5 abas, gráficos com a tabela ao lado), Base de clientes, Recados do dono,
  Registro (da loja e "Registro de todas as lojas" no menu), Custos e preços (gráfico dos 12 meses com a tabela,
  confirmação para apagar preço) e Ver como a loja (4 abas; conversa com cartão do cliente, responder e registrar
  venda; os botões só aparecem quando a API diz `pode_agir`).
- A camada `src/api` agora manda arquivo (multipart) e filtros na consulta; os dados falsos ignoram a consulta.
- `operador/src/testes/op3-telas.test.tsx`: 11 testes (corpo e CSRF de cada escrita, conflito, prévia antes de
  gravar, confirmação antes de apagar).

### Suíte do OP3
- agente-auto: `python -m pytest -q` -> **3759 passed**, 105 deselected (40 min).
- leo-painel-web: `npm test` -> 134 passed; `npm run build` e `npm run build:operador` ok.

### Paridade com o Streamlit (OP3)
| Tela do Streamlit | No painel novo | Observação |
|---|---|---|
| Estoque: cadastrar, editar, Desfazer, recarregar valores | Sim | "Recarregar valores" vira o aviso de conflito (fechar e abrir de novo) |
| Estoque: ficha, histórico de preço, vendido na loja | Sim | |
| Importar planilha ou texto colado, desfazer importação | Sim | |
| Fotos em massa | Sim | ver a pergunta 1 abaixo |
| Conhecimento (criar, editar, apagar com confirmação, Desfazer, atualizar consulta) | Sim | |
| Mensagens automáticas: Agora, No mês, Resultado, Base da loja, Regras | Sim | |
| Base de clientes: modelo, prévia, importar, desfazer | Sim | desfazer pede a palavra DESFAZER (no Streamlit, uma caixinha) |
| Recados do dono | Sim | |
| Registro: da loja e de todas, filtros | Sim | |
| Custos e preços: mês, 12 meses, implantação, preços, recalcular | Sim | |
| Ver como a loja: Atender, Leads, Resultado, Acompanhamento | Sim | |
| "Se o assistente não estiver achando um texto" (ajuda do conhecimento) | Não | texto de ajuda longo; fica para o OP5 se o Samuel quiser |

### Perguntas para o Samuel
1. Fotos em massa no Streamlit (`config_estoque_extras._fotos_em_massa`): o destino escolhido é casado com a
   lista da prévia, que vem em ordem alfabética, e os arquivos vão na ordem do envio. Se a pessoa escolher as
   fotos fora da ordem alfabética, a foto pode ir para o item errado. A API nova não tem isso (o destino vai junto
   com cada arquivo). Não mexi no Streamlit (fora do escopo).

## OP4 — Instagram no painel do operador (branches `operador-4` e `operador-web-4`, tags `op4` e `opw4`)

### agente-auto
- `app/instagram_painel.py` (só leitura; nenhuma regra nova): situação da conta (canal, chave), webhook do servidor
  configurado (só sim/não, o valor nunca sai), último comentário, respondidos na última hora contra o limite, os
  comentários da semana por situação; comentários tratados (o texto do comentário nunca é guardado); posts lidos e
  o item do catálogo que cada legenda cita, com o texto que iria (a MESMA `montar_mensagem` da resposta privada);
  "testar uma legenda" (nada é enviado); clientes juntados entre Instagram e WhatsApp; pedidos de exclusão de dados.
- API (contrato 0.4.0, 6 rotas novas em `rotas_instagram.py`) e o assunto `instagram` na Configuração (os 12 campos
  do grupo Instagram de `config_tela`; fora da lista da Configuração e sem Desfazer, como "Outros ajustes"). O limite
  de respostas privadas por hora continua em Plano e limites (é do operador).
- "Ligar post ao catálogo": o vínculo é a legenda (decisão IG2, Opção B: o assistente lê a legenda e procura no
  estoque). A tela mostra o item que cada post cita e deixa testar uma legenda antes de postar. Não criei vínculo
  manual post->item: seria regra nova (D2). Fica como pergunta.
- `tests/test_op4_api_operador.py`: 5 testes com a Meta FALSA do IG2 (nenhum pedido sai do computador), duas lojas,
  respostas conferidas com o contrato, salvar a configuração muda o tratamento do comentário, nada com emoji.
- Dados falsos gerados de respostas reais com a Meta falsa (`test_gerar_op4`); conferidor: tudo certo.

### leo-painel-web
- Tela Instagram (6 abas): Situação (conta, chave, webhook, números e gráfico da semana, o aviso do que falta para a
  conta real), Configuração, Comentários, Posts e catálogo (com "Testar uma legenda"), Clientes juntados e Pedidos de
  exclusão. Testes: `op4-instagram.test.tsx` (3).

### Suíte do OP4
- agente-auto: `python -m pytest -q` -> **3764 passed**, 105 deselected (24 min).
- leo-painel-web: `npm test` -> 137 passed; `npm run build` e `npm run build:operador` ok.

### O que precisa da conta real da Meta (não testado de verdade)
- App da Meta aprovado (revisão das permissões de mensagens e comentários), conta profissional da loja ligada a uma
  página, token de longa duração guardado no cofre ("Colar o token" em Canais).
- Endereço do webhook cadastrado no painel da Meta (verificação com `INSTAGRAM_VERIFY_TOKEN`, assinatura com
  `INSTAGRAM_APP_SECRET`) e o endereço público de exclusão de dados (`/dados/excluir`).
- Medir de verdade: limite de respostas privadas da Meta, atraso do webhook, leitura da legenda de anúncio.

### Perguntas para o Samuel
1. Quer um vínculo manual post -> item (para post sem o nome do item na legenda)? Hoje o vínculo é só a legenda.

## OP5 — Período de experiência e relatório (branches `operador-5` e `operador-web-5`, tags `op5` e `opw5`)

### agente-auto
- **Migração 33** (`experiencias`): uma linha por loja (início no dia da loja, dias, situação em_andamento /
  convertida / encerrada, hora de desligar). Tem `loja_id`: entrou na tranca (RLS `leo_por_loja` + chave para `lojas`).
  "Vencida" não é gravada: é a experiência em andamento depois do último dia (conta com o relógio único).
- **Chaves da loja (só o operador, `CHAVES_DO_OPERADOR`)**: `experiencia.dias_padrao` (14), `experiencia.cutucada`
  (ligada), `experiencia.primeiro_toque` (ligado), `experiencia.demais_toques`, `experiencia.reativacao`,
  `experiencia.pos_venda` (desligados). Grupo "Experiência" em `config_tela`; no painel novo é o assunto
  `experiencia` (tela própria, sem Desfazer); no Streamlit aparece em "Outros ajustes".
- **`app/experiencia.py`** (a regra): situação e contador; `envio_liberado` (cutucada, 1º toque, 2º/3º toques,
  reativação, pós-venda); iniciar (loja no ar e sem modo sombra: clientes reais), prorrogar N dias (vencida conta de
  hoje), converter, encerrar (pausa os envios na hora e desliga o atendimento na hora escolhida; conversa com resposta
  do assistente ou da equipe nas últimas 2 h continua). Só o operador; cada escolha no Registro, na mesma transação.
- **Onde liga**: cutucada (`jobs/cutucada.py`), toques (`elegibilidade._decidir`, motivo novo "Desligado durante o
  período de experiência"; a experiência é lida uma vez por loja na fotografia, para não fazer uma consulta por
  cliente), reativação e pós-venda (os dois trabalhos), atendimento (`estado_loja.pode_responder`, a mesma porta da
  loja em teste: vale para WhatsApp, Telegram, Instagram e comentários).
- **Avisos**: 3 dias antes, 1 dia antes, último dia e vencida. No painel (visão geral: contador na lista de lojas e
  alerta amarelo/vermelho) e no Telegram do operador (`verificar_alertas` no ciclo de alertas do relógio; uma vez por
  marco, com `avisos.avisar_uma_vez`; prorrogar gera marcos novos).
- **Relatório (D8)**, `app/experiencia_relatorio.py`, só leitura: conversas, fora do horário, tempo médio de resposta,
  visitas marcadas, chamados abertos/atendidos, clientes que voltaram depois da cutucada e do 1º toque (escreveram em
  até 7 dias), itens mais procurados, custo de IA. Cada número com a fonte; "não medido" quando não há dado (ex.: tempo
  de resposta sem nenhuma resposta). Fica dito o que não dá para medir: venda causada pelo assistente e visita sem
  agendamento.
- API (contrato 0.5.0): `GET /lojas/{id}/experiencia`, `POST .../iniciar|prorrogar|converter|encerrar`,
  `GET .../relatorio`; `experiencia` (opcional) em cada loja da visão geral; alerta `experiencia`.
- Testes: `tests/test_op5_experiencia.py` (21, relógio fixo, duas lojas): dias 1/11/13/14, vencida no 15, virada do
  dia no fuso da loja, prorrogar antes e depois de vencer, converter, encerrar (pausa, hora, conversa viva de 30 min e
  do vendedor seguem, parada de 5 h e cliente novo não, a outra loja não muda), hora no passado recusada, só operador,
  loja em teste e modo sombra recusados, avisos uma vez por marco, visão geral, relatório com números conferidos e
  "não medido", API com contrato e CSRF. Mais os cenários do Registro (`test_p6b`), o motivo novo (`test_s6`) e a
  migração (`test_pg1`, `test_se3_tranca`).

### leo-painel-web
- Tela **Período de experiência** (menu da loja): contador com barra de dias, aviso do dia, Converter / Prorrogar /
  Encerrar (cada um com janela de confirmação; encerrar pede dia e hora da loja), "O que fica ligado" (assunto
  `experiencia`) e o **Relatório** com botão "Imprimir ou salvar em PDF" (o menu e os botões somem na impressão).
- Visão geral: o contador aparece embaixo da situação de cada loja (vermelho quando vencida).
- Conserto achado na paridade: a visão geral e a lista de lojas mostravam o gasto de IA como "US$", mas o valor já
  vem em reais (como no Streamlit). Agora "R$".
- Testes: `op5-experiencia.test.tsx` (5).

### Suíte do OP5
- agente-auto: `python -m pytest -q` -> **3804 passed**, 105 deselected (26 min).
- leo-painel-web: `npm test` -> 142 passed; `npm run build` e `npm run build:operador` ok.

### Perguntas para o Samuel
1. Encerrar desliga também a resposta a comentários do Instagram (a mesma porta). Está certo assim?
2. "Voltou depois da cutucada/1º toque" conta quem escreveu em até 7 dias. Quer outra janela?

---

## Fechamento (07/12/2026)

- **Capturas** em `docs/capturas_maratona9/` (33 imagens): visão geral, lojas, implantação, configuração, estoque,
  mensagens, Instagram, experiência (situação e relatório), ver como a loja e custos, em 1280, 1440 e tablet (820).
  Feitas com os dados falsos (lojas fictícias), sem senha na tela.
- **Antes do Docker:** 11 peças rodando com os perfis **demo** e **telegram** (api-painel, backup, operador, porteiro,
  postgres, redis, relogio, simulador, telegram, vigia, webhook). Banco na versão 31: 5 lojas, 361 mensagens, 38 itens
  no estoque, 73 clientes, 154 linhas no Registro, 16 usuários (Capibaribe: 5 itens, 0 mensagens).
- **Backup cifrado:** `backups\leo_2026-12-07_230044.dump.cifrado`, conferido (`scripts/backup.py conferir`: restaurado
  num banco temporário, todas as contagens iguais, "Tudo igual").
- **Docker:** `docker compose --profile demo --profile telegram up -d --build` a partir de `operador-5`.
  - **Achado:** na 1ª tentativa o `migrar` não achou o banco ("failed to resolve host 'postgres'"). Causa: o
    `ip_range` novo da rede interna (conserto do porteiro sugerido na Maratona 8, entrou no OP1) fez o Docker recriar
    a rede, e o postgres voltou a ela sem o apelido `postgres`. Conserto sem mexer em código: recriar só o postgres e
    o redis (`up -d --force-recreate --no-deps postgres redis`; os dados ficam no volume) e repetir o `up`. Nenhuma
    peça além do banco ficou sem rodar por mais de uns minutos. No servidor, na 1ª subida com esta rede, pode
    acontecer o mesmo: o conserto é o mesmo.
  - O `migrar` aplicou **32 e 33** (schema **v33**). **O porteiro subiu de primeira** (sem o "Address already in use"
    da Maratona 8: o `ip_range` resolveu).
  - Resultado: **12 peças "healthy"** (as 11 + a nova `api-operador`). Contagens depois: **iguais** às de antes
    (inclusive a Capibaribe). Porta 8503 publicada só em `127.0.0.1`; `https://localhost:8503` abre a tela (o
    certificado é para "localhost": pelo número 127.0.0.1 o navegador não abre).
- **Energia:** script de manter acordado parado e suspensão/hibernação restauradas (15 min / 3 h) no fim.

---

## OPa — Conserto urgente do painel do operador (08/12/2026; branches `operador-a` e `operador-web-a`, tags `opa` e `opwa`)

O Samuel parou o teste da implantação: salvou "Dados e horário" e depois "Financiamento" na mesma loja e o
Financiamento foi recusado com "Outra pessoa salvou a configuração desta loja enquanto você editava", sozinho na tela.

### 1. "Outra pessoa salvou" com a pessoa sozinha
- **Passo 0 (reproduzido):** `tests/test_opa_painel.py::test_salvar_um_assunto_e_depois_outro_na_mesma_tela` deu
  409 no Financiamento antes do conserto.
- **Causa confirmada:** a versão que a tela mandava era a `versao_config` da loja INTEIRA (uma só para toda a config).
  O passo "Dados e horário" da implantação abre três formulários juntos (Identidade, Atendimento, Financiamento),
  cada um guardando a versão de quando abriu. Salvar um sobe a versão da loja e os outros dois ficam com a versão
  velha: o próximo salvar é recusado. O Streamlit não tinha o problema porque recarrega a tela inteira depois de
  salvar. Na aba Configuração, cada aba remonta e relê, por isso o defeito aparecia na implantação e em quem deixa
  telas abertas (ex.: Regras, Instagram, Experiência abertas em abas do navegador); renomear a loja também subia a
  versão.
- **Onde mais acontecia (testes antes do conserto):** Instagram, Regras, Experiência, Plano, Dados e Handoff
  salvos em sequência (409 no segundo), passos da implantação em sequência (409 no Atendimento), nome da loja
  seguido de salvar assunto (409). **Equipe, Estoque e Conhecimento NÃO tinham o problema:** a versão deles já é a
  do próprio registro (a pessoa, o item, o documento) e a tela usa a lista que volta do salvar (testes de editar um
  e depois outro, e o mesmo duas vezes, passam). Canais não tem versão.
- **Conserto (sem tirar a proteção):** a versão passou a ser **por assunto**: o último registro do histórico
  (`config_historico`) de um campo daquele assunto (`config_assunto.versao_do_assunto`). Só muda quando alguém
  salva, confirma ou desfaz um campo DESTE assunto. Ao salvar, `config_assunto.gravar_no_assunto` lê a loja,
  confere a versão do assunto e grava com a trava da loja inteira (`versao_esperada` = a versão da loja lida
  agora), sem janela entre os dois; se outro assunto foi salvo nesse meio-tempo, tenta de novo (até 3 vezes).
  Desfazer usa o mesmo caminho. Duas pessoas no MESMO assunto continuam recebendo o aviso (teste). Sem migração.
  O Streamlit não mudou nesse ponto (já recarregava).
- Contrato do operador **0.6.0** (só cresce): descrição de `versao` do assunto; campos opcionais novos abaixo.
  O gerador dos dados falsos passou a mandar a versão do próprio assunto (antes mandava a da Identidade para
  salvar o Atendimento, o que agora é conflito de verdade).

### 2. Taxa da simulação vinha preenchida com 1,9
- Risco: marcar "Valores confirmados com a loja" gravava 1,9% como taxa da loja sem ninguém digitar.
- `Campo.so_da_loja` (config_tela): o padrão do produto não vale sem a loja informar. Hoje só a taxa (a única
  chave que o código já trata como "não cadastrada" via `tem_valor_proprio`; teste garante a lista).
  A tela recebe `valor` vazio e `exemplo` ("1,90% ao mês") para mostrar apagado dentro do campo. Vazio ao salvar =
  ainda não informado: não grava o padrão nem tira o "a confirmar". Depois de informada, apagar é recusado.
- Vale também no Streamlit (campo vazio com exemplo apagado).
- Revisei os outros campos: nenhum outro padrão é tratado no código como "não vale". Ver pergunta 1.

### 3. Passos verdes na implantação sem nada feito
- Causa: o passo ficava verde quando "todos os obrigatórios estão feitos". Conhecimento (só item recomendado) e
  Base de clientes (só item opcional) não têm obrigatório, então ficavam verdes vazios.
- Agora a API manda `situacao` (feito / falta / opcional) e `situacao_rotulo`. Verde só quando TODOS os itens do
  passo estão feitos. Opcional por fazer aparece com círculo tracejado e "Recomendado, ainda não feito" ou
  "Opcional, ainda não feito". O "próximo passo" continua pulando os que não têm obrigatório faltando.
  Itens não obrigatórios por fazer têm círculo tracejado e, para leitor de tela, "ainda não feito" (não "falta").

### 4. Estoque vazio
- "Nenhum carro cadastrado." virou "Nenhum carro cadastrado ainda. Importe a planilha ou cadastre o primeiro.",
  com os botões "Importar a planilha" e "Cadastrar o primeiro".
- "cadastro feito neste painel" virou "De onde vêm os carros: o que a loja ou o operador cadastra ou importa aqui no
  painel; o sistema não busca o estoque em outro lugar." (o mesmo texto no Streamlit).

### Testes
- `tests/test_opa_painel.py` (15; suíte completa: **3818 passed**, 105 deselected, 38 min; leo-painel-web: `npm test` 147 passed, `build` e `build:operador` ok): assunto A e depois B, duas pessoas no mesmo assunto (valor e só confirmar),
  desfazer depois de salvar outro assunto, Regras/Instagram/Experiência/Plano/Dados/Handoff em sequência, nome da
  loja, implantação passo 1-2-3 em sequência, Equipe, Estoque e Conhecimento em sequência, taxa vazia e exemplo,
  confirmar com taxa vazia, situação dos passos, texto do estoque.
- leo-painel-web: `opa-conserto.test.tsx` (5): os três formulários do passo Dados e horário salvos em sequência
  (servidor falso com a regra nova), o mesmo assunto duas vezes, taxa vazia com exemplo, passos opcionais não
  verdes, estoque vazio.

### Perguntas para o Samuel
1. O horário da equipe vem com o padrão 09:00-18:00, segunda a sábado, e o assistente USA esse padrão mesmo sem a
   loja informar (o item "Horário e fuso" da implantação pede confirmação). Quer que o horário também venha vazio
   até a loja informar? Isso muda o atendimento (sem horário, o assistente não saberia quando a equipe está), por
   isso não mudei.
2. "Pulado" (marcar um passo opcional como pulado de propósito) não existe hoje: a tela mostra "Opcional, ainda não
   feito". Quer um botão "Pular" que vá ao Registro?

### Docker (08/12/2026)
- **Backup cifrado antes:** `backups\leo_2026-12-08_202718.dump.cifrado`, conferido ("Tudo igual"): 6 lojas
  (a Capibaribe 2 do Samuel incluída, sem mexer), 361 mensagens, 38 itens, 156 linhas no Registro, 17 usuários.
- `docker compose --profile demo --profile telegram up -d --build` a partir de `operador-a` e `operador-web-a`.
  Sem migração nova (schema segue **v33**); postgres e redis não foram recriados. **12 peças "healthy"** de primeira.
- Contagens depois: **iguais** às de antes (conferência de novo contra o mesmo backup: "Tudo igual").
  Código novo conferido dentro dos contêineres (API do operador e tela em `https://localhost:8503`).
- **Energia:** script de manter acordado parado e suspensão/hibernação na tomada restauradas (15 min / 3 h).
