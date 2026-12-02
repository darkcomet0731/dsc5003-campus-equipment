# Database Design Notes

Date: 2026-12-02. Purpose: database design and implementation notes. The database, equipment management, authentication, reservations and lending, frontend pages and statistics modules have been integrated and passed their corresponding checks.

## 1. Design Basis

The user confirmed that the course is DSC5003. The business basis is the group's Campus Equipment Lending and Reservation System: Four-Person Work Allocation and Delivery Plan, especially pages 2, 3, 7 and 8. The business rules in that plan are design inputs for this project. The user-provided `DSC5003_1-2er.pdf` was also reviewed, using pages 9–11, 13, 19–20, 25 and 45–46 to check keys, relationships, participation constraints and design principles. The project follows Track 1: Database Application Development.

This document retains the original scope: seven tables, four reservation statuses, three physical unit statuses, an occupied interval upon successful reservation, and one physical unit per reservation.

This implementation retains BIGINT auto-increment primary keys, field lengths, STUDENT/ADMIN role values, email normalization, foreign-key deletion restrictions, and paired return time and operator fields. B confirmed the database, synchronous Session, locking rules, JWT Bearer and Argon2id; the frontend and statistics modules have been integrated under these conventions.

## 2. Why Seven Tables

| Table | Purpose | Reason for separation |
|---|---|---|
| users | Borrowers and operators | Store user details once and reference them from history |
| categories | Broad equipment categories | Maintain category information in one place |
| equipment_types | Type and model information | Reuse model information across physical units |
| equipment_units | Individual physical assets | Identify each unit using its own asset code |
| reservations | Planned use intervals | Keep planned time separate from actual borrowing |
| loans | Actual pickup and return | Create an actual loan only when pickup occurs |
| maintenance_records | Maintenance periods and reasons | Preserve repeated maintenance events as history |

loans does not duplicate unit_id because reservation_id already identifies the physical unit. If a redundant field is added for query performance in the future, its synchronization constraints and measured benefit must be explained; convenience alone is insufficient.

## 3. Preliminary Functional Dependency and Normalization Check

A functional dependency means that determining the value on the left determines the value on the right. The following relies on current business assumptions; it is not an automatic proof for any future feature.

| Table | Main functional dependencies |
|---|---|
| users | user_id -> name, email, password_hash, role; normalized email is another candidate key |
| categories | category_id -> name; name is another candidate key |
| equipment_types | type_id -> category_id, name, model, description |
| equipment_units | unit_id -> type_id, asset_code, location, status; asset_code is another candidate key |
| reservations | reservation_id -> borrower_id, unit_id, start_at, end_at, status, created_at |
| loans | loan_id -> reservation_id, picked_up_at, returned_at, pickup_operator_id, return_operator_id; reservation_id is another candidate key |
| maintenance_records | maintenance_id -> unit_id, operator_id, started_at, ended_at, reason |

Fields store single values, without comma-separated lists of physical units, satisfying this design's 1NF requirements. All current candidate keys are single fields, so no dependency on part of a composite candidate key exists. Type names, models and category names remain in their respective entity tables and are not duplicated in reservations. Under the functional dependencies above, the design aims to satisfy 3NF.

Reservation status overlaps semantically with the existence of loans and returned_at. This is a cross-table consistency issue and is not resolved simply by claiming 3NF. The original status field is retained for business-state filtering. Reservation statuses and loan records are updated in the same transaction, and rollback on failure has been verified by integration tests. The read-only consistency queries in this document can detect inconsistencies but do not prevent concurrency errors.

## 4. Responsibility for Constraints

| Rule | Database guarantee | Service responsibility |
|---|---|---|
| Unique email and asset code | UNIQUE; canonical-email CHECK | Normalize input and translate conflicts into API errors |
| Referenced records exist | Nine foreign keys | Check authorization separately |
| Allowed status values | CHECK | Validate legal status transitions |
| Reservation starts before it ends | NOT NULL and CHECK | Reject past creation times and require timezone-aware input |
| At most one loan per reservation | UNIQUE reservation_id | Allow pickup only in a valid state and interval |
| Return is not before pickup | CHECK | Use server time and update related records atomically |
| Return time and operator are paired | CHECK | Use the authenticated administrator |
| No overlapping active reservations | Not enforced by an ordinary CHECK | Use the shared predicate and recheck under the unit lock |
| At most one outstanding loan per unit | No direct cross-table constraint | Check under the unit lock in B's pickup transaction |
| Maintenance and unit status stay consistent | No direct cross-table constraint | Update the record and unit status in one transaction |

An ordinary CHECK is suitable for checking the current row and may pass when its value is NULL, which is why NOT NULL is also required. Cross-row rules cannot be implemented as ordinary CHECK constraints. [PostgreSQL Constraints Documentation](https://www.postgresql.org/docs/current/ddl-constraints.html)

## 5. Transaction Conventions Confirmed by A/B

Use READ COMMITTED. All writes affecting reservations or availability for the same physical unit first lock the corresponding equipment_units row, which always exists. To reduce deadlocks, services should follow the same order: physical unit row → related reservation or business record.

Reservation creation steps:

1. Start a transaction and validate the authenticated identity and input times.
2. Execute `SELECT unit_id FROM equipment_units WHERE unit_id = $1 FOR UPDATE` with bound parameters; return resource not found if the row does not exist.
3. After acquiring the lock, issue separate SQL to reread the unit status and overlapping reservations. Do not use cached results read before waiting for the lock.
4. Insert the reservation only if the status allows it and no conflict exists; release the lock after committing the transaction.

Overlap predicate: `existing.start_at < new.end_at AND existing.end_at > new.start_at`, considering only RESERVED / BORROWED reservations. Adjacent intervals are allowed; different physical units do not conflict at the same time.

Maintenance start, retirement, maintenance end, cancellation, checkout and return all follow the same unit-lock convention. Before maintenance or retirement, check that there is no unreturned loan and no reservation satisfying `RESERVED AND end_at > current_time`. Ending maintenance requires an open record and a unit still in MAINTENANCE, then atomically updates ended_at and ACTIVE. Ordinary unit-editing endpoints cannot bypass these steps by changing status directly.

PostgreSQL row locks remain until the transaction ends. Under READ COMMITTED, each SQL command can read data committed before that command begins, so acquiring the lock and rechecking after the lock are deliberately separate steps. [Row Locking](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS), [Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)

Equipment maintenance, retirement, reservation creation and lending workflows all use these locking conventions. Independent PostgreSQL sessions verified lock waits, rereading after locking, concurrent reservations and rollback on failure. get_db starts the outer request transaction; services only flush and do not call begin/commit separately.

## 6. History, Time and Status

- All foreign keys use RESTRICT; referenced data cannot be freely deleted. Physical units are retired through RETIRED, and maintenance history is retained.
- Type names and models display their current values. Historical reports requiring names as they were at the time would need versioning or snapshots; that scope is not included here.
- Times use TIMESTAMPTZ. UTC is recommended for server connections; the interface displays Asia/Shanghai. `+08:00` and `Z` representations of the same instant should be equivalent. [Date/Time Types](https://www.postgresql.org/docs/current/datatype-datetime.html)
- The service layer rejects past start times when creating reservations; imported historical demo data may contain past records.
- RESERVED reservations that have ended without checkout retain their status, while the interface displays "Checkout window has ended". No EXPIRED status is added automatically.
- Overdue is not stored as an additional status. Future reservations may remain while the previous loan is unreturned, but another checkout is blocked; the frontend needs to show a reminder.

## 7. Index Design and Evaluation

The schema.sql baseline contains only seven primary-key indexes and four unique-constraint indexes. indexes.sql provides four additional candidate query indexes, which were applied in a separate validation database; initialization does not add them automatically.

The four candidate indexes support personal history `(borrower_id, start_at DESC)`, active reservation interval queries starting with unit_id, equipment type filtering, and finding units with open maintenance records. Index effects are evaluated using actual SQL, data distribution and execution plans.

Index evaluation used a fixed random seed and 10,000 reservations. Raw CSV data, six execution plans, read/write costs and index space were saved. Availability and personal history queries used the candidate indexes for these parameters; monthly statistics did not improve. See docs/index-precheck.md and results/index-precheck/.

`loans.reservation_id` already has a unique index, so do not create a duplicate. Ordinary foreign-key columns do not automatically have query indexes; additions require separate evaluation. [Constraints and Indexes](https://www.postgresql.org/docs/current/ddl-constraints.html), [Multicolumn Indexes](https://www.postgresql.org/docs/current/indexes-multicolumn.html)

## 8. Validation Scope

The integrated version passed 122 SQLAlchemy/FastAPI tests covering login, role permissions, database constraints, API parameters and time boundaries, reservation creation and cancellation, checkout and return, statistics queries, concurrent reservations and maintenance, rechecking after locking, and rollback on write and commit failures. Tests used pg_stat_activity to observe actual row-lock waits.

Initialization from an empty database was verified. The real HTTP workflow completed login, unit creation, reservation, conflict rejection, checkout, return, cancellation and maintenance. See results/pytest-c.xml, results/b-concurrency.json, results/c-browser-smoke.json and results/submission-validation/http-smoke.json for validation records.

Statistics endpoints were reconciled with independent SQL, and all eight data consistency audits after the lending workflow reported zero violations. See results/submission-validation/stats-reconciliation.json and results/submission-validation/post-smoke-consistency.json.

## 9. Sources and Contributions

- Business basis: group discussion draft, 2026-11-16, initial seven-table design and R1–R6.
- Technical basis: official documentation linked in this document, accessed 2026-11-17.
- This package contains delivery materials developed with assistance; A should read, run and understand them.
