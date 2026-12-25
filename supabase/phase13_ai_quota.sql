-- Run once in a dedicated FREE Supabase project, using the SQL editor.
-- No source, prompts, answers or credentials are stored. UID and counts only.
begin;
create schema if not exists repomind_private;
revoke all on schema repomind_private from public, anon, authenticated;
create table if not exists repomind_private.ai_day (
    day date not null,
    uid uuid not null,
    calls integer not null check (calls >= 0),
    last_call timestamptz not null,
    primary key(day, uid)
);
alter table repomind_private.ai_day enable row level security;
revoke all on repomind_private.ai_day from public, anon, authenticated;
create or replace function public.repomind_reserve_ai_v1(
    p_uid uuid, p_global_day integer, p_user_day integer
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    t timestamptz;
    d date;
    total integer;
    mine integer;
    recent timestamptz;
begin
    if p_uid is null or p_global_day is null or p_user_day is null
       or p_global_day not between 1 and 10 or p_user_day not between 1 and p_global_day then
        raise exception 'Invalid quota parameters';
    end if;
    -- Serialize all reservations, including requests crossing midnight.
    perform pg_catalog.pg_advisory_xact_lock(130001);
    t := pg_catalog.clock_timestamp();
    d := (t at time zone 'America/Los_Angeles')::date;
    select max(last_call) into recent from repomind_private.ai_day;
    if recent is not null and recent > t - interval '60 seconds' then
        return jsonb_build_object('allowed', false, 'reason', 'minute');
    end if;
    select coalesce(sum(calls),0) into total from repomind_private.ai_day where day=d;
    select coalesce(sum(calls),0) into mine from repomind_private.ai_day where day=d and uid=p_uid;
    if total >= p_global_day or mine >= p_user_day then
        return jsonb_build_object('allowed', false, 'reason', 'daily');
    end if;
    insert into repomind_private.ai_day(day, uid, calls, last_call) values(d,p_uid,1,t)
        on conflict(day, uid) do update set calls=repomind_private.ai_day.calls+1, last_call=t;
    delete from repomind_private.ai_day where day < d-1;
    return jsonb_build_object('allowed',true,'global_remaining',p_global_day-total-1,'user_remaining',p_user_day-mine-1);
end;
$$;
revoke all on function public.repomind_reserve_ai_v1(uuid,integer,integer) from public, anon, authenticated;
grant execute on function public.repomind_reserve_ai_v1(uuid,integer,integer) to service_role;
commit;
