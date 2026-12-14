# Radar Legislativo

> Projeto Integrador, Fase 1, Pós em Engenharia de Dados e IA — Xperiun
> Autor: Lucas Cavalcante · Entrega: 15/12/2026

Pipeline de ETL com IA sobre a API de Dados Abertos da Câmara dos Deputados, feito para
a consultoria fictícia **Bússola Pública**. Todo dia extrai proposições, votações, votos,
deputados, despesas e partidos; valida e carrega num Postgres (Supabase); classifica as
proposições relevantes por tema e gera um resumo executivo com o Claude; e dispara um
alerta no Telegram quando entra algo de tema crítico ou relevância alta.

## 1. O problema

A Bússola Pública vende inteligência legislativa (R$ 15 mil/mês por cliente) montada à
mão por dois analistas que leem o site da Câmara o dia inteiro. Os dados são públicos e
gratuitos — o problema não é falta de dado, é falta de engenharia de dados:

| Gargalo atual | Consequência |
|---|---|
| Não existe base de dados, só planilhas pessoais | Nada é reaproveitado, nada é auditável |
| Classificação por tema inconsistente entre analistas | Métricas do relatório não batem |
| Alertas dependem da memória do analista | Projeto polêmico entra na sexta à noite e o cliente descobre pelo jornal de segunda |
| Nenhum indicador é medido | Ninguém sabe quantas proposições por tema entram por semana, qual partido vota mais, qual deputado é mais ativo |

Detalhe completo em [`docs/PRD.md`](docs/PRD.md).

## 2. A solução, em uma imagem

![Arquitetura do pipeline](docs/diagrama.png)

Fluxo resumido: `API Câmara → extract.py → data/raw/*.json (bronze) → transform.py +
validate.py → Supabase/Postgres (prata) → enrich_ia.py (Claude Haiku) → views (ouro)`,
orquestrado todo dia pelo **n8n** (Cron 06h → runner FastAPI → pipeline incremental →
alerta no Telegram).

## 3. Stack

Python 3.11+ · `requests` · `pandas` · `sqlalchemy` + `psycopg2-binary` · `anthropic`
(Claude Haiku) · `fastapi` (runner) · `pytest` · PostgreSQL gerenciado no **Supabase** ·
**n8n** self-hosted via Docker.

## 4. Modelo de dados (camada prata)

Fatos guardam IDs e medidas; nomes e descrições ficam nas dimensões. Schema completo em
[`sql/001_schema.sql`](sql/001_schema.sql).

| Tabela | Tipo | O que guarda |
|---|---|---|
| `partidos` | dimensão | sigla, nome |
| `deputados` | dimensão | nome, partido, UF, legislatura |
| `proposicoes` | fato | ementa, situação, `temas_camara` (tags originais) **+ `tema_ia`, `relevancia_ia`, `resumo_ia`, `ia_modelo`, `ia_processado_em`** |
| `proposicao_autores` | ponte | proposição × deputado autor |
| `votacoes` | fato | uma votação nominal |
| `votos` | fato | voto de cada deputado numa votação |
| `despesas` | fato | cota parlamentar (CEAP) por deputado |
| `pipeline_execucoes` | controle | log de cada rodada do pipeline (status, janela, contagens) |
| `ia_execucoes` | controle | tokens e custo de cada chamada em lote ao Claude |

Camada **ouro**: só `CREATE VIEW` sobre a prata, sem tabela nova
([`sql/010_indicadores.sql`](sql/010_indicadores.sql)) — responde às 4 perguntas de
negócio do PRD:

1. `vw_proposicoes_por_tema_semana` — quantas proposições por tema entraram por semana
2. `vw_presenca_por_partido` / `vw_orientacao_por_partido` — qual partido mais vota e como vota
3. `vw_deputados_mais_ativos` — qual deputado é mais ativo (autoria)
4. `vw_cota_parlamentar` — gasto de cota parlamentar por partido, UF e tipo de despesa

## 5. Camada de IA

**Modelo:** Claude Haiku (`claude-haiku-4-5`), `max_tokens=400`, `temperature=0`, saída
forçada por tool use. Só roda para os tipos **PL, PLP, PEC, MPV, PDL** — em 30 dias
entram ~7.000 proposições, mas ~6.400 são requerimentos e afins; os tipos relevantes são
~600, mantendo custo e ruído baixos.

Prompts versionados em [`docs/prompts.md`](docs/prompts.md) (histórico de ajustes e por
quê). Cada chamada devolve `tema` (1 de 12 temas fixos, `radar/temas.py`),
`relevancia` (`alta`/`media`/`baixa`) e `resumo_executivo` (até 3 linhas) — essas 3
colunas aparecem no alerta do Telegram, não é IA de decoração.

**Custo real, validado em 13/12/2026 com as 896 proposições relevantes acumuladas até a
data:** 100% classificadas, **≈ US\$ 1,96 no total** (≈ US\$ 0,0022/proposição), medido e
logado em `ia_execucoes`. Projeção: **≈ US\$ 1,30–1,50/mês** para as ~600
proposições relevantes/mês estimadas.

**Comparação `tema_ia` × tags originais da Câmara** (amostra de 30, `docs/prompts.md`):
concordância semântica de ≈63%, com casos claros de a IA ser mais útil — ex: a **PEC
26/2026** (reforma fiscal ampla) não tem nenhuma tag da Câmara no banco (`temas_camara =
[]`), e a IA classificou como `Tributário e Fiscal`.

## 6. Automação (n8n)

Workflow `wf_ingestao_diaria` (exportado em [`n8n/wf_ingestao_diaria.json`](n8n/wf_ingestao_diaria.json),
sem credenciais): `Cron 06h` → `POST /run` no runner (FastAPI, `radar/runner_api.py`,
roda `pipeline --incremental`) → se sucesso, dispara o alerta (consulta a prata por tema
crítico ou relevância alta e manda uma mensagem por proposição no Telegram); se erro,
manda o erro no Telegram.

**Validado ao vivo em 14/12/2026:** o Cron disparou sozinho, sem clique manual, e o
pipeline terminou com sucesso (`pipeline_execucoes` id=9). Prints em
[`docs/prints/`](docs/prints/).

**Limitação conhecida e documentada desde o PRD:** o n8n roda local via Docker no PC do
autor, então o Cron das 06h só dispara com o PC ligado — não há servidor dedicado. É uma
decisão de escopo, não um bug (ver `docs/PRD.md`, seção de riscos). Próximo passo natural
é migrar para um host sempre ligado (n8n Cloud ou VPS).

## 7. Decisões e porquês

| Decisão | Escolha | Motivo |
|---|---|---|
| Banco | Supabase (Postgres gerenciado) | Link compartilhável, Table Editor pra demo |
| IA | Claude Haiku, resumo + tema na mesma chamada | Sem chave da OpenAI; uma chamada só gera as duas colunas, e o tema alimenta o alerta |
| Orquestração | n8n self-hosted via Docker (local) | Preferência do autor; limitação documentada acima |
| Filtro de IA | Só PL, PLP, PEC, MPV, PDL | Mantém custo e ruído baixos (ver seção 5) |
| Camadas do ETL | Nomenclatura medalhão (bronze/prata/ouro) | Organiza o pipeline em etapas claras; ouro é só view, sem job de carga extra |
| Idempotência | Todo load é upsert (`ON CONFLICT`) | Rodar o pipeline duas vezes não duplica linhas, e nunca sobrescreve as colunas `*_ia` |
| Leitura pública do banco | RLS com policy de `select` pra `anon`/`authenticated` nas tabelas da prata (`sql/002_rls.sql`), escrita continua restrita ao pipeline | Permite o link de leitura abaixo sem expor credencial nenhuma |

## 8. Como rodar

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                 # runtime + pytest/httpx/jupyter
cp .env.example .env                                # preencher as chaves (Anthropic, Supabase, Telegram)

python -m radar.pipeline --dias 7                   # carga inicial pequena
python -m radar.pipeline --incremental               # o que o n8n roda todo dia
python -m radar.pipeline --reprocessar               # refaz transform+load do raw, sem API
python -m radar.pipeline --so-ia --limite 10         # teste de custo da IA
pytest -q

docker compose up -d                                 # sobe runner (FastAPI) + n8n local
# n8n em http://localhost:5678 — importar n8n/wf_ingestao_diaria.json e configurar
# as credenciais (Postgres, Telegram, Header Auth com o RUNNER_SECRET do .env)
```

## 9. Consultar os dados (modo leitura, sem credencial)

As tabelas da prata e as views da ouro têm leitura pública via RLS (`sql/002_rls.sql`) —
dá pra consultar direto pela REST API do Supabase, só com a chave pública (`anon`),
sem senha de banco nenhuma:

```bash
curl "https://ofzqjipatidsioazciak.supabase.co/rest/v1/vw_deputados_mais_ativos?select=*&limit=10" \
  -H "apikey: sb_publishable_4ZeX9DSzga9obdNwYLLKHQ_7b6P7W5W"
```

Projeto: `ofzqjipatidsioazciak` (região `sa-east-1`). Troque o nome da view/tabela na URL
pra consultar qualquer uma das listadas na seção 4 — a chave só permite `select`.

## 10. Prints

- [`docs/prints/n8n_wf_ingestao_manual_teste_sucesso.png`](docs/prints/n8n_wf_ingestao_manual_teste_sucesso.png) — runner rodando o pipeline incremental via n8n
- [`docs/prints/n8n_wf_alerta_telegram_notificacao.jpg`](docs/prints/n8n_wf_alerta_telegram_notificacao.jpg) — alerta chegando no Telegram
- [`docs/prints/n8n_wf_alerta_telegram_sucesso_01..04.jpg`](docs/prints/) — execução do alerta no n8n
- [`docs/prints/vw_proposicoes_por_tema_semana.png`](docs/prints/vw_proposicoes_por_tema_semana.png) — indicador da camada ouro, dados reais

## 10.1 Pitch

6 slides, exportado do Canva: [`docs/pitch/radar-legislativo-pitch.pdf`](docs/pitch/radar-legislativo-pitch.pdf). Desenho visual (paleta, tipografia) gerado com o skill `ui-ux-pro-max`, perfil "B2B SaaS governo/finanças".

## 11. Estrutura do repo

```
radar/            # pipeline: extract, transform, validate, load, enrich_ia, pipeline (CLI), runner_api
sql/               # schema (001), indicadores/ouro (010), RLS (002)
n8n/               # workflows exportados, sem credenciais
docs/              # PRD, SPEC, PLAN, prompts versionados, diagrama, prints
tests/             # pytest
data/              # bruto (bronze) — fora do git
```

## 12. Próximos passos

Dashboard (Metabase/Power BI) sobre o Supabase · busca semântica com embeddings e
pgvector · alertar mudança de tramitação de uma proposição já vista · Senado Federal como
segunda fonte · n8n sempre ligado (Cloud ou VPS) · perfis de alerta por cliente.
