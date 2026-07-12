# Cidadão API

Plataforma de civic tech que traduz dados públicos brasileiros para quem não é da área.
Um bot de WhatsApp responde, em português simples, quem são seus representantes, como
eles votaram e para onde vai o dinheiro público.

O diferencial não são os dados — são abertos e já existem. É a **simplificação de
linguagem**: um LLM reescreve o juridiquês legislativo para um nível de leitura de
6º ano (`src/nlp/simplifier.py`). O schema tem colunas próprias para isso
(`descricao_simples`, `ementa_simples`) e flags `*_aprovada` para revisão humana antes
de o texto simplificado ir ao ar.

Público-alvo: classes C/D/E, acesso à internet majoritariamente pelo celular — daí a
escolha de WhatsApp em vez de app ou site.

## Como funciona

```
APIs do governo ──ETL──> PostgreSQL ──> FastAPI ──> Bot WhatsApp (Twilio)
                                          │
                                          └──> LLM (simplificação + intenção)
```

Quatro fontes de dados oficiais:

| Fonte | O que traz |
| --- | --- |
| **Câmara dos Deputados** (`dadosabertos.camara.leg.br`) | Deputados federais, votos, sessões de votação, proposições (PL/PEC/MP) |
| **Senado Federal** (`legis.senado.leg.br`, XML) | Senadores, votações, votos individuais, orientação de bancada |
| **TSE** (`dadosabertos.tse.jus.br`, CKAN + ZIP/CSV) | Candidatos por ano, estado e cargo |
| **CGU Portal da Transparência** | Contratos, despesas e emendas parlamentares |

O bot conversa em português natural. Um roteador por regex (`src/whatsapp/router.py`)
classifica a intenção; quando falha, cai num classificador por LLM
(`src/nlp/intent_resolver.py`). Há resolução de anáfora — "votos **dele**" resolve
contra a última entidade citada na sessão (`src/whatsapp/slots.py`) — e uma máquina de
estados de 4 estados para onboarding (estado → cidade) e paginação ("mais").

## Stack

- **Python 3.12** · **FastAPI** + Uvicorn
- **PostgreSQL 16** com pgvector, acessado por **SQL puro via SQLAlchemy Core** — não há ORM.
  Migrations são um `.sql` escrito à mão (`migrations/001_schema.sql`), não Alembic.
- **Redis 7** — sessão do bot, TTL de 30 min. A *chave* é um SHA-256 do telefone, mas o
  telefone é gravado **em claro no valor** da sessão (`src/whatsapp/session.py:64`) — o hash
  da chave não protege nada. Ver "Pendências".
- **Twilio** — WhatsApp (TwiML)
- **LLM**: SDK da OpenAI apontado para **OpenRouter**. Default `google/gemini-2.0-flash-001`;
  busca na web usa `perplexity/sonar` (`src/nlp/web_search.py`)
- **ETL**: httpx + tenacity (retry)
- **Testes**: pytest — 255 testes, sem necessidade de banco vivo (`tests/conftest.py` mocka)
- **Lint**: ruff (line-length 120)

## Rodando

```bash
cp config/.env.example config/.env    # preencha as chaves (veja tabela abaixo)
docker compose up
```

Sobe três serviços: `cidadao-db` (pgvector/pg16, :5432), `cidadao-redis` (:6379) e
`cidadao-api` (:8000). O `migrations/001_schema.sql` roda sozinho na primeira subida do
banco. Docs interativas em http://localhost:8000/docs.

A API vem vazia. Para popular:

```bash
python -m scripts.run_etl --all        # carga completa (use --daily no cron)
python -m scripts.run_simplify --all   # passada de simplificação por LLM
```

O ETL da CGU exige `CGU_API_TOKEN` (cadastro no portaldatransparencia.gov.br); sem ele
o `--all` avisa e segue com as outras fontes.

Testes:

```bash
pytest
```

## Variáveis de ambiente

| Variável | Obrigatória | Para quê |
| --- | --- | --- |
| `DATABASE_URL` | sim | PostgreSQL |
| `REDIS_URL` | sim | Sessões do bot |
| `OPENROUTER_API_KEY` | sim | Simplificação de texto e classificação de intenção |
| `TWILIO_ACCOUNT_SID` | sim (p/ bot) | Credencial Twilio |
| `TWILIO_AUTH_TOKEN` | sim (p/ bot) | Credencial Twilio |
| `TWILIO_WHATSAPP_NUMBER` | sim (p/ bot) | Formato sandbox: `whatsapp:+14155238886` |
| `CGU_API_TOKEN` | não | Só para o ETL de contratos/despesas/emendas |

O webhook do Twilio precisa de um túnel público apontando para `POST /whatsapp/webhook`.

## Endpoints

`GET /health` — ping no banco + contagem das tabelas principais.

- **`/camara`** — `deputados`, `deputados/{id}`, `deputados/{id}/votos`, `votacoes`, `proposicoes`
- **`/senado`** — `senadores`, `senadores/{codigo}`, `senadores/{codigo}/votos`, `votacoes`
- **`/tse`** — `candidatos` (filtros: ano, cargo, uf)
- **`/cgu`** — `contratos`, `despesas`, `emendas`
- **`/whatsapp`** — `POST /webhook` (form-encoded do Twilio → resposta TwiML)

Toda listagem é paginada (`page`, `per_page` 1–100, default 20).

## Estrutura

```
src/
├── config.py         Pydantic Settings
├── db.py             engine SQLAlchemy lazy + dependency get_db()
├── api/              routers FastAPI (camara, senado, tse, cgu, whatsapp)
├── etl/              ingestão: camara, senado (XML), tse (ZIP/CSV), cgu
├── nlp/              simplifier, intent_resolver, educational, web_search
└── whatsapp/         handler, router (regex), states (FSM), session (Redis),
                      slots (anáfora), formatter (markdown + glossário)
migrations/001_schema.sql   schema único, comentado
scripts/                    run_etl.py, run_simplify.py
```

## Estado do projeto

Protótipo acadêmico, **parado desde 2026-04-06**. Três camadas construídas em seis dias:
ETL → API REST → camada conversacional.

Coisas que estão no schema mas **não têm código**: `claims_verificados` (checagem de fatos,
com coluna `vector(1536)`), `conteudo_educacional`, e as tabelas `usuarios*`. pgvector,
Alembic e pandas estão declarados como dependência e não são usados. A visão por trás
disso está em `docs/decisoes-arquiteturais.md`.

> ⚠️ **Não construa as tabelas `usuarios*` sem pensar.** `usuario_votos.nome_votado` é,
> literalmente, "em quem você votou" atrelado a um telefone. Opinião política é dado
> **sensível** pela LGPD (Art. 5º, II), no mesmo patamar de dado de saúde. Hoje essas
> tabelas estão vazias e nenhum código as toca — ou seja, o banco de perfil político
> **não existe**, e não construí-lo custa zero. Ver `LGPD-GUIA-EQUIPE.md` no repo `infra`.

### Pendências conhecidas

- **Privacidade do telefone é ilusória.** `session.py:26` diz `"Hash phone number for Redis
  key (privacy)"`, mas `session.py:64` grava `session.phone = phone` — o telefone fica **em
  claro no valor**. E `src/api/whatsapp.py:25` loga telefone + conteúdo da mensagem. Tirar o
  telefone do valor e parar de logar antes de qualquer exposição pública.
- **CORS é `allow_origins=["*"]`** (`src/api/main.py`) e o webhook do Twilio **não valida
  assinatura** — qualquer um pode postar em `/whatsapp/webhook`. Resolver antes de expor.
- **`docs/` está no `.gitignore`** — os cinco documentos de produto (incluindo o log de
  decisões arquiteturais, que explica a tese inteira) não sobrevivem a um clone limpo.
- **`config/.env.example` está defasado** — lista `WHATSAPP_*` (substituídos pelo Twilio) e
  **não lista `OPENROUTER_API_KEY`**. Quem seguir o exemplo sobe um bot sem LLM e sem WhatsApp.
- **`openapi.json` na raiz não é a spec deste projeto** — é a spec do Portal da Transparência
  da CGU, vendorizada como referência.

## Licença

Sem licença declarada.
