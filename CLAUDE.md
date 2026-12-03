# CLAUDE.md

Guia para o Claude Code trabalhar neste repositório. Leia também `docs/PRD.md` (o quê e por quê), `docs/SPEC.md` (como) e `docs/PLAN.md` (em que ordem).

## O projeto
**Radar Legislativo**: pipeline de ETL com IA sobre a API de Dados Abertos da Câmara dos Deputados, feito para a consultoria fictícia Bússola Pública. É o Projeto Integrador da Fase 1 da pós em Engenharia de Dados da Xperiun, com entrega em 15/12/2026, e vai ser avaliado em funcionamento, modelagem, IA aplicada, automação e comunicação.

Fluxo: `extract (requests) → data/raw/*.json → transform/validate (Pandas) → load (SQLAlchemy → Supabase) → enrich_ia (Claude) → n8n (cron 06h + alerta Telegram)`.

## Stack
- Python 3.11+, `requests`, `pandas`, `sqlalchemy`, `psycopg2-binary`, `python-dotenv`, `anthropic`, `fastapi`, `pytest`
- PostgreSQL no **Supabase** (connection string do Session pooler em `DATABASE_URL`)
- IA: **Claude Haiku** via SDK `anthropic` (modelo em `ANTHROPIC_MODEL`). Não usar OpenAI.
- n8n self-hosted via `docker-compose.yml` (serviços `n8n` e `runner`)
- Editor: VS Code, no Windows ou Linux do autor

## Comandos
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt                   # runtime + pytest/httpx/jupyter; so requirements.txt vai pro runner em produção
cp .env.example .env                                  # preencher as chaves

python -m radar.pipeline --dias 7                     # carga inicial pequena
python -m radar.pipeline --incremental                # o que o n8n roda
python -m radar.pipeline --reprocessar                # refaz transform+load do raw, sem API
python -m radar.pipeline --so-ia --limite 10          # teste de custo da IA
pytest -q
docker compose up -d                                  # n8n em http://localhost:5678
```

## Regras inegociáveis
1. **Nunca commitar segredos.** `.env`, `data/` e `n8n_data/` ficam no `.gitignore`. Nunca escrever chave, senha ou token em código, notebook, log ou workflow exportado. Se encontrar uma, pare e avise.
2. **Bruto primeiro.** `extract.py` só grava JSON em `data/raw/`. Transformação nunca chama a API. Arquivos brutos não são editados.
3. **Idempotência.** Toda carga é upsert (`ON CONFLICT`). Rodar duas vezes não pode duplicar linhas. O upsert de `proposicoes` nunca sobrescreve as colunas `*_ia`.
4. **Comece pequeno.** Teste com 7 dias antes de 30. Teste a IA com `--limite 10` antes do volume total, e registre o custo em `ia_execucoes`.
5. **IA não é decoração.** Toda coluna de IA precisa aparecer numa saída (alerta, email, query de indicador ou README).
6. **Seja gentil com a API.** `itens=100`, `sleep` entre chamadas, retry com backoff, e `/votacoes` com janelas de no máximo 3 meses.

## Convenções
- Código, nomes de tabela e coluna em **português, snake_case, sem acento** (`data_apresentacao`, `tema_ia`).
- Fatos guardam IDs e medidas; nomes e descrições ficam nas dimensões.
- Funções pequenas e com type hints. `logging` em vez de `print` nos módulos (`print` só no notebook).
- SQL de schema em `sql/`, numerado (`001_`, `002_`). Nada de criar tabela pelo Pandas em produção, só em staging.
- Prompts da IA versionados em `docs/prompts.md`; qualquer mudança no prompt vira nova versão lá.
- Commits pequenos, no padrão Conventional Commits, em português: `feat: carga incremental de votacoes`, `fix: retry em timeout`, `docs: prints no readme`. Nunca um commit "projeto final".

## Como trabalhar comigo (autor)
- Explique as decisões em poucas linhas: o projeto é de estudo e as decisões vão para o README.
- Antes de rodar algo que gasta crédito de IA ou faz milhares de chamadas na API, mostre a estimativa e peça ok.
- Ao terminar uma tarefa do `docs/PLAN.md`, marque o checkbox e sugira a mensagem de commit.
- Prefira soluções simples que eu consiga explicar numa entrevista a soluções "espertas".

## Gotchas conhecidos da API da Câmara
- `links[rel="next"]` é a forma confiável de paginar; ele já traz os parâmetros.
- Muitas votações não são nominais, e aí `/votacoes/{id}/votos` vem com `dados: []`. Isso é esperado, não é erro.
- `valorLiquido` em despesas pode ser negativo (estorno). Marcar com flag, não descartar.
- IDs de deputado e partido vêm dentro de URIs; extrair com `uri.split("/")[-1]`.
- `/votacoes` com intervalo maior que 3 meses devolve erro 400.
- ~90% das proposições são requerimentos; a IA só roda em `PL, PLP, PEC, MPV, PDL`.
