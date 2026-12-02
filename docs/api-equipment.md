# Equipment API v1.0

Example base URL: `http://127.0.0.1:8000`. Interactive documentation: `/docs`; see openapi.json in this directory for the complete machine-readable specification.

Apart from `/health` and login, the queries below also require JWT. Use `Authorization: Bearer <access_token>`. IDs use JSON integers, and times are returned in ISO 8601 with a timezone.

## 1. Paths, Permissions and Responses

| Method and path | Access | Success response |
|---|---|---|
| GET /equipment-types | Student or administrator | 200 - Paginated equipment types |
| GET /units | Student or administrator | 200 - Paginated equipment units |
| GET /units/{id} | Student or administrator | 200 - Unit details |
| POST /admin/equipment-types | Administrator | 201 - Created type |
| PATCH /admin/equipment-types/{id} | Administrator | 200 - Updated type |
| POST /admin/units | Administrator | 201 - Created unit |
| PATCH /admin/units/{id} | Administrator | 200 - Updated or retired unit |
| POST /admin/units/{id}/maintenance | Administrator | 201 - New maintenance record |
| POST /admin/maintenance/{id}/close | Administrator | 200 - Closed maintenance record |

## 2. List Parameters and Response Fields

`GET /equipment-types`: optional category_id, page (default 1) and page_size (default 20, maximum 100).

`GET /units`: optional type_id, location, status, start_at, end_at, page and page_size. location uses case-insensitive literal substring matching; `%` and `_` are not treated as caller-supplied wildcards. status is ACTIVE / MAINTENANCE / RETIRED.

start_at/end_at must be supplied together, include a timezone, and satisfy start_at < end_at. With time parameters, only ACTIVE units without overlapping RESERVED/BORROWED intervals are returned. Past intervals can be queried; B's creation endpoint checks that new reservations do not start in the past.

All lists use:

```json
{"items": [], "total": 0, "page": 1, "page_size": 20}
```

Type object fields: type_id, category_id, category_name, name, model, description.

Unit object fields: unit_id, type_id, type_name, model, category_id, category_name, asset_code, location, status, has_unreturned_loan. has_unreturned_loan indicates an outstanding loan. Future intervals may still appear available, but B checks checkout restrictions again.

## 3. Write Request Examples

The IDs below are examples; use the actual IDs from the type list or creation response.

Create a type:

```json
{"category_id":1,"name":"Teaching Camera","model":"CLASS-CAM","description":"Course demonstration equipment"}
```

Type PATCH supports category_id, name, model and description. Set description to null to clear it; other fields cannot be null, and empty requests are rejected.

Create a unit:

```json
{"type_id":1,"asset_code":"CLASS-CAM-010","location":"A101","status":"ACTIVE"}
```

Unit PATCH supports type_id, asset_code and location. Use `{"status":"RETIRED"}` to retire a unit. PATCH cannot set ACTIVE or MAINTENANCE.

Start maintenance request:

```json
{"reason":"Lens inspection"}
```

Maintenance response fields: maintenance_id, unit_id, operator_id, started_at, ended_at, reason. ended_at is null at the start. The close endpoint requires no request body and returns the same record with ended_at set.

All writes reject extra fields; for example, supplying a fabricated operator_id returns 422. The operator is determined by the authenticated identity.

## 4. Error Contract

```json
{"code":"UNIT_HAS_ACTIVE_RESERVATION","message":"The unit still has reservations that have not ended. Handle them first"}
```

| HTTP | Common code | Meaning |
|---|---|---|
| 401 | UNAUTHORIZED / INVALID_TOKEN / INVALID_CREDENTIALS | Missing login, invalid token or incorrect credentials |
| 403 | FORBIDDEN | Student attempted an administrator operation |
| 404 | UNIT_NOT_FOUND / TYPE_NOT_FOUND / CATEGORY_NOT_FOUND / MAINTENANCE_NOT_FOUND | Referenced resource does not exist |
| 409 | UNIQUE_CONFLICT | Duplicate asset code or another unique value |
| 409 | UNIT_HAS_ACTIVE_RESERVATION | An unexpired reservation blocks maintenance or retirement |
| 409 | UNIT_HAS_UNRETURNED_LOAN | An outstanding loan blocks maintenance or retirement |
| 409 | ALREADY_IN_MAINTENANCE / MAINTENANCE_ALREADY_CLOSED | Repeated maintenance operation |
| 409 | UNIT_IN_MAINTENANCE / UNIT_RETIRED | Current unit status does not allow this operation |
| 409 | STATE_INCONSISTENT / RETRY_REQUIRED | Inconsistent state or a retryable lock/transaction failure |
| 422 | VALIDATION_ERROR / INVALID_TIME_RANGE / DATA_CONSTRAINT | Invalid input, interval or integrity constraint |
| 503 | DATABASE_UNAVAILABLE | Database connection or execution is unavailable |
| 500 | INTERNAL_ERROR | Unexpected failure; the transaction is rolled back |

VALIDATION_ERROR may also return an errors list containing loc, message and type. Input passwords, tokens and raw database errors are not returned.
## Administrator form lookups

- `GET /admin/equipment-categories?page=1&page_size=20` returns a paginated list of existing `category_id` and `name` pairs.
- `GET /admin/units/{id}/maintenance/current` returns the open maintenance record for an existing unit, or JSON `null` when none is open. An unknown asset ID returns `404 UNIT_NOT_FOUND`. Use the returned `maintenance_id` to close the record.

Both lookups require an administrator bearer token.
