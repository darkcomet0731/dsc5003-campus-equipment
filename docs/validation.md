# A 模块验证结果

验证日期：2026-11-17。实际环境：Windows、Python 3.11、原生 PostgreSQL 18.6（x86_64-windows），同步 SQLAlchemy Session，隔离级别 READ COMMITTED。精确 Python 包版本见 backend/requirements.lock.txt。

## 1. 测试结论

本轮复核 pytest：**62 项通过，失败 0、错误 0、跳过 0**。原交接版的 42 项先复测通过，再增加 13 项数据库层反例、6 个管理员写入入口的权限检查和 1 项并发结束维护检查。具体时长见原始 XML，不作为查询性能实验数据。

本轮原始记录：results/pytest-audit.xml。原交接版记录保留在 results/pytest.xml。汇总：results/validation-summary.json。

| Area | Verified checks |
|---|---|
| Model/schema consistency | Seven tables, 36 fields, nine FKs; field order, types, nullability, constraint names and RESTRICT actions |
| Direct database rejection | Invalid uniqueness, FKs, time ordering, nulls, states, duplicate loans, return pairs and maintenance intervals rejected without API validation |
| Demo accounts | Two students and one admin; Argon2id verification; no plaintext passwords in SQL |
| Authentication and authorization | Real login, normalized email, invalid credentials/tokens, admin checks and database-based roles |
| Equipment queries | Pagination, type and literal-location filters, injection-shaped input, equivalent timezones, adjacent intervals and missing resources |
| Equipment writes | Type/unit creation and editing, nullable description, rollback on duplicate asset code and controlled retirement |
| Maintenance | Start/close, repeated operations and reservation/loan/status guards |
| ORM cache | Locked requery refreshes previously cached unit state |
| Concurrent start | Two independent requests: one 201, one 409; one open maintenance record |
| Concurrent close | Two independent requests: one 200, one 409 |
| Recheck after lock wait | Real waits observed in pg_stat_activity; newly committed maintenance/reservations cause rejection |
| A/B lock contract | Simulated B writer sees MAINTENANCE after waiting; final B API is not yet tested |
| Rollback after flush | Injected failure leaves the unit ACTIVE and no partial maintenance record |
| Commit-time failure | Deferred constraint failure returns 409 before a success response; no inserted unit remains |

测试客户端出现一条 Starlette 对 httpx 使用方式的弃用提示，当前锁定版本的测试均通过。该提示不属于接口失败；未来升级测试依赖时应一起核对。

## 2. 从空数据库与真实 HTTP 运行检查

另建专用空验证库后完成：

1. 运行 init_database.py 建表并导入数据。
2. 再次初始化被安全拒绝，已有数据未被覆盖。
3. 运行 update_demo_passwords.py 更新三个人工账号哈希，业务数据保持一致。
4. 执行八项只读数据一致性检查，违规数均为零。
5. 执行三个 PREPARE 示例查询、四个候选索引脚本。
6. 启动独立 Uvicorn 进程，经 127.0.0.1 TCP HTTP 实际访问。

| HTTP step | Observed status |
|---|---|
| GET /health | 200 |
| POST /auth/login (Argon2id admin) | 200 |
| POST /admin/units | 201 |
| POST /admin/units/{id}/maintenance | 201 |
| POST /admin/maintenance/{id}/close | 200 |
| GET /units/{id}; confirm ACTIVE | 200 |

原始记录：`results/http-smoke.json`。OpenAPI 由该实际运行服务的 `/openapi.json` 导出到 docs/openapi.json。

## 3. 验证边界

- 没有实现或宣称通过 B 的完整预约、取消、领取、归还 API。
- 没有执行 C 页面或 D 统计接口的最终联调。
- 已新增单组合成数据的索引执行计划与读写预验证，见 index-precheck.md；没有执行 D 的最终三档规模实验，也未由 A/D 联合决定最终保留项。
- draw.io 源文件已核对 XML 和字段关系，PDF/PNG 已视觉检查；没有通过当前会话的 draw.io 插件在线编辑。
- 本包测试是 A 模块交付证据，不能替代最终课程评分要求核对。

## 4. 组员重跑

使用新的专用测试数据库，库名必须以 dsc5003_a_test 开头。pytest 会重建该测试库的 public schema，并在每个用例前重置数据；README 已给出命令和明确提示。

运行环境的用户名、密码、JWT 密钥未放入结果文件。演示账号的人工密码按 B 要求单独记录在 docs/demo-guide.md。

## v1.2 英文输出检查

两页图、数据字典和全部 25 个文档表格已改为英文。代码注释仅保留简短英文说明；对比语法树与去注释后的 SQL，27 个原有 Python 文件和 6 个 SQL 文件的执行逻辑一致。字段名、状态值和接口约定保持原有契约。

在本次副本上重新运行原生 PostgreSQL 验收，62 项通过，结果见 `results/pytest-language.xml`。图形结构及语言检查见 `results/diagram-validation.json`、`language-validation.json`；Git 忽略规则检查见 `results/gitignore-validation.json`。本轮已用本机 draw.io Desktop 直接读取并导出两页 PDF，逐页检查了实际渲染；第一页用户手动修改完整保留，第二页解释文字移入交接说明。
