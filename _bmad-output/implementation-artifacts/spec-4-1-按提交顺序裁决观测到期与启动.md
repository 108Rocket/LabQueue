---
title: 'Story 4.1 · 按提交顺序裁决观测到期与启动'
type: 'feature'
created: '2026-11-30'
status: 'done'
baseline_commit: 'ce197122aa54191e7a9eba25116b753a35096bfb'
route: 'dispatch'
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

由数据库提交顺序决定观测截止点能否阻止一次模拟启动。本人从列表和详情能查明任务受哪种观测异常阻塞。对应 FR-03/04/05、NFR-01、AC-14、AD-1/3/4/5、D-006。

## Boundaries & Constraints

本地单工作进程、同一 SubmissionStore、两张模拟卡；监测发布、时钟、领取与最终启动共享 SQLite 写入顺序。保留 3.2/3.3 对取消、提交未知、证据不可读、原卡保留及恢复隔离的保护。恢复有效观测后旧领取仍失效。核对后按原序回队归 4.2；真实 GPU、UX 复核与综合 NFR 验证留待后续。

复用现有夹具与生产入口，避免测试专用生产接口。回归包括旧终局不可变和逐领取恢复隔离。实验卡分别记录基线与本轮证据。取消资格由服务端裁决。

## I/O & Edge-Case Matrix

|给定|当|则|
|---|---|---|
|A 已领取未确认，B 排队，第二张卡原本可用|分别注入监测查询失败或漏卡、时钟恰到截止点、外部占用不可确认；异常期间尝试领取 B，放行及重试 A|每种情况下新增领取、确认、启动事件皆为零；A 原领取和原卡租约保留至核对，B 仍排队|
|A 通过有效观测初检|在最终写事务前暂停，推进时钟至截止点并提交，再恢复启动|代际已推进，最终复核阻止旧领取；无新增确认或事件|
|启动先取得写权，完成最终核验|提交前暂停，让另一连接请求推进时钟至截止点，再放行启动|时钟只能在启动提交后生效。到期后 B 领取失败，A 重放返回原确认；三项增量均为零，A 累计一个启动|
|本人查看上述三类阻断|分别打开列表及详情|同一版本的快照对 A、B 均显示对应原因，保持原状态及取消资格；执行待核对提示优先。跨页低版本或缺版本响应不得覆盖较新原因或重开取消。已启动 A 仍显示运行中|

</frozen-after-approval>

## Code Map

基线 codex/story-4-1，ce197122aa54191e7a9eba25116b753a35096bfb。

- `src/labqueue/observations.py` 的 publish、advance_clock 与 read_admission_for_dispatch 已处理两卡完整性、到期与准入代际。
- `src/labqueue/submissions.py` 的 claim_head、confirm_start 为实际模拟入口；execution_writer 和 `src/labqueue/starts.py` 的 decide_start 已包含身份、有效租约、持久启动证据、待核对及代际裁决。保留提交结果未知时的独立核对。
- 本人快照在 submissions.py 仅为 queued 返回 waiting_reason；`src/labqueue/static/tasks.js` 同样限制非排队原因。扩展二者并保持服务端所有权过滤。

## Tasks & Acceptance

- [x] `src/labqueue/submissions.py`、`src/labqueue/starts.py` 为真实模拟调用提供可控的有效初检及最终核验后、提交前的同步位置。初检结束释放读事务；最终判断在取得写权后重读权威时钟、观测、代际与领取。沿用匹配启动记录的幂等返回。
- [x] `src/labqueue/submissions.py`、`src/labqueue/static/tasks.js` 在同一快照中为受阻已获准任务及队列任务传递、渲染 gpu_monitoring_failed、gpu_observation_expired、gpu_visibility_unknown，区分原卡保留与执行待核对。
- [x] `tests/test_dispatch.py` 用事件同步两种交错。通过真实入口发起调用，记录时钟写事务确实尝试获取写权；独立数据库连接在各提交边界读取时钟、代际、租约 ID/GPU、确认位、任务及启动事件，按前后差值验矩阵。禁止用睡眠或直接改库替代裁决。
- [x] `tests/test_submissions.py`、`tests/tasks_page.test.cjs` 覆盖两页同版本原因、任务状态、取消资格与执行待核对优先级。运行取消、未知启动及恢复隔离全量回归。

## Implementation Notes

启动初检与最终写事务共用数据库连接，释放读事务后重新取得写权。页面区分原始观测原因和队首派发原因；变更可见原因时推进版本。

## Spec Change Log

2026-11-30 用户批准规格，明确反向竞争须取证到达写权入口、观测恢复不得重新授权旧领取，并保留既有故障保护回归。

## Review Triage Log

|审阅发现|判定与处理|
|---|---|
|故事卡与 Sprint 状态不同步|低，实施交接时将 Sprint 同步为 review。|
|旧基线与本轮结果缺少对照|低，Verification 分别记录基线及本轮整套结果。|
|正向交错未证明初检读取有效代际|中，测试记录实际初检返回的快照，再允许时钟提交。|
|预检自动回滚后再次回滚会丢失原回执|中，预检读取异常即弃用该连接，由最终事务核对。|
|故障注入未覆盖事务已结束|中，增加预检读取自动回滚或关闭连接的回放验证。|
|竞争写连接忙等待可能先于测试同步超时|低，将时钟竞争连接的忙等待设为 30 秒，高于事件等待的 10 秒。|
|预检连接丢失使最终证据读取无法执行|中，正常预检复用连接，读取异常使用新连接；定向覆盖已关闭连接。|
|已获准任务的领取待核对分支缺独立页面证据|中，分别在列表和详情验证原因存在、领取归属未知时优先显示领取待核对。|

## Verification

以下基线与构建验证记录来自实施阶段。

### 基线 ce19712

环境检查与 Ruff 通过，pytest 204 项通过，Node 63 项通过。Python 报告一条已有的 Starlette TestClient/httpx 弃用提示。

### 本轮本地模拟

| 全量检查 | 实际结果 |
| --- | --- |
| `uv run --locked python scripts/check_env.py` | 本地启动与执行边界检查通过 |
| `uv run --locked ruff check .` | 通过 |
| `uv run --locked pytest -q` | 214 项通过，157.42 秒，沿用基线的 1 条弃用提示 |
| `node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs` | 71 项通过 |

| 验收项 | 实际入口及独立取证 | 已观察结果 |
| --- | --- | --- |
| 监测异常 | `test_blocked_observation_preserves_owner_tasks` 在 A 初检后暂停，通过发布失败、漏卡、占用未知或推进到截止点四种输入阻断派发。尝试领取 B，再放行并重试 A。 | 每组查询租约历史仅有 A 的原领取，原 GPU 未释放，确认位为 0，启动表为空。列表、详情读到同一版本，A 仍已获准，B 仍排队，两者仍可取消。 |
| 到期先提交 | `test_start_deadline_commit_order[True]` 暂停启动，在初检读事务结束后调用 `advance_clock(token.deadline)` 并等其返回，再恢复 `confirm_start`。 | 权威时钟等于截止点，准入代际增加。任务、租约和启动事件与异常前一致。重新发布双卡空闲后，旧领取仍返回 `claim_invalidated`。 |
| 启动先提交 | `test_start_deadline_commit_order[False]` 在启动事务持有写权时，用 SQLite trace 捕获时钟连接的 `BEGIN IMMEDIATE`，并在时钟取得写权后暂停。独立连接读取这两个边界。 | 启动放行前读到旧时钟且无确认或启动。启动提交后、时钟提交前读到 A 运行中和唯一事件。随后观测到期，B 领取被阻，A 重放返回同一回执，确认与事件累计各 1。 |
| 初检故障 | `test_preflight_read_failure_preserves_execution_facts` 注入初检读取失败，通过最终写事务核对三个分支。 | 已启动返回原回执，证据未知持久保留原卡，权威证据齐全且未启动时只启动一次。 |
| 页面版本及优先级 | `test_observation_reason_changes_behind_queue_cancellation_block` 隔离 B 的取消恢复阻断；Node 用例「观测阻断」与「跨页旧观测响应」分别检验列表和详情。 | 即使 B 等待原因相同，A 的可见原因变化仍推进版本。两页分别通过三类原因、执行待核对优先、旧响应不能覆盖或重开取消的断言。启动先提交时 A 的详情为运行中，无等待原因，取消资格为假。 |

单独运行 `tests/test_cancellations.py` 的六组故障保护用例，23 项通过。包括取消记录持久化失败和原领取保留写入失败时的提前解锁窗口、旧终局在写锁竞争下重放、证据不完整时保留原卡、A 写入故障时 B 独立补记，以及 A 的读取连接关闭后仍能核实 B 的持久记录。

### 独立复审与收尾 · 2026-11-30

复审对象为 `ce19712..19e83de`。在本地单工作进程、共享 `SubmissionStore`、双卡模拟范围内，Story 4.1 通过独立复审，未发现合并阻塞。复审核对了三类异常下的原卡保留、到期与启动的两种提交顺序、旧领取重放、两页共享快照版本，以及 Story 3.2／3.3 的故障保护。[PR #15 文件变更](https://github.com/108Rocket/LabQueue/pull/15/files)

- **仓库回归**　复审在 `19e83de` 上重跑，Python 214 项通过（169.33 秒），页面 71 项通过。启动检查、Ruff 和 `git diff --check ce19712..19e83de` 均通过。本次复审未重跑旧基线对照。
- **临时补充验证**　10 项全部通过，单独计数。8 项将初检连接关闭或自动回滚分别与查询失败、漏卡、到期、占用未知组合，验证恢复有效观测后旧领取仍被拒绝。另 2 项验证已启动后到期、初检连接故障时重放仍返回原回执。独立连接确认持久状态未变。这 10 项未计入上述仓库测试数量。

构建交接时，故事卡 `done` 表示构建完成，Sprint `review` 表示等待独立验收。本次独立复审通过后，故事卡和 Sprint 的 Story 4.1 条目统一为 `done`。

### 待联调及验证

Story 4.2 接续核对后的实际回队、原租约释放与阻止后到任务越过。实机 UX、真实 GPU 监测与执行、综合 NFR 仍待验证。Story 4.6 接续跨重启故障与 NFR-01 综合取证。
