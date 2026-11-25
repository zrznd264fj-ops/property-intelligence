create table intelligence.planning_scheme_contact (
    scheme_slug text not null references intelligence.planning_scheme(slug),
    kind text not null check (kind in ('email', 'phone')),
    value text not null,
    source_url text not null check (source_url like 'https://%'),
    checked_on date not null,
    primary key (scheme_slug, kind, value, source_url)
);

alter table intelligence.planning_scheme_contact enable row level security;

create view intelligence.planning_contact_report as
select s.slug, c.kind, c.value, c.source_url, c.checked_on
from intelligence.planning_scheme s
join intelligence.planning_scheme_contact c on c.scheme_slug = s.slug
where s.developer_verified;

revoke all on intelligence.planning_contact_report from public;
grant select on intelligence.planning_contact_report to property_reporter;
