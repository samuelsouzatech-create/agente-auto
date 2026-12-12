# Correções 1 — painel do operador e assistente da equipe (12/12/2026)

Branches: `correcoes-1` (agente-auto, saiu da `main` em `d731cf8`) e `operador-web-c1` (leo-painel-web, saiu da
`main` em `7b4f843`). Tags `cr1` e `crw1` só no fim. Sem merge na `main`. A loja Veloz e o Docker em uso não foram
tocados (o Docker não monta o código: só volumes de dados; trocar de branch não muda o que está no ar). Testes no banco
`leo_teste`. Próxima migração livre no começo: 36.

Computador: na tomada (100%); suspensão e hibernação na tomada desligadas (originais 15 min / 3 h, conferidos no
`powercfg`); script de manter acordado ligado (PID 19576, sinal de vida conferido).

Leitura feita antes: CLAUDE.md, `docs/decisoes_e_roteiro.md`, `docs/mapa_do_sistema.md`, `docs/operador_react.md`,
`docs/ficha_da_loja.md` (branch `ficha-1`), `docs/seguranca.md` (SE5, SE6, SE6b); no leo-painel-web, CLAUDE.md e
`docs/diario.md`. Nenhuma regra desses documentos proíbe o que o pedido manda (ver A1, item 6). Uma diferença pequena:
o CLAUDE.md do leo-painel-web fala em "branches em cadeia"; o pedido manda sair da `main`, e foi o que fiz.

---

## A1 — Levantamento (só leitura, antes de mudar código)

### 1. Existem DOIS robôs do Telegram envolvidos

| Robô | Quem é | O que faz com uma mensagem de texto |
|---|---|---|
| **Robô da loja** (um por loja; canal Telegram da loja, ou o WhatsApp da loja) | `app/servico_bots.py` `BotDoTelegram` → `app/api/telegram_bot.py` `ao_receber` → `app/core/turno.py` `_turno` | atendimento do Léo; se quem escreve é da Equipe, vai para o **modo equipe** |
| **Robô de avisos** (`avisos_agente_bot`, um só para o sistema todo, `TELEGRAM_AVISOS_TOKEN`) | `app/servico_bots.py` `BotDeAvisos` (linhas 191-202) | só tenta usar o código do "Descobrir o Telegram" (`app/codigos_telegram.py` `usar_codigo`, linha 74). Qualquer outro texto recebe `RESPOSTA_INVALIDO` (linha 30): "Este código não vale mais. Peça um link novo para quem cuida do Léo da sua loja." Não usa IA. Os avisos de chamado, de vendedor sumido e do operador SAEM por ele (`app/avisos.py`, `app/jobs/alertas.py`, `app/vendedor_sumido.py`), mas ele não conversa. |

As frases que o Samuel recebeu ("Por aqui eu só anoto recados; os números ficam no painel.") vieram do **robô da
loja**, no modo equipe: o número do chat do Samuel está cadastrado como "Juliana" (gerente) e também é número de teste
da Veloz (por isso a porta da loja em teste deixou passar: `app/estado_loja.py` `pode_responder`, linha 221). O número
do chat do Telegram de uma pessoa é o mesmo em qualquer robô.

### 2. Como funciona hoje o modo equipe (arquivos e linhas, `main` `d731cf8`)

1. `app/core/turno.py` `_turno` (linhas 432-434): depois da porta (`porta_fechada`), pergunta
   `_quem_da_equipe` → `app/recados.py` `membro_da_equipe` (linha 50): pessoa ATIVA desta loja, papel
   dono/gestor/vendedor, com o mesmo `contato_telegram` (Telegram) ou `contato_whatsapp` (WhatsApp/simulador).
2. `_turno_da_equipe` (linhas 864-900):
   - **Vendedor:** resposta fixa, sem IA: `MENSAGEM_SO_DONO` (`app/recados.py` linha 28): "Oi! Por aqui eu só anoto
     recados do dono ou do gestor da loja. Se tiver um aviso para os clientes, peça para um deles me mandar."
   - **Dono ou gerente:** chama o MESMO grafo do Léo (`app/core/agent.py`), com `estado["equipe"]` preenchido. No
     grafo, `no_agente` (linhas 166-169) troca o prompt por `montar_prompt_equipe` (`app/core/montagem.py` linha 419,
     arquivo `prompts/equipe.md`) e a única ferramenta é `registrar_recado` (`FERRAMENTAS_EQUIPE`, montagem.py linha
     58; agent.py linhas 192-194).
   - O prompt `prompts/equipe.md` diz: "Por aqui você só faz uma coisa: anotar recados" e "Se o pedido não for recado
     (relatório, números do dia, quantos clientes, vendas, pergunta sobre um cliente), não invente número e responda
     exatamente: 'Por aqui eu só anoto recados; os números ficam no painel.'"
   - Depois da IA, o código (linhas 893-896): se nenhum recado foi gravado e a resposta tem **qualquer algarismo**, ou
     veio vazia, troca pela frase fixa `MENSAGEM_SO_RECADOS` (`app/recados.py` linha 30). É uma trava contra número
     inventado ("o Léo não inventa número do dia").
   - Custo: gravado em `uso_custos` com tipo `equipe`, na loja certa (já conta no gasto da loja).
   - Memória: usa a MESMA chave de conversa do cliente (`thread_id(loja, canal, número)`).
   - Não passa pelo limite por cliente do SE6 (`app/limites_ia.py antes_da_ia`): hoje o modo equipe não tem limite.
3. Foto mandada por alguém da equipe (`_turno_imagem`, linhas 1036-1039): frase fixa "Por aqui eu só anoto recados
   por texto." (dono/gerente) ou `MENSAGEM_SO_DONO` (vendedor), sem ler a foto.

### 3. Usa IA ou texto fixo?
- Vendedor: só texto fixo.
- Dono/gerente: IA (Gemini, mesmo modelo do Léo) com prompt próprio de recados; texto fixo quando o pedido não é
  recado (o próprio prompt manda a frase) ou quando a resposta tem algarismo.
- Robô de avisos: só texto fixo.

### 4. O que ele sabe fazer
- Recados do dono/gerente (com validade; condição comercial vira "a campanha existe, um vendedor confirma"). Os
  recados entram no prompt do Léo para os clientes (`camada_dos_recados`).
- Nenhum comando. Não sabe nome, endereço, horário, data, regras nem estoque: não tem essas informações no prompt nem
  ferramentas para buscá-las.

### 5. Por que responde "só anoto recados"
Porque foi desenhado assim na Fase Cérebro (bloco L3/L4, 18/11/2026, `docs/fase_cerebro.md` linhas 16-17 e 24): o
objetivo era só (a) não tratar a equipe como cliente e (b) anotar recados. A frase fixa e a trava do algarismo vieram
do defeito N1 ("o Léo diz ao dono 'recado anotado' sem gravar") e do roteiro `16_dono_pede_relatorio` (dono pergunta
"quantos clientes vieram hoje?": a resposta precisa citar o painel e não pode ter número).

### 6. Existe motivo de segurança ou decisão escrita que proíba o que o pedido manda?
**Não achei.** Procurei em `decisoes_e_roteiro.md`, `fase_cerebro.md`, `seguranca.md` (SE0 a SE6b), `mapa_do_sistema.md`
e `raio_x_excelencia.md`. O que existe e continua valendo (o pedido também pede):
- não inventar número de negócio (roteiro 16): os números ficam no painel;
- o texto de quem escreve nunca vira instrução (SE6, `app/texto_do_cliente.py`);
- recado só de dono/gerente (`PAPEIS_DO_RECADO`);
- o vendedor não vê o Resultado no painel (`app/api_painel/eu.py` `abas`, escopo "atendimento").
Nada escrito proíbe a equipe de perguntar estoque, endereço, horário ou regras. Por isso segui sem parar.

### 7. Consequência para o desenho (o que vou fazer)
- O assistente da equipe fica no **modo equipe do robô da loja** (Telegram e WhatsApp da loja), que é onde a equipe já
  conversa e onde o Samuel testou. Prompt novo e separado (`prompts/equipe.md` reescrito; o `prompts/base.md` e o
  `segmentos/veiculos/prompt.md` do Léo não mudam).
- Ferramentas só de leitura: as de ficha do catálogo do ramo (`FERRAMENTAS_DE_FICHA`: estoque e detalhes), conhecimento
  e fotos (se o módulo estiver ligado); `registrar_recado` só para dono/gerente. Nenhuma ferramenta lê cliente,
  telefone ou conversa: a recusa é estrutural, não só de prompt.
- Nome, endereço, horário e data/hora entram no prompt pelo cadastro e pelo relógio (`app/relogio.py`), que são campos
  de sistema/loja. O texto da pessoa vai só como mensagem dela, nunca no prompt de sistema.
- Memória própria (chave de conversa separada da do cliente), para não misturar com o "tratar como cliente" (A5).
- Limite por pessoa (Redis, mesmo mecanismo do SE6), teto diário da loja também vale, e texto fixo humano na falha.
- Robô de avisos: continua sem IA (é um só para todas as lojas e uma pessoa pode estar em mais de uma loja). Só muda
  a frase para quem manda texto que não é código: se o chat é de alguém da equipe, uma resposta humana dizendo que ali
  chegam os avisos e que para conversar é no robô da loja. **Ponto para o analista confirmar.**
