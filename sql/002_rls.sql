-- RLS: leitura publica nas tabelas da prata (serve o link de leitura do README, Bloco 4),
-- escrita continua restrita ao pipeline (role postgres/service_role, que tem BYPASSRLS
-- por padrao no Supabase, entao nao precisa de policy de insert/update/delete aqui).
-- Achado do linter de seguranca do Supabase (projeto pausado e reativado em 11/12/2026).

alter table public.partidos enable row level security;
alter table public.deputados enable row level security;
alter table public.proposicoes enable row level security;
alter table public.proposicao_autores enable row level security;
alter table public.votacoes enable row level security;
alter table public.votos enable row level security;
alter table public.despesas enable row level security;
alter table public.pipeline_execucoes enable row level security;
alter table public.ia_execucoes enable row level security;

create policy "leitura_publica" on public.partidos for select to anon, authenticated using (true);
create policy "leitura_publica" on public.deputados for select to anon, authenticated using (true);
create policy "leitura_publica" on public.proposicoes for select to anon, authenticated using (true);
create policy "leitura_publica" on public.proposicao_autores for select to anon, authenticated using (true);
create policy "leitura_publica" on public.votacoes for select to anon, authenticated using (true);
create policy "leitura_publica" on public.votos for select to anon, authenticated using (true);
create policy "leitura_publica" on public.despesas for select to anon, authenticated using (true);
create policy "leitura_publica" on public.pipeline_execucoes for select to anon, authenticated using (true);
create policy "leitura_publica" on public.ia_execucoes for select to anon, authenticated using (true);

-- Sem isso, as views rodam com o privilegio de quem criou a view (o padrao historico do
-- Postgres), ignorando a RLS de quem esta consultando — e o linter marca como SECURITY DEFINER.
alter view public.vw_proposicoes_por_tema_semana set (security_invoker = true);
alter view public.vw_presenca_por_partido set (security_invoker = true);
alter view public.vw_orientacao_por_partido set (security_invoker = true);
alter view public.vw_deputados_mais_ativos set (security_invoker = true);
alter view public.vw_cota_parlamentar set (security_invoker = true);
