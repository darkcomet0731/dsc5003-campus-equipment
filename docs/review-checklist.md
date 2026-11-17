# 组内交接与核对清单 v1.1

用户已提供 B 的回复，核心技术约定按该回复实现。以下分别记录 B 已确认事项、A 已实现的具体选择，以及仍需 C/D 联调的内容。

## 1. 优先与 B 确认

| Item | Current implementation | Status |
|---|---|---|
| Database and framework | PostgreSQL; FastAPI; SQLAlchemy 2.x synchronous Session | Confirmed by B; implemented |
| Course | DSC5003 | Confirmed by the user, 2026-11-17 |
| Diagram software | draw.io, recommended by the instructor | Confirmed by the user, 2026-11-17 |
| Project submission brief | Lecture notes reviewed; project submission rules still needed | Pending |
| Tables and fields | Seven tables, 36 fields, nine FKs, snake_case | Delivered; models checked |
| Primary keys | BIGINT identity; integer IDs in JSON | Implemented; confirm with C |
| User roles | STUDENT / ADMIN | Implemented consistently |
| Login and passwords | Email/password; JWT Bearer; Argon2id | Confirmed by B; three demo accounts work |
| Email normalization | Trim and lowercase for login and future registration | Login normalization implemented |
| Time | TIMESTAMPTZ; timezone-aware API; Asia/Shanghai display | Implemented per the allocation draft |
| Statuses | Four reservation states; three unit states; derived overdue | B confirmed the documented names |
| Concurrency | READ COMMITTED; lock the unit; requery after locking | Confirmed by B; native PostgreSQL tests passed |
| Maintenance and retirement | Reject outstanding loans and unexpired RESERVED records | Implemented and tested |
| Cross-table consistency | B owns booking/loans; A owns equipment/maintenance; shared locking | Confirmed by B; integration guide supplied |
| Schema changes | A maintains ordered migrations and coordinates changes | Existing team responsibility |

BIGINT 超过 JavaScript 安全整数范围时不能直接当作 Number 精确处理；第一版虽使用小编号，也要与 C 约定 API 用数字还是字符串，不能临时各自决定。

## 2. 与 C 确认

| Item | Current implementation | Status |
|---|---|---|
| Unit list | Type, model, asset code, location, status and outstanding-loan flag | Implemented; awaiting C integration |
| Filters and pagination | type_id, location, start_at, end_at, page, page_size | Pending C confirmation |
| Status display | ACTIVE is not time-window availability; show missed pickup text | Pending C confirmation |
| Categories | Preseeded in version 1; no category CRUD | Pending team confirmation |
| Required model | model required; description nullable | Pending team confirmation |
| Asset code case | Currently case-sensitive | Pending team confirmation |
| Retirement recovery | No restoration operation in version 1 | Pending team confirmation |

## 3. 与 D 确认

| Item | Current implementation | Status |
|---|---|---|
| Demo and scale data | A supplies small demo data; D supplies three data sizes | Pending D confirmation |
| Statistics joins | Link loan, borrower, unit and type through reservation_id | Pending D confirmation |
| Metric definitions | Use documented pickup windows, cancellation rules and as_of | Pending D confirmation |
| Index baseline | Keep PK/UQ indexes; apply candidate indexes separately | Pending joint decision |
| A index precheck | 10,000 reservations; plans, CSV, read/write and size comparison | Completed; final decision with D pending |
| Data consistency | verify_consistency.sql; generator must also audit its output | Pending D confirmation |
| Test scope | A APIs, permissions, locks and rollback tested; final B APIs pending | Evidence delivered; D to aggregate |

## 4. 可以稍后确认的设计选择

- 是否记录结束维护的办理人：当前只有开始维护 operator_id。
- 用户或类型信息修改后，历史页面显示当前值是否满足课程范围。
- 已过领取时间的预约是否要人工或批量处理，当前未增加 EXPIRED。
- 设备类型是否需要更严格的唯一规则，当前 name/model 不强制唯一。
- 维护开始是否必须严格晚于 started_at，当前允许即时开始和结束，即 ended_at >= started_at。

## 5. A 自己先检查

- [ ] 能逐个解释七张表的职责。
- [ ] 能解释 1 对 0..1、0..N 和两条管理员借还关系。
- [ ] 阅读并理解 ER 图两页，字段与 schema.sql 对照。
- [ ] 阅读验证报告，分清“A 已验证范围”和“B/C/D 后续业务与系统联调”。
- [x] 与 B 确认技术约定并实现设备接口。
- [x] 在原生 PostgreSQL 验证接口、行锁、回滚和初始化。
- [ ] 与 C/D 完成页面、统计和最终系统联调。
- [ ] 将确认后的修改同步到 SQL、数据字典、ER 图和说明。
