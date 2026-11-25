insert into intelligence.source (id, workflow, name)
values ('companies-house:rmc-rtm:profiles', 'rmc_rtm', 'Companies House public company profiles')
on conflict (id) do nothing;

insert into intelligence.coverage_scope (source_id, area_code, country)
values ('companies-house:rmc-rtm:profiles', 'england', 'England')
on conflict (source_id, area_code) do nothing;
