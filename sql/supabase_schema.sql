-- Estante de documentos — Pracinha Lab
-- Rode este script no SQL Editor do Supabase (uma vez).
-- O servidor usa a chave service_role; se preferir a chave anon,
-- habilite RLS e crie políticas de acesso por caso.

create table if not exists public.documentos (
  id            text primary key,
  caso          text not null,
  nome_arquivo  text,
  titulo        text,
  tipo          text,
  papel         text,
  autor         text,
  data_documento text,
  data_fato     text,
  texto         text,
  trecho        text,
  triagem       jsonb,
  temas         jsonb,
  acervo        text not null default 'pessoal',
  origem_id     text,
  status        text not null default 'na_estante',
  achados       integer not null default 0,
  criado_em     timestamptz not null default now(),
  analisado_em  timestamptz
);

-- texto completo só é lido no detalhe; a lista usa o trecho
alter table public.documentos add column if not exists trecho text;
update public.documentos set trecho = left(texto, 400) where trecho is null;

create index if not exists documentos_caso_idx on public.documentos (caso);
create index if not exists documentos_status_idx on public.documentos (status);
create index if not exists documentos_acervo_idx on public.documentos (acervo);

-- Consultas úteis
-- select id, titulo, tipo, status, achados from public.documentos
--   where caso = 'pracinhas' order by criado_em;
-- select tipo, count(*) from public.documentos group by tipo order by 2 desc;
