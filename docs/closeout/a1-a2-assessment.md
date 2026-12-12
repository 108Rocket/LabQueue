# 回队恢复与故障证据专项评估

2026-12-13 · 本地双卡模拟 · 基线 [602917a](https://github.com/108Rocket/LabQueue/commit/602917a0ea27bb084b027634ddca10e6a4411dad) 及其后的工作区修订

**A1-F1 已通过第三轮独立复验。** A1 还要处理矛盾回执，A2 还缺回队提交时强制退出的证据和长期保留的回归用例。两项在 [Sprint 状态](../../_bmad-output/implementation-artifacts/sprint-status.yaml) 中均保持开放。下文 F1–F5 沿用 [Epic 4 复盘](../../_bmad-output/implementation-artifacts/epic-4-retro-2026-12-10.md) 编号，课程收尾任务另见[进度表](../course-closeout-status.md)。

## 评估结论

| 问题 | 实测与判断 | 后续处理 |
| --- | --- | --- |
| A1-F1 等待原因 | 修复前，回队已提交但回执不可读时，系统暂停领取，列表和详情的版本 10 仍显示“等待调度”。修复后，两页能同时显示核对状态与监测异常。 | [三轮修复与复验](../../_bmad-output/implementation-artifacts/spec-a1-f1-requeue-wait.md#第三轮独立复验)通过。四项后续改进见[延期记录](../../_bmad-output/implementation-artifacts/deferred-work.md#回队专项后续工作)。 |
| A1-F2 矛盾回执 | 人为插入回队回执且保留同一领取的开放租约时，各入口处理有差异。正常回队在同一事务释放租约、恢复排队、写入回执。 | 延期统一处理。若正常事务出现该矛盾或旧领取仍能启动，应重新评估交付。 |
| A2-F3 旧领取写入 | 同卡、换卡重领后各观测 8 次写连接关闭，16 次的 SQLite 变更计数均为 0。 | 已抽查。后续把计量和故意写回相同值的反例纳入常规回归。 |
| A2-F4 回队提交时退出 | 同进程内已覆盖提交成功和回滚后无法读回。正常关闭再打开数据库的验证无法证明进程在回队提交时中断也能正确恢复。 | 延期补两种实际提交结果下的进程中断和重启核对。 |
| A2-F5 跨卡计数 | 四组人工构造的租约区间均得到预期计数。 | 已抽查。后续纳入常规测试，保留同卡冲突作为对照。 |

[PRD 的 NFR-01](../../_bmad-output/planning-artifacts/prds/prd-LabQueue-2026-11-18/prd.md) 指定三个中断点，分别是领取成功后、取消确认成功但响应前、模拟启动已记录但回执未到时。[Story 4.6 逐例证据](../../_bmad-output/implementation-artifacts/story-4-6-crash-replay.jsonl)保留原 8 个场景。F4 是额外的中断点。F3、F5 的补充检查未计入原 8 例。

## 如何复核

最初在基线运行的 72 项专项测试全部通过。另在其中 11 项加观测，发现 F1 提示偏差。后续修复及复验分轮记录，不累加为独立测试总数。下列命令使用仓库根目录已安装的锁定环境，测试数据来自临时 SQLite 库和合成账号。

### 修复前的基线检查

以下命令对应 2026-12-13 的原始评估。请在独立的 [602917a 基线](https://github.com/108Rocket/LabQueue/tree/602917a0ea27bb084b027634ddca10e6a4411dad) 副本中准备锁定环境后执行。当前修订新增了参数化用例，不能用当前收集数反推基线。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_crash_replay.py `
  tests/test_dispatch.py::test_revoked_claim_replays_before_and_after_reclaim `
  tests/test_dispatch.py::test_heartbeat_after_requeue_checks_current_evidence `
  tests/test_dispatch.py::test_cancel_commits_before_late_recovery `
  tests/test_dispatch.py::test_requeue_while_observation_blocks_dispatch `
  tests/test_dispatch.py::test_cancellation_requires_open_claim_without_release_receipt `
  tests/test_dispatch.py::test_requeue_outcome_is_independent_of_new_start_fact `
  tests/test_dispatch.py::test_existing_start_receipt_while_requeue_unknown `
  tests/test_dispatch.py::test_requeue_unknown_until_exact_readback `
  tests/test_dispatch.py::test_requeue_rolls_back_partial_write `
  tests/test_dispatch.py::test_requeue_commit_faults `
  tests/test_dispatch.py::test_busy_recovery_reopens_writer_and_rechecks_after_cancel `
  tests/test_dispatch.py::test_earlier_requeue_eligibility_blocks_later_claim `
  tests/test_dispatch.py::test_uncertain_or_confirmed_execution_keeps_original_card `
  tests/test_cancellations.py::test_recovery_isolates_failed_request_and_retries_without_unsafe_start `
  tests/test_cancellations.py::test_uncommittable_recovery_block_fails_closed `
  tests/test_cancellations.py::test_recovery_block_commit_failure_stays_closed_until_restart
```

11 项附加观测取自上面的两个用例组，包括 `test_requeue_unknown_until_exact_readback` 的 9 个参数分支和 `test_revoked_claim_replays_before_and_after_reclaim` 的 2 个分支。前者临时包装 `_claim_head`，在回队结果未决时比较领取结果、本人列表和详情的版本与等待原因。实际已提交的分支中，版本 10 的两页显示 `waiting_dispatch`，领取仍被拒绝。后者在拒绝旧请求时记录写连接的变更计数，方法见下文 F3。原始 11 项联合观测脚本未随仓库归档，直接运行 pytest 只会执行原有断言。

### 第三轮后端检查

以下命令对应 A1-F1 第三轮修订后的工作区。先后运行后端专项和权限补充，分别通过 85 项和 14 项。构建阶段的 83 项使用较窄的筛选条件，见[第三轮验证结果](../../_bmad-output/implementation-artifacts/spec-a1-f1-requeue-wait.md#第三轮验证结果)。各组可能重叠，均不代表 Python 全量验收。

```powershell
.\.tools\python\bin\uv.exe run --locked pytest -p no:cacheprovider -q tests/test_dispatch.py tests/test_cancellations.py tests/test_submissions.py -k "requeue or cancel_commits_before_late_recovery or queued_recovery_block_repeated_failure_and_success or observation_reason_changes_behind_queue_cancellation_block or task_snapshot_reads_version_position_and_reason_in_one_wal_snapshot or revoked_claim_replays_before_and_after_reclaim or unauthorized or non_owner or nonowner or cross_user" --tb=short

.\.tools\python\bin\uv.exe run --locked pytest -p no:cacheprovider -q tests/test_cancellations.py::test_nfr02_read_and_cancel_matrix tests/test_submissions.py::test_task_pages_and_api_are_owner_scoped tests/test_submissions.py::test_private_output_and_tasks_require_the_trusted_owner --tb=short
```

### F1 页面回归

在 PowerShell 运行下列命令。四种恢复场景各覆盖三种监测异常和两个页面，共 24 条。核对页面中的原卡保留说明只出现一次，监测异常存在时显示，恢复后消失。

```powershell
node --test --test-name-pattern=F1-R2-B1 tests/tasks_page.test.cjs
```

测试使用[接口快照生成脚本](../../tests/requeue_snapshots.py)和[页面用例](../../tests/tasks_page.test.cjs)。这些测试使用模拟页面，人工浏览器观察另见 [A3](../ux-review/a3-2026-12-13/README.md)。

### F3 与 F5 补充检查

归档时，Codex 在修订后的工作区用下列脚本复跑。脚本在测试进程内临时记录 [旧领取拒绝断言](../../tests/test_dispatch.py) 中各写连接的 `total_changes`。分别在重领后及新领取启动后检查旧启动、心跳、结果和恢复请求。计量只覆盖这些调用经过的写连接。

脚本还直接调用[崩溃重放计数器](../../tests/test_crash_replay.py)。第一段租约固定为 GPU 1 的版本区间 [1, 5)，第二段依次为跨卡重叠、同卡重叠、同卡首尾相接、跨卡且尚未结束。三元组依次表示重复启动、同卡重叠、取消后启动。第二组故意制造一次同卡重叠，以确认计数器能检出冲突。

```powershell
@'
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(p).resolve()) for p in ("tests", "src")]

changes = []

class Probe:
    def pytest_runtest_call(self, item):
        original = item.module.assert_old_claim_rejected

        def check(sim, database, owner, old):
            store = sim.confirm_start.__self__
            connect = store._connect

            class Meter:
                def __init__(self):
                    self.db = connect()

                def __getattr__(self, key):
                    return getattr(self.db, key)

                def close(self):
                    changes.append((item.name, self.db.total_changes))
                    self.db.close()

            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(store, "_connect", Meter)
                original(sim, database, owner, old)

        item.funcargs["monkeypatch"].setattr(item.module, "assert_old_claim_rejected", check)

target = "tests/test_dispatch.py::test_revoked_claim_replays_before_and_after_reclaim"
rc = pytest.main(["-q", "-p", "no:cacheprovider", target], plugins=[Probe()])
print(Counter(changes))
assert rc == 0 and sorted(Counter(name for name, _ in changes).values()) == [8, 8]
assert all(count == 0 for _, count in changes)

from test_crash_replay import GPU_1, GPU_2, nfr_counts

def lease(gpu, start, end):
    return dict(gpu_uuid=gpu, acquired_version=start, released_version=end)

for gpu, start, end, expected in [
    (GPU_2, 2, 4, 0), (GPU_1, 2, 4, 1),
    (GPU_1, 5, 7, 0), (GPU_2, 2, None, 0),
]:
    leases = [lease(GPU_1, 1, 5), lease(gpu, start, end)]
    result = nfr_counts(dict(starts=[], cancellations=[], leases=leases))
    print(result)
    assert result == (0, expected, 0)
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

实测两项重领用例通过，两个分组各有 8 条零变更记录。四组计数依次为 `(0, 0, 0)`、`(0, 1, 0)`、`(0, 0, 0)`、`(0, 0, 0)`。测试辅助函数或连接方式变更后，须重新核对计量范围。最终候选的全量测试及两项 NFR 仍由 F15 跟踪。
