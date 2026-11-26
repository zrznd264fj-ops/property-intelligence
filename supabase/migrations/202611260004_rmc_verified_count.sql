begin;
create view intelligence.rmc_verified_building_count as
select count(distinct (po.property_id,po.organisation_id)) as match_count
          from (select distinct on (association_id,raw_record_id) association_id,raw_record_id,decision from intelligence.evidence order by association_id,raw_record_id,id desc) ev join intelligence.property_organisation po on po.id=ev.association_id
          join intelligence.organisation_identifier oi on oi.organisation_id=po.organisation_id
          where ev.decision='verified' and oi.scheme='companies_house'
          and exists(select 1 from intelligence.raw_record r join intelligence.source s on s.id=r.source_id
                     where r.id=ev.raw_record_id and s.workflow='rmc_rtm');
revoke all on intelligence.rmc_verified_building_count from public,anon,authenticated;
grant select on intelligence.rmc_verified_building_count to service_role;
create or replace function public.charm_rmc_milestone(gateway text, actor_id text, action text, entry jsonb default null)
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
        'verified_building_matches',(select match_count from intelligence.rmc_verified_building_count),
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
