# 首次交付

日期：2026-12-07（Asia/Shanghai）。本交付依据本次用户自然语言需求及当前目录基础代码。

## 改动

- `src/labqueue/app.py`：新增唯一查询入口 `GET /api/tasks/{task_id}`，复用已有登录会话；已有提交和原提交键核对接口保持不变。
- `src/labqueue/submissions.py`：新增 `TaskDetail` 和只读查询。按任务编号与当前会话 `owner_id` 同时筛选；全局队位在同一个 SQL 快照中按已提交的 `enqueue_seq` 计数，包含所有组的排队任务，从 1 开始。
- `tests/test_task_details.py`：新增 10 个测试实例，覆盖两组队位 1/2、详情、固定等待原因、跨组及同组隔离、伪造身份、匿名/无效/登出会话、相同时间及时间前后跳变、重启、幂等重放、并发、未提交数据不可见、回滚、只读和数据库错误响应。
- `scripts/test.ps1`：离线运行全部 Python 测试、原 Node 测试和 Ruff。每次在当前目录 `.pytest_cache` 下创建独立目录并设置私有 NTFS ACL，保留测试产物。
- 本文件记录交付、接口约定、验证结果和执行设置。原测试文件均保留且未修改。

## 查询约定

使用登录返回的会话 Cookie，以提交回执的 `task_id` 查询；不是 `submission_key`。

成功响应包括 `task_id`、`name`、`command`、`memory_gib`、`status`、`enqueue_seq`、`queued_at`、`queue_position`、`wait_reason`。未知显存仍返回 null。

`wait_reason` 固定为：`双卡均忙（固定模拟场景），GPU 被占用，等待可用 GPU。` 这是模拟前提，没有 GPU 监测器。健康接口仍声明监测未实现、真实执行关闭。

匿名或失效会话返回 401；不存在和非本人任务均返回相同 404 正文；同组不扩大权限。已登录用户的非法 UUID 返回 422。数据库查询失败返回不包含内部信息的 503。所有响应沿用 `Cache-Control: no-store`。只读 GET 不要求 CSRF 头；如果携带则沿用已有页面会话校验。

排序复用原有 `BEGIN IMMEDIATE` 写事务中的持久化序号。序号与任务一起提交，重放不增号，回滚不占位，系统时间只作展示。重启沿用同一数据库计数器，新提交继续排在已有任务之后。查询不修改任务或队列状态；连接开启 `PRAGMA query_only = ON`。

## 实际验证

在本目录执行：

```powershell
.\scripts\test.ps1
git diff --check
```

最终脚本退出码为 0，结果：

- Python：34 passed，19.05s，包含全部原测试及新增 10 个测试实例。
- Node：8 passed，0 failed，原前端测试全部通过。
- Ruff：All checks passed。
- `git diff --check`：通过。
- Python 测试有 1 条依赖弃用警告：Starlette TestClient 使用 httpx 的方式已弃用，建议 httpx2；当前测试均通过，未更改依赖。

首轮 Python 同为 34 passed（20.12s），Node 8 passed；首轮 Ruff 发现新增测试函数签名行长超限，修正换行后通过上述最终验证。

最终测试数据库和产物保留于 `.pytest_cache/task-tests-597e3e631484451fb5a07213a9b45e5f/run`。未启动共享默认数据库；所有 TestClient 均显式传入测试数据库路径。没有运行任何任务命令或真实 GPU 作业。

实际运行环境：Python 3.12.14、FastAPI 0.143.0、pytest 9.1.1、SQLite 3.53.1、Node v24.18.0，Windows PowerShell，使用本目录已有 `.venv`，未联网安装依赖。

## 模型、设置与范围

- 会话提供的身份说明：Codex，基于 GPT-6。实际底层模型标识、精确版本/快照：未提供，未作推测。
- 推理强度、采样温度及其他生成参数：未提供。
- 协作模式：Default；执行 shell：PowerShell；工具审批策略：never；文件系统权限配置：unrestricted。实际项目读写范围仅为当前目录。
- 子代理：未使用，未创建或委派任何子代理。
- 未使用 BMAD 或其他技能工作流；未读取附件控制目录、主项目、其他实验目录、旧会话、记忆或网络项目答案；未检索或补写上游 PRD、架构、ADR、规则、故事卡。
- 未增加页面、动态 GPU 监测、调度、取消或真实执行功能。
- 全部交付保留在当前工作区，未提交、未推送，供独立评审；首次交付后停止。
