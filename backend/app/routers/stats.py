# -*- coding: utf-8 -*-
"""D2 统计接口 —— 月度预约量 / 热门设备类型 / 当前逾期

口径依据：docs/stats-definition.md（v0.1，冻结后以 v1.0 为准）
口径要点：
  - 月度：按 reservations.start_at 归属自然月（Asia/Shanghai），排除 CANCELLED，左闭右开，
          空月返回计数 0（口径 Q2）
  - 热门：按 loans.picked_up_at 落区间统计实际领取，关联 equipment_types.name，取 top_n，
          逾期未还的借用同样计入（口径 Q3）
  - 逾期：status='BORROWED' AND returned_at IS NULL AND end_at < as_of，
          逾期时长实时计算（R5），不落库

接入方式：在 app/main.py 的路由注册处加
  from app.routers import stats
  app.include_router(stats.router)
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime
from sqlalchemy import func, select

from app.core.database import DbSession           # 已按 A 实码核对（原占位 get_db）
from app.core.dependencies import CurrentAdmin    # 已按 A 实码核对（原占位 require_admin）
from app.models import (
    EquipmentType,
    EquipmentUnit,
    Loan,
    Reservation,
    User,
)

router = APIRouter(tags=["统计 / D"])

TZ = "Asia/Shanghai"   # 口径 Q1：按北京时间的自然月归属
LOCAL = timezone(timedelta(hours=8))


def _month_key(dt: datetime) -> str:
    return dt.astimezone(LOCAL).strftime("%Y-%m")


def _next_month_first(dt_local: datetime) -> datetime:
    """本月 1 日 -> 下月 1 日（本地时区）"""
    return (dt_local.replace(day=28) + timedelta(days=4)).replace(day=1)


# ---------------------------------------------------------------- 月度预约量
@router.get("/admin/stats/monthly")
def monthly_reservations(
    db: DbSession,
    _admin: CurrentAdmin,
    from_ts: AwareDatetime = Query(..., description="起始时刻（含），ISO 8601 带时区"),
    to_ts: AwareDatetime = Query(..., description="结束时刻（不含），ISO 8601 带时区"),
):
    """按自然月统计有效预约量（排除 CANCELLED）；空月返回计数 0（口径 Q2）"""
    if from_ts >= to_ts:
        raise HTTPException(status_code=422, detail="from_ts 必须早于 to_ts")

    month = func.date_trunc("month", func.timezone(TZ, Reservation.start_at)).label("month")
    rows = db.execute(
        select(
            month,
            func.count(Reservation.reservation_id).label("reservation_count"),
        )
        .where(
            Reservation.status != "CANCELLED",
            Reservation.start_at >= from_ts,
            Reservation.start_at < to_ts,
        )
        .group_by(month)
        .order_by(month)
    ).all()

    counts = {row[0].strftime("%Y-%m"): row[1] for row in rows}

    # 逐月补齐：区间内没有预约的月份也返回（计 0），保证前端折线图无断点
    items = []
    cur = from_ts.astimezone(LOCAL).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end_local = to_ts.astimezone(LOCAL)
    while cur < end_local:
        key = cur.strftime("%Y-%m")
        items.append({"month": key, "reservation_count": counts.get(key, 0)})
        cur = _next_month_first(cur)

    return {
        "items": items,
        "total": sum(i["reservation_count"] for i in items),
        "from_ts": from_ts.isoformat(),
        "to_ts": to_ts.isoformat(),
        "timezone": TZ,
        "excluded_status": "CANCELLED",
    }


# ---------------------------------------------------------------- 热门设备类型
@router.get("/admin/stats/popular")
def popular_types(
    db: DbSession,
    _admin: CurrentAdmin,
    from_ts: AwareDatetime = Query(..., description="起始时刻（含）"),
    to_ts: AwareDatetime = Query(..., description="结束时刻（不含）"),
    top_n: int = Query(10, ge=1, le=50, description="返回前 N 个类型"),
):
    """按实际领取（loans.picked_up_at）统计热门设备类型（口径 Q3：逾期未还计入）"""
    if from_ts >= to_ts:
        raise HTTPException(status_code=422, detail="from_ts 必须早于 to_ts")
    rows = db.execute(
        select(
            EquipmentType.name.label("type_name"),
            func.count(Loan.loan_id).label("loan_count"),
        )
        .select_from(Loan)
        .join(Reservation, Reservation.reservation_id == Loan.reservation_id)
        .join(EquipmentUnit, EquipmentUnit.unit_id == Reservation.unit_id)
        .join(EquipmentType, EquipmentType.type_id == EquipmentUnit.type_id)
        .where(
            Loan.picked_up_at >= from_ts,
            Loan.picked_up_at < to_ts,
        )
        .group_by(EquipmentType.name)
        .order_by(func.count(Loan.loan_id).desc(), EquipmentType.name)
        .limit(top_n)
    ).all()

    items = [{"type_name": t, "loan_count": c} for t, c in rows]
    return {
        "items": items,
        "total": len(items),
        "from_ts": from_ts.isoformat(),
        "to_ts": to_ts.isoformat(),
        "top_n": top_n,
        "note": "按 loans.picked_up_at 统计；含逾期未还的借用（口径 Q3）",
    }


# ---------------------------------------------------------------- 当前逾期
@router.get("/admin/overdue")
def current_overdue(
    db: DbSession,
    _admin: CurrentAdmin,
    as_of: AwareDatetime | None = Query(None, description="结算时刻，缺省为当前时间"),
):
    """当前逾期：BORROWED + 未归还 + end_at 已过；逾期时长实时计算（R5 不落库）"""
    as_of = as_of or datetime.now(timezone.utc)

    rows = db.execute(
        select(
            Reservation.reservation_id,
            User.name.label("borrower_name"),
            User.email.label("borrower_email"),
            EquipmentUnit.asset_code,
            EquipmentType.name.label("type_name"),
            EquipmentUnit.location,
            Reservation.end_at,
        )
        .join(Loan, Loan.reservation_id == Reservation.reservation_id)
        .join(User, User.user_id == Reservation.borrower_id)
        .join(EquipmentUnit, EquipmentUnit.unit_id == Reservation.unit_id)
        .join(EquipmentType, EquipmentType.type_id == EquipmentUnit.type_id)
        .where(
            Reservation.status == "BORROWED",
            Loan.returned_at.is_(None),
            Reservation.end_at < as_of,
        )
        .order_by(Reservation.end_at.asc())   # 逾期最久的排最前
    ).all()

    items = []
    for rid, name, email, code, tname, loc, end_at in rows:
        overdue = as_of - end_at
        items.append({
            "reservation_id": rid,
            "borrower_name": name,
            "borrower_email": email,
            "asset_code": code,
            "type_name": tname,
            "location": loc,
            "end_at": end_at.isoformat(),
            "overdue_hours": round(overdue.total_seconds() / 3600, 1),
        })

    return {
        "items": items,
        "total": len(items),
        "as_of": as_of.isoformat(),
        "rule": "status=BORROWED AND returned_at IS NULL AND end_at < as_of（实时计算，不落库）",
    }
