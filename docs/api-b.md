# B: Authentication, Reservation and Lending API

Version 1.1.0, 2026-11-18. See `docs/openapi.json` for the complete machine-readable specification. After startup, use `/docs` to try the API. Paths do not use an `/api` prefix.

## Authentication and Common Conventions

`POST /auth/login`, JSON:

```json
{"email":"student.a@example.invalid","password":"StudentA_DSC5003!2026"}
```

Success 200:

```json
{"access_token":"<JWT>","token_type":"bearer","expires_in":3600}
```

Use `Authorization: Bearer <JWT>` for all subsequent business requests. Trim leading and trailing whitespace from email addresses and convert them to lowercase; passwords are case-sensitive. `GET /auth/me` returns `user_id,name,email,role`, without the password hash. See `docs/demo-accounts.json` for accounts and passwords. JWT uses the shared JWT_SECRET_KEY, HS256 and sub/iat/exp; the role is queried from the database on each request. Signing out clears the token on the frontend. This version has no refresh token or server-side logout endpoint; sign in again when the token expires.

Time inputs must use ISO 8601 with an offset, such as `2026-12-01T09:00:00+08:00` or the equivalent `2026-12-01T01:00:00Z`. The database uses TIMESTAMPTZ, and API responses may use UTC; the interface converts all times to Asia/Shanghai. Encode `+` in query parameters; using the client's params handles this automatically.

Reservation statuses: RESERVED, BORROWED, RETURNED, CANCELLED. Physical unit statuses: ACTIVE, MAINTENANCE, RETIRED. Overdue status is calculated through is_overdue, without an additional OVERDUE status. A successful reservation does not change the unit's ACTIVE status.

Common list fields are `items,total,page,page_size`. page starts at 1; page_size defaults to 20, with a maximum of 100. Pages beyond the last page return empty items. Reservation lists are ordered by start_at descending, then reservation_id descending.

## Endpoints and Permissions

| Method | Path | Access | Success |
|---|---|---|---|
| POST | /auth/login | No login required | 200 TokenRead |
| GET | /auth/me | Authenticated user | 200 UserRead |
| GET | /units/{id}/availability | Authenticated user | 200 AvailabilityRead |
| POST | /reservations | STUDENT | 201 ReservationRead |
| GET | /reservations/me | Authenticated user, own records only | 200 Page[ReservationRead] |
| POST | /reservations/{id}/cancel | Reservation owner | 200 ReservationRead |
| GET | /admin/reservations | ADMIN | 200 Page[ReservationRead] |
| POST | /admin/reservations/{id}/checkout | ADMIN | 200 ReservationRead |
| POST | /admin/reservations/{id}/return | ADMIN | 200 ReservationRead |

Cancellation, checkout and return require no request body. The server sets the operator and actual pickup/return time. Clients cannot supply, backfill or specify these fields. Administrators cannot create student reservations; use a student demo account to check the reservation workflow.

## Availability Queries

`GET /units/1/availability?start_at=2026-12-01T01%3A00%3A00Z&end_at=2026-12-01T02%3A00%3A00Z`

start_at and end_at are required, with start_at < end_at. Historical intervals can be queried, but the start time must be checked again when creating a reservation. Available example:

```json
{
  "unit_id":1,"status":"ACTIVE",
  "start_at":"2026-12-01T01:00:00Z","end_at":"2026-12-01T02:00:00Z",
  "available":true,"reason_code":null,"has_unreturned_loan":false,"occupied":[]
}
```

When a conflict exists, available=false and reason_code=SLOT_CONFLICT. occupied contains only the original start_at, end_at and status of intervals overlapping the requested interval, ordered by time ascending. Intervals are not clipped, and no user information or other users' reservation IDs are returned. During maintenance or retirement, reason_code=UNIT_UNAVAILABLE.

`has_unreturned_loan=true` is a reminder and does not directly mean future reservations are unavailable. Future reservations may remain after the original reservation ends, but the next checkout is blocked until the unit is returned. Availability queries provide guidance; the creation result is final.

## Creation and Lists

`POST /reservations`:

```json
{"unit_id":1,"start_at":"2026-12-01T01:00:00Z","end_at":"2026-12-01T02:00:00Z"}
```

Example data for a successful 201 response (use the IDs in the actual response):

```json
{
  "reservation_id":8,"borrower_id":1,
  "borrower_name":"Demo Student A","borrower_email":"student.a@example.invalid",
  "unit_id":1,"asset_code":"DEMO-CAM-001","location":"Teaching Building A101",
  "type_id":1,"type_name":"Teaching Camera","model":"DEMO-CAM-01",
  "start_at":"2026-12-01T01:00:00Z","end_at":"2026-12-01T02:00:00Z",
  "status":"RESERVED","created_at":"2026-11-18T12:00:00Z",
  "loan":null,"is_overdue":false
}
```

Only unit_id, start_at and end_at are accepted; extra fields such as borrower_id or status return 422. The start time must not precede the database time after the unit lock is acquired. For the same physical unit, check only RESERVED/BORROWED reservations using `existing.start_at < new.end_at AND existing.end_at > new.start_at`; adjacent endpoints are allowed.

`GET /reservations/me?status=RESERVED&page=1&page_size=20` returns the user's own reservations and actual borrowing history. borrower_id cannot be used to query another user.

`GET /admin/reservations?status=BORROWED&borrower_id=1&unit_id=1&page=1&page_size=20`: status, borrower_id and unit_id are optional filters combined with AND.

## State Transitions

- `POST /reservations/8/cancel`: the owner may cancel a RESERVED reservation when the current database time < end_at. Set CANCELLED and release the occupied interval.
- `POST /admin/reservations/8/checkout`: requires RESERVED, ACTIVE, no open maintenance, start_at <= current time < end_at, and no unreturned loan for the unit. Create the loan and set BORROWED atomically.
- `POST /admin/reservations/8/return`: requires BORROWED and exactly one unreturned loan. Update returned_at, return_operator_id and RETURNED atomically. Overdue loans may also be returned.

After checkout or return, the response remains ReservationRead, with loan as follows:

```json
{
  "loan_id":4,"reservation_id":8,
  "picked_up_at":"2026-12-01T01:05:00Z","returned_at":null,
  "pickup_operator_id":3,"return_operator_id":null
}
```

After return, returned_at and return_operator_id are both non-null. Repeated operations, checkout after cancellation and return before checkout all return 409 without creating duplicate records.

## Error Contract

Errors return at least `code,message`. For example, HTTP 409:

```json
{"code":"SLOT_CONFLICT","message":"This time slot is already reserved"}
```

| HTTP | code | Meaning |
|---|---|---|
| 401 | UNAUTHORIZED / INVALID_TOKEN / INVALID_CREDENTIALS | Missing login, expired/invalid token, or incorrect email or password |
| 403 | FORBIDDEN | Role or reservation ownership does not allow the operation |
| 404 | UNIT_NOT_FOUND / RESERVATION_NOT_FOUND | Unit or reservation does not exist |
| 409 | SLOT_CONFLICT | Time slot is occupied |
| 409 | UNIT_UNAVAILABLE | Unit is under maintenance or retired |
| 409 | INVALID_RESERVATION_STATE | Invalid state transition or repeated operation |
| 409 | CANCELLATION_WINDOW_CLOSED | Reservation end time has been reached; cancellation is unavailable |
| 409 | CHECKOUT_WINDOW_CLOSED | Reservation has not started or has ended; checkout is unavailable |
| 409 | UNIT_HAS_UNRETURNED_LOAN | Previous loan has not been returned |
| 409 | STATE_INCONSISTENT | Inconsistent reservation, loan or maintenance data detected |
| 409 | RETRY_REQUIRED | Database lock wait or statement timeout; refresh and retry |
| 422 | START_IN_PAST / INVALID_TIME_RANGE / VALIDATION_ERROR | Past start time, invalid interval or parameter validation failure |
| 500 | INTERNAL_ERROR | Unexpected exception; the entire transaction is rolled back |
| 503 | DATABASE_UNAVAILABLE | Database connection or service is unavailable |

VALIDATION_ERROR also returns `errors:[{loc,message,type}]`, which can be mapped to form fields; inputs such as passwords are not echoed. A 401 response also includes WWW-Authenticate: Bearer. Application responses include X-Request-ID, which can be used to locate access logs when reproducing an error.

## Browser Integration

By default, `http://localhost:5173` and `http://127.0.0.1:5173` are allowed. Configure other frontend addresses through the CORS_ORIGINS JSON array in backend/.env. Use the Bearer header; cookie-based login is not required. Do not place JWT_SECRET_KEY in the frontend.
