begin;
create table intelligence.commercial_lead (
    lead_key text primary key,
    workflow intelligence.workflow not null,
    status text not null check (status in ('researched prospect','actionable opportunity')),
    organisation text not null,
    scope text not null,
    scale text not null,
    evidence_url text not null check (evidence_url like 'https://%'),
    supporting_url text check (supporting_url like 'https://%'),
    contact_url text check (contact_url like 'https://%'),
    contact_route text,
    reason text not null,
    next_action text not null,
    last_checked date not null,
    latitude numeric check (latitude between -90 and 90),
    longitude numeric check (longitude between -180 and 180),
    location_precision text,
    check ((latitude is null and longitude is null and location_precision is null)
        or (latitude is not null and longitude is not null and location_precision is not null)),
    evidence_score smallint not null check (evidence_score between 0 and 3),
    fit_score smallint not null check (fit_score between 0 and 3),
    scale_score smallint not null check (scale_score between 0 and 3),
    timing_score smallint not null check (timing_score between 0 and 3),
    check (status <> 'actionable opportunity'
           or (contact_url is not null and contact_route is not null and evidence_score >= 2))
);
alter table intelligence.commercial_lead enable row level security;
grant select on intelligence.commercial_lead to service_role;

create function public.charm_shortlist(gateway text)
returns jsonb language plpgsql stable security invoker set search_path=pg_catalog as $$
begin
    if length(coalesce(gateway,'')) <> 64 or not exists (
       select 1 from intelligence.dashboard_gateway where token_hash=sha256(convert_to(gateway,'UTF8'))) then
        raise insufficient_privilege;
    end if;
    return (select coalesce(jsonb_agg(to_jsonb(q) order by q.actionable desc,q.score desc,q.lead_key),'[]') from (
        select l.*, status='actionable opportunity' as actionable,
               (evidence_score*3 + fit_score*2 + scale_score + timing_score*2) as score
        from intelligence.commercial_lead l
        order by actionable desc,score desc,lead_key limit 100
    ) q);
end
$$;
revoke all on function public.charm_shortlist(text) from public,anon,authenticated;
grant execute on function public.charm_shortlist(text) to service_role;
commit;
