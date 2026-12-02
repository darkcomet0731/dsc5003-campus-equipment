# A's Independent Index Precheck

These results provide design validation evidence for A6. This is a precheck on one synthetic dataset; final index retention and experiments at multiple scales still require joint confirmation with D.

## Environment and Method

- Native PostgreSQL 18.6, Windows, Python 3.11; the full environment is recorded in results/index-precheck/summary.json.
- Fixed random seed 20261117; 101 users, 2 categories, 4 types, 100 physical units, 10,000 reservations and 6,000 returned loans; the maintenance table is empty. Both configurations rebuild the same data, and actual table row counts were verified.
- 9,000 historical reservations (6,000 RETURNED, 3,000 CANCELLED) and 1,000 future RESERVED reservations; no overlapping active reservations, and all eight consistency audits reported zero violations.
- The baseline retains only primary-key/unique-constraint indexes; the candidate configuration applies the four indexes in database/indexes.sql.
- Each SQL query uses the same parameters, with 5 warmup runs and 30 measured runs after ANALYZE. Read timings measure local database round trips for psycopg execute+fetch in milliseconds, excluding HTTP; caches are not cleared, and prepare=False.
- P95 uses the nearest-rank method ceil(0.95*N). Results from the three queries have identical SHA256 hashes before and after indexing.
- An insertion probe uses 100 valid future reservations, with 5 warmup runs and 30 measured runs, rolling back each batch. Timing excludes BEGIN, COMMIT and ROLLBACK and does not represent durable write throughput.

## Measured Results (Milliseconds)

| Query or operation | Baseline median (ms) | Indexed median (ms) | Baseline P95 (ms) | Indexed P95 (ms) |
|---|---|---|---|---|
| Time-window availability | 2.0208 | 0.2656 | 3.1575 | 0.3645 |
| Student borrowing history | 3.0994 | 0.3243 | 4.2932 | 0.3735 |
| Monthly reservation counts | 2.3434 | 2.3583 | 4.3573 | 2.8695 |
| Insert 100 reservations (rollback) | 2.3859 | 3.1559 | 2.9090 | 4.6153 |

Total index space before the insertion probe: 679,936 bytes for the baseline and 1,040,384 bytes for the candidate configuration, an increase of 360,448 bytes. This compares only index object sizes, not total database disk usage.

## Column Order, Purpose and Current Decisions

| Candidate index | Rationale | Observation and next step |
|---|---|---|
| reservations(borrower_id, start_at DESC) | Filter by borrower, then order by time; the query handles reservation_id ties | Used by the history plan; validate with D before the final decision |
| reservations(unit_id, start_at) INCLUDE(end_at), active statuses only | Locate a unit, check start time, retain end_at for overlap filtering; omit returned/cancelled rows | Used by the availability plan; validate with D before the final decision |
| equipment_units(type_id) | Filter physical units by equipment type | Type filtering was not separately measured; remains a candidate |
| maintenance_records(unit_id) WHERE ended_at IS NULL | Find open maintenance for a unit | The maintenance table was empty; additional maintenance data is needed |

The availability and personal history queries used the candidate indexes for these parameters, reducing median latency. The monthly statistics plan did not use the added indexes, and no improvement was observed; differences from one round do not establish causality. Median insertion-probe latency increased, showing that read benefits also carry index maintenance costs.

Do not create a duplicate index on loans.reservation_id; the unique constraint already creates it. Actual index names used by the plans, SQL, parameters, returned row counts, timing samples and execution plans are retained in the results directory.

## Reproduction

First create a dedicated empty database whose name starts with dsc5003_a_benchmark. The script rebuilds its public schema and does not accept ordinary application database names.

```powershell
$env:DSC5003_BENCHMARK_DATABASE_URL='postgresql+psycopg://test_user:test_password@127.0.0.1:5432/dsc5003_a_benchmark'
& .venv/Scripts/python.exe benchmarks/verify_indexes.py
```

Raw records are in results/index-precheck/raw-timings.csv, summary.json and six *-plan.json files.

## Limitations

One synthetic dataset, one parameter set per query, warm caches and no hardware isolation; frontend and HTTP timings and comparisons across three scales are not included. These numbers cannot be presented directly as a general speedup for the final system. After D completes the final experiments, A will help explain execution plans, write costs and queries that did not improve.

Technical basis: [PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html), [Multicolumn Indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html), [Index Overview](https://www.postgresql.org/docs/current/indexes-intro.html). Accessed 2026-11-17.
