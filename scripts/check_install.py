"""从已安装环境经回环 HTTP 验证登录、提交与查询，使用独立临时数据目录。"""

import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx


def check() -> None:
    with tempfile.TemporaryDirectory() as temp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        listener.close()
        password = secrets.token_urlsafe()
        env = dict(os.environ, LOCALAPPDATA=temp, HOME=temp, LABQUEUE_DEMO_A_PASSWORD=password)
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "labqueue.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            env=env,
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as http:
                deadline = time.monotonic() + 30
                while server.poll() is None:
                    try:
                        http.get("/health").raise_for_status()
                        break
                    except httpx.ConnectError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.1)
                else:
                    raise RuntimeError(f"Service exited during startup: {server.returncode}")
                login = http.post(
                    "/api/session",
                    headers={"X-LabQueue-Request": "1"},
                    json={"username": "demo-a", "password": password},
                )
                login.raise_for_status()
                headers = {"X-CSRF-Token": login.json()["csrf_token"]}
                task = http.post(
                    "/api/submissions",
                    headers=headers,
                    json={
                        "submission_key": str(uuid4()),
                        "name": "install-check",
                        "command": "echo synthetic-install-check",
                    },
                )
                task.raise_for_status()
                task_id = task.json()["task_id"]
                listing = http.get("/api/tasks", headers=headers)
                detail = http.get(f"/api/tasks/{task_id}", headers=headers)
                listing.raise_for_status()
                detail.raise_for_status()
                row = detail.json()["task"]
                if (
                    listing.json()["tasks"] != [row]
                    or row["task_id"] != task_id
                    or row["queue_position"] != 1
                    or row["status"] != "queued"
                ):
                    raise RuntimeError("Fresh database did not return the submitted queue head")
                if not any(Path(temp).rglob("labqueue.sqlite3")):
                    raise RuntimeError("Expected an isolated database under the temporary profile")
                print("PASS: login, submit, list and detail; queue position 1")
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    check()
