# Git 协作与交接

小组仓库：https://github.com/darkcomet0731/dsc5003-campus-equipment

仓库由 darkcomet0731 管理，可见性为 Private，默认分支为 main。每位成员使用自己的 GitHub 账号参与；仓库管理员在 Settings → Collaborators → Add people 邀请其余成员。

## 1. 下载项目

```powershell
git clone https://github.com/darkcomet0731/dsc5003-campus-equipment.git
Set-Location dsc5003-campus-equipment
```

项目根目录直接包含 backend、database、docs、scripts、tests、benchmarks、results 和 README.md。后续由 C 加入 frontend。

每个人按 README 建立自己的虚拟环境、backend/.env 和本地 PostgreSQL 数据库。Git 共享代码和初始化 SQL；运行中的数据库由各自的环境管理。

## 2. 从 main 创建功能分支

B 开始预约与借还开发时执行：

```powershell
git switch main
git pull --ff-only
git switch -c feat/b-reservations
```

- A：feat/a-equipment，维护数据库结构、迁移、设备模块、ER 图和数据字典。
- B：feat/b-reservations，整合登录、预约借还及后端路由入口。
- C：feat/c-frontend，开发页面并统筹演示视频录制和剪辑。
- D：feat/d-stats，开发统计并完成最终实验，与 A 确认索引。

main 保存已合并且可启动的版本。每次开始新功能前，先更新 main，再创建相应分支。

## 3. 提交并合并修改

在自己的功能分支完成一批修改后执行：

```powershell
git status
git add .
git diff --cached --stat
git commit -m "Implement reservation workflow"
git push -u origin HEAD
```

在 GitHub 发起 Pull Request，由组员查看后合入 main。共同修改后端入口、模型或依赖时，先在组内协调。字段变更同步更新 SQL、模型、数据字典和源图。

## 4. 上传内容

代码、SQL、文档、ER 图、原始测试结果、执行计划和实验 CSV 均纳入版本管理。backend/.env.example 保留为配置示例；本机 .env、虚拟环境、缓存、日志和 draw.io 的 .bkp 备份由 .gitignore 排除。

results/package-manifest.json 保留在本地交付包中用于校验，并从 Git 忽略。三个人工演示账号按小组约定单独记录在演示说明中。

## 5. B 首次接入

先读 docs/handoff-to-b.md，再按 README 配置环境。首次验收包括初始化、三个人工账号登录、设备查询和维护流程，以及统一事务和设备行锁的接入。预约借还代码继续复用已有模型、会话和加锁规则。
