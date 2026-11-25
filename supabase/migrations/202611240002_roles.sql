begin;
create role property_worker nologin;
create role property_reporter nologin;
grant usage on schema intelligence to property_worker, property_reporter;

grant select on all tables in schema intelligence to property_worker;
grant insert on intelligence.raw_record, intelligence.research_job,
    intelligence.execution, intelligence.execution_event, intelligence.cost_reservation,
    intelligence.property, intelligence.organisation, intelligence.organisation_identifier,
    intelligence.property_organisation, intelligence.evidence to property_worker;
grant update (checkpoint, expected_count) on intelligence.coverage_scope to property_worker;
grant update (state, available_at, attempt_count, lease_until, execution_id, last_error)
    on intelligence.research_job to property_worker;
grant update (ended_at, outcome) on intelligence.execution to property_worker;
grant update (reserved_pence) on intelligence.cost_budget to property_worker;
grant usage on all sequences in schema intelligence to property_worker;

create view intelligence.failure_report as
select id, workflow, source_id, area_code, dedupe_key, state, attempt_count, last_error, lease_until
from intelligence.research_job
where last_error is not null or (state='leased' and lease_until <= clock_timestamp());

create view intelligence.run_report as
select x.*, count(e.id) as events
from intelligence.execution x left join intelligence.execution_event e on e.execution_id=x.id
group by x.id;

grant select on intelligence.coverage, intelligence.failure_report, intelligence.run_report
    to property_reporter;

do $$
declare relation text;
begin
    foreach relation in array array['source','coverage_scope','property','organisation',
        'organisation_identifier','raw_record','property_organisation','evidence','execution',
        'research_job','execution_event','cost_budget','cost_reservation']
    loop
        execute format('create policy worker_access on intelligence.%I to property_worker using (true) with check (true)', relation);
    end loop;
end $$;
commit;
