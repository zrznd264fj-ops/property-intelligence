# Architecture and operations

## Data and evidence

Each source belongs to one workflow. A source and area code define a checkpoint and coverage scope. The adapter owns cursor semantics and must use one canonical representation per scope. Insert each fetched page and its jobs in one transaction with a compare-and-set checkpoint. On a failed transaction, reread the saved checkpoint before retrying. Treat malformed input as an acquisition failure and log a classified error with a safe source or scope reference.

Store response record bytes, retrieval time, source URL, and external ID. A SHA-256 digest deduplicates identical bytes within a source, area, and external record ID. Changed bytes create a new version and a new research job. The first observation of identical bytes supplies the stored provenance. Adapters must supply stable external IDs and must never allow authorization tokens into recorded URLs.

A property can have multiple organisation links, and each organisation can have multiple roles. A known UPRN is unique. Organisation identity is scoped by identifier scheme, for example a Companies House registration number. Name or address alone is insufficient to merge records. Records without stable IDs require adjudication before a canonical merge.

Evidence attaches one raw version to one organisation-property-role link. Each review supplies a reviewer, location within the source, rationale, and a verified, rejected, or inconclusive decision. A later review supersedes the decision for that same link and raw version, while retaining the review history. Conflicts between distinct sources or raw versions need adjudication before surfacing an unqualified commercial lead. No automatic evidence verification is implemented.

## Queue and observability

Use a short committed transaction to create an execution and claim a job. Row locks with `SKIP LOCKED` permit parallel workers, while the execution ID and attempt number fence stale workers. Bound processing time below the lease duration. Complete by persisting the research and marking the job succeeded in the same transaction. Roll back partial research before opening a new transaction to record a failure.

A failed attempt backs off for 30 seconds on the first failure and doubles to a one-hour ceiling. Expired leases are recovered on a subsequent claim for the same workflow. Exhausted jobs remain visible as dead. Operators should inspect the event history and address the failure cause before replaying any dead work. Automated replay, lease renewals, heartbeat monitoring, and crash reconciliation for execution summaries are deferred. An execution with no end time may be active or interrupted.

Use short error codes and sanitized diagnostics. Do not include raw bodies, personal identifiers, connection strings, or full upstream error messages in execution events. The failed-job report lists outstanding errors and overdue leases, and the append-only events retain historical decisions after later success. The run report includes starts, completion outcomes, and event counts.

Coverage reports count distinct external IDs observed per configured source and area. They also show job counts by state and the last checkpoint. Job counts can exceed observed IDs because a changed raw version creates another job. A null expected count means completeness is unknown. An absent scope has never been configured. Populating the full England and Wales scope inventory and documenting denominators is part of the pilot.

## Costs and deployment

Each workflow has a separate daily limit in GBP pence, keyed to Europe/London. No budget row authorizes zero paid calls. A worker charging a paid service must reserve a conservative maximum cost before dispatch, commit the reservation, and call only when the reservation returns true. Use stable operation identifiers and provider-side idempotency for any future connector. A reservation remains charged after uncertain outcomes. Reserve again for a new attempt. The accounting guard serializes reservations but depends on the connector calling it before issuing paid requests.

Apply migrations with a Supabase admin using a private project. Keep the `intelligence` schema outside Supabase's exposed Data API schemas. Create separate login identities and grant each the relevant no-login role. Workers use `property_worker`; the current reporting CLI uses `property_reporter`, which has access only to reporting views. Do not deploy using an admin or a Supabase service-role key. Inject a TLS-verified PostgreSQL connection string at runtime and keep any database credentials server-side. Store eventual GitHub Actions credentials in a protected repository environment. Database administration remains a separate trust boundary.

No hosted project, schedule, paid connector, or external acquisition is configured by these migrations or the CI workflow. Only administrator-approved values may be inserted into `cost_budget`. Raw payload access is restricted to workers and administrators. Any later retention or deletion workflow should be designed before loading live data.

## Next implementation phases

1. Pilot one bounded source per workflow. Confirm source access and terms, checkpoint semantics, the area inventory, request and record limits, and how to resolve conflicting evidence. Verify record replay and record-level failure handling with representative offline fixtures before contacting live sources.
2. Add separate GitHub Actions schedules with bounded timeouts and concurrency per workflow after a pilot demonstrates failure visibility, evidence quality, and correct coverage reporting. Obtain approval before any paid service or large-scale acquisition.
3. Build the private Next.js dashboard with Leaflet. Authenticate operators, enforce authorisation server-side, and give the dashboard access only to the properties, evidence summaries, and operational metrics it needs. Validate map data, coverage and missing-data states, and unauthorised requests before deployment.

## Live acquisition and commercial triage

The Companies House and London GitHub Actions workflows use short-lived GitHub
OIDC credentials. The Edge gateway checks the repository ID, branch, event,
workflow path, audience, expiry and signature and only calls the operation
belonging to that workflow. Keep the Supabase anonymous and authenticated roles
away from the internal RPCs. Planning and company records are deduplicated by
their source identity and content hash. Successful runs advance their own
watermarks. A failed window leaves its checkpoint in place.

Company profile refresh visits one England and one Wales candidate per hourly
run. The initial England seed uses the RG, CB, DE and GU office postcode areas
and the Wales seed uses CF. These routes are intentionally small. Broader
coverage needs a reliable geographic inventory. Companies House registered
offices do not supply managed-property evidence. The manual checkpoint canary
exercises the same two-scope path as the schedule. Default manual runs replay
fixed real pilots and leave the scheduled checkpoints in place.

The existing RMC task owns independent property research. The reviewed archive
reconciliation stages records with prior work before inventory-only rows.
`scripts/prioritise_rmc_archive.py` verifies the backup and restored SQLite
checksums, routes candidates using office geography, and retains source rows
and archived evidence references. Compare candidate company numbers with the
live database before importing. The bounded pilot inserted ten missing
companies per country routing bucket and queued follow-up without declaring
any as a current managing organisation. The archive cursor denotes the last
selected source row, not complete geographic coverage.

`intelligence.commercial_lead` holds reviewed prospects and actionable
opportunities separately from raw evidence. The score is three times evidence,
two times commercial fit, scale, and two times timing, each graded zero to
three. Review the scope and sources before recommending outreach. Historical
unit counts retain their original scope. The private dashboard shows evidence
links, current review status and a precision label on map points. The weekly
shortlist reads the ranked commercial records and keeps outreach for review.

The London Datahub checkpoint covers its authority validation window only.
Council discoveries outside that feed, current housing procurement, title
ownership, and independent building/director verification require their own
evidence. A checked but unchanged source is a successful zero-write window.
Separate schedule event history from manually dispatched canaries when
reporting unattended verification.
