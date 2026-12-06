# LabQueue 协作者交接

日期：2026-12-01。适用于接手课程收尾的组员或新 AI 对话。本文件不授予自动推送、合并、发消息或真实 GPU 操作权限；各自按用户授权执行。

## 先知道我们做到哪里

本地双卡模拟的 16 个 Story 已实现并完成故事级验收，当前 Sprint 全部标记 `done`。最后一个 Story 4.6 在 [PR #20](https://github.com/108Rocket/LabQueue/pull/20)，已合入 `main@1df2862`。前 15 个故事的基线是 `a731b33`，第 16 个故事的收尾提交是 `c4070e9`，其代码和测试的独立复审对象是 `453501a`。

| 范围 | 已有能力与证据入口 |
| --- | --- |
| Epic 1：1.1–1.3 | 可信身份提交、幂等回执、全局 FIFO/本人队位、任务和私有输出隔离；tests/test_submissions.py 及对应故事卡 |
| Epic 2：2.1–2.4 | 两张模拟 GPU 的完整观测、观测失效关闭准入、原子领取和单卡租约、唯一启动、结束/OOM 失败与释放；tests/test_dispatch.py |
| Epic 3：3.1–3.3 | 真实本人取消入口、封存旧请求、取消与启动竞争、事实未知保留原卡、故障隔离；tests/test_cancellations.py 和页面套件 |
| Epic 4：4.1–4.6 | 到期与启动竞争、原序回队、防旧领取重放、持久记录失败时关闭准入、取消后迟到恢复零写入、跨进程崩溃重放；tests/test_dispatch.py、tests/test_crash_replay.py |

最新独立复审：Python 305 项通过（含 12 项崩溃重放专项）、页面 72 项通过；4 项临时变异对照单列。8 个进程场景的三项一致性计数均为零。见 [Story 4.6](../_bmad-output/implementation-artifacts/spec-4-6-用崩溃重放验证一致性门槛.md) 和 [JSONL](../_bmad-output/implementation-artifacts/story-4-6-crash-replay.jsonl)。这些结果不代表所有 UX 已人工验证、全部课程交付完成或真实 GPU 可用。

## 接手前核对分支

[PR #20](https://github.com/108Rocket/LabQueue/pull/20) 已于 2026-12-01 合入 main（`1df2862`）。rare 的工作分支为 `codex/rare-ux`，交接材料见[浏览器复核记录](ux-review/README.md)和[使用指南](user-guide.md)。从最新 main 开自己的 `codex/` 分支。不要从主目录仍停留的旧 `codex/story-2-1` 开始实现；各 Story 使用独立 worktree，分支被占用时打开对应工作区，不强制切换或删除它。

本轮工作区是 `LabQueue-story-4-6`，其上级与原 `LabQueue` 项目相同。接手时先检查：

```powershell
git status --short --branch
git log -3 --oneline
git worktree list
```

原 `LabQueue` 工作区有未提交的 AGENTS.md 修改及未跟踪文档，属于待核对的既有内容。不要执行清理、强制重置或覆盖；更新项目规则时先比较这些内容。

## 可以领取的任务包

以下是建议，不代表成员已接受。详细验收条件见 [剩余任务清单](remaining-tasks.md)。领取时在团队记录中写明负责人、基线、范围和交付文件，避免多人同时改相同文档。

| 任务包 | 建议领取者 | 输入与交付 |
| --- | --- | --- |
| A：浏览器 UX | rare | 读取 DESIGN.md、EXPERIENCE.md、线框及 Story 3.1/3.2/4.2；实际检查取消/封存、未知结果、刷新乱序、回队、换号、焦点。交付逐项步骤、实际结果、脱敏截图和缺陷清单；不得用自动化测试结果冒充人工浏览器体验。 |
| B：综合验收与安装 | Clever | 汇总 GATE-01–04、NFR-01/02 的提交与证据；重点查实际取消的权限正反对照。按 README 在干净环境复现安装运行，记录版本和命令。已有证据先复核，只补缺口或受变更影响的测试。 |
| C：实验 A 与复盘 | Clever 组织，Vamsinger 操作，108Rocket 复核 | 先提交难度匹配、输入隔离和计数规则方案；两条路径由同一人在同日同模型同宿主操作。保留原始证据和五项指标，再写复盘。不能把已完成故事伪装成已做过实验。 |
| D：技术与证据复核 | 108Rocket 协作 | 核对架构、事务边界、单工作进程限制、安装说明及 NFR 证据。审查页面版本整数上限等未闭环项，提出有依据的处理或范围建议；不启用真实 GPU。 |
| E：文档与最终集成 | Vamsinger 统筹 | PR #20 合并核对；决策日志去重索引；过期状态更新；真实贡献、模型声明及最终交付入口。根据真实记录完成 Epic/Sprint/M3/M4 收尾，不倒填历史。 |

协作者已有 UX 文档和评审贡献继续保留原署名。Vamsinger 本轮实际承担了规划裁决、16 个故事的 AI 协作实施推进、独立复审/修复安排及 PR 集成；这不意味着代码全由其手写，也不取消其他成员的真实贡献。

## 必须保留的产品与测试边界

- 本地服务绑定 `127.0.0.1`，仅一个工作进程；取消、派发、启动等入口共享应用创建的 `SubmissionStore`。跨重启是旧进程退出后新进程接手，不是多实例并发部署。
- 命令只是合成任务数据，没有执行真实用户命令。真实 GPU、训练、主机重启和权限调整不在交接任务内。
- 观测失败/过期或执行事实未知时不能当作卡空闲；未知执行继续保留原卡。取消与启动按事务提交顺序裁决，不按点击或回执先后裁决。
- 普通刷新只读；取消结果未知不能自动重发或显示已取消。封存旧请求需要用户主动确认；列表/详情共用服务端快照版本，旧响应不能回退状态。
- 测试与证据使用临时数据库、合成账号及测试标记，不使用真实私有任务、凭据或数据集。不修改已有用户数据库来制造验收画面。
- 没有执行的测试写“待验证”；子集不重复计数；临时变异的预期失败单列，不混入产品故障或普通通过数。

## 环境与验证入口

首次安装和服务启动按 [README](../README.md) 与 [setup](setup.md)；不要为了单个项目修改全局 PATH。已有环境中：

```powershell
. ./scripts/env.ps1
uv run --locked python scripts/check_env.py
uv run --locked ruff check .
uv run --locked pytest -q
node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs
```

测试计数绑定提交；新增测试后应据实变化。文档改动只需适当的链接、事实和差异检查，不能把引用历史测试写成本轮复跑。

## 协作者交回时提供什么

1. 工作分支、完整提交号、任务包和修改文件。
2. 对应 FR/NFR/AC/ADR 或课程要求；注明覆盖范围和未覆盖项。
3. 实际命令、环境、通过/失败结果；浏览器验收附操作步骤和脱敏截图。
4. 缺陷的复现输入、预期/实际、修复前后证据，或未解决原因。
5. AI 工具、实际模型/版本、用途与人工判断；个人实际贡献说明。
6. 工作区状态及 PR 链接（获授权推送后）。不要自行把未评审工作或整个 M4 标记为通过。

## 必读入口

- [课程要求](course-requirements.md)：不汇报、不录屏、不做实验 B；实验 A 和项目复盘仍需完成。
- [剩余任务](remaining-tasks.md)：当前收尾列表及明确的完成条件。
- [项目上下文](../_bmad-output/project-context.md)、[架构](../_bmad-output/planning-artifacts/architecture.md)、[Epic/Story](../_bmad-output/planning-artifacts/epics.md)。部分开头进度仍旧，不能覆盖后续带日期的验收结论。
- [Sprint](../_bmad-output/implementation-artifacts/sprint-status.yaml)、[决策日志](../decision-log.md)、[延期工作](../_bmad-output/implementation-artifacts/deferred-work.md)。延期条目应查后续闭环，不重复开发。
- [UX 设计](../_bmad-output/planning-artifacts/ux-designs/ux-LabQueue-2026-11-19/DESIGN.md)、[交互说明](../_bmad-output/planning-artifacts/ux-designs/ux-LabQueue-2026-11-19/EXPERIENCE.md)、[线框](../_bmad-output/planning-artifacts/ux-designs/ux-LabQueue-2026-11-19/wireframes.md)。
