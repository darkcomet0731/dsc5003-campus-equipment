# Campus Equipment Lending and Reservations

DSC5003 Track 1. Students reserve a physical camera or recorder for a time interval. Staff record pickup and return, manage physical equipment, and review monthly demand, popular equipment types and overdue loans. The included browser client and JSON API run on one local web server.

## Run the application

The examples use Windows PowerShell, Python 3.11+ and PostgreSQL 18 with its command-line tools on PATH. Start in the extracted folder containing this README. On macOS or Linux, use `.venv/bin/python` for the Python executable. The browser needs no package installation or build step.

1. Create a Python environment and install the pinned runtime, test and data-generator dependencies.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock.txt
   .\.venv\Scripts\python.exe scripts/init_env.py
   ```

2. Start PostgreSQL. From a terminal with access to the local database administrator, create an application login and an empty database owned by that login. Enter a password for the new login when prompted. If your PostgreSQL installation uses a different administrative username, substitute it for `postgres`.

   ```powershell
   createuser -h 127.0.0.1 -U postgres --pwprompt dsc5003_app
   createdb -h 127.0.0.1 -U postgres -O dsc5003_app dsc5003
   ```

3. In `backend/.env`, replace the `change_me` portion of `DATABASE_URL` with the new login password; URL-encode any reserved characters in the password. Adjust the port or database name if you used different values. The initialization script generated the signing key for this installation.

4. Create the tables and demo records once in the empty database, then start the web server.

   ```powershell
   .\.venv\Scripts\python.exe scripts/init_database.py
   .\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --app-dir backend --host 127.0.0.1 --port 8000 --log-config backend/logging.json
   ```

5. Open [the application](http://127.0.0.1:8000/) in your browser. [Health](http://127.0.0.1:8000/health) returns `{"status":"ok"}` after checking PostgreSQL. The [OpenAPI specification](http://127.0.0.1:8000/openapi.json) and [interactive API reference](http://127.0.0.1:8000/docs) document the individual operations. For later sessions, start PostgreSQL and run the Uvicorn command again.

### Demo accounts

| Role | Email | Demo password |
| --- | --- | --- |
| Student A | student.a@example.invalid | StudentA_DSC5003!2026 |
| Student B | student.b@example.invalid | StudentB_DSC5003!2026 |
| Equipment administrator | admin@example.invalid | Admin_DSC5003!2026 |

The demo contains six assets, seven reservations, three loans and two maintenance records. Times are relative to initial seeding. To show a complete handoff, sign in as a student, pick an active unit with no outstanding loan, and reserve a window beginning shortly in the future. After that time arrives, sign in as staff, open the reservation, register collection, then register the return. Student history shows the same reservation ID with its actual loan timestamps. Use **Equipment management** to add or edit types and physical units, retire eligible equipment, and start or end maintenance. See [browser workflows](docs/ui-flow.md) for the step-by-step walkthrough.

## Source and evidence

| Directory | Contents |
| --- | --- |
| `frontend/` | Browser UI, styles and same-origin HTTP client |
| `backend/app/` | FastAPI application factory, SQLAlchemy models, authorization, routers and transaction services |
| `database/` | Seven-table schema, reproducible demo seed, sample SQL, optional query indexes and an eight-check consistency audit |
| `scripts/` | Environment and database initialization, HTTP smoke test, OpenAPI export, synthetic statistics generator and its YAML configuration |
| `tests/` | PostgreSQL integration tests for constraints, authentication, permissions, equipment, bookings, loans, locking and rollbacks |
| `benchmarks/` | Seeded index experiment, query execution plans, storage and insert probes |
| `docs/` | ER diagrams, data dictionary, statistics definitions, API contract and browser walkthrough |
| `results/` | Integration tests, browser acceptance, audits and index measurements |

One SQLAlchemy transaction spans each business request. Staff operations, booking and maintenance lock the physical equipment row before rechecking its state. Database constraints protect keys and relationships. The example availability predicate uses half-open windows. A booking ending at the next booking's start therefore permits both bookings.

## Test and audit

Create a disposable test database owned by the application login, set the URL below using your actual credentials, and run the suite. The fixture requires a database name beginning with `dsc5003_a_test`, rebuilds its public schema, and reseeds before each case.

```powershell
createdb -h 127.0.0.1 -U postgres -O dsc5003_app dsc5003_a_test
$env:DSC5003_TEST_DATABASE_URL = 'postgresql+psycopg://dsc5003_app:YOUR_PASSWORD@127.0.0.1:5432/dsc5003_a_test'
.\.venv\Scripts\python.exe -m pytest -q tests
```

The HTTP smoke script creates demo records in a running application. Supply a separately seeded demo instance when you need an untouched recording or teaching database. The consistency query is read-only and returns one violation count per rule.

The integrated suite passed 122 tests on PostgreSQL 18.7. See [the test report](results/pytest-c.xml), [browser acceptance](results/c-browser-smoke.json), and [concurrent booking results](results/b-concurrency.json). The `results/submission-validation/` directory contains the HTTP trace, consistency audit and statistics reconciliation.

```powershell
.\.venv\Scripts\python.exe scripts/smoke_b.py --base-url http://127.0.0.1:8000 --output results/http-smoke-rerun.json
psql -h 127.0.0.1 -U dsc5003_app -d dsc5003 -v ON_ERROR_STOP=1 -f database/verify_consistency.sql
```

## Reproduce the two evaluation workloads

**Index experiment.** The script compares the default primary/unique indexes with the four candidates in `database/indexes.sql`. It creates the same synthetic records for each configuration, runs three read queries and a rolled-back insert probe, and writes timings, result hashes, plan JSON and index sizes under `results/index-precheck/`. The commands replace that experiment's previous results. Preserve a copy of the archive if you want to compare runs. The benchmark rebuilds a dedicated database whose name begins with `dsc5003_a_benchmark`.

```powershell
createdb -h 127.0.0.1 -U postgres -O dsc5003_app dsc5003_a_benchmark
$env:DSC5003_BENCHMARK_DATABASE_URL = 'postgresql+psycopg://dsc5003_app:YOUR_PASSWORD@127.0.0.1:5432/dsc5003_a_benchmark'
.\.venv\Scripts\python.exe benchmarks/verify_indexes.py
```

**Statistics fixture.** To recreate the group’s separate analytics dataset, initialize a fresh benchmark schema, then run the generator. The small profile contains 1,000 reservations; `medium` and `large` are also defined in the configuration. The generator writes its counts under `results/stats/`. Run the optional `--reset` only when you intend to empty and replace the records in that named fixture database.

```powershell
createdb -h 127.0.0.1 -U postgres -O dsc5003_app dsc5003_bench
psql -h 127.0.0.1 -U dsc5003_app -d dsc5003_bench -v ON_ERROR_STOP=1 -f database/schema.sql
$env:DSC5003_DATA_DATABASE_URL = 'postgresql://dsc5003_app:YOUR_PASSWORD@127.0.0.1:5432/dsc5003_bench'
.\.venv\Scripts\python.exe scripts/generate_data.py --profile small
```

The generator uses a fixed seed. Run `--profile small --operational` on a freshly initialized fixture database to generate a history that passes all eight audit rules. The two fixtures are documented in [the statistics reconciliation](results/submission-validation/stats-reconciliation.json) and [the operational profile](results/stats/data-profile-small-operational.json).

## Contributors

- [Feng Zhihao](https://github.com/darkcomet0731): data model, schema, equipment management, and index benchmarking.
- [Lei Nuo](https://github.com/LeoLei09): authentication, reservations, lending services, and concurrency tests.
- [He Hongyu](https://github.com/miraeina): browser workflows, acceptance testing, and the equipment management demo.
- [Wang Zeming](https://github.com/OLDSIX724): statistics definitions and endpoints, synthetic data, and metric checks.

## Final submission

The [final release](https://github.com/darkcomet0731/dsc5003-campus-equipment/releases/tag/dsc5003-final) contains the complete submission ZIP and the video demonstration.
