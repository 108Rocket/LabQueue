import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import httpx
import uvicorn

from labqueue.app import create_app

pw = {u: secrets.token_urlsafe(22) for u in ["demo-a", "demo-b"]}
for u, v in pw.items():
    os.environ["LABQUEUE_" + u.replace("-", "_").upper() + "_PASSWORD"] = v


@contextmanager
def server(db):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    addr = "http://127.0.0.1:" + str(sock.getsockname()[1])
    app = uvicorn.Server(uvicorn.Config(create_app(db), log_level="warning", access_log=False))
    worker = threading.Thread(target=app.run, kwargs={"sockets": [sock]}, daemon=True)
    worker.start()
    try:
        for _ in range(200):
            if app.started:
                break
            time.sleep(0.05)
        assert app.started
        yield addr
    finally:
        app.should_exit = True
        worker.join(10)
        sock.close()
        assert not worker.is_alive()


@contextmanager
def login(addr, name):
    c = httpx.Client(base_url=addr, trust_env=False)
    r = c.post(
        "/api/session",
        json={"username": name, "password": pw[name]},
        headers={"X-LabQueue-Request": "1"},
    ).raise_for_status()
    c.headers["X-CSRF-Token"] = r.json()["csrf_token"]
    try:
        yield c
    finally:
        c.close()


def send(c, label):
    key = str(uuid.uuid4())
    r = (
        c.post(
            "/api/submissions", json=dict(submission_key=key, name=label, command="echo simulated")
        )
        .raise_for_status()
        .json()
    )
    assert r.get("memory_gib") is None
    return key, r["task_id"]


def single(c):
    res = c.get("/api/tasks").raise_for_status().json()
    assert len(res["tasks"]) == 1
    return res["tasks"][0]


with tempfile.TemporaryDirectory() as d:
    db = Path(d) / "labqueue.sqlite3"
    with server(db) as addr, login(addr, "demo-a") as a, login(addr, "demo-b") as b:
        h = a.get("/health").raise_for_status().json()
        print(h)
        assert h["gpu_execution_enabled"] is False
        for path in ["/", "/tasks", "/docs", "/openapi.json"]:
            a.get(path).raise_for_status()
        _, ta = send(a, "case-a")
        kb, tb = send(b, "case-b")
        a.get("/tasks/" + ta).raise_for_status()
        x, y = single(a), single(b)
        assert x["task_id"] == ta and y["task_id"] == tb
        assert (x["queue_position"], y["queue_position"]) == (1, 2)
        assert x["waiting_reason"] == y["waiting_reason"] == "gpu_monitoring_failed"
        assert a.get("/api/tasks/" + ta).json()["task"]["task_id"] == ta
        assert b.get("/api/tasks/" + ta).status_code == 404
        print("PASS health, HTML, OpenAPI, demo accounts, FIFO 1/2, owner tasks, monitor pause")
        req = "/api/tasks/" + ta + "/cancellations/" + str(uuid.uuid4())
        assert a.post(req).raise_for_status().json()["state"] == "cancelled"
        assert single(a)["status"] == "cancelled" and single(b)["queue_position"] == 1
        print("PASS cancel A, B now 1")
    with server(db) as addr, login(addr, "demo-a") as a, login(addr, "demo-b") as b:
        assert single(a)["status"] == "cancelled" and single(b)["queue_position"] == 1
        assert b.get("/api/submissions/" + kb).raise_for_status().json()["task_id"] == tb
        print("PASS restart, owner receipt, cancellation and queue persist")

if "--chrome" in sys.argv:
    driver = Path(__file__).resolve().with_name("F16.cjs")
    with tempfile.TemporaryDirectory() as d, server(Path(d) / "browser.sqlite3") as addr:
        env = dict(os.environ, BASE=addr, PYEXE=sys.executable, CLEANDIR=str(Path.cwd()))
        subprocess.run(["node", str(driver)], cwd=d, env=env, check=True)
