# Prompts da IA

Versionamento dos prompts usados em `radar/enrich_ia.py`. Qualquer mudança no texto do
system prompt, do user prompt ou no schema da tool vira uma nova versão aqui, mesmo que
pequena — serve de histórico para explicar por que a IA classificou algo de um jeito e
não de outro.

## v1 — 06/12/2026

Modelo: `claude-haiku-4-5` (`ANTHROPIC_MODEL`). `max_tokens=400`, `temperature=0`,
saída forçada via tool use (`tool_choice={"type": "tool", "name": "classificar_proposicao"}`).

**System:**
> Você é analista sênior de relações governamentais da Bússola Pública. Classifica
> proposições da Câmara dos Deputados para clientes corporativos (escritórios de
> advocacia, áreas de RelGov, associações setoriais). Seja objetivo e neutro, sem
> opinião política.

**User** (`radar.enrich_ia.montar_mensagem_usuario`):
> Proposição: {sigla_tipo} {numero}/{ano}
> Ementa: {ementa}
> Detalhes: {ementa_detalhada}
> Palavras-chave: {keywords}
>
> 1. Escolha UM tema da lista permitida, o que melhor descreve o impacto principal.
> 2. Relevância para empresas: **alta** se cria ou altera tributo, obrigação regulatória,
>    regra trabalhista ou setor econômico inteiro; **media** se afeta um setor específico
>    ou programa público; **baixa** se for homenagem, data comemorativa, denominação de
>    via ou efeito apenas local.
> 3. Resuma em no máximo 3 linhas, em português claro, dizendo o que muda e para quem.

`ementa_detalhada` e `keywords` vêm do bruto (`data/raw/proposicoes_detalhe/{id}.json`,
campos `ementaDetalhada`/`keywords` da API), não da camada prata — essas colunas não
fazem parte do schema de `proposicoes` (ver `sql/001_schema.sql`). Quando o campo é nulo,
entra como `(nao informado)`.

**Tool (`classificar_proposicao`):**
```python
{
  "tema": {"type": "string", "enum": TEMAS},            # 12 temas fixos, radar/temas.py
  "relevancia": {"type": "string", "enum": ["alta", "media", "baixa"]},
  "resumo_executivo": {"type": "string"},                 # até 3 linhas
}
```

**Ainda não validado com dados reais** — o teste de custo com `--so-ia --limite 10`
(primeiro item do Bloco 3) depende da chave da Anthropic, que ainda não tinha sido
criada quando esta versão foi escrita. Resultado da primeira rodada e eventuais ajustes
de prompt entram como v2 aqui.

## v2 — 13/12/2026

Mesmo texto do v1 (system e user). Mudou só a descrição do campo `relevancia` na tool,
de um `enum` sem descrição pra:

```python
"relevancia": {
    "type": "string",
    "enum": ["alta", "media", "baixa"],
    "description": "Exatamente um destes valores, sem acento: alta, media ou baixa.",
},
```

**Validado com dados reais em 13/12/2026:** rodado para as 896 proposições relevantes
(PL/PLP/PEC/MPV/PDL) acumuladas até a data — **100% classificadas**, em lotes de
`--so-ia --limite`. Custo logado em `ia_execucoes`: **US$ 1,76** (20 execuções, 805
proposições com execução registrada). As outras ~91 tiveram a classificação salva mas
perderam o registro de custo por causa do bug corrigido em `fix: nao aborta o lote de IA
quando salvar a classificacao falha` (lotes anteriores a esse fix) — custo real total
estimado em **≈ US$ 1,96** pras 896. Média de **≈ US$ 0,0022 por proposição**, o que
projeta pra **≈ US$ 1,30-1,50/mês** pras ~600 proposições relevantes/mês estimadas no
PLAN.

**Revisão manual de 10 resultados (item 47):** amostra variada de temas (Economia,
Tributário, Meio Ambiente, Trabalho e Previdência, Administração Pública etc.) — tema e
relevância bateram com a ementa em todos os casos revisados, nenhum ajuste de prompt foi
necessário no texto do system/user.

**Achado durante a rodada em escala:** em 3 de ~896 chamadas (~0,3%), a Anthropic
devolveu `relevancia: "média"` (com acento), violando o check constraint de
`relevancia_ia` (`sql/001_schema.sql`). Isso derrubava o lote inteiro antes do fix em
`enrich_ia.enriquecer` (ver commit `fix: nao aborta o lote de IA quando salvar a
classificacao falha`). A descrição acima na tool foi adicionada como reforço, mas a
defesa real é o catch mais amplo no código — a IA não segue o enum 100% das vezes mesmo
com `tool_choice` forçado.

**Comparação `tema_ia` × `temas_camara` (item 49 do PLAN, SPEC §8.5), amostra aleatória de
30 proposições em 13/12/2026:** os vocabulários são diferentes (os 12 temas fixos vs. as
tags livres da Câmara), então concordância exata não existe — avaliado por sobreposição de
conceito. **Taxa de concordância semântica: ≈19/30 (63%)** (ex: `Saúde`↔`Saúde`,
`Trabalho e Previdência`↔`Trabalho e Emprego`).

Exemplos onde a IA foi mais útil (pro README, SPEC §8.5 pede 2-3):
1. **PEC 26/2026** (reforma fiscal ampla) — Câmara não deu nenhuma tag (`temas_camara = []`
   no banco); a IA: `Tributário e Fiscal`.
2. **PLP 294/2026** (reduz alíquotas do Simples Nacional) — Câmara: `Finanças Públicas e
   Orçamento` (genérico); IA: `Tributário e Fiscal` (específico).
3. **PL 5967/2026** (muda limite do lucro presumido) — mesmo padrão: Câmara não tem uma tag
   fiscal específica no vocabulário dela, a IA tem.

Achado a documentar com honestidade (não só os pontos positivos): 7 dos 30 eram PDLs de
outorga de rádio comunitária, onde a IA sempre marca `Administração Pública e Política`
(é um decreto legislativo aprovando ato do Executivo) e a Câmara marca `Comunicações`
(o setor afetado) — pra uma consultoria que importa o setor afetado, a tag da Câmara é
mais útil aí. E em 2-3 casos (ex: PL 5911/2026, sobre registro de emergência de
motociclistas, que a IA marcou `Segurança Pública e Justiça` mas é mais sobre trânsito/
saúde) a Câmara acertou melhor que a IA.
