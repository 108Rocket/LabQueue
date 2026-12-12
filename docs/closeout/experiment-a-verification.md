# 实验 A 归档复验

**结论**　X 的列表首交满足共同标准。Y 的详情首交能返回正确队位，但缺少同次读取的快照版本，维持首审退回。只在副本上应用既有补丁后，Y 通过相同检查。没有改写首交，也没有重新开始实验。

2026-12-12，Vamsinger 的收尾 Codex 会话从 [main 的合并版本 62420da](https://github.com/108Rocket/LabQueue/commit/62420da5e8389af9c73e4538ebbd0293a6ebc2c0) 读取材料并运行自动化检查。这次复验已知先前结论，不能用来证明早期首审采用了盲审，也不代表组员签收。

## 独立复审结论

2026-12-12，独立 Codex 会话「复审 LabQueue 实验 A 归档」在 `62420da` 上核对六份待提交材料。复审轮次 `01a26ac8-afe7-7ab1-8516-7122bce10b1d`，结论为 **通过，建议提交**，必须修复项 0 个。

复审核对了输入清单、原始会话、两份首交、测试断言、Y 补丁与指标。另在内存 SQLite 中将持久版本从 2 改为 17，队位保持 1。X 和修复后的 Y 都读到 17，原始 Y 仍缺版本。此项是复审方的补充 SQL 检查，独立于下方五组复跑。复审方没有重跑五套环境，也没有改变历史首审结论。

## 首交依赖锁文件

首交包中冻结的架构文档按原工程位置引用 `../../uv.lock`，单独浏览归档时该路径会失效。可直接查看[候选版本的相同锁文件](https://github.com/108Rocket/LabQueue/blob/de6bafdae0c833b675eea6ca55d529a37674182f/uv.lock)，或从 [X 首交包](../experiments/experiment-a-2026-12-07/first-delivery/X/source.zip) 和 [Y 首交包](../experiments/experiment-a-2026-12-07/first-delivery/Y/source.zip) 根目录读取 `uv.lock`。

2026-12-13 逐字节核对三份文件，SHA-256 均为 `5a1b5b1aebc7e9af39fe9097fa4ea01e48fd7b849338ffd0e478c9d34b2f8ca3`。保留冻结材料及其原始引用，41 份文件仍与[归档清单](../experiments/experiment-a-2026-12-07/SHA256.json)一致。归档内的待办说明反映首交时点，后续结论见[五项指标与局限](experiment-a-results.md)。

## 输入、时序与可比性

- 对照[外层清单][outer]的 41 项和[首交清单][inner]的 24 项，逐项 SHA-256 相符。两份清单范围重叠，数量不相加。两路 ZIP 注释与各自收据的提交号一致，源码压缩包及脱敏对话的哈希与收据相符。
- 两路均从 `a5509b1` 准备，X 初始提交 `d03f4c2`，Y 初始提交 `c48eda7`。两份基线的 src、scripts、tests 及 Python、Node 依赖清单与锁文件共 15 份，路径和字节均相同。X 另有 PRD、架构、上下文、故事卡和 bmad-build 技能，Y 的基线未包含这些文件。
- [过程记录][rounds]和 [X 收据][xr]、[Y 收据][yr]显示，12 月 7 日先完成 Y（17:07:29），再完成 X（18:29:19），均为北京时间。Vamsinger 声明两路均使用 Codex 和 GPT6-Astra 高。无法从归档独立证明底层模型、自动注入的上下文或首审模型设置完全一致。
- [首审交接说明][handoff]要求分开评审再比较。现有[共同首审记录][results]同时列出两路结论。未见两份各自先行保存的独立报告，无法还原当时的交互顺序。本次按对象分别列证，保留上述限制。

## 固定首交的复查

依据[冻结规则][rubric]，A1 至 A5 分别检查本人查询、其他所有者隔离、匿名拒绝、固定双忙队位、重启后顺序。共同门槛还要求 GET 只读，响应版本与查询内容来自同一已提交快照。下表函数位于两份源码包各自的 tests 目录，名称省略 `test_` 前缀。

| 检查 | [X 列表首交][xs] · test_task_list.py | [Y 详情首交][ys] · test_task_details.py |
| --- | --- | --- |
| A1 本人 | 通过，`empty_list_and_global_positions_only_expose_own_whitelisted_fields` | 通过，`two_groups_see_global_positions_and_fixed_simulated_wait` |
| A2 隔离 | 通过，`no_other_owner_access_even_with_known_ids_or_forged_claims` | 通过，`only_owner_can_read_even_with_known_id_or_same_group` |
| A3 未登录 | 通过，`anonymous_invalid_and_expired_sessions_are_denied` | 通过，`anonymous_invalid_and_logged_out_sessions_are_rejected` |
| A4 队位 | 通过，`rank_counts_queued_tasks_not_sequence_or_owner_row_number` 和 A1 用例 | 通过，A1 用例与下方序号空洞检查 |
| A5 重启 | 通过，`fifo_and_restart_ignore_wall_clock` | 通过，`order_survives_equal_or_changed_clock_replay_and_restart` |
| 共同门槛 | 通过，`TaskList` 和 `list_owned` 返回快照版本 2，队位 1 | **未通过**，`TaskDetail` 和 `task_detail` 仅返回队位 1，缺少版本 2 |

**Y 首交缺陷**　定位到 `src/labqueue/submissions.py` 第 43、126 行起的响应模型和只读查询。该问题阻塞此切片的首审，涉及 [AD-2][arch] 与[规则 2][context]。从首交的第 2 轮交付快照可见，发现于共同首审。修订结果另列，首审结论保持不变。动态监测、取消与真实 GPU 派发均不在本次范围。

## 复跑和修订证据

[运行摘要](experiment-a-verification.json)保存各项退出码及探针输出。Windows、Python 3.12.14、Node.js 24.18.0，五个临时目录各自使用归档锁文件安装依赖。首次并行执行时，部分临时环境清理遇到 Windows 文件占用。本表取改用依赖复制模式后完整复跑的结果。

| 对象 | 环境与 Ruff | Python 通过 | Node 通过 | 版本探针退出码 |
| --- | --- | ---: | ---: | --- |
| X 基线 | 通过 | 24 | 8 | 不适用 |
| Y 基线 | 通过 | 24 | 8 | 不适用 |
| X 首交 `23ab352` | 通过 | 39 | 8 | 0 |
| Y 首交 `dee6b5a` | 通过 | 34 | 8 | 1，缺少版本 |
| Y 首交副本加补丁 | 通过 | 34 | 8 | 0 |

各次 Python 测试均有 1 条 Starlette 弃用提示。两路原测试都通过，额外的[共同探针](experiment-a-probe.py)才复现了差别。探针在临时数据库移除前序任务，使入队序号 2 对应当前队位 1，再比较 GET 前后数据库内容及版本。Y 修订在同一条 SELECT 中读取版本，补充响应断言，复跑返回 2，数据库内容未被查询改动。

原计划将问题交回实施会话。实际由 108Rocket 的 Codex 会话在 Y 的独立副本上修订。本次先执行 `git apply --check` 再应用[同一补丁](experiment-a-y-repair.patch)。归档保留补丁，未见单独的实验修复提交号，使用首交 SHA 和补丁 SHA-256 标识复验对象。补丁仅用于实验。

## 复现方法

使用 Windows PowerShell。先在主仓库根目录保存 `$evidence = (Resolve-Path .\docs\closeout).Path`，确保会话可调用 uv 0.13.0、Python 3.12.14 和 Node.js 24.18.0。将 X、Y 的 baseline.zip、source.zip 以及额外一份 Y source.zip 分别展开到五个空目录。本轮仅使用各压缩包的根文件及 src、tests、scripts 目录，不依赖主仓库源码。

在每个副本的根目录执行下列命令。先将 `$case` 设为表中对应的 X-base、Y-base、X、Y 或 Y-fixed。仅 Y-fixed 应用补丁。离线安装使用已缓存的锁定依赖。

```powershell
$case = 'X'
$env:PYTHONPATH = "$PWD\src;$PWD\tests"
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONIOENCODING = 'utf-8'
if ($case -eq 'Y-fixed') {
    git apply --check "$evidence\experiment-a-y-repair.patch"
    if ($LASTEXITCODE -ne 0) { throw '补丁不适用于当前副本' }
    git apply "$evidence\experiment-a-y-repair.patch"
    if ($LASTEXITCODE -ne 0) { throw '补丁未成功应用' }
}
uv sync --link-mode copy --locked --offline --no-install-project --python 3.12.14
if ($LASTEXITCODE -ne 0) { throw '依赖准备失败' }
.\.venv\Scripts\python.exe scripts/check_env.py
.\.venv\Scripts\ruff.exe check src tests scripts
if ($case -in 'X','Y','Y-fixed') {
    .\.venv\Scripts\python.exe "$evidence\experiment-a-probe.py" $case.Substring(0,1)
    Write-Output "探针退出码 $LASTEXITCODE"
}
node --test tests/submission_page.test.cjs
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

原始 Y 的探针应因版本缺失而退出 1，其他异常需单独排查。X 与 Y-fixed 的预期退出码均为 0。[运行摘要](experiment-a-verification.json)中基线的探针字段为空。现有材料未保留完整终端日志及其哈希，也未单独测量 X 内部评审耗时。

## 五项指标复算

| 指标 | X | Y | 计数依据 |
| --- | ---: | ---: | --- |
| 首交平均交互轮数 | 2 / 1 | 2 / 1 | X 含 uv 启动失败，Y 含附件澄清，四条事件均能定位原会话轮次 |
| 含修复的完整人工交互轮数（同一指标补充口径） | 2 | ≥2 | Y 缺少修复交互记录，无法精确比较 |
| 首次评审通过率 | 1 / 1 | 0 / 1 | 各分配一个任务，必须同时满足 A1–A5 和共同门槛 |
| 项目规则违规次数 | 0 | 1 | 缺版本，对应规则 2 |
| ADR 冲突次数 | 0 | 1 | 同一根因对应 AD-2，不能合称两个缺陷 |
| 首次交付后返工的故事数 | 0 / 1 | 1 / 1 | Y 有一次副本修订，X 的[内部评审][internal]发生于首交前 |

[方案](../experiment-a.md)的完整交互轮数包含修复。X 无首交后修复，共 2 轮。Y 缺少修复会话的人工输入记录，总轮数只能确定至少 2 轮。一份补丁无法推出一次人工对话。共同评审的对话轮数也未单独归档。

Y 的[自然语言需求][d]要求正确队位和等待原因，未明写响应版本。版本来自冻结的架构和项目规则。两路都完成了基本查询，规划材料可能帮助 X 注意到这项额外要求。仅两例、先后顺序固定、题目有差异，且 X 使用了内部评审，无法把差异单独归因于 BMAD。缺少实际规划人时和有效工作人时，只有当每个故事平均节省的人时达到规划投入的 1/12，12 个故事才足以抵回投入。

[outer]: ../experiments/experiment-a-2026-12-07/SHA256.json
[inner]: ../experiments/experiment-a-2026-12-07/first-delivery/SHA256.json
[rounds]: ../experiments/experiment-a-2026-12-07/first-delivery/control/process-record.csv
[xr]: ../experiments/experiment-a-2026-12-07/first-delivery/X/receipt.json
[yr]: ../experiments/experiment-a-2026-12-07/first-delivery/Y/receipt.json
[xs]: ../experiments/experiment-a-2026-12-07/first-delivery/X/source.zip
[ys]: ../experiments/experiment-a-2026-12-07/first-delivery/Y/source.zip
[internal]: ../experiments/experiment-a-2026-12-07/first-delivery/X/internal-review.md
[handoff]: ../experiments/experiment-a-2026-12-07/first-delivery/README.md
[rubric]: ../experiments/experiment-a-2026-12-07/first-delivery/review-rubric.md
[arch]: ../experiments/experiment-a-2026-12-07/first-delivery/fixed-reference/architecture.md
[context]: ../experiments/experiment-a-2026-12-07/first-delivery/fixed-reference/project-context.md
[d]: ../experiments/experiment-a-2026-12-07/first-delivery/requirements/D.md
[results]: experiment-a-results.md
