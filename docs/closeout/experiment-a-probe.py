import importlib
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from labqueue.app import create_app

lane = sys.argv[1]
suite = importlib.import_module({"X": "test_task_list", "Y": "test_task_details"}[lane])
with tempfile.TemporaryDirectory() as temp, MonkeyPatch.context() as setter:
    for name in ("demo-a", "demo-b"):
        password = suite.ACCOUNT_PASSWORDS[name] if lane == "X" else "test-" + name[-1]
        setter.setenv("LABQUEUE_" + name.upper().replace("-", "_") + "_PASSWORD", password)
    path = Path(temp) / "probe.sqlite3"
    with TestClient(create_app(path), base_url=suite.BASE_URL) as client:
        first = suite.submit(client, suite.login(client))
        second = suite.submit(client, suite.login(client, "demo-b"))
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.execute("DELETE FROM tasks WHERE task_id = ?", (first["task_id"],))
        with closing(sqlite3.connect(path)) as conn:
            expected = conn.execute(
                "SELECT snapshot_version FROM queue_state WHERE id = 1"
            ).fetchone()[0]
            before = list(conn.iterdump())
        payload = suite.listing(client) if lane == "X" else suite.detail(client, second)
        item = payload["tasks"][0] if lane == "X" else payload
        with closing(sqlite3.connect(path)) as conn:
            assert before == list(conn.iterdump())
        assert item["queue_position"] == 1 and item["task_id"] == second["task_id"]
        actual = payload.get("snapshot_version", "MISSING")
        print(
            f"{lane}: queue_position=1, enqueue_seq={second['enqueue_seq']}, "
            f"expected_version={expected}, response_version={actual}"
        )
        assert str(actual) == str(expected), "Snapshot version missing or inconsistent"
