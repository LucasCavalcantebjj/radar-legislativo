# PLAN: Radar Legislativo

Entrega **terça, 15/12/2026**. Meta: **tudo pronto até domingo, 13/12**, deixando segunda e terça de folga. Ritmo esperado: 1 a 2 horas por dia. Cada bloco termina com algo rodando e commitado.
Detalhes técnicos estão no [SPEC.md](SPEC.md) e os requisitos no [PRD.md](PRD.md).

## Visão geral

| # | Bloco | Datas | Etapa do guia | Resultado do bloco |
|---|---|---|---|---|
| 1 | Base e extração | dom 29/11 a ter 1/12 | 1 e 2 | JSON bruto de 7 dias em `data/raw/` (camada bronze) |
| 2 | Transformação, carga e 1º n8n | qua 2/12 a sex 4/12 | 3 (+ início da 5) | Supabase com 30 dias (camada prata), n8n disparando o pipeline |
| 3 | Camada de IA | sáb 5/12 a ter 8/12 | 4 | `tema_ia` e `resumo_ia` preenchidos na prata, custo medido |
| 4 | Alertas, documentação e pitch | qua 9/12 a dom 13/12 | 5 + entregáveis | Telegram funcionando, README, slides |
| | Folga | seg 14/12 e ter 15/12 | | Revisão final e entrega |

## Bloco 1: Base e extração (29/11 a 1/12)

- [x] Criar o repositório `radar-legislativo` no GitHub (público) e clonar no VS Code
- [x] `.gitignore` e `.env.example` **antes** de qualquer chave existir · commit `chore: estrutura inicial, gitignore e env example`
- [x] `python -m venv .venv` e `requirements.txt` (`requests`, `pandas`, `sqlalchemy`, `psycopg2-binary`, `python-dotenv`, `anthropic`, `fastapi`, `uvicorn`, `pytest`, `jupyter`)
- [x] Notebook `01_exploracao_api.ipynb`: testar `/deputados`, `/partidos`, `/proposicoes`, `/votacoes`, `/votacoes/{id}/votos`, `/deputados/{id}/despesas` e anotar os campos que ficam e os que saem, além das hipóteses de perguntas · commit `docs: exploracao da API`
- [x] `api_client.py`: sessão, retry com backoff e paginação por `links.next` · commit `feat: cliente da API com paginacao e retry`
- [x] `extract.py`: grava o bruto por entidade e data (partidos, deputados, proposições, votações) · commit `feat: extracao bruta para data/raw`
- [x] Rodar com 7 dias e conferir arquivos e contagens

**Pronto quando:** `python -m radar.pipeline --dias 7 --so-extracao` termina sem erro e `data/raw/` tem todas as entidades.

## Bloco 2: Transformação, carga e primeiro n8n (2/12 a 4/12)

- [x] Supabase: criar o projeto e rodar `sql/001_schema.sql` no SQL Editor (camada prata) · commit `feat: schema dimensional`
- [x] `transform.py` e `validate.py` com as regras do SPEC §5 · commit `feat: transformacao e validacoes com pandas`
- [x] `tests/test_validate.py` · commit `test: regras de validacao`
- [x] `load.py` com upsert via staging · commit `feat: carga idempotente no supabase`
- [x] `pipeline.py` com CLI (`--dias`, `--inicio/--fim`, `--incremental`, `--reprocessar`) · commit `feat: orquestracao do pipeline via CLI`
- [x] Rodar com 7 dias, depois rodar **de novo** e confirmar que nada duplicou (testado via `--reprocessar` contra o Supabase real, duas vezes, mesma contagem; `tema_ia` setado à mão sobreviveu à re-carga)
- [x] Subir para **30 dias** (`--dias 30`, que conta para trás a partir do dia em que rodar) — 620 proposições, 1.862 votações, 5.633 votos, 4.403 despesas, idempotente e sem órfãos
- [x] `runner_api.py` + `Dockerfile.runner`: n8n (hospedado no EasyPanel, não mais local — ver decisões abaixo) chamando `POST /run` manualmente via workflow `wf_ingestao_manual_teste`, com print da execução bem-sucedida em `docs/prints/n8n_wf_ingestao_manual_teste_sucesso.png`
- [x] Rodar as queries de indicadores 1 a 5 (camada ouro, sem tema ainda) e salvar prints (`sql/010_indicadores.sql`, rodado contra os 30 dias reais no Supabase)

**Pronto quando:** o banco tem 30 dias, a segunda carga não duplica e o n8n dispara o pipeline.

## Bloco 3: Camada de IA (5/12 a 8/12)

- [x] Criar a chave em console.anthropic.com, colocar no `.env` e carregar uns US$ 5 de crédito
- [x] `temas.py` e `enrich_ia.py` com tool use forçado (SPEC §8) · commit `feat: classificacao e resumo com claude`
- [x] **Teste de custo:** rodado em escala real (melhor que `--limite 10`), `ia_execucoes` lido e custo projetado em `docs/prompts.md` v2 (≈US$ 1,96 pras 896 relevantes acumuladas, ≈US$ 1,30-1,50/mês projetado)
- [x] Revisar os resultados à mão e ajustar o prompt se o tema ou a relevância estiverem estranhos · registrado em `docs/prompts.md` v2
- [x] Rodar para todas as relevantes acumuladas (896/896, 100%) · commits `fix: nao aborta o lote de IA...` e `fix: valida e corrige tema/relevancia fora do enum...`
- [x] Comparar com `temas_camara` numa amostra de 30 (SPEC §8.5) · análise completa em `docs/prompts.md`
- [x] Query "proposições por tema por semana" já com `tema_ia`, com print (`docs/prints/vw_proposicoes_por_tema_semana.png`, 14/12)

**Pronto quando:** 100% das relevantes têm tema e resumo, e o custo está documentado.

## Bloco 4: Alertas, documentação e pitch (9/12 a 13/12)

- [x] Bot do Telegram (BotFather), descobrir o `chat_id` e configurar as credenciais no n8n
- [x] `wf_alerta_telegram` com o tema da IA na mensagem e print do alerta chegando no celular (`docs/prints/n8n_wf_alerta_telegram_notificacao.jpg` + `n8n_wf_alerta_telegram_sucesso_01..04.jpg`)
- [x] `wf_ingestao_diaria` com Schedule às 06h chamando runner e alerta, deixando rodar pelo menos 1 manhã com o PC ligado (validado em 14/12: Cron disparou sozinho às 09:50 sem clique manual, pipeline terminou com sucesso — `pipeline_execucoes` id=9; falta só o print pro README)
- [x] Exportar os workflows para `n8n/*.json`, sem credenciais · commit `feat: workflows n8n exportados`
- [ ] (Opcional) `wf_resumo_semanal` por email
- [x] Diagrama (`docs/diagrama.png`) — feito como SVG/HTML renderizado (não no Excalidraw, mas mesmo resultado)
- [x] README: problema, solução, diagrama, modelo de tabelas, decisões e porquês, prompts, custo, como rodar, prints e link do Supabase em modo leitura · commit `docs: readme completo`
- [x] **12 e 13/12:** pitch de 6 slides: (1) problema da Bússola, (2) a solução em uma imagem, (3) demo do banco, (4) demo da IA com alerta, (5) números (volume, custo, tempo de alerta), (6) próximos passos — feito em 14/12, atrasado, como Artifact de slides (revisar e exportar)
- [x] Teste final: clonar o repositório numa pasta limpa e seguir o README do zero (14/12: clone do GitHub, venv, `pip install -r requirements-dev.txt`, `pytest -q` → 103 passed, `python -m radar.pipeline --help` e `docker compose config` ok)

**Pronto quando:** checklist de entregáveis abaixo 100%.

## Checklist de entregáveis

- [x] Repositório GitHub com pipeline, README e instruções (push feito, 16 commits novos em 14/12)
- [x] Commits frequentes e descritivos (meta: 25+) — 35+ commits
- [x] `.gitignore` correto e nenhuma chave no histórico (`.env` nunca commitado, conferido)
- [x] `requirements.txt`
- [x] Supabase com ≥ 30 dias e link de leitura no README (seção 9 do README, testado com curl de verdade em 14/12)
- [x] Workflow n8n `.json` no repositório + print de execução bem-sucedida
- [x] Diagrama, modelo de tabelas, decisões e prompts documentados (tudo no README + `docs/prompts.md`)
- [x] Apresentação de até 6 slides (Canva, v2 com design system do ui-ux-pro-max — link salvo, falta só exportar/baixar)

## Se atrasar (ordem de corte)
1. Corta primeiro o email semanal (opcional).
2. Depois a comparação IA × temas da Câmara (substituir por 3 exemplos).
3. Despesas com 30 dias para todos os deputados → reduzir para o último mês fechado.
4. **Nunca cortar:** n8n funcionando, tema no alerta, README.
