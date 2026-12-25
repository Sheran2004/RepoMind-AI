-- Opt-in public-source snapshot storage. Keep the old phase13 quota migration untouched.
-- Apply in Supabase SQL Editor as project owner. No user can directly call the service-only RPC.
begin;
create schema if not exists repomind_private;
create table if not exists repomind_private.saved_public_snapshots (
  id uuid primary key default gen_random_uuid(),
  uid uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 180),
  archive bytea not null check (octet_length(archive) between 1 and 3145728),
  saved_at timestamptz not null default now()
);
create index if not exists saved_public_snapshots_uid on repomind_private.saved_public_snapshots(uid);
alter table repomind_private.saved_public_snapshots enable row level security;
revoke all on repomind_private.saved_public_snapshots from public, anon, authenticated, service_role;

create or replace function public.repomind_accounts_v1(
 p_uid uuid, p_action text, p_id uuid default null, p_name text default null, p_archive text default null
) returns jsonb language plpgsql security definer set search_path = '' as $$
declare r repomind_private.saved_public_snapshots%rowtype; raw bytea; new_id uuid;
begin
 if p_uid is null or not exists(select 1 from auth.users where id = p_uid and email_confirmed_at is not null and not coalesce(is_anonymous,false)) then
  return jsonb_build_object('ok',false,'reason','not_found');
 end if;
 if p_action = 'list' then
  return jsonb_build_object('ok',true,'copies',coalesce((select jsonb_agg(jsonb_build_object('id',s.id,'name',s.name,'bytes',octet_length(s.archive),'saved_at',s.saved_at) order by s.saved_at desc) from repomind_private.saved_public_snapshots s where s.uid=p_uid),'[]'::jsonb));
 elsif p_action = 'save' then
  if p_name is null or char_length(p_name) not between 1 and 180 or p_archive is null or char_length(p_archive) > 4194304 then
   return jsonb_build_object('ok',false,'reason','invalid');
  end if;
  raw := decode(p_archive,'base64');
  if octet_length(raw) not between 1 and 3145728 then return jsonb_build_object('ok',false,'reason','invalid'); end if;
  -- Serialize saves across accounts. Strict shared caps protect Free plan; no paid fallback.
  perform pg_catalog.pg_advisory_xact_lock(741565,15);
  if (select count(*) from repomind_private.saved_public_snapshots where uid=p_uid)>=2
     or (select count(*) from repomind_private.saved_public_snapshots)>=32
     or (select coalesce(sum(octet_length(archive)),0) from repomind_private.saved_public_snapshots)+octet_length(raw)>50331648 then
    return jsonb_build_object('ok',false,'reason','limit');
  end if;
  insert into repomind_private.saved_public_snapshots(uid,name,archive) values(p_uid,p_name,raw) returning id into new_id;
  return jsonb_build_object('ok',true,'id',new_id);
 elsif p_action = 'get' then
  select * into r from repomind_private.saved_public_snapshots where uid=p_uid and id=p_id;
  if not found then return jsonb_build_object('ok',false,'reason','not_found'); end if;
  return jsonb_build_object('ok',true,'name',r.name,'archive',replace(encode(r.archive,'base64'),E'\n',''));
 elsif p_action = 'delete' then
  delete from repomind_private.saved_public_snapshots where uid=p_uid and id=p_id;
  if not found then return jsonb_build_object('ok',false,'reason','not_found'); end if;
  return jsonb_build_object('ok',true);
 end if;
 return jsonb_build_object('ok',false,'reason','invalid');
end;
$$;
revoke all on function public.repomind_accounts_v1(uuid,text,uuid,text,text) from public,anon,authenticated;
grant execute on function public.repomind_accounts_v1(uuid,text,uuid,text,text) to service_role;
commit;
