# 数据库设计说明 v1.1

日期：2026-11-17。用途：A 的数据库与设备管理交接及后续报告素材。数据库、SQLAlchemy 模型、设备 HTTP 接口、认证参考与对应验证已实现；B 的完整预约/借还业务及 C/D 模块仍待接入。

## 1. 设计依据与暂定选择

项目课程已由用户确认为 DSC5003。业务依据是小组提供的《校园设备借用与预约系统：四人分工与交付方案》，尤其第 2、3、7、8 页。原方案中的业务规则是本项目设计输入。另已阅读用户提供的 `C:/Users/txgaw/Desktop/DSC5003/DSC5003_1-2er.pdf`，按第 9–11、13、19–20、25、45–46 页核对键、联系、参与约束与设计原则。该目录中没有项目提交说明，不能据此认定最终提交要求已核实。

本稿沿用原有七张表、预约四状态、实物三状态、预约成功即占用时段，以及一笔预约对应一台实物的范围。

本版实现沿用 BIGINT 自增主键、字段长度、角色值 STUDENT/ADMIN、邮箱规范化、外键删除限制，以及归还时间与办理人成对填写。B 已确认数据库、同步 Session、加锁规则、JWT Bearer 与 Argon2id；与 C/D 的页面和统计约定见核对清单。

## 2. 为什么拆成七张表

| Table | Purpose | Reason for separation |
|---|---|---|
| users | Borrowers and operators | Store user details once and reference them from history |
| categories | Broad equipment categories | Maintain category information in one place |
| equipment_types | Type and model information | Reuse model information across physical units |
| equipment_units | Individual physical assets | Identify each unit using its own asset code |
| reservations | Planned use intervals | Keep planned time separate from actual borrowing |
| loans | Actual pickup and return | Create an actual loan only when pickup occurs |
| maintenance_records | Maintenance periods and reasons | Preserve repeated maintenance events as history |

不在 loans 重复存 unit_id，因为 reservation_id 已能找到对应实物。若未来为查询性能加入冗余字段，必须说明同步约束和实测收益，不能只为了“方便”。

## 3. 函数依赖与规范化初步检查

函数依赖可理解为“确定左侧的值，就能确定右侧”。下列依据当前业务假设；不是对任意未来功能的自动证明。

| Table | Main functional dependencies |
|---|---|
| users | user_id -> name, email, password_hash, role; normalized email is another candidate key |
| categories | category_id -> name; name is another candidate key |
| equipment_types | type_id -> category_id, name, model, description |
| equipment_units | unit_id -> type_id, asset_code, location, status; asset_code is another candidate key |
| reservations | reservation_id -> borrower_id, unit_id, start_at, end_at, status, created_at |
| loans | loan_id -> reservation_id, picked_up_at, returned_at, pickup_operator_id, return_operator_id; reservation_id is another candidate key |
| maintenance_records | maintenance_id -> unit_id, operator_id, started_at, ended_at, reason |

字段保存单个值，没有用逗号列表保存多个实物，因此符合本设计的 1NF 要求。当前候选键均为单字段，不存在对复合候选键一部分的依赖。类型名称、型号和分类名称保留在对应实体表中，预约不重复保存它们；在上述函数依赖假设下，设计以满足 3NF 为目标。

预约 status 与 loans 的存在及 returned_at 有语义重叠。这是跨表的一致性问题，不能只写“满足 3NF”就认为已经解决。为便于业务状态筛选，沿用原方案的 status；B 必须以同一事务更新，D 需测试失败回滚。此稿的只读一致性查询可检测不一致，但不阻止并发错误。

## 4. 约束由谁保证

| Rule | Database guarantee | Service responsibility |
|---|---|---|
| Unique email and asset code | UNIQUE; canonical-email CHECK | Normalize input and translate conflicts into API errors |
| Referenced records exist | Nine foreign keys | Check authorization separately |
| Allowed status values | CHECK | Validate legal status transitions |
| Reservation starts before it ends | NOT NULL and CHECK | Reject past creation times and require timezone-aware input |
| At most one loan per reservation | UNIQUE reservation_id | Allow pickup only in a valid state and interval |
| Return is not before pickup | CHECK | Use server time and update related records atomically |
| Return time and operator are paired | CHECK | Use the authenticated administrator |
| No overlapping active reservations | Not enforced by an ordinary CHECK | Use the shared predicate and recheck under the unit lock |
| At most one outstanding loan per unit | No direct cross-table constraint | Check under the unit lock in B's pickup transaction |
| Maintenance and unit status stay consistent | No direct cross-table constraint | Update the record and unit status in one transaction |

普通 CHECK 适合检查当前行，且值为 NULL 时可能通过；这也是必须另写 NOT NULL 的原因。跨行规则不能伪装成普通 CHECK。[PostgreSQL 约束文档](https://www.postgresql.org/docs/current/ddl-constraints.html)

## 5. A/B 已确认的事务约定

采用 READ COMMITTED。所有会影响同一实物预约或可用性的写入，先锁定始终存在的 equipment_units 对应行。为减少死锁，不同服务应遵守“实物行 → 相关预约或业务记录”的相同顺序。

创建预约的步骤：

1. 开启事务，校验登录身份和输入时间。
2. 使用参数绑定执行 `SELECT unit_id FROM equipment_units WHERE unit_id = $1 FOR UPDATE`；不存在则返回资源不存在。
3. 获得锁后另发 SQL，重新读取设备状态与重叠预约，不能使用等待锁之前读取的缓存结果。
4. 状态允许且没有冲突才插入预约；提交事务后释放锁。

重叠判断：`existing.start_at < new.end_at AND existing.end_at > new.start_at`，只考虑 RESERVED / BORROWED 预约。相邻区间可以预约；同时间的不同实物互不冲突。

维护开始、停用、维护结束，以及取消、领取、归还均按相同设备锁约定协调。维护开始和停用前检查：没有未归还借用，也没有 `RESERVED AND end_at > 当前时刻` 的预约。维护结束须确认记录未结束、设备仍处于 MAINTENANCE，再原子更新 ended_at 和 ACTIVE。普通设备编辑接口不能绕开这些步骤直接修改 status。

PostgreSQL 的行锁保持到事务结束；READ COMMITTED 下不同 SQL 命令能读取各自开始时已提交的数据，因此此处刻意将“获得锁”和“锁后重查”分成两个步骤。[行锁说明](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)、[事务隔离说明](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)

A 已实现设备维护和停用等接口，并通过独立 PostgreSQL 会话测试锁等待、锁后重读和回滚。B 的预约创建与借还流程仍需按同一约定实现；不能将 A 的测试等同于完整预约并发验收。请求外层事务由 get_db 统一开启，服务只 flush，不单独 begin/commit。

## 6. 历史、时间和状态

- 外键统一 RESTRICT；已有引用的数据不能随意删除。实物通过 RETIRED 停用，维护历史保留。
- 类型的名称、型号会显示当前值。若未来要求历史报表保留当时名称，需要另行设计版本或快照，此稿没有增加该范围。
- 时间使用 TIMESTAMPTZ。服务器连接建议 UTC；界面展示 Asia/Shanghai。同一时间点的 `+08:00` 和 `Z` 表达应等价。[时间类型说明](https://www.postgresql.org/docs/current/datatype-datetime.html)
- 创建时禁止过去时段由服务层判断；导入历史演示数据可以包含过去记录。
- 超过预约结束时间但未领取的 RESERVED 暂保留原状态，由界面显示“已过领取时间”。不自动新增 EXPIRED 状态，是否需要批量处理待 B/C 确认。
- 逾期不保存为额外状态。上一笔实际借用未归还时，可以保留该设备未来预约，但不能再次领取；前端需要给出提示。

## 7. 索引的后续计划

schema.sql 基线只有七个主键索引和四个唯一约束索引。indexes.sql 另外提供四个候选查询索引，已在独立验证库执行；运行初始化时不自动加入候选索引。

下一阶段与 D 考虑：个人历史 `(borrower_id, start_at DESC)`；时段冲突以 unit_id 等值条件为起点的索引；设备类型或地点筛选；维护记录按实物查找。具体组合、部分索引及保留项依赖最终 SQL、数据分布与执行计划，不预填性能收益。

本轮新增固定随机种子、万笔预约的一组独立预验证，已保存原始 CSV、六份执行计划、读写开销和索引空间。可用性与个人历史查询在该组参数下使用候选索引，月度统计没有改善。详见 index-precheck.md；该预验证不是 D 的最终三档规模实验。

`loans.reservation_id` 已有唯一索引，不重复建立相同索引。普通外键列不等于自动拥有查询索引，是否添加需单独评估。[约束与索引说明](https://www.postgresql.org/docs/current/ddl-constraints.html)、[多列索引说明](https://www.postgresql.org/docs/current/indexes-multicolumn.html)

## 8. 验证范围

本版使用项目临时目录中的原生 PostgreSQL 18.6，运行 SQLAlchemy/FastAPI 测试，62 项通过。包含三个真实 Argon2id 账号登录、全部管理员写入接口的权限拒绝、数据库直接拒绝非法写入、接口参数与时间边界、并发维护开始/结束、锁后重查、写入失败回滚，以及 COMMIT 才发生的约束错误。测试中通过 pg_stat_activity 实际观察行锁等待。

另在空数据库执行初始化 CLI、已有账号密码升级、示例 SQL 和候选索引，再以独立 Uvicorn 进程及真实 HTTP 跑通登录、创建实物、维护、结束维护、读取 ACTIVE。最新证据见 results/pytest-audit.xml、http-smoke.json、validation-summary.json；原版测试记录仍保留在 pytest.xml。

尚未验证 B 的最终预约/借还接口、C/D 联调或大规模性能实验；候选索引没有预填提升比例。

## 9. 来源与贡献说明

- 业务依据：小组讨论稿，2026-11-16，七表初稿及 R1–R6。
- 技术依据：本文与 handoff-to-b.md 所链接的官方文档，查阅日期 2026-11-17。
- 本包为辅助实现的交付材料，应由 A 阅读、运行并理解。
