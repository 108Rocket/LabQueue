---
title: '本人任务列表'
type: 'feature'
created: '2026-12-07'
status: 'done'
route: 'oneshot'
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="用户任务范围，未经用户变更不得修改">

## Intent

已登录研究生通过只读 HTTP 接口查看本人任务列表，空列表正常返回。每条排队任务显示从 1 开始的全局队位及 GPU 被占用的等待原因，明确这是固定双卡均忙模拟前提。

沿用现有登录、提交与 SQLite 存储，以持久 enqueue_seq 排序，不用墙钟决定顺序。同时间、墙钟回拨、回执逆序不改变队位；重启保留顺序，新任务排在已有任务之后。同组、异组、已知任务编号或伪造身份均不能读取他人任务，匿名拒绝。

仅按 REQUIREMENT.md 实现列表查询，不增加详情、页面、监测、调度、取消或执行。保留原测试；测试数据库独立并位于当前目录；不启动共享默认库、不安装依赖、不修改全局 PATH、不访问其他项目或网络答案。首次交付保留实现、测试与内部评审记录后停止，不推送。

</frozen-after-approval>

## Implementation Notes

- 调查结论：无待澄清的用户意图、无不可逆操作；无迁移。改动限定 submissions.py、app.py、新测试、README 与交付记录，采用 oneshot。
- 代码映射：submissions.py 的 SubmissionStore._write 已在 BEGIN IMMEDIATE 中递增持久计数器并提交后返回；保持原写路径。app.py 复用 require_session、可选会话凭证核验和 no-store。storage.py、auth.py 保持原样。
- 方案：GET /api/tasks 无查询授权参数；白名单返回本人任务，包含 task_id/name/status/enqueue_seq/queued_at/memory_gib/queue_position/wait_reason。同一只读事务读取 snapshot_version 与任务，队位统计所有用户中仍排队且序号较小的任务。响应标注固定模拟场景；存储异常返回通用 503。
- 验证计划：跨组队位 1/2、空列表、相同/回拨时钟、重启与新任务 3、回执逆序、本人及同组/异组/匿名隔离、已知 ID 与伪造声明、只读性和快照一致性。运行原 Python/Node 测试、ruff、临时库环境检查。
- 初始版本：d03f4c25ef10af7ba38a21007fd83762341b8517；分支 codex/experiment-a-x，启动调查时工作区干净。
- 已实现：submissions.py 新增白名单列表模型及 query_only 读事务；app.py 新增 GET /api/tasks，复用身份校验及通用 503；README 说明固定模拟边界。原提交写路径、存储结构、原测试未修改。
- 新增 tests/test_task_list.py：首次完整 pytest 为 35 passed（含原测试），Node 原测试 8 passed。初次 lint 发现行长、导入排序、未使用导入，格式修正后 ruff check . 通过。临时库环境检查通过。
- 内部评审后：列表以 mode=ro 禁止查询创建缺失数据库；队位改为 queued 集合一次 row_number 计算后筛选本人，等价于前序仍排队数加一。补充有效 token、未提交写事务及读中途故障测试。具体发现和核查见 internal-review.md。
- 修复后完整验证：pytest 39 passed（1 条依赖弃用警告），ruff check . 通过；原 Node 测试先前 8 passed，相关前端未改变。全部交付保留于当前工作区并按技能本地提交，不推送。首次交付后停止。

## Review Triage Log

- medium / patch：默认连接在库丢失时创建空库是真实可达故障；列表专用只读打开方式修复并回归。
- medium / patch：相关 COUNT 重复扫描的成本随积累任务增长；改为一次窗口排名，无性能阈值或实测吞吐声明。
- low / patch：正确会话 token 正向测试缺口，已补相同响应断言。
- low / patch：未提交事务可见性的直接证据缺口，已补提交/回滚两种分支。
- low / patch：读事务内故障清理的证据缺口，已补关闭连接、通用错误及恢复断言。
