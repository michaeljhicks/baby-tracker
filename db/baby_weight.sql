-- Baby Tracker: the latest weigh-in, kept on each baby.
-- Run once in the Supabase SQL editor for the Baby Tracker project.
-- It only adds three empty columns; nothing existing is changed, and it is safe to run twice.
-- To undo: alter table public.babies drop column weight_lb, drop column weight_oz, drop column weighed_on;

alter table public.babies
  add column if not exists weight_lb smallint check (weight_lb between 0 and 99),
  add column if not exists weight_oz numeric(3,1) check (weight_oz >= 0 and weight_oz < 16),
  add column if not exists weighed_on date;

-- Tell the API about the new columns right away.
notify pgrst, 'reload schema';
