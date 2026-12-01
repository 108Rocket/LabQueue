---
title: 'Story 4.2 · 核实未启动后原序回队，阻止后到任务越过'
type: 'feature'
created: '2026-11-30'
status: 'done'
route: 'dispatch'
baseline_commit: 'd6bb59a36e5c89990394a8f1918f14e8d8bc6962'
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

已获准的 A 经核实未启动后保留原入队顺序。即使恢复尚未取得写权，后到的 B 也须等待 A。本人列表和详情从回队提交读取实际队位。对应 FR-02/03/04/05、AC-08/14/15、NFR-01 局部证据、AD-1 至 AD-6、D-004/006/007/011。

## Boundaries & Constraints

限本地单工作进程、共享 SubmissionStore、双卡模拟。领取、恢复与启动按 SQLite 写事务排序，分别裁决回队资格与新卡准入。4.3 接续重领后的全套旧请求重放，4.4 接续补记失败及重启门禁，4.5 接续双分支取消抢先与 B 接卡，4.6 接续跨重启综合 NFR。实机 UX 和真实 GPU 另行验证。

## I/O & Edge-Case Matrix

|给定|当|则|
|---|---|---|
|A 先领 GPU 1，B 后到|① 发布异常使旧领取失效，再恢复为 GPU 1 外占、仅 GPU 2 可用。② 单独屏蔽执行证据，通过启动重试持久进入待核对，再恢复证据；全程观测、代际及 GPU 1 监测资格有效，GPU 2 也可用|两例均证实 A 未确认、未启动、未取消。在恢复申请写权前暂停，B 实际进入领取事务，取得写权并读到更早的 A，返回 requeue_required。原身份重试旧启动，新增确认、启动及 B 租约均为 0，原租约仍在|
|上述两例|放行恢复，取得写权后重读任务、当前领取 ID、GPU、失效或待核对标志及匹配的启动事实|同一提交撤销并封闭旧领取，解除原租约恰好一次，A 未启动，原 enqueue_seq 排在 B 前。① A 接 GPU 2。② 使 GPU 1 成为唯一可用卡，A 同身份再领 GPU 1。两例领取 ID 均全新，B 仍排队|
|监测失败、观测过期、外部占用不明分别持续|核实后回队，再尝试领取并查询|原领取封闭、租约解除，A 原序在 B 前，新增领取为 0；两页分别显示对应异常原因|
|前序任务先领一卡，A 从队位 1 领取另一卡，两者均未取消，A 无未决取消请求|扣住 A 已获准／待核对的旧响应，暂停新增领取，依次恢复前序任务、A。从 A 回队后的同一提交版本取本人列表及详情|各页先显示排队中、原序号、队位 2、最新等待原因及可取消入口，再投递本页和跨页的旧响应，逐项保持|
|3.3 A1 证据未知且心跳、租约均到期，原卡恢复空闲；A2 观测有效、租约到期前启动重试遇未知；A4 仅恢复匹配的已启动事实、缺终态|三例分别调用本轮实际恢复入口|回队、解除及原卡新增派发均为 0，序号保持，A4 累计一次启动|
|恢复等写权时本人取消已提交，或旧请求抵达时当前领取已更换|放行并重试原恢复|任务、租约历史、启动事件和快照版本零改写|

</frozen-after-approval>

## Code Map

- `src/labqueue/leases.py` 的 dispatch_options 已检查更早的可回队任务，record_claim 已发全新 ID。`src/labqueue/start_facts.py` 的 lease_start_facts 区分匹配的已启动、未启动与未知。
- `src/labqueue/submissions.py` 已有 execution_writer、逐领取保留补记、本人快照；`src/labqueue/app.py` 已绑定模拟入口。当前缺少执行原序回队的命令。现有 dispatch 测试用直接置位模拟待核对。
- `src/labqueue/static/tasks.js` 已有两页共享版本下限。待补实际回队提交到页面更新及交叉投递的证据。
- `src/labqueue/cancellations.py` 的 BASE_CANCEL_ELIGIBLE_SQL 会拒绝有任何租约历史的 queued 任务。需让经核实回队者恢复资格，并保留对异常租约历史的失败关闭。

## Tasks & Acceptance

- [x] 在 submissions.py、leases.py 实现按任务、领取、GPU 匹配的恢复，经 app.py 绑定为受信模拟入口。复用权威证据及领取优先条件。一次提交推进版本、记录释放、清除旧待核对并置回 queued。忙锁重读；提交不明时弃用连接、独立核对，未核实前保持关闭。
- [x] 在 `tests/test_dispatch.py` 用实际发布、时钟、证据显隐、取消、启动、领取与恢复构造矩阵。用事件暂停恢复并记录 B 取得写权后的裁决；提交前后由独立连接比对任务、序号、代际、确认位、租约历史、启动事件和版本，并验证重复恢复。保留 3.2/3.3 失败关闭、逐领取隔离与 4.1 两种到期顺序回归。
- [x] 通过本人列表及详情 API 获取实际旧、新快照，在 `tests/tasks_page.test.cjs` 验证同页乱序及双向跨页投递。按断言修正必要的查询或渲染。
- [x] 在 cancellations.py 同步修正查询与本人取消裁决共用的资格条件，用回队后的主动取消作正向对照。
- [x] 在本卡逐项记录实测、在 deferred-work.md 核销已实测联调项，按实际人工决定更新 decision-log.md。全量回归完成后本地提交 codex/story-4-2，Sprint 停在 review；推送、合并均在本轮范围外。

## Implementation Notes

受信模拟入口为 `app.state.recover_claim(task_id=…, claim_id=…, gpu_uuid=…)`。领取与恢复使用同一条未启动且已失效或待核对的筛选条件。恢复持有写权后，另核对当前任务、原领取、原卡及取消恢复阻断。成功返回本次提交版本，迟到或不符合条件返回 None。回队保留原任务行；封闭旧租约时写入唯一的 verified_requeues 回执，用于核对提交结果及判定后续取消资格。列表显示「前往详情取消」，实际取消沿用详情的本人命令和确认流程。

## Spec Change Log

2026-11-30 用户确认磁盘规格。B 须已取得写权并完成裁决；独立连接须看到同一提交及重复恢复零写入；页面使用实际 API 快照，合法回队后另验本人实际取消，异常历史继续关闭。实现后全量回归、记录证据并本地提交，Sprint 停在 review。

## Review Triage Log

|来源与发现|判定与处理|
|---|---|
|边界审查：确认回队未提交后仍需另行修复|中。可读且完整的原租约与缺失回执可证明回滚，应允许调用方重试。|
|边界审查：其他领取的启动事件可能允许取消|不成立。BASE_CANCEL_ELIGIBLE_SQL 的最外层已按任务 ID 排除任何启动事件。|
|边界审查：跨线程访问不能证明连接已关闭|中。在创建连接的线程内验证关闭。|
|边界审查：Sprint 与故事卡状态不一致|低。收尾时将 Sprint 同步到 review。|
|验证审查：取消存储故障或持久阻断期间未验证回队|中。补充实际恢复入口及持久快照对照。|
|验证审查：回执释放版本不匹配缺少反例|中。补同领取 ID 错版本的查询和命令拒绝用例。|
|盲审：读到明确未提交与无法读取走同一分支|中。区分独立快照能证实的未提交与未知结果，核对失败仍保持关闭。|
|盲审：忙锁后首次连接关闭的断言可误过|中。调整检查线程。|
|盲审：版本更新无返回行时抛出 TypeError|中。显式检查返回行并报告数据库完整性错误。|
|盲审：缺少回执写入失败时的事务回滚验证|中。在最后一项写入处注入故障，以独立连接核对原状态。|
|盲审：仅验证最近一次回队的取消资格|中。构造同一任务两次回队，检验较早回执也参与判定。|
|盲审：Sprint 尚未同步 review|低。在最终回归完成后同步。|
|盲审：缺少本轮全量测试计数|低。首遍 pytest 227 项、页面 72 项通过，最终结果另列。|

## Verification

加载 scripts/env.ps1 后运行锁定环境的启动检查、Ruff、全量 pytest，以及两个页面测试文件的 node --test 和 git diff --check。记录实测数量、异常及待联调项。

基线 d6bb59a 的独立临时目录实测为 pytest 214 项、页面 71 项全部通过；pytest 有一条既有 Starlette TestClient/httpx 弃用提示。

**2026-12-01 修复后全量回归**　Windows 本地双卡模拟。加载 `scripts/env.ps1`，执行 `uv run --locked pytest -q`，231 项全部通过，166.74 秒，沿用基线的一条弃用提示。`node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs` 共 72 项通过，0 失败、0 跳过。启动检查 `uv run --locked python scripts/check_env.py`、`uv run --locked ruff check .` 与相对 d6bb59a 的 Git 差异检查均通过。本故事卡记录构建完成，Sprint 条目停在 review，等待独立验收。

|验收项|本轮取证与结果|
|---|---|
|两种失效路径与 B 的实际裁决|test_recover_competes_before_writer_entry 将恢复暂停在申请写权前。在观测异常与仅待核对两例中，B 的连接均成功执行 BEGIN IMMEDIATE、读取启动事实并完成 COMMIT，实际返回 requeue_required。独立读连接确认原卡保留、确认位为 0、启动事件为空。|
|单提交原序回队与重领|同一测试在恢复执行 COMMIT 前以另一连接读到完整旧状态；提交后读到 A 排队、原序号 1、旧租约撤销与释放、唯一回队回执及版本加 1。重复恢复全部值相同。A 分别换领 GPU 2 和以原身份重领 GPU 1，两例均取得新 ID，B 排队。原身份用同卡的新 ID 成功启动。|
|持续阻断与取消资格|test_requeue_while_observation_blocks_dispatch 的三例中，实际领取分别返回监测失败、过期、占用不明；列表与详情读取同一版本的对应原因，A、B 队位依次为 1、2。本人 HTTP 取消 A 成功，租约历史保持原值。test_cancellation_after_two_recoveries 用两条合法回执通过实际取消；移除较早的回执或令其版本错配时，两页查询和实际取消均拒绝。|
|两页乱序|requeue_snapshots.py 在临时库中经实际 API 收集已获准、待核对和回队三组响应。前序任务与 A 先后回队；Node 页面用例交换先取得新版本的页面，并投递扣住的旧响应。两页均显示排队中、原序号、队位 2、监测失败和取消入口。|
|3.3 原卡保留联调|test_unknown_start_retains_original_card 的超时及到期前两例均调用实际恢复，原卡仍占用，未回队、未释放。test_recovery_restored_start_without_terminal_evidence 恢复已启动证据后仍为 running，唯一启动事件、序号与原租约均保持。|
|取消与迟到恢复|取消先提交，以及新领取已生成后，原恢复命令均为零写入。test_busy_recovery_reopens_writer_and_rechecks_after_cancel 额外以 SQLite 真忙锁触发新连接重试，核实取消后任务及历史保持原值。|
|提交故障|test_requeue_commit_faults 覆盖已提交丢回执、连接关闭未提交、独立读取不可用和开放事务回滚。核对证据不足时不报告成功，读取不可用时派发保持关闭。|
|局部写入失败及恢复隔离|test_requeue_rolls_back_partial_write 分别跳过版本更新和回执插入，独立快照逐项保持，解除故障后仅提交一次。test_recovery_isolates_failed_request_and_retries_without_unsafe_start 与 test_uncommittable_recovery_block_fails_closed 分别在持久任务阻断、全局取消存储故障下调用实际回队，业务表及版本零写入。既有逐领取隔离与 test_start_deadline_commit_order 的两种提交顺序均随全量回归运行。|
