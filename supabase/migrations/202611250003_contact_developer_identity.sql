alter table intelligence.planning_scheme_contact
    add column developer_name text;

create function intelligence.record_contact_developer()
returns trigger language plpgsql set search_path = pg_catalog as $$
begin
    select s.developer_name into new.developer_name
    from intelligence.planning_scheme s
    where s.slug = new.scheme_slug and s.developer_verified;

    if new.developer_name is null then
        raise exception 'Contact evidence requires a verified developer';
    end if;

    return new;
end;
$$;

create trigger record_contact_developer
before insert or update on intelligence.planning_scheme_contact
for each row execute function intelligence.record_contact_developer();

create or replace view intelligence.planning_contact_report as
select s.slug, c.kind, c.value, c.source_url, c.checked_on
from intelligence.planning_scheme s
join intelligence.planning_scheme_contact c
    on c.scheme_slug = s.slug and c.developer_name = s.developer_name
where s.developer_verified;
