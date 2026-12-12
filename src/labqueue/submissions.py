"""任务提交、模拟领取与启动、幂等重放和只读核对。"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import UUID4, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from labqueue.auth import Account
from labqueue.cancellations import (
    CANCEL_ELIGIBLE_SQL,
    CancellationFact,
    initialize_cancellations,
)
from labqueue.leases import (
    ClaimBlocked,
    ClaimCommitUnknown,
    ClaimedLease,
    ClaimResult,
    RequeueCommitUnknown,
    dispatch_options,
    initialize_leases,
    read_claim,
    record_claim,
    requeue_claim,
)
from labqueue.observations import (
    SimulatedObservations,
    WaitingReason,
    admitted_waiting_reason,
    initialize_observations,
    read_admission,
    read_admission_for_dispatch,
)
from labqueue.results import (
    EndBlocked,
    EndCommitUnknown,
    EndConfirmed,
    EndReport,
    decide_end,
    initialize_results,
    read_result,
)
from labqueue.start_facts import (
    HEARTBEAT_TIMEOUT,
    LEASE_TIMEOUT,
    StartFact,
    initialize_start_facts,
    start_fact,
)
from labqueue.starts import (
    StartBlocked,
    StartCommitUnknown,
    StartConfirmed,
    StartResult,
    decide_start,
    initialize_starts,
    read_start,
)
from labqueue.storage import prepare_storage, rollback_open_transaction, verify_storage

LOCK_WAIT_SECONDS = 2


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_key: UUID4
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    command: Annotated[str, StringConstraints(min_length=1, max_length=8192)]
    memory_gib: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)] | None = None

    @field_validator("name", "command")
    @classmethod
    def require_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("请输入内容")
        return value


class Receipt(BaseModel):
    task_id: UUID
    enqueue_seq: int
    queued_at: datetime
    memory_gib: Decimal | None
    status: Literal["queued"] = "queued"


class TaskView(BaseModel):
    task_id: UUID
    name: str
    enqueue_seq: str
    queued_at: datetime
    status: str
    queue_position: int | None
    waiting_reason: WaitingReason | Literal[
        "requeue_required", "requeue_pending", "cancellation_recovery"
    ] | None
    additional_waiting_reasons: list[Literal[
        "gpu_monitoring_failed", "gpu_observation_expired", "gpu_visibility_unknown",
        "cancellation_recovery",
    ]] = Field(default_factory=list, exclude_if=lambda reasons: not reasons)
    failure_reason: Literal["oom"] | None = Field(default=None, exclude_if=lambda v: v is None)
    execution_fact: StartFact | None = Field(default=None, exclude_if=lambda v: v is None)
    reconciliation_pending: bool | None = Field(default=None, exclude_if=lambda v: v is None)
    allocation_unresolved: bool = Field(default=False, exclude_if=lambda v: not v)
    can_cancel: bool
    cancellation: CancellationFact | None = Field(default=None, exclude_if=lambda v: v is None)


class TaskListSnapshot(BaseModel):
    snapshot_version: str
    tasks: list[TaskView]


class TaskDetailSnapshot(BaseModel):
    snapshot_version: str
    task: TaskView
    output_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)


class TaskOutput(BaseModel):
    text: str


class SubmissionConflict(Exception):
    """该账号和提交键已用于不同内容。"""


class CommitUncertain(Exception):
    """需要关闭原连接并从已提交快照核对写入。"""


class _RequeueRolledBack(sqlite3.OperationalError):
    """重试确定未提交，退出写事务后仅清理对应尝试。"""

    def __init__(self, claim_id: str, binding: tuple[str, str, int],
                 failure: sqlite3.Error | None = None) -> None:
        super().__init__("已核实回队事务未提交")
        self.claim_id = claim_id
        self.binding = binding
        self.failure = failure


class SubmissionStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._execution_lock = Lock()
        # 仅串行化回队提交与页面首读。取消裁决持有执行锁时页面仍可读。
        self._requeue_snapshot_lock = Lock()
        self._unverified_retention: set[str] = set()
        self._pending_requeues: dict[str, tuple[str, str, int]] = {}
        self.cancellation_storage_failed = False

    @contextmanager
    def execution_writer(self) -> Iterator[sqlite3.Connection]:
        with closing(self._connect()) as db, self._execution_transaction(db):
            yield db

    @contextmanager
    def _execution_transaction(self, db: sqlite3.Connection) -> Iterator[None]:
        """SQLite 写权在先，实例锁在后。持锁区间内不重新申请数据库写权。"""
        db.execute("BEGIN IMMEDIATE")
        with self._execution_lock:
            try:
                yield
            finally:
                # Check committed retention even when the COMMIT reply was lost.
                if self._unverified_retention:
                    self._verify_retention()

    def _verify_retention(self) -> None:
        for claim_id in tuple(self._unverified_retention):
            try:
                with closing(self._connect_readonly()) as observer:
                    observer.execute("BEGIN")
                    if observer.execute(
                        "SELECT 1 FROM gpu_leases WHERE claim_id=? AND "
                        "(reconciliation_pending=1 OR released_version IS NOT NULL)", (claim_id,)
                    ).fetchone():
                        self._unverified_retention.remove(claim_id)
            except (sqlite3.Error, OSError):
                continue  # A lost read connection leaves just this claim unverified.

    def retain_claim(self, db: sqlite3.Connection, claim_id: str) -> None:
        self._unverified_retention.add(claim_id)
        if not db.in_transaction:
            raise sqlite3.DatabaseError("待核对事务已失去数据库写权")
        updated = db.execute(
            "UPDATE gpu_leases SET reconciliation_pending=1 WHERE claim_id=? "
            "AND released_version IS NULL AND reconciliation_pending=0", (claim_id,)
        ).rowcount
        if not db.execute(
            "SELECT 1 FROM gpu_leases WHERE claim_id=? AND reconciliation_pending=1 "
            "AND released_version IS NULL", (claim_id,)
        ).fetchone():
            raise sqlite3.IntegrityError("无法记入原领取待核对")
        if updated and db.execute(
            "UPDATE queue_state SET snapshot_version=snapshot_version+1 WHERE id=1"
        ).rowcount != 1:
            raise sqlite3.IntegrityError("无法提交待核对版本")

    def retention_unverified(self, claim_id: str | None) -> bool:
        with self._execution_lock:
            return claim_id in self._unverified_retention

    def repair_retention(self) -> None:
        with self._execution_lock:
            outstanding = tuple(self._unverified_retention)
        for claim_id in outstanding:
            try:
                with self.execution_writer() as db:
                    # Another writer may have closed or verified this claim before BEGIN.
                    if claim_id not in self._unverified_retention:
                        continue
                    if db.execute("SELECT 1 FROM gpu_leases WHERE claim_id=? AND released_version "
                                  "IS NULL", (claim_id,)).fetchone():
                        self.retain_claim(db, claim_id)
                    db.execute("COMMIT")
            except (sqlite3.Error, OSError):
                continue  # Each claim gets its own transaction and committed verification.
        with self._execution_lock:
            if self._unverified_retention:
                raise sqlite3.DatabaseError("无法证实原领取保留或封闭")

    def set_start_evidence_visible(self, claim_id: str, visible: bool) -> None:
        """Trusted simulator control. Visibility and page version change together."""
        if type(visible) is not bool:
            raise ValueError("证据可见性必须为布尔值")
        with self.execution_writer() as db:
            changed = db.execute(
                "UPDATE simulated_claim_observations SET evidence_visible=? "
                "WHERE claim_id=? AND evidence_visible<>?", (visible, claim_id, visible)
            ).rowcount
            if changed:
                if db.execute("UPDATE queue_state SET snapshot_version=snapshot_version+1 "
                              "WHERE id=1").rowcount != 1:
                    raise sqlite3.IntegrityError("无法推进证据可见性版本")
            if not visible:
                clock = read_admission(db).clock
                self._reconcile_timeouts(db, clock, clock)
            db.execute("COMMIT")

    def _reconcile_timeouts(self, db: sqlite3.Connection, previous: int, clock: int) -> None:
        due = db.execute(
            "SELECT l.claim_id FROM gpu_leases l LEFT JOIN simulated_claim_observations o "
            "USING (claim_id) WHERE released_version IS NULL AND "
            "(acquired_at IS NULL OR (? - coalesce(last_heartbeat_at, acquired_at) < ? "
            "AND ? - coalesce(last_heartbeat_at, acquired_at) >= ?) "
            "OR ? - acquired_at >= ?)",
            (previous, HEARTBEAT_TIMEOUT, clock, HEARTBEAT_TIMEOUT, clock, LEASE_TIMEOUT),
        ).fetchall()
        unknown = [claim_id for claim_id, in due if start_fact(db, claim_id) == "unknown"]
        self._unverified_retention.update(unknown)
        for claim_id in unknown:
            self.retain_claim(db, claim_id)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=LOCK_WAIT_SECONDS, autocommit=True)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous = FULL")
            db.execute("PRAGMA foreign_keys = ON")
            if db.execute("PRAGMA synchronous").fetchone()[0] != 2:
                raise RuntimeError("SQLite 未启用 synchronous=FULL")
        except BaseException:
            db.close()
            raise
        return db

    def _connect_readonly(self) -> sqlite3.Connection:
        return sqlite3.connect(
            self.path.absolute().as_uri() + "?mode=ro",
            uri=True,
            timeout=LOCK_WAIT_SECONDS,
            autocommit=True,
        )

    def initialize(self) -> SimulatedObservations:
        prepare_storage(self.path)
        with closing(self._connect()) as db:
            if db.execute("PRAGMA journal_mode = WAL").fetchone()[0] != "wal":
                raise RuntimeError("SQLite 未启用 WAL")
            # 读事务会实际打开 WAL 与 SHM；持有连接时核验，再写业务数据。
            db.execute("SELECT count(*) FROM sqlite_schema").fetchone()
            verify_storage(self.path)
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS queue_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    enqueue_seq INTEGER NOT NULL,
                    snapshot_version INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO queue_state VALUES (1, 0, 0);
                CREATE TABLE IF NOT EXISTS requeue_pause (
                    id INTEGER PRIMARY KEY CHECK (id = 1)
                );
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY NOT NULL,
                    owner_id TEXT NOT NULL,
                    group_id TEXT NOT NULL,
                    submission_key TEXT NOT NULL,
                    name TEXT NOT NULL,
                    command TEXT NOT NULL,
                    memory_gib TEXT,
                    status TEXT NOT NULL,
                    enqueue_seq INTEGER NOT NULL UNIQUE,
                    queued_at TEXT NOT NULL,
                    UNIQUE (owner_id, submission_key)
                );
                CREATE INDEX IF NOT EXISTS queued_by_sequence ON tasks (enqueue_seq)
                    WHERE status = 'queued';
                CREATE TABLE IF NOT EXISTS task_outputs (
                    output_id TEXT PRIMARY KEY NOT NULL,
                    task_id TEXT NOT NULL UNIQUE REFERENCES tasks (task_id),
                    text TEXT NOT NULL
                );
                CREATE TRIGGER IF NOT EXISTS task_output_inserted
                AFTER INSERT ON task_outputs BEGIN
                    UPDATE queue_state SET snapshot_version = snapshot_version + 1 WHERE id = 1;
                END;
                CREATE TRIGGER IF NOT EXISTS task_output_updated
                AFTER UPDATE ON task_outputs BEGIN
                    UPDATE queue_state SET snapshot_version = snapshot_version + 1 WHERE id = 1;
                END;
                CREATE TRIGGER IF NOT EXISTS task_output_deleted
                AFTER DELETE ON task_outputs BEGIN
                    UPDATE queue_state SET snapshot_version = snapshot_version + 1 WHERE id = 1;
                END;
                """)
            initialize_leases(db)
            initialize_starts(db)
            initialize_results(db)
            initialize_cancellations(db)
            initialize_start_facts(db)
            publisher = SimulatedObservations(
                self._connect, self._connect_readonly, *initialize_observations(db),
                execution_writer=self.execution_writer, reconcile_timeouts=self._reconcile_timeouts,
            )
            # Register every old claim before rotation. A failed prior write can leave no trace.
            active = [claim_id for claim_id, in db.execute(
                "SELECT claim_id FROM gpu_leases WHERE released_version IS NULL"
            )]
            self._unverified_retention.update(active)
            # 页面标记只反映本实例的门禁，随启动代际轮换恢复。
            self._set_requeue_pause(db, bool(self._pending_requeues))
            publisher.commit_rotation(db)
        # A storage outage on one claim must not roll back rotation or unrelated recovery.
        try:
            self.repair_retention()
        except sqlite3.DatabaseError:
            pass  # Keep execution closed for the unverified claims while serving recovery.
        return publisher

    def claim_head(self) -> ClaimResult:
        """仅供应用进程内受信任的模拟调用。"""
        try:
            return self._claim_head()
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                raise
            return self._claim_head()

    def _claim_head(self) -> ClaimResult:
        result: ClaimResult
        with self.execution_writer() as db:
            if (self.cancellation_storage_failed or self._unverified_retention
                    or self._pending_requeues):
                return ClaimBlocked("gpu_visibility_unknown")
            try:
                admission = read_admission_for_dispatch(db)
                options = dispatch_options(db, admission)
                if options.head_task_id is None:
                    result = ClaimBlocked("queue_empty")
                elif options.gpu_uuid is None:
                    result = ClaimBlocked(options.waiting_reason)
                else:
                    result = record_claim(
                        db, options.head_task_id, options.gpu_uuid, admission.admission_generation
                    )
            except BaseException:
                rollback_open_transaction(db)
                raise

            try:
                db.execute("COMMIT")
            except sqlite3.Error as error:
                if rollback_open_transaction(db):
                    raise
                commit_error = error
            else:
                return result

        claim_id = result.claim_id if isinstance(result, ClaimedLease) else None
        if claim_id is not None:
            try:
                with closing(self._connect_readonly()) as db:
                    committed = read_claim(db, claim_id)
            except (sqlite3.Error, OSError) as error:
                raise ClaimCommitUnknown(claim_id) from error
            if committed is not None and committed == result:
                return committed
        raise ClaimCommitUnknown(claim_id) from commit_error

    @staticmethod
    def _set_requeue_pause(
        db: sqlite3.Connection, paused: bool, *, versioned: bool = False
    ) -> None:
        """只发布汇总门禁。重试已回队时复用其同事务的版本。"""
        current = db.execute("SELECT EXISTS(SELECT 1 FROM requeue_pause)").fetchone()[0]
        if current == paused:
            return
        statement = ("INSERT INTO requeue_pause VALUES (1)" if paused
                     else "DELETE FROM requeue_pause")
        if db.execute(statement).rowcount != 1:
            raise sqlite3.IntegrityError("无法变更回队核对标记")
        if not versioned and db.execute(
            "UPDATE queue_state SET snapshot_version=snapshot_version+1 WHERE id=1"
        ).rowcount != 1:
            raise sqlite3.IntegrityError("无法推进回队核对版本")

    def _publish_requeue_pause(self, rollback: _RequeueRolledBack | None) -> None:
        # 退出原写事务和实例锁后再申请写权。竞争者可能已经核实了该次提交。
        for attempt in range(2):
            try:
                with self.execution_writer() as db, self._requeue_snapshot_lock:
                    pending = self._pending_requeues
                    # 同一领取可再次尝试相同版本，只解除刚刚核实的那次尝试。
                    clear = (rollback is not None
                             and pending.get(rollback.claim_id) is rollback.binding)
                    self._set_requeue_pause(db, len(pending) > (1 if clear else 0))
                    db.execute("COMMIT")
                    if clear:
                        del pending[rollback.claim_id]
                return
            except sqlite3.OperationalError as error:
                if attempt or getattr(error, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                    raise

    def recover_claim(self, *, task_id: str, claim_id: str, gpu_uuid: str) -> int | None:
        """结果未知时由受信调用方携原绑定重试。返回回队回执版本，非最新页面版本。"""
        for attempt in range(2):
            try:
                return self._recover_claim(task_id, claim_id, gpu_uuid)
            except (RequeueCommitUnknown, _RequeueRolledBack) as outcome:
                try:
                    self._publish_requeue_pause(
                        outcome if isinstance(outcome, _RequeueRolledBack) else None
                    )
                except (sqlite3.Error, OSError) as error:
                    raise RequeueCommitUnknown("无法发布回队核对状态") from error
                if not isinstance(outcome, _RequeueRolledBack) or outcome.failure is None:
                    raise
                failure = outcome.failure
            except sqlite3.OperationalError as error:
                failure = error
            if attempt or getattr(failure, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                raise failure

    def _recover_claim(self, task_id: str, claim_id: str, gpu_uuid: str) -> int | None:
        with self.execution_writer() as db, self._requeue_snapshot_lock:
            pending = self._pending_requeues.get(claim_id)
            if pending and pending[:2] != (task_id, gpu_uuid):
                return None
            committed = pending and self._verify_requeue(task_id, claim_id, gpu_uuid, pending[2])
            version = None
            try:
                if (not committed and not self.cancellation_storage_failed
                        and claim_id not in self._unverified_retention):
                    generation = read_admission(db).admission_generation
                    version = requeue_claim(db, task_id, claim_id, gpu_uuid, generation)
                if pending and len(self._pending_requeues) == 1:
                    self._set_requeue_pause(db, False, versioned=version is not None)
            except sqlite3.Error as error:
                # 原尝试已证实未提交，重试尚未 COMMIT。退出写连接回滚后再清理。
                if pending and not committed:
                    raise _RequeueRolledBack(claim_id, pending, error) from error
                raise
            if version is None:
                if pending:
                    try:
                        db.execute("COMMIT")
                    except sqlite3.Error as error:
                        raise RequeueCommitUnknown("无法核实回队核对标记已解除") from error
                    del self._pending_requeues[claim_id]
                    return pending[2] if committed else None
                return None
            try:
                db.execute("COMMIT")
            except sqlite3.Error as error:
                if rollback_open_transaction(db):
                    if pending:
                        raise _RequeueRolledBack(claim_id, pending, error) from error
                    raise
                db.close()
                # Keep the exact attempt under the execution lock until its receipt can be read.
                binding = (task_id, gpu_uuid, version)
                self._pending_requeues[claim_id] = binding
                if not self._verify_requeue(task_id, claim_id, gpu_uuid, version):
                    if pending:
                        raise _RequeueRolledBack(claim_id, binding) from error
                    del self._pending_requeues[claim_id]
                    raise sqlite3.OperationalError("已核实回队事务未提交") from error
            self._pending_requeues.pop(claim_id, None)
            return version

    def _verify_requeue(self, task_id: str, claim_id: str, gpu_uuid: str, version: int) -> bool:
        """只核对历史提交。当前回队资格由写事务另行裁决。"""
        try:
            with closing(self._connect_readonly()) as observer:
                outcome = observer.execute("""
                    SELECT l.released_version, r.released_version, t.status,
                        EXISTS (SELECT 1 FROM cancellation_requests c
                                WHERE c.task_id=t.task_id AND c.owner_id=t.owner_id
                                  AND c.state='cancelled' AND t.status='cancelled'
                                  AND c.resolved_version=l.released_version)
                    FROM gpu_leases l JOIN tasks t USING (task_id)
                    LEFT JOIN verified_requeues r USING (claim_id)
                    WHERE l.task_id=? AND l.claim_id=? AND l.gpu_uuid=?
                """, (task_id, claim_id, gpu_uuid)).fetchone()
        except (sqlite3.Error, OSError) as error:
            raise RequeueCommitUnknown("无法读取原领取回队结果") from error
        if outcome is None:
            raise RequeueCommitUnknown("无法找到原领取")
        released, receipt, status, cancelled = outcome
        committed = released == receipt == version
        if not committed and not (
            receipt is None and ((released is None and status == "admitted") or cancelled)
        ):
            raise RequeueCommitUnknown("无法证实原领取回队结果")
        return committed

    def confirm_start(
        self, executor: Account, *, task_id: str, claim_id: str, gpu_uuid: str
    ) -> StartResult:
        """仅供应用进程内受信任的本地模拟执行方调用。"""
        try:
            return self._confirm_start(executor, task_id, claim_id, gpu_uuid)
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                raise
            return self._confirm_start(executor, task_id, claim_id, gpu_uuid)

    def _confirm_start(
        self, executor: Account, task_id: str, claim_id: str, gpu_uuid: str
    ) -> StartResult:
        with ExitStack() as stack:
            db = stack.enter_context(closing(self._connect()))
            db.execute("BEGIN")
            try:
                observation = read_admission(db)
            except sqlite3.Error:
                # Final evidence checks can still recover an already committed receipt.
                observation = None
                db.close()
                db = stack.enter_context(closing(self._connect()))
            else:
                db.execute("ROLLBACK")
            initial_generation = None
            if (
                observation is not None and observation.deadline is not None
                and observation.clock < observation.deadline
                and gpu_uuid in observation.candidate_uuids
            ):
                initial_generation = observation.admission_generation
            stack.enter_context(self._execution_transaction(db))
            if self.cancellation_storage_failed or self._unverified_retention:
                return StartBlocked("execution_unverified")
            replay_only = bool(self._pending_requeues)
            try:
                result = decide_start(
                    db, executor, task_id, claim_id, gpu_uuid, self.retain_claim,
                    initial_generation, replay_only=replay_only,
                )
            except BaseException as error:
                rollback_open_transaction(db)
                if replay_only and isinstance(error, sqlite3.Error):
                    return StartBlocked("execution_unverified")
                raise

            if replay_only:
                return result if isinstance(result, StartConfirmed) else StartBlocked(
                    "execution_unverified")
            try:
                db.execute("COMMIT")
            except sqlite3.Error as error:
                if rollback_open_transaction(db):
                    raise
                if isinstance(result, StartConfirmed):
                    # Still under the instance lock, so no contender can start on a missing commit
                    # before we either verify the exact receipt or arm the failed-retention guard.
                    try:
                        with closing(self._connect_readonly()) as observer:
                            observer.execute("BEGIN")
                            fact = start_fact(observer, claim_id)
                            if fact == "started" and read_start(observer, task_id) == result:
                                return result
                    except (sqlite3.Error, OSError):
                        fact = "unknown"
                    if fact != "not_started":
                        self._unverified_retention.add(claim_id)
                raise StartCommitUnknown("无法证实模拟启动已提交") from error
            return result

    def report_heartbeat(
        self, executor: Account, *, task_id: str, claim_id: str, gpu_uuid: str
    ) -> bool:
        """由受信模拟执行方刷新已证实运行的当前领取，时间取自同一写事务。"""
        with ExitStack() as stack:
            try:
                db = stack.enter_context(self.execution_writer())
            except sqlite3.OperationalError as error:
                if getattr(error, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                    raise
                db = stack.enter_context(self.execution_writer())
            if claim_id in self._unverified_retention:
                return False
            current = db.execute("""
                SELECT last_heartbeat_at FROM gpu_leases AS lease JOIN tasks AS task USING (task_id)
                JOIN simulated_claim_observations USING (claim_id)
                WHERE task_id=? AND claim_id=? AND gpu_uuid=? AND owner_id=?
                  AND status='running' AND released_version IS NULL AND reconciliation_pending=0
                  AND NOT EXISTS (SELECT 1 FROM verified_requeues WHERE claim_id=lease.claim_id)
                  AND NOT EXISTS (SELECT 1 FROM simulated_results WHERE task_id=task.task_id)
                """, (task_id, claim_id, gpu_uuid, executor.owner_id)).fetchone()
            if current is None or start_fact(db, claim_id) != "started":
                return False
            clock = read_admission(db).clock
            if current[0] == clock:
                return True  # This claim already has a durable heartbeat at this tick.
            if db.execute("UPDATE simulated_claim_observations SET last_heartbeat_at=? "
                          "WHERE claim_id=?", (clock, claim_id)).rowcount != 1:
                raise sqlite3.IntegrityError("无法记录当前领取心跳")
            try:
                db.execute("COMMIT")
            except sqlite3.Error as error:
                if rollback_open_transaction(db):
                    raise
                db.close()
                try:
                    with closing(self._connect_readonly()) as observer:
                        recorded = observer.execute(
                            "SELECT last_heartbeat_at FROM simulated_claim_observations "
                            "WHERE claim_id=?", (claim_id,),
                        ).fetchone()
                except (sqlite3.Error, OSError) as read_error:
                    raise CommitUncertain("无法核实模拟心跳") from read_error
                if recorded is not None and recorded[0] == current[0]:
                    raise sqlite3.OperationalError("已核实心跳事务未提交") from error
                if recorded is None or recorded[0] != clock:
                    raise CommitUncertain("无法证实模拟心跳已提交") from error
            return True

    def report_end(self, executor: Account, report: EndReport) -> EndConfirmed | EndBlocked:
        """由受信任的本地模拟执行方报告结束证据。"""
        try:
            return self._report_end(executor, report)
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", 0) & 0xFF != sqlite3.SQLITE_BUSY:
                raise
            return self._report_end(executor, report)

    def _report_end(self, executor: Account, report: EndReport) -> EndConfirmed | EndBlocked:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                result = decide_end(db, executor, report)
            except BaseException:
                rollback_open_transaction(db)
                raise
            try:
                db.execute("COMMIT")
            except sqlite3.Error as error:
                if rollback_open_transaction(db):
                    raise
                commit_error = error
            else:
                return result

        if isinstance(result, EndConfirmed):
            try:
                with closing(self._connect_readonly()) as db:
                    committed = read_result(db, report.task_id)
            except (sqlite3.Error, OSError) as error:
                raise EndCommitUnknown("无法读取模拟终态") from error
            if committed == result:
                return result
        raise EndCommitUnknown("无法证实模拟终态已提交") from commit_error

    def list_tasks(
        self, account: Account, pending: dict[str, str] | None = None
    ) -> TaskListSnapshot:
        version, tasks, _ = self._task_snapshot(account, None, pending or {})
        return TaskListSnapshot(snapshot_version=version, tasks=tasks)

    def task_detail(
        self, account: Account, task_id: str, request_id: str | None = None
    ) -> tuple[str, TaskDetailSnapshot | None]:
        pending = {task_id: request_id} if request_id else {}
        version, tasks, output_id = self._task_snapshot(account, task_id, pending)
        if not tasks:
            return version, None
        return version, TaskDetailSnapshot(
            snapshot_version=version, task=tasks[0], output_id=output_id
        )

    @staticmethod
    def owns_task(db: sqlite3.Connection, account: Account, task_id: str) -> bool:
        """在调用者持有的事务内检查可信所有者。"""
        return (
            db.execute(
                "SELECT 1 FROM tasks WHERE task_id = ? AND owner_id = ?",
                (task_id, account.owner_id),
            ).fetchone()
            is not None
        )

    def read_task_output(self, account: Account, task_id: str, output_id: str) -> TaskOutput | None:
        with closing(self._connect()) as db:
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")
            if not self.owns_task(db, account, task_id):
                return None
            row = db.execute(
                "SELECT text FROM task_outputs WHERE task_id = ? AND output_id = ?",
                (task_id, output_id),
            ).fetchone()
        return TaskOutput(text=row["text"]) if row is not None else None

    def _task_snapshot(
        self, account: Account, task_id: str | None, pending: dict[str, str]
    ) -> tuple[str, list[TaskView], str | None]:
        output_id = None
        with closing(self._connect()) as db:
            db.execute("PRAGMA query_only = ON")
            db.execute("BEGIN")
            # 首次读取固定 WAL 快照，后续读取沿用同一已提交版本。
            with self._requeue_snapshot_lock:
                version, paused = db.execute(
                    "SELECT snapshot_version, EXISTS(SELECT 1 FROM requeue_pause) "
                    "FROM queue_state WHERE id = 1"
                ).fetchone()
                if bool(self._pending_requeues) != paused:
                    raise sqlite3.DatabaseError("回队核对状态尚未同步")
            admission = read_admission(db)
            reason = dispatch_options(db, admission).waiting_reason
            if task_id is None:
                rows = db.execute(
                    f"""WITH ranked AS (
                           SELECT task_id,
                                  row_number() OVER (ORDER BY enqueue_seq) AS queue_position
                           FROM tasks WHERE status = 'queued'
                       )
                       SELECT t.task_id, t.name, t.enqueue_seq, t.queued_at, t.status,
                              ranked.queue_position, r.outcome, f.start_fact,
                              f.reconciliation_pending,
                              EXISTS (SELECT 1 FROM cancellation_recovery_blocks b
                                      WHERE b.task_id=t.task_id AND b.owner_id=t.owner_id)
                                  AS cancel_blocked,
                              ({CANCEL_ELIGIBLE_SQL}) AS can_cancel
                       FROM tasks AS t LEFT JOIN ranked ON ranked.task_id = t.task_id
                       LEFT JOIN simulated_results r ON r.task_id = t.task_id
                       LEFT JOIN lease_start_facts f ON f.task_id=t.task_id
                           AND f.released_version IS NULL
                       WHERE t.owner_id = ? ORDER BY t.enqueue_seq""",
                    (account.owner_id,),
                ).fetchall()
            elif self.owns_task(db, account, task_id):
                rows = db.execute(
                    f"""SELECT t.task_id, t.name, t.enqueue_seq, t.queued_at, t.status,
                              output.output_id, r.outcome, f.start_fact, f.reconciliation_pending,
                              EXISTS (SELECT 1 FROM cancellation_recovery_blocks b
                                      WHERE b.task_id=t.task_id AND b.owner_id=t.owner_id)
                                  AS cancel_blocked,
                              ({CANCEL_ELIGIBLE_SQL}) AS can_cancel,
                              CASE WHEN t.status = 'queued' THEN (
                                  SELECT count(*) + 1 FROM tasks AS earlier
                                  WHERE earlier.status = 'queued'
                                    AND earlier.enqueue_seq < t.enqueue_seq
                              ) END AS queue_position
                       FROM tasks AS t LEFT JOIN task_outputs AS output USING (task_id)
                       LEFT JOIN simulated_results r USING (task_id)
                       LEFT JOIN lease_start_facts f ON f.task_id=t.task_id
                           AND f.released_version IS NULL
                       WHERE t.task_id = ?""",
                    (task_id,),
                ).fetchall()
                output_id = rows[0]["output_id"]
            else:
                rows = []
            facts = {}
            if pending and rows:
                for key, request_id, state, cancel_reason in db.execute("""
                    SELECT p.key, p.value, coalesce(r.state, 'unknown'), r.reason
                    FROM json_each(?) p LEFT JOIN cancellation_requests r
                      ON r.owner_id=? AND r.task_id=p.key AND r.request_id=p.value
                """, (json.dumps(pending), account.owner_id)):
                    facts[key] = CancellationFact(
                        request_id=request_id, state=state, reason=cancel_reason
                    )
            monitoring = admitted_waiting_reason(admission)
            if (not paused and self.cancellation_storage_failed and reason == "waiting_dispatch"
                    and any(row["status"] == "queued" for row in rows)):
                # 全局存储故障没有可发布的取消隔离记录，不能报告正常等待。
                raise sqlite3.DatabaseError("无法核实取消恢复状态")
            tasks = []
            for row in rows:
                reasons = []
                if row["status"] in ("queued", "admitted"):
                    if paused:
                        reasons.append("requeue_pending")
                    if row["status"] == "admitted" and row["cancel_blocked"]:
                        reasons.append("cancellation_recovery")
                    if monitoring:
                        reasons.append(monitoring)
                    if not reasons and row["status"] == "queued":
                        reasons.append(reason)
                tasks.append(TaskView(
                    task_id=row["task_id"],
                    name=row["name"],
                    enqueue_seq=str(row["enqueue_seq"]),
                    queued_at=row["queued_at"],
                    status=row["status"],
                    failure_reason="oom" if row["outcome"] == "oom" else None,
                    queue_position=row["queue_position"],
                    waiting_reason=reasons[0] if reasons else None,
                    additional_waiting_reasons=reasons[1:],
                    allocation_unresolved=(
                        row["status"] in ("running", "admitted") and row["start_fact"] is None
                    ),
                    execution_fact=row["start_fact"],
                    reconciliation_pending=row["reconciliation_pending"],
                    can_cancel=row["can_cancel"],
                    cancellation=facts.get(row["task_id"]),
                ))
        return str(version), tasks, output_id

    @staticmethod
    def _find(db: sqlite3.Connection, owner_id: str, key: UUID) -> sqlite3.Row | None:
        return db.execute(
            """SELECT task_id, enqueue_seq, queued_at, memory_gib, name, command
               FROM tasks WHERE owner_id = ? AND submission_key = ?""",
            (owner_id, str(key)),
        ).fetchone()

    @staticmethod
    def _receipt(row: sqlite3.Row) -> Receipt:
        return Receipt.model_validate(dict(row))

    def lookup(self, account: Account, key: UUID) -> Receipt | None:
        with closing(self._connect()) as db:
            db.execute("PRAGMA query_only = ON")
            row = self._find(db, account.owner_id, key)
        return self._receipt(row) if row is not None else None

    def _replay(self, row: sqlite3.Row, submission: Submission) -> Receipt:
        receipt = self._receipt(row)
        if (row["name"], row["command"], receipt.memory_gib) != (
            submission.name,
            submission.command,
            submission.memory_gib,
        ):
            raise SubmissionConflict
        return receipt

    def submit(self, account: Account, submission: Submission) -> Receipt:
        try:
            try:
                return self._write(account, submission)
            except sqlite3.OperationalError as error:
                if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY:
                    raise
                # 原连接已关闭，从新的写事务重查提交键。
                return self._write(account, submission)
        except CommitUncertain:
            with closing(self._connect()) as db:
                db.execute("PRAGMA query_only = ON")
                row = self._find(db, account.owner_id, submission.submission_key)
            if row is None:
                raise
            return self._replay(row, submission)

    def _write(self, account: Account, submission: Submission) -> Receipt:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._find(db, account.owner_id, submission.submission_key)
            if row is not None:
                db.execute("ROLLBACK")
                return self._replay(row, submission)

            enqueue_seq = db.execute("""
                UPDATE queue_state
                SET enqueue_seq = enqueue_seq + 1, snapshot_version = snapshot_version + 1
                WHERE id = 1 RETURNING enqueue_seq
                """).fetchone()[0]
            receipt = Receipt(
                task_id=uuid4(),
                enqueue_seq=enqueue_seq,
                queued_at=datetime.now(UTC),
                memory_gib=submission.memory_gib,
            )
            db.execute(
                """INSERT INTO tasks (
                    task_id, owner_id, group_id, submission_key, name, command, memory_gib,
                    status, enqueue_seq, queued_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(receipt.task_id),
                    account.owner_id,
                    account.group_id,
                    str(submission.submission_key),
                    submission.name,
                    submission.command,
                    str(receipt.memory_gib) if receipt.memory_gib is not None else None,
                    receipt.status,
                    receipt.enqueue_seq,
                    receipt.queued_at.isoformat(),
                ),
            )
            try:
                db.execute("COMMIT")
            except sqlite3.Error as error:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                    raise
                raise CommitUncertain from error
        return receipt
