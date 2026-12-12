"""Create real list/detail responses for the Node page integration test."""

import json
import os
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient
from test_dispatch import retention_state, unreadable_requeue
from test_submissions import ACCOUNT_PASSWORDS, BASE_URL, GPU_1, GPU_2, api_submit, login, publish

from labqueue.app import create_app
from labqueue.auth import Account
from labqueue.leases import ClaimBlocked, RequeueCommitUnknown
from labqueue.starts import StartBlocked


def owner_pages(client, owner, task_id):
    result = {}
    for key, path in [("list", "/api/tasks"), ("detail", f"/api/tasks/{task_id}")]:
        response = client.get(path, headers=owner)
        response.raise_for_status()
        result[key] = response.json()
    assert result["list"]["tasks"] == [result["detail"]["task"]]
    assert result["detail"]["task"]["task_id"] == task_id
    assert result["list"]["snapshot_version"] == result["detail"]["snapshot_version"]
    return result


def snapshots(database):
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        sim = client.app.state
        first = api_submit(client, login(client, "demo-b"))
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        earlier = sim.claim_head()
        assert earlier.task_id == first["task_id"]
        owner = login(client)
        task_id = api_submit(client, owner)["task_id"]

        def pages():
            return owner_pages(client, owner, task_id)

        initial = pages()["detail"]["task"]
        assert initial["queue_position"] == 1
        lease = sim.claim_head()
        assert lease.task_id == task_id and lease.gpu_uuid == GPU_2
        admitted = pages()
        store = sim.confirm_start.__self__
        store.set_start_evidence_visible(lease.claim_id, False)
        request = dict(task_id=task_id, claim_id=lease.claim_id, gpu_uuid=lease.gpu_uuid)
        assert sim.confirm_start(Account("demo-a", "group-a"), **request) == StartBlocked(
            "execution_unverified")
        pending = pages()
        assert pending["detail"]["task"]["reconciliation_pending"]
        store.set_start_evidence_visible(lease.claim_id, True)
        publish(client, None)
        assert sim.recover_claim(task_id=earlier.task_id, claim_id=earlier.claim_id,
                                 gpu_uuid=earlier.gpu_uuid)
        version = sim.recover_claim(**request)
        latest = pages()
        assert latest["detail"]["snapshot_version"] == str(version)
        assert latest["detail"]["task"]["enqueue_seq"] == initial["enqueue_seq"]
        return {"admitted": admitted, "pending": pending, "latest": latest}


def retry_rollback(store, binding, fault):
    connect = store._connect
    denied = []
    trace = []

    def faulty_writer():
        db = connect()
        inserting = False

        def authorize(op, name, *_):
            nonlocal inserting
            if op == sqlite3.SQLITE_INSERT and name == "verified_requeues":
                inserting = True
                if fault == "write":
                    denied.append(name)
                    return sqlite3.SQLITE_DENY
            if inserting and op == sqlite3.SQLITE_TRANSACTION and name == "COMMIT":
                denied.append(name)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        db.set_authorizer(authorize)
        db.set_trace_callback(trace.append)
        return db

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(store, "_connect", faulty_writer)
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            store.recover_claim(**binding)
    assert denied == ["verified_requeues" if fault == "write" else "COMMIT"]
    if fault == "commit":
        assert "ROLLBACK" in trace


def retained_snapshots(database, scenario, reason):
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        sim = client.app.state
        store = sim.recover_claim.__self__
        publish(client, {GPU_1: "idle", GPU_2: "idle"})

        def claim(user, gpu):
            owner = login(client, user)
            task_id = api_submit(client, owner)["task_id"]
            lease = sim.claim_head()
            assert (lease.task_id, lease.gpu_uuid) == (task_id, gpu)
            return owner, dict(task_id=task_id, claim_id=lease.claim_id, gpu_uuid=gpu)

        def retain(account, binding):
            store.set_start_evidence_visible(binding["claim_id"], False)
            assert sim.confirm_start(account, **binding) == StartBlocked("execution_unverified")
            store.set_start_evidence_visible(binding["claim_id"], True)

        _, a = claim("demo-a", GPU_1)
        other_card = scenario in ("committed", "retried")
        retained = a
        if other_card:
            owner, retained = claim("demo-b", GPU_2)
            retain(Account("demo-b", "group-b"), retained)
        else:
            api_submit(client, login(client, "demo-b"))
            owner = login(client)
        retain(Account("demo-a", "group-a"), a)
        committed = scenario == "committed"
        with pytest.MonkeyPatch.context() as patch, unreadable_requeue(
            store, patch, committed=committed
        ), pytest.raises(RequeueCommitUnknown):
            sim.recover_claim(**a)
        if reason == "gpu_observation_expired":
            sim.observations.advance_clock(retention_state(database)["admission"].deadline)
        else:
            publish(client, None if reason == "gpu_monitoring_failed" else
                    {GPU_1: "unknown", GPU_2: "idle"})
        before = retention_state(database)
        assert (before["leases"][0]["released_version"] is not None) == committed
        during = owner_pages(client, owner, retained["task_id"])
        assert sim.claim_head() == ClaimBlocked("gpu_visibility_unknown")
        assert retention_state(database) == before
        if other_card:
            receipt = sim.recover_claim(**a)
            assert receipt is not None
            after = retention_state(database)
            assert after["requeues"] == [(a["claim_id"], receipt)]
            assert after["leases"][0]["released_version"] == receipt
            assert after["tasks"][0][:2] == (a["task_id"], "queued")
            if committed:
                assert before["requeues"] == after["requeues"]
                assert before["leases"][0] == after["leases"][0]
            else:
                assert not before["requeues"] and receipt == after["version"]
        else:
            retry_rollback(store, a, scenario)
            after = retention_state(database)
            # 写入失败由关闭写连接回滚，提交失败则显式回滚。仅解除暂停推进版本。
            assert not after["requeues"]
            assert after == before | {"version": before["version"] + 1}
        assert after["leases"][-1] == before["leases"][-1]
        assert after["leases"][-1]["released_version"] is None and not after["starts"]
        assert sim.claim_head() == ClaimBlocked(reason)
        latest = owner_pages(client, owner, retained["task_id"])
        assert int(during["detail"]["snapshot_version"]) == before["version"]
        assert int(latest["detail"]["snapshot_version"]) == after["version"] > before["version"]
        assert retention_state(database) == after
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        healthy = owner_pages(client, owner, retained["task_id"])
        assert int(healthy["detail"]["snapshot_version"]) > after["version"]
        return {"during": during, "latest": latest, "healthy": healthy}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("快照测试需要启用 Python 断言")
    for username, password in ACCOUNT_PASSWORDS.items():
        os.environ[f"LABQUEUE_{username.upper().replace('-', '_')}_PASSWORD"] = password
    with TemporaryDirectory() as tmpdir:
        database = Path(tmpdir) / "private" / "db.sqlite3"
        if len(sys.argv) == 1:
            print(json.dumps(snapshots(database)))
        else:
            scenario, reason = sys.argv[1:]
            assert scenario in ("write", "commit", "committed", "retried")
            assert reason in ("gpu_monitoring_failed", "gpu_observation_expired",
                              "gpu_visibility_unknown")
            print(json.dumps(retained_snapshots(database, scenario, reason)))
