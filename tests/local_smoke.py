"""Run from repository root using python -m tests.local_smoke, in a fresh interpreter."""
import csv
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from local import ORIGIN, build


with tempfile.TemporaryDirectory() as temp:
    app = build(False, "", "test-admin", Path(temp))
    from backend import main as api
    client = TestClient(app, base_url=ORIGIN)
    headers = {"Authorization": "Bearer test-admin"}
    for url in ["/", "/admin", "/config.js", "/health"]:
        assert client.get(url).status_code == 200
    assert client.get("/research/summary").status_code == 403
    assert client.get("/.local-study/demo.sqlite3").status_code == 404
    assert client.get("/admin", headers={"host": "example.com"}).status_code == 400
    assert client.post("/start", json={}, headers={"Origin":"https://example.com"}).status_code == 403
    start = dict(consent=True, age_confirmed=True, access_code="local", experiment_version="demo")
    with patch.object(api.random, "choice", lambda choices: choices[0]):
        info = client.post("/start", json=start).json()
    auth = {k: info[k] for k in ("session_id","session_token")}
    records = []
    for i in range(1,4):
        r = client.post("/chat",json=dict(**auth, task_index=i, prompt="sample"))
        events = [json.loads(line) for line in r.text.splitlines()]
        assert events[0]["server_ms"] >= 2000 and events[-1]["type"] == "done", events[-1]
        records.append(dict(task_index=i, final_answer="ok"))
    body = dict(**auth, survey={k:4 for k in api.SCALES},task_records=records)
    for _ in range(2):
        assert client.post("/complete",json=body).json()["ok"]
    assert client.post("/resume",json=dict(session_id=auth["session_id"],session_token="bad")).status_code == 403
    resumed=client.post("/resume",json=auth).json()
    assert resumed["status"] == "completed" and len(resumed["turns"]) == 3
    report = client.get("/research/summary", headers=headers).json()
    assert report["turns"] == 3 and report["groups"][0]["completed"] == 1
    assert report["calls"]["attempts"] == 3 and report["calls"]["failed"] == 0
    assert report["quality"]["incomplete_tasks"] == 0
    assert report["recent"][0]["id"] == auth["session_id"]
    assert "session_token" not in report["recent"][0]
    assert client.get("/research/summary?status=started",headers=headers).json()["turns"] == 0
    assert client.get("/research/summary?condition=bad",headers=headers).status_code == 400
    assert client.get("/research/summary?version=demo",headers=headers).json()["turns"] == 3
    assert client.get("/research/backup").status_code == 403
    import sqlite3
    snapshot = sqlite3.connect(":memory:")
    backup = client.get("/research/backup?status=started",headers=headers)
    assert backup.is_success and backup.content.startswith(b"SQLite format 3")
    snapshot.deserialize(backup.content)
    assert snapshot.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    assert snapshot.execute("SELECT COUNT(*) FROM experiment_chat_turns").fetchone()[0] == 3
    snapshot.close()
    for name,count in (("sessions",1),("turns",3),("quality",1)):
        r = client.get("/research/"+name, headers=headers)
        assert len(list(csv.DictReader(io.StringIO(r.text)))) == count
        assert auth["session_token"] not in r.text
    assert not (Path(temp)/"deepseek.sqlite3").exists()
    from openpyxl import load_workbook
    import desktop_support as desktop
    desktop.STATE = Path(temp)
    assert client.get("/research/excel").status_code == 403
    book = load_workbook(io.BytesIO(client.get("/research/excel",headers=headers).content))
    assert [s.max_row for s in book] == [2, 4, 2]
    assert "session_token" not in [c.value for c in book.worksheets[0][1]]
    from types import SimpleNamespace
    app.state.desktop_server = SimpleNamespace(should_exit=False)
    def login(value):
        return client.post("/desktop/login",json={"ticket":value})
    ticket = desktop.issue_ticket()
    assert login("wrong").status_code == 403
    assert login(ticket).json()["token"] == "test-admin"
    assert login(ticket).status_code == 403
    assert client.post("/desktop/control",json={"action":"stop"}).status_code == 403
    assert client.post("/desktop/control",headers=headers,json={"action":"stop"}).status_code == 200
    assert app.state.desktop_server.should_exit
    print("Local pilot passed: 3 timed replies, saved questionnaire, retry, dashboard and CSV.")
