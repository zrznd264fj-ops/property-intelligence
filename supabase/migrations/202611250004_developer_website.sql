create table intelligence.developer_website (
    developer_name text primary key check (btrim(developer_name) <> ''),
    official_website text not null check (official_website like 'https://%'),
    contact_page_url text check (contact_page_url like 'https://%'),
    evidence_url text not null check (evidence_url like 'https://%'),
    checked_on date not null
);

alter table intelligence.developer_website enable row level security;

create view intelligence.planning_website_queue as
select s.slug, s.developer_name, w.official_website, w.contact_page_url,
       w.evidence_url, w.checked_on,
       case when w.developer_name is null then 'needs_website'
            when w.contact_page_url is null then 'needs_contact_page'
            else 'ready' end as status
from intelligence.planning_scheme s
left join intelligence.developer_website w on w.developer_name = s.developer_name
where s.developer_verified;

revoke all on intelligence.planning_website_queue from public;
grant select on intelligence.planning_website_queue to property_reporter;
