"""Story 4.6. Parent observes committed history; only the spawned app drives the queue."""

import json
import multiprocessing
import os
import signal
import sqlite3
import traceback
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import asdict, astuple
from functools import partial
from itertools import combinations
from math import inf
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_cancellations import command
from test_dispatch import recovery_state
from test_submissions import ACCOUNT_PASSWORDS, BASE_URL, GPU_1, GPU_2, api_submit, login, publish

import labqueue.starts as starts
from labqueue.app import create_app
from labqueue.auth import Account
from labqueue.leases import ClaimBlocked, ClaimedLease
from labqueue.start_facts import LEASE_TIMEOUT
from labqueue.starts import StartBlocked, StartCommitUnknown, StartConfirmed

OWNER = Account("demo-a", "group-a")
TIMEOUT = 30
ONE_IDLE = {GPU_1: "idle", GPU_2: "busy"}
BOTH_IDLE = {GPU_1: "idle", GPU_2: "idle"}


def snapshot(database):
    state = recovery_state(database, named_leases=True, retention=True, audit_releases=True,
                           audit_starts=True)
    assert Counter(state["start_inserts"]) == Counter(state["starts"])
    return state


def setup_tasks(client, headers, database):
    with closing(sqlite3.connect(database)) as db:
        db.executescript("""
            CREATE TABLE release_writes (claim_id TEXT, release_version INTEGER);
            CREATE TRIGGER audit_release AFTER UPDATE OF released_version ON gpu_leases
            WHEN NEW.released_version IS NOT NULL BEGIN
                INSERT INTO release_writes VALUES (NEW.claim_id, NEW.released_version);
            END;
            CREATE TABLE start_inserts AS SELECT * FROM simulated_start_events WHERE 0;
            CREATE TRIGGER audit_start AFTER INSERT ON simulated_start_events BEGIN
                INSERT INTO start_inserts VALUES (NEW.task_id, NEW.claim_id, NEW.gpu_uuid,
                    NEW.execution_owner_id, NEW.started_at, NEW.snapshot_version);
            END;
        """)
    tasks = [api_submit(client, headers)["task_id"] for _ in range(2)]
    publish(client, BOTH_IDLE)
    return tasks


class Connection:
    """Delegate to the app's configured connection, intercepting only target statements."""

    def __init__(self, db):
        self.db = db

    def __getattr__(self, name):
        return getattr(self.db, name)


def writer_facts(db):
    return (
        db.in_transaction,
        tuple(db.execute("SELECT task_id, status FROM tasks ORDER BY enqueue_seq LIMIT 1")
              .fetchone()),
        [tuple(r) for r in db.execute("SELECT claim_id, start_confirmed FROM gpu_leases")],
        [tuple(r) for r in db.execute("SELECT * FROM simulated_start_events")],
    )


def run_at_commit(store, action, stage, request_id, channel):
    connect = store._connect

    class PausedCommit(Connection):
        def execute(self, sql, parameters=()):
            if sql != "COMMIT":
                return self.db.execute(sql, parameters)
            if stage == "cancel_committed" and not self.db.execute(
                "SELECT 1 FROM cancellation_requests WHERE request_id=? AND state='cancelled'",
                (request_id,),
            ).fetchone():
                return self.db.execute(sql, parameters)  # Acceptance precedes adjudication.
            assert self.db.in_transaction
            if stage != "start_uncommitted":
                self.db.execute(sql, parameters)
            channel.send(("break", stage, writer_facts(self.db)))
            assert not channel.poll(TIMEOUT), "only termination may release this writer"
            raise AssertionError(f"parent missed {stage}")

    with patch.object(store, "_connect", lambda: PausedCommit(connect())):
        action()
    raise AssertionError(f"did not intercept {stage}")


def uncertain_start(sim, binding, committed, channel):
    """Keep the real first readback unavailable until the parent has checked both replays."""
    store = sim.confirm_start.__self__
    connect, connect_ro = store._connect, store._connect_readonly
    failed_writer = None
    denied = []
    later_sql = []
    writer_closes = []
    open_at_fault = None

    class LostReply(Connection):
        def execute(self, sql, parameters=()):
            nonlocal failed_writer, open_at_fault
            assert self.db is not failed_writer, "application reused the faulted writer"
            if sql != "COMMIT":
                return self.db.execute(sql, parameters)
            assert failed_writer is None
            opened, task, leases, events = writer_facts(self.db)
            assert opened and task == (binding["task_id"], "running")
            assert leases == [(binding["claim_id"], 1)]
            assert len(events) == 1 and events[0][:3] == tuple(binding.values())
            failed_writer = self.db
            if committed:
                self.db.execute(sql)
                assert not self.db.in_transaction
                self.db.set_trace_callback(later_sql.append)
            else:
                self.db.close()
            try:
                assert not self.db.in_transaction
                open_at_fault = True
            except sqlite3.ProgrammingError:
                open_at_fault = False
            raise sqlite3.OperationalError("lost start commit acknowledgement")

        def close(self):
            self.db.close()
            writer_closes.append(self.db is failed_writer)

    class Unreadable(Connection):
        def execute(self, sql, parameters=()):
            if "FROM lease_start_facts" in sql:
                assert self.db.in_transaction and parameters == (binding["claim_id"],)
                denied.append({"claim_id": parameters[0], "in_transaction": self.db.in_transaction,
                               "separate_connection": self.db is not failed_writer})
                raise sqlite3.OperationalError("start fact temporarily unreadable")
            return self.db.execute(sql, parameters)

    def unreadable():
        reader = connect_ro()
        assert reader is not failed_writer
        return Unreadable(reader)

    with patch.object(store, "_connect_readonly", unreadable):
        with patch.object(store, "_connect", lambda: LostReply(connect())):
            with pytest.raises(StartCommitUnknown):
                sim.confirm_start(OWNER, **binding)
        assert len(denied) == 1 and denied[0]["separate_connection"]
        assert later_sql == [] and writer_closes == [True]
        with pytest.raises(sqlite3.ProgrammingError):
            failed_writer.execute("SELECT 1")
        failure = {"failed_fact_read": denied[0], "writer_open_at_fault": open_at_fault,
                   "later_writer_sql": later_sql, "writer_closed_by_service": writer_closes[0]}

        def revoke():
            token = sim.observations.begin_collection()
            return sim.observations.publish(token, {GPU_1: "busy", GPU_2: "idle"})

        for phase, action in (
            ("first_read_denied", lambda: failure),
            ("unknown_start_replay", lambda: sim.confirm_start(OWNER, **binding)),
            ("new_observation", revoke),
            ("unknown_recovery", lambda: sim.recover_claim(**binding)),
        ):
            channel.send(("break", phase, action()))
            assert channel.poll(TIMEOUT) and channel.recv() == phase
    raise AssertionError("parent must terminate the old process at unknown_recovery")


def traced_replay(sim, binding):
    """Capture the fact consumed on the replay's fresh business connection."""
    observed = []
    read_fact = starts.start_fact

    def observe(db, claim):
        assert db.in_transaction and db.total_changes == 0
        fact = read_fact(db, claim)
        observed.append((claim, fact))
        return fact

    with patch.object(starts, "start_fact", observe):
        result = sim.confirm_start(OWNER, **binding)
    return result, observed


def app_process(database, channel):
    """A small command loop keeps every business operation inside this app's lifespan."""
    try:
        with TestClient(create_app(database), base_url=BASE_URL) as client:
            sim = client.app.state
            headers = login(client)

            def cancel(task, key):
                response = client.post(command(task, key), headers=headers)
                response.raise_for_status()
                return response.json()

            def detail(task, key):
                response = client.get(f"/api/tasks/{task}?request_id={key}", headers=headers)
                response.raise_for_status()
                return response.json()["task"]

            actions = {
                "setup": lambda: setup_tasks(client, headers, database),
                "publish": lambda reports: publish(client, reports),
                "claim": sim.claim_head,
                "start": lambda binding: sim.confirm_start(OWNER, **binding),
                "recover": lambda binding: sim.recover_claim(**binding),
                "mask": lambda claim: sim.set_start_evidence_visible(claim, False),
                "advance": sim.observations.advance_clock,
                "cancel": cancel,
                "detail": detail,
                "traced_replay": lambda binding: traced_replay(sim, binding),
            }
            store = sim.confirm_start.__self__
            with closing(store._connect_readonly()) as db:
                paths = {name: path for _, name, path in db.execute("PRAGMA database_list")}
            channel.send(("ready", os.getpid(), str(Path(paths["main"]).resolve())))
            while channel.poll(TIMEOUT):
                operation, args, breakpoint = channel.recv()
                if operation == "close":
                    break
                if operation == "uncertain":
                    uncertain_start(sim, *args, channel)
                if breakpoint:
                    run_at_commit(sim.confirm_start.__self__, partial(actions[operation], *args),
                                  breakpoint, args[-1] if operation == "cancel" else None, channel)
                channel.send(("result", operation, actions[operation](*args)))
            else:
                raise AssertionError("parent missed command deadline")
    except BaseException:
        channel.send(("error", os.getpid(), traceback.format_exc()))
        raise
    finally:
        channel.close()


class App:
    def __init__(self, database):
        self.evidence = {}
        ctx = multiprocessing.get_context("spawn")
        self.channel, child = ctx.Pipe()
        self.process = ctx.Process(target=app_process, args=(database, child))
        self.process.start()
        child.close()

    def receive(self, kind, label):
        assert self.channel.poll(TIMEOUT), (kind, label, self.process.exitcode)
        message = self.channel.recv()
        assert message[:2] == (kind, label), message
        return message[2]

    def call(self, operation, *args):
        self.channel.send((operation, args, None))
        return self.receive("result", operation)

    def breakpoint(self, operation, stage, *args):
        self.channel.send((operation, args, stage))
        observed = self.receive("break", stage)
        self.evidence["writer_at_break"] = dict(zip(
            ("in_transaction", "first_task", "confirmations", "start_events"), observed, strict=True
        ))
        return observed

    def terminate(self):
        assert self.process.is_alive()
        self.process.terminate()
        self.process.join(TIMEOUT)
        # CPython on Windows also maps TerminateProcess's termination code to -SIGTERM.
        assert self.process.exitcode == -signal.SIGTERM

    def close(self):
        self.channel.send(("close", (), None))
        self.process.join(TIMEOUT)
        assert self.process.exitcode == 0


@contextmanager
def running(database):
    app = App(database)
    try:
        assert app.receive("ready", app.process.pid) == str(database)
        yield app
    finally:
        if app.process.is_alive():
            app.terminate()
        app.channel.close()


@pytest.fixture
def database(tmp_path, monkeypatch):
    for account, password in ACCOUNT_PASSWORDS.items():
        monkeypatch.setenv(f"LABQUEUE_{account.upper().replace('-', '_')}_PASSWORD", password)
    return (tmp_path / "private" / "replay.sqlite3").resolve()


def binding_for(lease):
    return {k: lease[k] for k in ("task_id", "claim_id", "gpu_uuid")}


def nfr_counts(state):
    events = Counter(event[0] for event in state["starts"])
    duplicates = sum(n - 1 for n in events.values())
    cancelled = {row[1] for row in state["cancellations"] if row[3] == "cancelled"}
    leases = state["leases"]
    overlaps = sum(
        left["gpu_uuid"] == right["gpu_uuid"]
        and left["acquired_version"] < (right["released_version"] or inf)
        and right["acquired_version"] < (left["released_version"] or inf)
        for left, right in combinations(leases, 2)
    )
    return duplicates, overlaps, sum(events[task] for task in cancelled)


@pytest.mark.parametrize(("tasks", "intervals", "cancelled", "expected"), [
    (["a", "a", "b", "a", "b"], [], [], (3, 0, 0)),
    ([], [(1, 5), (2, 4), (3, 6)], [], (0, 3, 0)),
    (["a", "b", "c"], [], ["a", "c"], (0, 0, 2)),
    ([], [(1, 4), (4, 7), (7, None)], [], (0, 0, 0)),
], ids=["extra-starts", "released-overlaps", "cancelled-starts", "touching"])
def test_nfr_calculator(tasks, intervals, cancelled, expected):
    assert nfr_counts({
        "starts": [(task,) for task in tasks],
        "leases": [{"gpu_uuid": GPU_1, "acquired_version": left, "released_version": right}
                   for left, right in intervals],
        "cancellations": [(OWNER.owner_id, task, "test-id", "cancelled") for task in cancelled],
    }) == expected


def original_claim(state, tasks):
    a, b = tasks
    assert state["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
    lease, = state["leases"]
    assert (lease["task_id"], lease["gpu_uuid"]) == (a, GPU_1)
    assert lease["acquired_version"] == state["version"]
    assert lease["released_version"] is None and lease["start_confirmed"] == 0
    assert state["admission"].candidate_uuids == (GPU_1, GPU_2)
    assert state["release_writes"] == state["requeues"] == state["cancellations"] == []
    assert state["starts"] == [] and state["facts"] == [(lease["claim_id"], a, "not_started")]
    return binding_for(lease)


def rotated(before, after):
    admission = after["admission"]
    assert admission.admission_generation > before["admission"].admission_generation
    assert admission.publisher_generation > before["admission"].publisher_generation
    assert (admission.deadline, admission.candidate_uuids, admission.published_sequence,
            admission.waiting_reason) == (None, (), 0, "gpu_monitoring_failed")
    for name in ("tasks", "enqueue_seq", "starts", "cancellations", "requeues", "release_writes",
                 "observations", "facts", "submission_details"):
        assert after[name] == before[name]
    assert after["leases"] == [
        lease | {"reconciliation_pending": 1} if lease["released_version"] is None else lease
        for lease in before["leases"]
    ]


@contextmanager
def restarted(database, old, stage, *, clean=False):
    before = snapshot(database)
    assert nfr_counts(before) == (0, 0, 0)
    if clean:
        old.close()
    else:
        old.terminate()
    assert snapshot(database) == before
    with running(database) as new:
        after_restart = snapshot(database)
        rotated(before, after_restart)
        yield new
        before_close = snapshot(database)
        new.close()
    final = snapshot(database)
    assert final == before_close
    counts = nfr_counts(final)
    assert counts == (0, 0, 0)
    print(json.dumps({
        "stage": stage, "database": database.relative_to(database.parents[2]).as_posix(),
        "old": [old.process.pid, "close" if clean else "terminate", old.process.exitcode],
        "new": [new.process.pid, "close", new.process.exitcode],
        **old.evidence, **new.evidence,
        "observer_at_break": {key: before[key] for key in (
            "version", "tasks", "leases", "starts", "facts", "start_inserts")},
        "enqueue_seq_across_restart": [before["enqueue_seq"], after_restart["enqueue_seq"]],
        "tasks": final["tasks"], "leases": final["leases"], "start_events": final["starts"],
        "start_inserts": final["start_inserts"],
        "cancellations": final["cancellations"], "release_writes": final["release_writes"],
        "nfr": counts,
    }))


def claim_a(database, app):
    tasks = app.call("setup")
    claimed = app.call("claim")
    state = snapshot(database)
    binding = original_claim(state, tasks)
    assert_claim_receipt(claimed, state["leases"][0])
    return tasks, binding


def assert_claim_receipt(receipt, row):
    assert isinstance(receipt, ClaimedLease)
    fields = asdict(receipt)
    assert fields == {field: row[field] for field in fields}


def unchanged(database, app, expected, operation, *args):
    before = snapshot(database)
    assert app.call(operation, *args) == expected
    assert snapshot(database) == before


def assert_released(database, tasks, old, released):
    a, b = tasks
    state = snapshot(database)
    lease, = state["leases"]
    assert binding_for(lease) == old
    assert lease["released_version"] == state["version"] == released
    assert released > lease["acquired_version"]
    assert lease["startup_revoked"] == 1 and lease["start_confirmed"] == 0
    assert state["release_writes"] == state["requeues"] == [(old["claim_id"], released)]
    assert state["tasks"] == [(a, "queued", 1), (b, "queued", 2)] and state["starts"] == []
    return state


def assert_original_event(state, binding):
    event, = state["starts"]
    receipt = StartConfirmed(*event)
    assert (receipt.task_id, receipt.claim_id, receipt.gpu_uuid) == tuple(binding.values())
    assert receipt.execution_owner_id == OWNER.owner_id
    lease, = [row for row in state["leases"] if row["claim_id"] == receipt.claim_id]
    assert binding_for(lease) == binding
    assert lease["released_version"] is None and lease["start_confirmed"] == 1
    assert lease["execution_evidence"] == "started"
    assert (receipt.task_id, "running", 1) in state["tasks"]
    assert lease["acquired_version"] < receipt.snapshot_version <= state["version"]
    return receipt


def test_claim_crash_preserves_fifo(database):
    with running(database) as old:
        tasks = old.call("setup")
        opened, task, writer_leases, events = old.breakpoint("claim", "claim_committed")
        before = snapshot(database)
        binding = original_claim(before, tasks)
        assert (opened, task, writer_leases, events) == (
            False, (tasks[0], "admitted"), [(binding["claim_id"], 0)], [],
        )
        with restarted(database, old, "claim_committed") as new:
            new.call("publish", BOTH_IDLE)
            valid = snapshot(database)
            assert valid["admission"].candidate_uuids == (GPU_1, GPU_2)
            unchanged(database, new, StartBlocked("reconciliation_pending"), "start", binding)
            unchanged(database, new, ClaimBlocked("requeue_required"), "claim")
            assert valid["facts"] == [(binding["claim_id"], tasks[0], "not_started")]
            released = new.call("recover", binding)
            requeued = assert_released(database, tasks, binding, released)
            assert released == valid["version"] + 1
            fresh = new.call("claim")
            assert isinstance(fresh, ClaimedLease)
            assert (fresh.task_id, fresh.gpu_uuid) == (tasks[0], GPU_1)
            assert fresh.claim_id != binding["claim_id"] and fresh.acquired_version == released + 1
            held = snapshot(database)
            original, current = held["leases"]
            assert_claim_receipt(fresh, current)
            assert original == requeued["leases"][0] and current["claim_id"] == fresh.claim_id
            assert held["tasks"] == [(tasks[0], "admitted", 1), (tasks[1], "queued", 2)]
            new_binding = binding_for(current)
            unchanged(database, new, StartBlocked("claim_mismatch"), "start", binding)
            result = new.call("start", new_binding)
            final = snapshot(database)
            assert result == assert_original_event(final, new_binding)
            assert result.snapshot_version == fresh.acquired_version + 1
            assert final["release_writes"] == requeued["release_writes"]
            unchanged(database, new, result, "start", new_binding)


def test_cancel_crash_before_http_response(database):
    with running(database) as old:
        (a, b), binding = claim_a(database, old)
        key = str(uuid4())
        previous = snapshot(database)
        opened, task, _, _ = old.breakpoint("cancel", "cancel_committed", a, key)
        assert (opened, task) == (False, (a, "cancelled"))
        cancelled = snapshot(database)
        lease, = cancelled["leases"]
        resolved = lease["released_version"]
        assert resolved == cancelled["version"] == previous["version"] + 2
        assert cancelled["cancellations"] == [(OWNER.owner_id, a, key, "cancelled",
                                               resolved - 1, resolved, None)]
        assert cancelled["tasks"] == [(a, "cancelled", 1), (b, "queued", 2)]
        assert lease == previous["leases"][0] | {"released_version": resolved, "startup_revoked": 1}
        assert cancelled["release_writes"] == [(binding["claim_id"], resolved)]
        assert cancelled["starts"] == cancelled["requeues"] == []
        with restarted(database, old, "cancel_committed") as new:
            new.call("publish", ONE_IDLE)
            stable = snapshot(database)
            view = new.call("detail", a, key)
            assert view["status"] == "cancelled"
            assert view["cancellation"] == {"request_id": key, "state": "cancelled"}
            unchanged(database, new, {
                "task_id": a, "request_id": key, "state": "cancelled",
                "snapshot_version": str(stable["version"]),
            }, "cancel", a, key)
            unchanged(database, new, StartBlocked("claim_mismatch"), "start", binding)
            unchanged(database, new, None, "recover", binding)
            next_claim = new.call("claim")
            assert (next_claim.task_id, next_claim.gpu_uuid) == (b, GPU_1)
            final = snapshot(database)
            first, second = final["leases"]
            assert_claim_receipt(next_claim, second)
            assert first == lease and second["claim_id"] == next_claim.claim_id
            assert (second["task_id"], second["gpu_uuid"], second["released_version"]) == (
                b, GPU_1, None,
            )
            assert second["acquired_version"] == stable["version"] + 1 > resolved
            assert final["tasks"] == [(a, "cancelled", 1), (b, "admitted", 2)]
            for name in ("cancellations", "release_writes", "starts", "requeues"):
                assert final[name] == cancelled[name]


def test_start_crash_before_receipt(database):
    with running(database) as old:
        (a, b), binding = claim_a(database, old)
        previous = snapshot(database)
        opened, task, leases, events = old.breakpoint("start", "start_committed", binding)
        before = snapshot(database)
        receipt = assert_original_event(before, binding)
        assert (opened, task, leases, events) == (
            False, (a, "running"), [(binding["claim_id"], 1)], [astuple(receipt)],
        )
        assert receipt.snapshot_version == before["version"] == previous["version"] + 1
        assert before["release_writes"] == []
        with restarted(database, old, "start_committed") as new:
            unchanged(database, new, receipt, "start", binding)
            key = str(uuid4())
            version = snapshot(database)["version"]
            cancel = new.call("cancel", a, key)
            final = snapshot(database)
            assert cancel == {"task_id": a, "request_id": key, "state": "ineligible",
                              "reason": "past_cutoff", "snapshot_version": str(version + 2)}
            assert final["cancellations"] == [
                (OWNER.owner_id, a, key, "ineligible", version + 1, version + 2, "past_cutoff")
            ]
            assert final["tasks"] == [(a, "running", 1), (b, "queued", 2)]
            assert final["release_writes"] == final["requeues"] == []
            assert len(final["leases"]) == 1
            assert assert_original_event(final, binding) == receipt


def test_hidden_execution_through_timeout_and_restart(database):
    with running(database) as old:
        (a, b), binding = claim_a(database, old)
        claim = binding["claim_id"]
        old.breakpoint("mask", "evidence_masked", claim)
        masked = snapshot(database)
        assert masked["facts"] == [(claim, a, "unknown")]
        observation, = masked["observations"]
        assert observation[0] == claim and observation[2] == 0
        with restarted(database, old, "evidence_masked") as new:
            new.call("advance", LEASE_TIMEOUT)
            new.call("publish", ONE_IDLE)
            blocked = snapshot(database)
            assert blocked["admission"].clock - observation[1] >= LEASE_TIMEOUT
            assert blocked["admission"].clock < blocked["admission"].deadline
            assert blocked["admission"].candidate_uuids == (GPU_1,)
            assert blocked["tasks"] == [(a, "admitted", 1), (b, "queued", 2)]
            assert blocked["facts"] == [(claim, a, "unknown")]
            lease, = blocked["leases"]
            assert binding_for(lease) == binding and lease["reconciliation_pending"] == 1
            assert lease["released_version"] is None
            unchanged(database, new, ClaimBlocked("gpu_busy"), "claim")
            unchanged(database, new, StartBlocked("execution_unverified"), "start", binding)
            unchanged(database, new, None, "recover", binding)
            final = snapshot(database)
            new_gpu_rows = [row for row in final["leases"] if row["gpu_uuid"] == GPU_1
                            and row["claim_id"] != claim]
            assert new_gpu_rows == final["release_writes"] == final["starts"] == []


@pytest.mark.parametrize("committed", [True, False], ids=["lost-ack", "disconnected"])
def test_uncertain_commit_checks_business_evidence(database, committed):
    with running(database) as old:
        tasks, binding = claim_a(database, old)
        claim = binding["claim_id"]
        before = snapshot(database)
        old.channel.send(("uncertain", (binding, committed), None))
        trace = old.receive("break", "first_read_denied")
        assert trace == {"failed_fact_read": {"claim_id": claim, "in_transaction": True,
                                              "separate_connection": True},
                         "writer_open_at_fault": committed, "later_writer_sql": [],
                         "writer_closed_by_service": True}
        old.evidence.update(trace)
        unknown = snapshot(database)
        if committed:
            receipt = assert_original_event(unknown, binding)
            assert receipt.snapshot_version == before["version"] + 1
        else:
            assert unknown == before
        old.channel.send("first_read_denied")
        assert old.receive("break", "unknown_start_replay") == StartBlocked("execution_unverified")
        assert snapshot(database) == unknown
        old.channel.send("unknown_start_replay")
        assert old.receive("break", "new_observation") is True
        revoked = snapshot(database)
        assert revoked["admission"].candidate_uuids == (GPU_2,)
        assert revoked["leases"] == [
            lease | {"startup_revoked": int(not committed)} for lease in unknown["leases"]
        ]
        assert revoked["starts"] == unknown["starts"] and revoked["release_writes"] == []
        old.channel.send("new_observation")
        assert old.receive("break", "unknown_recovery") is None
        assert snapshot(database) == revoked
        with restarted(database, old, f"uncertain_{committed}") as new:
            # Restart opens the same database with readable evidence and a fresh execution identity
            # check. The parent never supplies a readback result to the app.
            new.call("publish", ONE_IDLE)
            stable = snapshot(database)
            result, facts = new.call("traced_replay", binding)
            new.evidence["successful_fact_reads"] = facts
            assert snapshot(database) == stable
            if committed:
                assert facts == [(claim, "started")] and result == receipt
                unchanged(database, new, None, "recover", binding)
                assert stable["release_writes"] == []
                assert assert_original_event(stable, binding) == receipt
            else:
                assert facts == [(claim, "not_started")]
                assert result == StartBlocked("reconciliation_pending")
                version = new.call("recover", binding)
                assert version == stable["version"] + 1
                assert_released(database, tasks, binding, version)


def test_open_start_transaction_dies_with_writer(database):
    with running(database) as old:
        tasks, binding = claim_a(database, old)
        before = snapshot(database)
        opened, task, leases, events = old.breakpoint("start", "start_uncommitted", binding)
        assert opened and task == (tasks[0], "running") and leases == [(binding["claim_id"], 1)]
        event, = events
        assert event == (*tuple(binding.values()), OWNER.owner_id,
                         before["admission"].clock, before["version"] + 1)
        assert snapshot(database) == before
        with restarted(database, old, "start_uncommitted") as new:
            stable = snapshot(database)
            assert stable["starts"] == stable["release_writes"] == []
            assert stable["tasks"] == [(tasks[0], "admitted", 1), (tasks[1], "queued", 2)]
            assert stable["facts"] == [(binding["claim_id"], tasks[0], "not_started")]
            lease, = stable["leases"]
            assert binding_for(lease) == binding and lease["released_version"] is None
            assert lease["start_confirmed"] == 0 and lease["execution_evidence"] == "not_started"
            unchanged(database, new, (StartBlocked("reconciliation_pending"),
                                      [(binding["claim_id"], "not_started")]),
                      "traced_replay", binding)


def test_normal_shutdown_lifecycle_control(database):
    with running(database) as old:
        tasks, binding = claim_a(database, old)
        with restarted(database, old, "normal_close_control", clean=True) as new:
            unchanged(database, new, (StartBlocked("reconciliation_pending"),
                                      [(binding["claim_id"], "not_started")]),
                      "traced_replay", binding)
            assert snapshot(database)["tasks"] == [(tasks[0], "admitted", 1),
                                                   (tasks[1], "queued", 2)]
