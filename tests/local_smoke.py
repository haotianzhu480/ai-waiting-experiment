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
    report = client.get("/research/summary", headers=headers).json()
    assert report["turns"] == 3 and report["groups"][0]["completed"] == 1
    for name,count in (("sessions",1),("turns",3)):
        r = client.get("/research/"+name, headers=headers)
        assert len(list(csv.DictReader(io.StringIO(r.text)))) == count
        assert auth["session_token"] not in r.text
    assert not (Path(temp)/"deepseek.sqlite3").exists()
    print("Local pilot passed: 3 timed replies, saved questionnaire, retry, dashboard and CSV.")
