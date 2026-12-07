# Painel do operador em React — estudo e desenho (Maratona 9, OP0)

Escrito em 07/12/2026, conferido no CÓDIGO (`operador.py`, `paginas/menu.py`, `paginas/comum.py`,
`paginas/form_config.py`, `paginas/operador_sessao.py` e os 19 arquivos de `paginas/operador/`), não nos diários.
Decisões que valem: D1 a D8 de 07/12/2026 (registradas em `docs/decisoes_e_roteiro.md`).

**Resumo:** o painel novo tem os MESMOS fluxos e as MESMAS regras do Streamlit (a API do operador chama as mesmas
funções de `app/`), com outra organização: um menu por tarefa (Visão geral, Lojas, Implantação, Configuração,
Estoque, Conhecimento, Instagram, Mensagens, Clientes, Ver como a loja, Registro, Custos), a loja escolhida sempre
visível no topo, busca de loja, e números e gráficos à vista. O Streamlit continua funcionando até o Samuel aprovar (D3).

---

## 1. Estudo do Streamlit (o que existe hoje, tela por tela)

**Como ele funciona por dentro (vale para TODAS as telas):**
- `operador.py` declara o **modo sistema** do banco (`banco.declarar_sistema`: vê todas as lojas, a tranca por loja
  libera) e define o **ator** a cada execução: `definir_ator(OPERADOR_NOME do .env, "operador", "painel")`. Sem login:
  só abre em 127.0.0.1 (porteiro, porta 8502). Toda função de `app/` que grava lê esse ator (Registro).
- **Lateral:** botão "Nova loja", seletor de loja (`app.lojas_admin.listar_lojas`), "Agindo como: <nome>".
- **Avisos:** depois de cada ação, uma faixa verde/amarela/vermelha (`avisar` + `st.rerun`).
- **Conflito de edição** (Configuração, Equipe, Estoque, Conhecimento): cada formulário guarda a versão que mostrou;
  se outra pessoa salvou no meio, NADA grava e aparece "Carregar os valores atuais" (`ConflitoDeVersao`, `PessoaMudou`,
  `CarroMudou`, `DocumentoMudou`).
- **Confirmações destrutivas:** caixinha "Confirmo..." (apagar preço, desfazer importação, apagar documento,
  reiniciar demo) ou digitar o nome da loja (Colocar no ar).

### 1.1 Geral
| Tela | Mostra | Botões e o que gravam | Funções de `app/` | Regras |
|---|---|---|---|---|
| **Visão geral** (`visao_geral.py`) | Saúde (banco, Redis, relógio, IA, canais: emoji + texto + detalhes), "Precisa de atenção" (alertas vermelho/amarelo), tabela de lojas. Atualiza a cada 30 s. | Clicar numa linha abre o Resumo da loja. Não grava. | `visao_geral.visao_geral()` | — |
| **Custos e preços** (`custos_precos.py`) | Aviso de preço faltando; custo por loja no mês escolhido; últimos 12 meses (todas ou uma loja); custo da implantação (teste) de cada loja; histórico de preços. | **Recalcular este mês**; **Salvar preço** (item, valor, moeda, vale a partir de); **Apagar preço** (com caixinha). Gravam `precos`, recalculam `uso_custos`, vão para o Registro sem loja. | `custos_precos.precos_faltando, meses_para_escolher, custos_do_mes, linhas_do_mes, recalcular_mes, opcoes_de_loja, ultimos_12_meses, implantacao_de_todas, historico_de_precos, itens_de_preco, cadastrar_preco, apagar_preco`; `precos.MOEDAS` | Salvar/apagar recalcula na mesma transação; erro = nada gravado. |
| **Nova loja** (janela) | Nome, cidade, fuso (Brasil), segmento. | **Criar loja** → `lojas` + Registro; nasce "Em teste" e abre o Resumo. | `lojas_admin.criar_loja, FUSOS_DO_BRASIL, rotulo_segmento`; `segmentos.segmentos_disponiveis` | `LojaInvalida`, `SoOperador`. |

### 1.2 Loja (a escolhida na lateral)
| Tela | Mostra | Botões e o que gravam | Funções de `app/` | Regras |
|---|---|---|---|---|
| **Resumo** (`resumo.py`) | Chave geral de envio real do servidor (verde/amarelo). **Em teste:** ordem dos passos, checklist (item, nível, ajuda, detalhe, marcado por/quando), números de teste. **No ar:** números de hoje e do mês (conversas, passados ao vendedor, visitas, vendas), alertas da loja, últimas mudanças. Sempre: mensagens sem resposta nas últimas 24 h. Loja demo: "Reiniciar demo". | **Marcar como feito** / **Desmarcar** (itens manuais, com observação) → `checklist_implantacao`; **Cadastrar número de teste**; **Colocar no ar** (digitar o nome; só com obrigatórios verdes) → `estado_lojas`; **Reiniciar demo** (caixinha; senhas novas mostradas 1 vez). | `estado_loja.situacao_da_loja, listar_numeros_de_teste, cadastrar_numero_de_teste`; `implantacao.checklist, ORDEM_DOS_PASSOS, marcar_item, desmarcar_item, faltando_para_o_ar, colocar_no_ar`; `resumo_loja.resumo_hoje_e_mes, alertas_da_loja, ultimas_mudancas`; `modo_envio.chave_geral_na_tela`; `recebidas.sem_resposta`; `demo.reiniciar_demo`; `pessoas_de_teste.criar_pessoas_de_teste` | Colocar no ar não tem volta; `ConfirmacaoErrada`, `ChecklistIncompleto`, `ItemInvalido`, `SoOperador`, `LojaNaoEDemo`, `LojaComCanalReal`. |
| **Ver como a loja** (`ver_como.py`) — 4 abas | Faixa: em teste = "você pode agir pela loja" / no ar = "só ver". **Atender:** contadores, escolher conversa, cartão do cliente, histórico. **Leads:** período (7/30/90), busca, contagem por etapa, lista paginada. **Resultado:** período, números (conversas, fora do horário, 1ª resposta, até o vendedor assumir, passados, visitas, vendas), funil, por dia. **Acompanhamento:** pausa (situação), fila de quem será procurado, marcados para não enviar, histórico de pausas. | Só com a loja EM TESTE (`permissoes.exigir_pode_agir`): **Assumir**, **Devolver ao Léo**, **Responder** (sai pelo canal), **Registrar venda**, **Não enviar esta mensagem**, **Não procurar mais**, **Desfazer** marcado. Em qualquer estado: **Pausar / Retomar os envios**. | `ver_como.situacao_para_tela, conversas_para_atender`; `painel_leitura.cartao_do_lead, etapas_dos_leads, resultado_do_periodo`; `mensagens.historico_do_lead`; `handoff.assumir_conversa, devolver_ao_agente`; `envio_painel.enviar_pelo_painel`; `vendas.registrar_venda, vendas_do_lead`; `estoque.listar_estoque`; `pausa.situacao, pausar, retomar, historico`; `painel_envios.fila`; `bloqueios.bloquear, listar_ativos, desfazer, descricao`; `apresentacao.nomes_dos_clientes` | A regra está em `app/permissoes` (a tela só esconde o botão). Só quem assumiu responde; simulador não recebe. |
| **Configuração** (`configuracao.py` + `form_config.py`) — assunto por assunto | Identidade (+ nome da loja), Atendimento, Handoff, Financiamento, Plano e limites (+ passos do pós-venda): campos de `config_tela`, "a confirmar", última alteração, Desfazer com prévia. | **Salvar <assunto>** (caixinha "confirmado com a loja"), **Desfazer**, **Carregar os valores atuais**, **Salvar nome**, **Ligar/Desligar passo** da régua (desligar cancela os agendados). | `config_tela.campos_do_assunto, para_tela, mudancas_da_tela, texto_confirmar, traduzir_erro, NOTAS_ASSUNTO`; `lojas.salvar_config, pendentes`; `config_assunto.ultima_alteracao, o_que_desfazer, desfazer_ultima`; `lojas_admin.renomear_loja`; `regua.passos_para_tela, ligar_passo` | Dono do campo e validação no `salvar_config`; proteção de versão. |
| ↳ **Equipe** (`config_equipe.py`) | Pessoas (papel, avisos, ativa), resumo. | **Cadastrar pessoa**, **Salvar**, **Desativar/Reativar**, **Gerar link de senha** (mostrado 1 vez), **Descobrir o número do Telegram** (link). | `equipe_canais.equipe_da_loja, resumo_da_equipe, ultima_alteracao`; `usuarios.criar_usuario, atualizar_usuario, definir_ativo, PAPEIS`; `links_senha.gerar_link_pelo_operador`; `codigos_telegram.link_para` | Nada é apagado; conflito por pessoa. |
| ↳ **Canais** (`config_canais.py`) | Canais (situação, chave encontrada, última mensagem, "Bot ouvindo"), números de teste. | **Ligar canal**, **Colar o token** (só grava no cofre), **Testar conexão**, **Desativar/Reativar canal**, **Cadastrar/Desativar número de teste**, **Descobrir o número do Telegram de quem vai testar**. | `equipe_canais.canais_da_loja, numeros_de_teste_da_loja, testar_conexao, guardar_token_do_canal, validar_canal_novo`; `canais.cadastrar_canal, desativar_canal_da_loja, reativar_canal_da_loja`; `estado_loja.cadastrar_numero_de_teste, desativar_numero_de_teste`; `servico_bots.bot_ouvindo`; `codigos_telegram.link_para` | Token nunca volta para a tela; canal de outra loja recusado. |
| ↳ **Estoque** (`config_estoque.py` + `config_estoque_extras.py`) | Carros (com ou sem vendidos), fotos, última alteração, Desfazer. ES1/ES2: importar, fotos em massa, ficha, histórico de preço, vendido na loja. | **Cadastrar carro**, **Salvar**, **Desfazer**, **Importar** (prévia → confirmar → desfazer a última), **Fotos em massa**, **Salvar ficha**, **Vendido na loja**. | `estoque.adicionar_carro, atualizar_carro, OPCOES_*`; `estoque_conhecimento.estoque_da_loja, o_que_desfazer, desfazer_ultima, ultima_alteracao`; `fotos.refs_do_carro, ler`; `importar_estoque.*`; `fotos_em_massa.previa, confirmar`; `estoque.ler_ficha, salvar_ficha, historico_de_preco, vender_no_balcao, campos_da_ficha` | Vendido só pela conversa (registrar_venda); balcão com motivo. **Hoje com km/câmbio escritos na tela** (D6 pede os campos do ramo). |
| ↳ **Conhecimento** (`config_conhecimento.py`) | Documentos, última alteração, Desfazer. | **Novo**, **Salvar**, **Apagar** (caixinha), **Desfazer**, **Atualizar a consulta do assistente**. | `conhecimento.salvar_documento, apagar_documento, reindexar_loja`; `estoque_conhecimento.documentos_da_loja, o_que_desfazer, desfazer_ultima` | Índice que falha: o texto grava e avisa. |
| ↳ **Outros ajustes** | 12 campos `instagram.*` e `dados.retencao_dias`. | **Salvar** (sem Desfazer). | `config_tela.campos_de_outros_ajustes`; `lojas.salvar_config` | — |
| **Mensagens automáticas** (`mensagens_automaticas.py`) — 5 abas | Chave geral do servidor. **Agora:** quem pode receber, uso do limite mensal, modo, reativação de hoje, motivos, lista filtrável. **No mês:** registros por tipo. **Resultado e histórico:** enviadas, responderam, agendaram, custo Meta; o que saiu; pausas. **Base da loja:** pós-venda da base, reativação (fila, montar, cancelar, últimos). **Regras:** campos `envio_real.*`, `remarketing.*`, `pos_venda.*`. | **Agendar pós-venda da base**, **Montar fila de reativação**, **Cancelar a fila**, **Salvar Regras das mensagens**. | `mensagens_automaticas.situacao_agora, gravado_no_mes, TIPOS, AVISO_NO_MES`; `painel_envios.uso_diario_reativacao, resultado_do_mes, historico, TIPOS, ROTULOS_ESTADO`; `pausa.historico`; `base_pos_venda.resumo, agendar_base`; `reativacao.resumo, montar_fila, cancelar_fila, listar, OPCOES_MESES, PUBLICOS, MOTIVOS`; `config_tela.campos_das_regras` | `AcaoNaoPermitida` (loja no ar). |
| **Base de clientes** (`base_clientes.py`) | Contatos, com autorização, compras; modelo; prévia (lidas, contatos, compras, recusadas, avisos); importações feitas. | **Baixar modelo**, escolher arquivo (prévia, nada grava), **Importar** (declaração de autorização), **Desfazer** importação (caixinha). | `importacao.resumo_da_base, MODELO_CSV, ler_planilha, importar, listar_importacoes, desfazer_importacao` | Sem autorização: o contato fica, mas a loja não manda mensagem por iniciativa própria. |
| **Recados do dono** (`recados.py`) | Recados (situação, validade, autor). | **Desativar**. | `recados.listar_recados, desativar_recado` | Quem cria é o dono pelo Léo. |
| **Registro** (`registro.py`) | Quem fez o quê, antes e depois. Esta loja ou todas; filtros pessoa, ação, período. | — | `registro_leitura.*`; `registro_tela.linhas_do_registro, periodo_padrao, LIMITE_TELA` | Até 500 linhas. |

### 1.3 O que está confuso, escondido, repetido ou lento
1. **Instagram escondido** em Configuração > "Outros ajustes", misturado com o prazo de guarda das conversas; sem a
   situação da conta, sem os comentários tratados, sem os clientes unidos, sem os pedidos de exclusão da Meta.
2. **Implantação espalhada** por 6 telas (Nova loja, Configuração > 5 assuntos, Canais, Plano e limites, Resumo); a
   "ordem dos passos" é um texto dentro de um expansor; o checklist não leva até o lugar de cada item.
3. **Números de teste em dois lugares** (Resumo e Canais), com o mesmo formulário.
4. **Pausa em dois lugares** (Ver como a loja > Acompanhamento e o histórico em Mensagens automáticas).
5. **"Ver como a loja" é um segundo painel inteiro** dentro do operador (4 abas), longe do Resumo.
6. **Visão geral** é uma tabela sem gráfico: não se vê de relance quem está em teste, no ar ou com problema; clicar na
   linha troca a loja e muda de tela sem aviso.
7. **Seleção de loja** é um selectbox na lateral, sem busca; com muitas lojas fica lento de achar.
8. **Lento:** cada clique refaz a tela inteira (Streamlit); listas grandes sem filtro (Leads paginado, mas a fila de
   mensagens e o estoque não).
9. **Estoque com campos de carro escritos na tela** (km, câmbio): contraria a regra do ramo para a tela nova (D6).
10. **Desfazer** existe em alguns assuntos e em outros não ("Outros ajustes", Regras das mensagens).
11. **Custos e preços**: os 12 meses ficam atrás de um botão; o mês só em tabela.
12. **Login:** o operador não tem login (só o nome do `.env`); quem abre a porta 8502 age como o operador.

---

## 2. Mapa de navegação (menu lateral)

```
┌ Léo · Operador ───────────────────────────── [Buscar loja (Ctrl+K)] [Loja: Capibaribe ▾] [Samuel ▾ Sair]
│
├ Visão geral            (todas as lojas: saúde, lojas de relance, alertas, gasto do dia)
├ Lojas                  (lista com filtros; ficha da loja)
│
├ ─ LOJA ESCOLHIDA ─
├ Implantação            (passo a passo guiado; "Colocar no ar")      [some quando a loja está no ar]
├ Resumo                 (números da loja, alertas, sem resposta, experiência)
├ Configuração           (assuntos: Identidade, Atendimento, Handoff, Financiamento, Plano e limites, Equipe, Canais, Dados)
├ Estoque                (lista, ficha do ramo, importar, fotos em massa, vendido na loja, histórico de preço)
├ Conhecimento           (documentos, atualizar a consulta)
├ Instagram              (conta, comentários, posts, tratados, unidos, exclusões)          [OP4]
├ Mensagens automáticas  (Agora, No mês, Resultado, Base da loja, Regras, Pausa)
├ Clientes               (Base de clientes: importar, importações)
├ Recados do dono
├ Ver como a loja        (Atender, Leads, Resultado, Acompanhamento)
├ Registro               (esta loja / todas)
│
├ ─ GERAL ─
└ Custos e preços
```
A loja escolhida fica no topo (nome + situação colorida: Em teste, No ar, Experiência, Experiência vencida) e no
endereço (`/lojas/4/estoque`): dá para abrir duas lojas em duas abas do navegador e copiar o link.

---

## 3. Cada tela: o que mostra e as ações

- **Entrar** — e-mail e senha; erro sempre igual ("E-mail ou senha não conferem"); muitas tentativas: "Aguarde alguns
  minutos". Sem "esqueci a senha" (a senha do operador é redefinida pelo script, de propósito).
- **Visão geral** — cartões de saúde (banco, Redis, relógio, vigia, backup, fila durável, IA, canais) com cor e texto;
  números de relance (lojas no ar, em teste, em experiência; conversas hoje; chamados esperando; gasto de IA do dia);
  gráfico de barras das lojas por situação; lista das lojas com situação, conversas de hoje, alertas e gasto do dia
  (clicar abre a loja); "Precisa de atenção". Atualiza a cada 30 s (sem recarregar a página).
- **Lojas** — tabela com busca, filtro por situação (em teste / no ar / experiência / vencida), ordenar por nome,
  conversas ou alerta; **Nova loja** (janela); clicar abre a **ficha da loja**: situação, checklist em barra de
  progresso, números do mês, canais, equipe e atalhos para cada tela.
- **Implantação (guiada)** — os passos do `app/implantacao.py` como um caminho: 1 Dados e horário · 2 Equipe ·
  3 Canais (ligar canal, colar o token, descobrir o número) · 4 Números de teste · 5 Estoque · 6 Conhecimento ·
  7 Régua e envios (módulos, limite mensal, passos do pós-venda) · 8 Teste de conversa e contrato · 9 Revisão final ·
  10 Colocar no ar. Cada passo mostra o que falta e POR QUÊ (o `detalhe` do checklist), grava a cada passo (os mesmos
  formulários da Configuração), dá para parar e voltar (o estado está no banco, não na tela). A barra mostra
  obrigatório x recomendado x opcional.
- **Resumo** — chave geral do servidor; números de hoje e do mês (cartões + gráfico de 30 dias); alertas; mensagens sem
  resposta; últimas mudanças; contador da experiência (OP5); "Reiniciar demo" na loja demo.
- **Configuração** — assuntos numa coluna; cada assunto: campos do `config_tela` (o tipo do campo decide o componente:
  texto, número, sim/não, opção, dias da semana), "a confirmar", última alteração, **Salvar** (com a caixinha de
  confirmação), **Desfazer** (com a prévia do que volta), aviso de conflito com "Carregar os valores atuais". Equipe e
  Canais como hoje (cartões); "Dados" = prazo de guarda das conversas (sai de "Outros ajustes").
- **Estoque** — lista com busca e filtro de situação, foto de capa; ficha do carro com os campos que a API manda a
  partir do pacote do ramo (D6); fotos (enviar arquivo, colar link, ordem, apagar); importar (prévia/confirmar/desfazer);
  fotos em massa; vendido na loja (motivo); histórico de preço (gráfico de linha + tabela); Desfazer.
- **Conhecimento** — lista; editor com título e texto; apagar (confirmação); Desfazer; "Atualizar a consulta do
  assistente" com o resultado.
- **Instagram (OP4)** — conta ligada e situação do webhook; comentários (liga/desliga, palavras, posts que valem,
  limite por hora); ligar post a item do catálogo; comentários tratados com o resultado; clientes unidos Instagram +
  WhatsApp; pedidos de exclusão da Meta.
- **Mensagens automáticas** — as 5 abas de hoje + a **Pausa** (que hoje fica em Ver como a loja; o botão continua lá
  também). Gráfico do uso do limite mensal (barra) e do resultado (enviadas/responderam/agendaram).
- **Clientes** — Base de clientes igual (modelo, arquivo, prévia, autorização, importar, desfazer com confirmação).
- **Recados do dono** — lista com situação e "Desativar".
- **Ver como a loja** — as 4 abas; faixa "em teste: você age pela loja" / "no ar: só ver"; botões só quando a API
  diz que pode (`acoes`), e a API recusa mesmo assim (`exigir_pode_agir`).
- **Registro** — filtros (esta loja/todas, pessoa, tipo de ação, período), tabela.
- **Custos e preços** — gráfico dos 12 meses (barras), custo do mês por loja, implantação, preços (novo, apagar com
  confirmação), Recalcular.

---

## 4. Tabela de PARIDADE (toda função do Streamlit → onde fica no React)

Legenda da coluna "Parte": em que parte da maratona entra. Nada some: o que não entra está explicado no fim.

| # | Streamlit (tela › ação) | React (tela › ação) | Parte |
|---|---|---|---|
| 1 | Lateral › seletor de loja | Topo › troca de loja + busca (Ctrl+K) + Lojas | OP1 |
| 2 | Lateral › "Agindo como" (nome do .env) | Topo › nome de quem entrou (login próprio, D4) | OP1 |
| 3 | Lateral › Nova loja | Lojas › Nova loja (e Implantação › passo 0) | OP2 |
| 4 | Visão geral › saúde | Visão geral › cartões de saúde (+ vigia, backup, fila) | OP1 |
| 5 | Visão geral › Precisa de atenção | Visão geral › Precisa de atenção | OP1 |
| 6 | Visão geral › tabela de lojas (clique abre o Resumo) | Visão geral › lojas de relance; Lojas › tabela | OP1/OP2 |
| 7 | Custos › preço faltando | Custos › aviso | OP3 |
| 8 | Custos › custo por loja no mês | Custos › mês (tabela + barras) | OP3 |
| 9 | Custos › Recalcular este mês | Custos › Recalcular | OP3 |
| 10 | Custos › últimos 12 meses | Custos › 12 meses (gráfico) | OP3 |
| 11 | Custos › implantação | Custos › implantação | OP3 |
| 12 | Custos › histórico de preços | Custos › preços | OP3 |
| 13 | Custos › Salvar preço | Custos › Novo preço | OP3 |
| 14 | Custos › Apagar preço (caixinha) | Custos › Apagar (confirmação) | OP3 |
| 15 | Resumo › chave geral do servidor | Resumo e Implantação › faixa | OP2 |
| 16 | Resumo › ordem dos passos | Implantação › os passos | OP2 |
| 17 | Resumo › checklist | Implantação › cada passo; Lojas › ficha (progresso) | OP2 |
| 18 | Resumo › Marcar/Desmarcar item manual | Implantação › passo 8 (marcar/desmarcar) | OP2 |
| 19 | Resumo › Cadastrar número de teste | Implantação › passo 4; Configuração › Canais | OP2 |
| 20 | Resumo › Colocar no ar (digitar o nome) | Implantação › passo 10 | OP2 |
| 21 | Resumo › números hoje/mês (no ar) | Resumo › cartões + gráfico | OP2 |
| 22 | Resumo › alertas da loja | Resumo › alertas | OP2 |
| 23 | Resumo › últimas mudanças | Resumo › últimas mudanças | OP2 |
| 24 | Resumo › sem resposta (24 h) | Resumo › sem resposta | OP2 |
| 25 | Resumo › Reiniciar demo (senhas 1 vez) | Resumo › Loja de demonstração | OP2 |
| 26 | Ver como › faixa pode/não pode agir | Ver como › faixa | OP3 |
| 27 | Ver como › Atender (lista, cartão, histórico) | Ver como › Atender | OP3 |
| 28 | Ver como › Assumir / Devolver | Ver como › Atender › botões | OP3 |
| 29 | Ver como › Responder | Ver como › Atender › responder | OP3 |
| 30 | Ver como › Registrar venda | Ver como › Atender › Registrar venda | OP3 |
| 31 | Ver como › Leads (período, busca, etapas, lista) | Ver como › Leads | OP3 |
| 32 | Ver como › Resultado (período, números, funil, por dia) | Ver como › Resultado (gráficos) | OP3 |
| 33 | Ver como › Pausar / Retomar | Ver como › Acompanhamento; Mensagens › Pausa | OP3 |
| 34 | Ver como › fila de quem será procurado | Ver como › Acompanhamento | OP3 |
| 35 | Ver como › Não enviar / Não procurar mais | Ver como › Acompanhamento | OP3 |
| 36 | Ver como › marcados + Desfazer | Ver como › Acompanhamento | OP3 |
| 37 | Ver como › histórico de pausas | Ver como › Acompanhamento; Mensagens › Pausa | OP3 |
| 38 | Configuração › Identidade/Atendimento/Handoff/Financiamento/Plano e limites › Salvar | Configuração › assunto › Salvar | OP2 |
| 39 | Configuração › Desfazer (prévia) | Configuração › Desfazer | OP2 |
| 40 | Configuração › conflito + Carregar os valores atuais | Configuração › aviso de conflito | OP2 |
| 41 | Configuração › "a confirmar" e última alteração | Configuração › selos | OP2 |
| 42 | Configuração › Identidade › Nome da loja | Configuração › Identidade › Nome da loja | OP2 |
| 43 | Configuração › Plano e limites › passos do pós-venda (Ligar/Desligar) | Configuração › Plano e limites › passos | OP2 |
| 44 | Equipe › Cadastrar pessoa | Configuração › Equipe | OP2 |
| 45 | Equipe › Salvar pessoa (conflito) | Configuração › Equipe | OP2 |
| 46 | Equipe › Desativar/Reativar | Configuração › Equipe | OP2 |
| 47 | Equipe › Gerar link de senha (1 vez) | Configuração › Equipe | OP2 |
| 48 | Equipe › Descobrir o número do Telegram | Configuração › Equipe | OP2 |
| 49 | Canais › lista (situação, chave, última, bot ouvindo) | Configuração › Canais | OP2 |
| 50 | Canais › Ligar canal | Configuração › Canais | OP2 |
| 51 | Canais › Colar o token | Configuração › Canais | OP2 |
| 52 | Canais › Testar conexão | Configuração › Canais | OP2 |
| 53 | Canais › Desativar/Reativar canal | Configuração › Canais | OP2 |
| 54 | Canais › números de teste (lista, desativar, cadastrar, descobrir) | Configuração › Canais | OP2 |
| 55 | Estoque › lista (com/sem vendidos), fotos | Estoque › lista | OP3 |
| 56 | Estoque › Cadastrar / Salvar carro (conflito) | Estoque › ficha (campos do ramo, D6) | OP3 |
| 57 | Estoque › Desfazer | Estoque › Desfazer | OP3 |
| 58 | Estoque › Importar (prévia, confirmar, desfazer a última, texto) | Estoque › Importar | OP3 |
| 59 | Estoque › Fotos em massa | Estoque › Fotos em massa | OP3 |
| 60 | Estoque › Ficha, histórico de preço, Vendido na loja | Estoque › ficha | OP3 |
| 61 | Conhecimento › Novo / Salvar / Apagar / Desfazer | Conhecimento | OP3 |
| 62 | Conhecimento › Atualizar a consulta do assistente | Conhecimento | OP3 |
| 63 | Outros ajustes › instagram.* | Instagram › Comentários e conta | OP4 |
| 64 | Outros ajustes › dados.retencao_dias | Configuração › Dados | OP2 |
| 65 | Mensagens › Agora | Mensagens › Agora | OP3 |
| 66 | Mensagens › No mês | Mensagens › No mês | OP3 |
| 67 | Mensagens › Resultado e histórico (+ pausas) | Mensagens › Resultado | OP3 |
| 68 | Mensagens › Base da loja › Agendar pós-venda da base | Mensagens › Base da loja | OP3 |
| 69 | Mensagens › Base da loja › Montar / Cancelar fila de reativação, últimos | Mensagens › Base da loja | OP3 |
| 70 | Mensagens › Regras › Salvar | Mensagens › Regras | OP3 |
| 71 | Base de clientes › indicadores, modelo, prévia, Importar (autorização) | Clientes | OP3 |
| 72 | Base de clientes › importações + Desfazer (caixinha) | Clientes | OP3 |
| 73 | Recados › lista + Desativar | Recados do dono | OP3 |
| 74 | Registro › esta loja / todas, filtros | Registro | OP3 |
| 75 | Paginação das listas | Paginação + busca nas listas | OP1+ |

---

## 5. Design system

- **Cores** (tokens no Tailwind do operador, separados dos do lojista): fundo `#F6F7F9`, superfície branca, texto
  `#1F2937`, texto fraco `#6B7280`, borda `#E5E7EB`; marca **azul-petróleo** `#0F5C6E` (ação principal); estados:
  verde `#15803D` (no ar, ok), âmbar `#B45309` (em teste, atenção), vermelho `#B91C1C` (falha, destrutivo), violeta
  `#6D28D9` (experiência). Contraste AA em todos os pares de texto.
- **Tipografia:** a do sistema (`system-ui`, Segoe UI no Windows) — sem fonte baixada; tamanhos 12/14/16/20/24; números
  com algarismos de mesma largura (`tabular-nums`).
- **Componentes:** Botão (principal, secundário, perigo, fantasma), Campo (texto, número, sim/não, opção, dias),
  Cartão, Cartão de número (com variação), Selo de situação, Tabela (cabeçalho fixo, linha clicável), Abas, Janela,
  Confirmação destrutiva (digitar a palavra ou marcar a caixinha), Faixa de aviso, Barra de progresso, Gráficos em SVG
  (barras, linha, rosca) com texto alternativo.
- **Estados:** carregando (esqueleto cinza, nunca tela branca), vazio (texto que diz o próximo passo: "Nenhum carro
  ainda. Importe a planilha ou cadastre o primeiro."), erro (faixa vermelha com a mensagem da API e "Tentar de novo"),
  sem permissão (texto do motivo que a API manda).
- **Confirmações destrutivas:** colocar no ar (digitar o nome), apagar preço/documento, desfazer importação, reiniciar
  demo, encerrar experiência: sempre com o que vai acontecer escrito antes do botão.
- **Tamanhos:** feito para 1280 e 1440 px (menu fixo de 240 px + conteúdo até 1200 px); no tablet (768–1024) o menu
  vira gaveta e as tabelas rolam na horizontal.
- **Sem texto técnico** (CLAUDE.md, regra 7): nada de id, UTC, nome de arquivo ou comando.

## 6. Bibliotecas (coerentes com o leo-painel-web)

| Escolha | Por quê |
|---|---|
| React 18 + TypeScript + Vite 6 | as mesmas do painel do lojista: o Samuel e o analista já conhecem; um `vite.config` próprio dá o build SEPARADO (D5). |
| react-router-dom 6 | já instalado; a loja no endereço (`/lojas/:id/...`). |
| Tailwind 3 | já instalado; tokens próprios do operador num `tailwind.operador.config.ts`. |
| Vitest + Testing Library | já instalados; os testes do operador rodam no mesmo `npm test`. |
| openapi-typescript | já instalado; tipos gerados de `contrato/operador.yaml` (proibido escrever tipo à mão). |
| Gráficos em SVG feitos no projeto (sem biblioteca) | os gráficos são simples (barras, linha, rosca); uma biblioteca (Recharts ~100 kB) não compensa e seria mais uma dependência a auditar (SE1: pip-audit/npm audit). |
| Nenhuma biblioteca de componentes | o painel do lojista não usa; manter o mesmo padrão e o pacote pequeno. |

## 7. API do operador (prefixo `/api/operador/v1`, contrato em `docs/api/operador.yaml`)

Separada da API do lojista (outro processo, `app/api_operador/`, serviço Docker `api-operador`, porta interna 8003).
Roda em **modo sistema** do banco (vê todas as lojas, como o Streamlit) e define o ator de cada pedido:
`como(<nome do operador logado>, "operador", "painel")`. Toda escrita exige o cabeçalho `X-CSRF-Token`.
Erro de regra de `app/` vira 409/422 com a mensagem pronta da função (a mesma que o Streamlit mostrava).

| Rota | Função de `app/` | Parte |
|---|---|---|
| `POST /auth/login`, `POST /auth/sair`, `GET /auth/eu` | `autenticacao.autenticar, origem_bloqueada, bloqueado_por_tentativas` + `app/sessoes_operador` (novo) | OP1 |
| `GET /visao-geral` | `visao_geral.visao_geral` + saúde do vigia/backup/fila (`backup_diario.ler_estado/problemas`, `fila`) | OP1 |
| `GET /lojas` | `lojas_admin.listar_lojas` + `estado_loja.situacao_da_loja` + `resumo_loja.resumo_hoje_e_mes` | OP1 |
| `POST /lojas` | `lojas_admin.criar_loja` | OP2 |
| `GET /lojas/{id}` | `lojas.carregar_loja`, `estado_loja.situacao_da_loja`, `implantacao.checklist` | OP2 |
| `GET /lojas/{id}/implantacao` | `implantacao.checklist, ORDEM_DOS_PASSOS, faltando_para_o_ar`; `modo_envio.chave_geral_na_tela` | OP2 |
| `POST/DELETE /lojas/{id}/implantacao/itens/{chave}` | `implantacao.marcar_item, desmarcar_item` | OP2 |
| `POST /lojas/{id}/no-ar` | `implantacao.colocar_no_ar` | OP2 |
| `GET /lojas/{id}/resumo` | `resumo_loja.*`, `recebidas.sem_resposta` | OP2 |
| `POST /lojas/{id}/demo/reiniciar` | `demo.reiniciar_demo`, `pessoas_de_teste.criar_pessoas_de_teste` | OP2 |
| `GET /lojas/{id}/configuracao/{assunto}`, `PUT` (salvar), `POST .../desfazer` | `config_tela.*`, `lojas.salvar_config`, `config_assunto.*` | OP2 |
| `PUT /lojas/{id}/nome` | `lojas_admin.renomear_loja` | OP2 |
| `GET /lojas/{id}/regua`, `POST /lojas/{id}/regua/{passo}` | `regua.passos_para_tela, ligar_passo` | OP2 |
| `GET/POST /lojas/{id}/equipe`, `PUT .../equipe/{pessoa}`, `POST .../ativo`, `.../link-senha`, `.../telegram` | `equipe_canais.*`, `usuarios.*`, `links_senha.gerar_link_pelo_operador`, `codigos_telegram.link_para` | OP2 |
| `GET/POST /lojas/{id}/canais`, `.../token`, `.../testar`, `.../ativo` | `equipe_canais.*`, `canais.*`, `servico_bots.bot_ouvindo` | OP2 |
| `GET/POST/DELETE /lojas/{id}/numeros-de-teste`, `.../telegram` | `estado_loja.*`, `codigos_telegram.link_para` | OP2 |
| `/lojas/{id}/estoque/...` (lista, carro, ficha, fotos, importar, fotos em massa, balcão, histórico, desfazer) | `estoque.*`, `estoque_conhecimento.*`, `importar_estoque.*`, `fotos_em_massa.*`, `fotos.*` | OP3 |
| `/lojas/{id}/conhecimento/...` | `conhecimento.*`, `estoque_conhecimento.*` | OP3 |
| `/lojas/{id}/mensagens/...` (agora, mes, resultado, base, regras, pausa) | `mensagens_automaticas.*`, `painel_envios.*`, `base_pos_venda.*`, `reativacao.*`, `pausa.*` | OP3 |
| `/lojas/{id}/clientes/...` (base, prévia, importar, desfazer) | `importacao.*` | OP3 |
| `/lojas/{id}/recados` | `recados.listar_recados, desativar_recado` | OP3 |
| `/registro` (loja ou todas) | `registro_leitura.*`, `registro_tela.*` | OP3 |
| `/custos/...` | `custos_precos.*` | OP3 |
| `/lojas/{id}/ver-como/...` (conversas, conversa, assumir, devolver, responder, venda, leads, resultado, fila, bloqueios) | `ver_como.*`, `painel_leitura.*`, `mensagens.historico_do_lead`, `handoff.*`, `envio_painel.*`, `vendas.*`, `bloqueios.*`, `painel_envios.fila` | OP3 |
| `/lojas/{id}/instagram/...` | `instagram_*` (OP4) | OP4 |
| `/lojas/{id}/experiencia/...` e `/lojas/{id}/relatorio-experiencia` | `experiencia` (novo, OP5) | OP5 |

## 8. Segurança (D4)
- Login próprio: `usuarios` com papel `operador` (sem loja), senha Argon2 (`autenticacao`), bloqueio por tentativas
  (por e-mail e por origem). Sessão em tabela própria `sessoes_operador` (migração 32; só o hash do token), cookie
  `leo_operador` HttpOnly + Secure + SameSite=Strict, 12 h; CSRF no cabeçalho em toda escrita.
- Exposto só em `127.0.0.1:8503` (bloco próprio no porteiro, porta escrita fixa, nunca `PORTEIRO_IP`); no servidor, só
  por túnel SSH. Teste reprova se a porta 8503 usar o `PORTEIRO_IP` ou se o site público mandar algo para a API do operador.
- Primeiro operador: `python scripts/criar_operador.py` (pede nome e e-mail; gera a senha, mostra UMA vez, nunca no log).

## 9. Ideias de otimização (sem mudar regra de negócio)
- Busca de loja com Ctrl+K (por nome ou cidade) e a loja no endereço (link direto, duas lojas em duas abas).
- Filtros na lista de lojas (situação, com alerta) e ordenação.
- Implantação guiada com "o que falta e por quê" e atalho para o lugar de cada item.
- Números de relance e gráficos (Visão geral, Resumo, Custos, Resultado).
- Lista do estoque com busca e filtro de situação.
- Atalhos de teclado: `g v` Visão geral, `g l` Lojas, `/` busca.
(As que forem construídas ficam listadas no `docs/maratona9.md`.)
