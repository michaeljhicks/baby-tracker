-- Baby Tracker: breastfeeding session types.
-- Run once in the Supabase SQL editor for the Baby Tracker project, before the
-- app update that uses it goes live.
--
-- Breastfeeding is now logged as one of four session types (Brief, Light,
-- Substantial, Extended). They describe the nursing a caregiver saw, not a
-- volume of milk. This adds one column to hold the type.
--
-- Nothing existing is changed or removed. Breast milk entries saved earlier keep
-- their size (Small, Medium or Large) in meal_size and have no session type.
-- Bottles and solid food are not affected. Safe to run twice.
-- To undo: alter table public.events drop column nursing_session;

alter table public.events
  add column if not exists nursing_session text;

alter table public.events
  drop constraint if exists events_nursing_session_check;
alter table public.events
  add constraint events_nursing_session_check
  check (nursing_session is null
         or nursing_session in ('Brief', 'Light', 'Substantial', 'Extended'));

comment on column public.events.nursing_session is
  'Breastfeeding session type: Brief, Light, Substantial or Extended. Observed nursing activity, not a volume. Null for other entries and for breast milk entries logged by size before this column existed.';

-- Let the API see the new column straight away.
notify pgrst, 'reload schema';
