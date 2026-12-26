-- Baby Tracker: weight history. One row per weigh-in, so a new weight never
-- overwrites an old one.
-- Run once in the Supabase SQL editor for the Baby Tracker project.
-- It adds one new table and copies each baby's current saved weight into it as the
-- first entry. Nothing existing is changed or removed, and it is safe to run twice.
-- To undo: drop table public.weights;

create table if not exists public.weights (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  baby_id text not null,
  weighed_on date not null,
  -- The whole weight in ounces (8 lb 8 oz is 136). The app shows pounds and ounces.
  weight_oz numeric(6,1) not null check (weight_oz > 0 and weight_oz < 1600),
  recorded_by text not null check (char_length(recorded_by) between 1 and 40),
  recorded_by_user_id uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now(),
  constraint weights_baby_fk foreign key (family_id, baby_id)
    references public.babies (family_id, id) on delete cascade
);

create index if not exists weights_family_baby_day_idx
  on public.weights (family_id, baby_id, weighed_on desc);

-- Same access rules as the events table: family members only.
alter table public.weights enable row level security;

drop policy if exists weights_select_for_members on public.weights;
create policy weights_select_for_members on public.weights
  for select to authenticated using (is_family_member(family_id));

drop policy if exists weights_insert_for_members on public.weights;
create policy weights_insert_for_members on public.weights
  for insert to authenticated
  with check (is_family_member(family_id) and recorded_by_user_id = auth.uid());

drop policy if exists weights_update_for_members on public.weights;
create policy weights_update_for_members on public.weights
  for update to authenticated
  using (is_family_member(family_id)) with check (is_family_member(family_id));

drop policy if exists weights_delete_for_members on public.weights;
create policy weights_delete_for_members on public.weights
  for delete to authenticated using (is_family_member(family_id));

revoke all on public.weights from anon;
grant select, insert, update, delete on public.weights to authenticated;

-- Let the other phone see a new weigh-in right away.
do $$
begin
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'weights'
  ) then
    alter publication supabase_realtime add table public.weights;
  end if;
end $$;

-- Copy each baby's current saved weight in as the first entry (only if that baby
-- has no entries yet, so running this twice adds nothing).
insert into public.weights (family_id, baby_id, weighed_on, weight_oz, recorded_by)
select b.family_id, b.id, b.weighed_on,
       coalesce(b.weight_lb, 0) * 16 + coalesce(b.weight_oz, 0),
       'Baby Tracker'
from public.babies b
where b.weighed_on is not null
  and coalesce(b.weight_lb, 0) * 16 + coalesce(b.weight_oz, 0) > 0
  and not exists (
    select 1 from public.weights w where w.family_id = b.family_id and w.baby_id = b.id
  );

-- Tell the API about the new table right away.
notify pgrst, 'reload schema';
