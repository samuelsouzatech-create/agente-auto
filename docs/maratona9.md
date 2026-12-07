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
