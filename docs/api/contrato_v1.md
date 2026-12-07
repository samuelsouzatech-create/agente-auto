# Contrato da API v1 do painel do cliente (C1)

Escrito antes do código. A API real (bloco C2) obedece a este contrato, e o painel em React é feito contra os
dados falsos de `docs/api/mocks/` antes de a API existir. Três arquivos formam o contrato:

| Arquivo | Para quê |
|---|---|
| `docs/api/openapi.yaml` | O contrato de máquina: rotas, entradas, saídas, erros. |
| `docs/api/mocks/` | 63 JSON de exemplo (um por resposta e por estado), com os dados do protótipo (Juliana Souza, HB20 2020). `_indice.json` diz a que rota cada um pertence. |
| `docs/api/conferir_mocks.py` | Confere que cada dado falso obedece ao contrato. Roda como teste no C2. |

Rodar a conferência (na raiz do repositório): `python docs/api/conferir_mocks.py`
(precisa de `pyyaml`, `jsonschema` e `openapi-spec-validator` no `requirements-dev.txt`).

## 1. Regras gerais

1. **Base** `/api/v1`. Aplicação separada do webhook, em porta própria.
2. **Nenhuma rota recebe `loja_id`.** A loja e o papel vêm só da sessão. Um `loja_id` no corpo ou na URL é ignorado ou recusado.
3. **Sessão** por cookie `leo_sessao` (HttpOnly, Secure, SameSite). Toda rota que escreve exige o cabeçalho `X-CSRF-Token`, com o valor de `csrf` devolvido por `/auth/login` e `/auth/eu`.
4. **Horário**: sempre o objeto `{iso, texto}`. `iso` tem o fuso da loja; `texto` já vem pronto ("hoje 21:40", "ontem 18:05", "sex 14:10"). O front não converte hora.
5. **Nomes**: cliente sem nome sai com o telefone formatado; sem telefone, "Cliente sem nome". O front não decide isso.
6. **Rótulos prontos**: etapa, situação, motivo e etiqueta vêm em texto. O front não calcula etapa, não valida regra e não monta frase.
7. **Listas** têm paginação (`pagina`, `tamanho`, resposta com `pagina`, `paginas`, `total`) e estado vazio.
8. **Erro num formato só**: `{codigo, mensagem, campos?}`. A `mensagem` está pronta para o usuário, sem termo técnico.
9. **Abas e ações vêm da API.** `GET /auth/eu` traz `abas`, a lista do que esta pessoa vê (já filtrada por papel e por módulo contratado), e o front só desenha estas. Em `GET /conversas/{lead}`, `acoes` diz o que cada botão pode e, quando não pode, o motivo em palavras.
10. **Atualização automática.** `GET /atender` (e a conversa aberta) trazem `atualizar_em_segundos`. O front consulta de novo nesse intervalo (20 s na lista e 10 s na conversa aberta) e pausa quando a aba está escondida. Sem websocket na v1.
11. **Quem pode o quê** está em cada operação do `openapi.yaml`, em `x-papeis`. O C2 tem um teste que compara isso com as rotas reais.

### Códigos de resposta

| HTTP | `codigo` | Quando |
|---|---|---|
| 401 | `nao_autenticado` | Sem sessão válida |
| 401 | `credenciais_invalidas` | Login errado (a mesma resposta para qualquer motivo) |
| 429 | `muitas_tentativas` | Limite de tentativas no login, na troca de senha, no "esqueci a senha" ou no link |
| 403 | `sem_permissao` | O papel, ou o escopo do link, não pode |
| 403 | `modulo_desligado` | Aba opcional não contratada |
| 404 | `nao_encontrado` | Não existe nesta loja (também quando existe em outra) |
| 409 | `conflito` | O estado mudou (outra pessoa assumiu, carro editado por outra) |
| 409 | `janela_fechada` | Fora das 24 h do canal |
| 422 | `invalido` / `senha_fraca` | Dado inválido; `campos` traz a mensagem por campo |

### Papéis

| Papel na API | Quem é | Como entra | `escopo` | Vê |
|---|---|---|---|---|
| `dono` | Dono da loja | Login | `completo` | Tudo do painel |
| `gestor` | Gerente | Login | `completo` | Tudo do painel |
| `vendedor` | Equipe de atendimento online | Login | `atendimento` | **Atender e Leads.** Assume, responde, devolve e registra venda. Vê a luz de saúde. Não vê Resultado, Acompanhamento nem Estoque. Não reativa contato |
| `vendedor_link` | Vendedor da loja que recebeu o aviso | Link do aviso (C3) | `link` | **Só** a conversa do link, com as ações assumir, responder, devolver e registrar venda |

Operador e suporte **não** usam esta API (o painel do operador chama `app/` direto). Se tentarem entrar com a senha certa, a resposta é o mesmo 401 de qualquer erro, sem criar sessão. Se uma sessão dessas aparecer por outro caminho, toda rota responde 403.

## 2. Rotas

| Grupo | Rota | Quem | Função em `app/` | Dados falsos |
|---|---|---|---|---|
| Acesso | `POST /auth/login` | público | `autenticacao.autenticar` | `auth_login__*` |
| Acesso | `POST /auth/logout` | logado (qualquer papel) | — (revoga a sessão) | — |
| Acesso | `GET /auth/eu` | logado | sessão + `estado_loja` + módulos | `auth_eu__*` |
| Acesso | `POST /auth/trocar-senha` | logado | **nova** (ver seção 5) | `auth_trocar_senha__*` |
| Acesso | `POST /auth/esqueci-senha` | público | **nova**, C2f | `auth_esqueci_senha__*` |
| Acesso | `POST /auth/criar-senha` | público (com link) | **nova**, C2f | `auth_criar_senha__*` |
| Estado | `GET /saude` | dono, gestor, vendedor | `pausa.situacao`, `estado_loja.situacao_da_loja`, `canais.listar_canais` | `saude__*` |
| Atender | `GET /atender` | dono, gestor, vendedor | `handoff.listar_handoffs`, `mensagens.listar_conversas`, `relogio.minutos_no_expediente` | `atender__*` |
| Atender | `GET /conversas/{lead}` | dono, gestor, vendedor, vendedor do link | `mensagens.historico_do_lead`, `painel_leitura.cartao_do_lead`, `janela.janela_aberta` | `conversas_lead__*` |
| Atender | `POST /conversas/{lead}/assumir` | idem | `handoff.assumir_conversa` | `conversas_assumir__*` |
| Atender | `POST /conversas/{lead}/responder` | idem | `envio_painel.enviar_pelo_painel` | `conversas_responder__*` |
| Atender | `POST /conversas/{lead}/devolver` | idem | `handoff.devolver_ao_agente` | `conversas_devolver__ok` |
| Atender | `POST /conversas/{lead}/registrar-venda` | idem | `vendas.registrar_venda` | `conversas_registrar_venda__*` |
| Atender | `POST /conversas/{lead}/reativar-contato` | dono, gestor | `interesse.reativar_contato` | `conversas_reativar_contato__ok` |
| Leads | `GET /leads` | dono, gestor, vendedor | `painel_leitura.etapas_dos_leads` | `leads__*` |
| Resultado | `GET /resultado` | dono, gestor | `painel_leitura.resultado_do_periodo` | `resultado__*` |
| Acompanhamento | `GET /acompanhamento` | dono, gestor | `painel_envios.*`, `pausa.situacao`, `bloqueios.listar_ativos` | `acompanhamento__*` |
| Acompanhamento | `POST /acompanhamento/pausar`, `/retomar` | dono, gestor | `pausa.pausar`, `pausa.retomar` | `acompanhamento_pausar__ok`, `acompanhamento_retomar__ok` |
| Acompanhamento | `POST /bloqueios`, `DELETE /bloqueios/{id}` | dono, gestor | `bloqueios.bloquear`, `bloqueios.desfazer` | `bloqueios_criar__*` |
| Estoque | `GET /estoque`, `POST /estoque`, `PUT /estoque/{id}` | dono, gestor | `estoque.listar_estoque`, `adicionar_carro`, `atualizar_carro` | `estoque__*`, `estoque_criar__*`, `estoque_editar__*` |
| Importar estoque (v1.4) | `GET /estoque/importacao/modelo`, `POST /estoque/importacao/previa`, `POST /estoque/importacao/previa-texto`, `POST /estoque/importacao/confirmar`, `GET /estoque/importacao/ultima`, `POST /estoque/importacao/desfazer` | dono, gestor | `importar_estoque.ler_arquivo`, `previa`, `ler_texto`, `confirmar`, `ultima`, `desfazer_ultima` | `estoque_importacao_*` |
| Ficha, balcão e fotos em massa (v1.5) | `GET`/`PUT /estoque/{id}/ficha`, `POST /estoque/{id}/vendido-na-loja`, `POST /estoque/fotos-em-massa/previa`, `POST /estoque/fotos-em-massa` | dono, gestor | `estoque.ler_ficha`, `salvar_ficha`, `historico_de_preco`, `vender_no_balcao`; `fotos_em_massa.previa`, `confirmar` | `estoque_ficha*`, `estoque_vendido_na_loja__*`, `estoque_fotos_em_massa*` |
| Link | `GET /v/{token}` | quem recebeu o aviso | `links_vendedor` (C3) | — (redireciona) |

Nas rotas de conversa, o vendedor do link só alcança a conversa do próprio link; qualquer outra responde 404.
Cada rota define o ator (`app/ator.py`: pessoa da sessão, papel `cliente`, origem `api`, loja da sessão) **antes** de chamar `app/`.
Assim o Registro e as travas (P6, S5, P7) continuam valendo sem mudar nenhuma função existente.

## 3. Estados que os dados falsos cobrem

| Estado | Onde está |
|---|---|
| Vazio | `atender__vazio`, `leads__vazio`, `resultado__vazio`, `acompanhamento__vazio`, `estoque__vazio` |
| Erro de login, sessão, permissão | `auth_login__credenciais_invalidas`, `auth_login__muitas_tentativas`, `auth_eu__nao_autenticado`, `erro__sem_permissao`, `erro__nao_autenticado` |
| Janela de 24 h fechada | `conversas_lead__janela_fechada`, `conversas_responder__janela_fechada` |
| Módulo não contratado | `auth_eu__modulos_desligados`, `acompanhamento__modulo_desligado`, `estoque__modulo_desligado` |
| Loja em teste | `auth_eu__loja_em_teste`, `saude__em_teste`, `conversas_lead__loja_em_teste`, `resultado__loja_em_teste`, `acompanhamento__loja_em_teste` |
| Envios pausados | `saude__pausado`, `acompanhamento__pausado` |
| Vendedor com login e vendedor do link (escopos restritos) | `auth_eu__vendedor_com_login`, `auth_eu__vendedor_do_link`, `erro__vendedor_sem_acesso`, `erro__link_escopo` |
| Criar e recuperar senha (C2f) | `auth_esqueci_senha__*`, `auth_criar_senha__*` |
| Conflito de edição | `estoque_editar__conflito`, `conversas_assumir__ja_assumida` |
| Carro vendido não editável | `estoque__com_dados` (campo `pode_editar: false`), `estoque_editar__vendido` |

## 4. Como ficaram as 20 definições do protótipo (F6.2 do Plano Mestre)

| # | Ponto | No contrato |
|---|---|---|
| 1 | "Vendido" no Estoque | `status` de entrada só aceita `disponivel`, `reservado`, `indisponivel`. "Vendido" só por `registrar-venda`. |
| 2 | Upload de fotos | `fotos` é lista de URLs. Sem upload na v1. |
| 3 | "14 pessoas perguntaram" | `interessados`: pessoas interessadas agora (um carro de interesse por cliente). **Leitura nova** (seção 5). |
| 4 | "Visitas marcadas pelo Léo, na agenda da loja" | `visitas_marcadas`. Não existe agenda integrada. |
| 5 | "Mensagens automáticas: Ligadas" | `modo.estado`: `enviando`, `pausadas`, `so_simulando`, `bloqueado_em_teste`. Nunca "Ligadas" se nada sai. |
| 6 | Coluna "Vendeu" | Etapa `venda_registrada`, rótulo "Venda registrada". |
| 7 | "Primeira resposta 8 s" | `primeira_resposta`: da primeira mensagem à primeira resposta, incluindo o agrupamento. |
| 8 | "Qualificados" | `funil[qualificados]`: carro de interesse e forma de pagamento ou prazo (regra do P4). |
| 9 | Números divergentes | Resultado e Leads saem das mesmas funções do P4. |
| 10 | Módulo vazio e filtros | Todas as listas têm vazio e paginação. |
| 11 | Fora da janela de 24 h | `janela.aberta=false`, `janela.explicacao` e `acoes.responder.permitida=false`. |
| 12 | "Registrar venda" | `VendaEntrada`: carro do estoque, data, forma, meses se financiado. |
| 13 | "Muito interessada" | `etiqueta` neutra ("Interesse alto"). |
| 14 | Luz "Léo atendendo" | `GET /saude`. Nunca verde com pausa, loja em teste ou sem canal ativo. |
| 15 | Celular | Fora da API. Desenho das telas de celular precisa ser aprovado antes do front. |
| 16 | "Esqueci minha senha" | `POST /auth/esqueci-senha` e `POST /auth/criar-senha` (C2f). Link de uso único; a mesma resposta exista ou não o e-mail. Até o provedor de e-mail existir, o operador gera o link no painel e o manda ao dono. |
| 17 | "Estados (demo)" e nome cortado | Fora da API. `/auth/eu` traz o nome para o menu do usuário (Sair, Trocar senha). |
| 18 | Módulo não contratado | `modulos` em `/auth/eu` (a aba não aparece) e `403 modulo_desligado` se chamar mesmo assim. |
| 19 | Legibilidade | Fora da API (fonte mínima de 14 px e contraste). |
| 20 | Listas longas | Paginação de 50 por padrão (máximo 100) e estado vazio. |

## 5. O que ainda não existe em `app/` e o C2 precisa criar

Pequenas funções, cada uma com teste. Nenhuma muda o que já funciona.

1. **Trocar senha**: `autenticacao.trocar_senha(usuario_id, senha_atual, senha_nova, manter_sessao=None)`. Hoje só existe `definir_senha`, que não confere a senha atual. Senha atual errada conta no limite de tentativas do login. As outras sessões da pessoa caem; a de quem trocou continua.
2. **Links de criar e redefinir senha (C2f)**: tabela nova na migração 16 (hash do token, `usuario_id`, tipo `criar` ou `redefinir`, validade, uso). **Sem senha provisória**: ninguém, nem o operador, conhece a senha de outra pessoa.
3. **Módulo "estoque"**: a configuração da loja tem os módulos `whatsapp, instagram, agendamento, fotos, remarketing, pos_venda`, mas não `estoque`. Criar `modulos.estoque` (padrão ligado, para nenhuma loja existente perder a aba). `modulos.acompanhamento` da API = `remarketing` ou `pos_venda` ligado.
4. **Pessoas interessadas por carro**: leitura nova sobre `interesse_veiculo` (um carro de interesse por cliente).
5. **Tempo de espera do cliente**: usar `relogio.minutos_no_expediente`. Só dentro do expediente, igual ao aviso ao gerente.
6. **Ações permitidas da conversa**: função de leitura que junta estado do chamado, papel, estado da loja, janela de 24 h e as travas de `permissoes.py`, e devolve `{permitida, motivo}` por ação.
7. **Luz de saúde da loja**: função de leitura nova com as regras do item 14. Na v1 não testa o canal ao vivo, só se há canal ativo cadastrado.
8. **Conversão de horário**: `listar_handoffs` e `historico_do_lead` devolvem UTC cru. A API converte com `apresentacao.horario_para_tela` e `horario_iso_local`.

## 6. Decisões do Samuel (tomadas em 09/11/2026)

| # | Decisão | Resultado |
|---|---|---|
| D1 | Quem entra no painel | **Três perfis.** Dono e gerente com login (tudo). Vendedor com login (papel `vendedor`, que já existe em `usuarios`): Atender e Leads, com assumir, responder, devolver e registrar venda. Vendedor da loja pelo link (`vendedor_link`). |
| D2 | Módulo Estoque | Chave própria `modulos.estoque`, ligada por padrão, visível em "Plano e limites". Só esconde a aba; o Léo continua consultando o estoque. |
| D3 | `lead` na URL | Mantido. O servidor **não loga o caminho** das rotas de conversa. Um código opaco pode vir depois sem refazer o front. |
| D4 | Luz de saúde | Só o que está cadastrado (canal ativo, pausa, estado da loja). Teste ao vivo do canal fica para depois. |
| D5 | Senha | **Em duas etapas.** C2a traz login, sessão e troca de senha. C2f traz o link de criar e de redefinir senha, **sem senha provisória**. Envio por e-mail quando houver provedor; até lá o operador copia o link. |
| D6 | Loja em teste | Como hoje: o vendedor continua respondendo pelo painel, e na prática só aparecem conversas de números de teste. O C2 acrescenta um teste que prova isso. |

Padrões técnicos fixados no C2a: sessão de 7 dias; cookie `SameSite=Lax`, `Secure` e `HttpOnly`; CSRF calculado a partir do token da sessão
(sem coluna nova); `/docs` e `/openapi.json` desligados; CORS pela variável `PAINEL_ORIGEM`; loja desligada derruba a sessão.
O painel e a API precisam ficar no **mesmo domínio-base** (por exemplo `painel.seudominio.com.br` e `api.seudominio.com.br`), senão o navegador não envia o cookie.

Ainda em aberto, para quando desenharmos o front: uma tela "Equipe", em que o dono convida gerente e vendedores sem passar pelo operador. Não existe no protótipo e por isso não está no contrato.

## 7. Como o contrato muda

- **v1 só cresce**: campo novo opcional, rota nova. Nunca renomear nem remover campo.
- Mudança que quebra o front vira `/api/v2`.
- O C2 exporta `docs/api/openapi.json` da API real, e um teste falha se divergir deste contrato. Assim ele nunca fica velho.
- Quem muda o contrato muda também os dados falsos, e `conferir_mocks.py` precisa passar.


### Lacunas resolvidas no C2d (10/11)

9. `reativar-contato` grava `reativar_contato` no Registro. Sem nada a reativar, devolve a conversa e não grava.
10. Carro vendido não se edita pela API: 422 `invalido` (dado falso `estoque_editar__vendido`).
11. `pausar`/`retomar` repetidos: 200 com a situação atual, sem gravar de novo.
12. `bloqueios`: cliente que não existe na loja = 422; desfazer bloqueio de outra loja = 404; já desfeito = 204 sem gravar.

### Lacunas resolvidas no C2e (11/11)

13. `trocar-senha`: o vendedor do link não troca senha (403), como o C2a já testava. `x-papeis` sem `vendedor_link` e com a resposta 403.
14. `GET /leads` e `GET /estoque`: número mal escrito na URL (ex. `periodo=abc`) = 422 `invalido`. Valor fora da lista (ex. `periodo=15`) é trocado pelo padrão, sem erro.
15. `resultado__loja_em_teste`: `contando_desde` é `null` enquanto a loja está em teste (a contagem só começa ao colocar no ar).
16. `reativar-contato`: só dono e gerente; nada a reativar devolve a conversa sem gravar; conversa de outra loja = 404. Reativação e Registro na mesma transação.


### Lacunas resolvidas no C2f (11/11)

17. Validade do link: 1 hora quando a pessoa pede ("esqueci a senha"); 24 horas quando o operador gera e manda. Uso único; gerar outro anula o anterior.
18. O link aponta para o front: `PAINEL_URL` + `/criar-senha#token=...`. O token vai depois do `#`, que o navegador não manda ao servidor; o front lê e envia em `POST /auth/criar-senha`.
19. Limites: 3 pedidos por e-mail em 15 minutos (exista ou não o e-mail) e 10 links errados da mesma origem em 15 minutos. Passou disso: 429.
20. Só ganha link quem entra no painel: dono, gerente ou vendedor, ativo, com e-mail e com a loja ligada. Os outros recebem a mesma resposta 202, sem link.
21. Criar a senha encerra todas as sessões da pessoa e não faz login: ela entra em seguida pelo login normal. Senha fraca não gasta o link.
22. Até haver provedor de e-mail, o envio só escreve o link no terminal do servidor. No painel do operador (Configuração, Equipe), o botão "Gerar link de senha" mostra o link para copiar. O token nunca vai para o Registro nem para o banco (só o hash).


### Lacunas resolvidas no C3a (11/11)

23. Link do vendedor: vale 12 horas e uma vez só. Gerar outro para a mesma pessoa e a mesma conversa anula o anterior.
24. Motivos: link usado = `usado`; vencido, desconhecido ou mal escrito = `vencido`; anulado por um mais novo, pessoa desativada, de outra loja ou loja desligada = `revogado`.
25. Dez links errados da mesma origem em 15 minutos: 429 (formato de erro de sempre, sem redirecionar).
26. O link aponta para a API: `API_PUBLICA_URL` + `/api/v1/v/{token}`. Depois de abrir, a API leva ao front (`PAINEL_URL`), sem o token no endereço. O log do servidor mostra `/v/***`.
27. Abrir o link anota em `acessos` (como o login), não no Registro. Gerar o link é do sistema (aviso), sem Registro.
28. A sessão de escopo `link` dura o mesmo que as outras (7 dias). A confirmar com o analista.

### Lacunas resolvidas no C3b (11/11)

29. O aviso de cliente esperando (Telegram) leva o link do vendedor só quando `API_PUBLICA_URL` está no `.env`. Sem ela, o aviso fica como antes ("painel da loja > Fila de handoff > Assumir").
30. Cada pessoa recebe o próprio link: vendedor no aviso e no reaviso, gerente no aviso dele. O reaviso traz um link novo e anula o do aviso (só o mais novo vale).
31. A tabela `avisos` guarda o texto com `[link]` no lugar do link: o token nunca fica no banco.
32. Quem já recebeu o aviso não ganha link de novo. Envio que falhou: a próxima tentativa leva um link novo.
33. Revogação pelo operador: desativar a pessoa em Configuração > Equipe derruba o link e as sessões dela (S4b), sem botão novo.
34. (C3c, analista) A sessão de escopo `link` vale 12 h, igual à validade do link, no banco (`expira_em`) e no cookie (`Max-Age`). O login continua com 7 dias. Substitui a decisão provisória da lacuna 28.
35. (C3c, analista) O link usa o mesmo cookie `leo_sessao`. Aberto no navegador em que a pessoa já está logada, ele troca a sessão completa pela de uma conversa só; para voltar, basta entrar de novo pelo login. É um incômodo conhecido, não uma falha de segurança. Cookie separado só se incomodar na prática.
36. (C3c, analista) A tela “Equipe” (dono convida pessoas) está fora do contrato v1. Até ela existir, o operador gera o link de senha em Configuração > Equipe (C2f).
37. (C3c, analista) O limite de links errados conta por origem (`request.client.host`). Atrás de proxy, a API precisa rodar com `--proxy-headers` e `--forwarded-allow-ips` apontando só para o proxy. Ver `docs/api/publicacao.md`.

## Lacunas registradas para a v1.1 (S7, 14/11/2026)

- `GET /leads`: o item da lista não traz o `prazo` do lead (ex.: "quer visitar
  sábado", gravado pelo Léo com registrar_lead quando o agendamento está
  desligado). Hoje o vendedor vê o prazo só no cartão "O que o Léo já sabe",
  na conversa. Candidato à v1.1: campo opcional `prazo` (texto, pode vir
  vazio) no item de `LeadsPagina`. A v1 não muda.

## Mudanças e lacunas do H13 (14/11/2026)

- `GET /auth/eu` e `POST /auth/login`: o objeto `loja` ganha dois campos **opcionais**: `horario` (os 7 dias, de 0 = segunda a 6 = domingo, cada um com `dia`, `dia_texto`, `abre`, `fecha` e `fechado`) e `horario_texto` (texto pronto para mostrar). Vêm do cadastro da loja. Não existe `aberta_agora`: muda a cada minuto e o front não precisa dele hoje. `/saude` não muda.
- Lacuna conhecida: a espera de um cliente que atravessa a noite conta a partir da abertura do dia em que é vista (imprecisão de poucos minutos). Fica assim por decisão do analista.
- Pendência (fora do H13): `agendar_visita` ainda aceita visita fora do expediente (ex.: domingo com a loja fechada). Bloco próprio, depois da demo e antes da primeira loja real.

## Lacuna registrada no H14 (15/11/2026)

- Duração da visita: regra fixa no código (`tools/agendar_visita.py`, `DURACAO_MIN`):
  visita e test-drive 30 minutos, ligação 0. Não há campo editável nem campo na API.
  Se uma loja pedir outra duração, vira bloco pequeno (campo em Configuração e no contrato).
- O agendamento passa a guardar a data já resolvida (ex.: "sábado, 14/11, às 10:00"),
  e não mais o texto do cliente ("amanhã às 10h"). Sem migração: a coluna é texto livre.


## Contrato 1.1.0 (Maratona Painel 2, Q1, 23/11/2026)

Só cresceu: campos novos opcionais e uma rota nova. Nada que existia mudou de formato.

- `Mensagem.automatica` (opcional): `{tipo_rotulo: "Retomada" | "Pós-venda" | "Reativação"}`
  nas mensagens que o Léo mandou sozinho; `null` nas outras. Vem do `autor` que os jobs já
  gravam (`remarketing`, `pos_venda`, `reativacao`), sem migração.
- `GET /conversas/{lead}/carros-para-venda` (nova): dono, gestor, vendedor e vendedor do link
  (só a conversa liberada). Lista os carros não vendidos da loja da sessão, o mais novo
  primeiro, no formato `CarroParaVenda`. Vale com o módulo Estoque desligado (a venda é do
  Atender). Conversa de outra loja: 404. Dados falsos `conversas_carros_para_venda__*`.
- `Resultado.periodo.anterior` e `.seguinte` (opcionais): a data a pedir em `?data=` para ver o
  período vizinho. `seguinte` é null enquanto o próximo período não começou (fuso da loja);
  `anterior` é null antes do ano mínimo aceito. A tela não calcula datas.
- Sem mudança de formato: `POST /auth/login` passa a responder 429 também quando a MESMA
  origem errou o login 20 vezes em 15 minutos (qualquer e-mail). O 429 já estava no contrato.

### Acréscimos do Q2 (Maratona Painel 2, demo no painel novo)

- `GET /demo/fotos/{arquivo}` (nova, ainda 1.1.0): a foto ilustrativa de um carro da loja de
  demonstração. Só dono e gerente, só em loja demo (outra loja: 404), só arquivos da pasta de fotos
  da demo com nome simples (`^[a-z0-9][a-z0-9-]{0,150}\.png$`); qualquer outro nome dá 404.
  Responde `image/png` (sem dado falso: não é JSON; o `conferir_mocks.py` passou a exigir dado
  falso só de resposta JSON).
- `Carro.fotos` e `CarroEntrada.fotos`: `format: uri` virou `uri-reference` (aceita mais: todo
  endereço completo continua valendo). Na loja demo, a API mostra as fotos como
  `/api/v1/demo/fotos/<arquivo>.png` e aceita esse endereço de volta ao editar; o banco continua
  guardando o arquivo (o simulador e a bancada usam o arquivo). Links de fora seguem a regra de
  sempre (começar com `https://` ou `http://`).
- `/saude`: na loja demo, e só nela, o simulador conta como canal ativo (luz verde, detalhe
  "Atendendo pelo simulador (loja de demonstração)."); a lista `canais` não muda.
- `POST /conversas/{lead}/responder`: na loja demo, conversa do simulador é aceita e a mensagem
  é só gravada (o simulador mostra); nunca é enviada a canal nenhum. Fora da demo, o simulador
  continua recusado ("O simulador não recebe mensagens do painel.").

## Contrato 1.2.0 (Maratona Fotos)

Parte do F1 (depósito único das fotos do estoque):
- `GET /fotos/{nome}` (nova): a foto (JPEG, sem metadados) de um carro, do depósito. Só dono e
  gerente; a foto é sempre procurada na loja da sessão (outra loja: 404); nome só no formato do
  depósito. É o endereço que `Carro.fotos` traz quando o depósito é local; na nuvem, o carro traz
  o endereço https público.
- `Carro.fotos`: só fotos do depósito, na ordem (a primeira é a capa), no máximo 20.
- `CarroEntrada.fotos`: endereços de fotos desta loja (ficam) e links https de fora, que agora
  são BAIXADOS e passam pelo preparo (não se guarda mais link). Falhou: 422 em `campos.fotos`,
  com a mensagem pronta; nada é gravado.
- `GET /demo/fotos/{arquivo}`: marcada `deprecated`, responde sempre 404 (a demo usa o depósito).
  Continua no contrato porque a v1 só cresce.
- Mocks do estoque: `fotos` passaram a ser endereços `/api/v1/fotos/<nome>.jpg`.

Parte do F2 (fotos pelo painel):
- `POST /estoque/{id}/fotos` (multipart, campo `arquivos`, uma ou várias): cada foto passa pelo
  preparo e entra no fim da lista; recusadas vêm em `recusadas` sem impedir as outras; nenhuma
  entrou: 422. `POST /estoque/{id}/fotos/link` (`{link}`), `PUT /estoque/{id}/fotos/ordem`
  (`{fotos}`: as mesmas, na ordem nova) e `DELETE /estoque/{id}/fotos/{nome}`. Todas respondem
  `FotosDoCarro` (`fotos` na ordem, a primeira é a capa). Só dono e gerente, só carros da loja da
  sessão (outra loja: 404), carro vendido: 422, no máximo 20 por carro.
- Sem mudança de formato: `POST /auth/login` e `/auth/trocar-senha` passam a contar os 5 erros de
  senha por e-mail + origem (erro vindo de outro lugar não bloqueia o dono).

## Contrato 1.3.0 (Maratona 4, IG3: Instagram)
Só cresce (campos novos opcionais, nada removido nem renomeado):
- `LinhaLead`, `CartaoConversa` e `CartaoCliente` ganham `canais` (lista com o nome dos canais do
  cliente, ex. `["Instagram", "WhatsApp"]` quando é o mesmo cliente nos dois) e `como_chegou`
  (`Anúncio`, `Perfil`, `Comentário`, `Direto` ou `null`).
- `GET /leads` e `GET /atender` mostram UM cartão para o mesmo cliente do Instagram e do WhatsApp
  (o do Instagram, que chegou primeiro). `GET /conversas/{lead}` traz o histórico dos dois canais,
  em ordem; cada `Mensagem` já dizia o `canal`. Responder continua pelo canal da própria conversa.
- Dados falsos atualizados: `leads__com_dados`, `atender__com_dados`, `conversas_lead__aguardando`.

## Contrato 1.4.0 (Maratona 8, ES1: importar o estoque)
Só cresce (rotas novas; nada removido nem renomeado). Só dono e gerente, com o módulo estoque:
- `GET /estoque/importacao/modelo?formato=csv|xlsx`: a planilha modelo (cabeçalho + dois exemplos).
- `POST /estoque/importacao/previa` (multipart, campo `arquivo`, CSV ou XLSX, até 2 MB e 500 linhas):
  a `PreviaImportacao`. Cada linha vem como `novo`, `alterado` (com `mudancas`: antes e depois),
  `igual`, `incompleto` (campo obrigatório vazio, em `marcados`) ou `erro` (`linha` e `motivo`).
  O mesmo carro é reconhecido pelo código da loja (coluna `codigo`) ou, sem código, pelo final da
  placa com a mesma marca e o mesmo modelo. NADA é gravado.
- `POST /estoque/importacao/previa-texto` (`{texto}`): a IA lê o texto colado e devolve a MESMA
  prévia. O que ela não achou fica `null` e em `marcados` (nunca inventa km, preço nem ano). Nunca
  grava sozinha.
- `POST /estoque/importacao/confirmar` (`{origem, linhas: [{linha, valores}]}`): a tela manda as
  linhas da prévia (pode completar um campo marcado); a prévia é refeita na API e só os novos e os
  alterados que passam são gravados. Fica registrado quem importou. Resposta: `{resumo}`.
- `GET /estoque/importacao/ultima`: a última importação que ainda pode ser desfeita (ou `null`).
- `POST /estoque/importacao/desfazer`: desfaz a última (criados saem, ou ficam indisponíveis se já
  são usados; alterados voltam). Sem importação: 422.
- Dados falsos novos: `estoque_importacao_*` e os pedidos `pedido_estoque_importacao_*`.

## Contrato 1.5.0 (Maratona 8, ES2: fotos em massa, vendido na loja e ficha)

- `GET /estoque/{id}/ficha`: os campos da ficha do ramo (`campos`: campo, rótulo, tipo, opções), os
  valores (`ficha`, null = não preenchido), o `historico_preco` (mais novo primeiro: antes, depois,
  quando, quem) e `vendido_na_loja` (ou null).
- `PUT /estoque/{id}/ficha` (`{ficha: {...}}`): grava a ficha (tudo opcional; vazio apaga). Erro por
  campo em `campos.<nome>` (422).
- `POST /estoque/{id}/vendido-na-loja` (`{motivo}`): venda de balcão, sem conversa. O carro fica
  indisponível na hora e guarda motivo, quando e quem. NÃO é venda registrada (não entra nos
  resultados); a venda com cliente continua em `registrar-venda`. Volta à venda editando a situação.
- `POST /estoque/fotos-em-massa/previa` (`{nomes}`): liga cada arquivo ao carro pelo nome (código da
  loja ou "marca modelo ano", com o número de ordem no fim); sem par = `carro_id` null e a mensagem;
  a lista `carros` serve para a pessoa escolher. Não grava.
- `POST /estoque/fotos-em-massa` (multipart: `arquivos` e `carros`, um número por arquivo, 0 = não
  enviar): cada foto passa pelo mesmo preparo e entra depois das que o carro já tem.
- Campo novo, opcional, no `Carro`: `vendido_na_loja` (null ou motivo, quem, quando).
- Dados falsos novos: `estoque_ficha*`, `estoque_vendido_na_loja__*`, `estoque_fotos_em_massa*` e os
  pedidos `pedido_estoque_ficha`, `pedido_estoque_vendido_na_loja`, `pedido_estoque_fotos_em_massa_previa`.
