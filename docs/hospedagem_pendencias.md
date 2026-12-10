# Pendências para a hospedagem (o que o Samuel cria fora do código)

Criado na Maratona 8 (06/12/2026). Tudo aqui está **desligado por padrão**: o código já está pronto e testado com
servidores falsos; cada item só liga quando a variável entra no `.env` do servidor. Nenhum texto de cliente sai para
estes serviços. Os nomes das variáveis (sem valores) estão no `.env.example`.

## 1. Backup na nuvem (Cloudflare R2 ou outro S3)

O backup diário (peça `backup` do Docker, `app/backup_diario.py`) já grava na pasta `backups/` (volume
`leo_backups`). Para mandar para fora do servidor:

1. No painel da Cloudflare: R2 > criar um balde **privado** só para backup (ex.: `leo-backups`; NÃO é o balde das
   fotos, que é público).
2. Criar um token de API do R2 com permissão de leitura e escrita **só nesse balde**. Anotar o "Access Key ID", o
   "Secret Access Key" e o endereço S3 da conta (`https://<conta>.r2.cloudflarestorage.com`).
3. No `.env` do servidor:
   - `LEO_BACKUP_DESTINO=nuvem`
   - `LEO_BACKUP_NUVEM_ENDPOINT`, `LEO_BACKUP_NUVEM_BALDE`, `LEO_BACKUP_NUVEM_CHAVE_ID`, `LEO_BACKUP_NUVEM_SEGREDO`
   - opcionais: `LEO_BACKUP_NUVEM_REGIAO` (padrão `auto`), `LEO_BACKUP_NUVEM_PREFIXO` (padrão `backups`),
     `LEO_BACKUP_HORA` (padrão `03:00`), `LEO_BACKUP_COPIAS` (padrão `14`), `LEO_BACKUP_CONFERIR_DIA` (padrão
     `domingo`).
4. Guardar a `LEO_CHAVE_BACKUP` **fora do servidor** (gerenciador de senhas). Sem ela nenhum backup abre.
5. Conferir no dia seguinte: o vigia não pode ter avisado "backup falhou/não rodou"; `python -m app.backup_diario
   --agora` dentro da peça `backup` faz um na hora.

Restaurar: `docs/seguranca.md` (SE2) e a seção "Restaurar tudo" abaixo.

## 2. Serviço de erros (Sentry ou compatível)

1. Criar conta no Sentry (o plano grátis basta para começar) ou num compatível (GlitchTip, por exemplo).
2. Criar um projeto do tipo "Python". Copiar o **DSN** (`https://<chave>@<servidor>/<número>`).
3. No `.env` do servidor: `LEO_ERROS_DSN=<o DSN>` e, se quiser separar, `LEO_ERROS_AMBIENTE=producao`.
4. O que vai para lá: só o TIPO do erro, a peça (webhook, relogio, api-painel, ...) e o rastro (arquivo, função,
   linha). A mensagem do erro, as variáveis e qualquer texto de cliente, telefone, token ou senha **não vão**
   (`app/erros.py`; teste `tests/test_oc2_erros...`). Erro repetido cai no mesmo grupo.
5. No Sentry, ligar o alerta por e-mail para "novo problema".

## 3. Monitor de fora (UptimeRobot ou parecido)

O vigia avisa no Telegram, mas cai junto se o servidor inteiro cair. O monitor de fora cobre isso.

1. Criar conta no UptimeRobot (grátis: consulta a cada 5 min).
2. "Add New Monitor" > tipo **HTTP(s) - Keyword** (ou HTTP(s) simples):
   - URL: `https://<LEO_DOMINIO>/saude`
   - palavra-chave: `ok` (alerta quando NÃO aparecer); intervalo 5 min.
3. A rota responde só `ok` (200) ou `falha` (503), sem nenhum dado: banco, Redis e relógio conferidos
   (`app/saude_publica.py`).
4. Contato de alerta: o e-mail e/ou o Telegram do operador (o UptimeRobot tem integração com Telegram).

## 4. Restaurar tudo (servidor novo)

1. Subir o Docker (`docker compose up -d`) com o mesmo `.env` (inclusive `LEO_CHAVE_BACKUP` e `LEO_CHAVE_MESTRA`).
2. Banco: baixar o `banco_<data>.dump.cifrado` mais novo e `python scripts/backup.py restaurar <arquivo> --banco
   leo_conferencia`; conferir as contagens; depois trocar (procedimento em `docs/seguranca.md`).
3. Fotos (depósito local): `python -c "from app.backup_diario import restaurar_fotos; ..."` com o
   `fotos_<data>.tar.cifrado` para a pasta do depósito (`FOTOS_PASTA`).
4. Índice do conhecimento (Chroma): **não tem backup** (é refeito do banco). Em cada loja: Configuração >
   Conhecimento > "Atualizar a consulta do assistente", ou `python ingestao_rag.py --loja <n>`.

### 4.1 Contorno: o banco "sumiu" da rede interna (Maratona 9)

- **Sintoma:** no `docker compose up -d --build`, a peça `migrar` para com `failed to resolve host 'postgres'` e as
  outras peças não sobem.
- **Quando pode acontecer:** quando a rede interna é RECRIADA pelo Docker: na 1ª subida depois de mudar a configuração
  da rede no `docker-compose.yml` (foi o `ip_range` do OP0/OP1, em 07/12/2026), na 1ª subida num servidor que já tinha
  a rede antiga, ou depois de apagar a rede à mão. O postgres (e o redis) voltam à rede sem o apelido `postgres`
  (`redis`), só com o nome do contêiner.
- **Contorno (sem mexer em código; os dados ficam no volume):**
  `docker compose up -d --force-recreate --no-deps postgres redis` e depois repetir o `up` de sempre com os mesmos
  perfis (ex.: `docker compose --profile demo --profile telegram up -d`). Conferir: `docker compose ps` (tudo
  "healthy") e o `migrar` terminando com "Tabelas criadas/migradas".

### Relógio parado (M10 OB5, 09/12/2026)

A Visão geral do painel do operador diz só: "Relógio parado. Reinicie a peça 'relogio' no servidor." (a tela não
mostra comando de terminal). O passo a passo, no servidor, na pasta do projeto:

1. Ver se a peça está de pé: `docker compose ps relogio` (esperado: "Up ... (healthy)").
2. Ver o motivo: `docker compose logs --tail 100 relogio` (o Redis fora do ar é o mais comum: conferir
   `docker compose ps redis`; se ele caiu, `docker compose up -d redis` primeiro).
3. Reiniciar: `docker compose restart relogio`. Se a peça nem existir (apagada), subir de novo com os mesmos perfis de
   sempre: `docker compose --profile demo --profile telegram up -d relogio`.
4. Conferir: em até 1 minuto a Visão geral volta a mostrar o "Último giro" do relógio. Fora do Docker (só em
   desenvolvimento), o relógio é `python -m app.jobs.runner`.

## 5. Ainda a decidir para o servidor (de antes)

- Depósito de fotos na nuvem (R2 público) para as fotos saírem no WhatsApp (`FOTOS_DEPOSITO=nuvem`, A7 do raio-x).
- E-mail de verdade (B3), domínio com SPF/DKIM/DMARC.
