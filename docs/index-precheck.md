# A 的索引独立预验证

这份结果补足 A6 的设计验证证据。它是单组合成数据的预检查，最终索引保留及多规模实验仍需与 D 联合确认。

## 环境与方法

- 原生 PostgreSQL 18.6，Windows，Python 3.11；完整环境记录在 results/index-precheck/summary.json。
- 固定随机种子 20261117；101 用户、2 分类、4 类型、100 实物、10,000 预约、6,000 已归还借用；维护表为空。两配置分别重建相同数据，实际表行数均核对通过。
- 9,000 条历史预约（6,000 RETURNED、3,000 CANCELLED），1,000 条未来 RESERVED；没有重叠有效预约，八项一致性审计均为零。
- 基线只保留主键/唯一约束索引；候选配置执行 database/indexes.sql 四个索引。
- 每条 SQL 使用同一参数，ANALYZE 后预热 5 次、正式 30 次。读取计时是 psycopg execute+fetch 的本地数据库往返毫秒，未包含 HTTP；缓存不清空，prepare=False。
- P95 使用最近秩 ceil(0.95*N)。三个查询索引前后结果 SHA256 一致。
- 另对 100 条合法未来预约做插入探测，预热 5 次、正式 30 次，每批回滚；计时不含 BEGIN、COMMIT 或 ROLLBACK，不能当作持久化吞吐量。

## 实际结果（毫秒）

| Query or operation | Baseline median (ms) | Indexed median (ms) | Baseline P95 (ms) | Indexed P95 (ms) |
|---|---|---|---|---|
| Time-window availability | 2.0208 | 0.2656 | 3.1575 | 0.3645 |
| Student borrowing history | 3.0994 | 0.3243 | 4.2932 | 0.3735 |
| Monthly reservation counts | 2.3434 | 2.3583 | 4.3573 | 2.8695 |
| Insert 100 reservations (rollback) | 2.3859 | 3.1559 | 2.9090 | 4.6153 |

写入探测前的总索引空间：基线 679,936 字节，候选配置 1,040,384 字节，新增 360,448 字节。这里只比较索引对象大小，不代表整个数据库磁盘占用。

## 字段顺序、用途与本次决定

| Candidate index | Rationale | Observation and next step |
|---|---|---|
| reservations(borrower_id, start_at DESC) | Filter by borrower, then order by time; the query handles reservation_id ties | Used by the history plan; validate with D before the final decision |
| reservations(unit_id, start_at) INCLUDE(end_at), active statuses only | Locate a unit, check start time, retain end_at for overlap filtering; omit returned/cancelled rows | Used by the availability plan; validate with D before the final decision |
| equipment_units(type_id) | Filter physical units by equipment type | Type filtering was not separately measured; remains a candidate |
| maintenance_records(unit_id) WHERE ended_at IS NULL | Find open maintenance for a unit | The maintenance table was empty; additional maintenance data is needed |

可用性查询和个人历史查询在这组参数下使用了候选索引，中位耗时下降。月度统计的计划没有使用新增索引，本次没有观察到改善；单轮差异不能确定因果。插入探测的中位耗时上升，说明读取收益也伴随维护索引的成本。

不要重复建立 loans.reservation_id 的相同索引，它已经由唯一约束创建。索引计划实际使用的名称、SQL、参数、返回行数、计时样本和执行计划都保留在结果目录。

## 复现

先建立专用空数据库，名称必须以 dsc5003_a_benchmark 开头。脚本会重建该库 public schema，不接受普通应用库名。

```powershell
$env:DSC5003_BENCHMARK_DATABASE_URL='postgresql+psycopg://测试库用户:测试库密码@127.0.0.1:5432/dsc5003_a_benchmark'
& .venv/Scripts/python.exe benchmarks/verify_indexes.py
```

原始记录位于 results/index-precheck/raw-timings.csv、summary.json 和六份 *-plan.json。

## 边界

单组合成数据、每查询单组参数、暖缓存、没有硬件隔离；没有前端或 HTTP 耗时，也没有三档规模对比。不能把本次数字直接写成最终系统的普遍加速比例。D 完成最终实验后，A 一起解释执行计划、写入成本和没有改善的查询。

技术依据：[PostgreSQL EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)、[多列索引](https://www.postgresql.org/docs/current/indexes-multicolumn.html)、[索引概述](https://www.postgresql.org/docs/current/indexes-intro.html)。查阅日期 2026-11-17。
