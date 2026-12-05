-- Camada ouro: views de indicadores em cima da camada prata (sql/001_schema.sql).
-- Sem tabela nova nem job de carga: so agregacao de leitura.

-- 1. Proposicoes por tema por semana (tema_ia so e preenchido no Bloco 3).
create or replace view vw_proposicoes_por_tema_semana as
select
  date_trunc('week', data_apresentacao) as semana,
  tema_ia,
  count(*) as qtd_proposicoes
from proposicoes
group by 1, 2
order by 1, 2;

-- 2. Presenca por partido em votacoes nominais: total de votos registrados pelos
-- deputados do partido, sobre (deputados do partido x votacoes nominais no periodo) —
-- sem dividir pelo tamanho do partido, um partido maior sempre apareceria no topo
-- so por ter mais gente votando, nao por comparecer mais (achado da revisao do Bloco 2).
create or replace view vw_presenca_por_partido as
select
  d.sigla_partido,
  count(*) as votos_registrados,
  count(distinct d.id_deputado) as qtd_deputados,
  (select count(distinct id_votacao) from votos) as total_votacoes_nominais,
  round(
    count(*)::numeric / nullif(count(distinct d.id_deputado) * (select count(distinct id_votacao) from votos), 0),
    2
  ) as presenca_relativa
from votos v
join deputados d on d.id_deputado = v.id_deputado
group by d.sigla_partido
order by presenca_relativa desc;

-- 3. Orientacao por partido: % de "Sim" nas votacoes do plenario (PLEN).
create or replace view vw_orientacao_por_partido as
select
  d.sigla_partido,
  count(*) filter (where v.tipo_voto = 'Sim') as votos_sim,
  count(*) as votos_totais,
  round(100.0 * count(*) filter (where v.tipo_voto = 'Sim') / count(*), 1) as pct_sim
from votos v
join deputados d on d.id_deputado = v.id_deputado
join votacoes vo on vo.id_votacao = v.id_votacao
where vo.sigla_orgao = 'PLEN'
group by d.sigla_partido
order by pct_sim desc;

-- 4. Deputados mais ativos: autoria (proponente) de proposicoes relevantes.
create or replace view vw_deputados_mais_ativos as
select
  d.id_deputado,
  d.nome,
  d.sigla_partido,
  count(*) as proposicoes_proponente
from proposicao_autores pa
join deputados d on d.id_deputado = pa.id_deputado
where pa.proponente
group by d.id_deputado, d.nome, d.sigla_partido
order by proposicoes_proponente desc;

-- 5. Cota parlamentar por partido, UF e tipo de despesa.
create or replace view vw_cota_parlamentar as
select
  d.sigla_partido,
  d.sigla_uf,
  de.tipo_despesa,
  sum(de.valor_liquido) as total_valor_liquido
from despesas de
join deputados d on d.id_deputado = de.id_deputado
group by d.sigla_partido, d.sigla_uf, de.tipo_despesa
order by total_valor_liquido desc;
