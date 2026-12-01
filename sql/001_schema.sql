-- Camada prata: modelo dimensional do Radar Legislativo.
-- Fatos guardam IDs e medidas; nomes e descricoes ficam nas dimensoes.

-- Dimensoes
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
  tipo_voto     text not null,                  -- Sim, Nao, Abstencao, Obstrucao, Artigo 17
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
