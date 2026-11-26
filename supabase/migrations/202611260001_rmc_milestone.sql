begin;
create table intelligence.rmc_batch_audit (
    batch integer primary key check (batch between 1 and 21),
    report_status text not null,
    artifact_ids jsonb not null,
    expected integer not null,
    archived integer not null,
    previously_live integer not null,
    recovered integer not null,
    unresolved jsonb not null,
    checked_at timestamptz not null default clock_timestamp()
);
create table intelligence.rmc_opportunity_review (
    actor text not null check (length(actor) between 1 and 200),
    request_id uuid not null,
    lead_key text not null references intelligence.commercial_lead,
    outcome text not null check(outcome in ('accepted','rejected','contacted','meeting booked','proposal requested')),
    rejection_reason text,
    updated_at timestamptz not null default clock_timestamp(),
    primary key(actor,request_id),
    check ((outcome='rejected' and length(trim(coalesce(rejection_reason,''))) between 1 and 1000)
        or (outcome<>'rejected' and rejection_reason is null))
);
create index rmc_opportunity_review_latest on intelligence.rmc_opportunity_review(actor,lead_key,updated_at desc);
alter table intelligence.rmc_batch_audit enable row level security;
alter table intelligence.rmc_opportunity_review enable row level security;
grant select on intelligence.rmc_batch_audit,intelligence.rmc_opportunity_review,
    intelligence.profile_seed_number,intelligence.current_evidence,intelligence.property_organisation,
    intelligence.organisation_identifier to service_role;
grant insert on intelligence.rmc_opportunity_review to service_role;

create function public.charm_rmc_milestone(gateway text, actor_id text, action text, entry jsonb default null)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
begin
    if length(coalesce(gateway,''))<>64 or length(coalesce(actor_id,'')) not between 1 and 200
       or not exists (select 1 from intelligence.dashboard_gateway
                      where token_hash=sha256(convert_to(gateway,'UTF8'))) then raise insufficient_privilege; end if;
    if action='review' then
        if not exists (select 1 from intelligence.commercial_lead where lead_key=entry->>'lead_key' and workflow='rmc_rtm') then
            raise invalid_parameter_value;
        end if;
        insert into intelligence.rmc_opportunity_review(actor,request_id,lead_key,outcome,rejection_reason)
        values(actor_id,(entry->>'request_id')::uuid,entry->>'lead_key',entry->>'outcome',
               nullif(trim(entry->>'rejection_reason'),''))
        on conflict (actor,request_id) do nothing;
        if not exists (select 1 from intelligence.rmc_opportunity_review
           where actor=actor_id and request_id=(entry->>'request_id')::uuid and lead_key=entry->>'lead_key'
             and outcome=entry->>'outcome' and rejection_reason is not distinct from nullif(trim(entry->>'rejection_reason'),'')) then
            raise check_violation;
        end if;
        return '{"saved":true}';
    end if;
    if action<>'read' then raise invalid_parameter_value; end if;
    return jsonb_build_object(
        'discovered',(select count(distinct split_part(r.external_id,':',2)) from intelligence.raw_record r
          join intelligence.source s on s.id=r.source_id where s.workflow='rmc_rtm' and r.external_id ~ '^companies:[0-9A-Z]{8}$'),
        'with_evidence',(select count(distinct split_part(r.external_id,':',2))
          from intelligence.raw_record r join intelligence.source s on s.id=r.source_id
          where s.workflow='rmc_rtm' and r.external_id ~ '^(officer-evidence-index|officers|property_evidence|batch1-property-review|company-property|historical-evidence):[0-9A-Z]{8}(:|$)'),
        'verified_building_matches',(select count(distinct (po.property_id,po.organisation_id))
          from intelligence.current_evidence ev join intelligence.property_organisation po on po.id=ev.association_id
          join intelligence.organisation_identifier oi on oi.organisation_id=po.organisation_id
          where ev.decision='verified' and oi.scheme='companies_house'
          and exists(select 1 from intelligence.raw_record r join intelligence.source s on s.id=r.source_id
                     where r.id=ev.raw_record_id and s.workflow='rmc_rtm')),
        'outreach_ready',(select count(*) from intelligence.commercial_lead where workflow='rmc_rtm' and status='actionable opportunity'),
        'last_write',(select max(r.retrieved_at) from intelligence.raw_record r join intelligence.source s on s.id=r.source_id where s.workflow='rmc_rtm'),
        'latest_profiles',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
           select external_id,source_url,area_code,retrieved_at from intelligence.raw_record
           where source_id='companies-house:rmc-rtm:profiles' order by id desc limit 12) q),
        'checkpoints',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
           select area_code, checkpoint, (select min(seed.company) from intelligence.profile_seed_number seed
              where seed.route=c.area_code and seed.company>coalesce(c.checkpoint->>'after','')) as next_company
           from intelligence.coverage_scope c where source_id='companies-house:rmc-rtm:profiles' order by area_code) q),
        'batch_audit',(select coalesce(jsonb_agg(to_jsonb(q) order by batch),'[]') from intelligence.rmc_batch_audit q),
        'acquisition_failures',(select coalesce(jsonb_agg(to_jsonb(q)),'[]') from (
           select x.id,x.started_at,x.ended_at,b.detail::jsonb as batch,
               coalesce(f.detail,'Run finished without a recorded outcome') as reason
           from intelligence.execution x
           join intelligence.execution_event b on b.execution_id=x.id and b.kind='companies_house_started'
           left join intelligence.execution_event f on f.execution_id=x.id and f.kind='companies_house_failed'
           where (x.outcome='failed' or (x.ended_at is null and x.started_at<clock_timestamp()-interval '20 minutes'))
           and not exists (select 1 from intelligence.execution y join intelligence.execution_event z
              on z.execution_id=y.id and z.kind='companies_house_started'
              where y.outcome='complete' and y.started_at>x.started_at
                and z.detail::jsonb->'area'=b.detail::jsonb->'area'
                and z.detail::jsonb->'companies'=b.detail::jsonb->'companies')
           order by x.started_at desc limit 20) q),
        'reviews',(select coalesce(jsonb_object_agg(lead_key,to_jsonb(q)),'{}') from (
           select distinct on (lead_key) lead_key,outcome,rejection_reason,updated_at
           from intelligence.rmc_opportunity_review where actor=actor_id
           order by lead_key,updated_at desc,request_id desc) q)
    );
end $$;
revoke all on function public.charm_rmc_milestone(text,text,text,jsonb) from public,anon,authenticated;
grant execute on function public.charm_rmc_milestone(text,text,text,jsonb) to service_role;
commit;
