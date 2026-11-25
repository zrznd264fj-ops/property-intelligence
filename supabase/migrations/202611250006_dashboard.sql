begin;
create table intelligence.dashboard_gateway (
    singleton boolean primary key default true check (singleton),
    token_hash bytea not null check (octet_length(token_hash)=32)
);
create table intelligence.pipeline_update (
    actor text not null check (length(actor) between 1 and 200),
    request_id uuid not null,
    slug text not null references intelligence.planning_scheme(slug),
    stage text not null check (stage in ('To qualify','Contacted','Meeting','Proposal','Won','Closed')),
    fee numeric(12,2) check (fee >= 0),
    note text not null check (length(trim(note)) between 1 and 1000),
    created_at timestamptz not null default clock_timestamp(),
    primary key (actor, request_id)
);
create index pipeline_update_recent on intelligence.pipeline_update (actor, created_at desc);
alter table intelligence.dashboard_gateway enable row level security;
alter table intelligence.pipeline_update enable row level security;
grant usage on schema intelligence to service_role;
grant select on intelligence.dashboard_gateway, intelligence.pipeline_update,
    intelligence.planning_scheme_register, intelligence.coverage, intelligence.run_report,
    intelligence.failure_report, intelligence.source to service_role;
grant select (id, source_id, area_code, external_id, source_url, retrieved_at) on intelligence.raw_record to service_role;
grant insert on intelligence.pipeline_update to service_role;

create function public.charm_dashboard(gateway text, actor_id text, action text, entry jsonb default null)
returns jsonb language plpgsql security invoker set search_path = pg_catalog
as $$
begin
    if length(coalesce(gateway,'')) <> 64 or length(coalesce(actor_id,'')) not between 1 and 200
       or not exists (select 1 from intelligence.dashboard_gateway
                      where token_hash=sha256(convert_to(gateway,'UTF8'))) then
        raise insufficient_privilege;
    end if;
    if action = 'save' then
        insert into intelligence.pipeline_update (actor, request_id, slug, stage, fee, note)
        values (actor_id,(entry->>'requestId')::uuid,entry->>'slug',entry->>'stage',
                nullif(entry->>'fee','')::numeric,entry->>'note')
        on conflict (actor,request_id) do nothing;
        if not exists (
            select 1 from intelligence.pipeline_update p
            where p.actor=actor_id and p.request_id=(entry->>'requestId')::uuid
              and p.slug=entry->>'slug' and p.stage=entry->>'stage'
              and p.fee is not distinct from nullif(entry->>'fee','')::numeric
              and p.note=entry->>'note'
        ) then
            raise check_violation using message = 'Request ID already used with different values';
        end if;
        return '{"saved":true}'::jsonb;
    elsif action = 'read' then
        return jsonb_build_object(
            'generated_at',clock_timestamp(),
            'planning',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
                select * from intelligence.planning_scheme_register order by name limit 1000) q),
            'coverage',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
                select * from intelligence.coverage order by workflow,source_id,area_code limit 1000) q),
            'runs',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
                select * from intelligence.run_report order by started_at desc limit 20) q),
            'failures',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
                select * from intelligence.failure_report order by id desc limit 50) q),
            'recent',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
                select r.external_id,r.source_url,r.retrieved_at,r.area_code,s.workflow
                from intelligence.raw_record r join intelligence.source s on s.id=r.source_id
                order by r.id desc limit 25) q),
            'pipeline',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
                select slug,stage,fee,note,created_at as date from intelligence.pipeline_update
                where actor=actor_id order by created_at desc,request_id limit 100) q)
        );
    end if;
    raise invalid_parameter_value;
end
$$;
revoke all on function public.charm_dashboard(text,text,text,jsonb) from public, anon, authenticated;
grant execute on function public.charm_dashboard(text,text,text,jsonb) to service_role;
commit;
