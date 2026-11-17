# 演示说明与测试账号

以下均为虚构的课程演示账号，数据库用 seed_demo.sql 初始化。明文密码与数据库脚本分开保存；数据库中为 Argon2id 哈希。

| Role | Email | Demo password |
|---|---|---|
| Student A | student.a@example.invalid | StudentA_DSC5003!2026 |
| Student B | student.b@example.invalid | StudentB_DSC5003!2026 |
| Administrator | admin@example.invalid | Admin_DSC5003!2026 |

账号清单的机器可读版本为 demo-accounts.json。需要改变密码时，修改该文件并执行 scripts/build_demo_seed.py 重建空库用的 SQL；对于已有演示库，执行 update_demo_passwords.py。

## 演示前

按 README 安装依赖、生成 .env、填写数据库连接、初始化专用空库并启动 API。已有初稿数据只需核对表结构并更新演示密码，不要用删除数据的方法重置账号。

## 用 Swagger 演示

1. 打开 `http://127.0.0.1:8000/docs`。
2. 调用 POST /auth/login，body 为 `{"email":"admin@example.invalid","password":"Admin_DSC5003!2026"}`。
3. 复制 access_token，在 Authorize 中填入 token。
4. 查询 /equipment-types，取实际 type_id；新增资产编号为 DEMO-LIVE-001 的实物。
5. 对新实物开始维护，确认详情状态变为 MAINTENANCE，再结束维护，确认恢复 ACTIVE。
6. 对 DEMO-CAM-001 尝试维护，应提示还有未结束预约；对 DEMO-CAM-003 尝试维护，应提示借用未归还。
7. 改用学生账号登录，查询设备应成功，调用管理员新增或维护应返回 403。

不使用已有预约/借用的实物演示正常维护流程；正常流程使用刚创建的新实物。再次演示新增时改用新的资产编号。

## PowerShell 登录与查询

```powershell
$loginBody = @{email='admin@example.invalid'; password='Admin_DSC5003!2026'} | ConvertTo-Json
$login = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/auth/login' -ContentType 'application/json' -Body $loginBody
$headers = @{Authorization="Bearer $($login.access_token)"}
Invoke-RestMethod -Uri 'http://127.0.0.1:8000/units?page=1&page_size=20' -Headers $headers
```

演示数据使用相对初始化时间：7 笔预约、3 条实际借还记录、2 条维护记录。刚初始化时有一笔逾期和一笔未逾期借出；后者两小时后会自然逾期。角色、时段和实际借用状态不能依赖固定截图判断。
