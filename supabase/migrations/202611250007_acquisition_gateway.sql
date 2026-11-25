begin;
grant select on intelligence.coverage_scope, intelligence.execution to service_role;
grant insert on intelligence.execution, intelligence.execution_event, intelligence.raw_record,
    intelligence.research_job to service_role;
grant update (checkpoint) on intelligence.coverage_scope to service_role;
grant update (ended_at, outcome) on intelligence.execution to service_role;
grant select (body_sha256) on intelligence.raw_record to service_role;
grant usage on sequence intelligence.raw_record_id_seq, intelligence.research_job_id_seq,
    intelligence.execution_event_id_seq to service_role;

create function public.charm_acquire(action text, data jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare
    src constant text := 'companies-house:rmc-rtm:profiles';
    area constant text := 'england';
    run uuid;
    cursor_value jsonb;
    companies jsonb;
    item jsonb;
    company text;
    raw_id bigint;
    added integer := 0;
    unavailable integer := 0;
begin
    select checkpoint into strict cursor_value from intelligence.coverage_scope
    where source_id=src and area_code=area for update;
    if action='start' then
        insert into intelligence.execution(workflow) values ('rmc_rtm') returning id into run;
        if data->>'pilot'='true' then
            companies := '["06249269","06383456"]';
        else
            select coalesce(jsonb_agg(q.company order by q.company),'[]') into companies from (
                select distinct substr(external_id,11) as company from intelligence.raw_record
                where source_id='recovery:rmc:acquisition-v8' and area_code=area
                  and external_id ~ '^companies:[0-9A-Z]{8}$'
                  and external_id>'companies:'||coalesce(cursor_value->>'after','')
                order by 1 limit 2
            ) q;
        end if;
        insert into intelligence.execution_event(execution_id,kind,detail)
        values (run,'companies_house_started',jsonb_build_object('checkpoint',cursor_value,'companies',companies,'pilot',data->>'pilot')::text);
        return jsonb_build_object('run',run,'companies',companies);
    end if;
    run := (data->>'run')::uuid;
    perform 1 from intelligence.execution where id=run and workflow='rmc_rtm' and ended_at is null for update;
    if not found then raise invalid_parameter_value; end if;
    select detail::jsonb into strict item from intelligence.execution_event
    where execution_id=run and kind='companies_house_started';
    if action='fail' then
        insert into intelligence.execution_event(execution_id,kind,detail)
        values(run,'companies_house_failed',left(data->>'reason',100));
        update intelligence.execution set ended_at=clock_timestamp(),outcome='failed' where id=run;
        return '{"failed":true}';
    elsif action <> 'finish' or item->'checkpoint' <> cursor_value
       or jsonb_typeof(data->'records') is distinct from 'array'
       or (select coalesce(jsonb_agg(v->'company' order by n),'[]')
           from jsonb_array_elements(data->'records') with ordinality r(v,n)) <> item->'companies' then
        raise invalid_parameter_value;
    end if;
    companies := item->'companies';
    for item in select value from jsonb_array_elements(data->'records') loop
        company := item->>'company';
        if item->>'status' in ('404','410') then
            unavailable := unavailable+1;
            insert into intelligence.execution_event(execution_id,kind,detail)
            values(run,'profile_unavailable',company||': HTTP '||(item->>'status'));
        else
            if item->>'status' is distinct from '200' or item->>'body' is null
               or convert_from(decode(item->>'body','base64'),'UTF8')::jsonb->>'company_number' is distinct from company then
                raise invalid_parameter_value;
            end if;
            raw_id := null;
            insert into intelligence.raw_record(source_id,area_code,external_id,source_url,body)
            values(src,area,'companies:'||company,'https://api.company-information.service.gov.uk/company/'||company,decode(item->>'body','base64'))
            on conflict (source_id,area_code,external_id,body_sha256) do nothing returning id into raw_id;
            if raw_id is not null then
                insert into intelligence.research_job(workflow,source_id,area_code,dedupe_key,payload)
                values('rmc_rtm',src,area,'raw:'||raw_id,jsonb_build_object('raw_record_id',raw_id));
                added := added+1;
            end if;
        end if;
    end loop;
    if (select detail::jsonb->>'pilot' from intelligence.execution_event where execution_id=run and kind='companies_house_started') <> 'true' then
        update intelligence.coverage_scope set checkpoint=jsonb_build_object('after',coalesce(companies->>-1,''))
        where source_id=src and area_code=area;
    end if;
    item := jsonb_build_object('run',run,'added',added,'requested',jsonb_array_length(companies),'unavailable',unavailable);
    insert into intelligence.execution_event(execution_id,kind,detail) values(run,'companies_house_complete',item::text);
    update intelligence.execution set ended_at=clock_timestamp(),outcome='complete' where id=run;
    return item;
end
$$;
revoke all on function public.charm_acquire(text,jsonb) from public,anon,authenticated;
grant execute on function public.charm_acquire(text,jsonb) to service_role;
grant select on intelligence.execution_event to service_role;
commit;
