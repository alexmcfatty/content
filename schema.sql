-- Run this once in Supabase: SQL Editor -> New query -> paste -> Run.

create table if not exists public.ideas (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  text        text not null,
  pillar      text,
  tone        text check (tone in ('Light','Serious')),
  series      text,
  status      text not null default 'Idea' check (status in ('Idea','Scripted','Filmed','Posted')),
  script      text,
  broll       text,          -- b-roll structure: which shot over which line
  week_of     date,          -- Monday of the week it was picked for
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);

alter table public.ideas enable row level security;

-- Only the signed-in owner can see or change their ideas.
drop policy if exists "own ideas" on public.ideas;
create policy "own ideas" on public.ideas
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

create or replace function public.touch_updated_at() returns trigger
language plpgsql as $$ begin new.updated_at = now(); return new; end $$;

drop trigger if exists ideas_touch on public.ideas;
create trigger ideas_touch before update on public.ideas
  for each row execute function public.touch_updated_at();


create table if not exists public.series (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name        text not null,
  notes       text,
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  unique (user_id, name)
);

alter table public.series enable row level security;

create policy "own series" on public.series
  for all using (user_id = auth.uid()) with check (user_id = auth.uid());

create trigger series_touch before update on public.series
  for each row execute function public.touch_updated_at();


-- Added 2026-12: b-roll structure per idea. If your ideas table already exists, run just this line:
alter table public.ideas add column if not exists broll text;
