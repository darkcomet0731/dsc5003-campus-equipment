# 接入说明与已确认约定

## 1. 已确认并已实现

- FastAPI + SQLAlchemy 2.x，同步 Session，PostgreSQL。
- READ COMMITTED；先锁 equipment_units 对应行，拿到锁后另发 SQL 重读状态和冲突。
- 邮箱和密码登录，JWT Bearer Token；密码编码为 Argon2id。
- 设备接口路径、snake_case 字段、预约和设备状态沿用分工文档。
- 演示账号为两个学生、一个管理员；明文凭据放在单独的演示说明，数据库仅保存哈希。

Python 依赖精确版本见 backend/requirements.txt，包含全部间接依赖的实测锁定文件见 backend/requirements.lock.txt。

## 2. 推荐接入方式

复用本包的后端骨架，B 在 `backend/app/routers/` 添加 reservations.py、loans.py 等模块，并在 create_app 中 include_router。A 设备模块的模型、会话、认证依赖已统一，可直接导入：

```python
from app.core.database import DbSession
from app.core.dependencies import CurrentUser, CurrentAdmin
from app.models import Reservation, Loan, EquipmentUnit
from app.services.availability import lock_equipment_unit, reservation_overlap_exists
```

如果 B 已有骨架，需要设置 `app.state.settings`、`app.state.session_factory`，使用相同 Settings、会话依赖和异常处理；不要同时保留两份 Base、User 或 SessionLocal。按 `app.main.create_app` 的写法合并即可。

若使用 B 自己的登录路由，可调用 `create_app(include_auth_reference=False)`，再注册 B 的 `/auth/login` 和 `/auth/me`。A 的设备接口继续使用 core.dependencies 中的身份依赖；如需替换身份依赖，必须同步返回同一 User 模型并保持管理员检查。

## 3. 事务边界：最重要的接入约定

HTTP 请求由 `get_db` 开启一个外层 `session.begin()`；认证和路由共享同一个同步 Session。路由与服务不要再次 begin，也不要自行 commit。服务可以 `flush()`，最后由请求层统一提交；发生异常自动回滚。

`DbSession` 使用 `Depends(get_db, scope='function')`，提交发生在响应发出前。已经测试了延迟到 COMMIT 才发生的约束失败：返回 409，而不是先返回 201 再在后台失败。

独立脚本不经过 FastAPI 时，调用方用 `with factory.begin() as db:` 包裹整个业务操作。不要跨线程共享 Session。

锁顺序统一为：**equipment_units 行 → 相关预约、借用或维护记录**。不得先锁预约，再反过来锁实物。

## 4. B 创建预约时如何复用

下面是接入步骤示意，不是已经完成的预约接口：

```python
# DbSession owns the outer transaction.
unit = lock_equipment_unit(db, unit_id)
# Re-read state after acquiring the unit lock.
if unit.status != 'ACTIVE':
    raise AppError(409, 'UNIT_UNAVAILABLE', '设备当前不可预约')
# Validate timezone-aware input and reject past starts.
conflict = db.scalar(select(reservation_overlap_exists(unit_id, start_at, end_at)))
if conflict:
    raise AppError(409, 'SLOT_CONFLICT', '该时间段已被预约')
# Use the authenticated borrower; flush without committing.
```

重叠条件为 `existing.start_at < new.end_at AND existing.end_at > new.start_at`，只检查 RESERVED/BORROWED。相邻时间段不冲突。查询空闲不能替代创建时在锁内复查。

领取、归还、取消同样先找出 unit_id，锁设备后重新读预约和 loan。领取还需查未归还借用、预约时段、设备状态与归属等。B 的完整业务和并发预约验收仍由 B/D 完成。

## 5. A 的设备写入规则

- 新实物只能以 ACTIVE 创建。
- 所有已有实物的 PATCH 先锁对应设备行。
- PATCH 只允许将 status 设置为 RETIRED；不能用它直接切换 ACTIVE/MAINTENANCE。
- 开始维护、停用均拒绝未归还 loan、`RESERVED AND end_at > 数据库当前时间` 的预约。
- MAINTENANCE 设备先结束维护，再停用；RETIRED 不提供恢复操作。
- 开始维护原子写入维护记录并改状态；结束维护原子填写 ended_at 并恢复 ACTIVE。
- operator_id 从当前管理员身份取得，始终记录开始维护办理人。当前 schema 没有结束维护办理人字段，不用关闭者覆盖原值。
- 维护结束按设备行、维护行顺序加锁；重复开始或结束返回 409。

## 6. 认证对接

JWT 使用 **HS256**，`sub` 是 user_id 的十进制字符串，必须有 `iat` 和 `exp`。默认有效期 60 分钟。B 可以直接复用 `create_access_token`、`decode_access_token`、`hash_password`、`verify_password`。

A/B 必须使用同一份 JWT_SECRET_KEY。没有从 token 的 role 声明判断管理员，而是按 sub 查询数据库中的当前用户角色。不存在用户、过期或签名错误返回 401；学生写入管理员接口返回 403。

密码哈希参数为 Argon2id，m=65536 KiB、t=3、p=4；编码包含随机盐和参数。B 可以用兼容 Argon2id 的验证器直接校验，不必重新生成这些账号。

## 7. 数据库与迁移

结构以 database/schema.sql 为准，模型通过原生 PostgreSQL 反射核对过字段、类型、可空性、约束名称和外键策略。没有在服务启动时执行 create_all 或自动改表。

首次使用专用空库运行 init_database.py。已有初稿数据时使用 update_demo_passwords.py 更新三个人工账号。后续字段变更由 A 维护有序迁移，并同步模型、数据字典与 ER 图。

未实现的端点：`/units/{id}/availability`、预约、领取、归还归 B；统计归 D。`GET /units` 的时间过滤已经复用 availability.py 中的统一重叠谓词。

## 8. 技术依据

[SQLAlchemy 会话与事务](https://docs.sqlalchemy.org/en/21/orm/session_basics.html)、[FastAPI function 作用域依赖](https://fastapi.tiangolo.com/advanced/advanced-dependencies/)、[PostgreSQL 行锁](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)、[READ COMMITTED](https://www.postgresql.org/docs/current/transaction-iso.html#XACT-READ-COMMITTED)、[Argon2id 验证器](https://argon2-cffi.readthedocs.io/en/stable/api.html)。核对日期 2026-11-17。

## 9. ER 图与表结构图

`docs/er-diagram.drawio` 为当前源文件，`er-diagram.pdf` 含两页。图中保留结构与关系，字段与约束详见 `docs/data-dictionary.md`；符号和业务说明如下，保留在交接文档中。修改后从源文件重新导出，保留已完成的手动排版。


### Diagram notation and service rules

- PK: primary key; FK: foreign key; UQ: unique constraint; ?: nullable. All other columns are NOT NULL.
- Circle: zero; bar: one; crow foot: many. Endpoint symbols show minimum and maximum cardinality.
- R01-R09 identify the nine foreign-key relationships. Connectors join tables, not individual column rows.
- In the conceptual view, rectangles are entities, ellipses are attributes, underlines mark primary keys, and diamonds are relationships. Arrows to diamonds show at most one partner; thick lines show total participation.
- Each reservation has at most one loan because loans.reservation_id is unique. The return operator is optional until return.
- Intervals use [start_at, end_at). ACTIVE still requires reservation-conflict checks. Overdue is derived from time and outstanding loans.
- Roles, cross-table state consistency and concurrent writes are checked by services using the shared unit-row lock.
