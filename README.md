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

Apply the Companies House source migration before dispatching the GitHub Actions
profile acquisition workflow. It uses the existing `COMPANIES_HOUSE_API_KEY`
secret and prefers `RMC_WORKER_DATABASE_URL`. Where the existing
`PLANNING_WORKER_DATABASE_URL` login already inherits `property_worker`, that
login also works. Each invocation requests at most two profiles from the
reconciled raw company inventory. A valid profile is stored as raw source
evidence and queued for subsequent research. HTTP 404 and 410 are logged per
company. Other failures leave the profile cursor unchanged for the next run.
The hourly workflow requires the repository variable
`COMPANIES_HOUSE_ACQUISITION_ENABLED=true`. Enable it only after checking for
overlap with existing RMC/RTM schedules.
