# PRD: Radar Legislativo (Bússola Pública)

> Projeto Integrador, Fase 1 (T02), Pós em Engenharia de Dados Xperiun
> Autor: Lucas · Entrega: 15/12/2026 · Status: rascunho v1

## 1. Contexto e problema

A Bússola Pública é uma consultoria (fictícia) que vende inteligência legislativa para escritórios de advocacia, áreas de Relações Governamentais e associações setoriais. Cada cliente paga **R$ 15 mil por mês** por um relatório semanal que hoje é montado à mão por dois analistas que leem o site da Câmara o dia inteiro.

Os dados são públicos, gratuitos e atualizados todo dia pela API de Dados Abertos da Câmara. O problema não é falta de dado, é falta de engenharia de dados:

| Gargalo atual | Consequência |
|---|---|
| Não existe base de dados, só planilhas pessoais | Nada é reaproveitado, nada é auditável |
| Não há histórico organizado | Consultas antigas se perdem |
| Classificação por tema inconsistente (um analista escreve "Tecnologia", outro "Inovação financeira") | Métricas do relatório não batem |
| Alertas dependem da memória do analista | Projeto polêmico entra na sexta à noite e o cliente descobre pelo jornal de segunda |
| Nenhum indicador é medido | Ninguém sabe quantas proposições por tema entram por semana, qual partido vota mais, qual deputado é mais ativo |

## 2. Objetivo

Construir um **pipeline de ETL com IA, automatizado e versionado**, que todo dia:

1. extrai proposições, votações, votos, deputados, partidos e despesas da API da Câmara;
2. valida, modela e carrega tudo num PostgreSQL na nuvem (Supabase);
3. classifica cada proposição relevante por tema e gera um resumo executivo com o Claude;
4. dispara alertas e resumos para o cliente sem depender de ninguém lembrar.

## 3. Usuários

| Persona | O que precisa |
|---|---|
| **CEO da Bússola Pública** | Ver que o processo escala e virou produto vendável |
| **Analista de RelGov** (cliente) | Saber em minutos, não em dias, quando entra algo do tema dele, com um resumo que ele entende sem ser advogado |
| **Avaliador / recrutador** | Abrir o README, entender o problema, ver o banco no ar e o n8n rodando |

## 4. Escopo

### Dentro do escopo (MVP para 15/12)
- **R1. Extração** com `requests`: paginação até o fim, `try/except` com retry, JSON bruto salvo em disco antes de qualquer transformação.
- **R2. Transformação** com Pandas: nulos em campos obrigatórios, datas em range válido, valores monetários coerentes, deduplicação.
- **R3. Pipeline em camadas (bronze/prata/ouro)**: bronze é o JSON bruto em `data/raw/`; prata é o modelo dimensional no Supabase (fatos `proposicoes`, `votacoes`, `votos`, `despesas`; dimensões `deputados`, `partidos`; ponte `proposicao_autores`); ouro são as views de indicadores em `sql/010_indicadores.sql`.
- **R4. Volume mínimo**: pelo menos **30 dias** de dados no banco (começando por 7).
- **R5. Camada de IA** com Claude Haiku: para cada proposição relevante (PL, PLP, PEC, MPV, PDL), uma chamada que devolve `tema` (de uma lista fixa), `resumo_executivo` (até 3 linhas) e `relevancia` (alta, média, baixa). Custo medido e registrado.
- **R6. A IA muda a saída** (sem "teatro de IA"): o tema e o resumo aparecem no alerta do Telegram e no resumo semanal.
- **R7. Automação n8n** (local, Docker): (a) ingestão incremental diária às 06h; (b) alerta no Telegram quando entra proposição de tema crítico ou relevância alta; (c) opcional: email semanal com top 5.
- **R8. Versionamento**: GitHub com commits frequentes e descritivos, `.gitignore`, `.env.example`, `requirements.txt`.
- **R9. Documentação**: README com problema, diagrama (Excalidraw), modelo de tabelas, decisões, prompts, como rodar e prints.
- **R10. Pitch**: até 6 slides (problema, solução, demo, próximos passos).

### Fora do escopo
- Senado Federal, Diário Oficial e assembleias estaduais.
- Dashboard dedicado (fica como próximo passo; se sobrar tempo, prints de queries no SQL Editor do Supabase servem de demo).
- Histórico de vários anos.
- Autenticação multi-cliente, front-end próprio.

## 5. Decisões já tomadas

| Decisão | Escolha | Motivo |
|---|---|---|
| Banco | Supabase (Postgres gerenciado) | Recomendado no guia, link compartilhável, Table Editor para demo |
| IA | **Claude Haiku (Anthropic)**, Caminho B ampliado: resumo + tema na mesma chamada | Sem chave da OpenAI; a Anthropic não oferece API de embeddings. Uma chamada só gera as duas colunas, e o tema alimenta o alerta |
| Orquestração | n8n self-hosted via Docker | Preferência do autor; o cron das 06h só dispara com o PC ligado, e para a apresentação basta o print de uma execução |
| Ambiente de dev | VS Code, scripts `.py` e um notebook de exploração | |
| Filtro de IA | Só tipos PL, PLP, PEC, MPV, PDL | Em 30 dias entram ~7.000 proposições, mas ~6.400 são requerimentos e afins (ex: "voto de louvor"). Os tipos relevantes são ~600, o que mantém custo e ruído baixos |
| Camadas do ETL | Nomenclatura medalhão (bronze/prata/ouro) | Organiza o pipeline em etapas claras para o README e o pitch; ouro é só `CREATE VIEW` sobre a prata, sem job de carga extra |

## 6. Métricas de sucesso

| Dimensão da avaliação | Critério de aceite |
|---|---|
| Funcionamento | `python -m radar.pipeline --dias 30` roda do início ao fim sem erro, e uma segunda execução não duplica linhas (idempotente) |
| Modelagem | Fatos só com IDs e medidas; nomes nas dimensões; FKs válidas; queries de indicadores rodam |
| IA aplicada | 100% das proposições relevantes com `tema` preenchido; o tema aparece no alerta e no resumo; custo por proposição documentado |
| Automação | Workflow das 06h e o de alerta exportados em `.json`, com print de execução bem-sucedida |
| Comunicação | README com diagrama, prints e instruções que um terceiro consegue seguir; pitch de até 6 slides |

**Indicadores que o banco precisa responder** (vão para o README e para o pitch):
1. Quantas proposições por tema entraram por semana?
2. Qual partido mais vota (presença em votações nominais) e como cada partido vota?
3. Qual deputado é mais ativo (autoria de proposições)?
4. Quanto se gastou de cota parlamentar por partido, por UF e por tipo de despesa?

## 7. Riscos

| Risco | Mitigação |
|---|---|
| API lenta, timeout ou erro 5xx | Retry com backoff, JSON bruto em disco, reprocessar sem chamar a API |
| Limites da API (máx. 100 itens por página; votações aceitam no máximo 3 meses por consulta) | Paginar via `links.next` e quebrar o período em janelas |
| Custo de IA fora de controle | Teste com 10 proposições, tabela `ia_execucoes` com tokens e custo, e só processar o que ainda não tem tema |
| Vazar a chave da Anthropic ou a senha do Supabase | `.env` no `.gitignore` desde o primeiro commit, e só `.env.example` versionado |
| PC desligado às 06h (n8n local) | Documentar a limitação e deixar a migração para n8n Cloud ou VPS como próximo passo |
| Deixar o n8n para o fim | O primeiro workflow sobe junto com a carga no banco (ver PLAN.md) |

## 8. Próximos passos (pós-entrega, vão para o pitch)
- Dashboard (Metabase ou Power BI) em cima do Supabase.
- Busca semântica com embeddings (Voyage AI ou modelo local) e pgvector.
- Tramitação das proposições: alertar quando um PL do tema do cliente muda de situação.
- Senado Federal como segunda fonte.
- Perfis por cliente (temas de interesse, canal de alerta).
