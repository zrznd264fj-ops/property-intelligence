insert into intelligence.source (id, workflow, name) values
('fixture:planning', 'planning', 'Synthetic planning'),
('fixture:rmc_rtm', 'rmc_rtm', 'Synthetic RMC and RTM'),
('fixture:housing_association', 'housing_association', 'Synthetic housing association')
on conflict do nothing;

insert into intelligence.coverage_scope (source_id, area_code, country)
values ('fixture:planning', 'synthetic', 'England'),
       ('fixture:rmc_rtm', 'synthetic', 'Wales'),
       ('fixture:housing_association', 'synthetic', 'Wales')
on conflict do nothing;
