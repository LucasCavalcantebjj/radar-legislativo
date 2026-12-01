# SPEC: Radar Legislativo

Especificação técnica do pipeline. O *porquê* está no [PRD.md](PRD.md), e a ordem de execução está no [PLAN.md](PLAN.md).

## 1. Arquitetura

```
              ┌──────────────── n8n (Docker, local) ────────────────┐
              │ Cron 06h ─► HTTP POST runner:8000/run ─► Postgres ─► Telegram │
              └──────────────────────────┬──────────────────────────┘
                                         │
API Câmara ──► extract.py ──► data/raw/*.json ──► transform.py ──► load.py ──► Supabase (Postgres)
 (requests,      (paginação,     (imutável,         (Pandas,         (SQLAlchemy,       │
  retry)          retry)          por data)          validação)       upsert)           │
                     BRONZE                             PRATA (fatos/dimensões + IA)   │
                                                                                      ▼
                                                     enrich_ia.py ◄── proposições sem tema
                                                     (Claude Haiku) ──► tema, resumo, relevância
                                                                                      │
                                                                                      ▼
                                                          sql/010_indicadores.sql (views)
                                                                     OURO
```

Camadas (nomenclatura medalhão, para organizar o pipeline e o README):
- **Bronze** (`data/raw/*.json`): cópia fiel da resposta da API, sem nenhuma transformação. Produzida por `extract.py`.
- **Prata** (tabelas de `sql/001_schema.sql` no Supabase): dados validados, tipados, deduplicados e modelados em fatos/dimensões, já com as colunas `*_ia` preenchidas depois do enrich. Produzida por `transform.py` + `validate.py` + `load.py` (e `enrich_ia.py` atualiza a prata, não cria uma camada nova).
- **Ouro** (`sql/010_indicadores.sql`, views): agregações prontas para responder às perguntas de negócio do PRD (proposições por tema, presença por partido, deputados mais ativos, cota parlamentar) e para alimentar o alerta do Telegram. É só `CREATE VIEW` sobre a prata — nenhuma tabela ou job de carga novo, pra manter a idempotência simples.

Princípios:
- **Bruto primeiro.** A extração só grava JSON (bronze); a transformação nunca chama a API.
- **Idempotente.** Toda carga é `INSERT ... ON CONFLICT DO UPDATE`, então rodar duas vezes não duplica.
- **Incremental.** Cada execução lê a última data carregada (`pipeline_execucoes`) e busca daí para frente, com 2 dias de sobreposição.
- **IA só no que falta.** `enrich_ia.py` processa apenas proposições relevantes com `tema_ia IS NULL`.

## 2. Estrutura do repositório

```
radar-legislativo/
├── CLAUDE.md
├── README.md
├── requirements.txt
├── .env.example
├── .gitignore
├── docker-compose.yml          # n8n + runner
├── Dockerfile.runner
├── docs/
│   ├── PRD.md  SPEC.md  PLAN.md
│   ├── diagrama.excalidraw  diagrama.png
│   ├── prompts.md
│   └── prints/
├── notebooks/
│   └── 01_exploracao_api.ipynb
├── sql/
│   ├── 001_schema.sql          # camada prata: fatos e dimensões
│   └── 010_indicadores.sql     # camada ouro: views de indicadores
├── radar/
│   ├── __init__.py
│   ├── config.py               # lê .env
│   ├── api_client.py           # sessão requests, retry, paginação
│   ├── extract.py
│   ├── transform.py
│   ├── validate.py
│   ├── load.py
│   ├── enrich_ia.py
│   ├── temas.py                # lista fixa de temas
│   ├── pipeline.py             # orquestra tudo (CLI)
│   └── runner_api.py           # FastAPI com POST /run para o n8n
├── n8n/
│   ├── wf_ingestao_diaria.json
│   └── wf_alerta_telegram.json
├── tests/
│   └── test_validate.py
└── data/                       # no .gitignore
    ├── raw/                    # camada bronze
    └── logs/
```

## 3. Configuração (`.env`)

```
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-haiku-5-5
DATABASE_URL=postgresql+psycopg2://postgres.<ref>:<senha>@aws-0-<regiao>.pooler.supabase.com:5432/postgres
CAMARA_BASE_URL=https://dadosabertos.camara.leg.br/api/v2
IA_MAX_PROPOSICOES=10        # trava de custo; subir só depois do teste
TELEGRAM_BOT_TOKEN=          # usado só no n8n
TELEGRAM_CHAT_ID=
```
Use a connection string do **Session pooler** do Supabase (IPv4). O `.gitignore` precisa ter `.env`, `data/`, `.venv/`, `__pycache__/`, `.ipynb_checkpoints/` e `n8n_data/`.

## 4. Extração

### 4.1 Cliente HTTP (`api_client.py`)
- `requests.Session` com header `Accept: application/json`.
- `timeout=30`; até 4 tentativas com backoff exponencial (1s, 2s, 4s, 8s) para timeout, `ConnectionError` e status 429/5xx. Status 4xx (exceto 429) falha na hora, com log da URL.
- `time.sleep(0.3)` entre requisições, por educação com o servidor.
- Paginação: `itens=100` (é o máximo da API) e loop `while` seguindo `links[rel="next"]` até não existir mais.
- **Atenção (confirmado em 29/11/2026):** sub-recursos como `/proposicoes/{id}/autores`, `/proposicoes/{id}/temas` e `/votacoes/{id}/votos` **não aceitam o parâmetro `itens`** — devolvem erro 400 se ele for enviado. Eles não são paginados (um único `dados`, `links` só com `rel: self`). `get_all` precisa de uma flag `paginar=False` para esses casos.

```python
def get_all(path, params, paginar=True):
    url, dados = f"{BASE}/{path}", []
    params = {**params, "itens": 100} if paginar else params
    while url:
        r = request_with_retry(url, params)
        body = r.json()
        dados.extend(body["dados"])
        url = next((l["href"] for l in body["links"] if l["rel"] == "next"), None)
        params = None        # o link "next" já traz os parâmetros
    return dados
```

### 4.2 Endpoints usados

| Entidade | Endpoint | Filtros | Observações (testado em 29/11/2026) |
|---|---|---|---|
| Partidos | `GET /partidos` | `itens=100` | ~22 partidos |
| Deputados | `GET /deputados` | `idLegislatura=57` | **878** registros, não 513: o filtro traz todo mundo com mandato em algum momento da legislatura (titulares + suplentes que assumiram), não só quem está em exercício agora. Útil para não ter FK órfã quando um suplente aparece em `votos`/`autores`. Mas só **648 ids são únicos** — 230 deputados aparecem mais de uma vez (mandatos não contínuos); a regra de validação `drop_duplicates(subset=pk, keep="last")` (SPEC §5) já resolve, mas conferir se a ordem da API garante que a última ocorrência é a mais recente. Traz `siglaPartido` e `uriPartido` |
| Proposições | `GET /proposicoes` | `dataApresentacaoInicio`, `dataApresentacaoFim` | 1.678 em 7 dias (~7.200/30 dias, bate com a estimativa; todos os tipos) |
| Proposição (detalhe) | `GET /proposicoes/{id}` | | `statusProposicao`, `urlInteiroTeor`, `keywords`, `ementaDetalhada`. Só para os tipos relevantes (~600 em 30 dias) |
| Autores | `GET /proposicoes/{id}/autores` | | `uri` do deputado (extrair o id), `proponente`, `ordemAssinatura` |
| Temas oficiais | `GET /proposicoes/{id}/temas` | | Classificação da própria Câmara; serve de base para comparar com a IA |
| Votações | `GET /votacoes` | `dataInicio`, `dataFim` | 288 em 7 dias (semana mais fraca que a média). **O intervalo máximo é de 3 meses** (dá erro 400 acima disso) |
| Votos | `GET /votacoes/{id}/votos` | | Só votações nominais têm votos; o resto volta com `dados: []` (normal) |
| Despesas | `GET /deputados/{id}/despesas` | `ano`, `mes` | Uma chamada paginada por deputado por mês, ~878 × N. Mês corrente vem vazio (notas ainda não lançadas) — usar o último mês fechado |

Tipos relevantes para detalhe e IA: `PL, PLP, PEC, MPV, PDL` (dá para filtrar direto com `siglaTipo=PL,PLP,PEC,MPV,PDL`).

### 4.3 Armazenamento bruto (camada bronze)
```
data/raw/<entidade>/<AAAA-MM-DD>/<execucao_id>/pagina_0001.json   # partidos, deputados, proposicoes, votacoes
data/raw/proposicoes_detalhe/<id>.json
data/raw/proposicoes_autores/<id>.json
data/raw/proposicoes_temas/<id>.json
data/raw/votos/<id_votacao>.json
data/raw/despesas/<ano>-<mes>/<id_deputado>.json
```
Os quatro últimos são por id (sem data/execução): detalhe, autores, temas e votos sempre refletem o estado mais recente da proposição/votação, então reprocessar significa simplesmente buscar de novo, sem precisar de histórico por execução.
Arquivos brutos nunca são editados. A transformação lê sempre a execução mais recente de cada data.

## 5. Transformação e validação (`transform.py`, `validate.py`)

- Leitura com `pd.json_normalize()` (achata `statusProposicao.*`).
- IDs derivados das URIs: `int(uri.rstrip("/").split("/")[-1])`.
- Datas em `datetime64` (`pd.to_datetime(..., errors="coerce")`).

### Regras de validação

| Tabela | Regra | Ação se falhar |
|---|---|---|
| Todas | Chave primária não nula e única | Descarta nulos; `drop_duplicates(subset=pk, keep="last")` |
| proposicoes | `ementa`, `sigla_tipo`, `data_apresentacao` não nulos | Descarta e registra no log |
| proposicoes, votacoes | Data entre `2023-02-01` (início da 57ª legislatura) e hoje | Descarta e registra |
| despesas | `valor_documento > 0` | Descarta e registra |
| despesas | `valor_liquido < 0` | **Não descartar.** A API devolve valores líquidos negativos (estornos/compensações, confirmado em 29/11). Manter e marcar `flag_valor_negativo = true` |
| despesas | `cnpj_cpf_fornecedor` só com dígitos | Limpar com regex |
| votos | `id_deputado` existe em `deputados` | Se não existir, buscar `/deputados/{id}` e inserir na dimensão |

Cada execução grava um resumo das validações (linhas lidas, descartadas por regra e carregadas) em `pipeline_execucoes.detalhes` (JSONB). Isso vira um print bom para o README.

## 6. Modelo de dados (`sql/001_schema.sql`, camada prata)

```sql
-- Dimensões
create table if not exists partidos (
  id_partido   int primary key,
  sigla        text not null,
  nome         text not null,
  atualizado_em timestamptz default now()
);

create table if not exists deputados (
  id_deputado   int primary key,
  nome          text not null,
  id_partido    int references partidos(id_partido),
  sigla_partido text,
  sigla_uf      char(2),
  id_legislatura int,
  url_foto      text,
  email         text,
  atualizado_em timestamptz default now()
);

-- Fatos
create table if not exists proposicoes (
  id_proposicao     int primary key,
  sigla_tipo        text not null,
  numero            int,
  ano               int,
  ementa            text not null,
  data_apresentacao timestamp not null,
  situacao          text,
  orgao_situacao    text,
  url_inteiro_teor  text,
  temas_camara      text[],
  -- camada de IA
  tema_ia           text,
  relevancia_ia     text check (relevancia_ia in ('alta','media','baixa')),
  resumo_ia         text,
  ia_modelo         text,
  ia_processado_em  timestamptz,
  carregado_em      timestamptz default now()
);
create index if not exists ix_prop_data on proposicoes(data_apresentacao);
create index if not exists ix_prop_tema on proposicoes(tema_ia);

create table if not exists proposicao_autores (
  id_proposicao    int references proposicoes(id_proposicao),
  id_deputado      int references deputados(id_deputado),
  ordem_assinatura int,
  proponente       boolean,
  primary key (id_proposicao, id_deputado)
);

create table if not exists votacoes (
  id_votacao          text primary key,        -- ex: '2532113-40'
  data                date not null,
  data_hora_registro  timestamp,
  sigla_orgao         text,
  id_proposicao_objeto int,                     -- sem FK: pode ser de fora da janela
  descricao           text,
  aprovacao           boolean,
  carregado_em        timestamptz default now()
);

create table if not exists votos (
  id_votacao    text references votacoes(id_votacao),
  id_deputado   int  references deputados(id_deputado),
  tipo_voto     text not null,                  -- Sim, Não, Abstenção, Obstrução, Artigo 17
  data_registro timestamp,
  primary key (id_votacao, id_deputado)
);

create table if not exists despesas (
  id_despesa          text primary key,         -- md5(id_deputado|cod_documento|num_documento|parcela|valor_liquido)
  id_deputado         int references deputados(id_deputado),
  ano                 int not null,
  mes                 int not null check (mes between 1 and 12),
  tipo_despesa        text,
  data_documento      date,
  valor_documento     numeric(12,2),
  valor_liquido       numeric(12,2),
  valor_glosa         numeric(12,2),
  flag_valor_negativo boolean default false,
  nome_fornecedor     text,
  cnpj_cpf_fornecedor text,
  url_documento       text
);

-- Controle
create table if not exists pipeline_execucoes (
  id           bigserial primary key,
  iniciado_em  timestamptz default now(),
  finalizado_em timestamptz,
  status       text,                            -- sucesso | erro
  data_inicio  date,
  data_fim     date,
  detalhes     jsonb
);

create table if not exists ia_execucoes (
  id             bigserial primary key,
  executado_em   timestamptz default now(),
  modelo         text,
  qtd_proposicoes int,
  input_tokens   int,
  output_tokens  int,
  custo_usd      numeric(10,5)
);
```

Por que fato e dimensão: o fato só guarda IDs e medidas. Se um deputado troca de partido, só a linha dele em `deputados` muda, e nenhuma linha de `votos` precisa ser alterada.

Limitação conhecida (vai na seção de decisões do README): `deputados.id_partido` guarda o partido **atual**. O partido na data do voto fica como próximo passo.

## 7. Carga (`load.py`)

- SQLAlchemy com `create_engine(DATABASE_URL, pool_pre_ping=True)`.
- Upsert: grava num `staging_<tabela>` temporário com `df.to_sql(..., if_exists="replace")` e depois roda `INSERT INTO <tabela> SELECT ... FROM staging ON CONFLICT (<pk>) DO UPDATE SET ...`. Em `proposicoes`, **o upsert não sobrescreve as colunas `*_ia`**.
- Ordem: `partidos → deputados → proposicoes → proposicao_autores → votacoes → votos → despesas`, tudo numa transação por entidade.

## 8. Camada de IA (`enrich_ia.py`)

### 8.1 Temas fixos (`temas.py`)
`Tributário e Fiscal`, `Trabalho e Previdência`, `Saúde`, `Educação`, `Meio Ambiente e Energia`, `Tecnologia, Dados e IA`, `Segurança Pública e Justiça`, `Agronegócio`, `Infraestrutura e Transportes`, `Economia, Finanças e Mercado`, `Direitos e Sociedade`, `Administração Pública e Política`.

**Temas críticos para alerta** (configurável): `Tecnologia, Dados e IA`, `Tributário e Fiscal`, `Trabalho e Previdência`.

### 8.2 Chamada
- SDK `anthropic`, modelo `ANTHROPIC_MODEL` (padrão `claude-haiku-5-5`), `max_tokens=400`, `temperature=0`.
- Saída estruturada via **tool use forçado** (`tool_choice={"type": "tool", "name": "classificar_proposicao"}`), o que garante JSON válido sem precisar fazer parse de texto livre.
- Entrada: `sigla_tipo numero/ano`, `ementa`, `ementaDetalhada` e `keywords` (se houver). O texto integral fica fora do MVP por custo.

```python
TOOL = {
  "name": "classificar_proposicao",
  "description": "Registra o tema, a relevância e o resumo executivo de uma proposição legislativa.",
  "input_schema": {
    "type": "object",
    "properties": {
      "tema": {"type": "string", "enum": TEMAS},
      "relevancia": {"type": "string", "enum": ["alta", "media", "baixa"]},
      "resumo_executivo": {"type": "string", "description": "Até 3 linhas, linguagem clara para executivo não advogado."}
    },
    "required": ["tema", "relevancia", "resumo_executivo"]
  }
}
```

### 8.3 Prompt (versionar em `docs/prompts.md`)
**System:**
> Você é analista sênior de relações governamentais da Bússola Pública. Classifica proposições da Câmara dos Deputados para clientes corporativos (escritórios de advocacia, áreas de RelGov, associações setoriais). Seja objetivo e neutro, sem opinião política.

**User:**
> Proposição: {sigla_tipo} {numero}/{ano}
> Ementa: {ementa}
> Detalhes: {ementa_detalhada}
> Palavras-chave: {keywords}
>
> 1. Escolha UM tema da lista permitida, o que melhor descreve o impacto principal.
> 2. Relevância para empresas: **alta** se cria ou altera tributo, obrigação regulatória, regra trabalhista ou setor econômico inteiro; **media** se afeta um setor específico ou programa público; **baixa** se for homenagem, data comemorativa, denominação de via ou efeito apenas local.
> 3. Resuma em no máximo 3 linhas, em português claro, dizendo o que muda e para quem.

### 8.4 Controle de custo
- `IA_MAX_PROPOSICOES` limita cada execução (10 no teste, depois o volume total).
- Ler `response.usage.input_tokens` e `output_tokens`, multiplicar pelo preço por milhão de tokens do modelo (constante em `config.py`, conferida na página de preços da Anthropic no dia do teste) e gravar em `ia_execucoes`.
- README: tabela com "custo de 10 proposições → custo estimado do mês (~600 relevantes)".
- Erro da API (429/5xx): retry com backoff; se falhar, deixa `tema_ia` nulo e tenta de novo na próxima execução.

### 8.5 Validação da IA (vale ponto em "IA aplicada")
Comparar `tema_ia` com `temas_camara` numa amostra de 30 proposições e mostrar no README a taxa de concordância e 2 ou 3 exemplos em que a IA foi mais útil (ex.: a Câmara marca "Economia" e a IA marca "Tributário e Fiscal").

## 9. Orquestração (`pipeline.py`)

```
python -m radar.pipeline --dias 7              # primeira carga
python -m radar.pipeline --inicio 2026-10-30 --fim 2026-11-28
python -m radar.pipeline --incremental         # usado pelo n8n
python -m radar.pipeline --so-ia --limite 10   # teste de custo
python -m radar.pipeline --reprocessar         # transform+load a partir do raw, sem API
```
Etapas: `extract → transform/validate → load → enrich_ia`. Cada uma registra seu log em `data/logs/AAAA-MM-DD.log` e, no fim, uma linha em `pipeline_execucoes`.

## 10. Automação n8n

### 10.1 Infra (`docker-compose.yml`)
- `n8n` (imagem oficial `n8nio/n8n`), porta 5678, volume `n8n_data`, `GENERIC_TIMEZONE=America/Sao_Paulo`.
- `runner`: imagem Python com o repositório; expõe `POST /run` (FastAPI, `runner_api.py`), que executa `pipeline --incremental` e devolve um JSON com contagens.
- O n8n chama `http://runner:8000/run` pela rede interna do compose. Assim o container do n8n não precisa ter Python, e não é preciso habilitar o nó Execute Command.

### 10.2 `wf_ingestao_diaria`
`Schedule Trigger (06:00)` → `HTTP Request POST runner/run` (timeout 30 min) → `IF status == sucesso` → `Execute Workflow: wf_alerta_telegram` / em erro: `Telegram: "Pipeline falhou: {erro}"`.

### 10.3 `wf_alerta_telegram`
`Postgres (credencial Supabase)`:
```sql
select sigla_tipo||' '||numero||'/'||ano as prop, tema_ia, relevancia_ia, resumo_ia,
       'https://www.camara.leg.br/propostas-legislativas/'||id_proposicao as link
from proposicoes
where ia_processado_em >= now() - interval '1 day'
  and (tema_ia = any(array['Tecnologia, Dados e IA','Tributário e Fiscal','Trabalho e Previdência'])
       or relevancia_ia = 'alta')
order by relevancia_ia, data_apresentacao desc;
```
→ `IF tem linhas` → `Telegram: Send Message` (uma por proposição, Markdown):
```
🚨 *{prop}*: {tema_ia} (relevância {relevancia_ia})
{resumo_ia}
{link}
```

### 10.4 Opcional: `wf_resumo_semanal`
Segunda às 07h: top 5 da semana (relevância alta, mais recentes) mais a contagem por tema → Gmail/SMTP.

Exportar cada workflow em `n8n/*.json` e **remover as credenciais** antes do commit (o n8n exporta só a referência, mas vale conferir).

## 11. Queries de indicadores (`sql/010_indicadores.sql`, camada ouro)
Cada indicador vira uma `CREATE VIEW` em cima das tabelas de prata — sem tabela nova, sem job de carga adicional, só leitura agregada.
1. Proposições por tema por semana: `date_trunc('week', data_apresentacao), tema_ia, count(*)`.
2. Presença por partido em votações nominais: `votos ⨝ deputados`, agrupado por `sigla_partido`, `count(*) / nº de votações nominais`.
3. Orientação por partido: % de `Sim` por partido nas votações do plenário.
4. Deputados mais ativos: `proposicao_autores where proponente` agrupado por deputado.
5. Cota parlamentar: `sum(valor_liquido)` por partido, UF e `tipo_despesa`.

## 12. Testes e qualidade
- `tests/test_validate.py` (pytest): uma função por regra da seção 5, com DataFrames pequenos montados no teste.
- Checagem pós-carga: `select count(*)` por tabela e FKs órfãs = 0, mostrada no log.
- Antes de cada commit: `git diff --cached | grep -i "sk-ant\|password"` deve vir vazio.
