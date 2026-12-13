-- Run this in Supabase SQL Editor after the updated app is ready.
-- Every user can access only rows and files whose owner is their auth UID.

alter table public.resume_records enable row level security;
alter table public.match_results enable row level security;

drop policy if exists "Users read own resumes" on public.resume_records;
create policy "Users read own resumes"
on public.resume_records for select
to authenticated
using (user_id = auth.uid());

drop policy if exists "Users insert own resumes" on public.resume_records;
create policy "Users insert own resumes"
on public.resume_records for insert
to authenticated
with check (user_id = auth.uid());

drop policy if exists "Users delete own resumes" on public.resume_records;
create policy "Users delete own resumes"
on public.resume_records for delete
to authenticated
using (user_id = auth.uid());

drop policy if exists "Users read own match history" on public.match_results;
create policy "Users read own match history"
on public.match_results for select
to authenticated
using (user_id = auth.uid());

drop policy if exists "Users insert own match history" on public.match_results;
create policy "Users insert own match history"
on public.match_results for insert
to authenticated
with check (user_id = auth.uid());

-- The resumes bucket must remain PRIVATE.
drop policy if exists "Users read own resume files" on storage.objects;
create policy "Users read own resume files"
on storage.objects for select
to authenticated
using (
  bucket_id = 'resumes'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users upload own resume files" on storage.objects;
create policy "Users upload own resume files"
on storage.objects for insert
to authenticated
with check (
  bucket_id = 'resumes'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users delete own resume files" on storage.objects;
create policy "Users delete own resume files"
on storage.objects for delete
to authenticated
using (
  bucket_id = 'resumes'
  and (storage.foldername(name))[1] = auth.uid()::text
);
