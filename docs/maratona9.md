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
