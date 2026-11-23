# 性能与正确性评估方案（D5/D6 骨架）

> 状态：v0.1 ｜ 作者：D ｜ 日期：2026-11-18
> 统计口径引用：docs/stats-definition.md

## 0. 字段核对记录（2026-11-18，依据 dsc5003 实库 information_schema 查询）

- reservations.status 取值：RESERVED / BORROWED / RETURNED / CANCELLED（实查 4 行）
- equipment_units.status 取值：ACTIVE / MAINTENANCE / RETIRED（实查 3 行）
- 时间字段全部为 timestamp with time zone：
  - reservations: start_at, end_at, created_at
  - loans: picked_up_at, returned_at（returned_at 可空，未归还时为 NULL）

## 1. 数据生成（D3）

- 生成器：scripts/generate_data.py，配置 scripts/data_config.yaml
- 基准库：dsc5003_bench（与开发库 dsc5003、测试库 dsc5003_a_test 隔离）
- 小档规模：100 用户 / 20 实物 / 9 类型 / 1000 预约 / 767 借用 / 1 维护中
- 一致性自检：时段重叠=0，BORROWED 缺开放借用=0，归还早于领取=0（全通过）
- 可重跑验证：seed=42，两次生成输出完全一致
- ⚠️ 实际逾期样本 147 条（约为全部预约的 14.7%，高于配置中 overdue_ratio
  的名义比例）——接受现状，D2 逾期对账与 Q3 查询测试以 147 为基准值

## 2. 口径 SQL（定稿）

-- Q4a 月度预约量（按北京时间归属月份，解决 Q1）
SELECT date_trunc('month', r.start_at AT TIME ZONE 'Asia/Shanghai') AS month,
       count(*) AS reservation_count
FROM reservations r
WHERE r.status <> 'CANCELLED'
  AND r.start_at >= :from_ts AND r.start_at < :to_ts
GROUP BY 1 ORDER BY 1;

-- Q4b 热门设备类型（按实际领取 picked_up_at）
SELECT et.name AS type_name, count(l.loan_id) AS loan_count
FROM loans l
JOIN reservations r ON r.reservation_id = l.reservation_id
JOIN equipment_units e ON e.unit_id = r.unit_id
JOIN equipment_types et ON et.type_id = e.type_id
WHERE l.picked_up_at >= :from_ts AND l.picked_up_at < :to_ts
GROUP BY et.name
ORDER BY loan_count DESC
LIMIT :top_n;

-- Q3 当前逾期（实时计算，不落库）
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

## 3. 环境与复现步骤

- Windows / PostgreSQL 18.6 / Python（.venv 版本）
- 建库：CREATE DATABASE dsc5003_bench OWNER dsc5003_app;
- 建表：psql -f database/schema.sql
- 生成：$env:DSC5003_DATA_DATABASE_URL='postgresql://...' 后
    python scripts/generate_data.py --profile small --reset
- 产出：results/stats/data-profile-small.json
