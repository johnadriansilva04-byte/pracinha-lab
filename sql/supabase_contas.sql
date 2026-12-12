-- Contas e sessões do Pracinha Lab.
-- Cole este bloco no SQL Editor do Supabase e rode uma vez.
-- Sem estas duas tabelas, o app cai para SQLite local (que não persiste
-- em hospedagem serverless).

create table if not exists public.contas (
  id        text primary key,
  email     text unique not null,
  nome      text,
  sal       text not null,
  senha     text not null,
  criado_em text not null,
  orcid     text
);

create unique index if not exists contas_orcid_idx
  on public.contas (orcid) where orcid is not null;

create table if not exists public.sessoes (
  token     text primary key,
  conta_id  text references public.contas (id) on delete cascade,
  anon_id   text,
  criado_em text not null,
  visto_em  text not null
);

create index if not exists sessoes_conta_idx on public.sessoes (conta_id);
create index if not exists sessoes_anon_idx on public.sessoes (anon_id);
create index if not exists sessoes_visto_idx on public.sessoes (visto_em);

-- O app fala com estas tabelas pela chave de serviço (service_role),
-- que ignora RLS. Mantenha RLS ligada para o público não ler nada.
alter table public.contas enable row level security;
alter table public.sessoes enable row level security;
