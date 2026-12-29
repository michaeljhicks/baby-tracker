-- Baby Tracker: notes between caretakers, and who has read each one.
-- A note belongs to one baby. The red dot on a baby's name counts the notes
-- from other people that this person has not opened yet.
-- Run once in the Supabase SQL editor for the Baby Tracker project.
-- It adds two new tables. Nothing existing is changed or removed, and it is safe to run twice.
-- To undo: drop table public.note_reads; drop table public.notes;

create table if not exists public.notes (
  id uuid primary key default gen_random_uuid(),
  family_id uuid not null,
  baby_id text not null,
  body text not null check (char_length(btrim(body)) between 1 and 1000),
  created_by text not null check (char_length(created_by) between 1 and 40),
  created_by_user_id uuid references auth.users(id) on delete set null,
  -- The database stamps the date and time when the note is posted.
  created_at timestamptz not null default now(),
  constraint notes_baby_fk foreign key (family_id, baby_id)
    references public.babies (family_id, id) on delete cascade
);

create index if not exists notes_family_created_idx
  on public.notes (family_id, created_at desc);

-- One row per note per login that has opened it. The name is kept too, so a
-- person who uses two devices (two logins) only has to read a note once.
create table if not exists public.note_reads (
  note_id uuid not null references public.notes (id) on delete cascade,
  family_id uuid not null,
  reader_user_id uuid not null references auth.users(id) on delete cascade,
  reader_name text not null check (char_length(reader_name) between 1 and 40),
  read_at timestamptz not null default now(),
  primary key (note_id, reader_user_id)
);

create index if not exists note_reads_family_idx
  on public.note_reads (family_id, read_at desc);

-- Same access rules as the events and weights tables: family members only.
alter table public.notes enable row level security;
alter table public.note_reads enable row level security;

drop policy if exists notes_select_for_members on public.notes;
create policy notes_select_for_members on public.notes
  for select to authenticated using (is_family_member(family_id));

drop policy if exists notes_insert_for_members on public.notes;
create policy notes_insert_for_members on public.notes
  for insert to authenticated
  with check (is_family_member(family_id) and created_by_user_id = auth.uid());

drop policy if exists notes_delete_for_members on public.notes;
create policy notes_delete_for_members on public.notes
  for delete to authenticated using (is_family_member(family_id));

drop policy if exists note_reads_select_for_members on public.note_reads;
create policy note_reads_select_for_members on public.note_reads
  for select to authenticated using (is_family_member(family_id));

-- A login can only mark a note read for itself, and only a note in its own family.
drop policy if exists note_reads_insert_for_members on public.note_reads;
create policy note_reads_insert_for_members on public.note_reads
  for insert to authenticated
  with check (
    is_family_member(family_id)
    and reader_user_id = auth.uid()
    and exists (
      select 1 from public.notes n
      where n.id = note_reads.note_id and n.family_id = note_reads.family_id
    )
  );

-- Notes are posted and deleted, never edited. Read marks are only ever added.
revoke all on public.notes from anon;
revoke all on public.note_reads from anon;
revoke all on public.notes from authenticated;
revoke all on public.note_reads from authenticated;
grant select, insert, delete on public.notes to authenticated;
grant select, insert on public.note_reads to authenticated;

-- Let the other phones see a new note, and a cleared red dot, right away.
do $$
begin
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'notes'
  ) then
    alter publication supabase_realtime add table public.notes;
  end if;
  if not exists (
    select 1 from pg_publication_tables
    where pubname = 'supabase_realtime' and schemaname = 'public' and tablename = 'note_reads'
  ) then
    alter publication supabase_realtime add table public.note_reads;
  end if;
end $$;

-- Tell the API about the new tables right away.
notify pgrst, 'reload schema';
