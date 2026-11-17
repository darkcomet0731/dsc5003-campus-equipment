-- Session-local prepared queries for A/B/D.

-- Q1: Available units in [start, end).
PREPARE a_available_units(TIMESTAMPTZ, TIMESTAMPTZ, INTEGER, INTEGER) AS
SELECT u.unit_id, u.asset_code, u.location, t.name AS type_name, t.model
FROM equipment_units u
JOIN equipment_types t ON t.type_id=u.type_id
WHERE u.status='ACTIVE' AND $1 < $2
  AND NOT EXISTS (
      SELECT 1 FROM reservations r
      WHERE r.unit_id=u.unit_id AND r.status IN ('RESERVED','BORROWED')
        AND r.start_at < $2 AND r.end_at > $1
  )
ORDER BY u.unit_id LIMIT $3 OFFSET $4;

-- Q2: Student reservation history.
PREPARE a_student_history(BIGINT, INTEGER, INTEGER) AS
SELECT r.reservation_id, r.start_at, r.end_at, r.status,
       u.asset_code, t.name AS type_name, t.model, l.picked_up_at, l.returned_at
FROM reservations r
JOIN equipment_units u ON u.unit_id=r.unit_id
JOIN equipment_types t ON t.type_id=u.type_id
LEFT JOIN loans l ON l.reservation_id=r.reservation_id
WHERE r.borrower_id=$1
ORDER BY r.start_at DESC, r.reservation_id DESC LIMIT $2 OFFSET $3;

-- Q3: Overdue loans at as_of.
PREPARE a_overdue(TIMESTAMPTZ) AS
SELECT r.reservation_id, usr.name AS borrower_name, usr.email,
       u.asset_code, u.location, r.end_at, l.picked_up_at,
       $1-r.end_at AS overdue_duration
FROM loans l
JOIN reservations r ON r.reservation_id=l.reservation_id
JOIN users usr ON usr.user_id=r.borrower_id
JOIN equipment_units u ON u.unit_id=r.unit_id
WHERE r.status='BORROWED' AND l.returned_at IS NULL AND r.end_at < $1
ORDER BY r.end_at, r.reservation_id;
