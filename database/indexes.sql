-- Optional candidate indexes for A/D evaluation.
BEGIN;
CREATE INDEX idx_reservations_borrower_start
    ON reservations (borrower_id, start_at DESC);
CREATE INDEX idx_reservations_unit_active_start
    ON reservations (unit_id, start_at) INCLUDE (end_at)
    WHERE status IN ('RESERVED', 'BORROWED');
CREATE INDEX idx_equipment_units_type
    ON equipment_units (type_id);
CREATE INDEX idx_maintenance_records_open_unit
    ON maintenance_records (unit_id) WHERE ended_at IS NULL;
COMMIT;
