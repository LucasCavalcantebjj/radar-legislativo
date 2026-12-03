# Runner HTTP para o n8n (EasyPanel) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fechar o item pendente do Bloco 2 do `docs/PLAN.md` — expor o pipeline como um serviço HTTP (`runner_api.py`) que o n8n, hospedado remotamente no EasyPanel, consegue chamar para disparar uma carga incremental.

**Architecture:** `radar/pipeline.py` ganha uma função `executar_incremental(engine, hoje=None)` que lê a última execução bem-sucedida em `pipeline_execucoes`, calcula a janela (com 2 dias de sobreposição) e roda extração + carga. `radar/runner_api.py` (FastAPI) expõe isso em `POST /run`, protegido por um segredo compartilhado (`RUNNER_SECRET`) via header, porque esse endpoint fica num domínio público do EasyPanel. `Dockerfile.runner` + `docker-compose.yml` permitem testar isso localmente antes de subir como um segundo App no mesmo EasyPanel do n8n (Abordagem A, já aprovada). O n8n remoto chama essa URL com um `HTTP Request` node.

**Tech Stack:** Python 3.11, FastAPI + uvicorn, SQLAlchemy, pytest, Docker.

**Spec:** `docs/SPEC.md` §9 (orquestração) e §10.1 (infra do runner). Este plano adapta §10.1 para um runner remoto no EasyPanel em vez de um `docker-compose.yml` local com n8n+runner juntos — decisão tomada na conversa de brainstorming desta sessão (Abordagem A).

## Global Constraints

- Nunca commitar segredos: `.env` fica fora do git; só `.env.example` é versionado, com os nomes das variáveis vazios (CLAUDE.md regra 1).
- Toda carga permanece idempotente (upsert `ON CONFLICT`); este plano não toca `load.py` além de uma nova consulta de leitura (CLAUDE.md regra 3).
- Funções pequenas com type hints; `logging` em vez de `print` nos módulos (CLAUDE.md "Convenções").
- Código, nomes de função/variável em português, snake_case, sem acento (CLAUDE.md "Convenções").
- Commits pequenos, Conventional Commits em português (CLAUDE.md "Convenções").
- Não usar o nó "Execute Command" do n8n — o runner é sempre chamado por HTTP (SPEC §10.1).
- `enrich_ia.py` não existe ainda (Bloco 3); `executar_incremental` não deve chamá-lo nem gerar custo de IA.

## Review Focus

1. Primeira chamada a `/run` sem nenhuma linha em `pipeline_execucoes` (banco novo ou tabela vazia) não pode quebrar — precisa cair numa janela inicial padrão em vez de lançar exceção.
2. Chamada a `/run` sem o header `X-Runner-Secret` certo deve devolver 401 e **não** deve rodar o pipeline nem tocar o banco.
3. Se o pipeline falhar no meio (ex.: Supabase fora do ar, erro da API da Câmara), a resposta HTTP não pode vazar a `DATABASE_URL` nem a `ANTHROPIC_API_KEY` no corpo — só uma mensagem genérica; o detalhe completo vai pro log do servidor.
4. Chamar `/run` com o método errado (`GET`) deve devolver 405 do próprio FastAPI, sem executar nada — vale um teste pra confirmar que o mock do pipeline não é chamado.
5. Os caminhos `--dias`, `--inicio/--fim` e `--reprocessar` do CLI não podem regredir: `--incremental` ganha seu próprio ramo em `main()`, sem alterar o comportamento dos outros.

---

## Task 1: Cálculo puro da janela incremental

**Files:**
- Modify: `radar/pipeline.py`
- Test: `tests/test_pipeline_incremental.py` (novo arquivo)

**Interfaces:**
- Produces: `calcular_intervalo_incremental(ultima_data_fim: date | None, hoje: date, sobreposicao_dias: int = 2, janela_inicial_dias: int = 7) -> tuple[date, date]`

- [ ] **Step 1: Write the failing tests**

```python
from datetime import date
from radar import pipeline

def test_calcula_intervalo_com_sobreposicao_de_dois_dias():
    resultado = pipeline.calcular_intervalo_incremental(
        ultima_data_fim=date(2026, 12, 1), hoje=date(2026, 12, 3)
    )
    assert resultado == (date(2026, 11, 29), date(2026, 12, 3))

def test_sem_execucao_anterior_usa_janela_inicial_de_sete_dias():
    resultado = pipeline.calcular_intervalo_incremental(
        ultima_data_fim=None, hoje=date(2026, 12, 3)
    )
    assert resultado == (date(2026, 11, 26), date(2026, 12, 3))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_pipeline_incremental.py -v`
Expected: FAIL com `AttributeError: module 'radar.pipeline' has no attribute 'calcular_intervalo_incremental'`

- [ ] **Step 3: Implement `calcular_intervalo_incremental` em `radar/pipeline.py`**

Usa `timedelta(days=sobreposicao_dias)` subtraído de `ultima_data_fim` quando não é `None`; quando é `None`, usa `hoje - timedelta(days=janela_inicial_dias)`. `data_fim` é sempre `hoje` (o pipeline sempre busca até o dia da execução).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_pipeline_incremental.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add radar/pipeline.py tests/test_pipeline_incremental.py
git commit -m "feat: calcula janela da carga incremental com sobreposicao"
```

---

## Task 2: Última execução bem-sucedida (`load.py`)

**Files:**
- Modify: `radar/load.py`
- Test: `tests/test_load.py` (novo arquivo)

**Interfaces:**
- Produces: `ultima_execucao_sucesso(engine: Engine) -> date | None`

- [ ] **Step 1: Write the failing tests**

```python
from datetime import date
from sqlalchemy import create_engine, text
from radar import load

def _engine_com_tabela_execucoes():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(text(
            "create table pipeline_execucoes ("
            "id integer primary key, status text, data_inicio text, data_fim text)"
        ))
    return engine

def test_retorna_a_maior_data_fim_entre_execucoes_de_sucesso():
    engine = _engine_com_tabela_execucoes()
    with engine.begin() as conn:
        conn.execute(text(
            "insert into pipeline_execucoes (status, data_inicio, data_fim) values "
            "('sucesso', '2026-11-01', '2026-11-10'), "
            "('erro', '2026-11-11', '2026-11-20'), "
            "('sucesso', '2026-11-21', '2026-11-25')"
        ))
    assert load.ultima_execucao_sucesso(engine) == date(2026, 11, 25)

def test_sem_execucoes_retorna_none():
    engine = _engine_com_tabela_execucoes()
    assert load.ultima_execucao_sucesso(engine) is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_load.py -v`
Expected: FAIL com `AttributeError: module 'radar.load' has no attribute 'ultima_execucao_sucesso'`

- [ ] **Step 3: Implement `ultima_execucao_sucesso` em `radar/load.py`**

```python
def ultima_execucao_sucesso(engine: Engine) -> date | None:
    with engine.begin() as conn:
        resultado = conn.execute(
            text("select max(data_fim) from pipeline_execucoes where status = 'sucesso'")
        ).scalar()
    if resultado is None:
        return None
    return resultado if isinstance(resultado, date) else date.fromisoformat(resultado)
```

Precisa de `from datetime import date` no topo do arquivo. A conversão cobre o SQLite dos testes (devolve `str`) e o Postgres de produção (já devolve `date`).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_load.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add radar/load.py tests/test_load.py
git commit -m "feat: consulta a ultima execucao bem sucedida do pipeline"
```

---

## Task 3: `executar_incremental` e o CLI `--incremental`

**Files:**
- Modify: `radar/pipeline.py` (adiciona `executar_incremental`; troca o ramo `--incremental` de `main()`)
- Test: `tests/test_pipeline_incremental.py` (adiciona casos)

**Interfaces:**
- Consumes: `load.ultima_execucao_sucesso(engine) -> date | None`, `load.registrar_execucao(engine, status, data_inicio, data_fim, detalhes)`, `pipeline.calcular_intervalo_incremental(...)` (Task 1), `pipeline.extrair(execucao_id, data_inicio, data_fim)`, `pipeline.reprocessar(engine) -> dict[str, Any]`
- Produces: `executar_incremental(engine: Engine, hoje: date | None = None) -> dict[str, Any]`

- [ ] **Step 1: Write the failing tests**

```python
from unittest.mock import MagicMock, patch
from datetime import date

@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_usa_janela_calculada_e_registra_sucesso(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar
):
    mock_ultima.return_value = date(2026, 12, 1)
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 3}}
    engine = MagicMock()

    resumo = pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_extrair.assert_called_once()
    args, _ = mock_extrair.call_args
    assert args[1:] == (date(2026, 11, 29), date(2026, 12, 3))
    mock_reprocessar.assert_called_once_with(engine)
    mock_registrar.assert_called_once_with(
        engine, status="sucesso", data_inicio=date(2026, 11, 29),
        data_fim=date(2026, 12, 3), detalhes={"proposicoes": {"linhas_carregadas": 3}}
    )
    assert resumo == {"proposicoes": {"linhas_carregadas": 3}}

@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_propaga_erro_e_nao_registra_execucao(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar
):
    mock_ultima.return_value = None
    mock_reprocessar.side_effect = RuntimeError("supabase fora do ar")
    engine = MagicMock()

    with pytest.raises(RuntimeError):
        pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_registrar.assert_not_called()
```

(precisa de `import pytest` no topo do arquivo de teste)

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_pipeline_incremental.py -v`
Expected: FAIL com `AttributeError: module 'radar.pipeline' has no attribute 'executar_incremental'`

- [ ] **Step 3: Implement `executar_incremental` em `radar/pipeline.py`**

```python
def executar_incremental(engine, hoje: date | None = None) -> dict[str, Any]:
    hoje = hoje or date.today()
    ultima_data_fim = load.ultima_execucao_sucesso(engine)
    data_inicio, data_fim = calcular_intervalo_incremental(ultima_data_fim, hoje)
    execucao_id = uuid.uuid4().hex[:8]

    extrair(execucao_id, data_inicio, data_fim)
    resumo = reprocessar(engine)
    load.registrar_execucao(engine, status="sucesso", data_inicio=data_inicio, data_fim=data_fim, detalhes=resumo)
    return resumo
```

Mantém o mesmo padrão do CLI atual: se `extrair` ou `reprocessar` falhar, a excecao propaga e **nenhuma** linha é gravada em `pipeline_execucoes` (nem de erro) — quem decide o que fazer com a falha é a camada acima (CLI deixa o processo estourar; `runner_api`, na Task 4, captura e devolve um JSON de erro).

Depois, em `main()`, troca:
```python
        elif args.incremental:
            raise NotImplementedError("--incremental depende de pipeline_execucoes; implementar no Bloco 2 (n8n)")
```
e o bloco `extrair(...)` / `resumo = reprocessar(engine)` que vem depois do `if/elif/else`, por um ramo próprio que não duplica o registro:

```python
    if args.reprocessar:
        resumo = reprocessar(engine)
        logger.info("Resumo da execucao %s: %s", execucao_id, resumo)
        load.registrar_execucao(engine, status="sucesso", data_inicio=hoje, data_fim=hoje, detalhes=resumo)
    elif args.incremental:
        resumo = executar_incremental(engine)
        logger.info("Resumo da execucao incremental: %s", resumo)
    else:
        if args.dias:
            data_inicio, data_fim = hoje - timedelta(days=args.dias), hoje
        elif args.inicio and args.fim:
            data_inicio, data_fim = date.fromisoformat(args.inicio), date.fromisoformat(args.fim)
        else:
            parser.error("informe --dias, --inicio/--fim, --incremental ou --reprocessar")
            return

        extrair(execucao_id, data_inicio, data_fim)
        resumo = reprocessar(engine)
        logger.info("Resumo da execucao %s: %s", execucao_id, resumo)
        load.registrar_execucao(engine, status="sucesso", data_inicio=hoje, data_fim=hoje, detalhes=resumo)
```

Não mexe no comportamento (já existente, fora de escopo) de `--dias`/`--inicio`/`--fim`/`--reprocessar` registrarem sempre `data_inicio=hoje, data_fim=hoje` em vez da janela real — só preserva.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_pipeline_incremental.py tests/test_pipeline.py tests/test_pipeline_extrair.py -v`
Expected: PASS (inclusive os testes antigos, que não devem regredir)

- [ ] **Step 5: Commit**

```bash
git add radar/pipeline.py tests/test_pipeline_incremental.py
git commit -m "feat: implementa a carga incremental do pipeline"
```

---

## Task 4: `runner_api.py` (FastAPI protegido por segredo)

**Files:**
- Create: `radar/runner_api.py`
- Modify: `radar/config.py` (adiciona `RUNNER_SECRET`)
- Modify: `.env.example` (adiciona `RUNNER_SECRET=`)
- Modify: `requirements.txt` (adiciona `httpx`, exigido pelo `TestClient` do FastAPI)
- Test: `tests/test_runner_api.py` (novo arquivo)

**Interfaces:**
- Consumes: `config.DATABASE_URL`, `config.RUNNER_SECRET`, `load.criar_engine(database_url) -> Engine`, `pipeline.executar_incremental(engine) -> dict[str, Any]` (Task 3)
- Produces: `app` (instância `FastAPI`) com rota `POST /run`

- [ ] **Step 1: Write the failing tests**

```python
from unittest.mock import patch
from fastapi.testclient import TestClient
from radar import runner_api, config

client = TestClient(runner_api.app)

def test_run_sem_segredo_correto_retorna_401(monkeypatch):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    resposta = client.post("/run", headers={"X-Runner-Secret": "errado"})
    assert resposta.status_code == 401

@patch("radar.runner_api.pipeline.executar_incremental")
@patch("radar.runner_api.load.criar_engine")
def test_run_com_segredo_correto_chama_pipeline_e_retorna_sucesso(
    mock_engine, mock_executar, monkeypatch
):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    mock_executar.return_value = {"proposicoes": {"linhas_carregadas": 3}}

    resposta = client.post("/run", headers={"X-Runner-Secret": "segredo-certo"})

    assert resposta.status_code == 200
    assert resposta.json() == {"status": "sucesso", "resumo": {"proposicoes": {"linhas_carregadas": 3}}}

@patch("radar.runner_api.pipeline.executar_incremental")
@patch("radar.runner_api.load.criar_engine")
def test_run_quando_pipeline_falha_retorna_500_sem_vazar_detalhe(
    mock_engine, mock_executar, monkeypatch
):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    mock_executar.side_effect = RuntimeError("postgresql://postgres:senha123@host/db")

    resposta = client.post("/run", headers={"X-Runner-Secret": "segredo-certo"})

    assert resposta.status_code == 500
    assert "senha123" not in resposta.text
    assert resposta.json()["status"] == "erro"

def test_get_run_retorna_405(monkeypatch):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    resposta = client.get("/run")
    assert resposta.status_code == 405
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_runner_api.py -v`
Expected: FAIL com `ModuleNotFoundError: No module named 'radar.runner_api'`

- [ ] **Step 3: Implement `radar/runner_api.py`**

```python
import logging

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse

from radar import config, load, pipeline

logger = logging.getLogger(__name__)
app = FastAPI()


@app.post("/run")
def run(x_runner_secret: str = Header(default="")) -> JSONResponse:
    if not config.RUNNER_SECRET or x_runner_secret != config.RUNNER_SECRET:
        raise HTTPException(status_code=401, detail="segredo invalido")

    engine = load.criar_engine(config.DATABASE_URL)
    try:
        resumo = pipeline.executar_incremental(engine)
    except Exception:
        logger.exception("Falha ao executar o pipeline incremental")
        return JSONResponse(
            status_code=500,
            content={"status": "erro", "erro": "falha ao executar o pipeline, veja os logs do runner"},
        )

    return JSONResponse(status_code=200, content={"status": "sucesso", "resumo": resumo})
```

Também adiciona em `radar/config.py`: `RUNNER_SECRET = os.getenv("RUNNER_SECRET", "")`; em `.env.example`: a linha `RUNNER_SECRET=`; e em `requirements.txt`: a linha `httpx`.

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_runner_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add radar/runner_api.py radar/config.py .env.example requirements.txt tests/test_runner_api.py
git commit -m "feat: endpoint http do runner para o n8n"
```

---

## Task 5: `Dockerfile.runner` + `docker-compose.yml` (teste local)

**Files:**
- Create: `Dockerfile.runner`
- Create: `docker-compose.yml`

Sem testes automatizados (arquivos de infra); a verificação é manual, rodando a imagem de fato.

- [ ] **Step 1: Write `Dockerfile.runner`**

```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY radar/ radar/
CMD ["uvicorn", "radar.runner_api:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 2: Write `docker-compose.yml`**

```yaml
services:
  runner:
    build:
      context: .
      dockerfile: Dockerfile.runner
    ports:
      - "8000:8000"
    env_file:
      - .env
```

- [ ] **Step 3: Build and run locally**

Run: `docker compose up --build`
Expected: log mostra o uvicorn escutando em `0.0.0.0:8000`, sem erro de import.

- [ ] **Step 4: Testar o endpoint de verdade**

Run (outro terminal, com o mesmo `RUNNER_SECRET` do `.env`):
```
curl -X POST http://localhost:8000/run -H "X-Runner-Secret: <valor do .env>"
```
Expected: JSON `{"status": "sucesso", "resumo": {...}}`. **Atenção:** isso chama a API real da Câmara e grava no Supabase de produção (upsert idempotente, sem custo de IA — `enrich_ia` ainda não existe). Pode rodar sem medo, mas não repita dezenas de vezes sem necessidade.

- [ ] **Step 5: Parar o container**

Run: `docker compose down`

- [ ] **Step 6: Commit**

```bash
git add Dockerfile.runner docker-compose.yml
git commit -m "feat: container e compose do runner para teste local"
```

---

## Task 6: Deploy no EasyPanel e workflow manual no n8n (instruções)

Esta tarefa não tem código — é a execução manual que fecha o checklist do Bloco 2. Fazer depois que as Tasks 1 a 5 estiverem com os testes verdes e o teste local (Task 5) tiver funcionado.

- [ ] **Step 1: Gerar um segredo forte para produção**

Run: `openssl rand -hex 16` (ou qualquer gerador de string aleatória) — vai ser o valor de `RUNNER_SECRET` no EasyPanel. Não precisa ser o mesmo do `.env` local.

- [ ] **Step 2: Criar o segundo App no EasyPanel**

No mesmo projeto do n8n: **Create App** → Source: o mesmo repositório GitHub → Build: Dockerfile, caminho `Dockerfile.runner` → porta do serviço: `8000`. Anexar um volume persistente em `/app/data` — sem isso, `data/raw/` (a camada bronze) some a cada redeploy (achado da revisão final).

- [ ] **Step 3: Cadastrar as variáveis de ambiente do App**

`DATABASE_URL`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `CAMARA_BASE_URL`, `IA_MAX_PROPOSICOES`, `RUNNER_SECRET` (o valor gerado no Step 1) — tudo no painel do EasyPanel, nunca no git.

- [ ] **Step 4: Fazer o deploy e anotar a URL pública**

O EasyPanel gera algo como `https://runner-<slug>.easypanel.host`.

- [ ] **Step 5: Testar de fora**

Run: `curl -X POST https://<url-do-runner>/run -H "X-Runner-Secret: <valor do Step 1>"`
Expected: JSON `{"status": "sucesso", ...}`.

- [ ] **Step 6: Criar o workflow manual no n8n**

Em `https://n8n-n8n.hysryw.easypanel.host`: novo workflow (ex.: `wf_ingestao_manual_teste`) com um nó **Manual Trigger** → nó **HTTP Request**: método `POST`, URL = a do runner, um header `X-Runner-Secret` com o valor do Step 1, sem body, e **timeout de 30 min** (SPEC §10.2 — a extração de despesas de ~650 deputados por si só leva alguns minutos; sem isso o n8n marca a execução como falha mesmo quando o pipeline termina com sucesso).

- [ ] **Step 7: Executar e tirar o print**

Clicar em "Execute workflow", confirmar o nó verde com o JSON de sucesso, e salvar o print em `docs/prints/` — isso fecha o item do `docs/PLAN.md`.

- [ ] **Step 8: Atualizar o PLAN.md**

Marcar o checkbox `docker-compose.yml + runner_api.py` no Bloco 2 e sugerir o commit (ex.: `docs: fecha pendencia do runner http no PLAN`).
