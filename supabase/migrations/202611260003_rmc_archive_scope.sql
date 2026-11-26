begin;
alter table intelligence.coverage_scope drop constraint coverage_scope_country_check;
alter table intelligence.coverage_scope add constraint coverage_scope_country_check check (
    country in ('England','Wales')
    or (country='UK unallocated' and source_id='recovery:rmc:historical-batches')
);
insert into intelligence.source(id,workflow,name)
values ('recovery:rmc:historical-batches','rmc_rtm','Historical RMC acquisition batch reconciliation')
on conflict do nothing;
insert into intelligence.coverage_scope(source_id,area_code,country)
values ('recovery:rmc:historical-batches','uk-unallocated','UK unallocated')
on conflict do nothing;
commit;
