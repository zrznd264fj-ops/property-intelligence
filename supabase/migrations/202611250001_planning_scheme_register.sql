create table intelligence.planning_scheme (
    slug text primary key,
    name text not null,
    source_id text not null,
    primary_authority text not null,
    primary_reference text not null,
    homes integer check (homes >= 0),
    coliving_units integer check (coliving_units >= 0),
    developer_name text,
    developer_verified boolean not null default false,
    next_action text not null,
    foreign key (source_id, primary_authority) references intelligence.coverage_scope,
    unique (source_id, primary_authority, primary_reference),
    check (not developer_verified or developer_name is not null)
);

create table intelligence.planning_scheme_related_application (
    scheme_slug text not null references intelligence.planning_scheme,
    source_id text not null,
    authority text not null,
    reference text not null,
    relationship text not null,
    primary key (source_id, authority, reference),
    foreign key (source_id, authority) references intelligence.coverage_scope
);

alter table intelligence.planning_scheme enable row level security;
alter table intelligence.planning_scheme_related_application enable row level security;

create view intelligence.planning_scheme_register as
select s.slug, s.name, s.primary_authority, s.primary_reference,
       s.homes, s.coliving_units, s.developer_name, s.developer_verified, s.next_action,
       latest.application ->> 'status' as stage,
       latest.application ->> 'url_planning_app' as council_url,
       latest.source_url,
       latest.retrieved_at as application_retrieved_at,
       coalesce(related.applications, '[]'::jsonb) as related_applications
from intelligence.planning_scheme s
left join lateral (
    select convert_from(r.body,'UTF8')::jsonb as application, r.source_url, r.retrieved_at
    from intelligence.raw_record r
    where (r.source_id, r.area_code, r.external_id) =
          (s.source_id, s.primary_authority, s.primary_reference)
    order by r.id desc limit 1
) latest on true
left join lateral (
    select jsonb_agg(jsonb_build_object(
        'authority', a.authority, 'reference', a.reference,
        'source_id', a.source_id, 'relationship', a.relationship
    ) order by a.authority, a.reference) as applications
    from intelligence.planning_scheme_related_application a
    where a.scheme_slug = s.slug
) related on true;

revoke all on intelligence.planning_scheme_register from public;
grant select on intelligence.planning_scheme_register to property_reporter;
