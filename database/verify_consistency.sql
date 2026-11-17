-- Read-only audit; all violation counts should be zero after initialization.

SELECT 'overlapping_active_reservations' AS check_name, count(*) AS violations
FROM reservations a
JOIN reservations b ON a.unit_id = b.unit_id AND a.reservation_id < b.reservation_id
WHERE a.status IN ('RESERVED', 'BORROWED')
  AND b.status IN ('RESERVED', 'BORROWED')
  AND a.start_at < b.end_at AND a.end_at > b.start_at

UNION ALL
SELECT 'multiple_unreturned_loans_per_unit', count(*)
FROM (
    SELECT r.unit_id
    FROM loans l JOIN reservations r ON r.reservation_id = l.reservation_id
    WHERE l.returned_at IS NULL
    GROUP BY r.unit_id HAVING count(*) > 1
) duplicates

UNION ALL
SELECT 'reservation_loan_state_mismatch', count(*)
FROM reservations r LEFT JOIN loans l ON l.reservation_id = r.reservation_id
WHERE (r.status IN ('BORROWED', 'RETURNED') AND l.loan_id IS NULL)
   OR (r.status IN ('RESERVED', 'CANCELLED') AND l.loan_id IS NOT NULL)
   OR (r.status = 'BORROWED' AND l.returned_at IS NOT NULL)
   OR (r.status = 'RETURNED' AND l.loan_id IS NOT NULL AND l.returned_at IS NULL)

UNION ALL
SELECT 'pickup_outside_reservation_window', count(*)
FROM loans l JOIN reservations r ON r.reservation_id = l.reservation_id
WHERE l.picked_up_at < r.start_at OR l.picked_up_at >= r.end_at

UNION ALL
SELECT 'non_student_borrower', count(*)
FROM reservations r JOIN users u ON u.user_id = r.borrower_id
WHERE u.role <> 'STUDENT'

UNION ALL
SELECT 'non_admin_operator', count(*)
FROM (
    SELECT l.loan_id AS record_id
    FROM loans l JOIN users u ON u.user_id = l.pickup_operator_id
    WHERE u.role <> 'ADMIN'
    UNION ALL
    SELECT l.loan_id
    FROM loans l JOIN users u ON u.user_id = l.return_operator_id
    WHERE u.role <> 'ADMIN'
    UNION ALL
    SELECT m.maintenance_id
    FROM maintenance_records m JOIN users u ON u.user_id = m.operator_id
    WHERE u.role <> 'ADMIN'
) invalid_operators

UNION ALL
SELECT 'maintenance_status_mismatch', count(*)
FROM equipment_units u
LEFT JOIN (
    SELECT unit_id, count(*) AS open_count
    FROM maintenance_records WHERE ended_at IS NULL GROUP BY unit_id
) m ON m.unit_id = u.unit_id
WHERE (u.status = 'MAINTENANCE' AND coalesce(m.open_count, 0) <> 1)
   OR (u.status <> 'MAINTENANCE' AND coalesce(m.open_count, 0) <> 0)

UNION ALL
SELECT 'unavailable_unit_has_live_commitment', count(*)
FROM equipment_units u
WHERE u.status IN ('MAINTENANCE', 'RETIRED')
  AND (
      EXISTS (
          SELECT 1 FROM reservations r
          WHERE r.unit_id = u.unit_id AND r.status = 'RESERVED'
            AND r.end_at > CURRENT_TIMESTAMP
      )
      OR EXISTS (
          SELECT 1 FROM reservations r JOIN loans l USING (reservation_id)
          WHERE r.unit_id = u.unit_id AND l.returned_at IS NULL
      )
  )
ORDER BY check_name;
