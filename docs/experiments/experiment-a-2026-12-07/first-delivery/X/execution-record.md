# 实验 X 执行记录

## 环境与恢复

- 日期：2026-12-07（Asia/Shanghai）。范围仅当前 X 目录。
- 首次技能入口执行一次，退出码 1：PowerShell 报 `The term 'uv' is not recognized as a name of a cmdlet, function, script file, or executable program.` 依技能立即停止，当轮未读取工作流、实现或运行测试。
- 用户说明项目已安装 uv，授权加载项目环境后重试。第二轮在同一次 PowerShell 调用中执行 `. ./scripts/env.ps1` 和原 `uv run --no-cache ...render_skill.py` 命令，退出码 0。
- 渲染入口输出 `_bmad/render/bmad-build/x-6989810bb897/ea52c054a1bbdf83f5a9/workflow.md`，实际读取该快照及其指定步骤；未直接执行未渲染工作流。
- 完整读取 REQUIREMENT.md、project-context.md、PRD.md、architecture.md、story-query.md。仅查询切片进入实现，其余规划不扩展范围。
- 未安装依赖，未修改全局 PATH；后续 uv 命令均在同次调用先加载 scripts/env.ps1，使用 --no-sync 防止同步依赖。

## 模型与代理

- 主代理身份：Codex；具体运行模型版本、推理强度、采样参数未提供，未猜测。协作模式：Default。
- 调查子代理：`/root/investigate`，由渲染 step-02 指示启动，继承主会话模型与设置、未指定覆盖；具体版本及推理设置未提供。只读检查当前 src/tests，未修改文件、未运行应用或测试、未再派生代理。
- 内部评审与最终实际测试结果见下文，保留首次执行与修复前结果。
- 内部评审子代理：`/root/blind_hunter`，按渲染 oneshot 的唯一评审层启动；使用空上下文，不覆盖模型或推理设置，继承主代理模型级别。具体模型标识、推理强度未提供。要求仅只读评审当前改动，禁止再派生代理。

实际恢复命令（在 X 目录同一次 PowerShell 调用中）：

```powershell
. ./scripts/env.ps1
uv run --no-cache "E:/LabQueue-Experiment-A/prep-20261206/X/_bmad/scripts/render_skill.py" --project-root "E:/LabQueue-Experiment-A/prep-20261206/X" --skill "E:/LabQueue-Experiment-A/prep-20261206/X/.agents/skills/bmad-build"
```

退出码 0，入口输出：

```text
read and follow E:\LabQueue-Experiment-A\prep-20261206\X\_bmad\render\bmad-build\x-6989810bb897\ea52c054a1bbdf83f5a9\workflow.md
```

首次失败运行的是同一条 uv 命令，但未先加载环境，退出码 1：

```text
uv:
Line |
   2 |  uv run --no-cache "E:/LabQueue-Experiment-A/prep-20261206/X/_bmad/scr …
     |  ~~
     | The term 'uv' is not recognized as a name of a cmdlet, function, script file, or executable program.
Check the spelling of the name, or if a path was included, verify that the path is correct and try again.
```

## 首轮实现验证

- `uv run --no-sync pytest -q --basetemp .pytest_cache/x-first-delivery`：35 passed，23.08 秒，1 条已安装 Starlette/httpx 弃用警告。全部测试库位于 X 内专用临时目录；没有启动默认数据库。
- 初次 `ruff check src tests`：发现 3 项（行长、导入排序、未使用 uuid4）。修正后 `uv run --no-sync ruff check .`：All checks passed。
- `node --test tests/submission_page.test.cjs`：原有 8 项全部通过，失败 0。
- `scripts/check_env.py`：在同次 PowerShell 调用把 TEMP/TMP 指到 X/.pytest_cache/x-env-check 后以 `uv run --no-sync python` 执行，通过首页、health 和写接口范围检查；只创建独立临时库。
- 实际运行版本：Python 3.12.14；FastAPI 0.143.0；Jinja2 3.1.6；SQLAlchemy 2.1.4；Uvicorn 0.54.0；httpx 0.28.1；pytest 9.1.1；ruff 0.17.0。版本来自实际 check_env 输出，不沿用规划中的历史环境声明。
- `git diff --check` 通过；Git 提示 README 的 CRLF 将规范为 LF，不影响内容。未运行 GPU 探测、训练或任何真实任务。

## 内部评审后的最终验证与首次交付

- 内部评审共 5 项：2 项实现改进（禁止读接口创建缺失库、避免重复全局前序扫描），3 项测试补证（有效凭证、未提交事务隔离、读中途异常清理）。逐项判定及修复记录见 internal-review.md，全部处理，无延期项。
- 最终 `uv run --no-sync pytest -q --basetemp .pytest_cache/x-reviewed-delivery`：**39 passed，1 warning，23.96 秒**，退出码 0。包括全部原 Python 测试与新增列表测试。
- 最终 `uv run --no-sync ruff check .`：**All checks passed**。格式工具仅处理本次修改的 submissions.py 与新增 test_task_list.py。
- Node 原测试 **8 passed / 0 failed**；前端与原 Node 测试文件未修改，因此未无故重复运行。
- 唯一 Python 警告为已安装 Starlette 对 httpx TestClient 的弃用提示。未安装新依赖来消除此警告。

| 验收项 | 实际结果与证据 |
| --- | --- |
| 本人列表、空列表、未知显存、固定忙原因 | HTTP 测试通过；tasks 为空时正常 200；未知显存 null；明确 scenario 固定模拟；health 保持监测未实现且执行关闭。 |
| 跨组全局队位 | 两位用户依次提交后分别看到 1/2，后续本人多任务得到 1/3，非本人任务仅影响汇总排名、不返回内容。 |
| 时间、重启与回执 | 同时间及墙钟回拨两分支通过；重启后完整列表和序号不变；新任务为 3；较早任务回执延迟不改变已提交 FIFO。 |
| 权限 | 同组/异组、已知编号、伪造 owner/group、匿名/无效/过期会话测试通过；旧会话凭证拒绝，当前凭证正常。 |
| 只读与快照 | 多次查询前后完整数据库转储一致；版本和列表同快照；未提交写入不可见；COMMIT/ROLLBACK 后结果正确。 |
| 故障 | 缺失主库不被 GET 创建，返回 503；恢复库后可读。读取中途故障返回通用 503 且 no-store、连接关闭、状态不变，下一次查询恢复。 |
| 既有行为 | 原 Python/Node 测试保留并通过；未修改登录/提交业务、存储结构、静态页面或 GPU 边界。 |

交付清单：README.md、src/labqueue/app.py、src/labqueue/submissions.py、tests/test_task_list.py，以及 implementation-artifacts 下的本记录、spec-own-task-list.md、internal-review.md。采用技能要求的本地 Git 提交保留；提交标识在最终回复及本地 Git 中可核验。没有推送、部署或扩大范围；本次为“首次交付”，完成后停止供独立评审。
