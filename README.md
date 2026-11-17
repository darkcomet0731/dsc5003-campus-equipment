# DSC5003：A 数据库与设备管理模块交付

小组仓库：https://github.com/darkcomet0731/dsc5003-campus-equipment。协作步骤见 [Git 交接说明](docs/git-handoff-guide.md)。
2026-11-17。按 B 已确认的技术约定实现：FastAPI、SQLAlchemy 2.x 同步 Session、PostgreSQL、READ COMMITTED、设备实物行锁、JWT Bearer、Argon2id。
本包已按完整 A1-A6 复核，独立开发交付已齐；B/C/D 联调、最终索引决策、报告合并和 C 统筹的录屏仍待完成。完整状态见 **docs/a-completion-audit.md**。本包可以独立启动、登录演示账号并运行设备管理接口。B 接入后继续实现预约、取消、领取和归还；这些业务接口不包含在 A 的交付范围内。

## 交给 B 的内容

| Deliverable | Location |
|---|---|
| Schema and demo initialization | `database/schema.sql`, `database/seed_demo.sql` |
| Seven SQLAlchemy 2.x models | `backend/app/models/__init__.py` |
| PostgreSQL connection and synchronous transactions | `backend/app/core/config.py`, `database.py`, `backend/.env.example` |
| Shared row lock and availability predicates | `backend/app/services/availability.py` |
| Equipment routes and services | `backend/app/routers/equipment.py`, `services/equipment.py` |
| Authentication dependencies and reference login | `backend/app/core/dependencies.py`, `security.py`, `routers/auth_reference.py` |
| Pinned dependencies | `backend/requirements.txt`, `requirements-dev.txt`, `requirements.lock.txt` |
| API documentation | `docs/api-equipment.md`, `docs/openapi.json` |
| Separate demo credentials | `docs/demo-guide.md`, `docs/demo-accounts.json`; SQL stores Argon2id hashes only |
| B integration guide | **Read `docs/handoff-to-b.md` first** |
| Data dictionary and ER diagrams | `docs/data-dictionary.md`, `er-diagram.drawio`, `er-diagram.pdf` |
| Tests and evidence | `tests/`, `results/pytest.xml`, `http-smoke.json`, `validation-summary.json` |
| Candidate indexes and example SQL | `database/indexes.sql`, `example_queries.sql` |
| A1-A6 completion audit | `docs/a-completion-audit.md` |
| Index plans and read/write precheck | `benchmarks/verify_indexes.py`, `docs/index-precheck.md`, `results/index-precheck/` |
| Report draft and technical notes for C | `docs/report-database-section.md`, `video-a-script.md` |
| Git repository handoff guide | `docs/git-handoff-guide.md`, `.gitignore`, `.gitattributes` |
| Reproducible diagram exports | `scripts/render_er.py`, `backend/requirements-diagrams.txt` |

数据库结构仍为七张表、36 个字段、九个外键，ER 图可在老师推荐的 draw.io 中编辑。两页图分别为 Conceptual ER 与 Relational Schema，全部图中文字为英文；当前交付修订版为 v1.2。

## 从新环境启动

需要 Python 3.11 或以上，以及可连接的 PostgreSQL。本包实测环境为 Windows / Python 3.11 / PostgreSQL 18.6；其他版本请运行同一组验收。

在本包根目录执行：

```powershell
python -m venv .venv
& .venv/Scripts/python.exe -m pip install -r backend/requirements.lock.txt
& .venv/Scripts/python.exe scripts/init_env.py
```

然后编辑 `backend/.env`，按 B 的环境填写 `DATABASE_URL`。例如：

```text
DATABASE_URL=postgresql+psycopg://dsc5003_app:你的数据库密码@127.0.0.1:5432/dsc5003
```

若密码含 `@`、`:`、`/` 等 URL 保留字符，需要先进行 URL 编码。`.env.example` 只是格式示例；`init_env.py` 会生成随机 JWT 密钥，不覆盖已有 `.env`。

先用数据库管理员或数据库客户端建立一个专用空数据库。已具备 `createdb` 命令且应用用户有建库权限时，可执行：

```powershell
createdb -h 127.0.0.1 -U dsc5003_app dsc5003
& .venv/Scripts/python.exe scripts/init_database.py
```

初始化脚本先建表再导入演示数据；发现已有表或已有数据时会停止，不删除或覆盖。也可以使用 psql 按顺序执行两个 SQL 文件，指定 `-v ON_ERROR_STOP=1`。

启动 API：

```powershell
Set-Location backend
& ../.venv/Scripts/python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

- Swagger：`http://127.0.0.1:8000/docs`
- 运行检查：`http://127.0.0.1:8000/health`
- 使用 `POST /auth/login` 获取 token，再在 Swagger 的 Authorize 中粘贴 token。
- 管理员修改接口受 JWT 和数据库中的 ADMIN 角色保护。

## 若使用了上一版初稿数据库

表结构未新增字段，旧建表结构可继续核对使用。旧版演示账号使用不可登录的占位值时，执行：

```powershell
& .venv/Scripts/python.exe scripts/update_demo_passwords.py
```

它只更新三个人工演示账号的密码哈希；账号缺失或角色不符时整笔回滚，不重置预约和设备数据。

## 测试

**测试会清空专用测试库的 public schema，并在每个测试前重置七张表。不要指向开发或演示数据库。** 脚本要求数据库名以 `dsc5003_a_test` 开头，否则拒绝运行。

```powershell
$env:DSC5003_TEST_DATABASE_URL='postgresql+psycopg://测试库用户:测试库密码@127.0.0.1:5432/dsc5003_a_test'
& .venv/Scripts/python.exe -m pytest -q tests --junitxml=results/pytest.xml
```

测试真实连接 PostgreSQL，没有使用 SQLite 代替锁语义。本次英文修订版复测 62 项通过，记录在 results/pytest-language.xml；此前 62 项复核及原交接版 42 项记录仍保留。具体用例见 docs/validation.md 与 results/validation-summary.json。

## 索引和交接边界

初始化基线只有主键、唯一约束索引。indexes.sql 提供四个可选候选索引；本轮补齐一组固定种子的 10,000 笔预约预验证，保存六份实际执行计划、读写计时与空间对比。结果和边界见 docs/index-precheck.md。最终保留项及多规模实验仍应与 D 联合确认。

B 的最终预约/借还接口、C 的页面和 D 的统计及规模实验仍需后续联调。本包中的登录路由是可运行参考，B 可以复用；不要同时注册另一套同路径登录路由。提交格式、视频时长等仍以老师原始项目说明为准。
