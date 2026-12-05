-- 在 Supabase SQL Editor 中完整执行
create extension if not exists pgcrypto;

create table if not exists public.experiment_sessions (
  id uuid primary key default gen_random_uuid(),
  session_token uuid not null unique,
  condition text not null check (condition in ('creation-2','creation-9','creation-20','advice-2','advice-9','advice-20')),
  task_type text not null check (task_type in ('creation','advice')),
  delay_seconds integer not null check (delay_seconds in (2,9,20)),
  experiment_version text not null,
  consented_at timestamptz not null,
  status text not null default 'started' check (status in ('started','completed')),
  survey jsonb not null default '{}'::jsonb,
  task_records jsonb not null default '[]'::jsonb,
  event_log jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  completed_at timestamptz
);

create table if not exists public.experiment_chat_turns (
  id bigint generated always as identity primary key,
  session_id uuid not null references public.experiment_sessions(id) on delete cascade,
  task_index smallint not null check (task_index between 1 and 3),
  user_prompt text not null,
  assistant_response text not null,
  first_token_server_ms integer,
  total_server_ms integer,
  created_at timestamptz not null default now()
);

alter table public.experiment_sessions enable row level security;
alter table public.experiment_chat_turns enable row level security;

-- 不向匿名网页开放表的读取、写入、修改或删除权限。
-- 所有数据库操作均由 Edge Function 使用仅存于服务器端的 service role key 执行。
revoke all on public.experiment_sessions from anon, authenticated;
revoke all on public.experiment_chat_turns from anon, authenticated;
