import multiprocessing
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import replace
from threading import Event, local
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_submissions import (
    ACCOUNT_PASSWORDS,
    BASE_URL,
    GPU_1,
    GPU_2,
    api_submit,
    committed_admission,
    login,
    payload,
    publish,
)

import labqueue.cancellations as cancellations
from labqueue.app import create_app
from labqueue.auth import Account
from labqueue.leases import ClaimBlocked, ClaimCommitUnknown, ClaimedLease, RequeueCommitUnknown
from labqueue.observations import read_admission
from labqueue.results import EndBlocked, EndCommitUnknown, EndConfirmed, EndReport
from labqueue.start_facts import HEARTBEAT_TIMEOUT, LEASE_TIMEOUT
from labqueue.starts import StartBlocked, StartCommitUnknown, StartConfirmed
from labqueue.submissions import CommitUncertain, SubmissionStore


@pytest.fixture
def database(tmp_path, monkeypatch):
    for account, password in ACCOUNT_PASSWORDS.items():
        monkeypatch.setenv(f"LABQUEUE_{account.upper().replace('-', '_')}_PASSWORD", password)
    return tmp_path / "private" / "dispatch.sqlite3"


@pytest.fixture
def client(database):
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        yield client


def history(database):
    with closing(sqlite3.connect(database)) as db:
        return db.execute("SELECT * FROM gpu_leases ORDER BY acquired_version").fetchall()


def owner_task(client, headers, task_id):
    listing = client.get("/api/tasks", headers=headers).json()
    task, = listing["tasks"]
    detail = client.get(f"/api/tasks/{task_id}", headers=headers).json()
    assert detail == {"snapshot_version": listing["snapshot_version"], "task": task}
    return int(listing["snapshot_version"]), task


@pytest.fixture
def admitted_start(client):
    headers = login(client)
    task = api_submit(client, headers)
    observation = publish(client, {GPU_1: "idle", GPU_2: "idle"})
    lease = client.app.state.claim_head()
    assert isinstance(lease, ClaimedLease)
    assert (lease.task_id, lease.gpu_uuid) == (task["task_id"], GPU_1)
    request = dict(task_id=lease.task_id, claim_id=lease.claim_id, gpu_uuid=lease.gpu_uuid)
    return headers, observation, request


def start_state(database):
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("BEGIN")
        leases = db.execute("SELECT * FROM gpu_leases ORDER BY acquired_version").fetchall()
        events = db.execute("SELECT * FROM simulated_start_events ORDER BY task_id").fetchall()
        tasks = db.execute("SELECT task_id, status FROM tasks ORDER BY enqueue_seq").fetchall()
        version = db.execute("SELECT snapshot_version FROM queue_state").fetchone()[0]
    return leases, events, tasks, version


def recovery_state(database, *, named_leases=False, retention=False, audit_releases=False,
                   audit_starts=False):
    """Independent committed snapshot, including the FIFO keys and release receipts."""
    with closing(sqlite3.connect(database.absolute().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        leases = db.execute("SELECT * FROM gpu_leases ORDER BY acquired_version")
        if named_leases:
            leases.row_factory = sqlite3.Row
        state = {
            "tasks": db.execute("SELECT task_id, status, enqueue_seq FROM tasks "
                                "ORDER BY enqueue_seq").fetchall(),
            "leases": [dict(row) for row in leases] if named_leases else leases.fetchall(),
            "starts": db.execute("SELECT * FROM simulated_start_events").fetchall(),
            "requeues": db.execute("SELECT * FROM verified_requeues").fetchall(),
            "results": db.execute("SELECT * FROM simulated_results ORDER BY task_id").fetchall(),
            "observations": db.execute("SELECT claim_id, acquired_at, evidence_visible, "
                                       "last_heartbeat_at FROM simulated_claim_observations "
                                       "ORDER BY rowid").fetchall(),
            "admission": read_admission(db),
            "enqueue_seq": db.execute("SELECT enqueue_seq FROM queue_state").fetchone()[0],
            "version": db.execute("SELECT snapshot_version FROM queue_state").fetchone()[0],
        }
        if retention:
            state["submission_details"] = db.execute(
                "SELECT task_id, owner_id, group_id, submission_key, name, command, memory_gib, "
                "queued_at FROM tasks ORDER BY enqueue_seq").fetchall()
            state["facts"] = db.execute(
                "SELECT claim_id, task_id, start_fact FROM lease_start_facts ORDER BY claim_id"
            ).fetchall()
            state["cancellations"] = db.execute(
                "SELECT * FROM cancellation_requests ORDER BY rowid").fetchall()
            state["blocks"] = db.execute(
                "SELECT * FROM cancellation_recovery_blocks ORDER BY rowid").fetchall()
        if audit_releases:
            state["release_writes"] = db.execute(
                "SELECT * FROM release_writes ORDER BY rowid").fetchall()
        if audit_starts:
            state["start_inserts"] = db.execute(
                "SELECT * FROM start_inserts ORDER BY rowid").fetchall()
        return state


def replay_state(database):
    return recovery_state(database, named_leases=True)


def retention_state(database, *, audit_releases=False):
    return recovery_state(database, named_leases=True, retention=True,
                          audit_releases=audit_releases)


@contextmanager
def interrupt_retention(store, monkeypatch, claim_id, *, fault="close", locked=None, unlocked=None):
    """Pause this claim's real retention write on either side of losing SQLite write ownership."""
    if fault == "rollback":
        with closing(sqlite3.connect(store.path)) as db:
            # SQLite trigger DDL forbids bind variables. Let SQLite quote the bound ID.
            literal, = db.execute("SELECT quote(?)", (claim_id,)).fetchone()
            db.execute(f"""CREATE TRIGGER interrupt_retention
                           BEFORE UPDATE OF reconciliation_pending ON gpu_leases
                           WHEN OLD.claim_id={literal} AND NEW.reconciliation_pending=1
                           BEGIN SELECT RAISE(ROLLBACK, 'retention rollback'); END""")
    connect = store._connect

    class Connection:
        def __init__(self):
            self.db = connect()
            self.marked = False

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if (parameters == (claim_id,) and
                    "UPDATE gpu_leases SET reconciliation_pending=1" in sql):
                assert self.db.in_transaction
                self.marked = True
                if fault == "rollback":
                    if locked:
                        locked()
                    try:
                        return self.db.execute(sql, parameters)
                    except sqlite3.IntegrityError:
                        assert not self.db.in_transaction
                        if unlocked:
                            unlocked()
                        raise
            if self.marked and sql == "COMMIT" and fault == "close":
                assert self.db.execute("SELECT reconciliation_pending FROM gpu_leases "
                                       "WHERE claim_id=?", (claim_id,)).fetchone()[0] == 1
                if locked:
                    locked()
                self.db.close()
                if unlocked:
                    unlocked()
                raise sqlite3.OperationalError("closed before retention commit")
            return self.db.execute(sql, parameters)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(store, "_connect", Connection)
            yield
    finally:
        if fault == "rollback":
            with closing(sqlite3.connect(store.path)) as db:
                db.execute("DROP TRIGGER interrupt_retention")


def prepare_retention(client):
    sim = client.app.state
    headers = login(client)
    a, b = [api_submit(client, headers)["task_id"] for _ in range(2)]
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    lease = sim.claim_head()
    assert (lease.task_id, lease.gpu_uuid) == (a, GPU_1)
    old = dict(task_id=a, claim_id=lease.claim_id, gpu_uuid=GPU_1)
    sim.set_start_evidence_visible(lease.claim_id, False)
    return headers, old, b


@pytest.mark.parametrize("close_with", ["repair", "cancel"])
def test_failed_retention_recovery_paths(client, database, monkeypatch, close_with):
    sim = client.app.state
    headers, old, b = prepare_retention(client)
    a, claim = old["task_id"], old["claim_id"]
    owner = Account("demo-a", "group-a")
    before = retention_state(database)
    lease, = before["leases"]
    assert before["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    assert before["facts"] == [(claim, a, "unknown")]
    assert before["starts"] == [] and lease["released_version"] is None
    assert lease["start_confirmed"] == lease["startup_revoked"] == 0
    assert lease["reconciliation_pending"] == 0
    assert lease["admission_generation"] == before["admission"].admission_generation
    assert before["admission"].candidate_uuids == (GPU_1, GPU_2)
    assert before["admission"].clock < before["admission"].deadline
    with interrupt_retention(sim.confirm_start.__self__, monkeypatch, claim):
        with pytest.raises(StartCommitUnknown):
            sim.confirm_start(owner, **old)
    assert retention_state(database) == before
    sim.set_start_evidence_visible(claim, True)
    _, acquired, visible, heartbeat = before["observations"][0]
    assert visible == 0
    restored = before | {
        "version": before["version"] + 1, "facts": [(claim, a, "not_started")],
        "observations": [(claim, acquired, 1, heartbeat)],
    }
    assert retention_state(database) == restored
    assert sim.confirm_start(owner, **old) == StartBlocked("execution_unverified")
    assert retention_state(database) == restored
    assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    assert retention_state(database) == restored

    if close_with == "cancel":
        key = str(uuid4())
        receipt = client.post(f"/api/tasks/{a}/cancellations/{key}", headers=headers).json()
        version = int(receipt["snapshot_version"])
        assert receipt["state"] == "cancelled" and version == restored["version"] + 2
        closed = restored | {
            "version": version, "tasks": [(a, "cancelled", 1), (b, "queued", 2)],
            "leases": [lease | {"released_version": version, "startup_revoked": 1}],
            "facts": [(claim, a, "unknown")],
            "cancellations": [(owner.owner_id, a, key, "cancelled", version - 1, version, None)],
        }
        assert retention_state(database) == closed
        assert sim.confirm_start(owner, **old) == StartBlocked("claim_mismatch")
        assert retention_state(database) == closed
        fresh = sim.claim_head()
        assert fresh.task_id == b
        handed_off = retention_state(database)
        assert handed_off["leases"][0] == closed["leases"][0]
        assert handed_off["leases"][1]["claim_id"] == fresh.claim_id
        assert handed_off["tasks"] == [(a, "cancelled", 1), (b, "admitted", 2)]
        assert handed_off["starts"] == [] and handed_off["cancellations"] == closed["cancellations"]
        return

    sim.repair_retention()
    repaired = restored | {
        "leases": [lease | {"reconciliation_pending": 1}], "version": restored["version"] + 1,
    }
    assert retention_state(database) == repaired
    assert sim.confirm_start(owner, **old) == StartBlocked("reconciliation_pending")
    assert retention_state(database) == repaired
    version = repaired["version"] + 1
    assert sim.recover_claim(**old) == version
    closed = repaired | {
        "tasks": [(a, "queued", 1), (b, "queued", 2)], "version": version,
        "leases": [lease | {"released_version": version, "startup_revoked": 1}],
        "requeues": [(claim, version)], "facts": [(claim, a, "unknown")],
    }
    assert retention_state(database) == closed
    assert sim.recover_claim(**old) is None and retention_state(database) == closed
    fresh = sim.claim_head()
    assert fresh.task_id == a and fresh.claim_id != claim
    result = sim.confirm_start(owner, task_id=a, claim_id=fresh.claim_id, gpu_uuid=fresh.gpu_uuid)
    assert isinstance(result, StartConfirmed) and result.claim_id == fresh.claim_id
    final = retention_state(database)
    assert final["leases"][0] == closed["leases"][0] and final["requeues"] == [(claim, version)]
    current = final["leases"][1]
    assert (current["claim_id"], current["start_confirmed"]) == (fresh.claim_id, 1)
    assert final["tasks"] == [(a, "running", 1), (b, "queued", 2)]
    assert [(row[0], row[1]) for row in final["starts"]] == [(a, fresh.claim_id)]


def test_failed_retention_blocks_other_eligible_start(client, database, monkeypatch):
    sim = client.app.state
    store = sim.confirm_start.__self__
    owner = Account("demo-a", "group-a")
    _, a, task_b = prepare_retention(client)
    lease_b = sim.claim_head()
    assert (lease_b.task_id, lease_b.gpu_uuid) == (task_b, GPU_2)
    b = dict(task_id=task_b, claim_id=lease_b.claim_id, gpu_uuid=GPU_2)
    before = retention_state(database)
    assert before["tasks"] == [(a["task_id"], "admitted", 1), (task_b, "admitted", 2)]
    assert (lease_b.claim_id, task_b, "not_started") in before["facts"]
    assert before["starts"] == before["blocks"] == before["cancellations"] == []
    current = before["leases"][1]
    assert current["claim_id"] == lease_b.claim_id and current["released_version"] is None
    assert current["start_confirmed"] == current["reconciliation_pending"] == 0
    assert current["startup_revoked"] == 0
    admission = before["admission"]
    assert current["admission_generation"] == admission.admission_generation
    assert admission.candidate_uuids == (GPU_1, GPU_2) and admission.clock < admission.deadline
    with interrupt_retention(store, monkeypatch, a["claim_id"]), pytest.raises(StartCommitUnknown):
        sim.confirm_start(owner, **a)
    assert store.retention_unverified(a["claim_id"])
    assert not store.retention_unverified(lease_b.claim_id)
    assert retention_state(database) == before
    assert sim.confirm_start(owner, **b) == StartBlocked("execution_unverified")
    assert retention_state(database) == before
    sim.repair_retention()
    assert isinstance(sim.confirm_start(owner, **b), StartConfirmed)
    after = retention_state(database)
    assert after["leases"][0] == before["leases"][0] | {"reconciliation_pending": 1}
    assert after["leases"][1] == current | {"start_confirmed": 1, "execution_evidence": "started"}
    assert after["tasks"] == [(a["task_id"], "admitted", 1), (task_b, "running", 2)]
    assert [(row[0], row[1]) for row in after["starts"]] == [(task_b, lease_b.claim_id)]


def assert_old_claim_rejected(sim, database, owner, old):
    before = replay_state(database)
    assert sim.confirm_start(owner, **old) == StartBlocked("claim_mismatch")
    assert replay_state(database) == before
    assert not sim.report_heartbeat(owner, **old)
    assert replay_state(database) == before
    ended = EndReport(**old, outcome="completed", execution_ended=True, gpu_use_ended=True)
    assert isinstance(sim.report_end(owner, ended), EndBlocked)
    assert replay_state(database) == before
    assert sim.recover_claim(**old) is None
    assert replay_state(database) == before


@pytest.mark.parametrize("fault", ["close", "rollback"])
@pytest.mark.parametrize("first", ["start", "claim"])
def test_retention_failure_writer_order(client, database, monkeypatch, fault, first):
    sim = client.app.state
    _, old, _ = prepare_retention(client)
    owner = Account("demo-a", "group-a")
    store = sim.confirm_start.__self__
    before = retention_state(database)
    # Each real entry must get SQLITE_BUSY while the original transaction is still open.
    # Its built-in retry then uses a fresh connection. Events select the first successful BEGIN.
    actions = ("start", "claim")
    busy = {action: Event() for action in actions}
    retry = {action: Event() for action in actions}
    acquired = {action: Event() for action in actions}
    inspect_done = {action: Event() for action in actions}
    locked, release, unlocked, propagate = (Event() for _ in range(4))
    caller = local()
    trace = []

    def pause_while_locked():
        locked.set()
        assert release.wait(10)

    def pause_after_unlock():
        unlocked.set()
        assert propagate.wait(10)

    connect = store._connect

    class ContenderConnection:
        def __init__(self):
            self.db = connect()

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            action = getattr(caller, "action", None)
            if action is None or sql != "BEGIN IMMEDIATE":
                return self.db.execute(sql, parameters)
            if not busy[action].is_set():
                self.db.execute("PRAGMA busy_timeout=0")
                trace.append((action, "attempt"))
                try:
                    return self.db.execute(sql, parameters)
                except sqlite3.OperationalError as error:
                    assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    trace.append((action, "busy"))
                    busy[action].set()
                    raise
            assert retry[action].wait(10)
            cursor = self.db.execute(sql, parameters)
            assert self.db.in_transaction
            trace.append((action, "acquired"))
            acquired[action].set()
            assert inspect_done[action].wait(10)
            return cursor

    def compete(action):
        caller.action = action
        result = sim.confirm_start(owner, **old) if action == "start" else sim.claim_head()
        trace.append((action, "returned"))
        return result

    second = "claim" if first == "start" else "start"
    expected = {"claim": ClaimBlocked("gpu_visibility_unknown"),
                "start": StartBlocked("execution_unverified")}
    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=3) as pool:
        patch.setattr(store, "_connect", ContenderConnection)
        with interrupt_retention(store, patch, old["claim_id"], fault=fault,
                                 locked=pause_while_locked, unlocked=pause_after_unlock):
            failing = pool.submit(sim.confirm_start, owner, **old)
            try:
                assert locked.wait(10)
                rivals = {action: pool.submit(compete, action) for action in actions}
                assert all(event.wait(10) for event in busy.values())
                assert retention_state(database) == before
                release.set()
                assert unlocked.wait(10)
                retry[first].set()
                assert acquired[first].wait(10)
                assert not failing.done() and not rivals[first].done()
                assert retention_state(database) == before
                inspect_done[first].set()
                propagate.set()
                expected_fault = StartCommitUnknown if fault == "close" else sqlite3.IntegrityError
                with pytest.raises(expected_fault):
                    failing.result(10)
                assert rivals[first].result(10) == expected[first]
                assert retention_state(database) == before
                retry[second].set()
                assert acquired[second].wait(10)
                assert retention_state(database) == before
                inspect_done[second].set()
                assert rivals[second].result(10) == expected[second]
                assert retention_state(database) == before
            finally:
                release.set()
                propagate.set()
                for event in (*retry.values(), *inspect_done.values()):
                    event.set()
    assert [action for action, stage in trace if stage == "acquired"] == [first, second]
    for action in actions:
        assert [stage for who, stage in trace if who == action] == [
            "attempt", "busy", "acquired", "returned"]
    assert retention_state(database) == before


def retention_app_process(database, channel, old=None):
    """One app per spawned interpreter. Each acknowledgement follows the parent's DB read."""
    def checkpoint(stage, data=None):
        channel.send((stage, os.getpid(), data))
        assert channel.poll(20) and channel.recv() == stage

    with TestClient(create_app(database), base_url=BASE_URL) as client:
        sim = client.app.state
        owner = Account("demo-a", "group-a")
        if old is None:
            _, old, _ = prepare_retention(client)
            checkpoint("masked", old)

            def crash_at_failed_commit():
                checkpoint("closed_before_commit")
                os._exit(44)  # The application never gets the error or runs shutdown or repair.

            with interrupt_retention(sim.confirm_start.__self__, pytest.MonkeyPatch(),
                                     old["claim_id"], unlocked=crash_at_failed_commit):
                sim.confirm_start(owner, **old)
            raise AssertionError("old worker missed the failed retention commit")
        checkpoint("rotated_before_sample")
        sim.set_start_evidence_visible(old["claim_id"], True)
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        checkpoint("sample_and_evidence")
        checkpoint("replayed", sim.confirm_start(owner, **old))


@contextmanager
def spawned_retention_app(database, old=None):
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=retention_app_process, args=(database, child, old))
    process.start()
    child.close()

    def receive(expected):
        assert parent.poll(20), (expected, process.exitcode)
        stage, pid, data = parent.recv()
        assert (stage, pid) == (expected, process.pid)
        return data

    try:
        yield process, receive, parent.send
    finally:
        parent.close()
        process.join(10)
        if process.is_alive():
            process.terminate()
            process.join(10)


def test_retention_failure_across_process_exit(database):
    with spawned_retention_app(database) as (old_process, receive, resume):
        old = receive("masked")
        before = retention_state(database)
        resume("masked")
        receive("closed_before_commit")
        assert retention_state(database) == before
        resume("closed_before_commit")
    assert old_process.exitcode == 44
    assert retention_state(database) == before
    claim, a = old["claim_id"], old["task_id"]
    lease, = before["leases"]
    assert before["facts"] == [(claim, a, "unknown")] and before["starts"] == []
    assert lease["reconciliation_pending"] == lease["start_confirmed"] == 0
    assert lease["released_version"] is None
    generation = lease["admission_generation"]
    with spawned_retention_app(database, old) as (new_process, receive, resume):
        receive("rotated_before_sample")
        assert os.getpid() not in (old_process.pid, new_process.pid)
        rotated = retention_state(database)
        admission = rotated["admission"]
        assert generation == before["admission"].admission_generation
        assert admission.admission_generation > generation
        assert admission.deadline is None and admission.candidate_uuids == ()
        assert admission.published_sequence == 0
        assert rotated == before | {
            "admission": admission, "version": before["version"] + 2,
            "leases": [lease | {"reconciliation_pending": 1}],
        }
        resume("rotated_before_sample")
        receive("sample_and_evidence")
        ready = retention_state(database)
        sample = ready["admission"]
        assert sample.candidate_uuids == (GPU_1, GPU_2) and sample.clock < sample.deadline
        assert ready["leases"][0]["admission_generation"] == generation
        assert generation < sample.admission_generation == admission.admission_generation
        assert ready == rotated | {
            "admission": sample, "version": rotated["version"] + 2,
            "facts": [(claim, a, "not_started")],
            "observations": [(claim, lease_clock, 1, heartbeat)
                             for _, lease_clock, _, heartbeat in rotated["observations"]],
        }
        resume("sample_and_evidence")
        assert receive("replayed") == StartBlocked("reconciliation_pending")
        assert retention_state(database) == ready
        resume("replayed")
    assert new_process.exitcode == 0
    assert retention_state(database) == ready
    print(f"observer={os.getpid()} old={old_process.pid} masked,closed_before_commit exit=44; "
          f"new={new_process.pid} rotated_before_sample,sample_and_evidence,replayed exit=0; "
          f"admission={generation}->{sample.admission_generation}")


@pytest.mark.parametrize("target", [GPU_2, GPU_1], ids=["other-gpu", "same-gpu"])
def test_revoked_claim_replays_before_and_after_reclaim(
    client, database, admitted_start, monkeypatch, target
):
    headers, initial_sample, old = admitted_start
    owner = Account("demo-a", "group-a")
    a, b = old["task_id"], api_submit(client, headers)["task_id"]
    sim = client.app.state
    occupied = sim.observations.begin_collection()
    before = replay_state(database)
    original, = before["leases"]
    assert original["released_version"] is None and original["startup_revoked"] == 0
    assert original["start_confirmed"] == original["reconciliation_pending"] == 0
    assert original["execution_evidence"] == "not_started"
    assert before["admission"].candidate_uuids == (GPU_1, GPU_2)
    assert before["admission"].published_sequence == initial_sample.sequence
    assert original["admission_generation"] == before["admission"].admission_generation

    # Pause the real commands immediately before their respective SQLite statements.
    barriers = {name: (Event(), Event()) for name in ("start", "publication", "recovery")}
    actor = local()
    connect = sqlite3.connect

    class PausedConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            role = getattr(actor, "role", None)
            boundary = {"start": "BEGIN IMMEDIATE", "publication": "COMMIT",
                        "recovery": "BEGIN IMMEDIATE"}.get(role)
            if sql == boundary:
                assert self.in_transaction == (role == "publication")
                paused, resume = barriers[role]
                paused.set()
                assert resume.wait(10)
            return super().execute(sql, parameters)

    def run(role, command, *args, **kwargs):
        actor.role = role
        try:
            return command(*args, **kwargs)
        finally:
            actor.role = None

    with monkeypatch.context() as patch, ThreadPoolExecutor(3) as pool:
        patch.setattr(sqlite3, "connect", lambda *args, **kwargs: connect(
            *args, **kwargs, factory=PausedConnection))
        delayed_start = pool.submit(run, "start", sim.confirm_start, owner, **old)
        try:
            assert barriers["start"][0].wait(10)
            publication = pool.submit(run, "publication", sim.observations.publish, occupied,
                                      {GPU_1: "busy", GPU_2: "idle"})
            assert barriers["publication"][0].wait(10)
            assert replay_state(database) == before
            barriers["publication"][1].set()
            assert publication.result(10)
            revoked = replay_state(database)
            retained = original | {"startup_revoked": 1}
            attempt = revoked["admission"].publication_attempt_id
            assert attempt and attempt != before["admission"].publication_attempt_id
            assert revoked == before | {
                "leases": [retained], "version": before["version"] + 1,
                "admission": replace(before["admission"], published_sequence=occupied.sequence,
                                     candidate_uuids=(GPU_2,), publication_attempt_id=attempt),
            }
            recovering = pool.submit(run, "recovery", sim.recover_claim, **old)
            assert barriers["recovery"][0].wait(10)
            restored = publish(client, {GPU_1: "idle", GPU_2: "idle"})
            idle = replay_state(database)
            next_attempt = idle["admission"].publication_attempt_id
            assert next_attempt and next_attempt != attempt
            assert idle == revoked | {
                "admission": replace(revoked["admission"], issued_sequence=restored.sequence,
                                     published_sequence=restored.sequence,
                                     candidate_uuids=(GPU_1, GPU_2),
                                     publication_attempt_id=next_attempt),
            }
            barriers["start"][1].set()
            assert delayed_start.result(10) == StartBlocked("claim_invalidated")
            assert replay_state(database) == idle
            assert sim.confirm_start(owner, **old) == StartBlocked("claim_invalidated")
            assert replay_state(database) == idle
            barriers["recovery"][1].set()
            released_version = recovering.result(10)
        finally:
            for _, resume in barriers.values():
                resume.set()

    assert released_version == idle["version"] + 1
    released = retained | {"released_version": released_version}
    assert replay_state(database) == idle | {
        "leases": [released], "tasks": [(a, "queued", 1), (b, "queued", 2)],
        "requeues": [(old["claim_id"], released_version)], "version": released_version,
    }
    publish(client, {gpu: "idle" if gpu == target else "busy" for gpu in (GPU_1, GPU_2)})
    assert replay_state(database)["admission"].candidate_uuids == (target,)
    lease = sim.claim_head()
    assert isinstance(lease, ClaimedLease)
    assert (lease.task_id, lease.gpu_uuid) == (a, target) and lease.claim_id != old["claim_id"]
    fresh = dict(task_id=a, claim_id=lease.claim_id, gpu_uuid=target)
    reclaimed = replay_state(database)
    assert reclaimed["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    new_lease = original | {"claim_id": lease.claim_id, "gpu_uuid": target,
                            "acquired_version": lease.acquired_version}
    assert reclaimed["leases"] == [released, new_lease]
    assert reclaimed["starts"] == reclaimed["results"] == []
    assert not sim.report_heartbeat(owner, **fresh)
    assert replay_state(database) == reclaimed
    assert_old_claim_rejected(sim, database, owner, old)

    receipt = sim.confirm_start(owner, **fresh)
    assert isinstance(receipt, StartConfirmed)
    running = replay_state(database)
    assert running["tasks"] == [(a, "running", 1), (b, "queued", 2)]
    assert running["starts"] == [(a, lease.claim_id, target, owner.owner_id,
                                  receipt.started_at, running["version"])]
    assert running["leases"] == [released, new_lease | {"start_confirmed": 1,
                                                        "execution_evidence": "started"}]
    assert running["requeues"] == [(old["claim_id"], released_version)]
    assert running["results"] == []
    sim.observations.advance_clock(3)
    before_heartbeat = replay_state(database)
    for identity, request in (
        (Account("demo-b", "group-a"), fresh), (owner, fresh | {"task_id": b}),
        (owner, fresh | {"claim_id": old["claim_id"]}),
        (owner, fresh | {"gpu_uuid": GPU_2 if target == GPU_1 else GPU_1}),
    ):
        assert not sim.report_heartbeat(identity, **request)
        assert replay_state(database) == before_heartbeat
    assert sim.report_heartbeat(owner, **fresh)
    assert replay_state(database) == before_heartbeat | {"observations": [
        (old["claim_id"], 0, 1, None), (lease.claim_id, 0, 1, 3),
    ]}
    sim.observations.advance_clock(4)
    assert_old_claim_rejected(sim, database, owner, old)
    before_replay = replay_state(database)
    assert sim.confirm_start(owner, **fresh) == receipt
    assert replay_state(database) == before_replay


@pytest.mark.parametrize("cutoff", ["heartbeat", "lease"])
def test_heartbeat_reconciles_at_first_deadline(client, database, admitted_start, cutoff):
    _, _, request = admitted_start
    sim = client.app.state
    owner = Account("demo-a", "group-a")
    assert isinstance(sim.confirm_start(owner, **request), StartConfirmed)
    sim.observations.advance_clock(4)
    assert sim.report_heartbeat(owner, **request)
    deadline = 4 + HEARTBEAT_TIMEOUT
    if cutoff == "lease":
        sim.observations.advance_clock(HEARTBEAT_TIMEOUT + 2)
        assert sim.report_heartbeat(owner, **request)
        deadline = LEASE_TIMEOUT
    sim.set_start_evidence_visible(request["claim_id"], False)
    hidden = replay_state(database)
    assert not sim.report_heartbeat(owner, **request)
    assert replay_state(database) == hidden
    checkpoints = [deadline - 1, deadline]
    if cutoff == "heartbeat":
        checkpoints.insert(0, HEARTBEAT_TIMEOUT)
    for clock in checkpoints:
        sim.observations.advance_clock(clock)
        retained, = replay_state(database)["leases"]
        assert retained["released_version"] is None
        assert retained["reconciliation_pending"] == int(clock == deadline)
    sim.set_start_evidence_visible(request["claim_id"], True)
    pending = replay_state(database)
    assert not sim.report_heartbeat(owner, **request)
    assert replay_state(database) == pending


@pytest.mark.parametrize("fault", [
    "committed", "open_rollback", "closed_rollback", "unreadable", "fresh_after_unknown",
])
def test_heartbeat_commit_outcome(client, database, admitted_start, monkeypatch, fault):
    _, _, request = admitted_start
    owner = Account("demo-a", "group-a")
    sim = client.app.state
    store = sim.report_heartbeat.__self__
    assert isinstance(sim.confirm_start(owner, **request), StartConfirmed)
    sim.observations.advance_clock(2)
    assert sim.report_heartbeat(owner, **request)
    sim.observations.advance_clock(4)
    before = replay_state(database)
    committed = fault not in ("open_rollback", "closed_rollback")
    unreadable = fault in ("unreadable", "fresh_after_unknown")
    connect, read = store._connect, store._connect_readonly
    attempts, readbacks = [], []

    class LostHeartbeatReply:
        def __init__(self):
            self.db = connect()

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if sql != "COMMIT":
                return self.db.execute(sql, parameters)
            attempts.append(sql)
            if committed:
                self.db.execute(sql)
            if fault != "open_rollback":
                self.db.close()
            raise sqlite3.OperationalError("lost heartbeat reply")

    def readback():
        readbacks.append(True)
        if unreadable:
            raise sqlite3.OperationalError("read unavailable")
        return read()

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", LostHeartbeatReply)
        patch.setattr(store, "_connect_readonly", readback)
        if fault == "committed":
            assert sim.report_heartbeat(owner, **request)
        elif fault == "open_rollback":
            with pytest.raises(sqlite3.OperationalError, match="lost heartbeat reply"):
                sim.report_heartbeat(owner, **request)
        elif fault == "closed_rollback":
            with pytest.raises(sqlite3.OperationalError, match="已核实心跳事务未提交"):
                sim.report_heartbeat(owner, **request)
        else:
            with pytest.raises(CommitUncertain):
                sim.report_heartbeat(owner, **request)
    assert len(attempts) == 1 and len(readbacks) == int(fault != "open_rollback")
    heartbeat = 4 if committed else 2
    assert replay_state(database) == before | {"observations": [
        (request["claim_id"], 0, 1, heartbeat),
    ]}
    if fault == "fresh_after_unknown":
        sim.observations.advance_clock(5)
        assert sim.report_heartbeat(owner, **request)
        heartbeat = 5
    sim.set_start_evidence_visible(request["claim_id"], False)
    deadline = heartbeat + HEARTBEAT_TIMEOUT
    for clock in (deadline - 1, deadline):
        sim.observations.advance_clock(clock)
        current = replay_state(database)
        assert current["observations"] == [(request["claim_id"], 0, 0, heartbeat)]
        assert current["leases"][0]["reconciliation_pending"] == int(clock == deadline)


@pytest.mark.parametrize("first", ["heartbeat", "clock"])
def test_heartbeat_clock_writer_order(client, database, admitted_start, monkeypatch, first):
    _, _, request = admitted_start
    owner = Account("demo-a", "group-a")
    sim = client.app.state
    assert isinstance(sim.confirm_start(owner, **request), StartConfirmed)
    cutoff = HEARTBEAT_TIMEOUT
    sim.observations.advance_clock(cutoff - 1)
    before = replay_state(database)
    second = "clock" if first == "heartbeat" else "heartbeat"
    at_commit = {role: Event() for role in (first, second)}
    resume = {role: Event() for role in (first, second)}
    contending = Event()
    actor = local()
    connect = sqlite3.connect

    class ContendingWriter(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            role = getattr(actor, "role", None)
            if role == second and sql == "BEGIN IMMEDIATE":
                self.set_trace_callback(lambda statement: contending.set()
                                        if statement == "BEGIN IMMEDIATE" else None)
            if role in at_commit and sql == "COMMIT":
                at_commit[role].set()
                assert resume[role].wait(10)
            return super().execute(sql, parameters)

    def run(role):
        actor.role = role
        if role == "heartbeat":
            assert sim.report_heartbeat(owner, **request)
        else:
            sim.observations.advance_clock(cutoff)

    heartbeat = cutoff - 1 if first == "heartbeat" else cutoff
    recorded = [(request["claim_id"], 0, 1, heartbeat)]
    advanced = replace(before["admission"], clock=cutoff)
    with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
        patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(
            *a, **(kw | {"factory": ContendingWriter, "timeout": 30})))
        leader = pool.submit(run, first)
        try:
            assert at_commit[first].wait(10)
            follower = pool.submit(run, second)
            assert contending.wait(10)
            assert replay_state(database) == before
            resume[first].set()
            leader.result(10)
            assert at_commit[second].wait(10)
            intermediate = {"observations": recorded} if first == "heartbeat" else {
                "admission": advanced}
            assert replay_state(database) == before | intermediate
            resume[second].set()
            follower.result(10)
        finally:
            for event in resume.values():
                event.set()
    assert replay_state(database) == before | {"admission": advanced, "observations": recorded}
    sim.set_start_evidence_visible(request["claim_id"], False)
    deadline = heartbeat + HEARTBEAT_TIMEOUT
    for clock in (deadline - 1, deadline):
        sim.observations.advance_clock(clock)
        current = replay_state(database)
        assert current["observations"] == [(request["claim_id"], 0, 0, heartbeat)]
        assert current["leases"][0]["reconciliation_pending"] == int(clock == deadline)


@pytest.mark.parametrize("damage", ["missing_observation", "contradictory_event"])
def test_heartbeat_requires_matching_running_evidence(
    client, database, admitted_start, monkeypatch, damage
):
    headers, _, request = admitted_start
    other = api_submit(client, headers)["task_id"]
    owner = Account("demo-a", "group-a")
    sim = client.app.state
    assert isinstance(sim.confirm_start(owner, **request), StartConfirmed)
    sim.observations.advance_clock(1)
    with closing(sqlite3.connect(database)) as db, db:
        if damage == "missing_observation":
            db.execute("DELETE FROM simulated_claim_observations WHERE claim_id=?",
                       (request["claim_id"],))
        else:
            db.execute("""INSERT INTO simulated_start_events
                          SELECT ?, claim_id, gpu_uuid, execution_owner_id, started_at,
                                 snapshot_version FROM simulated_start_events""", (other,))
    before = replay_state(database)
    assert before["leases"][0]["reconciliation_pending"] == 0
    store = sim.report_heartbeat.__self__
    connect = store._connect
    statements = []

    def traced_writer():
        db = connect()
        db.set_trace_callback(statements.append)
        return db

    monkeypatch.setattr(store, "_connect", traced_writer)
    assert not sim.report_heartbeat(owner, **request)
    assert not any(sql.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE", "REPLACE"))
                   for sql in statements)
    assert replay_state(database) == before


@pytest.mark.parametrize("evidence", ["old_receipt_only", "current_receipt", "terminal_result"])
def test_heartbeat_after_requeue_checks_current_evidence(
    client, database, admitted_start, evidence
):
    from test_cancellations import history as business_history

    _, _, old = admitted_start
    sim = client.app.state
    owner = Account("demo-a", "group-a")
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    released = sim.recover_claim(**old)
    assert released is not None
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    lease = sim.claim_head()
    assert isinstance(lease, ClaimedLease)
    assert (lease.task_id, lease.gpu_uuid) == (old["task_id"], GPU_1)
    assert lease.claim_id != old["claim_id"]
    current = dict(task_id=lease.task_id, claim_id=lease.claim_id, gpu_uuid=lease.gpu_uuid)
    started = sim.confirm_start(owner, **current)
    assert isinstance(started, StartConfirmed)
    sim.observations.advance_clock(2)
    assert sim.report_heartbeat(owner, **current)

    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
        receipts = db.execute("SELECT claim_id, released_version FROM verified_requeues").fetchall()
        assert receipts == [(old["claim_id"], released)]
        if evidence == "current_receipt":
            db.execute("INSERT INTO verified_requeues (claim_id, released_version) VALUES (?, ?)",
                       (lease.claim_id, started.snapshot_version))
        elif evidence == "terminal_result":
            db.execute("INSERT INTO simulated_results (task_id, outcome) VALUES (?, 'completed')",
                       (lease.task_id,))
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []

    # Even an acknowledgement at the already-recorded tick requires current eligibility.
    same_tick = business_history(database)
    accepted_at_two = sim.report_heartbeat(owner, **current)
    assert business_history(database) == same_tick
    sim.observations.advance_clock(4)
    before = business_history(database)
    accepted_at_four = sim.report_heartbeat(owner, **current)
    after = business_history(database)

    sim.set_start_evidence_visible(lease.claim_id, False)
    pending = []
    for tick in (11, 12, 13, 14):
        sim.observations.advance_clock(tick)
        retained = replay_state(database)["leases"][-1]
        assert retained["claim_id"] == lease.claim_id and retained["released_version"] is None
        pending.append(retained["reconciliation_pending"])

    valid = evidence == "old_receipt_only"
    assert (accepted_at_two, accepted_at_four, pending) == (
        valid, valid, [0, 0, 0, 1] if valid else [0, 1, 1, 1])
    observations = [(old["claim_id"], 0, 1, None), (lease.claim_id, 0, 1, 2)]
    assert before["simulated_claim_observations"] == observations
    if valid:
        assert after == before | {"simulated_claim_observations": [
            observations[0], (lease.claim_id, 0, 1, 4)]}
    else:
        assert after == before


def test_existing_claim_observations_upgrade_preserves_missing_evidence(database):
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        headers = login(client)
        for _ in range(2):
            api_submit(client, headers)
        sim = client.app.state
        sim.observations.advance_clock(6)
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        kept, missing = sim.claim_head(), sim.claim_head()
        request = dict(task_id=kept.task_id, claim_id=kept.claim_id, gpu_uuid=kept.gpu_uuid)
        owner = Account("demo-a", "group-a")
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        assert sim.confirm_start(owner, **request) == StartBlocked("claim_invalidated")
        sim.set_start_evidence_visible(kept.claim_id, False)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("ALTER TABLE simulated_claim_observations DROP COLUMN last_heartbeat_at")
        db.execute("DELETE FROM simulated_claim_observations WHERE claim_id=?", (missing.claim_id,))
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        sim = client.app.state
        before = replay_state(database)
        assert before["observations"] == [(kept.claim_id, 6, 0, None)]
        for lease in (kept, missing):
            assert not sim.report_heartbeat(owner, task_id=lease.task_id, claim_id=lease.claim_id,
                                            gpu_uuid=lease.gpu_uuid)
            assert replay_state(database) == before
        sim.set_start_evidence_visible(kept.claim_id, True)
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        restored = replay_state(database)
        retained, _ = restored["leases"]
        assert retained["claim_id"] == kept.claim_id and retained["released_version"] is None
        assert retained["startup_revoked"] == 1 and retained["start_confirmed"] == 0
        assert restored["admission"].admission_generation > kept.admission_generation
        assert restored["starts"] == []
        assert isinstance(sim.confirm_start(owner, **request), StartBlocked)
        assert replay_state(database) == restored


@pytest.mark.parametrize("branch", ["generation", "retention", "cancel_first"])
def test_recover_competes_before_writer_entry(
    client, database, admitted_start, monkeypatch, branch
):
    headers, _, request = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    owner = Account("demo-a", "group-a")
    a, old = request["task_id"], request["claim_id"]
    b = api_submit(client, headers)["task_id"]
    original = recovery_state(database)
    assert sim.recover_claim(**request) is None  # Valid lease with visible negative evidence.
    assert recovery_state(database) == original
    if branch == "retention":
        store.set_start_evidence_visible(old, False)
        assert sim.confirm_start(owner, **request) == StartBlocked("execution_unverified")
        store.set_start_evidence_visible(old, True)
    else:
        publish(client, None)
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
    before = recovery_state(database)
    assert before["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    assert before["starts"] == before["requeues"] == []
    same_generation = before["admission"].admission_generation == (
        original["admission"].admission_generation)
    assert same_generation == (branch == "retention")
    retained, = before["leases"]
    assert retained[5:] == (None, int(branch != "retention"), 0, "not_started",
                             int(branch == "retention"))
    for mismatch in [{"task_id": b}, {"gpu_uuid": GPU_2}, {"claim_id": str(uuid4())}]:
        assert sim.recover_claim(**(request | mismatch)) is None
    assert recovery_state(database) == before

    waiting, proceed = Event(), Event()
    caller = local()
    claim_trace = []
    connect = store._connect

    class Writer:
        def __init__(self):
            self.db = connect()

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            who = getattr(caller, "name", None)
            if who == "recover" and sql == "BEGIN IMMEDIATE":
                waiting.set()
                assert proceed.wait(10)
            if who == "recover" and sql == "COMMIT":
                assert recovery_state(database) == before
            cursor = self.db.execute(sql, parameters)
            if who == "claim":
                claim_trace.append(sql)
            return cursor

    def delayed_recovery():
        caller.name = "recover"
        return sim.recover_claim(**request)

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as pool:
        patch.setattr(store, "_connect", Writer)
        recovering = pool.submit(delayed_recovery)
        try:
            assert waiting.wait(10)
            caller.name = "claim"
            assert sim.claim_head() == ClaimBlocked("requeue_required")
            assert claim_trace.index("BEGIN IMMEDIATE") < next(
                i for i, sql in enumerate(claim_trace) if "lease_start_facts" in sql
            ) < claim_trace.index("COMMIT")
            caller.name = None
            assert isinstance(sim.confirm_start(owner, **request), StartBlocked)
            assert recovery_state(database) == before
            if branch == "cancel_first":
                receipt = client.post(f"/api/tasks/{a}/cancellations/{uuid4()}", headers=headers)
                assert receipt.json()["state"] == "cancelled"
                cancelled = recovery_state(database)
        finally:
            proceed.set()
        result = recovering.result(10)
    if branch == "cancel_first":
        assert result is None and sim.recover_claim(**request) is None
        assert recovery_state(database) == cancelled
        return
    version = before["version"] + 1
    expected = before | {
        "version": version, "tasks": [(a, "queued", 1), (b, "queued", 2)],
        "leases": [(*retained[:5], version, 1, 0, "not_started", 0)],
        "requeues": [(old, version)],
    }
    assert result == version and recovery_state(database) == expected
    assert sim.recover_claim(**request) is None and recovery_state(database) == expected
    if branch == "retention":
        publish(client, {GPU_1: "idle", GPU_2: "busy"})
    fresh = sim.claim_head()
    assert fresh.task_id == a and fresh.claim_id != old
    assert fresh.gpu_uuid == (GPU_1 if branch == "retention" else GPU_2)
    reclaimed = recovery_state(database)
    assert reclaimed["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    assert sim.recover_claim(**request) is None and recovery_state(database) == reclaimed
    if branch == "retention":
        started = sim.confirm_start(owner, task_id=a, claim_id=fresh.claim_id, gpu_uuid=GPU_1)
        assert isinstance(started, StartConfirmed) and started.execution_owner_id == owner.owner_id


def assert_observation_publication(before, after, sample, *, reason, candidates, version_delta):
    admission = after["admission"]
    attempt = admission.publication_attempt_id
    assert attempt and attempt != before["admission"].publication_attempt_id
    assert sample.sequence > before["admission"].published_sequence
    assert after == before | {
        "admission": replace(before["admission"], issued_sequence=sample.sequence,
                             published_sequence=sample.sequence, deadline=sample.deadline,
                             admission_generation=before["admission"].admission_generation
                             + int(reason == "gpu_monitoring_failed"),
                             waiting_reason=reason, candidate_uuids=candidates,
                             publication_attempt_id=attempt),
        "version": before["version"] + version_delta,
    }


@pytest.mark.parametrize("fault", ["monitoring_failed", "pending_reconciliation"])
def test_cancel_commits_before_late_recovery(client, database, admitted_start, monkeypatch, fault):
    headers, _, request = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    owner = Account("demo-a", "group-a")
    a, old = request["task_id"], request["claim_id"]
    b = api_submit(client, headers)["task_id"]
    key = str(uuid4())
    path = f"/api/tasks/{a}/cancellations/{key}"
    # Record even a second write of the same release version, from any connection.
    with closing(sqlite3.connect(database)) as db:
        db.executescript("""
            CREATE TABLE release_writes (claim_id TEXT, release_version INTEGER);
            CREATE TRIGGER audit_release AFTER UPDATE OF released_version ON gpu_leases
            WHEN NEW.released_version IS NOT NULL
            BEGIN INSERT INTO release_writes VALUES (NEW.claim_id, NEW.released_version); END;
        """)
    original = retention_state(database)
    original_lease, = original["leases"]
    assert original["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    assert original["starts"] == original["requeues"] == original["cancellations"] == []
    assert original["admission"].candidate_uuids == (GPU_1, GPU_2)
    assert original_lease["admission_generation"] == original["admission"].admission_generation
    assert original_lease["reconciliation_pending"] == 0
    monitoring_failed = fault == "monitoring_failed"
    if monitoring_failed:
        sample = publish(client, None)
        ready = retention_state(database)
        assert_observation_publication(original, ready, sample, reason="gpu_monitoring_failed",
                                       candidates=(), version_delta=1)
    else:
        sim.set_start_evidence_visible(old, False)
        assert sim.confirm_start(owner, **request) == StartBlocked("execution_unverified")
        pending = retention_state(database)
        lease = original_lease | {"reconciliation_pending": 1}
        clock = original["admission"].clock
        assert pending == original | {
            "leases": [lease], "facts": [(old, a, "unknown")],
            "observations": [(old, clock, 0, None)], "version": original["version"] + 2,
        }
        sim.set_start_evidence_visible(old, True)
        ready = retention_state(database)
        assert ready == original | {"leases": [lease], "version": pending["version"] + 1}
        assert ready["admission"].clock < ready["admission"].deadline
    retained, = ready["leases"]
    assert all(retained[field] == value for field, value in request.items())
    assert retained["released_version"] is None and retained["startup_revoked"] == 0
    assert retained["start_confirmed"] == 0 and retained["execution_evidence"] == "not_started"
    assert retained["reconciliation_pending"] == int(not monitoring_failed)
    assert ready["facts"] == [(old, a, "not_started")]

    at_begin, allow_begin = Event(), Event()
    at_commit, allow_commit = Event(), Event()
    caller = local()
    connect = store._connect
    advance = cancellations._advance_once

    def identify_decision(store, account, task_id, request_id, action):
        caller.deciding = action == "decide" and (account.owner_id, task_id, request_id) == identity
        try:
            return advance(store, account, task_id, request_id, action)
        finally:
            caller.deciding = False

    class PausedWriter:
        def __init__(self):
            self.db = connect()
            self.changes = getattr(caller, "recovery_changes", None)
            if self.changes is not None:
                self.initial_changes = self.db.total_changes
                self.changes[self.db] = None

        def __getattr__(self, name):
            return getattr(self.db, name)

        def close(self):
            if self.changes is not None and self.changes[self.db] is None:
                self.changes[self.db] = self.db.total_changes - self.initial_changes
            self.db.close()

        def execute(self, sql, parameters=()):
            if sql == "BEGIN IMMEDIATE" and getattr(caller, "recovering", False):
                assert not self.db.in_transaction
                at_begin.set()
                assert allow_begin.wait(10)
            if sql == "COMMIT" and getattr(caller, "deciding", False):
                assert self.db.in_transaction
                at_commit.set()
                assert allow_commit.wait(10)
                result = self.db.execute(sql, parameters)
                assert retention_state(database, audit_releases=True) == cancelled | release_audit
                caller.deciding = False
                return result
            return self.db.execute(sql, parameters)

    def recover_without_writes(stage, *, pause=False):
        # Each attempt opens its own writer. Include connections closed on a busy retry.
        changes = {}
        caller.recovery_changes = changes
        caller.recovering = pause
        try:
            result = sim.recover_claim(**request)
        finally:
            del caller.recovery_changes
            caller.recovering = False
        deltas = list(changes.values())
        assert deltas and all(delta == 0 for delta in deltas), (stage, deltas)
        return result

    def wait_at(event, worker, boundary):
        if not event.wait(10):
            if worker.done():
                worker.result()
            pytest.fail(f"Worker did not reach {boundary}")

    accepted = ready["version"] + 1
    resolved = accepted + 1
    released = retained | {"released_version": resolved, "startup_revoked": 1,
                           "reconciliation_pending": 0}
    identity = (owner.owner_id, a, key)
    cancelled = ready | {
        "version": resolved, "tasks": [(a, "cancelled", 1), (b, "queued", 2)],
        "leases": [released], "facts": [(old, a, "unknown")],
        "cancellations": [(*identity, "cancelled", accepted, resolved, None)],
    }
    release_audit = {"release_writes": [(old, resolved)]}
    monkeypatch.setattr(store, "_connect", PausedWriter)
    with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
        patch.setattr(cancellations, "_advance_once", identify_decision)
        recovering = pool.submit(recover_without_writes, "late", pause=True)
        try:
            wait_at(at_begin, recovering, "recovery BEGIN IMMEDIATE")
            assert retention_state(database) == ready
            cancelling = pool.submit(client.post, path, headers=headers)
            wait_at(at_commit, cancelling, "cancellation decision COMMIT")
            assert retention_state(database) == ready | {
                "version": accepted, "cancellations": [(*identity, "processing", accepted,
                                                        None, None)],
            }
            allow_commit.set()
            response = cancelling.result(10)
            assert response.status_code == 200
            assert response.json() == {"task_id": a, "request_id": key, "state": "cancelled",
                                       "snapshot_version": str(resolved)}
            assert retention_state(database) == cancelled
            page = client.get(f"/api/tasks/{a}", params={"request_id": key}, headers=headers).json()
            assert page["snapshot_version"] == str(resolved)
            assert page["task"]["status"] == "cancelled" and not page["task"]["can_cancel"]
            assert page["task"]["cancellation"] == {"request_id": key, "state": "cancelled"}
        finally:
            allow_commit.set()
            allow_begin.set()
        assert recovering.result(10) is None
    assert retention_state(database) == cancelled
    assert recover_without_writes("repeat") is None
    assert retention_state(database) == cancelled
    if monitoring_failed:
        assert sim.claim_head() == ClaimBlocked("gpu_monitoring_failed")
        assert retention_state(database) == cancelled
        previous = cancelled
    else:
        sample = publish(client, {GPU_1: "busy", GPU_2: "idle"})
        previous = retention_state(database)
        assert_observation_publication(cancelled, previous, sample, reason="waiting_dispatch",
                                       candidates=(GPU_2,), version_delta=0)
        assert previous["admission"].clock < sample.deadline
    sample = publish(client, {GPU_1: "idle", GPU_2: "busy"})
    available = retention_state(database)
    assert_observation_publication(previous, available, sample, reason="waiting_dispatch",
                                   candidates=(GPU_1,), version_delta=int(monitoring_failed))
    assert available["admission"].clock < sample.deadline
    fresh = sim.claim_head()
    assert isinstance(fresh, ClaimedLease) and fresh.claim_id != old
    acquired = available["version"] + 1
    generation = available["admission"].admission_generation
    assert fresh == ClaimedLease(fresh.claim_id, b, GPU_1, generation, acquired)
    assert acquired > resolved
    new_lease = original_lease | {"claim_id": fresh.claim_id, "task_id": b,
                                  "admission_generation": generation, "acquired_version": acquired}
    handed_off = retention_state(database)
    assert handed_off == available | {
        "version": acquired, "tasks": [(a, "cancelled", 1), (b, "admitted", 2)],
        "leases": [released, new_lease],
        "facts": sorted([*available["facts"], (fresh.claim_id, b, "not_started")]),
        "observations": [*available["observations"],
                         (fresh.claim_id, available["admission"].clock, 1, None)],
    }
    assert recover_without_writes("after_handoff") is None
    assert retention_state(database, audit_releases=True) == handed_off | release_audit


@pytest.mark.parametrize("reason", [
    "gpu_monitoring_failed", "gpu_observation_expired", "gpu_visibility_unknown",
])
def test_requeue_while_observation_blocks_dispatch(client, database, admitted_start, reason):
    from labqueue.observations import OBSERVATION_TTL_SECONDS

    headers, _, request = admitted_start
    a = request["task_id"]
    sim = client.app.state
    b = api_submit(client, headers)["task_id"]
    if reason == "gpu_observation_expired":
        sim.observations.advance_clock(OBSERVATION_TTL_SECONDS)
    else:
        publish(client, None if reason == "gpu_monitoring_failed" else
                {GPU_1: "unknown", GPU_2: "idle"})
    before = recovery_state(database)
    version = sim.recover_claim(**request)
    assert version == before["version"] + 1
    assert sim.claim_head() == ClaimBlocked(reason)
    listing = client.get("/api/tasks", headers=headers).json()
    assert listing["snapshot_version"] == str(version)
    for position, task_id in enumerate([a, b], 1):
        task = listing["tasks"][position - 1]
        assert (task["task_id"], task["status"], task["queue_position"], task["enqueue_seq"],
                task["waiting_reason"], task["can_cancel"]) == (
                    task_id, "queued", position, str(position), reason, True)
        detail = client.get(f"/api/tasks/{task_id}", headers=headers).json()
        assert detail == {"snapshot_version": str(version), "task": task}
    after = recovery_state(database)
    assert after["starts"] == [] and after["requeues"] == [(request["claim_id"], version)]
    assert after["leases"] == [(*before["leases"][0][:5], version, 1, 0, "not_started", 0)]
    receipt = client.post(f"/api/tasks/{a}/cancellations/{uuid4()}", headers=headers)
    assert receipt.json()["state"] == "cancelled" and history(database) == after["leases"]


@pytest.mark.parametrize("history_fault", [None, "older_missing", "wrong_version"])
@pytest.mark.parametrize("reclaimed", [False, True])
def test_cancellation_after_two_recoveries(client, database, admitted_start, history_fault,
                                          reclaimed):
    owner, _, request = admitted_start
    sim = client.app.state
    a = request["task_id"]
    publish(client, None)
    first_version = sim.recover_claim(**request)
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    second = sim.claim_head()
    assert second.task_id == a and second.claim_id != request["claim_id"]
    publish(client, None)
    second_version = sim.recover_claim(
        task_id=a, claim_id=second.claim_id, gpu_uuid=second.gpu_uuid)
    assert second_version > first_version
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        if history_fault == "older_missing":
            db.execute("DELETE FROM verified_requeues WHERE claim_id=?", (request["claim_id"],))
        elif history_fault == "wrong_version":
            db.execute("UPDATE verified_requeues SET released_version=? WHERE claim_id=?",
                       (first_version - 1, request["claim_id"]))
    if reclaimed:
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        assert sim.claim_head().task_id == a
    eligible = owner_task(client, owner, a)[1]["can_cancel"]
    before = history(database)
    url = f"/api/tasks/{a}/cancellations/{uuid4()}"
    decision = client.post(url, headers=owner).json()
    assert (eligible, decision["state"]) == (
        (False, "ineligible") if history_fault else (True, "cancelled"))
    status = "admitted" if reclaimed else "queued"
    assert owner_task(client, owner, a)[1]["status"] == (status if history_fault else "cancelled")
    after = recovery_state(database)
    if reclaimed and not history_fault:
        assert after["leases"][:-1] == before[:-1]
        assert after["leases"][-1] == (
            *before[-1][:5], int(decision["snapshot_version"]), 1, 0, "not_started", 0)
    else:
        assert after["leases"] == before
    assert client.post(url, headers=owner).json() == decision
    assert recovery_state(database) == after


@contextmanager
def lose_commit_reply(store, monkeypatch, *, committed, target="INSERT INTO verified_requeues",
                      after_commit=None):
    connect = store._connect

    class LoseReply:
        def __init__(self):
            self.db = connect()
            self.target = False

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            # 只丢失业务提交响应，后续发布页面阻塞原因的独立事务仍可提交。
            if target in sql:
                self.target = True
            if sql == "COMMIT" and self.target:
                if committed:
                    self.db.execute(sql)
                    if after_commit:
                        after_commit()
                self.db.close()
                raise sqlite3.OperationalError("lost commit reply")
            return self.db.execute(sql, parameters)

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", LoseReply)
        yield


def deny_read(connect, table_name):
    def limited_reader():
        db = connect()
        db.set_authorizer(lambda op, table, *_:
                          sqlite3.SQLITE_DENY if op == sqlite3.SQLITE_READ and table == table_name
                          else sqlite3.SQLITE_OK)
        return db
    return limited_reader


@pytest.mark.parametrize("committed", [True, False])
def test_requeue_pause_owner_snapshots(client, database, admitted_start, monkeypatch, committed):
    _, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    other = login(client, "demo-b")
    b = api_submit(client, other)["task_id"]
    prior, waiting = owner_task(client, other, b)
    assert waiting["waiting_reason"] == "requeue_required"
    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                            "verified_requeues"))
        with lose_commit_reply(store, monkeypatch, committed=committed):
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**a)
        blocked = retention_state(database)
        assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
        paused, row = owner_task(client, other, b)
        assert paused == blocked["version"] > prior
        assert row == waiting | {"waiting_reason": "requeue_pending",
                                 "queue_position": 2 if committed else 1}
        assert all(secret not in str(row) for secret in a.values())
        assert client.get(f"/api/tasks/{a['task_id']}", headers=other).status_code == 404
        headers = login(client)
        version, original = owner_task(client, headers, a["task_id"])
        assert version == paused
        assert original["status"] == ("queued" if committed else "admitted")
        assert original["waiting_reason"] == "requeue_pending"
        assert (blocked["leases"][0]["released_version"] is not None) == committed
        assert retention_state(database) == blocked
    # 页面即使已能读到原回执，也不替恢复调用方解除门禁。
    assert owner_task(client, headers, a["task_id"]) == (paused, original)
    assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    receipt = sim.recover_claim(**a)
    current, restored = owner_task(client, headers, a["task_id"])
    assert current > paused and current == recovery_state(database)["version"]
    assert (restored["queue_position"], restored["waiting_reason"]) == (1, "waiting_dispatch")
    assert recovery_state(database)["requeues"] == [(a["claim_id"], receipt)]
    assert receipt == (prior + 1 if committed else current)
    assert sim.claim_head().task_id == a["task_id"]


@pytest.mark.parametrize("committed", [True, False])
def test_requeue_waits_for_cancellation_recovery(
    client, database, admitted_start, monkeypatch, committed
):
    _, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    other = login(client, "demo-b")
    b = api_submit(client, other)["task_id"]
    with unreadable_requeue(store, monkeypatch, committed=committed):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    original_release = retention_state(database)["leases"][0]["released_version"]
    assert (original_release is not None) == committed
    owner = Account("demo-a", "group-a")
    key = str(uuid4())
    cancellations._advance(store, owner, a["task_id"], key, "accept")

    def unavailable(*args):
        raise sqlite3.OperationalError("暂时无法裁决取消")

    with monkeypatch.context() as patch:
        patch.setattr(cancellations, "_decide", unavailable)
        assert cancellations.recover_cancellations(store)
        paused, row = owner_task(client, other, b)
        assert row["waiting_reason"] == "requeue_pending"
        receipt = sim.recover_claim(**a)
        assert receipt == original_release
        version, row = owner_task(client, other, b)
        assert version > paused and row["waiting_reason"] == "cancellation_recovery"
        assert sim.claim_head() == ClaimBlocked("cancellation_recovery")
        assert sim.recover_claim(**a) is None
        assert retention_state(database)["leases"][0]["released_version"] == receipt
    assert not cancellations.recover_cancellations(store)
    cancelled = retention_state(database)
    assert cancelled["cancellations"][0][2:4] == (key, "cancelled")
    assert cancelled["tasks"][0][1] == "cancelled"
    assert cancelled["requeues"] == ([(a["claim_id"], receipt)] if committed else [])
    assert sim.recover_claim(**a) is None and retention_state(database) == cancelled
    current, row = owner_task(client, other, b)
    assert current > version and row["waiting_reason"] == "waiting_dispatch"
    assert sim.claim_head().task_id == b


def test_requeue_pause_publication_failure(client, database, admitted_start, monkeypatch):
    headers, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("""CREATE TRIGGER deny_pause BEFORE INSERT ON requeue_pause
                      BEGIN SELECT RAISE(IGNORE); END""")
        with monkeypatch.context() as patch:
            patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                                "verified_requeues"))
            with lose_commit_reply(store, monkeypatch, committed=True):
                with pytest.raises(RequeueCommitUnknown):
                    sim.recover_claim(**a)
            assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
            before = retention_state(database)
            for path in ("/api/tasks", f"/api/tasks/{a['task_id']}"):
                assert client.get(path, headers=headers).status_code == 503
            assert retention_state(database) == before
            db.execute("DROP TRIGGER deny_pause")
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**a)
            assert owner_task(client, headers, a["task_id"])[1]["waiting_reason"] == (
                "requeue_pending")
    assert sim.recover_claim(**a) == before["version"]
    assert owner_task(client, headers, a["task_id"])[1]["waiting_reason"] == "waiting_dispatch"


@contextmanager
def unreadable_requeue(store, monkeypatch, *, committed):
    with monkeypatch.context() as patch, lose_commit_reply(store, monkeypatch, committed=committed):
        patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                            "verified_requeues"))
        yield


@pytest.mark.parametrize("fault", ["ROLLBACK", "ABORT", "commit", "busy", "read", "clear"])
def test_requeue_retry_rollback_allows_handoff_without_recovery(
    client, database, admitted_start, monkeypatch, fault
):
    _, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    other = login(client, "demo-b")
    b = api_submit(client, other)["task_id"]
    with unreadable_requeue(store, monkeypatch, committed=False):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    paused = retention_state(database)
    assert owner_task(client, other, b)[1]["waiting_reason"] == "requeue_pending"
    connect = store._connect
    rolled_back = []
    cancellations_seen = []

    def cancel_a():
        receipt = client.post(f"/api/tasks/{a['task_id']}/cancellations/{uuid4()}",
                              headers=login(client)).json()
        assert receipt["state"] == "cancelled"
        cancellations_seen.append(receipt)

    class FailCommit:
        def __init__(self):
            self.db = connect()
            self.wrote = False

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if self.wrote and sql == "COMMIT":
                assert self.db.in_transaction
                error = sqlite3.OperationalError("重试提交失败")
                if fault == "busy":
                    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
            result = self.db.execute(sql, parameters)
            if "INSERT INTO verified_requeues" in sql:
                self.wrote = True
            if self.wrote and sql == "ROLLBACK":
                rolled_back.append(not self.db.in_transaction)
            return result

    with closing(connect()) as db, monkeypatch.context() as patch:
        assert db.execute("SELECT count(*) FROM requeue_pause").fetchone()[0] == 1
        if fault in ("ROLLBACK", "ABORT"):
            db.execute(f"""CREATE TRIGGER fail_retry BEFORE INSERT ON verified_requeues
                           BEGIN SELECT RAISE({fault}, '重试写入失败'); END""")
            with pytest.raises(sqlite3.IntegrityError, match="重试写入失败"):
                sim.recover_claim(**a)
            db.execute("DROP TRIGGER fail_retry")
        elif fault in ("read", "clear"):
            if fault == "read":
                def unavailable(db):
                    raise sqlite3.OperationalError("读取准入失败")

                patch.setattr("labqueue.submissions.read_admission", unavailable)
            else:
                update = store._set_requeue_pause

                def fail_clear(db, paused, *, versioned=False):
                    if versioned:
                        raise sqlite3.OperationalError("清除标记失败")
                    update(db, paused, versioned=versioned)

                patch.setattr(store, "_set_requeue_pause", fail_clear)
            with pytest.raises(sqlite3.OperationalError, match="读取准入失败|清除标记失败"):
                sim.recover_claim(**a)
        else:
            patch.setattr(store, "_connect", FailCommit)
            if fault == "busy":
                publish_pause = store._publish_requeue_pause

                def cancel_before_retry(rollback):
                    publish_pause(rollback)
                    assert retention_state(database) == paused | {"version": paused["version"] + 1}
                    cancel_a()

                patch.setattr(store, "_publish_requeue_pause", cancel_before_retry)
                assert sim.recover_claim(**a) is None
            else:
                with pytest.raises(sqlite3.OperationalError, match="重试提交失败"):
                    sim.recover_claim(**a)
            assert rolled_back == [True]
        assert db.execute("SELECT count(*) FROM requeue_pause").fetchone()[0] == 0
    assert a["claim_id"] not in store._pending_requeues
    if fault != "busy":
        assert retention_state(database) == paused | {"version": paused["version"] + 1}
        assert sim.claim_head() == ClaimBlocked("requeue_required")
        assert owner_task(client, other, b)[1]["waiting_reason"] == "requeue_required"
        cancel_a()
    receipt, = cancellations_seen
    assert owner_task(client, login(client, "demo-b"), b)[1]["waiting_reason"] == "waiting_dispatch"
    fresh = sim.claim_head()
    assert (fresh.task_id, fresh.gpu_uuid) == (b, GPU_2)
    after = retention_state(database)
    assert after["tasks"][0][1] == "cancelled" and not after["requeues"] and not after["starts"]
    assert after["leases"][0]["released_version"] == int(receipt["snapshot_version"])


@pytest.mark.parametrize("same_claim", [False, True])
def test_requeue_retry_cleanup_preserves_unverified_attempt(
    client, database, paired_claims, monkeypatch, same_claim
):
    a, b = paired_claims
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "busy"})
    with unreadable_requeue(store, monkeypatch, committed=False):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    later = a if same_claim else b
    publish_pause = store._publish_requeue_pause
    with closing(store._connect()) as db:
        db.execute("""CREATE TRIGGER fail_retry BEFORE INSERT ON verified_requeues
                      BEGIN SELECT RAISE(ABORT, '重试写入失败'); END""")

        def intervene(rollback):
            # 旧事务已回滚，清理尚未开始。另一尝试实际提交但暂时无法读回。
            assert rollback is not None
            db.execute("DROP TRIGGER fail_retry")
            monkeypatch.setattr(store, "_publish_requeue_pause", publish_pause)
            with monkeypatch.context() as patch:
                def hide_receipt():
                    patch.setattr(store, "_connect_readonly", deny_read(
                        store._connect_readonly, "verified_requeues"))

                with lose_commit_reply(store, monkeypatch, committed=True,
                                       after_commit=hide_receipt):
                    with pytest.raises(RequeueCommitUnknown):
                        sim.recover_claim(**later)
            assert store._pending_requeues[later["claim_id"]] is not rollback.binding
            publish_pause(rollback)

        monkeypatch.setattr(store, "_publish_requeue_pause", intervene)
        with pytest.raises(sqlite3.IntegrityError, match="重试写入失败"):
            sim.recover_claim(**a)
        assert db.execute("SELECT count(*) FROM requeue_pause").fetchone()[0] == 1
    assert set(store._pending_requeues) == {later["claim_id"]}
    assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    blocked = retention_state(database)
    # 同一领取的重试提交时清除了最后一个标记，丢响应后重新发布又推进一次版本。
    receipt = blocked["version"] - int(same_claim)
    assert blocked["requeues"] == [(later["claim_id"], receipt)]
    assert sim.recover_claim(**later) == receipt
    assert retention_state(database) == blocked | {"version": blocked["version"] + 1}


@pytest.mark.parametrize("committed", [True, False])
@pytest.mark.parametrize("reason", [
    "gpu_monitoring_failed", "gpu_observation_expired", "gpu_visibility_unknown",
])
def test_requeue_pause_and_monitoring(
    client, database, admitted_start, monkeypatch, committed, reason
):
    headers, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    with unreadable_requeue(store, monkeypatch, committed=committed):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    initial, original = owner_task(client, headers, a["task_id"])
    assert original["waiting_reason"] == "requeue_pending"
    assert "additional_waiting_reasons" not in original
    if reason == "gpu_observation_expired":
        sim.observations.advance_clock(recovery_state(database)["admission"].deadline)
    else:
        publish(client, None if reason == "gpu_monitoring_failed" else
                {GPU_1: "unknown", GPU_2: "idle"})
    blocked = retention_state(database)
    version, row = owner_task(client, headers, a["task_id"])
    assert version == blocked["version"] > initial
    assert row["status"] == ("queued" if committed else "admitted")
    assert row["waiting_reason"] == "requeue_pending"
    assert row["additional_waiting_reasons"] == [reason]
    assert (blocked["leases"][0]["released_version"] is not None) == committed
    assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    assert sim.confirm_start(Account("demo-a", "group-a"), **a) == StartBlocked(
        "execution_unverified")
    assert retention_state(database) == blocked
    receipt = sim.recover_claim(**a)
    current, row = owner_task(client, headers, a["task_id"])
    assert current > version and row["status"] == "queued" and row["queue_position"] == 1
    assert row["waiting_reason"] == reason and "additional_waiting_reasons" not in row
    assert sim.claim_head() == ClaimBlocked(reason)
    after = retention_state(database)
    assert after["version"] == current and not after["starts"]
    assert after["requeues"] == [(a["claim_id"], receipt)]
    assert after["leases"][0]["released_version"] == receipt


@pytest.mark.parametrize("monitor_failure", [False, True])
def test_requeue_cancellation_reason_is_task_local(
    client, database, admitted_start, monkeypatch, monitor_failure
):
    _, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    c = api_submit(client, login(client, "demo-a-peer"))["task_id"]
    unaffected = sim.claim_head()
    assert unaffected.task_id == c
    b = api_submit(client, login(client, "demo-b"))["task_id"]
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    with unreadable_requeue(store, monkeypatch, committed=False):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    key = str(uuid4())
    cancellations._advance(store, Account("demo-a", "group-a"), a["task_id"], key, "accept")

    def unavailable(*args):
        raise sqlite3.OperationalError("暂时无法裁决取消")

    with monkeypatch.context() as patch:
        patch.setattr(cancellations, "_decide", unavailable)
        assert cancellations.recover_cancellations(store)
    headers = login(client)
    version, paused = owner_task(client, headers, a["task_id"])
    assert paused["waiting_reason"] == "requeue_pending"
    assert paused["additional_waiting_reasons"] == ["cancellation_recovery"]
    if monitor_failure:
        publish(client, None)
        newer, combined = owner_task(client, headers, a["task_id"])
        assert newer > version and combined["waiting_reason"] == "requeue_pending"
        assert combined["additional_waiting_reasons"] == [
            "cancellation_recovery", "gpu_monitoring_failed",
        ]
    assert sim.recover_claim(**a) is None
    if monitor_failure:
        version, remaining = owner_task(client, headers, a["task_id"])
        assert version > newer and remaining["waiting_reason"] == "cancellation_recovery"
        assert remaining["additional_waiting_reasons"] == ["gpu_monitoring_failed"]
        assert sim.claim_head() == ClaimBlocked("gpu_monitoring_failed")
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
    blocked = retention_state(database)
    assert blocked["version"] > version
    assert blocked["blocks"] == [("demo-a", a["task_id"], key)]
    for account, task, status, reason, eligible in [
        ("demo-a", a["task_id"], "admitted", "cancellation_recovery", False),
        ("demo-b", b, "queued", "cancellation_recovery", True),
        ("demo-a-peer", c, "admitted", None, True),
    ]:
        version, row = owner_task(client, login(client, account), task)
        assert version == blocked["version"] and row["task_id"] == task
        assert "additional_waiting_reasons" not in row
        assert (row["status"], row["waiting_reason"], row["can_cancel"]) == (
            status, reason, eligible)
        private = {a["task_id"], b, c, key, a["claim_id"], unaffected.claim_id, GPU_1, GPU_2}
        assert all(value not in str(row) for value in private - {task})
    assert retention_state(database) == blocked
    assert not cancellations.recover_cancellations(store)
    current, row = owner_task(client, login(client), a["task_id"])
    assert current > blocked["version"] and row["status"] == "cancelled"
    assert row["waiting_reason"] is None
    if monitor_failure:
        # 全局监测失效也撤销了 C 的启动资格，B 不得越过更早的 C。
        assert sim.claim_head() == ClaimBlocked("requeue_required")
        assert sim.recover_claim(task_id=c, claim_id=unaffected.claim_id,
                                 gpu_uuid=unaffected.gpu_uuid) is not None
        assert sim.claim_head().task_id == c
    assert sim.claim_head().task_id == b


def test_requeue_page_during_lost_response(client, admitted_start, monkeypatch):
    headers, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    committed, release, reading = Event(), Event(), Event()
    connect = store._connect

    def pause_reply():
        committed.set()
        assert release.wait(10)

    def traced():
        db = connect()
        db.set_trace_callback(lambda sql: reading.set() if sql == "BEGIN" else None)
        return db

    monkeypatch.setattr(store, "_connect", traced)
    monkeypatch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                             "verified_requeues"))
    with ThreadPoolExecutor(2) as pool, lose_commit_reply(
        store, monkeypatch, committed=True, after_commit=pause_reply
    ):
        recovery = pool.submit(sim.recover_claim, **a)
        try:
            assert committed.wait(10)
            listing = pool.submit(client.get, "/api/tasks", headers=headers)
            assert reading.wait(10)
        finally:
            release.set()
        with pytest.raises(RequeueCommitUnknown):
            recovery.result(10)
        response = listing.result(10)
        # 发布前拒绝混合快照，发布后只接受已提交的核对原因。
        assert response.status_code == 503 or (
            response.status_code == 200
            and response.json()["tasks"][0]["waiting_reason"] == "requeue_pending")


def test_requeue_pause_retries_busy_writer(client, database, admitted_start, monkeypatch):
    headers, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    connect = store._connect
    attempts = []
    with closing(sqlite3.connect(database, autocommit=True)) as holder:
        def contend():
            db = connect()
            attempts.append(db)
            if len(attempts) == 2:
                holder.execute("BEGIN IMMEDIATE")
                db.execute("PRAGMA busy_timeout=0")
            elif len(attempts) == 3:
                holder.execute("ROLLBACK")
            return db

        with monkeypatch.context() as patch:
            patch.setattr(store, "_connect", contend)
            with unreadable_requeue(store, monkeypatch, committed=True):
                with pytest.raises(RequeueCommitUnknown):
                    sim.recover_claim(**a)
        assert len(attempts) == 3
    assert owner_task(client, headers, a["task_id"])[1]["waiting_reason"] == "requeue_pending"
    assert sim.recover_claim(**a) is not None


@pytest.mark.parametrize("committed", [True, False])
def test_requeue_page_on_new_instance(database, monkeypatch, committed):
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        headers = login(client)
        task = api_submit(client, headers)["task_id"]
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        sim = client.app.state
        lease = sim.claim_head()
        a = dict(task_id=task, claim_id=lease.claim_id, gpu_uuid=lease.gpu_uuid)
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
        with unreadable_requeue(sim.recover_claim.__self__, monkeypatch, committed=committed):
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**a)
        version, row = owner_task(client, headers, task)
        assert row["waiting_reason"] == "requeue_pending"
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        current, row = owner_task(client, login(client), task)
        assert current > version and row["waiting_reason"] == "gpu_monitoring_failed"
        assert row["status"] == ("queued" if committed else "admitted")
        assert (history(database)[0][5] is not None) == committed
        sim = client.app.state
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        assert isinstance(sim.confirm_start(Account("demo-a", "group-a"), **a), StartBlocked)
        assert (sim.recover_claim(**a) is None) == committed
        assert sim.claim_head().task_id == task


def test_requeue_retry_proven_rollback(client, database, admitted_start, monkeypatch):
    headers, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    with unreadable_requeue(store, monkeypatch, committed=False):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    paused = recovery_state(database)
    with lose_commit_reply(store, monkeypatch, committed=False):
        with pytest.raises(sqlite3.OperationalError, match="已核实回队事务未提交"):
            sim.recover_claim(**a)
    assert recovery_state(database) == paused | {"version": paused["version"] + 1}
    assert owner_task(client, headers, a["task_id"])[1]["waiting_reason"] is None
    assert sim.claim_head() == ClaimBlocked("queue_empty")
    assert sim.recover_claim(**a) == paused["version"] + 2


@pytest.mark.parametrize("fault", ["delete", "lost_reply", "cancellation_storage"])
def test_requeue_pause_clear_faults(client, database, admitted_start, monkeypatch, fault):
    headers, _, a = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    with unreadable_requeue(store, monkeypatch, committed=True):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    paused = retention_state(database)
    if fault == "delete":
        with closing(sqlite3.connect(database, autocommit=True)) as db:
            db.execute("""CREATE TRIGGER deny_clear BEFORE DELETE ON requeue_pause
                          BEGIN SELECT RAISE(IGNORE); END""")
            with pytest.raises(sqlite3.IntegrityError):
                sim.recover_claim(**a)
            db.execute("DROP TRIGGER deny_clear")
        assert retention_state(database) == paused
    elif fault == "lost_reply":
        with lose_commit_reply(store, monkeypatch, committed=True,
                               target="DELETE FROM requeue_pause"):
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**a)
        assert retention_state(database) == paused | {"version": paused["version"] + 2}
    else:
        store.cancellation_storage_failed = True
    assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    version, row = owner_task(client, headers, a["task_id"])
    assert row["waiting_reason"] == "requeue_pending"
    assert sim.recover_claim(**a) == paused["version"] - 1
    assert retention_state(database) == paused | {"version": version + 1}
    if fault == "cancellation_storage":
        assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
        assert client.get("/api/tasks", headers=headers).status_code == 503
    else:
        assert owner_task(client, headers, a["task_id"])[1]["waiting_reason"] == "waiting_dispatch"


@pytest.mark.parametrize("scenario", [
    "first_admission", "reclaimed", "current_receipt", "pending_current_receipt",
])
def test_cancellation_requires_open_claim_without_release_receipt(
    client, database, admitted_start, monkeypatch, scenario
):
    from test_cancellations import history as all_history

    owner, _, request = admitted_start
    sim = client.app.state
    task_id = request["task_id"]
    receipts = []
    if scenario != "first_admission":
        for _ in range(2):
            publish(client, None)
            version = sim.recover_claim(**request)
            assert version is not None
            receipts.append((request["claim_id"], version))
            publish(client, {GPU_1: "idle", GPU_2: "idle"})
            lease = sim.claim_head()
            assert lease.task_id == task_id and lease.claim_id != request["claim_id"]
            request = dict(task_id=task_id, claim_id=lease.claim_id, gpu_uuid=lease.gpu_uuid)
    contradictory = scenario in ("current_receipt", "pending_current_receipt")
    if scenario == "pending_current_receipt":
        store = sim.recover_claim.__self__
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
        with monkeypatch.context() as patch, lose_commit_reply(store, monkeypatch, committed=False):
            patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                                "verified_requeues"))
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**request)
    if contradictory:
        # Use an existing snapshot version after acquisition, as in the independent repro.
        publish(client, {GPU_1: "idle", GPU_2: "busy"})
        with closing(sqlite3.connect(database, autocommit=True)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            assert db.execute("PRAGMA foreign_keys").fetchone() == (1,)
            version = db.execute("SELECT snapshot_version FROM queue_state").fetchone()[0]
            assert version > lease.acquired_version
            receipts.append((request["claim_id"], version))
            db.execute("INSERT INTO verified_requeues VALUES (?, ?)", receipts[-1])
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    if scenario == "pending_current_receipt":
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**request)
    before = all_history(database)
    assert before["verified_requeues"] == receipts
    assert before["gpu_leases"][-1][0] == request["claim_id"]
    assert before["gpu_leases"][-1][5] is None
    version, view = owner_task(client, owner, task_id)
    assert view["status"] == "admitted"
    key = str(uuid4())
    url = f"/api/tasks/{task_id}/cancellations/{key}"
    response = client.post(url, headers=owner)
    assert response.status_code == 200
    decision = response.json()
    state = "ineligible" if contradictory else "cancelled"
    assert (view["can_cancel"], decision["state"]) == (not contradictory, state)
    assert decision == dict(task_id=task_id, request_id=key, state=state,
                            snapshot_version=str(version + 2))
    after = all_history(database)
    expected = before | {
        "cancellation_requests": [("demo-a", task_id, key, state, version + 1, version + 2, None)],
        "queue_state": [(*before["queue_state"][0][:-1], version + 2)],
    }
    if not contradictory:
        old_task, = before["tasks"]
        expected["tasks"] = [(*old_task[:7], "cancelled", *old_task[8:])]
        expected["gpu_leases"] = [
            *before["gpu_leases"][:-1], (*before["gpu_leases"][-1][:5], version+2,
                                         1, 0, "not_started", 0),
        ]
    assert after == expected
    assert client.post(url, headers=owner).json() == decision
    assert all_history(database) == after


@pytest.fixture
def paired_claims(client, admitted_start):
    headers, _, a = admitted_start
    api_submit(client, headers)
    lease = client.app.state.claim_head()
    return a, dict(task_id=lease.task_id, claim_id=lease.claim_id, gpu_uuid=lease.gpu_uuid)


@pytest.mark.parametrize("condition", [
    "ordinary", "hidden_fact", "other_pending", "queued_with_lease", "released_no_receipt",
])
def test_requeue_outcome_is_independent_of_new_start_fact(
    client, database, paired_claims, monkeypatch, condition
):
    a, b = paired_claims
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, {GPU_1: "busy", GPU_2: "busy" if condition == "other_pending" else "idle"})
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    if condition != "ordinary":
        with monkeypatch.context() as patch, lose_commit_reply(store, monkeypatch, committed=False):
            patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                                "verified_requeues"))
            for attempt in ([a, b] if condition == "other_pending" else [a]):
                with pytest.raises(RequeueCommitUnknown):
                    sim.recover_claim(**attempt)
    store.set_start_evidence_visible(a["claim_id"], False)
    if condition in ("queued_with_lease", "released_no_receipt"):
        with closing(sqlite3.connect(database, autocommit=True)) as db:
            if condition == "queued_with_lease":
                db.execute("UPDATE tasks SET status='queued' WHERE task_id=?", (a["task_id"],))
            else:
                db.execute("UPDATE gpu_leases SET released_version=acquired_version+1 "
                           "WHERE claim_id=?", (a["claim_id"],))
    before = recovery_state(database)
    if condition in ("queued_with_lease", "released_no_receipt"):
        with pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
    else:
        assert sim.recover_claim(**a) is None
        assert before["leases"][0][5] is None and before["requeues"] == []
    # 只有最后一项未决回队核实后才解除页面阻断，业务记录全部保持。
    expected = before | {"version": before["version"] + int(condition == "hidden_fact")}
    assert recovery_state(database) == expected
    result = sim.confirm_start(Account("demo-a", "group-a"), **b)
    if condition in ("ordinary", "hidden_fact"):
        assert isinstance(result, StartConfirmed) and result.task_id == b["task_id"]
    else:
        assert result == StartBlocked("execution_unverified") and recovery_state(database) == before
    if condition == "other_pending":
        owner = Account("demo-a", "group-a")
        assert all(t.waiting_reason == "requeue_pending" for t in store.list_tasks(owner).tasks)
        assert sim.recover_claim(**b) == before["version"] + 1
        assert store.task_detail(owner, b["task_id"])[1].task.waiting_reason == "waiting_dispatch"
        assert recovery_state(database)["requeues"] == [(b["claim_id"], before["version"] + 1)]


@pytest.mark.parametrize("replay", [
    "normal", "matching", "wrong_owner", "wrong_task", "wrong_claim", "wrong_gpu",
    "unconfirmed", "hidden", "unreadable", "unreadable_lease", "incomplete", "retention_guard",
    "cancellation_guard",
])
def test_existing_start_receipt_while_requeue_unknown(
    client, database, paired_claims, monkeypatch, replay
):
    a, b = paired_claims
    sim = client.app.state
    store = sim.confirm_start.__self__
    owner = Account("demo-a", "group-a")
    if replay != "unconfirmed":
        with monkeypatch.context() as patch, lose_commit_reply(
            store, monkeypatch, committed=True, target="INSERT INTO simulated_start_events"
        ):
            patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                                "simulated_start_events"))
            with pytest.raises(StartCommitUnknown):
                sim.confirm_start(owner, **b)
        if replay != "retention_guard":
            sim.repair_retention()
            expected = sim.confirm_start(owner, **b)
            assert isinstance(expected, StartConfirmed)
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    if replay == "hidden":
        store.set_start_evidence_visible(b["claim_id"], False)
    if replay == "incomplete":
        with closing(sqlite3.connect(database, autocommit=True)) as db:
            db.execute("UPDATE simulated_start_events SET gpu_uuid=? WHERE task_id=?",
                       (GPU_1, b["task_id"]))
    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect_readonly", deny_read(store._connect_readonly,
                                                            "verified_requeues"))
        if replay != "normal":
            with lose_commit_reply(store, monkeypatch, committed=True):
                with pytest.raises(RequeueCommitUnknown):
                    sim.recover_claim(**a)
        if replay == "cancellation_guard":
            patch.setattr(store, "cancellation_storage_failed", True)
        if replay in ("unreadable", "unreadable_lease"):
            table = "gpu_leases" if replay == "unreadable_lease" else "simulated_start_events"
            patch.setattr(store, "_connect", deny_read(store._connect, table))
        statements = []
        connect = store._connect

        def trace_writes():
            db = connect()
            db.set_trace_callback(statements.append)
            return db

        patch.setattr(store, "_connect", trace_writes)
        before = recovery_state(database)
        if replay == "wrong_owner":
            owner = Account("demo-b", "group-b")
        request = b | {
            "wrong_task": {"task_id": a["task_id"]}, "wrong_claim": {"claim_id": a["claim_id"]},
            "wrong_gpu": {"gpu_uuid": GPU_1},
        }.get(replay, {})
        result = sim.confirm_start(owner, **request)
        if replay in ("normal", "matching"):
            assert result == expected
        else:
            assert result == StartBlocked("execution_unverified")
        assert len(before["starts"]) == int(replay != "unconfirmed")
        assert recovery_state(database) == before
        assert not any(sql.lstrip().upper().startswith(("UPDATE", "INSERT", "DELETE", "REPLACE"))
                       for sql in statements)


@pytest.mark.parametrize(("committed", "action"), [
    (True, "claim"), (True, "start_a"), (True, "start_b"), (False, "claim"), (False, "start_b"),
    (True, "retry"), (False, "retry"), (False, "cancel"), (False, "wrong_identity"),
])
def test_requeue_unknown_until_exact_readback(
    client, database, admitted_start, monkeypatch, committed, action
):
    headers, _, a = admitted_start
    owner = Account("demo-a", "group-a")
    sim = client.app.state
    store = sim.recover_claim.__self__
    api_submit(client, headers)
    lease_b = sim.claim_head()
    b = dict(task_id=lease_b.task_id, claim_id=lease_b.claim_id, gpu_uuid=lease_b.gpu_uuid)
    api_submit(client, headers)  # A waiting contender remains after either commit outcome.
    if action in ("retry", "cancel", "wrong_identity"):
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
    else:
        store.set_start_evidence_visible(a["claim_id"], False)
        assert sim.confirm_start(owner, **a) == StartBlocked("execution_unverified")
        store.set_start_evidence_visible(a["claim_id"], True)
    read = store._connect_readonly
    before = recovery_state(database)
    unavailable = action in ("retry", "cancel", "wrong_identity")

    def limited_reader():
        if unavailable:
            raise sqlite3.OperationalError("read connection unavailable")
        db = read()
        db.set_authorizer(lambda op, table, *_: sqlite3.SQLITE_DENY
                          if op == sqlite3.SQLITE_READ and table == "verified_requeues"
                          else sqlite3.SQLITE_OK)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect_readonly", limited_reader)
        with lose_commit_reply(store, monkeypatch, committed=committed):
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**a)
        observed = recovery_state(database)
        assert observed["version"] == before["version"] + int(committed) + 1
        listing = client.get("/api/tasks", headers=headers).json()
        assert int(listing["snapshot_version"]) == observed["version"]
        for task in listing["tasks"]:
            assert task["waiting_reason"] == "requeue_pending"
            assert client.get(f"/api/tasks/{task['task_id']}", headers=headers).json() == {
                "snapshot_version": listing["snapshot_version"], "task": task,
            }
        if action == "cancel":
            unavailable = False  # The cancellation receipt is readable again.
            receipt = client.post(f"/api/tasks/{a['task_id']}/cancellations/{uuid4()}",
                                  headers=headers).json()
            assert receipt["state"] == "cancelled"
            observed = recovery_state(database)
        elif action == "wrong_identity":
            assert sim.recover_claim(**(a | {"task_id": b["task_id"]})) is None
        elif action != "retry":
            sim.repair_retention()
            if action == "claim":
                assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
            elif action == "start_a":
                fresh = sim.claim_head()
                if isinstance(fresh, ClaimedLease):
                    attempt = dict(task_id=fresh.task_id, claim_id=fresh.claim_id,
                                   gpu_uuid=fresh.gpu_uuid)
                else:
                    attempt = a
                assert sim.confirm_start(owner, **attempt) == StartBlocked("execution_unverified")
            else:
                assert sim.confirm_start(owner, **b) == StartBlocked("execution_unverified")
            assert recovery_state(database) == observed
        if action not in ("retry", "cancel"):
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**a)
        assert recovery_state(database) == observed
    # This single matching invocation verifies the original outcome and, if appropriate, retries.
    version = sim.recover_claim(**a)
    verified = recovery_state(database)
    assert verified["version"] == observed["version"] + 1
    if action == "cancel":
        assert version is None and verified == observed | {"version": observed["version"] + 1}
        assert verified["tasks"][0][1] == "cancelled" and not verified["requeues"]
    else:
        assert version == before["version"] + (1 if committed else 2)
        assert verified["leases"] == [
            (*before["leases"][0][:5], version, 1, 0, "not_started", 0), before["leases"][1],
        ]
        assert verified["requeues"] == [(a["claim_id"], version)]
        assert verified["version"] == version + (2 if committed else 0)
    assert sim.recover_claim(**a) is None and recovery_state(database) == verified
    if action != "cancel":
        assert sim.claim_head().task_id == a["task_id"]
    assert isinstance(sim.confirm_start(owner, **b), StartConfirmed)


@pytest.mark.parametrize("table,operation", [
    ("queue_state", "UPDATE"), ("verified_requeues", "INSERT"),
])
def test_requeue_rolls_back_partial_write(client, database, admitted_start, table, operation):
    _, _, request = admitted_start
    publish(client, None)
    before = recovery_state(database)
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute(f"""CREATE TRIGGER skip_write BEFORE {operation} ON {table}
                      BEGIN SELECT RAISE(IGNORE); END""")
        with pytest.raises(sqlite3.IntegrityError):
            client.app.state.recover_claim(**request)
        assert recovery_state(database) == before
        db.execute("DROP TRIGGER skip_write")
    version = client.app.state.recover_claim(**request)
    assert version == before["version"] + 1
    assert recovery_state(database)["requeues"] == [(request["claim_id"], version)]


@pytest.mark.parametrize("fault", ["lost_reply", "lost_commit", "read_outage", "rollback"])
def test_requeue_commit_faults(client, database, admitted_start, monkeypatch, fault):
    _, _, request = admitted_start
    sim = client.app.state
    store = sim.recover_claim.__self__
    publish(client, None)
    before = recovery_state(database)
    connect = store._connect
    read = store._connect_readonly
    writers, reads = [], []

    class CommitFault:
        def __init__(self):
            self.db = connect()
            writers.append(self.db)

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if sql == "COMMIT" and self.db is writers[0]:
                assert recovery_state(database) == before
                if fault == "rollback":
                    raise sqlite3.OperationalError("open transaction")
                if fault != "lost_commit":
                    self.db.execute("COMMIT")
                self.db.close()
                error = sqlite3.OperationalError("uncertain commit")
                error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                raise error
            return self.db.execute(sql, parameters)

    def observer():
        with pytest.raises(sqlite3.ProgrammingError):
            writers[0].execute("SELECT 1")
        reads.append(True)
        if fault == "read_outage":
            raise sqlite3.OperationalError("observer unavailable")
        return read()

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", CommitFault)
        patch.setattr(store, "_connect_readonly", observer)
        if fault == "lost_reply":
            assert sim.recover_claim(**request) == before["version"] + 1
        elif fault in ("rollback", "lost_commit"):
            message = "open transaction" if fault == "rollback" else "已核实回队事务未提交"
            with pytest.raises(sqlite3.OperationalError, match=message):
                sim.recover_claim(**request)
        else:
            with pytest.raises(RequeueCommitUnknown):
                sim.recover_claim(**request)
        assert len(writers) == 1 + int(fault == "read_outage")
        assert bool(reads) == (fault != "rollback")
    if fault == "read_outage":
        assert store.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    if fault in ("lost_commit", "rollback"):
        assert recovery_state(database) == before
        assert not store.retention_unverified(request["claim_id"])
        assert sim.recover_claim(**request) == before["version"] + 1
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        assert sim.claim_head().task_id == request["task_id"]
    else:
        assert recovery_state(database)["requeues"] == [(request["claim_id"], before["version"]+1)]
        if fault == "read_outage":
            assert sim.recover_claim(**request) == before["version"] + 1
        assert sim.recover_claim(**request) is None


def test_busy_recovery_reopens_writer_and_rechecks_after_cancel(
    client, database, admitted_start, monkeypatch
):
    owner, _, request = admitted_start
    store = client.app.state.recover_claim.__self__
    publish(client, None)
    a = request["task_id"]
    connect = store._connect
    attempts = []
    retry, proceed = Event(), Event()
    recovering = local()

    def short_wait():
        db = connect()
        if getattr(recovering, "active", False):
            db.execute("PRAGMA busy_timeout=0")
            attempts.append(db)
            if len(attempts) == 2:
                with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
                    attempts[0].execute("SELECT 1")
                retry.set()
                assert proceed.wait(10)
        return db

    def run():
        recovering.active = True
        return store.recover_claim(**request)

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=1) as pool:
        patch.setattr(store, "_connect", short_wait)
        with closing(sqlite3.connect(database)) as holder:
            holder.execute("BEGIN IMMEDIATE")
            result = pool.submit(run)
            try:
                assert retry.wait(10)
                holder.rollback()
                assert client.post(f"/api/tasks/{a}/cancellations/{uuid4()}",
                                   headers=owner).json()["state"] == "cancelled"
                cancelled = recovery_state(database)
            finally:
                proceed.set()
            assert result.result(10) is None
    assert len(attempts) == 2 and recovery_state(database) == cancelled


def test_recovery_restored_start_without_terminal_evidence(client, database, admitted_start):
    headers, _, request = admitted_start
    owner = Account("demo-a", "group-a")
    sim = client.app.state
    store = sim.confirm_start.__self__
    assert isinstance(sim.confirm_start(owner, **request), StartConfirmed)
    api_submit(client, headers)
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    store.set_start_evidence_visible(request["claim_id"], False)
    assert sim.confirm_start(owner, **request) == StartBlocked("execution_unverified")
    store.set_start_evidence_visible(request["claim_id"], True)
    before = recovery_state(database)
    assert before["tasks"][0] == (request["task_id"], "running", 1)
    assert len(before["starts"]) == 1 and before["leases"][0][5] is None
    assert sim.recover_claim(**request) is None
    assert sim.claim_head() == ClaimBlocked("gpu_busy")
    assert recovery_state(database) == before


@pytest.mark.parametrize("fault", ["committed", "read_unavailable", "not_committed"])
def test_start_commit_fault_and_replay(client, database, admitted_start, monkeypatch, fault):
    headers, observation, request = admitted_start
    executor = Account("demo-a", "group-a")
    start_time = observation.started_at + 1
    client.app.state.observations.advance_clock(start_time)
    before = start_state(database)
    connect = sqlite3.connect
    writers, readonly = [], []

    class LostStartReply(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            if sql != "COMMIT":
                return super().execute(sql, parameters)
            with closing(connect(database)) as observer:
                count = observer.execute("SELECT count(*) FROM simulated_start_events").fetchone()
                assert count == (0,)
                assert observer.execute("SELECT start_confirmed FROM gpu_leases").fetchone() == (0,)
            if fault != "not_committed":
                super().execute(sql, parameters)
            self.close()
            error = sqlite3.OperationalError("synthetic lost start reply")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error

    def faulting_connect(*args, **kwargs):
        if kwargs.get("uri"):
            assert args[0].endswith("?mode=ro")
            readonly.append(args[0])
            with pytest.raises(sqlite3.ProgrammingError):
                writers[0].execute("SELECT 1")
            if fault == "read_unavailable":
                raise sqlite3.OperationalError("synthetic read failure")
            return connect(*args, **kwargs)
        writer = connect(*args, **kwargs, factory=LostStartReply)
        writers.append(writer)
        return writer

    start = client.app.state.confirm_start
    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", faulting_connect)
        if fault == "committed":
            result = start(executor, **request)
        else:
            with pytest.raises(StartCommitUnknown):
                start(executor, **request)
    assert len(writers) == 1
    assert len(readonly) == (2 if fault == "read_unavailable" else 1)

    if fault == "not_committed":
        assert start_state(database) == before
        return

    expected = StartConfirmed(
        **request, execution_owner_id="demo-a", started_at=start_time,
        snapshot_version=before[3] + 1,
    )
    if fault == "committed":
        assert result == expected
    committed = start_state(database)
    assert committed[0] == [before[0][0][:7] + (1, "started", 0)]
    assert committed[1] == [(
        expected.task_id, expected.claim_id, expected.gpu_uuid, expected.execution_owner_id,
        expected.started_at, expected.snapshot_version,
    )]
    version, task = owner_task(client, headers, expected.task_id)
    assert version == expected.snapshot_version
    assert task["status"] == "running"
    assert task["queue_position"] is None and task["waiting_reason"] is None

    if fault == "read_unavailable":
        assert start(executor, **request) == StartBlocked("execution_unverified")
        client.app.state.repair_retention()
    client.app.state.observations.advance_clock(observation.deadline)
    after_expiry = start_state(database)
    for _ in range(2):
        assert start(executor, **request) == expected
    assert start(Account("demo-a-peer", "group-a"), **request) == StartBlocked("identity_mismatch")
    assert start_state(database) == after_expiry
    with closing(connect(database)) as db, db:
        db.execute("""
            UPDATE gpu_leases SET reconciliation_pending = 1, execution_evidence = 'unknown'
            WHERE claim_id = ?
            """, (expected.claim_id,))
    pending = start_state(database)
    assert start(executor, **request) == expected
    assert start_state(database) == pending
    with closing(connect(database)) as db, pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        db.execute("INSERT INTO simulated_start_events SELECT * FROM simulated_start_events")


@pytest.mark.parametrize(("scenario", "reason"), [
    ("expired", "observation_blocked"),
    ("monitor_failed", "observation_blocked"),
    ("visibility_unknown", "observation_blocked"),
    ("old_generation", "claim_invalidated"),
    ("revoked_card", "claim_invalidated"),
    ("released", "claim_mismatch"),
    ("cancelled", "task_not_admitted"),
    ("pending", "reconciliation_pending"),
    ("unknown", "execution_unverified"),
    ("started_without_event", "execution_unverified"),
    ("confirmed_without_event", "execution_unverified"),
    ("wrong_identity", "identity_mismatch"),
    ("wrong_claim", "claim_mismatch"),
    ("wrong_gpu", "claim_mismatch"),
    ("wrong_task", "claim_mismatch"),
])
def test_blocked_start_leaves_committed_state_untouched(
    client, database, admitted_start, scenario, reason
):
    _, observation, request = admitted_start
    executor = Account("demo-a", "group-a")
    if scenario in ("expired", "old_generation"):
        client.app.state.observations.advance_clock(observation.deadline)
        if scenario == "old_generation":
            publish(client, {GPU_1: "idle", GPU_2: "idle"})
    elif scenario == "monitor_failed":
        publish(client, None)
    elif scenario == "visibility_unknown":
        publish(client, {GPU_1: "idle", GPU_2: "unknown"})
    elif scenario == "revoked_card":
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
    elif scenario == "wrong_identity":
        executor = Account("demo-a-peer", "group-a")
    elif scenario == "wrong_claim":
        request["claim_id"] = str(uuid4())
    elif scenario == "wrong_gpu":
        request["gpu_uuid"] = GPU_2
    elif scenario == "wrong_task":
        request["task_id"] = str(uuid4())
    else:
        state_fixture = {
            "released": "UPDATE gpu_leases SET released_version = acquired_version + 1",
            "cancelled": "UPDATE tasks SET status = 'cancelled'",
            "pending": "UPDATE gpu_leases SET reconciliation_pending = 1",
            "unknown": "UPDATE gpu_leases SET execution_evidence = 'unknown'",
            "started_without_event": "UPDATE gpu_leases SET execution_evidence = 'started'",
            "confirmed_without_event": "UPDATE gpu_leases SET start_confirmed = 1",
        }
        with closing(sqlite3.connect(database)) as db, db:
            db.execute(state_fixture[scenario])

    before = start_state(database)
    assert before[1] == []
    assert client.app.state.confirm_start(executor, **request) == StartBlocked(reason)
    if reason == "execution_unverified":
        leases, events, tasks, version = before
        assert start_state(database) == ([(*leases[0][:-1], 1)], events, tasks, version + 1)
    else:
        assert start_state(database) == before


def test_start_rolls_back_confirmation_event_and_version_together(client, database, admitted_start):
    _, _, request = admitted_start
    with closing(sqlite3.connect(database)) as db, db:
        db.executescript("""
            CREATE TRIGGER refuse_running BEFORE UPDATE OF status ON tasks
            WHEN NEW.status = 'running' BEGIN
                SELECT RAISE(ABORT, 'synthetic task write failure');
            END;
            """)
    before = start_state(database)
    with pytest.raises(sqlite3.IntegrityError, match="synthetic task write failure"):
        client.app.state.confirm_start(Account("demo-a", "group-a"), **request)
    assert start_state(database) == before


def test_start_stops_if_durable_evidence_cannot_be_read(
    client, database, admitted_start, monkeypatch
):
    _, _, request = admitted_start
    before = start_state(database)
    connect = SubmissionStore._connect

    def authorize(operation, table, *_):
        if operation == sqlite3.SQLITE_READ and table == "simulated_start_events":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def connect_without_evidence(store):
        db = connect(store)
        db.set_authorizer(authorize)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(SubmissionStore, "_connect", connect_without_evidence)
        assert client.app.state.confirm_start(Account("demo-a", "group-a"), **request) == (
            StartBlocked("execution_unverified")
        )
    leases, events, tasks, version = before
    assert start_state(database) == ([(*leases[0][:-1], 1)], events, tasks, version + 1)


def test_busy_start_rereads_expiry_after_acquiring_write_lock(
    client, database, admitted_start, monkeypatch
):
    _, observation, request = admitted_start
    connect = sqlite3.connect
    writers = []
    expiring = False

    with closing(connect(database, autocommit=True)) as blocker:
        blocker.execute("BEGIN IMMEDIATE")

        class ContendedStart(sqlite3.Connection):
            def execute(self, sql, parameters=()):
                nonlocal expiring
                try:
                    return super().execute(sql, parameters)
                except sqlite3.OperationalError as error:
                    assert sql == "BEGIN IMMEDIATE"
                    assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    blocker.execute("ROLLBACK")
                    expiring = True
                    try:
                        client.app.state.observations.advance_clock(observation.deadline)
                    finally:
                        expiring = False
                    raise

        def connect_with_fault(*args, **kwargs):
            if expiring:
                return connect(*args, **kwargs)
            writer = connect(*args, **(kwargs | {"timeout": 0, "factory": ContendedStart}))
            writers.append(writer)
            return writer

        before = start_state(database)
        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", connect_with_fault)
            result = client.app.state.confirm_start(Account("demo-a", "group-a"), **request)

    failed, retried = writers
    assert failed is not retried
    assert result == StartBlocked("observation_blocked")
    assert start_state(database) == (*before[:3], before[3] + 1)


def test_start_checks_clock_at_deadline_even_if_expiry_marker_is_missing(
    client, database, admitted_start
):
    _, observation, request = admitted_start
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE gpu_admission_state SET clock = ? WHERE id = 1", (observation.deadline,))
    admission, version = committed_admission(database)
    before = start_state(database)
    assert admission.waiting_reason == "waiting_dispatch"

    result = client.app.state.confirm_start(Account("demo-a", "group-a"), **request)

    expired, expired_version = committed_admission(database)
    assert result == StartBlocked("observation_blocked")
    assert expired.waiting_reason == "gpu_observation_expired" and not expired.candidate_uuids
    assert expired.admission_generation == admission.admission_generation + 1
    assert expired_version == version + 1
    assert start_state(database) == (*before[:3], expired_version)


def test_story_2_2_database_adds_start_events_without_updating_old_claim(
    database, admitted_start
):
    _, _, request = admitted_start
    before = start_state(database)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DROP TABLE simulated_start_events")

    store = SubmissionStore(database)
    observations = store.initialize()
    assert observations.publish(observations.begin_collection(), {GPU_1: "idle", GPU_2: "idle"})
    leases, events, tasks, _ = before
    retained = ([(*leases[0][:-1], 1)], events, tasks)
    assert start_state(database)[:3] == retained
    assert store.confirm_start(Account("demo-a", "group-a"), **request) == StartBlocked(
        "reconciliation_pending"
    )
    assert start_state(database)[:3] == retained


def test_two_simulated_cards_start_only_their_matching_tasks(client, database):
    earlier = api_submit(client, login(client))
    later = api_submit(client, login(client, "demo-b"))
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    claim_one, claim_two = (client.app.state.claim_head() for _ in range(2))
    assert isinstance(claim_one, ClaimedLease) and isinstance(claim_two, ClaimedLease)
    assert (claim_one.task_id, claim_one.gpu_uuid) == (earlier["task_id"], GPU_1)
    assert (claim_two.task_id, claim_two.gpu_uuid) == (later["task_id"], GPU_2)
    start = client.app.state.confirm_start
    before = start_state(database)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first, replay, second = (
            pool.submit(start, account, task_id=claim.task_id,
                        claim_id=claim.claim_id, gpu_uuid=claim.gpu_uuid)
            for claim, account in (
                (claim_one, Account("demo-a", "group-a")),
                (claim_one, Account("demo-a", "group-a")),
                (claim_two, Account("demo-b", "group-b")),
            )
        )
        assert isinstance(first.result(), StartConfirmed)
        assert first.result() == replay.result()
        assert isinstance(second.result(), StartConfirmed)

    leases, events, tasks, version = start_state(database)
    assert {(row[0], row[1], row[2]) for row in events} == {
        (claim_one.task_id, claim_one.claim_id, GPU_1),
        (claim_two.task_id, claim_two.claim_id, GPU_2),
    }
    assert [row[:7] for row in leases] == [row[:7] for row in before[0]]
    assert tasks == [(claim_one.task_id, "running"), (claim_two.task_id, "running")]
    assert version == before[3] + 2

    report = EndReport(claim_one.task_id, claim_one.claim_id, GPU_1, "completed", True, True)
    ended = client.app.state.report_end(Account("demo-a", "group-a"), report)
    assert isinstance(ended, EndConfirmed)
    remaining, same_starts, after_tasks, _ = start_state(database)
    assert remaining[1] == leases[1] and same_starts == events
    assert after_tasks == [(claim_one.task_id, "completed"), (claim_two.task_id, "running")]


@pytest.mark.parametrize("lose_reply", [False, True], ids=["acknowledged", "lost_after_commit"])
def test_single_available_gpu_keeps_global_fifo_with_concurrent_claims(
    client, database, monkeypatch, lose_reply
):
    headers = login(client)
    body = payload(memory_gib=None)
    earlier = client.post("/api/submissions", json=body, headers=headers).json()
    other = login(client, "demo-b")
    later = api_submit(client, other)
    claim = client.app.state.claim_head
    publish(client, {GPU_1: "busy", GPU_2: "busy"})
    assert claim() == ClaimBlocked("gpu_busy")
    assert history(database) == []

    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    admission, version = committed_admission(database)
    first = SubmissionStore(database)
    second = SubmissionStore(database)
    committing = Event()
    contended = Event()
    resume = Event()
    retry_allowed = Event()
    reply_lost = Event()

    class PausedWriter(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            if sql == "COMMIT":
                committing.set()
                assert resume.wait(timeout=10)
            cursor = super().execute(sql, parameters)
            if sql == "COMMIT" and lose_reply and not reply_lost.is_set():
                # SQLite 已经提交。关闭写连接，迫使领取者按原 ID 核对回执。
                self.close()
                reply_lost.set()
                retry_allowed.set()
                raise sqlite3.OperationalError("synthetic lost claim reply")
            return cursor

    class ContendingWriter(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            try:
                return super().execute(sql, parameters)
            except sqlite3.OperationalError as error:
                assert sql == "BEGIN IMMEDIATE"
                assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                contended.set()
                assert retry_allowed.wait(timeout=10)
                raise

    def create_writer(connection_type):
        db = sqlite3.connect(database, timeout=10, autocommit=True, factory=connection_type)
        db.execute("PRAGMA synchronous = FULL")
        db.execute("PRAGMA foreign_keys = ON")
        # Inject immediate contention only after connection setup completes.
        db.execute("PRAGMA busy_timeout = 0")
        return db

    monkeypatch.setattr(first, "_connect", lambda: create_writer(PausedWriter))
    monkeypatch.setattr(second, "_connect", lambda: create_writer(ContendingWriter))

    def leading_claim():
        try:
            return first.claim_head()
        finally:
            retry_allowed.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        leading = pool.submit(leading_claim)
        try:
            assert committing.wait(timeout=10)
            following = pool.submit(second.claim_head)
            assert contended.wait(timeout=10)
            with closing(sqlite3.connect(database, autocommit=True)) as reader:
                reader.execute("PRAGMA query_only = ON")
                reader.execute("BEGIN")
                assert reader.execute("SELECT snapshot_version FROM queue_state").fetchone() == (
                    version,
                )
                tasks = reader.execute("""
                    SELECT task_id, status FROM tasks ORDER BY enqueue_seq
                    """).fetchall()
                assert tasks == [(earlier["task_id"], "queued"), (later["task_id"], "queued")]
                assert reader.execute("SELECT count(*) FROM gpu_leases").fetchone() == (0,)
        finally:
            resume.set()
        admitted = leading.result(timeout=10)
        assert following.result(timeout=10) == ClaimBlocked("gpu_busy")
    assert reply_lost.is_set() == lose_reply
    assert first.claim_head() == second.claim_head() == ClaimBlocked("gpu_busy")
    assert isinstance(admitted, ClaimedLease)
    assert (admitted.task_id, admitted.gpu_uuid) == (earlier["task_id"], GPU_1)
    assert admitted.admission_generation == admission.admission_generation
    assert admitted.acquired_version == version + 1
    row, = history(database)
    assert row[:6] == (
        admitted.claim_id, earlier["task_id"], GPU_1, admission.admission_generation,
        version + 1, None,
    )

    later_version, task = owner_task(client, other, later["task_id"])
    assert later_version == admitted.acquired_version
    assert task["status"] == "queued"
    assert (task["queue_position"], task["waiting_reason"]) == (1, "gpu_busy")
    denied = client.get(f"/api/tasks/{earlier['task_id']}", headers=other)
    assert denied.status_code == 404 and admitted.claim_id not in denied.text
    assert client.post("/api/dispatch", headers=other).status_code == 404

    headers = login(client)
    owner_version, task = owner_task(client, headers, earlier["task_id"])
    assert owner_version == admitted.acquired_version
    assert task["status"] == "admitted"
    assert (task["queue_position"], task["waiting_reason"]) == (None, None)
    assert "gpu_uuid" not in task and "claim_id" not in task
    receipt_path = f"/api/submissions/{body['submission_key']}"
    assert client.get(receipt_path, headers=headers).json() == earlier
    assert client.post("/api/submissions", json=body, headers=headers).json() == earlier
    assert earlier["memory_gib"] is None

    start = client.app.state.confirm_start
    identity = Account("demo-a", "group-a")
    request = dict(task_id=admitted.task_id, claim_id=admitted.claim_id, gpu_uuid=GPU_1)
    confirmed = start(identity, **request)
    assert isinstance(confirmed, StartConfirmed)
    assert start(identity, **request) == confirmed
    assert start(
        Account("demo-b", "group-b"), **(request | {"task_id": later["task_id"]})
    ) == StartBlocked("claim_mismatch")
    assert claim() == ClaimBlocked("gpu_busy")
    leases, events, tasks, started_version = start_state(database)
    assert [lease[:7] for lease in leases] == [row[:7]]
    assert [event[:3] for event in events] == [(earlier["task_id"], admitted.claim_id, GPU_1)]
    assert tasks == [(earlier["task_id"], "running"), (later["task_id"], "queued")]
    assert started_version == admitted.acquired_version + 1


@pytest.mark.parametrize(
    ("reports", "reason"),
    [
        (None, "gpu_monitoring_failed"),
        ({GPU_1: "idle"}, "gpu_monitoring_failed"),
        ({GPU_1: "idle", GPU_2: "unknown"}, "gpu_visibility_unknown"),
        ("expired", "gpu_observation_expired"),
    ],
)
def test_claim_uses_only_latest_valid_snapshot(client, database, reports, reason):
    headers = login(client)
    task = api_submit(client, headers)
    claim = client.app.state.claim_head
    token = publish(client, {GPU_1: "idle", GPU_2: "busy"})
    if reports == "expired":
        client.app.state.observations.advance_clock(token.deadline)
    else:
        publish(client, reports)
    before = committed_admission(database)
    assert claim() == ClaimBlocked(reason)
    assert history(database) == [] and committed_admission(database) == before
    assert owner_task(client, headers, task["task_id"])[1]["waiting_reason"] == reason

    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    current, version = committed_admission(database)
    assert current.candidate_uuids == (GPU_2,)
    admitted = claim()
    assert isinstance(admitted, ClaimedLease)
    assert (admitted.task_id, admitted.gpu_uuid, admitted.admission_generation) == (
        task["task_id"], GPU_2, current.admission_generation,
    )
    assert admitted.acquired_version == version + 1
    assert claim() == ClaimBlocked("queue_empty")
    saved, = history(database)
    assert saved[:6] == (
        admitted.claim_id, task["task_id"], GPU_2, current.admission_generation,
        version + 1, None,
    )


@pytest.mark.parametrize("invalidated_by", ["external", "generation", "pending"])
def test_earlier_requeue_eligibility_blocks_later_claim(
    client, database, monkeypatch, invalidated_by
):
    earlier = api_submit(client, login(client))
    headers = login(client, "demo-b")
    later = api_submit(client, headers)
    claim = client.app.state.claim_head
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    first = claim()
    assert isinstance(first, ClaimedLease) and first.gpu_uuid == GPU_1
    admission, version = committed_admission(database)
    if invalidated_by == "external":
        publish(client, {GPU_1: "busy", GPU_2: "idle"})
        revoked, new_version = committed_admission(database)
        assert revoked.admission_generation == admission.admission_generation
        assert new_version == version + 1
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        assert committed_admission(database)[1] == new_version
    elif invalidated_by == "generation":
        publish(client, None)
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        current, _ = committed_admission(database)
        assert current.admission_generation > admission.admission_generation
    else:
        # 用持久状态模拟后续 Story 的待核对记录，观测代际保持有效。
        with closing(sqlite3.connect(database, autocommit=True)) as db:
            db.executescript("""
                BEGIN IMMEDIATE;
                UPDATE gpu_leases SET reconciliation_pending = 1;
                UPDATE queue_state SET snapshot_version = snapshot_version + 1;
                COMMIT;
                """)

    retained, = history(database)
    assert retained[5] is None
    assert retained[6] == (invalidated_by == "external")
    assert retained[9] == (invalidated_by == "pending")
    statements = []
    connect = SubmissionStore._connect

    def trace_claim(store):
        db = connect(store)
        db.set_trace_callback(statements.append)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(SubmissionStore, "_connect", trace_claim)
        assert claim() == ClaimBlocked("requeue_required")
    begin, head_read, evidence_read, committed = (
        statements.index("BEGIN IMMEDIATE"),
        next(i for i, sql in enumerate(statements) if "ORDER BY enqueue_seq LIMIT 1" in sql),
        next(i for i, sql in enumerate(statements) if "lease_start_facts" in sql),
        statements.index("COMMIT"),
    )
    assert begin < head_read < evidence_read < committed
    assert history(database) == [retained]
    version, waiting = owner_task(client, headers, later["task_id"])
    assert version == committed_admission(database)[1]
    assert (waiting["queue_position"], waiting["waiting_reason"]) == (1, "requeue_required")
    assert earlier["task_id"] not in str(waiting) and first.claim_id not in str(waiting)


@pytest.mark.parametrize(
    ("confirmed", "evidence"), [(0, "unknown"), (0, "started"), (1, "not_started")]
)
def test_uncertain_or_confirmed_execution_keeps_original_card(
    client, database, confirmed, evidence
):
    earlier = api_submit(client, login(client))
    headers = login(client, "demo-b")
    later = api_submit(client, headers)
    claim = client.app.state.claim_head
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    original = claim()
    assert isinstance(original, ClaimedLease)
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("""
            UPDATE gpu_leases SET start_confirmed = ?, execution_evidence = ?,
                reconciliation_pending = 1 WHERE claim_id = ?
            """, (confirmed, evidence, original.claim_id))

    # 换卡前后观测层均有候选卡，页面原因因扣除平台租约而变化。
    before, version = committed_admission(database)
    assert before.waiting_reason == "waiting_dispatch"
    assert owner_task(client, headers, later["task_id"])[1]["waiting_reason"] == "gpu_busy"
    publish(client, {GPU_1: "busy", GPU_2: "idle"})
    after, new_version = committed_admission(database)
    assert after.waiting_reason == before.waiting_reason
    assert new_version == version + 1
    assert owner_task(client, headers, later["task_id"])[1]["waiting_reason"] == "waiting_dispatch"
    second = claim()
    assert isinstance(second, ClaimedLease)
    first, current = history(database)
    assert first[:7] == (
        original.claim_id, earlier["task_id"], GPU_1, original.admission_generation,
        original.acquired_version, None, int(not confirmed),
    )
    assert current[:3] == (second.claim_id, later["task_id"], GPU_2)


def test_legacy_database_migrates_without_changing_queue_or_receipt(database):
    with TestClient(create_app(database), base_url=BASE_URL) as old:
        headers = login(old)
        body = payload(memory_gib=None)
        earlier = old.post("/api/submissions", json=body, headers=headers).json()
        later = api_submit(old, login(old, "demo-b"))
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("DROP TABLE gpu_leases")
        db.execute("UPDATE queue_state SET snapshot_version = 9007199254740993")

    with TestClient(create_app(database), base_url=BASE_URL) as migrated:
        headers = login(migrated)
        assert history(database) == []
        receipt_path = f"/api/submissions/{body['submission_key']}"
        assert migrated.get(receipt_path, headers=headers).json() == earlier
        version, task = owner_task(migrated, headers, earlier["task_id"])
        assert version == 9007199254740993 and task["enqueue_seq"] == "1"
        publish(migrated, {GPU_1: "busy", GPU_2: "idle"})
        admitted = migrated.app.state.claim_head()
        assert isinstance(admitted, ClaimedLease) and admitted.task_id == earlier["task_id"]
        assert admitted.acquired_version == 9007199254740995
        _, task = owner_task(migrated, login(migrated, "demo-b"), later["task_id"])
        assert (task["enqueue_seq"], task["queue_position"]) == ("2", 1)

    with TestClient(create_app(database), base_url=BASE_URL) as restarted:
        saved, = history(database)
        assert saved[:6] == (
            admitted.claim_id, earlier["task_id"], GPU_2, admitted.admission_generation,
            admitted.acquired_version, None,
        )
        assert restarted.app.state.claim_head() == ClaimBlocked("gpu_monitoring_failed")


@pytest.mark.parametrize(
    ("trigger_outcome", "error"),
    [("ABORT, 'synthetic admission failure'", "synthetic admission failure"),
     ("IGNORE", "领取时未能同时写入任务状态和租约")],
)
def test_claim_rollback_keeps_task_lease_and_version_atomic(
    client, database, trigger_outcome, error
):
    headers = login(client)
    task = api_submit(client, headers)
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    before = owner_task(client, headers, task["task_id"])
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute(f"""
            CREATE TRIGGER reject_admission BEFORE UPDATE OF status ON tasks
            WHEN NEW.status = 'admitted'
            BEGIN SELECT RAISE({trigger_outcome}); END
            """)
        with pytest.raises(sqlite3.IntegrityError, match=error):
            client.app.state.claim_head()
        assert history(database) == []
        assert owner_task(client, headers, task["task_id"]) == before
        db.execute("DROP TRIGGER reject_admission")

    admitted = client.app.state.claim_head()
    assert isinstance(admitted, ClaimedLease)
    assert admitted.acquired_version == before[0] + 1


def test_external_revocation_rolls_back_with_observation_and_visible_reason(client, database):
    earlier = api_submit(client, login(client))
    headers = login(client, "demo-b")
    later = api_submit(client, headers)
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    claim = client.app.state.claim_head()
    assert isinstance(claim, ClaimedLease) and claim.task_id == earlier["task_id"]
    publisher = client.app.state.observations
    token = publisher.begin_collection()
    before = committed_admission(database), history(database)
    with closing(sqlite3.connect(database, autocommit=True)) as db:
        db.execute("""
            CREATE TRIGGER reject_version BEFORE UPDATE OF snapshot_version ON queue_state
            BEGIN SELECT RAISE(ABORT, 'synthetic version failure'); END
            """)
        with pytest.raises(sqlite3.IntegrityError, match="synthetic version failure"):
            publisher.publish(token, {GPU_1: "busy", GPU_2: "idle"})
        assert (committed_admission(database), history(database)) == before
        _, waiting = owner_task(client, headers, later["task_id"])
        assert waiting["waiting_reason"] == "waiting_dispatch"
        db.execute("DROP TRIGGER reject_version")

    assert publisher.publish(token, {GPU_1: "busy", GPU_2: "idle"})
    assert history(database)[0][5:7] == (None, 1)
    assert client.app.state.claim_head() == ClaimBlocked("requeue_required")


def test_busy_claim_reopens_writer_and_reloads_available_card(client, database, monkeypatch):
    task = api_submit(client, login(client))
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    connect = sqlite3.connect
    starts = []
    publishing = False

    with closing(connect(database, autocommit=True)) as blocker:
        blocker.execute("BEGIN IMMEDIATE")

        class ContendedClaim(sqlite3.Connection):
            def execute(self, sql, parameters=()):
                nonlocal publishing
                if sql == "BEGIN IMMEDIATE" and not publishing:
                    starts.append(self)
                try:
                    return super().execute(sql, parameters)
                except sqlite3.OperationalError as error:
                    assert sql == "BEGIN IMMEDIATE"
                    assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    blocker.execute("ROLLBACK")
                    publishing = True
                    try:
                        publish(client, {GPU_1: "busy", GPU_2: "idle"})
                    finally:
                        publishing = False
                    raise

        def connect_with_lock(*args, **kwargs):
            return connect(*args, **(kwargs | {"timeout": 0, "factory": ContendedClaim}))

        with monkeypatch.context() as patch:
            patch.setattr(sqlite3, "connect", connect_with_lock)
            admitted = client.app.state.claim_head()

    failed, restarted = starts
    assert failed is not restarted
    with pytest.raises(sqlite3.ProgrammingError):
        failed.execute("SELECT 1")
    assert isinstance(admitted, ClaimedLease)
    assert (admitted.task_id, admitted.gpu_uuid) == (task["task_id"], GPU_2)
    assert len(history(database)) == 1


@pytest.mark.parametrize("fault", ["committed", "other_claim", "read_unavailable"])
def test_uncertain_claim_checks_exact_attempt_in_new_readonly_connection(
    client, database, monkeypatch, fault
):
    earlier = api_submit(client, login(client))
    later = api_submit(client, login(client, "demo-b"))
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    connect = sqlite3.connect
    failed_writer = None
    readonly = []
    attempted_ids = []
    competing = []

    class LostClaimReply(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            if "INSERT INTO gpu_leases" in sql:
                attempted_ids.append(parameters[0])
            if sql != "COMMIT":
                return super().execute(sql, parameters)
            if fault == "other_claim":
                self.close()
            else:
                super().execute(sql, parameters)
            if fault != "read_unavailable":
                competing.append(SubmissionStore(database).claim_head())
            error = sqlite3.OperationalError("synthetic lost claim reply")
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise error

    def faulting_connect(*args, **kwargs):
        nonlocal failed_writer
        if kwargs.get("uri"):
            assert args[0].endswith("?mode=ro")
            with pytest.raises(sqlite3.ProgrammingError):
                failed_writer.execute("SELECT 1")
            readonly.append(args[0])
            if fault == "read_unavailable":
                raise sqlite3.OperationalError("synthetic read failure")
        if failed_writer is None:
            failed_writer = connect(*args, **kwargs, factory=LostClaimReply)
            return failed_writer
        return connect(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", faulting_connect)
        if fault == "committed":
            admitted = client.app.state.claim_head()
            assert isinstance(admitted, ClaimedLease)
            assert admitted.claim_id == attempted_ids[0] and admitted.task_id == earlier["task_id"]
        else:
            with pytest.raises(ClaimCommitUnknown) as unknown:
                client.app.state.claim_head()
            assert unknown.value.claim_id == attempted_ids[0]

    assert len(readonly) == len(attempted_ids) == 1
    rows = history(database)
    assert rows[0][1] == earlier["task_id"]
    if fault == "committed":
        assert len(rows) == 2 and competing[0].task_id == later["task_id"]
        assert rows[0][0] == admitted.claim_id
    elif fault == "other_claim":
        assert len(rows) == 1 and competing[0].task_id == earlier["task_id"]
        assert rows[0][0] == competing[0].claim_id != attempted_ids[0]
    else:
        assert len(rows) == 1 and rows[0][0] == attempted_ids[0]


def test_history_preserves_disjoint_intervals_and_unique_current_leases(client, database):
    earlier = api_submit(client, login(client))
    later = api_submit(client, login(client, "demo-b"))
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    first = client.app.state.claim_head()
    assert isinstance(first, ClaimedLease)

    with closing(sqlite3.connect(database, autocommit=True)) as db:
        duplicate = """
            INSERT INTO gpu_leases (claim_id, task_id, gpu_uuid, admission_generation,
                                    acquired_version) VALUES (?, ?, ?, ?, ?)
            """
        for task_id, gpu_uuid, field in [
            (later["task_id"], GPU_1, "gpu_uuid"), (earlier["task_id"], GPU_2, "task_id"),
        ]:
            with pytest.raises(sqlite3.IntegrityError, match=field):
                db.execute(duplicate, (
                    str(uuid4()), task_id, gpu_uuid, first.admission_generation,
                    first.acquired_version + 1,
                ))
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute("UPDATE gpu_leases SET released_version = acquired_version")

        # 构造后续 Story 释放后的持久事实，验证历史行不会挡住同卡或同任务的新领取。
        db.execute("BEGIN IMMEDIATE")
        released = db.execute("""
            UPDATE queue_state SET snapshot_version = snapshot_version + 1
            WHERE id = 1 RETURNING snapshot_version
            """).fetchone()[0]
        db.execute("UPDATE gpu_leases SET released_version = ? WHERE claim_id = ?", (
            released, first.claim_id,
        ))
        db.execute("UPDATE tasks SET status = 'queued' WHERE task_id = ?", (earlier["task_id"],))
        db.execute("COMMIT")

        second = client.app.state.claim_head()
        assert isinstance(second, ClaimedLease)
        assert second.claim_id != first.claim_id
        assert (second.gpu_uuid, second.task_id) == (first.gpu_uuid, first.task_id)
        overlaps = db.execute("""
            SELECT count(*) FROM gpu_leases AS first JOIN gpu_leases AS second
              ON (first.gpu_uuid = second.gpu_uuid OR first.task_id = second.task_id)
             AND first.acquired_version < second.acquired_version
            WHERE first.released_version IS NULL OR first.released_version > second.acquired_version
            """).fetchone()[0]
        assert overlaps == 0
    previous, current = history(database)
    assert previous[4:6] == (first.acquired_version, released)
    assert current[4:6] == (released + 1, None)


def end_state(db, task_id):
    return db.execute("""
        SELECT t.status, r.outcome, l.released_version, q.snapshot_version,
               (SELECT count(*) FROM simulated_start_events s WHERE s.task_id=t.task_id),
               t.name, t.command, t.memory_gib
        FROM tasks t JOIN gpu_leases l USING (task_id)
        LEFT JOIN simulated_results r USING (task_id) CROSS JOIN queue_state q
        WHERE t.task_id = ?
        """, (task_id,)).fetchone()


@pytest.mark.parametrize("outcome", ["completed", "oom", "failed"])
def test_end_is_atomic_and_original_gpu_handoff(client, database, monkeypatch, outcome):
    owner = Account("demo-a", "group-a")
    headers = login(client)
    task = api_submit(client, headers, command="simulate --batch 64", memory_gib="7")
    task_id = task["task_id"]
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    lease = client.app.state.claim_head()
    assert isinstance(lease, ClaimedLease) and lease.gpu_uuid == GPU_1
    args = dict(task_id=task_id, claim_id=lease.claim_id, gpu_uuid=GPU_1)
    assert isinstance(client.app.state.confirm_start(owner, **args), StartConfirmed)
    _, running = owner_task(client, headers, task_id)
    assert running["status"] == "running"
    next_task = api_submit(client, login(client, "demo-b"))
    headers = login(client)
    assert client.app.state.claim_head() == ClaimBlocked("gpu_busy")
    report = EndReport(**args, outcome=outcome, execution_ended=True, gpu_use_ended=True)
    finish = client.app.state.report_end
    connect = sqlite3.connect
    before_commit = []

    class ObserveCommit(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            if sql == "COMMIT":
                with closing(connect(database)) as observer:
                    before_commit.append(end_state(observer, task_id))
            return super().execute(sql, parameters)

    with closing(connect(database)) as observer:
        before = end_state(observer, task_id)
        with monkeypatch.context() as patch:
            patch.setattr(
                sqlite3, "connect", lambda *a, **kw: connect(*a, **kw, factory=ObserveCommit)
            )
            result = finish(owner, report)
        assert before_commit == [before]
        assert before[:3] == ("running", None, None)
        after = end_state(observer, task_id)
        status = "completed" if outcome == "completed" else "failed"
        assert after == (status, outcome, before[3] + 1, before[3] + 1, 1, *before[5:])
        assert after[5:] == ("合成任务", "simulate --batch 64", "7")
        assert result == EndConfirmed(**args, outcome=outcome, released_version=after[2])
        assert finish(owner, report) == result
        assert end_state(observer, task_id) == after
    version, visible = owner_task(client, headers, task_id)
    assert (version, visible["status"]) == (after[2], status)
    if outcome == "oom":
        assert visible["failure_reason"] == "oom"
    else:
        assert "failure_reason" not in visible
    assert client.delete("/api/session", headers=headers).status_code == 204
    assert client.get(f"/api/tasks/{task_id}").status_code == 401
    for other in ("demo-a-peer", "demo-b"):
        other_headers = login(client, other)
        assert client.get(f"/api/tasks/{task_id}", headers=other_headers).status_code == 404
        visible_tasks = client.get("/api/tasks", headers=other_headers).json()["tasks"]
        assert all(t["task_id"] != task_id for t in visible_tasks)

    publish(client, {GPU_1: "busy", GPU_2: "busy"})
    assert client.app.state.claim_head() == ClaimBlocked("gpu_busy")
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    next_lease = client.app.state.claim_head()
    assert (next_lease.task_id, next_lease.gpu_uuid) == (next_task["task_id"], GPU_1)
    intervals = history(database)
    assert len(intervals) == 2
    assert intervals[0][5] == result.released_version < next_lease.acquired_version
    assert intervals[1][5] is None
    assert finish(owner, report) == result
    assert history(database) == intervals
    if outcome == "oom":
        with TestClient(create_app(database), base_url=BASE_URL) as restarted:
            assert restarted.app.state.report_end(owner, report) == result
            _, saved = owner_task(restarted, login(restarted), task_id)
            assert (saved["status"], saved["failure_reason"]) == ("failed", "oom")
            assert history(database) == [intervals[0], (*intervals[1][:-1], 1)]


@pytest.mark.parametrize("change", [
    "no_start", "wrong_claim", "wrong_gpu", "wrong_task", "wrong_owner", "still_running",
    "can_use_gpu", "unknown_result", "missing_start_event", "hidden_start",
])
def test_unverified_end_preserves_original_gpu(client, database, admitted_start, change):
    _, _, args = admitted_start
    owner = Account("demo-a", "group-a")
    if change != "no_start":
        assert isinstance(client.app.state.confirm_start(owner, **args), StartConfirmed)
    report = EndReport(**args, outcome="completed", execution_ended=True, gpu_use_ended=True)
    if change == "hidden_start":
        client.app.state.set_start_evidence_visible(args["claim_id"], False)
    if change == "missing_start_event":
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("DELETE FROM simulated_start_events")
    changes = {
        "wrong_claim": dict(claim_id=str(uuid4())), "wrong_gpu": dict(gpu_uuid=GPU_2),
        "wrong_task": dict(task_id=str(uuid4())), "still_running": dict(execution_ended=False),
        "can_use_gpu": dict(gpu_use_ended=False), "unknown_result": dict(outcome="unknown"),
    }
    if change == "wrong_owner":
        owner = Account("demo-a-peer", "group-a")
    before = start_state(database)
    result = client.app.state.report_end(owner, replace(report, **changes.get(change, {})))
    assert isinstance(result, EndBlocked)
    assert start_state(database) == before
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT count(*) FROM simulated_results").fetchone() == (0,)


@pytest.mark.parametrize(("committed", "read_error"), [(False, False), (True, False), (True, True)])
def test_lost_end_reply_reconciles_without_releasing_again(
    client, database, admitted_start, monkeypatch, committed, read_error
):
    _, _, args = admitted_start
    owner = Account("demo-a", "group-a")
    client.app.state.confirm_start(owner, **args)
    report = EndReport(**args, outcome="oom", execution_ended=True, gpu_use_ended=True)
    finish = client.app.state.report_end
    connect = sqlite3.connect
    writes = []

    class LostEndReply(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            if sql != "COMMIT":
                return super().execute(sql, parameters)
            if committed:
                super().execute(sql)
            self.close()
            raise sqlite3.OperationalError("synthetic lost reply")

    def faulting_connect(*args, **kwargs):
        if kwargs.get("uri"):
            assert args[0].endswith("?mode=ro")
            if read_error:
                raise sqlite3.OperationalError("synthetic unavailable snapshot")
            return connect(*args, **kwargs)
        writes.append(1)
        return connect(*args, **kwargs, factory=LostEndReply)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", faulting_connect)
        if committed and not read_error:
            original = finish(owner, report)
            assert isinstance(original, EndConfirmed)
        else:
            with pytest.raises(EndCommitUnknown):
                finish(owner, report)
    assert writes == [1]
    if not committed:
        with closing(connect(database)) as db:
            assert end_state(db, report.task_id)[:3] == ("running", None, None)
    with ThreadPoolExecutor(2) as pool:
        first, replay = pool.map(lambda _: finish(owner, report), range(2))
    assert isinstance(first, EndConfirmed) and first == replay
    assert finish(owner, replace(report, outcome="completed")) == EndBlocked("conflict")
    with closing(connect(database)) as db:
        assert end_state(db, report.task_id)[:5] == (
            "failed", "oom", first.released_version, first.released_version, 1,
        )


def test_release_write_failure_rolls_back_terminal_result(client, database, admitted_start):
    _, _, args = admitted_start
    owner = Account("demo-a", "group-a")
    client.app.state.confirm_start(owner, **args)
    report = EndReport(**args, outcome="completed", execution_ended=True, gpu_use_ended=True)
    with closing(sqlite3.connect(database)) as observer:
        before = end_state(observer, report.task_id)
        observer.execute("""
            CREATE TRIGGER refuse_release BEFORE UPDATE OF released_version ON gpu_leases
            BEGIN SELECT RAISE(ABORT, 'synthetic release failure'); END
            """)
        with pytest.raises(sqlite3.IntegrityError, match="synthetic release failure"):
            client.app.state.report_end(owner, report)
        assert end_state(observer, report.task_id) == before


@pytest.mark.parametrize("outcome", ["completed", "failed"])
def test_past_cutoff_cancellation_preserves_execution_until_result(
    client, database, admitted_start, outcome
):
    from test_cancellations import history as all_history

    headers, _, request = admitted_start
    owner = Account("demo-a", "group-a")
    started = client.app.state.confirm_start(owner, **request)
    key = uuid4()
    path = f"/api/tasks/{request['task_id']}/cancellations/{key}"
    before = all_history(database)
    receipt = client.post(path, headers=headers).json()
    assert (receipt["state"], receipt["reason"]) == ("ineligible", "past_cutoff")
    after = all_history(database)
    assert after["gpu_leases"] == before["gpu_leases"]
    assert after["simulated_start_events"] == before["simulated_start_events"]
    assert client.app.state.confirm_start(owner, **request) == started
    result = client.app.state.report_end(owner, EndReport(
        **request, outcome=outcome, execution_ended=True, gpu_use_ended=True
    ))
    assert isinstance(result, EndConfirmed)
    ended = all_history(database)
    assert ended["cancellation_requests"] == after["cancellation_requests"]
    assert ended["gpu_leases"][0][5] == result.released_version
    assert client.post(path, headers=headers).json()["reason"] == "past_cutoff"
    assert all_history(database) == ended

    fresh_path = f"/api/tasks/{request['task_id']}/cancellations/{uuid4()}"
    fresh = client.post(fresh_path, headers=headers).json()
    assert (fresh["state"], fresh["reason"]) == ("ineligible", "past_cutoff")
    after_fresh = all_history(database)
    for table in ("tasks", "gpu_leases", "simulated_start_events", "simulated_results"):
        assert after_fresh[table] == ended[table]
    assert client.post(fresh_path, headers=headers).json() == fresh
    assert all_history(database) == after_fresh

@pytest.mark.parametrize("timeout_first", [False, True], ids=["A2-start-retry", "A1-timeouts"])
def test_unknown_start_retains_original_card(client, database, monkeypatch, timeout_first):
    from threading import local

    from labqueue.start_facts import HEARTBEAT_TIMEOUT, LEASE_TIMEOUT

    owner = Account("demo-a", "group-a")
    headers = login(client)
    a, b = [api_submit(client, headers)["task_id"] for _ in range(2)]
    publish(client, {GPU_1: "idle", GPU_2: "busy"})
    lease = client.app.state.claim_head()
    args = dict(task_id=a, claim_id=lease.claim_id, gpu_uuid=GPU_1)
    store = client.app.state.confirm_start.__self__
    store.set_start_evidence_visible(lease.claim_id, False)
    original, events, tasks, version = start_state(database)
    clock = client.app.state.observations.advance_clock
    if timeout_first:
        clock(HEARTBEAT_TIMEOUT)
        assert start_state(database) == ([(*original[0][:-1], 1)], events, tasks, version + 1)
        clock(LEASE_TIMEOUT)
        publish(client, None)
        publish(client, {GPU_1: "idle", GPU_2: "busy"})
    else:
        clock(HEARTBEAT_TIMEOUT - 1)
        assert start_state(database) == (original, events, tasks, version)
    # Suspend the cancelling/starting writer while the other real commands reach BEGIN.
    held, finish = Event(), Event()
    contenders = {name: Event() for name in (["claim", "start"] if timeout_first else ["claim"])}
    caller = local()
    connect = store._connect

    class Pause:
        def __init__(self):
            self.db = connect()

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            action = getattr(caller, "action", None)
            if sql == "BEGIN IMMEDIATE" and action in contenders:
                contenders[action].set()
            if "UPDATE gpu_leases SET reconciliation_pending=1" in sql and action == "first":
                held.set()
                assert finish.wait(10)
            return self.db.execute(sql, parameters)

    def run(action):
        caller.action = action
        if action == "claim":
            return store.claim_head()
        if action == "first" and timeout_first:
            from labqueue.cancellations import cancel
            return cancel(store, owner, a, str(uuid4()))
        return store.confirm_start(owner, **args)

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=3) as pool:
        patch.setattr(store, "_connect", Pause)
        first = pool.submit(run, "first")
        try:
            assert held.wait(10)
            later = [pool.submit(run, action) for action in contenders]
            assert all(event.wait(10) for event in contenders.values())
            assert history(database)[0][-1] == int(timeout_first)
        finally:
            finish.set()
        decision = first.result(10)
        if timeout_first:
            assert decision.reason == "start_unverified"
        else:
            assert decision == StartBlocked("execution_unverified")
        assert later[0].result(10) == ClaimBlocked("gpu_busy")
        if timeout_first:
            assert later[1].result(10) == StartBlocked("execution_unverified")
    assert start_state(database)[:3] == (
        [(*original[0][:-1], 1)], [], [(a, "admitted"), (b, "queued")]
    )
    with closing(sqlite3.connect(database)) as db:
        requests, = db.execute("SELECT count(*) FROM cancellation_requests").fetchone()
        assert requests == int(timeout_first)
        now, generation, available = db.execute(
            "SELECT clock, admission_generation, gpu_1_available FROM gpu_admission_state"
        ).fetchone()
        assert now == (LEASE_TIMEOUT if timeout_first else HEARTBEAT_TIMEOUT - 1)
        assert available == 1
        if timeout_first:
            assert generation > lease.admission_generation
        else:
            assert generation == lease.admission_generation

    before_recovery = recovery_state(database)
    assert before_recovery["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    assert client.app.state.recover_claim(**args) is None
    assert store.claim_head() == ClaimBlocked("gpu_busy")
    assert recovery_state(database) == before_recovery

@pytest.mark.parametrize("commit_start", [True, False])
def test_uncertain_start_readback_respects_visibility(client, database, admitted_start,
                                                      monkeypatch, commit_start):
    _, _, args = admitted_start
    store = client.app.state.confirm_start.__self__
    account = Account("demo-a", "group-a")
    connect = store._connect

    class LoseCommit:
        def __init__(self):
            self.db = connect()

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if sql != "COMMIT":
                return self.db.execute(sql, parameters)
            if commit_start:
                self.db.execute(sql)
            self.db.close()
            with closing(sqlite3.connect(database)) as other, other:
                other.execute("UPDATE simulated_claim_observations SET evidence_visible=0")
                other.execute("UPDATE queue_state SET snapshot_version=snapshot_version+1")
            raise sqlite3.OperationalError("uncertain start")

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", LoseCommit)
        with pytest.raises(StartCommitUnknown):
            store.confirm_start(account, **args)
    store.set_start_evidence_visible(args["claim_id"], True)
    assert store.confirm_start(account, **args) == StartBlocked("execution_unverified")
    assert store.claim_head() == ClaimBlocked("gpu_visibility_unknown")
    store.repair_retention()
    result = store.confirm_start(account, **args)
    assert isinstance(result, StartConfirmed) if commit_start else (
        result == StartBlocked("reconciliation_pending")
    )
    leases, events, _, _ = start_state(database)
    assert len(events) == int(commit_start)
    assert leases[0][5] is None and leases[0][-1] == 1


def test_timeout_protects_both_unknown_claims_before_first_write(client, database):
    from labqueue.start_facts import HEARTBEAT_TIMEOUT

    owner = Account("demo-a", "group-a")
    headers = login(client)
    for _ in range(2):
        api_submit(client, headers)
    publish(client, {GPU_1: "idle", GPU_2: "idle"})
    store = client.app.state.confirm_start.__self__
    claims = [store.claim_head(), store.claim_head()]
    starts = [dict(task_id=c.task_id, claim_id=c.claim_id, gpu_uuid=c.gpu_uuid) for c in claims]
    for claim in claims:
        store.set_start_evidence_visible(claim.claim_id, False)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""CREATE TRIGGER deny_first BEFORE UPDATE OF reconciliation_pending
                      ON gpu_leases BEGIN SELECT RAISE(ROLLBACK, 'first failed'); END""")
    with pytest.raises(sqlite3.Error, match="first failed"):
        client.app.state.observations.advance_clock(HEARTBEAT_TIMEOUT)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DROP TRIGGER deny_first")
    for claim in claims:
        store.set_start_evidence_visible(claim.claim_id, True)
    for args in starts:
        assert store.confirm_start(owner, **args) == StartBlocked("execution_unverified")
    store.repair_retention()
    assert [row[-1] for row in history(database)] == [1, 1]
    for args in starts:
        assert store.confirm_start(owner, **args) == StartBlocked("reconciliation_pending")
    assert start_state(database)[1] == []


@pytest.mark.parametrize("loss", [
    "hidden_after_expiry", "missing_at_lease_deadline", "hidden_before_lease_deadline",
])
def test_overdue_lease_loses_start_evidence(client, database, admitted_start, loss):
    from labqueue.start_facts import HEARTBEAT_TIMEOUT, LEASE_TIMEOUT

    _, _, args = admitted_start
    clock = client.app.state.observations.advance_clock
    clock(HEARTBEAT_TIMEOUT)
    assert history(database)[0][-1] == 0
    if loss == "hidden_after_expiry":
        clock(LEASE_TIMEOUT + 1)
        client.app.state.set_start_evidence_visible(args["claim_id"], False)
    elif loss == "missing_at_lease_deadline":
        with closing(sqlite3.connect(database)) as db, db:
            db.execute("DELETE FROM simulated_claim_observations")
        clock(LEASE_TIMEOUT)
    else:
        clock(HEARTBEAT_TIMEOUT + 1)
        client.app.state.set_start_evidence_visible(args["claim_id"], False)
        clock(LEASE_TIMEOUT - 1)
        assert history(database)[0][-1] == 0
        clock(LEASE_TIMEOUT)
    assert history(database)[0][-1] == 1
    client.app.state.set_start_evidence_visible(args["claim_id"], True)
    assert isinstance(client.app.state.confirm_start(Account("demo-a", "group-a"), **args),
                      StartBlocked)


def test_conflicting_second_start_for_same_claim_is_unknown(client, database, admitted_start):
    headers, _, args = admitted_start
    owner = Account("demo-a", "group-a")
    client.app.state.confirm_start(owner, **args)
    second = api_submit(client, headers)["task_id"]
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("""INSERT INTO simulated_start_events
                      SELECT ?, claim_id, gpu_uuid, execution_owner_id, started_at, snapshot_version
                      FROM simulated_start_events""", (second,))
    assert client.app.state.confirm_start(owner, **args) == StartBlocked("execution_unverified")
    state = start_state(database)
    assert state[0][0][-1] == 1
    report = EndReport(**args, outcome="completed", execution_ended=True, gpu_use_ended=True)
    assert isinstance(client.app.state.report_end(owner, report), EndBlocked)
    assert start_state(database) == state
    receipt = client.post(f"/api/tasks/{args['task_id']}/cancellations/{uuid4()}", headers=headers)
    assert receipt.json()["reason"] == "start_unverified"
    assert history(database) == state[0]


@pytest.mark.parametrize("legacy", [True, False])
def test_only_legacy_upgrade_backfills_claim_evidence(database, legacy):
    owner = Account("demo-a", "group-a")
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        headers = login(client)
        for _ in range(2):
            api_submit(client, headers)
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        a, b = [client.app.state.claim_head() for _ in range(2)]
        args = dict(task_id=a.task_id, claim_id=a.claim_id, gpu_uuid=a.gpu_uuid)
        original = client.app.state.confirm_start(owner, **args)
    with closing(sqlite3.connect(database)) as db, db:
        if legacy:
            db.execute("DROP TABLE simulated_claim_observations")
        else:
            db.execute("DELETE FROM simulated_claim_observations")
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        headers = login(client)
        rows = client.get("/api/tasks", headers=headers).json()["tasks"]
        assert [t["execution_fact"] for t in rows] == (
            ["started", "not_started"] if legacy else ["unknown", "unknown"]
        )
        assert rows[1]["can_cancel"] == legacy
        assert [t["task_id"] for t in rows] == [a.task_id, b.task_id]
        result = client.app.state.confirm_start(owner, **args)
        assert result == (original if legacy else StartBlocked("execution_unverified"))
        decision = client.post(f"/api/tasks/{b.task_id}/cancellations/{uuid4()}", headers=headers)
        assert decision.json()["state"] == ("cancelled" if legacy else "ineligible")
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("SELECT count(*) FROM simulated_claim_observations").fetchone() == (
                2 if legacy else 0,
            )
            assert db.execute("SELECT count(*) FROM simulated_start_events").fetchone() == (1,)
            assert db.execute("SELECT released_version IS NULL FROM gpu_leases WHERE claim_id=?",
                              (b.claim_id,)).fetchone() == (not legacy,)


@pytest.mark.parametrize("running", [False, True])
def test_active_task_with_missing_lease_shows_unresolved_allocation(
    client, database, admitted_start, running
):
    headers, _, args = admitted_start
    b = api_submit(client, headers)["task_id"]
    if running:
        client.app.state.confirm_start(Account("demo-a", "group-a"), **args)
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("UPDATE gpu_leases SET released_version=acquired_version+1")
    rows = client.get("/api/tasks", headers=headers).json()["tasks"]
    assert [row["task_id"] for row in rows] == [args["task_id"], b]
    a = rows[0]
    assert a["allocation_unresolved"] and not a["can_cancel"]
    assert "execution_fact" not in a and "reconciliation_pending" not in a
    detail = client.get(f"/api/tasks/{args['task_id']}", headers=headers).json()["task"]
    assert detail == a


def test_clock_retries_busy_only_on_writer_entry(client, database, monkeypatch):
    store = client.app.state.confirm_start.__self__
    connect = store._connect
    attempts = []

    class Busy:
        def __init__(self):
            self.db = connect()

        def __getattr__(self, name):
            return getattr(self.db, name)

        def execute(self, sql, parameters=()):
            if sql == "BEGIN IMMEDIATE":
                attempts.append(self.db)
                if len(attempts) == 1:
                    error = sqlite3.OperationalError("busy acquiring clock writer")
                    error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                    raise error
            return self.db.execute(sql, parameters)

    monkeypatch.setattr(store, "_connect", Busy)
    client.app.state.observations.advance_clock(2)
    assert len(attempts) == 2 and attempts[0] is not attempts[1]
    assert committed_admission(database)[0].clock == 2


def test_failed_legacy_claim_migration_rolls_back_table_and_rotation(
    client, database, admitted_start, monkeypatch
):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("DROP TABLE simulated_claim_observations")
    before = committed_admission(database)
    store = SubmissionStore(database)
    connect = store._connect

    def deny_backfill():
        db = connect()
        db.set_authorizer(lambda op, table, *_: sqlite3.SQLITE_DENY
                          if op == sqlite3.SQLITE_INSERT and table == "simulated_claim_observations"
                          else sqlite3.SQLITE_OK)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(store, "_connect", deny_backfill)
        with pytest.raises(sqlite3.DatabaseError):
            store.initialize()
    assert committed_admission(database) == before
    with closing(sqlite3.connect(database)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_schema "
                              "WHERE name='simulated_claim_observations'").fetchall()
    store.initialize()
    with closing(sqlite3.connect(database)) as db:
        rows = db.execute("SELECT evidence_visible FROM simulated_claim_observations").fetchall()
        assert rows == [(1,)]


@pytest.mark.parametrize("clock_first", [True, False])
def test_start_deadline_commit_order(client, database, admitted_start, monkeypatch, clock_first):
    from threading import local

    headers, token, request = admitted_start
    second = api_submit(client, headers)["task_id"]
    executor = Account("demo-a", "group-a")
    app = client.app.state
    connect = sqlite3.connect
    role = local()
    paused, resume = Event(), Event()
    attempting, acquired, publish_clock = Event(), Event(), Event()

    observed = []

    def observe_preflight(db):
        value = read_admission(db)
        if getattr(role, "name", None) == "start":
            observed.append(value)
        return value

    class OrderedConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            actor = getattr(role, "name", None)
            if actor == "clock" and sql == "BEGIN IMMEDIATE":
                # Trace from inside SQLite when it executes the clock writer's BEGIN.
                self.set_trace_callback(lambda statement: attempting.set()
                                        if statement == "BEGIN IMMEDIATE" else None)
                result = super().execute(sql, parameters)
                self.set_trace_callback(None)
                acquired.set()
                assert publish_clock.wait(10)
                return result
            at_boundary = (sql == "BEGIN IMMEDIATE" if clock_first
                           else sql.lstrip().startswith("UPDATE queue_state"))
            if actor == "start" and at_boundary:
                assert self.in_transaction != clock_first
                paused.set()
                assert resume.wait(10)
            return super().execute(sql, parameters)

    def start():
        role.name = "start"
        return app.confirm_start(executor, **request)

    def expire():
        role.name = "clock"
        app.observations.advance_clock(token.deadline)

    before = start_state(database)
    initial, _ = committed_admission(database)
    with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
        patch.setattr("labqueue.submissions.read_admission", observe_preflight)
        patch.setattr(sqlite3, "connect", lambda *a, **kw: connect(
            *a, **(kw | {"timeout": 30, "factory": OrderedConnection})))
        pending = pool.submit(start)
        try:
            assert paused.wait(10)
            assert observed == [initial]
            assert initial.clock < initial.deadline
            assert request["gpu_uuid"] in initial.candidate_uuids
            clock = pool.submit(expire)
            assert attempting.wait(10)
            assert start_state(database) == before
            assert committed_admission(database)[0] == initial
            if clock_first:
                assert acquired.wait(10)
                publish_clock.set()
                clock.result(10)
                assert start_state(database)[:3] == before[:3]
            else:
                assert not acquired.is_set()
                resume.set()
                receipt = pending.result(10)
                assert isinstance(receipt, StartConfirmed)
                assert acquired.wait(10)
                assert committed_admission(database)[0] == initial
                leases, events, tasks, _ = start_state(database)
                assert len(leases) == len(events) == 1
                assert tasks == [(request["task_id"], "running"), (second, "queued")]
                publish_clock.set()
                clock.result(10)
            resume.set()
            result = pending.result(10)
        finally:
            resume.set()
            publish_clock.set()
    expired, _ = committed_admission(database)
    assert expired.clock == token.deadline
    assert expired.admission_generation > initial.admission_generation
    after = start_state(database)
    assert app.claim_head() == ClaimBlocked("gpu_observation_expired")
    assert app.confirm_start(executor, **request) == result
    assert start_state(database) == after
    with closing(connect(database)) as db:
        assert db.execute("SELECT claim_id,gpu_uuid,start_confirmed,released_version "
                          "FROM gpu_leases").fetchall() == [
            (request["claim_id"], request["gpu_uuid"], int(not clock_first), None)]
    if clock_first:
        assert result == StartBlocked("observation_blocked")
        assert after[:3] == before[:3]
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        assert app.confirm_start(executor, **request) == StartBlocked("claim_invalidated")
    else:
        assert len(after[1]) == 1
        detail = client.get(f"/api/tasks/{request['task_id']}", headers=headers).json()["task"]
        assert (detail["status"], detail["waiting_reason"], detail["can_cancel"]) == (
            "running", None, False)


@pytest.mark.parametrize("fact", ["unknown", "started", "not_started"])
def test_preflight_read_failure_preserves_execution_facts(
    client, database, admitted_start, monkeypatch, fact
):
    _, _, request = admitted_start
    app = client.app.state
    executor = Account("demo-a", "group-a")
    if fact == "started":
        receipt = app.confirm_start(executor, **request)
        assert isinstance(receipt, StartConfirmed)
    elif fact == "unknown":
        app.set_start_evidence_visible(request["claim_id"], False)

    def unavailable(db):
        if fact == "started":
            db.close()
        else:
            db.execute("ROLLBACK")
        raise sqlite3.OperationalError("unavailable preflight")

    monkeypatch.setattr("labqueue.submissions.read_admission", unavailable)
    result = app.confirm_start(executor, **request)
    if fact == "started":
        assert result == receipt
    elif fact == "not_started":
        assert isinstance(result, StartConfirmed)
        assert app.confirm_start(executor, **request) == result
    else:
        assert result == StartBlocked("execution_unverified")
        with closing(sqlite3.connect(database)) as db:
            assert db.execute("SELECT claim_id,gpu_uuid,reconciliation_pending,released_version "
                              "FROM gpu_leases").fetchall() == [
                (request["claim_id"], request["gpu_uuid"], 1, None)]
