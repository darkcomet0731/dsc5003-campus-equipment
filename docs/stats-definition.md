# Statistics Definitions and Evaluation Notes

> Author: D | Date: 2026-12-02


## 0. Field Verification Record (2026-11-18, Based on information_schema Queries in the dsc5003 Database)

- reservations.status values: RESERVED / BORROWED / RETURNED / CANCELLED (4 rows checked)
- equipment_units.status values: ACTIVE / MAINTENANCE / RETIRED (3 rows checked)
- All time fields use timestamp with time zone:
  - reservations: start_at, end_at, created_at
  - loans: picked_up_at, returned_at (returned_at is nullable and is NULL before return)

## 1. Data Generation (D3)

- Generator: scripts/generate_data.py; configuration: scripts/data_config.yaml
- Benchmark database: dsc5003_bench (separate from development database dsc5003 and test database dsc5003_a_test)
- Small scale: 100 users / 20 physical units / 9 types / 1000 reservations / 767 loans / 1 unit under maintenance
- Consistency self-check: overlapping intervals=0, BORROWED without an open loan=0, return before pickup=0 (all passed)
- Repeatability check: seed=42; two generation runs produced identical output
- ⚠️ The actual overdue sample contains 147 records (about 14.7% of all reservations, above the nominal overdue_ratio
  in the configuration). This is accepted; D2 overdue reconciliation and Q3 query tests use 147 as the baseline value.

## 2. Metric SQL (Final)

-- Q4a Monthly reservation counts (months based on Beijing time, resolving Q1)
SELECT date_trunc('month', r.start_at AT TIME ZONE 'Asia/Shanghai') AS month,
       count(*) AS reservation_count
FROM reservations r
WHERE r.status <> 'CANCELLED'
  AND r.start_at >= :from_ts AND r.start_at < :to_ts
GROUP BY 1 ORDER BY 1;

-- Q4b Popular equipment types (by actual pickup time picked_up_at)
SELECT et.name AS type_name, count(l.loan_id) AS loan_count
FROM loans l
JOIN reservations r ON r.reservation_id = l.reservation_id
JOIN equipment_units e ON e.unit_id = r.unit_id
JOIN equipment_types et ON et.type_id = e.type_id
WHERE l.picked_up_at >= :from_ts AND l.picked_up_at < :to_ts
GROUP BY et.name
ORDER BY loan_count DESC
LIMIT :top_n;

-- Q3 Currently overdue (calculated in real time, not stored)
SELECT r.reservation_id, u.name AS borrower_name, e.asset_code,
       et.name AS type_name, e.location, r.end_at,
       (:as_of - r.end_at) AS overdue_duration
FROM loans l
JOIN reservations r ON r.reservation_id = l.reservation_id
JOIN users u ON u.user_id = r.borrower_id
JOIN equipment_units e ON e.unit_id = r.unit_id
JOIN equipment_types et ON et.type_id = e.type_id
WHERE r.status = 'BORROWED'
  AND l.returned_at IS NULL
  AND r.end_at < :as_of
ORDER BY overdue_duration DESC;

## 3. Environment and Reproduction Steps

- Windows / PostgreSQL 18.6 / Python (.venv version)
- Create database: CREATE DATABASE dsc5003_bench OWNER dsc5003_app;
- Create tables: psql -f database/schema.sql
- Generate: after setting $env:DSC5003_DATA_DATABASE_URL='postgresql://...'
    python scripts/generate_data.py --profile small --reset
- Output: results/stats/data-profile-small.json
