# Residential property intelligence

Private PostgreSQL and Python foundation for England and Wales. The three workflow partitions are planning applications and developers, resident management and right-to-manage companies, and housing associations. The current implementation ingests synthetic fixtures only.

## Repository layout

| Path | Contents |
| --- | --- |
| `supabase/` | Private schema, migrations, role grants, and Data API configuration |
| `src/property_intelligence/store.py` | Raw ingestion, checkpoints, queue leasing, retries, cost reservations, and execution events |
| `src/property_intelligence/cli.py` | Read-only coverage, run, and failure reports |
| `src/property_intelligence/fixtures.py` | Bounded offline acquisition rehearsal for each of the three workflows |
| `tests/` | PostgreSQL integration tests |
| `.github/workflows/` | GitHub Actions foundation checks with an ephemeral PostgreSQL service |

## Verify locally

Use Python 3.11+ and a disposable UTF-8 PostgreSQL 16+ cluster. The integration suite creates and drops a temporary database and two test roles. Use a cluster dedicated to this suite with a test administrator able to create databases and roles.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
export TEST_DATABASE_URL='postgresql://TEST_USER:TEST_PASSWORD@localhost:5432/postgres'
python -m pytest -q
```

To inspect the actual reports, point `TEST_DATABASE_URL` at a separate fresh disposable database and install the migrations and fixtures.

```sh
for migration in supabase/migrations/*.sql; do
  psql "$TEST_DATABASE_URL" -v ON_ERROR_STOP=1 -f "$migration" || exit
done
psql "$TEST_DATABASE_URL" -v ON_ERROR_STOP=1 -f fixtures/setup.sql
for workflow in planning rmc_rtm housing_association; do
  python -m property_intelligence.fixtures "$workflow" "fixtures/$workflow.json" || exit
done
DATABASE_URL="$TEST_DATABASE_URL" property-intelligence coverage
DATABASE_URL="$TEST_DATABASE_URL" property-intelligence runs
DATABASE_URL="$TEST_DATABASE_URL" property-intelligence failures
```

The rehearsal enqueues one raw record for each workflow. Repeating the same fixture preserves the existing raw and job counts. It records acquisition outcomes and makes no external requests. Review the [architecture and operations notes](docs/architecture.md) for transaction boundaries, production credentials, and phase acceptance criteria.

### Companies House profile refresh

Apply the source and gateway migrations and deploy `charm-acquire`.
GitHub Actions uses the existing `COMPANIES_HOUSE_API_KEY` and a short-lived
GitHub workload identity restricted to the named workflow on `main`. The
separate hourly job refreshes one company in England and one in Wales using
independent checkpoints. The first seed set uses known unambiguous registered
office postcode areas as a discovery proxy. A registered office supplies no
evidence about the location of a managed building. The job writes only its
Companies House profile source and queues new versions for research. Existing
archive and independent property research tasks keep their respective roles.
Manual runs replay the fixed pilot without moving scheduled cursors.

### Dashboard gateway

The private Sites Worker sends authenticated account IDs and fixed operations
to the `charm-dashboard` Supabase Edge Function. Store the gateway token only
in the Sites runtime secret and its SHA-256 digest in
`intelligence.dashboard_gateway`. Supabase provides the Edge Function's
service-role credential. The SQL RPC is restricted to that service role.
Pipeline entries are scoped to the signed-in account and use request IDs for
idempotent retries. The housing workbook views continue to use their published
dataset while research management displays the latest source records.
