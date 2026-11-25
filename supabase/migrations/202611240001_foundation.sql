begin;
create schema intelligence;
revoke all on schema intelligence from public;
set local search_path = intelligence, pg_catalog;

create type workflow as enum ('planning', 'rmc_rtm', 'housing_association');
create type job_state as enum ('queued', 'leased', 'succeeded', 'dead');

create table source (
    id text primary key,
    workflow workflow not null,
    name text not null,
    unique (id, workflow)
);

create table coverage_scope (
    source_id text references source(id),
    area_code text,
    country text not null check (country in ('England', 'Wales')),
    checkpoint jsonb not null default '{}',
    expected_count bigint check (expected_count >= 0),
    primary key (source_id, area_code)
);

create table property (
    id bigint generated always as identity primary key,
    uprn text unique check (uprn ~ '^[1-9][0-9]{0,11}$'),
    address text not null,
    country text not null check (country in ('England', 'Wales')),
    latitude numeric check (latitude between -90 and 90),
    longitude numeric check (longitude between -180 and 180),
    check ((latitude is null) = (longitude is null))
);

create table organisation (
    id bigint generated always as identity primary key,
    name text not null
);

create table organisation_identifier (
    scheme text,
    identifier text,
    organisation_id bigint not null references organisation(id),
    primary key (scheme, identifier)
);

create table raw_record (
    id bigint generated always as identity primary key,
    source_id text not null,
    area_code text not null,
    external_id text not null,
    source_url text not null,
    retrieved_at timestamptz not null default clock_timestamp(),
    body bytea not null,
    body_sha256 bytea generated always as (sha256(body)) stored,
    foreign key (source_id, area_code) references coverage_scope,
    unique (source_id, area_code, external_id, body_sha256)
);

create table property_organisation (
    id bigint generated always as identity primary key,
    property_id bigint not null references property(id),
    organisation_id bigint not null references organisation(id),
    role text not null check (length(trim(role)) > 0),
    unique (property_id, organisation_id, role)
);

-- Reviews are historical. The newest decision is the current assessment.
create table evidence (
    id bigint generated always as identity primary key,
    association_id bigint not null references property_organisation(id),
    raw_record_id bigint not null references raw_record(id),
    decision text not null check (decision in ('verified', 'rejected', 'inconclusive')),
    reviewer text not null check (length(trim(reviewer)) > 0),
    rationale text not null check (length(trim(rationale)) > 0),
    locator text not null,
    reviewed_at timestamptz not null default clock_timestamp()
);

create view current_evidence as
select distinct on (association_id, raw_record_id) *
from evidence order by association_id, raw_record_id, id desc;

create table execution (
    id uuid primary key default gen_random_uuid(),
    workflow workflow not null,
    started_at timestamptz not null default clock_timestamp(),
    ended_at timestamptz,
    outcome text check (outcome in ('complete', 'failed', 'interrupted')),
    unique (id, workflow),
    check ((ended_at is null) = (outcome is null))
);

create table research_job (
    id bigint generated always as identity primary key,
    workflow workflow not null,
    source_id text not null,
    area_code text not null,
    dedupe_key text not null,
    payload jsonb not null,
    state job_state not null default 'queued',
    available_at timestamptz not null default clock_timestamp(),
    attempt_count integer not null default 0,
    max_attempts integer not null default 4 check (max_attempts between 1 and 20),
    lease_until timestamptz,
    execution_id uuid,
    last_error text,
    foreign key (source_id, workflow) references source(id, workflow),
    foreign key (source_id, area_code) references coverage_scope,
    foreign key (execution_id, workflow) references execution(id, workflow),
    unique (source_id, area_code, dedupe_key),
    check ((state = 'leased') = (lease_until is not null and execution_id is not null))
);
create index research_job_ready on research_job (workflow, available_at, id) where state = 'queued';
create index research_job_expiry on research_job (workflow, lease_until) where state = 'leased';

create table execution_event (
    id bigint generated always as identity primary key,
    execution_id uuid not null references execution(id),
    job_id bigint references research_job(id),
    attempt integer,
    kind text not null,
    detail text,
    occurred_at timestamptz not null default clock_timestamp()
);

-- Cost is reserved before external calls. Uncertain outcomes retain their reservation.
create table cost_budget (
    workflow workflow,
    day date,
    limit_pence bigint not null check (limit_pence >= 0),
    reserved_pence bigint not null default 0 check (reserved_pence between 0 and limit_pence),
    primary key (workflow, day)
);

create table cost_reservation (
    job_id bigint references research_job(id),
    attempt integer,
    operation_key text,
    workflow workflow not null,
    day date not null,
    pence bigint not null check (pence > 0),
    foreign key (workflow, day) references cost_budget,
    primary key (job_id, attempt, operation_key)
);

create view coverage as
select s.workflow, c.source_id, c.area_code, c.country, c.expected_count,
       c.checkpoint, coalesce(r.observed, 0) as observed,
       coalesce(j.queued, 0) as queued, coalesce(j.leased, 0) as leased,
       coalesce(j.succeeded, 0) as succeeded, coalesce(j.dead, 0) as dead
from coverage_scope c join source s on s.id = c.source_id
left join lateral (
    select count(distinct external_id) as observed from raw_record r
    where (r.source_id, r.area_code) = (c.source_id, c.area_code)
) r on true
left join lateral (
    select count(*) filter (where state = 'queued') as queued,
           count(*) filter (where state = 'leased') as leased,
           count(*) filter (where state = 'succeeded') as succeeded,
           count(*) filter (where state = 'dead') as dead
    from research_job j where (j.source_id, j.area_code) = (c.source_id, c.area_code)
) j on true;

do $$
declare relation text;
begin
    foreach relation in array array['source','coverage_scope','property','organisation',
        'organisation_identifier','raw_record','property_organisation','evidence','execution',
        'research_job','execution_event','cost_budget','cost_reservation']
    loop
        execute format('alter table intelligence.%I enable row level security', relation);
    end loop;
end $$;
commit;
