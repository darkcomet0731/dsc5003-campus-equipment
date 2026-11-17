-- Run once after schema.sql; demo credentials are in docs/demo-accounts.json.

BEGIN;
SET LOCAL search_path = public;
SET LOCAL TIME ZONE 'UTC';

DO $$
DECLARE
    anchor_at TIMESTAMPTZ := CURRENT_TIMESTAMP;
    student_a BIGINT;
    student_b BIGINT;
    admin_user BIGINT;
    image_category BIGINT;
    audio_category BIGINT;
    camera_type BIGINT;
    recorder_type BIGINT;
    camera_a BIGINT;
    camera_b BIGINT;
    camera_c BIGINT;
    camera_d BIGINT;
    recorder_a BIGINT;
    recorder_b BIGINT;
    returned_reservation BIGINT;
    borrowed_reservation BIGINT;
    overdue_reservation BIGINT;
BEGIN
    INSERT INTO users (name, email, password_hash, role)
        VALUES ('演示学生甲', 'student.a@example.invalid', '$argon2id$v=19$m=65536,t=3,p=4$1e+tEO0GLks9/GrUSmVyIA$JZHsXz6/zi0fceM8PRYqlQ1BPGJsh7wqAlOsx1XRU4E', 'STUDENT')
        RETURNING user_id INTO student_a;
    INSERT INTO users (name, email, password_hash, role)
        VALUES ('演示学生乙', 'student.b@example.invalid', '$argon2id$v=19$m=65536,t=3,p=4$+Ew9xNp7eh732tRP83ZLDA$SHGDtyFlDSdcbaXtdZe4ByHwBQabgBBQSwqlYWqQt+I', 'STUDENT')
        RETURNING user_id INTO student_b;
    INSERT INTO users (name, email, password_hash, role)
        VALUES ('演示管理员', 'admin@example.invalid', '$argon2id$v=19$m=65536,t=3,p=4$IKjhbFkwhstl6AJJo+JCqA$gK9pgl4g3rW9p/cDlxz4Ab5n2eGKhoXKnmNwdAPC91c', 'ADMIN')
        RETURNING user_id INTO admin_user;

    INSERT INTO categories (name) VALUES ('影像设备') RETURNING category_id INTO image_category;
    INSERT INTO categories (name) VALUES ('音频设备') RETURNING category_id INTO audio_category;
    INSERT INTO equipment_types (category_id, name, model, description)
        VALUES (image_category, '教学相机', 'DEMO-CAM-01', '虚构型号，仅供课程演示')
        RETURNING type_id INTO camera_type;
    INSERT INTO equipment_types (category_id, name, model, description)
        VALUES (audio_category, '便携录音机', 'DEMO-REC-01', '虚构型号，仅供课程演示')
        RETURNING type_id INTO recorder_type;

    INSERT INTO equipment_units (type_id, asset_code, location)
        VALUES (camera_type, 'DEMO-CAM-001', '教学楼 A101') RETURNING unit_id INTO camera_a;
    INSERT INTO equipment_units (type_id, asset_code, location)
        VALUES (camera_type, 'DEMO-CAM-002', '教学楼 A101') RETURNING unit_id INTO camera_b;
    INSERT INTO equipment_units (type_id, asset_code, location)
        VALUES (camera_type, 'DEMO-CAM-003', '教学楼 A101') RETURNING unit_id INTO camera_c;
    INSERT INTO equipment_units (type_id, asset_code, location, status)
        VALUES (camera_type, 'DEMO-CAM-004', '设备室 B201', 'RETIRED') RETURNING unit_id INTO camera_d;
    INSERT INTO equipment_units (type_id, asset_code, location, status)
        VALUES (recorder_type, 'DEMO-REC-001', '设备室 B201', 'MAINTENANCE') RETURNING unit_id INTO recorder_a;
    INSERT INTO equipment_units (type_id, asset_code, location)
        VALUES (recorder_type, 'DEMO-REC-002', '设备室 B201') RETURNING unit_id INTO recorder_b;

    -- Adjacent [start, end) intervals do not overlap.
    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, created_at)
        VALUES (student_a, camera_a, anchor_at + INTERVAL '1 day', anchor_at + INTERVAL '1 day 1 hour', anchor_at);
    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, created_at)
        VALUES (student_b, camera_a, anchor_at + INTERVAL '1 day 1 hour', anchor_at + INTERVAL '1 day 2 hours', anchor_at);

    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, status, created_at)
        VALUES (student_a, camera_a, anchor_at - INTERVAL '3 days', anchor_at - INTERVAL '2 days 23 hours',
                'RETURNED', anchor_at - INTERVAL '4 days')
        RETURNING reservation_id INTO returned_reservation;
    INSERT INTO loans (reservation_id, picked_up_at, returned_at, pickup_operator_id, return_operator_id)
        VALUES (returned_reservation, anchor_at - INTERVAL '3 days' + INTERVAL '5 minutes',
                anchor_at - INTERVAL '2 days 23 hours' - INTERVAL '5 minutes', admin_user, admin_user);

    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, status, created_at)
        VALUES (student_b, camera_b, anchor_at - INTERVAL '30 minutes', anchor_at + INTERVAL '2 hours',
                'BORROWED', anchor_at - INTERVAL '1 day')
        RETURNING reservation_id INTO borrowed_reservation;
    INSERT INTO loans (reservation_id, picked_up_at, pickup_operator_id)
        VALUES (borrowed_reservation, anchor_at - INTERVAL '20 minutes', admin_user);

    -- Overdue is derived; status remains BORROWED.
    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, status, created_at)
        VALUES (student_a, camera_c, anchor_at - INTERVAL '1 day', anchor_at - INTERVAL '22 hours',
                'BORROWED', anchor_at - INTERVAL '2 days')
        RETURNING reservation_id INTO overdue_reservation;
    INSERT INTO loans (reservation_id, picked_up_at, pickup_operator_id)
        VALUES (overdue_reservation, anchor_at - INTERVAL '1 day' + INTERVAL '10 minutes', admin_user);

    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, status, created_at)
        VALUES (student_b, recorder_b, anchor_at + INTERVAL '2 days', anchor_at + INTERVAL '2 days 1 hour',
                'CANCELLED', anchor_at);
    INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, created_at)
        VALUES (student_a, recorder_b, anchor_at + INTERVAL '2 days', anchor_at + INTERVAL '2 days 1 hour', anchor_at);

    INSERT INTO maintenance_records (unit_id, operator_id, started_at, ended_at, reason)
        VALUES (recorder_b, admin_user, anchor_at - INTERVAL '6 days', anchor_at - INTERVAL '5 days', '例行检查已完成');
    INSERT INTO maintenance_records (unit_id, operator_id, started_at, reason)
        VALUES (recorder_a, admin_user, anchor_at - INTERVAL '1 hour', '录音接口检查');
END $$;

COMMIT;
