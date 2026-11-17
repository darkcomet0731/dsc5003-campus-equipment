# 用 Git 仓库交接

四个人共用一个仓库。仓库保存代码、SQL、图和说明；每个人在自己的电脑运行后端和 PostgreSQL。上传 SQL 脚本不会自动同步某台电脑里已经运行的数据库。

## 1. 上传哪个文件夹

以 `dsc5003-a-handoff` 为项目根目录，打开后应直接看到 `backend/`、`database/`、`docs/`、`scripts/`、`tests/`、`benchmarks/`、`results/` 和 `README.md`。后续由 C 加入 `frontend/`，B/D 在同一项目内接续开发。

把这些实际文件放进仓库，方便查看修改和合并。压缩包用于留档，不必作为仓库中的主交付物。

`.gitignore` 已排除本机 `.env`、虚拟环境、缓存、日志和 draw.io 的 `.bkp` 备份。`backend/.env.example` 会保留。三个人工演示账号按已约定的交接方式记录在演示说明中；真实数据库密码和 JWT 密钥各自在本机配置。

`results/package-manifest.json` 用于本地交付包校验，保留在文件夹中并从 Git 忽略；仓库通过 Git 提交记录版本。原始测试结果、执行计划及实验 CSV 仍上传。

## 2. 首次上传到全新空仓库

先在选定的平台建立小组仓库，按课程及小组约定选择可见性，并邀请其余三位成员获得写入权限。以下命令适用于远端尚无提交的空仓库。

在项目根目录打开 PowerShell，执行到首次提交：

```powershell
git init -b main
git add .
git status --short
git diff --cached --stat
git commit -m "Add database and equipment module"
```

检查暂存列表应包含代码、SQL 和文档，不应包含 `.env`、`.venv` 或真实密钥。若 Git 提示缺少姓名和邮箱，在当前仓库配置自己的提交身份，再重新提交：

```powershell
git config user.name "Your Name"
git config user.email "your-email@example.com"
```

将下面的 `REPOSITORY_URL` 替换为实际地址，再上传：

```powershell
git remote add origin "REPOSITORY_URL"
git push -u origin main
```

如果 `origin` 已经存在，先用 `git remote -v` 核对地址。平台登录按 Git 的提示完成。

## 3. 仓库已有 README 或其他成员代码

已有远端提交时，先克隆仓库，再创建 `feat/a-equipment` 分支。把交付文件复制到克隆目录时逐项核对现有文件；共同使用的入口、模型、依赖和说明需合并现有内容。

```powershell
git clone "REPOSITORY_URL"
```

进入克隆后的项目目录，复制并合并交付文件后执行：

```powershell
git switch -c feat/a-equipment
git add .
git diff --cached --stat
git commit -m "Integrate database and equipment module"
git push -u origin feat/a-equipment
```

发起 Pull Request 或 Merge Request，由组员检查后合入 `main`。首次导入共同文件时，先约定好由谁负责合并。

## 4. B 如何接着做

A 的基础交付合入 `main` 后，B 克隆或更新仓库，从最新 `main` 创建自己的分支：

```powershell
git switch main
git pull --ff-only
git switch -c feat/b-reservations
```

B 先读 `docs/handoff-to-b.md`，再按根目录 README 建立虚拟环境、生成自己的 `.env`、连接专用空数据库并运行初始化。最终预约和借还接口继续使用已有模型、会话和设备行锁。

## 5. 四个人如何同时修改

- `main` 保存已经合并且可启动的版本。
- A 使用 `feat/a-equipment`，维护结构、迁移、设备模块、ER 图和数据字典。
- B 使用 `feat/b-reservations`，负责登录整合与预约借还；交接后统筹后端入口的路由注册。
- C 使用 `feat/c-frontend`，负责页面，并统筹演示视频录制和剪辑。
- D 使用 `feat/d-stats`，负责统计与最终实验，与 A 确认索引。

每次功能完成后提交并推送自己的分支，通过 Pull Request / Merge Request 合并。多人需要改后端入口、模型或依赖时先在组内协调；表结构变更同时更新 SQL、模型、字典和图。

建议 B 首次验收：能初始化、能登录三个人工账号、能运行设备查询和维护流程，并能理解统一事务和加锁方式。Git 上传完成不等于 B 已完成接入验收。

## 当前状态

本包已准备好 Git 忽略规则与交接说明。尚未提供实际远端仓库地址，因此本次没有创建远端仓库或推送文件。

参考：[GitHub 首次上传](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)、[GitHub 分支协作流程](https://docs.github.com/en/get-started/using-github/github-flow)、[Git 忽略规则](https://git-scm.com/docs/gitignore)。
