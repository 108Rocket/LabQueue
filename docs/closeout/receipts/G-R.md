# G-R · 准备自己的工作区并确认领取

**归档说明**　本人确认和测试输出中的本机路径统一替换为 `<项目根目录>`。保留原日期、版本、退出码及确认内容。

2026-12-09（北京时间）。rare 已确认领取 G-R，本地环境检查通过，待 **108Rocket** 复核。交付文件为本回执 `docs/closeout/receipts/G-R.md`。

## 本人确认与会话设置

- rare 在本次会话核对了项目目录 `<项目根目录>`、操作者 `rare` 和 origin `https://github.com/108Rocket/LabQueue.git`，回复「三项均正确，我确认领取 G-R」。
- rare 将会话设置的填写交给 Codex。本次会话运行记录中的模型为 `gpt-6.2-sol`，推理设置为 `ultra`。界面显示文案未核实。

## 仓库与基线

- `git rev-parse --show-toplevel` 确认上述项目目录，`git remote -v` 确认 `origin` 的 fetch 和 push 地址相同。开始时位于 `codex/rare-ux`，提交为 `d03f1d7c8a1537a65c7fb328bc368839363feb97`。`git status --porcelain=v1 --untracked-files=all` 无输出。`git worktree list --porcelain` 只列出该目录，目标分支当时不存在。
- 19:39:39，`git ls-remote --exit-code origin refs/heads/main` 查得 `80414a0c13bb767fc8905b10ca5a6ac1bfda8bae`。首次直连超时（退出码 `1`），随后仅给当次 Git 命令传入 Windows 已有的代理（`git -c http.proxy=<已有系统代理>`），查询与 `git fetch --no-tags origin refs/heads/main:refs/remotes/origin/main` 均成功（退出码 `0`）。GitHub API 与回执写入前的再次查询返回同一 SHA。
- 创建分支前执行 `git merge-base --is-ancestor 80414a0c13bb767fc8905b10ca5a6ac1bfda8bae $actualMain`，其中 `$actualMain` 是已获取的 `origin/main` 完整 SHA，检查退出码为 `0`。从该 SHA 执行 `git switch --no-track -c codex/closeout-ux 80414a0c13bb767fc8905b10ca5a6ac1bfda8bae`，退出码 `0`，切换后工作区干净。旧分支仍指向原提交。[实验 A 归档](../../experiments/experiment-a-2026-12-07/README.md)
- 已阅读附件完整提示词、教程 00、02、rare 手册，以及仓库规则、README、环境说明、课程要求、项目上下文和环境脚本。基线的 README 和 Sprint 状态记录了 16 个模拟 Story 均为 `done`，M1/M2 有组内评审记录。该证据用于核对旧文档的进度描述。[README](../../../README.md) · [Sprint 状态](../../../_bmad-output/implementation-artifacts/sprint-status.yaml)

## 环境与安装

本机为 Windows x64（10.0.26200.0），PowerShell 7.6.9，Git 2.56.0.windows.4。实际版本为 Python 3.12.14、Node.js 24.22.3、uv 0.13.0、npm 11.17.0、BMAD 6.12.1（core、bmm，Codex 集成）。

| 操作 | 实际结果 |
| --- | --- |
| `./scripts/bootstrap.ps1 -PythonCommand $labQueuePython -SkipBmad`，其中 `$labQueuePython` 指向 Codex 随附的 Python 3.12.14 | 退出码 `0`。原有 `.venv` 可用但缺少 Ruff 和项目包，项目内缺 uv。脚本安装 uv，加载 `scripts/env.ps1`，执行 `uv sync --locked --python 3.12` 及环境检查。 |
| 从 npm 官方 registry 取 11.17.0 发行包，校验 SHA-512 后解包至 `.tools/npm` | 校验成功。`node ./.tools/npm/package/bin/npm-cli.js --version` 输出 `11.17.0`。 |
| `node ./.tools/npm/package/bin/npm-cli.js ci --ignore-scripts --cache ./.tools/npm-cache --no-audit --no-fund` | 退出码 `0`，按 `package-lock.json` 安装 100 个包。`npm ls bmad-method --depth=0` 核对到 `bmad-method@6.12.1`。npm 报告锁定的 `glob@11.1.0` 已弃用。 |
| `git diff --name-status 80414a0c13bb767fc8905b10ca5a6ac1bfda8bae --` | 安装后无已跟踪文件差异。复用仓库现有 BMAD 工作区，跳过其安装器。`.venv/`、`.tools/` 和 `node_modules/` 均被 Git 忽略。 |

`.agents/skills` 下的 29 个技能目录均有可读的 `SKILL.md`。

- `bmad-advanced-elicitation`、`bmad-agent-analyst`、`bmad-agent-architect`、`bmad-agent-dev`、`bmad-agent-pm`、`bmad-agent-ux-designer`、`bmad-architecture`、`bmad-brainstorming`。
- `bmad-build`、`bmad-build-auto`、`bmad-code-review`、`bmad-correct-course`、`bmad-create-epics-and-stories`、`bmad-customize`、`bmad-deep-recon`、`bmad-forge-idea`、`bmad-help`、`bmad-party-mode`。
- `bmad-prd`、`bmad-prfaq`、`bmad-product-brief`、`bmad-project-context`、`bmad-qa-generate-e2e-tests`、`bmad-retrospective`、`bmad-review`、`bmad-spec`、`bmad-sprint-planning`、`bmad-ux`、`bmad-walkthrough`。

## `check_env` 实测输出

以下命令于 2026-12-09 19:41:48（北京时间）在 `codex/closeout-ux@80414a0c13bb767fc8905b10ca5a6ac1bfda8bae` 的仓库根目录执行。

```powershell
. ./scripts/env.ps1
uv --version
uv run --locked python --version
node --version
node ./.tools/npm/package/bin/npm-cli.js --version
$env:PYTHONUTF8 = '1'
uv run --locked python scripts/check_env.py
```

四项版本命令及 `check_env` 均返回 `0`。下方保留 `check_env` 的实际输出。

```text
<项目根目录>\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
  from starlette.testclient import TestClient as TestClient  # noqa
PASS: Python 3.12.14, homepage, health and execution boundary
  fastapi==0.143.0
  jinja2==3.1.6
  sqlalchemy==2.1.4
  uvicorn==0.54.0
  httpx==0.28.1
  pytest==9.1.1
  ruff==0.17.0
Scope: local startup check only; no GPU probe, job, training or benchmark was run.
check_env exit: 0
```

本次自动检查使用临时 SQLite 数据库，通过进程内测试客户端核对首页、健康接口和允许的写入路由。人工浏览器补验留待 F03。

## 复核与下一项

本地回执待 108Rocket 复核，随 rare 首个成果 PR（P2-R）交回。本次未提交、推送或更新项目总表。

下一项为 **F03 · 亲自完成浏览器体验补验**，前置为 G-R 和 F01 的共享产物合入 `main`。当前核对的 `main` 未包含 `docs/course-closeout-status.md` 或 `docs/closeout/receipts/F01.md`，等待 108Rocket 的 F01 共享产物。
