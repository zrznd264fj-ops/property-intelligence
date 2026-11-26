-- Set psql variable batch_json to the checked reconciliation payload.
begin;
set local lock_timeout='20s';
lock table intelligence.raw_record in share row exclusive mode;
create temporary table charm_batch_input on commit drop as
select key::int as batch,value as data from jsonb_each(:'batch_json'::jsonb);
create temporary table charm_batch_context on commit drop as
select b.batch, n.number, b.data->'snapshots'->n.number as snapshot,
       b.data->'archive_evidence'->n.number as archived,
       exists(select 1 from intelligence.raw_record r join intelligence.source s on s.id=r.source_id
              where s.workflow='rmc_rtm' and r.external_id='companies:'||n.number) as live_company,
       exists(select 1 from intelligence.raw_record r
              where r.external_id in ('officer-evidence-index:'||n.number,'historical-evidence:'||n.number)
                and r.source_id in ('recovery:rmc:checkpoint','recovery:rmc:historical-batches')) as live_research
from pg_temp.charm_batch_input b cross join lateral jsonb_array_elements_text(b.data->'companies') n(number);

with added as (
    insert into intelligence.raw_record(source_id,area_code,external_id,source_url,body)
    select 'recovery:rmc:historical-batches','uk-unallocated','companies:'||number,
       'https://find-and-update.company-information.service.gov.uk/company/'||number,
       convert_to(jsonb_build_object('section','companies','payload',snapshot,
          'batch',batch,'scope','UK inventory; managed property unverified')::text,'UTF8')
    from pg_temp.charm_batch_context where not live_company and snapshot->>'company_number'=number
    on conflict (source_id,area_code,external_id,body_sha256) do nothing returning id
), evidence as (
    insert into intelligence.raw_record(source_id,area_code,external_id,source_url,body)
    select 'recovery:rmc:historical-batches','uk-unallocated','historical-evidence:'||number,
       'https://find-and-update.company-information.service.gov.uk/company/'||number||'/filing-history',
       convert_to((archived||jsonb_build_object('section','archived officer and filing evidence index',
           'company_number',number,'batch',batch,'current_status','unreviewed historic evidence'))::text,'UTF8')
    from pg_temp.charm_batch_context where archived is not null and not live_research
    on conflict (source_id,area_code,external_id,body_sha256) do nothing returning id
), audits as (
    insert into intelligence.rmc_batch_audit(batch,report_status,artifact_ids,expected,archived,previously_live,recovered,unresolved)
    select i.batch,i.data->>'report_status',i.data->'artifacts',count(*),
      count(*) filter(where c.archived is not null), count(*) filter(where c.live_research),
      count(*) filter(where not c.live_research and c.archived is not null),i.data->'unresolved'
    from pg_temp.charm_batch_input i join pg_temp.charm_batch_context c on c.batch=i.batch
    group by i.batch,i.data
    on conflict (batch) do nothing returning batch
), totals as (
    select (select count(*) from added) as companies_added,
           (select count(*) from evidence) as evidence_indexes_added,
           (select count(*) from audits) as batches_logged
), run as (
    insert into intelligence.execution(workflow,ended_at,outcome)
    values('rmc_rtm',clock_timestamp(),'complete') returning id
), log as (
    insert into intelligence.execution_event(execution_id,kind,detail)
    select run.id,'rmc_batches_1_to_21_reconciled',to_jsonb(totals)::text from run cross join totals returning id
)
select totals.*, (select count(*) from log) as runs_logged from totals;
commit;
