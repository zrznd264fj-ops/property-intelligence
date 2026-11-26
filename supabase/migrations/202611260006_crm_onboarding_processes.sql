begin;
alter table intelligence.crm_opportunity add column process jsonb
    check (process is null or (
        jsonb_typeof(process) = 'object' and octet_length(process::text) <= 80000
        and (case process->>'track'
          when 'existing' then process->>'position' ~ '^([0-9]|1[0-3])$'
          when 'developer' then process->>'position' ~ '^([0-9]|10)$'
          else false end) is true
    ));
alter table intelligence.crm_activity add column process_stage smallint check(process_stage between 0 and 13);

create or replace function public.charm_app_data(gateway text, actor_id text, action text, entry jsonb default null)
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
          select o.id,o.source_key,o.organisation,o.site,o.stage,o.contact,o.follow_up,o.updated_at,o.revision,o.process,
             (select coalesce(jsonb_agg(to_jsonb(a)),'[]') from (
                select stage,note,occurred_at,process_stage from intelligence.crm_activity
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
            insert into intelligence.crm_opportunity(actor,id,source_key,organisation,site,stage,contact,follow_up,process)
            values(actor_id,target,nullif(entry->>'source_key',''),trim(entry->>'organisation'),
               trim(entry->>'site'),entry->>'stage',nullif(trim(entry->>'contact'),''),nullif(entry->>'follow_up','')::date,entry->'process');
        else
            update intelligence.crm_opportunity set organisation=trim(entry->>'organisation'),
               site=trim(entry->>'site'),stage=entry->>'stage',contact=nullif(trim(entry->>'contact'),''),
               follow_up=nullif(entry->>'follow_up','')::date,process=coalesce(entry->'process',process),revision=revision+1,updated_at=clock_timestamp()
            where actor=actor_id and id=target and revision=expected and (process is null or not (entry ? 'process')
                or process->>'track'=entry#>>'{process,track}');
            get diagnostics changed = row_count;
            if changed<>1 then raise serialization_failure; end if;
        end if;
        insert into intelligence.crm_activity(actor,request_id,opportunity_id,stage,note,process_stage)
        values(actor_id,request,target,entry->>'stage',trim(entry->>'note'),
            (select (process->>'position')::smallint from intelligence.crm_opportunity where actor=actor_id and id=target));
        return '{"saved":true}';
    end if;
    raise invalid_parameter_value;
end $$;
commit;
