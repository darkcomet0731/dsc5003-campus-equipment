# -*- coding: utf-8 -*-
"""D3 数据生成器 —— 校园设备借用与预约系统

用法（在交付包根目录，使用虚拟环境）:
    & .venv/Scripts/python.exe scripts/generate_data.py --profile small --reset

建议对专门的基准库执行（不要污染开发/演示库）:
    先建库: CREATE DATABASE dsc5003_bench OWNER dsc5003_app;
    PowerShell: $env:DSC5003_DATA_DATABASE_URL='postgresql+psycopg://dsc5003_app:密码@127.0.0.1:5432/dsc5003_bench'
    并先用 database/schema.sql 在该库建表，再运行本脚本。

依赖: psycopg(3) / PyYAML / argon2-cffi —— 均在 backend/requirements.lock 中
运行前核对（对照 docs/data-dictionary.md 与 backend/app/models/）:
    1) 状态枚举大小写: RESERVED/BORROWED/RETURNED/CANCELLED、ACTIVE/MAINTENANCE/RETIRED
       （2026-11 实库核对结果，若代码里有改动请同步）
    2) users.role 的写法: ADMIN / STUDENT
    3) 字段拼写与 data-dictionary.md 一致
"""

import argparse
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg
import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(__file__).resolve().parent / "data_config.yaml"
OUTPUT_DIR = ROOT / "results" / "stats"

# 清库顺序：先子表后父表
TABLES_ORDER = [
    "maintenance_records", "loans", "reservations",
    "equipment_units", "equipment_types", "categories", "users",
]


def load_env_url() -> str:
    """优先取环境变量 DSC5003_DATA_DATABASE_URL，其次解析 backend/.env 的 DATABASE_URL。"""
    url = os.environ.get("DSC5003_DATA_DATABASE_URL")
    if url:
        return url.replace("postgresql+psycopg://", "postgresql://")
    env_file = ROOT / "backend" / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip()
                # 转成 psycopg 可直接使用的 DSN
                return url.replace("postgresql+psycopg://", "postgresql://")
    raise SystemExit("未找到数据库地址：设置 DSC5003_DATA_DATABASE_URL 或检查 backend/.env")


def build_data(cfg: dict, profile: dict, rng: random.Random):
    """按配置生成全部行数据（纯内存，不触碰数据库）。"""
    tz = timezone.utc
    win = [datetime.fromisoformat(t) for t in cfg["time_range"]]
    lo, hi = win[0].astimezone(tz), win[1].astimezone(tz)
    now = datetime.now(tz)

    # ---- 1. 演示账号（密码统一 demo123，Argon2id）----
    from argon2 import PasswordHasher
    ph = PasswordHasher()
    pw_hash = ph.hash("demo123")
    users = []          # (name, email, role, password_hash)
    user_ids = []       # 生成后回填的真实 id
    for acc in cfg["demo_accounts"]:
        users.append((acc["name"], acc["email"], acc["role"], pw_hash))
    n_normal = profile["users"] - len(cfg["demo_accounts"])
    for i in range(n_normal):
        users.append((f"学生{i:05d}", f"s{i:05d}@example.edu", "STUDENT", pw_hash))
    admin_idx = [0]                       # demo 管理员在 users 里的位置
    staff_ids = []                        # 可充当办理人的用户

    # ---- 2. 类别 / 类型 / 实物 ----
    categories = [c["name"] for c in cfg["categories"]]
    types = []                            # (category_idx, name, model, description)
    for c in cfg["categories"]:
        for t in c["types"]:
            types.append((c["name"], t, f"{t}-2025型", f"用于{c['name']}借用"))
    units = []                            # (type_name, asset_code, location, status)
    n_maint = int(profile["units"] * cfg["maintenance_ratio"])
    maint_positions = set(rng.sample(range(profile["units"]), n_maint)) if n_maint else set()
    for i in range(profile["units"]):
        cat, tname, model, _ = rng.choice(types)
        status = "MAINTENANCE" if i in maint_positions else "ACTIVE"
        units.append((tname, f"AST-{i:05d}", rng.choice(cfg["locations"]), status))

    # ---- 3. 预约 + 借用记录（保证同实物无重叠）----
    unit_busy = {}                        # unit 序号 -> [(start, end)]，含所有未取消预约
    reservations = []                     # (borrower_i, unit_i, start, end, status)
    loans = []                            # (res_seq, picked_up_at, returned_at|None, operator_i)

    n_overdue_target = int(profile["reservations"] * cfg["status_mix"]["borrowed"] * cfg["overdue_ratio"])
    n_overdue = 0
    made = 0
    attempts = 0
    while made < profile["reservations"]:
        attempts += 1
        if attempts > profile["reservations"] * 50:
            break  # 防死循环
        unit_i = rng.randrange(profile["units"])
        if units[unit_i][3] != "ACTIVE":
            continue  # 维护中的实物不生成预约（R6）
        start = lo + timedelta(seconds=rng.randrange(int((hi - lo).total_seconds()) - 8 * 3600))
        end = start + timedelta(hours=rng.choice([1, 2, 3, 4, 6, 8]))
        busy = unit_busy.setdefault(unit_i, [])
        if any(s < end and e > start for (s, e) in busy):
            continue  # 与未取消预约重叠，重抽（R2/R3）

        r = rng.random()
        acc = 0.0
        status = "RESERVED"
        for key, ratio in cfg["status_mix"].items():
            acc += ratio
            if r <= acc:
                status = key.upper()
                break
        if status == "BORROWED" and n_overdue < n_overdue_target and end < now:
            status = "BORROWED"
            n_overdue += 1

        borrower_i = rng.randrange(profile["users"])
        res_seq = len(reservations)
        reservations.append((borrower_i, unit_i, start, end, status))
        busy.append((start, end))

        if status in ("BORROWED", "RETURNED"):
            pickup = start + timedelta(minutes=rng.randint(0, 30))
            pickup = min(pickup, end)
            returned = None
            if status == "RETURNED":
                returned = pickup + timedelta(hours=rng.randint(1, 6))
                returned = min(returned, end + timedelta(hours=2))
            loans.append((res_seq, pickup, returned, rng.choice(admin_idx)))
        made += 1

    # ---- 4. 维护记录 ----
    maintenance = []                      # (unit_i, operator_i, started_at, ended_at|None, reason)
    for i, u in enumerate(units):
        if u[3] == "MAINTENANCE":
            maintenance.append((i, rng.choice(admin_idx),
                                now - timedelta(days=rng.randint(1, 10)), None,
                                rng.choice(["镜头故障送修", "定期保养", "配件更换"])))

    return users, categories, types, units, reservations, loans, maintenance


def operational_history(users, reservations, loans, as_of):
    """Keep the published workload's slots and derive a feasible handoff history."""
    students = [i for i, user in enumerate(users) if user[2] == "STUDENT"]
    fixed = list(reservations)
    for i, (borrower, unit, start, end, status) in enumerate(fixed):
        if users[borrower][2] != "STUDENT":
            borrower = students[i % len(students)]
        fixed[i] = (borrower, unit, start, end, status)

    latest_pickup = {}
    for seq, pickup, _, _ in loans:
        if pickup <= as_of:
            unit = fixed[seq][1]
            latest_pickup[unit] = max(latest_pickup.get(unit, pickup), pickup)

    actual = []
    for seq, pickup, returned, operator in loans:
        borrower, unit, start, end, status = fixed[seq]
        if pickup > as_of:
            fixed[seq] = (borrower, unit, start, end, "RESERVED")
            continue
        if returned is None and pickup == latest_pickup[unit]:
            actual.append((seq, pickup, None, operator))
            continue
        # A completed handoff ends before any following non-overlapping slot.
        returned = min(returned or end, end, as_of)
        fixed[seq] = (borrower, unit, start, end, "RETURNED")
        actual.append((seq, pickup, returned, operator))
    return fixed, actual


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True, choices=["small", "medium", "large"])
    ap.add_argument("--operational", action="store_true",
                    help="Generate a feasible lending history and run all eight operational audit rules")
    ap.add_argument("--reset", action="store_true", help="先清空各表再生成（RESTART IDENTITY CASCADE）")
    args = ap.parse_args()
    if args.reset and not os.environ.get("DSC5003_DATA_DATABASE_URL"):
        ap.error("--reset requires DSC5003_DATA_DATABASE_URL pointing to a disposable statistics database")

    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    profile = cfg["profiles"][args.profile]
    rng = random.Random(cfg["seed"])          # 固定种子：重跑结果一致

    (users, categories, types, units,
     reservations, loans, maintenance) = build_data(cfg, profile, rng)
    if args.operational:
        reservations, loans = operational_history(users, reservations, loans, datetime.now(timezone.utc))

    dsn = load_env_url()
    with psycopg.connect(dsn) as conn:
        cur = conn.cursor()

        if args.reset:
            for t in TABLES_ORDER:
                cur.execute(f"TRUNCATE TABLE {t} RESTART IDENTITY CASCADE")

        # ---- 写入并回收真实 id ----
        user_ids = []
        for name, email, role, pw in users:
            cur.execute("INSERT INTO users (name, email, password_hash, role) "
                        "VALUES (%s, %s, %s, %s) RETURNING user_id", (name, email, pw, role))
            user_ids.append(cur.fetchone()[0])

        cat_ids = {}
        for cname in categories:
            cur.execute("INSERT INTO categories (name) VALUES (%s) RETURNING category_id", (cname,))
            cat_ids[cname] = cur.fetchone()[0]

        type_ids = []
        for cname, tname, model, desc in types:
            cur.execute("INSERT INTO equipment_types (category_id, name, model, description) "
                        "VALUES (%s, %s, %s, %s) RETURNING type_id",
                        (cat_ids[cname], tname, model, desc))
            type_ids.append((tname, cur.fetchone()[0]))
        type_map = dict(type_ids)

        unit_ids = []
        for tname, code, loc, status in units:
            cur.execute("INSERT INTO equipment_units (type_id, asset_code, location, status) "
                        "VALUES (%s, %s, %s, %s) RETURNING unit_id",
                        (type_map[tname], code, loc, status))
            unit_ids.append(cur.fetchone()[0])

        res_ids = []
        for b_i, u_i, start, end, status in reservations:
            cur.execute("INSERT INTO reservations (borrower_id, unit_id, start_at, end_at, status, created_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING reservation_id",
                        (user_ids[b_i], unit_ids[u_i], start, end, status, start - timedelta(days=1)))
            res_ids.append(cur.fetchone()[0])

        loan_rows = 0
        for res_seq, pickup, returned, op_i in loans:
            cur.execute("INSERT INTO loans (reservation_id, picked_up_at, returned_at, "
                        "pickup_operator_id, return_operator_id) VALUES (%s, %s, %s, %s, %s)",
                        (res_ids[res_seq], pickup, returned,
                         user_ids[op_i], user_ids[op_i] if returned else None))
            loan_rows += 1

        for u_i, op_i, started, ended, reason in maintenance:
            cur.execute("INSERT INTO maintenance_records (unit_id, operator_id, started_at, ended_at, reason) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (unit_ids[u_i], user_ids[op_i], started, ended, reason))

        # ---- 内置一致性检查（外键由库保证，这里查业务规则）----
        cur.execute("""
            SELECT count(*) FROM reservations a
            WHERE a.status IN ('RESERVED','BORROWED')
              AND EXISTS (SELECT 1 FROM reservations b
                          WHERE b.unit_id = a.unit_id AND b.reservation_id <> a.reservation_id
                            AND b.status IN ('RESERVED','BORROWED')
                            AND b.start_at < a.end_at AND b.end_at > a.start_at)
        """)
        overlap = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM reservations r WHERE r.status = 'BORROWED' "
                    "AND NOT EXISTS (SELECT 1 FROM loans l WHERE l.reservation_id = r.reservation_id "
                    "AND l.returned_at IS NULL)")
        borrowed_no_open_loan = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM loans l WHERE l.returned_at IS NOT NULL "
                    "AND l.returned_at < l.picked_up_at")
        bad_return = cur.fetchone()[0]

        if overlap or borrowed_no_open_loan or bad_return:
            conn.rollback()
            raise SystemExit(f"一致性检查未通过：重叠={overlap}, BORROWED缺开放借用={borrowed_no_open_loan}, "
                             f"归还早于领取={bad_return}")
        if args.operational:
            cur.execute((ROOT / "database/verify_consistency.sql").read_text(encoding="utf-8"))
            operational_checks = dict(cur.fetchall())
            if any(operational_checks.values()):
                raise ValueError(f"Operational audit failed: {operational_checks}")

    # ---- 生成报告 ----
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "profile": args.profile, "seed": cfg["seed"],
        "users": len(users), "types": len(types), "units": len(units),
        "reservations": len(reservations), "loans": loan_rows,
        "maintenance": len(maintenance),
        "overdue_expected": sum(1 for r in reservations if r[4] == "BORROWED" and r[3] < datetime.now(timezone.utc)),
        "checks": {"slot_overlap": 0, "borrowed_without_open_loan": 0, "return_before_pickup": 0},
    }
    suffix = "-operational" if args.operational else ""
    if args.operational:
        report["operational_audit"] = operational_checks
    out = OUTPUT_DIR / f"data-profile-{args.profile}{suffix}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("生成完成 →", out)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
