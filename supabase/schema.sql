-- =====================================================================
--  DELAV STATS · Esquema de base de datos (Supabase / PostgreSQL)
--  Pégalo entero en Supabase → SQL Editor → New query → Run.
--  Se puede ejecutar más de una vez sin romper nada.
-- =====================================================================

-- ---------- Cuentas de redes ----------
create table if not exists accounts (
  id           bigint generated always as identity primary key,
  platform     text not null check (platform in ('instagram','tiktok','youtube')),
  handle       text not null,                 -- @ sin la arroba, o nombre del canal
  external_id  text,                          -- id interno de la plataforma
  display_name text,
  avatar_url   text,
  active       boolean not null default true,
  created_at   timestamptz default now(),
  unique (platform, handle)
);

-- ---------- Métricas diarias (formato largo: una fila por cuenta·día·métrica) ----------
-- Métricas "foto" (valor acumulado ese día): followers, following, posts_total,
--   views_total, likes_total, comments_total, shares_total …
-- Métricas "flujo" (lo ocurrido ese día): views, reach, interactions, likes,
--   comments, shares, saves, profile_views, watch_minutes, followers_gained …
create table if not exists metrics (
  account_id bigint not null references accounts(id) on delete cascade,
  date       date   not null,
  metric     text   not null,
  value      numeric not null,
  source     text   not null default 'api' check (source in ('api','csv')),
  updated_at timestamptz default now(),
  primary key (account_id, date, metric)
);
create index if not exists metrics_date_idx on metrics (date);

-- ---------- Publicaciones ----------
create table if not exists posts (
  id            bigint generated always as identity primary key,
  account_id    bigint not null references accounts(id) on delete cascade,
  external_id   text not null,
  published_at  timestamptz,
  type          text,          -- REELS, FEED, CAROUSEL, VIDEO, SHORT …
  title         text,
  url           text,
  thumbnail_url text,
  unique (account_id, external_id)
);

create table if not exists post_metrics (
  post_id  bigint not null references posts(id) on delete cascade,
  date     date   not null,
  views    numeric,
  reach    numeric,
  likes    numeric,
  comments numeric,
  shares   numeric,
  saves    numeric,
  primary key (post_id, date)
);

-- ---------- Credenciales de las APIs (solo las lee el recolector) ----------
create table if not exists credentials (
  account_id         bigint primary key references accounts(id) on delete cascade,
  access_token       text,
  refresh_token      text,
  expires_at         timestamptz,
  refresh_expires_at timestamptz,
  last_run_at        timestamptz,
  last_ok_at         timestamptz,
  last_error         text,
  updated_at         timestamptz default now()
);

-- ---------- Registro de ejecuciones del recolector ----------
create table if not exists collector_runs (
  id          bigint generated always as identity primary key,
  started_at  timestamptz default now(),
  finished_at timestamptz,
  ok          boolean,
  summary     text
);

-- =====================================================================
--  Seguridad (RLS)
--  · El panel es una web pública de SOLO LECTURA: cualquiera con el enlace
--    ve las estadísticas, pero nadie puede escribir ni ver los tokens.
--  · Solo el recolector (service_role key, secreta) escribe datos.
-- =====================================================================
alter table accounts       enable row level security;
alter table metrics        enable row level security;
alter table posts          enable row level security;
alter table post_metrics   enable row level security;
alter table credentials    enable row level security;
alter table collector_runs enable row level security;

do $$
declare t text;
begin
  foreach t in array array['accounts','metrics','posts','post_metrics','collector_runs'] loop
    execute format('drop policy if exists "public_read" on %I', t);
    execute format('create policy "public_read" on %I for select using (true)', t);
  end loop;
end $$;
-- credentials: sin ninguna política → invisible para el panel.

-- Estado de conexión de cada cuenta, sin exponer los tokens.
create or replace function connection_status()
returns table (account_id bigint, expires_at timestamptz, refresh_expires_at timestamptz,
               last_run_at timestamptz, last_ok_at timestamptz, last_error text)
language sql stable security definer set search_path = public as $$
  select c.account_id, c.expires_at, c.refresh_expires_at, c.last_run_at, c.last_ok_at, c.last_error
  from credentials c;
$$;

grant execute on function connection_status() to anon, authenticated;

-- Permisos explícitos (por si el proyecto no da acceso automático a la API).
-- La web (anon) solo puede LEER estas tablas; las credenciales quedan fuera.
grant usage on schema public to anon, authenticated, service_role;
grant select on accounts, metrics, posts, post_metrics, collector_runs to anon, authenticated;
grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to service_role;
revoke all on credentials from anon, authenticated;
