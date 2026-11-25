begin;
create function public.charm_london_acquire(action text, data jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $$
declare
    src constant text := 'gla-planning-london-datahub';
    cursor_date date;
    run uuid;
    first_day date;
    last_day date;
    original jsonb;
    added integer;
begin
    perform pg_advisory_xact_lock(hashtext('charm:london-acquisition'));
    select max((checkpoint->>'daily_london_validated_through')::date) into cursor_date
    from intelligence.coverage_scope where source_id=src;
    if action='start' then
        insert into intelligence.execution(workflow) values ('planning') returning id into run;
        first_day := least(coalesce(cursor_date,(clock_timestamp() at time zone 'Europe/London')::date-1),
                           (clock_timestamp() at time zone 'Europe/London')::date-1);
        last_day := least(first_day+1,(clock_timestamp() at time zone 'Europe/London')::date);
        original := jsonb_build_object('run',run,'start',first_day,'end',last_day,'cursor',cursor_date);
        insert into intelligence.execution_event(execution_id,kind,detail)
        values(run,'london_gateway_started',original::text);
        return original;
    end if;
    run := (data->>'run')::uuid;
    perform 1 from intelligence.execution where id=run and workflow='planning' and ended_at is null for update;
    if not found then raise invalid_parameter_value; end if;
    select detail::jsonb into strict original from intelligence.execution_event
    where execution_id=run and kind='london_gateway_started';
    if action='fail' then
        insert into intelligence.execution_event(execution_id,kind,detail)
        values(run,'london_gateway_failed',left(data->>'reason',100));
        update intelligence.execution set ended_at=clock_timestamp(),outcome='failed' where id=run;
        return '{"failed":true}';
    end if;
    if action <> 'finish' or cursor_date is distinct from (original->>'cursor')::date
       or jsonb_typeof(data->'records') is distinct from 'array'
       or jsonb_array_length(data->'records') > 600 then raise invalid_parameter_value; end if;
    if exists (
        select 1 from jsonb_array_elements(data->'records') v
        left join intelligence.coverage_scope c on c.source_id=src and c.area_code=v->>0
        where c.area_code is null or length(v->>1) not between 1 and 160
          or v->>2 not like 'https://planningdata.london.gov.uk/api-guest/applications/_source/%'
          or trim(convert_from(decode(v->>3,'base64'),'UTF8')::jsonb->>'lpa_app_no') is distinct from (v->>1)
    ) then raise invalid_parameter_value; end if;
    insert into intelligence.raw_record(source_id,area_code,external_id,source_url,body)
    select src,v->>0,v->>1,v->>2,decode(v->>3,'base64')
    from jsonb_array_elements(data->'records') v
    on conflict (source_id,area_code,external_id,body_sha256) do nothing;
    get diagnostics added = row_count;
    update intelligence.coverage_scope set checkpoint=jsonb_set(checkpoint,'{daily_london_validated_through}',original->'end')
    where source_id=src;
    original := original || jsonb_build_object('received',jsonb_array_length(data->'records'),'added',added);
    insert into intelligence.execution_event(execution_id,kind,detail)
    values(run,'london_gateway_complete',original::text);
    update intelligence.execution set ended_at=clock_timestamp(),outcome='complete' where id=run;
    return original;
end
$$;
revoke all on function public.charm_london_acquire(text,jsonb) from public,anon,authenticated;
grant execute on function public.charm_london_acquire(text,jsonb) to service_role;
commit;
