# 性能与正确性评估方案（D5/D6）

> 状态：v0.1 ｜ 作者：D ｜ 日期：2026-11-18
> 统计口径引用：`docs/stats-definition.md`（其升 v1.0 冻结时，同步更新此处引用版本）

## 1. 数据生成（D3，已完成）

- 生成器：`scripts/generate_data.py`，配置：`scripts/data_config.yaml`
- 基准库：`dsc5003_bench`（与开发库 `dsc5003`、测试库 `dsc5003_a_test` 完全隔离）
- 小档规模（2026-11-18 实测）：100 用户 / 9 类型 / 20 实物 / 1000 预约 / 767 借用 / 1 实物维护中
- 一致性自检：时段重叠 = 0，BORROWED 缺开放借用 = 0，归还早于领取 = 0（全部通过）
- 可重跑验证：seed=42，两次生成输出逐项一致（截图存 `results/stats/`）
- **逾期样本基准值 = 147**（约为全部预约的 14.7%，高于配置中 overdue_ratio 的名义比例，
  已确认接受；D2 逾期对账与 Q3 测试一律以 147 为期望值，不使用配置名义值）

## 2. 统计期望值基准（T09 对账依据，2026-11-18）

来源：`results/stats/expected_small.csv`。关键值：

| 指标 | 范围 | 期望值 | 验证方式 |
|---|---|---|---|
| 月度预约量（排除 CANCELLED） | 2026-01 | 145 | Q4a 口径 SQL |
| 其中 CANCELLED | 2026-01 | 17 | 交叉验证（145+17=162） |
| 热门类型 Top1 | 全时段 | 录音笔 124 | Q4b 口径 SQL |
| 热门类型 Top2–5 | 全时段 | 运动相机 123 / 单反相机 113 / 便携音箱 109 / 微单相机 93 | Q4b 口径 SQL |
| 当前逾期总数 | 查询时刻 | 147 | Q3 口径 SQL = 生成器 overdue_expected（独立两套计算，相互印证） |

> 注意：逾期总数 147 以查询时刻为基准，随时间推移"未来借出"样本会陆续过期，
> 该值只会增大。T09 对账时应与生成后尽快执行，或在断言中改为
> `overdue >= 147` 的下界形式。

## 3. 性能实验方案（D5，冻结，执行时不得临场修改）

| 要素 | 冻结值 |
|---|---|
| 被测查询 | Q1（时段可用性）、Q2（学生借用历史）、Q4a（月度预约量）各一条 |
| 索引配置 | 基线（仅主键/唯一索引） vs `database/indexes.sql` 全量启用 |
| 数据规模 | medium（100 用户档扩展：100 实物 / 10000 预约）为主，large 酌情 |
| 测量方法 | 预热 5 次 + 正式 ≥30 次；报中位数、P95、返回行数 |
| 证据要求 | 每次查询附 `EXPLAIN (ANALYZE, BUFFERS)` 存档；SQL 耗时与 HTTP 接口耗时分开记录 |
| 正确性前置 | 索引前后查询结果集必须一致，不一致则该轮实验作废 |

禁止事项：

1. 不预填性能提升比例，结论按实测写；无改善、有波动的结果照实保留。
2. `EXPLAIN` 输出的 cost 是估算值，不得当作耗时写进报告。
3. 统计口径变更必须先改 `stats-definition.md` 并知会全组，不得先改 SQL。

## 4. 环境与复现步骤（D6）

- 环境：Windows 11 ｜ PostgreSQL 18.7 ｜ Python 3.11+（项目 `.venv`）
- 建基准库：psql 以 postgres 连接 → `CREATE DATABASE dsc5003_bench OWNER dsc5003_app;`
- 建表：`psql -U dsc5003_app -d dsc5003_bench -f database/schema.sql`
- 生成数据：
  ```powershell
  $env:DSC5003_DATA_DATABASE_URL='postgresql://dsc5003_app:<密码>@127.0.0.1:5432/dsc5003_bench'
  & .venv/Scripts/python.exe scripts/generate_data.py --profile small --reset
  ```
- 产出：`results/stats/data-profile-small.json`
- 依赖补充：生成器额外需要 `pip install pyyaml argon2-cffi`（不在 requirements.lock 内）

## 5. 待办

- [ ] T04 权限测试 pytest 化（401/403 断言，扩展 A 的 conftest.py）—— 11/19–20
- [ ] 口径文档 `stats-definition.md` 等 B/C 确认后升 v1.0 冻结
- [ ] medium 档生成 + 一致性自检（第 3 周前完成）
- [ ] 正式性能实验执行（第 3 周）
- [ ] `final_eval`：test/终验环境的单次终评（第 4 周）
