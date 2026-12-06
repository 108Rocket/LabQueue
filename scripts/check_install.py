"""从已安装环境经回环 HTTP 验证登录、提交与查询，使用独立临时数据目录。"""

import os
import secrets
import socket
import tempfile
import time
from multiprocessing import get_context
from pathlib import Path
from uuid import uuid4

import httpx
import uvicorn

from labqueue.app import create_app


def serve(listener: socket.socket, database: Path, password: str) -> None:
    os.environ["LABQUEUE_DEMO_A_PASSWORD"] = password
    app = create_app(database)
    server = uvicorn.Server(uvicorn.Config(app, workers=1, reload=False))
    server.run(sockets=[listener])


def check() -> None:
    with tempfile.TemporaryDirectory() as temp, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        password = secrets.token_urlsafe()
        database = Path(temp) / "private" / "labqueue.sqlite3"
        server = get_context("spawn").Process(target=serve, args=(listener, database, password))
        server.start()
        listener.close()
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as http:
                deadline = time.monotonic() + 30
                while server.is_alive():
                    try:
                        http.get("/health").raise_for_status()
                        break
                    except httpx.ConnectError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.1)
                else:
                    raise RuntimeError(f"Service exited during startup: {server.exitcode}")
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
                if not database.is_file():
                    raise RuntimeError("Expected an isolated database under the temporary profile")
                print("PASS: login, submit, list and detail; queue position 1")
        finally:
            server.terminate()
            server.join(timeout=15)
            if server.is_alive():
                server.kill()
                server.join()
            server.close()


if __name__ == "__main__":
    check()
