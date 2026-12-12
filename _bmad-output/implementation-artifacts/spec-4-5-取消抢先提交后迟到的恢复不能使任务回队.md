---
title: 'Story 4.5 · 取消抢先提交后，迟到的恢复不能使任务回队'
type: 'feature'
created: '2026-12-01'
status: 'done'
route: 'dispatch'
story_key: '4-5-取消抢先提交后-迟到的恢复不能使任务回队'
baseline_commit: '1fd49a5083135f907e8cd081e52f20e8035372ec'
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md']
---

<frozen-after-approval reason="人工确认后锁定验收范围">

## 目标与边界

本人先成功取消 A 时，迟到的恢复必须保留取消终局，让 B 按最新有效观测领取释放的卡。依据 FR-02/04/05/07、AC-10/14/15、AD-1/3/4/5/6/7、D-002/006/007。仅取本地单工作进程、共享 SubmissionStore 的双卡模拟证据。Story 4.6、实机 UX、真实 GPU 与综合 NFR 留待后续验证。

## 验收矩阵

两支均由模拟入口使 A 领取 GPU 1，B 后到且排队。每个取证点新开独立 SQLite 连接，在同一读事务读取已提交状态。

|给定|操作|必须读到的事实|
|---|---|---|
|A 的原领取未启动|发布监测失败，保持故障至取消和首次重放完成|原领取代际落后，准入关闭，原租约仍开放|
|另一组 A 的双卡观测持续有效|屏蔽匹配执行证据，以原身份请求启动，待核对持久化后恢复证据可读|待核对位为 1，代际相同，GPU 1 观测资格有效，原租约未释放、未撤销|
|两支均有 A 对应任务、领取和 GPU 的未启动证据，确认位 0、启动事件 0|用同一组标识调用实际 recover_claim，在执行 BEGIN IMMEDIATE 前暂停|A 仍已获准、B 仍排队；保持此暂停直至取消终局已由独立连接读到|
|恢复尚无写权|本人登录携 CSRF 和新请求 ID 发起 HTTP 取消；在裁决写入完成、COMMIT 前暂停，再提交|提交前独立读到 processing、仅有受理版本，A 已获准、原租约开放。提交后同一快照读到原 ID 终局 cancelled、A 已取消、原领取已封闭；释放版本等于终局版本和该次页面版本。对原领取计数，整个场景恰好一次实际释放|
|取消已提交|放行原恢复，待返回后单独取证，再以原标识重复恢复并单独取证|每次与调用前已提交快照逐项相等。A 始终已取消，只有一条已释放的原租约，确认、启动、回队回执均为 0，B 仍排队|
|监测失败分支已释放原卡且故障仍在|实际调用 claim_head|因监测失败阻断，新增领取为 0、B 仍排队，快照不变|
|两支均发布完整有效的最新观测，仅 GPU 1 空闲|调用 claim_head，再次重放 A 的旧恢复|B 已获准，以全新 ID 持有 GPU 1 唯一开放租约；其取得版本晚于 A 的释放版本。重放后与 B 领取后的快照相等，包括 B 的完整租约、A 的原释放版本和全局版本|

</frozen-after-approval>

## 基线已有能力与证据缺口

- `src/labqueue/cancellations.py` 的 `cancel/_advance_once/_decide` 经本人校验后分别提交受理与裁决。3.2 已验证与启动竞争时的原子释放、权限及终局重放。
- `src/labqueue/submissions.py` 的 `recover_claim` 取写权后调用 `leases.py` 的 `requeue_claim`。恢复与领取共同检查任务状态、开放租约、代际及执行事实。4.2 已覆盖忙锁后重读和回队提交未知，4.3/4.4 已覆盖旧请求、心跳和持久补记失败的保护。
- `tests/test_dispatch.py::test_recover_competes_before_writer_entry` 的取消分支已恢复为仅 GPU 2 可用，两次恢复后合查一次。还缺两分支逐次对照、故障持续时的领取以及 B 接手 GPU 1 后的重放证据。静态核对未发现已证实的实现缺陷。

## 实施与验证

- [x] 在 `tests/test_dispatch.py` 复用 `admitted_start`、`retention_state` 及实际写连接暂停点；参照 `tests/test_cancellations.py` 的提交前观察与释放计数。逐次比较任务及序号、完整租约历史、确认与启动、回队、取消记录、准入及版本。分别记录观测发布、受理、裁决、B 领取的合法变化。
- [x] 先用基线生产源码运行新增断言并记录结果。仅当可重复反例定位到业务裁决时最小修复相应入口，以同例复验。专项复跑本人权限、终局重放、恢复提交未知与原回执、多请求隔离、旧领取、心跳及故障门禁。
- [x] 完成锁定依赖的 pytest 全量、两个 Node 页面套件、check_env、全库 Ruff 与 Git 差异检查。将逐项实测写入本卡，同步 decision-log.md、deferred-work.md 和 sprint-status.yaml。仅本地提交 codex/story-4-5，Sprint 停在 review。

## 实施记录

### 双分支基线实测

`tests/test_dispatch.py::test_cancel_commits_before_late_recovery` 的两个参数在基线 `1fd49a5` 的生产源码上首次运行均通过。每例独立建库，实际模拟入口使 A 领取 GPU 1，B 随后入队，两者原序号分别为 1、2。每个取证点都在新 SQLite 连接上执行 `BEGIN`，一次读取任务和序号、全部租约列、执行事实、启动事件、回队回执、取消记录、准入与页面版本。

| 独立快照或实际调用 | 监测失败 | 同代际待核对 |
| --- | --- | --- |
| 恢复前置条件 | 页面版本 4 时原领取代际为 1。发布失败后页面版本 5、代际 2，无候选卡，原租约仍开放。 | 页面版本 4 时两卡观测有效。隐藏证据后由原身份请求启动，返回 `execution_unverified`；版本 6 已持久化待核对位 1。恢复证据可读后版本 7，代际仍为 1，GPU 1 仍有资格，原租约开放且未撤销。 |
| 恢复停在取得写权前 | 版本 5，匹配 A、领取 ID 和 GPU 1 的未启动事实可读，启动确认、事件均为 0。 | 版本 7，同样读到匹配的未启动事实和零启动。|
| 本人经 HTTP 发起取消，裁决已写完、尚未提交 | 版本 6 只见原请求 ID 为 `processing`，受理版本 6，终局版本为空。 | 版本 8 只见 `processing`，受理版本 8，终局版本为空。 |
| 目标取消裁决的 SQLite COMMIT 刚返回，恢复仍在等待写权 | 新连接在同一读事务中读到原 ID 已终结、A 已取消、原租约已撤销、释放审计只有一行。释放、终局及全局版本均为 7。随后本人详情也返回版本 7。 | 同一组断言通过，释放、终局及全局版本均为 9，原领取待核对位清零。随后本人详情返回版本 9。 |
| 放行原恢复，再重放一次 | 两次均返回 `None`；每次返回后分别取证，完整快照均等于取消后的版本 7。故障仍在时调用 `claim_head` 返回 `gpu_monitoring_failed`，快照仍相等。 | 两次均返回 `None`，两次独立快照均等于取消后的版本 9。 |
| 发布最新有效观测，B 领取，再重放 A 的旧恢复 | 仅 GPU 1 可用的新观测解除阻断，页面版本 8。B 以新 ID 在版本 9 取得 GPU 1 的唯一开放租约。重放后完整快照与 B 领取后相等。 | 取消后先发布仅 GPU 2 可用，再发布仅 GPU 1 可用。两次逐一核对发布序号与候选卡，等待原因相同，页面版本均为 9。B 实际按最后一份观测在版本 10 取得 GPU 1 的唯一开放租约，重放后完整快照相等。 |

裁决提交前两支的 A 均为已获准、原租约开放，B 均在排队。三次旧恢复均保持 A 已取消，原序号未变，确认位、启动事件及回队回执均为 0。测试数据库的触发器记录所有连接对释放版本的实际更新，包括重复写入相同版本。整个场景结束时，每支仅记录 A 的原领取一次，版本分别为 7、9。

### 回归验证

| 检查 | 结果 |
| --- | --- |
| Python 全量 | `uv run --locked pytest -q` 审查前 293 项通过，235.55 秒。补强后最终全量 293 项通过，250.33 秒，有 1 条既有 Starlette TestClient/httpx 弃用提示。 |
| 取消、恢复与派发专项 | 最终 57 项通过，52.72 秒，均已计入全量。覆盖本卡两支、所有权与 CSRF、取消终局重放、恢复提交未知与原回执、多个取消请求隔离、旧领取、心跳和故障门禁。 |
| 两个 Node 页面套件 | `node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs` 合计 72 项通过。 |
| 环境与静态检查 | `uv run --locked python scripts/check_env.py` 在 Python 3.12.15 下通过，已检查首页、健康端点与执行边界。`uv run --locked ruff check .` 与 `git diff --check HEAD` 通过。 |

专项复跑命令如下。

```powershell
. .\scripts\env.ps1
uv run --locked pytest -q tests/test_dispatch.py tests/test_cancellations.py -k "cancel_commits_before_late_recovery or nonowners_anonymous_and_invalid_csrf or terminal_replay_with_writer_holding_lock or requeue_unknown_until_exact_readback or requeue_outcome_is_independent or existing_start_receipt_while_requeue_unknown or recovery_isolates_failed_request or two_cancel_ids_race_release_original_lease_once or revoked_claim_replays_before_and_after_reclaim or heartbeat or requeue_while_observation_blocks_dispatch or failed_retention_recovery_paths"
```

## 规格变更记录

2026-12-01 用户确认磁盘规格及基线，要求在确认取消已提交后才放行恢复，并单列合法写入。冻结范围自确认起保持一致。

## 构建审查记录

| 来源与发现 | 判定和处理 |
| --- | --- |
| 盲审 · HTTP 返回后再读可能漏过补释放的第二笔事务 | medium。测试现已锁定本人、任务、请求 ID 与裁决动作。在该调用的首次 SQLite COMMIT 返回后、控制权交还业务代码前，从独立连接同一快照断言完整终局及释放审计只有一行。 |
| 盲审 · 前一份观测也能选中 GPU 1 | medium。在同代际分支的取消和前两次恢复完成后，增加仅 GPU 2 可用的前一份观测。 |
| 盲审 · 线程的原始异常被暂停点超时遮蔽 | low。暂停点等待超时时检查对应 Future，已结束的线程传播其原始异常。 |
| 盲审 · 最后一项任务勾选与回归记录不一致 | false。该项包括本地提交，审查期间仍有收尾工作；交付时同步勾选。 |
| 盲审 · 决策记录缺少作出判断的人和具体选择 | low。决策日志已补入 AI 的基线取证建议，以及用户确认逐次快照和合法变化的实际要求。 |
| 边界审查 · 同代际时误用前一份候选卡也可能通过 | medium。两份有效观测的唯一可用卡现已相反，取旧观测会选择 GPU 2，与实测要求冲突。 |

验证覆盖审查未报告额外缺口。故事卡状态记录构建流程进度，Sprint 的 `review` 表示等待独立复审。

## 独立复审 P2 修订 · 基线 3ae111b

独立复审在两条路径的六次旧恢复中均观察到零写入，但发现原测试允许把已有值写回全局版本或 B 的开放租约字段。快照可以保持相等，原释放触发器也只审计 `released_version`。用户要求补足逐调用写入证据。本轮只改测试与记录，生产代码与 `3ae111b7f9071232c07451d3b5ec9fcb972e18b3` 相同。Sprint 保持 `review`，等待独立复验。[PR #19 文件变更](https://github.com/108Rocket/LabQueue/pull/19/files)

### 六次恢复的实际写入计量

在调用 `recover_claim` 的线程中为本次请求建立单独的连接表。每次通过共享 store 打开写连接时，用实际 SQLite 连接作键，读取初始 `total_changes`；关闭前计算差值。每次返回时断言至少取得一个连接、每个连接都已结算且差值为零。观测发布、HTTP 取消受理、裁决和 B 的领取在各自的调用中执行。原有的独立事务快照、释放审计、取消提交前后暂停点及 Future 异常传播继续执行。本轮保留既有的有界等待与 `finally` 放行。

| 未变异生产源码，每格按连接列出实际差值 | 第一次迟到恢复 | 立即重复恢复 | B 领取 GPU 1 后再次恢复 |
|---|---|---|---|
| 监测失败的旧领取 | `[0]` | `[0]` | `[0]` |
| 有效观测下待核对的领取 | `[0]` | `[0]` | `[0]` |

### 隔离副本对照

从 `git archive 3ae111b` 取出源码和旧测试，逐文件核对源码 Git 对象，并断言运行时从副本导入。旧测试先跑同值变异，再仅替换为与工作区哈希一致的补强测试；每种情形使用新 Python 进程与临时数据库。组合变异在旧恢复无回队结果时执行 `UPDATE queue_state SET snapshot_version=snapshot_version WHERE id=1`，并按 GPU UUID 对该卡开放租约执行 `UPDATE gpu_leases SET reconciliation_pending=0`，随后提交。测试库额外用触发器记录两类同值更新，独立连接核对实际提交行及 B 的任务 ID。

| 临时运行，每组均含两条路径 | 实测 |
|---|---|
| 旧测试，组合变异 | 2 项仍通过。每条路径三次恢复累计提交 3 次版本同值写入，第三次还把 B 开放租约的待核对位从 0 写回 0。 |
| 补强测试，组合变异 | 2 项均在第一次恢复捕获 `late [2]`。差值含 1 行同值更新与触发器的 1 行审计插入。 |
| 补强测试，分别只在第二次写版本、只在 B 接卡后写开放租约 | 每组各 2 项按预期失败。前者在 `repeat [2]` 被捕获，后者前两次均为 `[0]`，到 `after_handoff [2]` 才被捕获。 |
| 补强测试，未变异源码 | 2 项通过，六次实际连接差值见上表，审计无同值写入。 |
| SQLite 忙锁与换连接重试 | 另用持锁连接让第二、三次恢复的首次 BEGIN 遇到 SQLITE_BUSY，服务随后在新连接重试。未注入写入时 2 项通过，每条路径的三次差值依次为 `[0]`、`[0, 0]`、`[0, 0]`。仅在第二次恢复的重试连接写回版本时，2 项均以 `repeat [0, 2]` 按预期失败。 |

以上临时对照单列，不计入仓库回归数量。证据仅覆盖本地单工作进程、共享 SubmissionStore 的双卡模拟。Story 4.6、实机 UX、真实 GPU 与综合 NFR 继续待验证。

### P2 修订后的仓库回归

| 检查 | 本轮结果 |
|---|---|
| 两条目标用例 | 单独运行 `tests/test_dispatch.py::test_cancel_commits_before_late_recovery`，2 项通过，2.41 秒。 |
| 专项 | 沿用独立复审的 68 项，加上 `test_busy_recovery_reopens_writer_and_rechecks_after_cancel`，共 69 项通过，60.77 秒。包括目标用例、本人权限、终局重放、提交未知、多请求隔离、旧领取、心跳及故障门禁。 |
| Python 全量 | `uv run --locked pytest -q`，293 项通过，240.67 秒，含上述专项。有 1 条既有 Starlette TestClient/httpx 弃用提示。 |
| 页面与静态检查 | 两个 Node 页面套件共 72 项通过，0 跳过。启动检查、全库 Ruff 和相对基线的 Git 差异检查通过。 |

## 最终独立验收 · 2026-12-01

**零写入验收证据 P2 已关闭。** 原独立复审已核实本人取消与原租约释放同提交、原租约恰好释放一次、监测失效期间阻止新增领取，以及恢复有效观测后 B 取得 GPU 1。最终独立复验在 `69fab38` 核实了迟到恢复的逐连接写入计量。结合两轮结果，完整 Story 4.5 在本地单工作进程、共享 `SubmissionStore` 的双卡模拟范围内无已知合并阻塞。整个 Story 的生产代码与基线 `1fd49a5` 相同，P2 修订补强了测试证据。[Story 4.5 合入记录](https://github.com/108Rocket/LabQueue/pull/19) · [合入差异](https://github.com/108Rocket/LabQueue/pull/19/files)

| 独立验证 | 结果 |
|---|---|
| 仓库回归 | Python 全量 293 项通过（238.73 秒），其中 58 项专项独立复跑通过（53.79 秒），已计入全量。页面 72 项通过，0 跳过。启动检查、全库 Ruff 和提交区间差异检查通过，保留一条既有 Starlette/httpx 弃用提示。 |
| 六次恢复 | 监测失效和观测始终有效的待核对两条路径，各自的首次迟到恢复、立即重放、B 接卡后重放均逐调用、逐写连接读到 `total_changes` 增量 `[0]`。原有独立快照和释放审计继续成立。 |
| 临时对照 | 20 组、40 个不同场景，单独计数。正常场景通过，同值写入变异、空记录、未结算或异常的计量，以及线程异常均按预期被捕获。忙锁场景中，两条路径的第二、三次恢复各记录两条连接，增量均为 `[0, 0]`。仅在第二次恢复的重试连接写回原值时，两条路径均以 `[0, 2]` 失败。 |

忙锁重试的计量变异对照已有临时独立验证，将其固化为仓库回归用例是非阻塞建议。Story 4.6、实机 UX、真实 GPU 和综合 NFR 继续待验证。

在 `3ae111b` 构建交付及 `69fab38` 补强期间，故事卡的 `done` 表示构建完成，Sprint 的 `review` 表示等待独立验收。本次独立验收完成后，故事卡与 Sprint 的 Story 4.5 状态统一为 `done`。
