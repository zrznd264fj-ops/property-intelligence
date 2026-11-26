begin;
create view intelligence.dashboard_map_locations as
with housing as (
    select distinct on (external_id) external_id,raw.source_url,convert_from(body,'UTF8')::jsonb->'record' as record
    from intelligence.raw_record raw
    where source_id='recovery:ha:master-register' and external_id like 'schemes:%'
    order by external_id,retrieved_at desc,id desc
), planning as (
    select s.*, r.link, r.record
    from intelligence.planning_scheme s
    left join lateral (
        select source_url as link,convert_from(body,'UTF8')::jsonb as record from intelligence.raw_record
        where source_id=s.source_id and area_code=s.primary_authority and external_id=s.primary_reference
        order by retrieved_at desc,id desc limit 1
    ) r on true
)
select 'housing_association' as workflow, concat('housing:',h.record->>'name',':',h.record->>'postcode') as item_key,
    h.record->>'name' as title, coalesce(h.record->>'provider',h.record->>'group') as organisation,
    concat_ws(' · ',h.record->>'council',h.record->>'postcode') as location,
    h.record->>'phase' as scale, coalesce(h.record->>'source',h.source_url) as source_url,
    h.record->>'lat' as latitude,h.record->>'lon' as longitude,
    coalesce(nullif(h.record->>'note',''),'Source-reported location; precision unconfirmed') as precision
from housing h
union all
select 'planning','planning:'||p.slug,p.name,p.developer_name,
    concat_ws(' · ',p.primary_authority,p.record->>'postcode'),p.homes::text,
    coalesce(p.record->>'url',p.record->>'url_planning_app',p.link),
    coalesce(p.record->>'lat',p.record#>>'{centroid,lat}'),
    coalesce(p.record->>'lon',p.record#>>'{centroid,lon}'),
    coalesce(nullif(p.record->>'locationBasis',''),'Source-reported scheme location; precision unconfirmed')
from planning p
union all
select 'rmc_rtm',l.lead_key,l.scope,l.organisation,l.scope,l.scale,l.evidence_url,
    l.latitude::text,l.longitude::text,l.location_precision
from intelligence.commercial_lead l where l.workflow='rmc_rtm';
revoke all on intelligence.dashboard_map_locations from public,anon,authenticated;
grant select on intelligence.dashboard_map_locations to service_role;

create view intelligence.dashboard_rmc_company as
select distinct on (r.external_id) substring(r.external_id from 11) as company_number,
    coalesce(doc #>> '{payload,company_name}',doc->>'company_name') as company_name,
    coalesce(doc #>> '{payload,snapshot_status}',doc->>'company_status') as company_status,
    r.source_url
from intelligence.raw_record r join intelligence.source s on s.id=r.source_id
cross join lateral (select convert_from(r.body,'UTF8')::jsonb as doc) body
where s.workflow='rmc_rtm' and r.external_id ~ '^companies:[0-9A-Z]{8}$'
order by r.external_id,(r.source_id='companies-house:rmc-rtm:profiles') desc,r.id desc;
revoke all on intelligence.dashboard_rmc_company from public,anon,authenticated;
grant select on intelligence.dashboard_rmc_company to service_role;

create table intelligence.crm_opportunity (
    actor text not null check(length(actor) between 1 and 200),
    id uuid not null,
    source_key text check(length(source_key) <= 250),
    organisation text not null check(length(trim(organisation)) between 1 and 200),
    site text not null check(length(trim(site)) between 1 and 300),
    stage text not null check(stage in ('To qualify','Accepted','Rejected','Contacted','Meeting booked','Proposal requested','Won','Closed')),
    contact text check(length(contact) <= 500),
    follow_up date,
    updated_at timestamptz not null default clock_timestamp(),
    revision integer not null default 1 check(revision > 0),
    primary key(actor,id),
    unique(actor,source_key)
);
create table intelligence.crm_activity (
    actor text not null,
    request_id uuid not null,
    opportunity_id uuid not null,
    stage text not null,
    note text not null check(length(trim(note)) between 1 and 1200),
    occurred_at timestamptz not null default clock_timestamp(),
    primary key(actor,request_id),
    foreign key(actor,opportunity_id) references intelligence.crm_opportunity(actor,id)
);
create index crm_activity_recent on intelligence.crm_activity(actor,opportunity_id,occurred_at desc);
alter table intelligence.crm_opportunity enable row level security;
alter table intelligence.crm_activity enable row level security;
grant select,insert,update on intelligence.crm_opportunity to service_role;
grant select,insert on intelligence.crm_activity to service_role;

create function public.charm_app_data(gateway text, actor_id text, action text, entry jsonb default null)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare
    target uuid;
    request uuid;
    expected integer;
    changed integer;
    term text;
begin
    if length(coalesce(gateway,''))<>64 or length(coalesce(actor_id,'')) not between 1 and 200
       or not exists (select 1 from intelligence.dashboard_gateway
         where token_hash=sha256(convert_to(gateway,'UTF8'))) then raise insufficient_privilege; end if;
    if action='map' then
        return (select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
          select * from intelligence.dashboard_map_locations order by workflow,item_key) q);
    elsif action='companies' then
        term := lower(left(trim(coalesce(entry->>'query','')),100));
        return (select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
          select * from intelligence.dashboard_rmc_company c
          where term='' or strpos(lower(company_number),term)>0 or strpos(lower(company_name),term)>0
          order by company_number limit 100
          offset least(100000,greatest(0,coalesce((entry->>'offset')::integer,0)))) q);
    elsif action='crm' then
        return (select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
          select o.id,o.source_key,o.organisation,o.site,o.stage,o.contact,o.follow_up,o.updated_at,o.revision,
             (select coalesce(jsonb_agg(to_jsonb(a)),'[]') from (
                select stage,note,occurred_at from intelligence.crm_activity
                where actor=actor_id and opportunity_id=o.id order by occurred_at desc,request_id desc limit 20
             ) a) as activity
          from intelligence.crm_opportunity o where actor=actor_id
          order by o.follow_up nulls last,o.updated_at desc limit 500) q);
    elsif action='crm_save' then
        target := (entry->>'id')::uuid;
        request := (entry->>'request_id')::uuid;
        expected := (entry->>'revision')::integer;
        perform pg_advisory_xact_lock(hashtextextended(actor_id,0));
        if exists(select 1 from intelligence.crm_activity where actor=actor_id and request_id=request
            and opportunity_id=target) then return '{"saved":true}'; end if;
        if expected=0 then
            insert into intelligence.crm_opportunity(actor,id,source_key,organisation,site,stage,contact,follow_up)
            values(actor_id,target,nullif(entry->>'source_key',''),trim(entry->>'organisation'),
               trim(entry->>'site'),entry->>'stage',nullif(trim(entry->>'contact'),''),nullif(entry->>'follow_up','')::date);
        else
            update intelligence.crm_opportunity set organisation=trim(entry->>'organisation'),
               site=trim(entry->>'site'),stage=entry->>'stage',contact=nullif(trim(entry->>'contact'),''),
               follow_up=nullif(entry->>'follow_up','')::date,revision=revision+1,updated_at=clock_timestamp()
            where actor=actor_id and id=target and revision=expected;
            get diagnostics changed = row_count;
            if changed<>1 then raise serialization_failure; end if;
        end if;
        insert into intelligence.crm_activity(actor,request_id,opportunity_id,stage,note)
        values(actor_id,request,target,entry->>'stage',trim(entry->>'note'));
        return '{"saved":true}';
    end if;
    raise invalid_parameter_value;
end $$;
revoke all on function public.charm_app_data(text,text,text,jsonb) from public,anon,authenticated;
grant execute on function public.charm_app_data(text,text,text,jsonb) to service_role;
commit;
