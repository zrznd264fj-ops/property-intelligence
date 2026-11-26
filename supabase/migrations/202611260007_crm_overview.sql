begin;
alter table intelligence.crm_opportunity drop constraint crm_opportunity_stage_check;
alter table intelligence.crm_opportunity add constraint crm_opportunity_stage_check
  check (stage in ('To qualify','Accepted','Rejected','Contacted','Meeting booked','Proposal requested','Pending tender','Tendered for','Won','Lost','Closed'));

create view intelligence.crm_workstream_totals as select
(select jsonb_build_object('total',count(*),'verified',count(*) filter (where developer_verified))
        from intelligence.planning_scheme) as planning,
      (select jsonb_build_object(
          'total',count(distinct external_id) filter (where external_id like 'providers:%'),
          'verified',count(distinct external_id) filter (where external_id like 'providers:%'
              and convert_from(body,'UTF8')::jsonb#>>'{record,Register checked}' <> ''
              and convert_from(body,'UTF8')::jsonb#>>'{record,RSH registration}' <> ''),
          'schemes',count(distinct external_id) filter (where external_id like 'schemes:%'))
        from intelligence.raw_record where source_id='recovery:ha:master-register') as housing;
revoke all on intelligence.crm_workstream_totals from public,anon,authenticated;
grant select on intelligence.crm_workstream_totals to service_role;

create function public.charm_crm_overview(gateway text, actor_id text)
returns jsonb language plpgsql stable security invoker set search_path=pg_catalog as $$
begin
    if length(coalesce(gateway,''))<>64 or length(coalesce(actor_id,'')) not between 1 and 200
       or not exists (select 1 from intelligence.dashboard_gateway
         where token_hash=sha256(convert_to(gateway,'UTF8'))) then raise insufficient_privilege; end if;
    return jsonb_build_object(
      'crm',(select jsonb_build_object(
          'live',count(*) filter (where stage not in ('Lost','Won','Closed','Rejected')),
          'tendered',count(*) filter (where stage='Tendered for'),
          'pending',count(*) filter (where stage in ('Proposal requested','Pending tender')),
          'won',count(*) filter (where stage='Won'),
          'lost',count(*) filter (where stage='Lost'))
        from intelligence.crm_opportunity where actor=actor_id),
      'planning',r.planning,'housing',r.housing,
      'leads',(select coalesce(jsonb_object_agg(workflow,total),'{}') from (
        select workflow,count(*) as total from intelligence.commercial_lead
        where status='actionable opportunity' group by workflow) q)
    ) from intelligence.crm_workstream_totals r;
end $$;
revoke all on function public.charm_crm_overview(text,text) from public,anon,authenticated;
grant execute on function public.charm_crm_overview(text,text) to service_role;
commit;
