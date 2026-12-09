# G-I · 108Rocket 工作区与领取回执

**本地环境检查通过，108Rocket 已确认领取，待 Clever 复核。** 检查日期为 2026-12-08（UTC+8），在 Windows 本机实际执行。

## 仓库与基线

- 工作区为 `F:/Postgraduate Eng/Homework/LabQueue-closeout`，分支为 `codex/closeout-intake`。新克隆的 `main`、`origin/main` 与分支起点均为 `80414a0c13bb767fc8905b10ca5a6ac1bfda8bae`，也是 `check_env` 的验证对象。
- 新克隆的 `origin`（读取和推送地址）为 `https://github.com/108Rocket/LabQueue.git`。`git ls-remote --exit-code <origin> refs/heads/main` 用分别核对过的 SSH 和 HTTPS 地址读取同一完整提交号，均退出 `0`。新克隆的仓库级 `user.name` 为 `108Rocket`，远端写入权限待实际授权的提交阶段处理。
- 原目录 `F:/Postgraduate Eng/Homework/LabQueue` 保留在 `ux/rocket-v1`，HEAD 为 `07f92aaadaa7ad452b6d77ab7f88814f7692b10a`。其未跟踪目录 `_bmad-output/planning-artifacts/architecture/` 仍在，已通过同级独立克隆保护原工作区。新克隆建分支前已通过 `git worktree list --porcelain` 和分支列表排查占用。
- F 盘是 exFAT，普通 `git status --short --branch` 因文件系统不记录所有权而退出 `128`。本次用精确到新目录、仅对该次命令生效的 `-c safe.directory` 完成 Git 操作。系统和用户级 Git 配置未改动。

~~~powershell
git -c "safe.directory=F:/Postgraduate Eng/Homework/LabQueue-closeout" -C "F:/Postgraduate Eng/Homework/LabQueue-closeout" status --short --branch
~~~

已阅读仓库的 `AGENTS.md`、README、环境说明、课程要求、项目上下文与实际安装脚本，以及仓库外的教程 00、02 和 108Rocket 手册。README、Sprint 状态和既有验收材料记录了 4 个 Epic 下 16 个模拟 Story 的实现，Sprint 中 16 个 Story 条目均为 `done`。M1/M2 有组内评审记录，课程教师签核状态仍待核实。[README](../../../README.md) · [Sprint 状态](../../../_bmad-output/implementation-artifacts/sprint-status.yaml) · [组内评审](../../../_bmad-output/planning-artifacts/m2-readiness-preflight.md) · [既有模拟综合验收](../../clever-acceptance.md)

`git merge-base --is-ancestor 80414a0c13bb767fc8905b10ca5a6ac1bfda8bae HEAD` 退出 `0`。使用 `Get-FileHash -Algorithm SHA256` 逐项与原清单比对，实验 A 总清单 41 个文件、首交清单 24 个文件均匹配。外部首审、指标和结论仍待对应任务处理。[实验 A 归档入口](../../experiments/experiment-a-2026-12-07/README.md) · [总清单](../../experiments/experiment-a-2026-12-07/SHA256.json) · [首交清单](../../experiments/experiment-a-2026-12-07/first-delivery/SHA256.json)

## 安装和验证

本机为 Windows 10（版本号 `10.0.19045`），PowerShell `7.6.9`，Git `2.39.1.windows.1`。默认 `python` 为 `3.10.9`，基础解释器复用本机已有的 Codex Python `3.12.14`，项目虚拟环境实测同为 `3.12.14`。Node.js `24.19.0`、npm `11.17.0`、uv `0.13.0`、BMAD `6.12.1`。

| 实际命令或检查 | 退出码与结果 |
| --- | --- |
| `./scripts/bootstrap.ps1 -PythonCommand $pythonPath -SkipBmad` | `0`。`$pythonPath` 指向已有 Codex Python 3.12.14。脚本安装项目内 uv、加载 `scripts/env.ps1`、执行 `uv sync --locked --python 3.12` 和一次 `check_env`。硬链接失败后自动改为复制，安装成功。 |
| `npm.cmd ci` | `0`。按 `package-lock.json` 安装 100 个包。npm 报告 `glob@11.1.0` 已弃用及 5 项已知漏洞（4 项中危、1 项严重）。影响待评估，锁文件保持原版本。 |
| `npm.cmd ls bmad-method --depth=0` | `0`，输出 `bmad-method@6.12.1`。克隆已包含受 Git 跟踪的 `_bmad/` 配置及 `.agents/skills/`，因此保留仓库自带的 BMAD 工作区，跳过重新生成配置。 |
| `. ./scripts/env.ps1` 后执行 `uv --version`、`node --version`、`npm.cmd --version` | 三条命令均为 `0`，分别输出 `uv 0.13.0 (4ecd0eff2 2026-10-09 x86_64-pc-windows-msvc)`、`v24.19.0`、`11.17.0`。PATH 调整仅作用于执行终端。 |
| 新 PowerShell 调用先执行 `. ./scripts/env.ps1`，再执行 `uv run --locked python scripts/check_env.py` | `0`。脚本使用临时 SQLite 和 FastAPI 测试客户端，检查首页、健康接口、允许的写入路由及真实 GPU 执行边界。实际输出如下。 |
| `git diff --name-status HEAD --`、`git diff --exit-code HEAD -- uv.lock package-lock.json _bmad .agents/skills docs/experiments/experiment-a-2026-12-07` | 均为 `0`，均无差异输出。含安装在内，受 Git 跟踪的文件改动清单为空。写回执前 `git status --porcelain=v1 --untracked-files=all` 也为空。 |

### `check_env` 实际输出

~~~text
F:\Postgraduate Eng\Homework\LabQueue-closeout\.venv\Lib\site-packages\fastapi\testclient.py:1: StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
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
~~~

本回执保存本次自动化观察，命令实现见 [check_env.py](../../../scripts/check_env.py) 与 [bootstrap.ps1](../../../scripts/bootstrap.ps1)。业务全量测试、人工浏览器体验、性能和真实 GPU 验证均未在 G-I 执行，沿用对应任务各自的证据记录。

### 已核对的 BMAD 技能

在新克隆的 `.agents/skills/` 找到 29 个包含 `SKILL.md` 的技能目录，并读取了 `bmad-help` 的本地名称声明。当前记录为文件核对结果。

~~~text
bmad-advanced-elicitation
bmad-agent-analyst
bmad-agent-architect
bmad-agent-dev
bmad-agent-pm
bmad-agent-ux-designer
bmad-architecture
bmad-brainstorming
bmad-build
bmad-build-auto
bmad-code-review
bmad-correct-course
bmad-create-epics-and-stories
bmad-customize
bmad-deep-recon
bmad-forge-idea
bmad-help
bmad-party-mode
bmad-prd
bmad-prfaq
bmad-product-brief
bmad-project-context
bmad-qa-generate-e2e-tests
bmad-retrospective
bmad-review
bmad-spec
bmad-sprint-planning
bmad-ux
bmad-walkthrough
~~~

## 本人确认与交回

- 108Rocket 于 2026-12-09 确认，当时在界面看到的推理配置与当前统筹会话相同。核对当前统筹会话元数据，模型为 `gpt-6.2-sol`，推理设置为 `medium`。独立执行 G-I 的会话元数据显示模型为 `gpt-6.2-sol`，推理设置为 `xhigh`。分别保留本人确认和两个会话的配置来源。[统筹会话](codex://threads/01a1f3be-d1c6-7312-bae7-8853b3019d99) · [G-I 执行会话](codex://threads/01a2537a-a394-7582-bf61-1fa3f014e014)
- 本人领取及确认日期：108Rocket 于 2026-12-08 在收尾统筹会话确认领取任务，并授权六个文件随 P1 提交。[收尾统筹会话](codex://threads/01a1f3be-d1c6-7312-bae7-8853b3019d99)
- 复核：Clever，待复核。复核对象及结论由 Clever 填写。
- F01「建立进度入口并接收未提交材料」在同一阶段分支的独立会话中处理。G-I 回执随 P1 PR 交回。
