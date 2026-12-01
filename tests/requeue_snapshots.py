"""Create real list/detail responses for the Node page integration test."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from test_submissions import ACCOUNT_PASSWORDS, BASE_URL, GPU_1, GPU_2, api_submit, login, publish

from labqueue.app import create_app
from labqueue.auth import Account
from labqueue.starts import StartBlocked


def snapshots(database):
    for username, password in ACCOUNT_PASSWORDS.items():
        os.environ[f"LABQUEUE_{username.upper().replace('-', '_')}_PASSWORD"] = password
    with TestClient(create_app(database), base_url=BASE_URL) as client:
        sim = client.app.state
        first = api_submit(client, login(client, "demo-b"))
        publish(client, {GPU_1: "idle", GPU_2: "idle"})
        earlier = sim.claim_head()
        assert earlier.task_id == first["task_id"]
        owner = login(client)
        task_id = api_submit(client, owner)["task_id"]

        def pages():
            result = {}
            for key, path in [("list", "/api/tasks"), ("detail", f"/api/tasks/{task_id}")]:
                response = client.get(path, headers=owner)
                response.raise_for_status()
                result[key] = response.json()
            assert result["list"]["tasks"] == [result["detail"]["task"]]
            assert result["list"]["snapshot_version"] == result["detail"]["snapshot_version"]
            return result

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


if __name__ == "__main__":
    with TemporaryDirectory() as tmpdir:
        print(json.dumps(snapshots(Path(tmpdir) / "private" / "db.sqlite3")))
