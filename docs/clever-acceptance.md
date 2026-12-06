# Clever · 双卡模拟综合验收

2026-12-04。PR #20 已合并，验收从 `main@1df2862595d174a732eb93ebe30778f3105ebdeb` 出发。新增权限矩阵的测试提交为 `3a9043b`。从上一次独立复审提交 `453501a` 到合并基线，`git diff 453501a 1df2862 -- src tests` 为空。以下记录供 Vamsinger、108Rocket 复核。

## 本次实测结果

Python 回归 317/317 通过（504.67 秒），页面自动化测试 72/72 通过，Ruff 通过。Python 有一条 Starlette TestClient 对 httpx 的既有弃用提示。下表 14 项的对应测试均在本次全量中通过。按 PRD，GATE-01 至 GATE-04 和两项 NFR 达到本地双卡模拟自动化验收门槛。各模块分母、NFR-02 各组合名称及 Node 汇总见[测试收据](clever-test-results.json)。

## 运行环境与追溯方法

Windows 25H2 build 26200，CPython 3.12.14，SQLite 3.53.1 临时库，两张稳定 UUID 的模拟卡。测试构造合成账号、任务、可控时钟和事务暂停点。服务器在单进程内共享 store；跨重启用例等待旧进程退出。基准为[正式 PRD](../_bmad-output/planning-artifacts/prds/prd-LabQueue-2026-11-18/prd.md)、[架构决策](../_bmad-output/planning-artifacts/architecture.md)及[故事规格](../_bmad-output/implementation-artifacts/)。

表中函数名省略 `test_`，可在对应测试文件检索或用 `pytest -q -k 函数名` 定向复跑。S 代表 [test_submissions.py](../tests/test_submissions.py)，D 代表 [test_dispatch.py](../tests/test_dispatch.py)，C 代表 [test_cancellations.py](../tests/test_cancellations.py)，R 代表 [test_crash_replay.py](../tests/test_crash_replay.py)。

| Gate / AC | FR / AD / Story | 输入 → 核验的结果 | 对应测试 |
| --- | --- | --- | --- |
| 01 / 01 | FR-01/02/03 · AD-2/7 · 1.1/1.2 | 双卡忙、两组先后提交 → 本人队位 1、2，可见忙因；未知显存保留 | S cross_group_positions_follow_commit_order_after_reverse_receipts_and_restart；S unknown_memory_is_persisted_and_owner_can_verify |
| 01 / 02 | FR-01/02/04 · AD-2/3 · 1.2/2.2 | 同时间入队、仅一卡恢复 → 先提交者持唯一可用卡，后来者队位变 1 | S cross_group_positions_follow_commit_order_after_reverse_receipts_and_restart；D single_available_gpu_keeps_global_fifo_with_concurrent_claims |
| 01 / 03 | FR-03/06 · AD-4/6 · 2.3/2.4 | 启动后模拟完成、OOM 或失败 → 终态可读，原卡交接，OOM 原参数保留、唯一启动 | D end_is_atomic_and_original_gpu_handoff |
| 01 / 13 | FR-02 · AD-2 · 1.2/2.2 | 回拨墙钟、反序返回回执、重启再提交 C → 序号与队位保持，C 排第三，开放一卡后 A 先领取 | S cross_group_positions_follow_commit_order_after_reverse_receipts_and_restart（重启先观察到监测失效，重新发布观测后才派发） |
| 02 / 04 | FR-03/04 · AD-5 · 2.1/2.2 | 失效、过期、可见性未知 → 无新租约，本人可见相应原因 | D claim_uses_only_latest_valid_snapshot |
| 02 / 05 | FR-03/04 · AD-3/5 · 2.1/2.2 | 有效观测后失效、恢复时两卡交换占用 → 唯一新领取在当前可用卡 | D claim_uses_only_latest_valid_snapshot |
| 02 / 14 | FR-03/04/07 · AD-4/5/6 · 4.1/4.2/4.5 | 已领取后阻断、旧启动重试、核实后回队；另令取消先提交 → 保持原序与原因或保持已取消，旧恢复零写入 | D start_deadline_commit_order、blocked_start_leaves_committed_state_untouched、requeue_while_observation_blocks_dispatch、cancel_commits_before_late_recovery |
| 02 / 15 | FR-02/04 · AD-2/3/5/6 · 4.2 | A 待回队、GPU 2 可用、B 先到写入入口 → B 因有早到待恢复者受阻，A 原序重领新卡 | D recover_competes_before_writer_entry、earlier_requeue_eligibility_blocks_later_claim |
| 03 / 06 | FR-05 · AD-1/3/4 · 2.2/2.3/4.6 | 领取争同卡并重试 → 唯一当前租约，历史区间不重叠，重放后唯一启动 | D single_available_gpu_keeps_global_fifo_with_concurrent_claims、history_preserves_disjoint_intervals_and_unique_current_leases；R claim_crash_preserves_fifo |
| 03 / 07 | FR-05/07 · AD-1/4 · 3.2 | 控制取消或启动先提交，再重放 → 取消胜则释放且零启动，启动胜则过截止点且唯一启动 | C admitted_cancel_start_commit_order_and_lost_receipt |
| 03 / 08 | FR-04/05 · AD-4/6 · 3.3/4.6 | 屏蔽启动事实并推进超时、重启 → 原租约保留，原卡零新增派发，原任务不重复启动 | D unknown_start_retains_original_card；R hidden_execution_through_timeout_and_restart |
| 04 / 09 | FR-07 · AD-4/7 · 3.1 | 两卡忙时本人撤回首项 → 终态已取消，零启动，释放一卡后仅后继任务获准 | C cancel_once_moves_next_task_and_only_next_can_claim |
| 04 / 10 | FR-02/03/07 · AD-3/4/6 · 3.2/4.5 | 已领取未启动时本人取消 → 原租约只释放一次，旧恢复不能回队，B 取得原卡 | C admitted_cancel_start_commit_order_and_lost_receipt；D cancel_commits_before_late_recovery |
| 04 / 11 | FR-01/08 · AD-7 · 1.3/3.1/3.2 | 本人、同组非本人、异组、匿名访问四类入口 → 负向响应无私有标记、无任务变更；本人读与取消成功 | S private_output_and_tasks_require_the_trusted_owner；C nfr02_read_and_cancel_matrix |

FR-09 / AD-8 / AC-12 为真实 L20 条件目标。上述 14 项为模拟验收，真实设备派发保持关闭。

## NFR-01 · 故障恢复一致性

FR-05/07，AD-1/3/4/5/6，Story 4.6。已提交领取后、已取消但未收回执、启动已记录但未收回执等 8 个进程场景均保留逐例状态。核对[原始 JSONL](../_bmad-output/implementation-artifacts/story-4-6-crash-replay.jsonl)内每个 nfr 数组，8/8 为 [0,0,0]，三列依次是重复启动数、同卡历史租约重叠对数、已成功取消任务的启动数。12 项专项包含 8 个场景和 4 个计算器对照，计入 Python 全量。此前 4 个临时变异对照另见[独立复审](../_bmad-output/implementation-artifacts/spec-4-6-用崩溃重放验证一致性门槛.md)。

## NFR-02 · 本人读取与实际取消

FR-01/08，AD-7，Story 1.3/3.1/3.2。在排队及已获租约两种状态下，分别使用同组其他账号、异组账号、匿名会话，每种再区分仅持已知标识和额外伪造所有者/组字段。12 组各请求列表、详情、私有输出以及实际取消 POST 一次，共 48 次负向请求。每次检查响应码与标记，随后用独立 SQLite 连接比对任务、队列版本、租约、取消请求、恢复阻断、准入、启动及结果等表。已认证用户读取空的本人列表属于正常授权。每组最后以本人身份读取合成日志并成功取消，再核对列表和详情中的终态。原有 S 套件另检验命令、路径、环境及日志标记。

专项实测 12/12 通过。48 次负向请求中越权成功 0、泄露标记的响应 0、造成未授权持久状态变更的请求 0。12 组本人读取和实际取消正对照全部成功。专项已包含在全量回归中。

## R8 · 从干净检出安装与运行

1. 在本机从 `1df2862` 新建独立工作树。起始时无项目虚拟环境、node_modules 或 .tools。使用已有 Python 3.12.14 引导，Node 22.23.5、npm 10.9.9 通过当前终端 PATH 提供。这是新检出的安装记录，无法据此判定两位成员使用的物理机器是否不同。
2. 执行 `./scripts/bootstrap.ps1 -PythonCommand <Python解释器路径>`。首次在 PyPI 构建后端元数据下载时超时；切换默认索引触发 --locked 拒绝。恢复原索引并在该终端设置 `$env:UV_HTTP_TIMEOUT='240'` 后重试成功。uv 0.13.0 安装锁定依赖，check_env 输出 PASS，npm ci 安装 100 包，BMAD 6.12.1 完成 core、bmm 和 29 个 Codex 技能初始化。安装器会重写部分 BMAD 配置与清单，该副作用只发生在安装工作树。
3. 使用该工作树的解释器执行分支中的 [check_install.py](../scripts/check_install.py)。脚本以合成账号的随机临时密码和独立数据库启动一个 Uvicorn 进程，绑定 127.0.0.1。健康、登录、提交、本人列表和详情共五个 HTTP 响应均为 200，唯一任务处于 queued，队位为 1。数据库位于临时目录，退出后回收。HTTP 实测与 [rare 的浏览器复核](ux-review/README.md)分别取证。

2026-12-06 合并复核修订了烟测。它把已绑定的回环监听套接字交给唯一的 Uvicorn 子进程，显式指定临时数据库。设置 `WEB_CONCURRENCY=2` 和 `UVICORN_RELOAD=1` 后复测，仍只启动一个服务进程，五个 HTTP 检查全部通过，脚本结束后未遗留该进程。

在仓库根目录复现安装后的检查。

```powershell
. ./scripts/env.ps1
uv run --locked python scripts/check_env.py
uv run --locked python scripts/check_install.py
uv run --locked ruff check .
uv run --locked pytest -q
node --test tests/submission_page.test.cjs tests/tasks_page.test.cjs
```

实验 A 的输入隔离、候选任务、计数规则与缺测项见[取证方案](experiment-a.md)及[项目复盘](../retrospective.md)。
