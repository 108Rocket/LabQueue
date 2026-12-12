import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path("tests").resolve()))
import pytest
import test_dispatch as t


def check_case(case, tmp, patch):
    db = Path(tmp) / case / "test.sqlite3"
    with t.TestClient(t.create_app(db), base_url=t.BASE_URL) as c:
        sim = c.app.state
        store = sim.confirm_start.__self__
        headers, old, b = t.prepare_retention(c)
        owner = t.Account("demo-a", "group-a")

        def observe():
            listing = c.get("/api/tasks", headers=headers)
            detail = c.get("/api/tasks/" + b, headers=headers)

            def reason(r, many):
                if r.status_code != 200:
                    return r.status_code
                task = (
                    next(x for x in r.json()["tasks"] if x["task_id"] == b)
                    if many
                    else r.json()["task"]
                )
                return task["waiting_reason"]

            return reason(listing, True), reason(detail, False)

        if case == "D1":
            with (
                t.interrupt_retention(store, patch, old["claim_id"]),
                pytest.raises(t.StartCommitUnknown),
            ):
                sim.confirm_start(owner, **old)
            sim.set_start_evidence_visible(old["claim_id"], True)
            assert store.retention_unverified(old["claim_id"])
            before = t.retention_state(db)
            observed, blocked = observe(), sim.claim_head()
            expected = {"D1": "waiting_dispatch", "D2": "requeue_pending"}.get(case, 503)
            assert observed == (expected, expected)
            assert blocked == t.ClaimBlocked("gpu_visibility_unknown")
            print(case, observed, blocked)
            assert before == t.retention_state(db)
            sim.repair_retention()
            assert observe() == ("requeue_required",) * 2
            print(case, "after repair", observe())
        else:
            sim.set_start_evidence_visible(old["claim_id"], True)
            t.publish(c, {t.GPU_1: "busy", t.GPU_2: "idle"})
            with (
                t.unreadable_requeue(store, patch, committed=case != "D2-rollback"),
                pytest.raises(t.RequeueCommitUnknown),
            ):
                sim.recover_claim(**old)
            if case == "D2+publish":
                with closing(sqlite3.connect(db, autocommit=True)) as writer:
                    writer.execute(
                        "CREATE TRIGGER deny_pause BEFORE INSERT ON requeue_pause "
                        "BEGIN SELECT RAISE(IGNORE); END"
                    )
            if case == "D2-rollback":
                publish = store._publish_requeue_pause
                cleared = []

                def lose_clear(rollback):
                    assert rollback is not None
                    with t.lose_commit_reply(
                        store,
                        patch,
                        committed=True,
                        target="DELETE FROM requeue_pause",
                        after_commit=lambda: cleared.append(True),
                    ):
                        publish(rollback)

                with (
                    patch.context() as local,
                    t.lose_commit_reply(store, patch, committed=False),
                ):
                    local.setattr(store, "_publish_requeue_pause", lose_clear)
                    with pytest.raises(t.RequeueCommitUnknown):
                        sim.recover_claim(**old)
                assert cleared == [True] and old["claim_id"] in store._pending_requeues
                with closing(sqlite3.connect(db)) as reader:
                    assert reader.execute("SELECT count(*) FROM requeue_pause").fetchone() == (0,)
            else:
                with (
                    t.lose_commit_reply(
                        store, patch, committed=True, target="DELETE FROM requeue_pause"
                    ),
                    pytest.raises(t.RequeueCommitUnknown),
                ):
                    sim.recover_claim(**old)
            if case == "D2+publish":
                with closing(sqlite3.connect(db, autocommit=True)) as writer:
                    writer.execute("DROP TRIGGER deny_pause")
            before = t.retention_state(db)
            observed, blocked = observe(), sim.claim_head()
            expected = {"D1": "waiting_dispatch", "D2": "requeue_pending"}.get(case, 503)
            assert observed == (expected, expected)
            assert blocked == t.ClaimBlocked("gpu_visibility_unknown")
            print(case, observed, blocked)
            assert before == t.retention_state(db)
            sim.recover_claim(**old)
            assert observe() == ("waiting_dispatch",) * 2
            print(case, "after retry", observe())


with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as patch:
    for user, pw in t.ACCOUNT_PASSWORDS.items():
        patch.setenv(f"LABQUEUE_{user.upper().replace('-', '_')}_PASSWORD", pw)
    for case in ("D1", "D2", "D2+publish", "D2-rollback"):
        check_case(case, tmp, patch)
