-- Plyo: waitlist, approval-gated move library and private video storage.
--
-- Run this once in the Supabase dashboard (SQL Editor) or with `supabase db push`.
--
-- Security model
--   * Visitors can only ADD an email to the waitlist (via join_waitlist). They cannot read the list.
--   * Only people you approve (scripts/approve.mjs) get an account and can sign in.
--   * Moves and videos are readable only by signed-in users whose email is approved AND confirmed.
--   * Videos live in a PRIVATE bucket and are served through short-lived signed URLs.

-------------------------------------------------------------------------------
-- Waitlist
-------------------------------------------------------------------------------
create table if not exists public.waitlist (
  id          bigint generated always as identity primary key,
  email       text not null unique
              check (email = lower(email)
                     and length(email) <= 254
                     and email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  status      text not null default 'pending'
              check (status in ('pending', 'approved', 'revoked')),
  created_at  timestamptz not null default now(),
  approved_at timestamptz
);

create index if not exists waitlist_pending_idx
  on public.waitlist (created_at) where status = 'pending';

-- RLS on, and no policies: anon/authenticated users cannot select, insert,
-- update or delete rows directly. All access goes through the functions below.
alter table public.waitlist enable row level security;
revoke all on public.waitlist from anon, authenticated;

-- Public entry point for the landing-page form. Always returns nothing, so it
-- never reveals whether an email is already on the list.
create or replace function public.join_waitlist(p_email text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_email text := lower(trim(p_email));
begin
  if v_email is null
     or length(v_email) > 254
     or v_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' then
    raise exception 'invalid email' using errcode = '22023';
  end if;

  insert into public.waitlist (email)
  values (v_email)
  on conflict (email) do nothing;
end;
$$;

revoke execute on function public.join_waitlist(text) from public, anon, authenticated;
grant  execute on function public.join_waitlist(text) to anon, authenticated;

-- True only for a signed-in user whose email is confirmed and approved.
-- Checks auth.users rather than trusting the JWT's email claim.
create or replace function public.is_approved()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from auth.users u
    join public.waitlist w on w.email = lower(u.email)
    where u.id = auth.uid()
      and u.email_confirmed_at is not null
      and w.status = 'approved'
  );
$$;

revoke execute on function public.is_approved() from public, anon, authenticated;
grant  execute on function public.is_approved() to anon, authenticated;

-------------------------------------------------------------------------------
-- Move library (metadata only; the videos themselves are in Storage)
-------------------------------------------------------------------------------
create table if not exists public.moves (
  slug       text primary key,
  title      text not null,
  level      text not null check (level in ('foundation', 'reactive', 'power', 'elite')),
  summary    text not null default '',
  body_part  text not null default '',
  minutes    int  not null default 3,
  video_path text not null,          -- object path inside the "videos" bucket
  sort       int  not null default 0
);

alter table public.moves enable row level security;
revoke all on public.moves from anon, authenticated;
grant select on public.moves to authenticated;

drop policy if exists "Approved members can read moves" on public.moves;
create policy "Approved members can read moves"
  on public.moves for select
  to authenticated
  using ((select public.is_approved()));

insert into public.moves (slug, title, level, summary, body_part, minutes, video_path, sort) values
  ('snap-down',         'Snap-down',         'foundation', 'Learn to absorb force fast',     'Lower body',      2, 'foundation/snap-down.mp4',         10),
  ('pogo-hops',         'Pogo Hops',         'foundation', 'Ankle stiffness & rhythm',       'Ankles',          3, 'foundation/pogo-hops.mp4',         20),
  ('squat-jump',        'Squat Jump',        'foundation', 'Pure concentric power',          'Full body',       3, 'foundation/squat-jump.mp4',        30),
  ('lateral-bounds',    'Lateral Bounds',    'reactive',   'Frontal-plane control',          'Hips',            4, 'reactive/lateral-bounds.mp4',      40),
  ('hurdle-hops',       'Hurdle Hops',       'reactive',   'Short ground contacts',          'Lower body',      4, 'reactive/hurdle-hops.mp4',         50),
  ('box-jump',          'Box Jump',          'power',      'Hip extension, safe landings',   'Full body',       5, 'power/box-jump.mp4',               60),
  ('broad-jump',        'Broad Jump',        'power',      'Horizontal force production',    'Posterior chain', 4, 'power/broad-jump.mp4',             70),
  ('depth-jump',        'Depth Jump',        'elite',      'Maximal reactive strength',      'Full body',       6, 'elite/depth-jump.mp4',             80),
  ('single-leg-bounds', 'Single-Leg Bounds', 'elite',      'Unilateral power & stiffness',   'Lower body',      5, 'elite/single-leg-bounds.mp4',      90)
on conflict (slug) do nothing;

-------------------------------------------------------------------------------
-- Private video bucket
-------------------------------------------------------------------------------
insert into storage.buckets (id, name, public)
values ('videos', 'videos', false)
on conflict (id) do update set public = false;

-- Approved members may read (i.e. create signed URLs for) objects in "videos".
-- No insert/update/delete policies: only you (dashboard / service role) can upload.
drop policy if exists "Approved members can read videos" on storage.objects;
create policy "Approved members can read videos"
  on storage.objects for select
  to authenticated
  using (bucket_id = 'videos' and (select public.is_approved()));
