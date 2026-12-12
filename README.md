# LabQueue

面向研究生的共用 GPU 排队项目：一台服务器、两张 L20、多个研究组，普通用户权限部署。

当前已实现本地双卡模拟：可信身份提交、跨组全局 FIFO 排队、本人任务与私有输出、模拟观测和单卡租约、启动与终态、取消竞争及故障恢复。显存可以未知，任务命令仅作为数据保存，未执行真实 GPU 作业。

**2026-12-04 · Clever 分支交付**　PR #20 已合入主线。基于该提交的 14 项模拟验收条件、两项 NFR、真实取消接口及 Windows 安装记录见[综合验收报告](docs/clever-acceptance.md)。BMAD 的 Git 与 Sprint 取证见[项目复盘](retrospective.md)。

**实验 A 进度**　2026-12-07，Vamsinger 完成两路首次交付并归档[源码、会话与统一首审材料](docs/experiments/experiment-a-2026-12-07/README.md)。当时首审和指标统计尚未完成。12 月 12 日，[实验 A 归档复审](docs/closeout/experiment-a-verification.md#独立复审结论)通过。可查阅[实验方案](docs/experiment-a.md)和[五项指标与结论](docs/closeout/experiment-a-results.md)。

**2026-12-13 · 第七阶段验收**　[候选版本 de6bafd 的验收记录](docs/closeout/acceptance-de6bafd/README.md)收录 346 项 Python 测试、119 项页面测试、Chrome 截图、十类课程产物和[故障限制](docs/closeout/acceptance-de6bafd/risk-check.md)。[GitHub 交付回执](docs/closeout/delivery-receipt.md)列出版本、独立复核和证据局限。

**2026-12-13 · 回队专项复验通过**　列表和详情可以同时说明原卡保留和监测异常。[专项评估与复跑方法](docs/closeout/a1-a2-assessment.md)记录了已验证的场景和未覆盖的故障。[课程收尾进度](docs/course-closeout-status.md)单列最终版本验收和 GitHub 交付。

## 本地启动

在仓库根目录为合成账号设置本次本地运行的密码，再启动服务。`demo-a` 属于 `group-a`，`demo-b` 属于 `group-b`，组映射在服务端预置。

```powershell
$env:LABQUEUE_DEMO_A_PASSWORD = Read-Host '为 demo-a 设置本地模拟密码'
$env:LABQUEUE_DEMO_B_PASSWORD = Read-Host '为 demo-b 设置本地模拟密码'
.\scripts\dev.ps1
```

本地双卡模拟请只运行一个服务工作进程，并让 HTTP 取消、取消恢复、启动确认和派发入口共享应用创建的同一个 `SubmissionStore`。取消阻断记录写入失败时，这些入口依靠该实例的锁及关闭标记阻止新增启动和租约。另建 store（即使连接同一 SQLite 文件）或启用多个工作进程时，此保证不适用。

首次使用可参照[本地模拟使用指南](docs/user-guide.md)，从提交第一项任务一直操作到核对回执、取消和换号。

访问 <http://127.0.0.1:8000>，API 文档在 <http://127.0.0.1:8000/docs>。关闭终端中的服务按 `Ctrl+C`。

登录后可用任务名和合成命令（例如 `echo synthetic-job`）提交，显存选择「未知」即可。任务保存在运行账号的私有目录，Windows 使用 `%LOCALAPPDATA%\LabQueue\labqueue.sqlite3`，Linux 使用 `~/.local/share/labqueue/labqueue.sqlite3`。服务重启后重新登录，可用原提交键核对回执。

依次用 `demo-a` 和 `demo-b` 提交任务，再分别进入「我的任务」及其任务详情。两个账号各自只会看到本人任务。全局队位按确认入队的顺序跨组计算，库中原有的排队任务也计入队位。常规启动后尚无有效模拟观测，页面显示「模拟 GPU 监测失败，暂停派发」。页面「刷新」只读取任务；晚到的旧版本不会覆盖较新的队位和原因。页面标为「上次确认」时，可刷新以获取当前快照。此页面使用浏览器的 Web Locks 和本地存储，在同一登录会话的多个窗口间核对版本。

要撤回尚未领取的任务，打开本人任务详情，点击「取消任务」并确认。列表和详情读取到已提交的取消后显示「已取消」，后续任务队位前移。遇到超时可先刷新核对；若结果仍为未知，可主动确认封存旧请求。页面核实旧请求已终结或封存、任务仍可取消后，才会再次开放取消按钮。运行 `uv run --locked pytest -q tests/test_cancellations.py` 可复现双卡排队、取消、重启与重放。

本地模拟执行方确认启动后，「我的任务」和详情显示「运行中」。确认执行结束并释放原卡后，刷新可见「已完成」或「失败」。模拟 OOM 显示「GPU 显存不足（OOM）」。在项目环境中运行 `uv run --locked pytest -q tests/test_dispatch.py -k end_is_atomic` 可复现提交、启动、结束及同卡交接。

详情有私有输出时，提交者可点击「读取私有输出」。独立验收用测试夹具写入合成输出。设置 `LABQUEUE_DEMO_A_PEER_PASSWORD` 可启用同组测试账号 `demo-a-peer`。在另一标签页退出或换号后，旧标签页会清除已显示的任务和输出。

启动时会核验目录、主库和 SQLite 日志的实际权限。若旧版本的 `data/labqueue.sqlite3` 仍有任务，先停服，通过 SQLite 备份接口将完整数据库迁入上述私有目录。核对任务数和原提交回执后，再处置旧副本。

首次在另一台 Windows 机器安装：先准备 Python ≥ 3.10 和 Node.js ≥ 20.12，再执行：

```powershell
.\scripts\bootstrap.ps1
```

脚本会在项目内安装 uv 0.13.0、按锁文件建立 Python 3.12 环境，并安装 BMAD 6.12.1。若系统禁止执行 `.ps1`，可仅对本次命令使用 `powershell -ExecutionPolicy Bypass -File .\scripts\bootstrap.ps1`。详见 [环境说明](docs/setup.md)。

## 当前进度与交付边界

当前[十类产物索引](docs/closeout/acceptance-de6bafd/README.md#f17-课程产物与可追溯性)与[历史里程碑核对](docs/closeout/final-delivery.md)分开保存。

2026-12-13 核对 [Sprint 状态](_bmad-output/implementation-artifacts/sprint-status.yaml)及故事卡，**4 个 Epic 和 16 个 Story 均为 done**。[五项复盘行动](retrospective.md#epic-4-复盘行动核对)另行跟踪，[M4 进度表](docs/course-closeout-status.md)分别记录 GitHub 交付及组员签收状态。Story 4.6 已独立复审，并于 2026-12-01 通过 [PR #20](https://github.com/108Rocket/LabQueue/pull/20) 合入 `main@1df2862`。

| 已完成的 Story | 模拟功能与验收范围 |
| --- | --- |
| 1.1–1.3（3 个） | 可信身份提交、跨组确认顺序与队位、任务及私有输出权限隔离 |
| 2.1–2.4（4 个） | 双卡观测与准入、原子领取和租约、唯一模拟启动、完成/失败及释放 |
| 3.1–3.3（3 个） | 排队取消、取消与启动按提交顺序裁决、未知执行事实下保留原卡 |
| 4.1–4.6（6 个） | 观测到期竞争、原序回队、旧领取不可重放、写入失败关闭准入、取消不被迟到恢复推翻、跨进程崩溃重放 |

Story 4.6 独立复审在 `453501a` 上运行。Python 305 项通过（含 12 项崩溃重放专项），页面 72 项通过；4 项临时变异对照单列。8 个进程场景的重复启动、同卡租约重叠、已取消任务启动计数均为零。详见 [Story 4.6 验收记录](_bmad-output/implementation-artifacts/spec-4-6-用崩溃重放验证一致性门槛.md) 与 [逐例证据](_bmad-output/implementation-artifacts/story-4-6-crash-replay.jsonl)。这些是该版本的独立复审结果，不表示每次阅读 README 时都重新运行过测试。

Clever 的[综合验收与安装复现](docs/clever-acceptance.md)覆盖 GATE-01 至 GATE-04 和两项 NFR。实验 A 的 X 首审通过，Y 首审发现详情缺少快照版本，队长在独立修复副本中补齐后实测通过。真实 L20 启用条件见 FR-09、AD-8 和 AC-12。[实验 A 首交归档](docs/experiments/experiment-a-2026-12-07/README.md) · [实验 A 结果](docs/closeout/experiment-a-results.md)

rare 的[浏览器复核记录](docs/ux-review/README.md)收录操作步骤、截图、缺陷和回归结果。当前任务领取、回执和复核状态统一见[课程收尾进度](docs/course-closeout-status.md)。[历史交接记录](docs/remaining-tasks.md)

作业仅通过 GitHub 仓库交付。不汇报、不录屏、不做实验 B，也没有临时需求变更；保留实验 A。M1/M2 已有 [组内评审记录](_bmad-output/planning-artifacts/m2-readiness-preflight.md)，不等同于教师签核。课程门槛见 [作业要求](docs/course-requirements.md)，其中列出十类交付物的验证入口。每个新的 BMAD 工作流使用新对话，技能在 AI 对话中调用，不是 PowerShell 命令。

## 项目约束

- 普通用户权限无法阻止其他用户绕过队列。平台应观察外部占用，在监测不明确时暂停新分配。
- 每位研究生所属研究组需要可信确认；公平策略需要兼顾组间和组内等待。
- 首次显存未知的任务需要保守准入。初期每卡最多一个平台任务，运行中记录实际显存；历史采样不能保证未来峰值。
- 不终止其他用户的进程，不把所有人的命令放到同一个 Linux 身份下执行。
- 当前本地功能使用合成账号和任务数据。真实 GPU 运行方案遵循架构评审条件。

详见 [项目上下文](_bmad-output/project-context.md) 与 [AGENTS.md](AGENTS.md)。

## 检查

```powershell
.\.tools\python\bin\uv.exe run --locked python scripts/check_env.py
.\.tools\python\bin\uv.exe run --locked ruff check .
.\.tools\python\bin\uv.exe run --locked pytest -q
node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs
```

测试使用独立临时 SQLite 库和合成账号。Story 1.1 覆盖提交、权限校验、回执核对及幂等重放。Story 1.2 覆盖跨组队位、重启、只读权限和 WAL 快照一致性。Story 2.1 覆盖观测失败、漏报、占用不明、精确到期、基于最新快照恢复候选和旧库迁移。Node 测试覆盖提交反馈，以及列表和详情在乱序响应、切页和重开时的版本保护。

可单独验证本地模拟观测和任务页。

```powershell
.\.tools\python\bin\uv.exe run --locked pytest -q tests/test_submissions.py -k "observation or old_queue or task_snapshot_reads"
node --test tests/tasks_page.test.cjs
```

## 团队与 AI 使用声明

团队共四人，主要负责人为 **108Rocket** 与 **Vamsinger**，其余成员为 **rare** 和 **Clever**。下表说明分工。[四人贡献与 AI 使用记录](docs/closeout/contributors/README.md)列出已核实的工作、模型设置适用范围和待确认项。

| 成员 | 主责与当前协作范围 |
| --- | --- |
| Vamsinger | 产品与交付统筹；需求、Story 和 Sprint；架构/ADR 与项目规则的评审裁决；组织并推进 16 个 Story 的模拟核心功能实现、自动化验证、独立复审及修复，操作实验 A 两路任务，完成人工业务验收、决策与证据整理、PR 核对和分支集成 |
| 108Rocket | 初始化项目环境，参与架构与 UX 协作、M2 评审材料整理和 Story 依赖核对，统筹收尾材料及实验 A 修订。 |
| rare | 负责 R4 浏览器体验复核、R8 使用说明，并为 R7 复盘提供界面使用反馈。[本人声明](docs/closeout/contributors/rare.md)及[浏览器记录](docs/ux-review/README.md#成员复核记录)区分了本人观察与自动化结果。 |
| Clever | 预注册实验 A 取证方案与五项指标，固定两项起始需求，完成综合验收、NFR 证据整理、安装复现和复盘证据稿。 |

Vamsinger 的主责根据本轮实际推进补充，包含双卡模拟观测、租约与启动、取消竞争、恢复和崩溃重放等原表未覆盖的工作。这里的“组织并推进”包括使用 Codex/BMAD 生成实现与测试、人工确认范围和取舍、安排独立复审及修复，不将 AI 生成的全部代码表述为个人手写。协作者的设计与评审贡献仍按其实际提交、评审和交付物归属记录；表中分工不代表其他成员已经完成全部职责。

交付责任、早期安排与当前调整见 [四人任务分工方案](docs/team-allocation.md)。不使用预计百分比分配贡献，最终按可核验的提交、评审、人工决策与验收记录说明贡献。

**rare 的个人贡献与 AI 使用记录（2026-12-01）**

rare 确认了自己负责的角色和署名，并使用 Codex（GPT-6）协助完成浏览器复核、使用指南和复盘反馈。Codex 操作 Chrome 和 Edge 检查了任务提交、取消、回队及换号清屏，复现并修复了键盘取消后的焦点丢失问题。该次焦点修复新增 5 项回归测试，当时的 77 项页面测试全部通过。[焦点修复](https://github.com/108Rocket/LabQueue/commit/9e57df0a77f75d4b04c4bb78cac80934a131af16) · [刷新后保留焦点](https://github.com/108Rocket/LabQueue/commit/74dfda768414a1d04c27d0fb2fe9c00d4f9f9392)

文档提交 `b3dc976` 收录了 R4 的 11 张脱敏截图、R8 的使用指南以及 R7 的界面反馈。[浏览器复核记录](docs/ux-review/README.md) · [使用指南](docs/user-guide.md) · [复盘反馈](retrospective.md#界面使用反馈) · [文档提交](https://github.com/108Rocket/LabQueue/commit/b3dc976f6485bff47029c121f0d3bb7fae190fd8)

### AI 工具与模型

团队使用 OpenAI Codex 和 BMAD 6.12.1 协助规划、实现与测试，成员负责范围、取舍、评审和验收。下表按证据来源记录模型名称及设置，详见[四人核对稿](docs/closeout/contributors/README.md)。

| 成员 | 模型与推理设置 | 记录范围 |
| --- | --- | --- |
| Vamsinger | 本人声明 `GPT6-Astra`，高 | 规划、架构、Story 开发及实验 A。[Story 2.4 历史日志](docs/decision-log-history.md#story-24-实施记录--2026-11-26)另记 `GPT-6.2 Astra`，两个名称按原来源保留。 |
| 108Rocket | `gpt-6.2-sol` | [G-I 回执](docs/closeout/receipts/G-I.md)记录统筹会话为 `medium`，G-I 执行会话为 `xhigh`。 |
| rare | `gpt-6.2-astra` 和 `gpt-6.2-sol`，均为 `ultra` | [本人声明](docs/closeout/contributors/rare.md)中 A1–A2 为前者，A3–A4 为后者。 |
| Clever | OpenAI Codex（GPT-6） | [验收分支原始声明](https://github.com/108Rocket/LabQueue/blob/92e8fe09bee70607c0138faf4826f71fda5044aa/retrospective.md#L52)记录了追溯整理、自动化检查的补写与运行、复盘整理。精确模型标识和推理强度待核实。 |
