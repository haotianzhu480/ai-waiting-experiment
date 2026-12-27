"""Use a disposable empty PostgreSQL test database only. No provider calls."""
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from backend import main as api


def run():
    assert api.DATABASE_URL.endswith("/ai_waiting_ci")
    with api.db() as db:
        db.execute(Path("backend/schema.sql").read_text())
        assert db.execute("SELECT count(*) n FROM experiment_sessions").fetchone()["n"] == 0

    api.ensure_request_schema()
    client = TestClient(api.app)
    assert client.get("/health").status_code == 200
    start = dict(consent=True, age_confirmed=True, experiment_version="ci")
    assert client.post("/start", json=start).status_code == 403
    start["access_code"] = api.STUDY_ACCESS_CODE
    real_client = httpx.AsyncClient

    def fake_stream(request):
        data = json.loads(request.content)
        text = data["messages"][-1]["content"]
        line = 'data: {"choices":[{"delta":{"content":"test"}}]}\n\n'
        return httpx.Response(200, text=line + ("" if text == "cut" else "data: [DONE]\n\n"))

    def mock_client(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(fake_stream), **kwargs)

    def exercise(_):
        client = TestClient(api.app)
        begin = dict(start, start_id=str(uuid.uuid4()))
        info = client.post("/start", json=begin).json()
        assert client.post("/start", json=begin).json() == info
        auth = {k: info[k] for k in ("session_id", "session_token")}
        body = dict(**auth, survey={k: 4 for k in api.SCALES},
                    event_log=[dict(type="first_text_dom", hidden=False, client_ms=2100)],
                    task_records=[dict(task_index=i, final_answer="test") for i in (1, 2, 3)])
        assert client.post("/complete", json=body).status_code == 409
        assert client.post("/complete", json=dict(body, survey={})).status_code == 400
        for i in (0, 1, 2, 3):
            payload = dict(**auth, prompt="test" if i else "cut", task_index=i or 1, request_id=str(uuid.uuid4()))
            res = client.post("/chat", json=payload)
            events = [json.loads(row) for row in res.text.splitlines()]
            assert events[0]["server_ms"] >= info["delay_seconds"] * 1000
            assert events[-1]["type"] == ("done" if i else "error")
            again = client.post("/chat", json=payload)
            if i:
                replay = [json.loads(row) for row in again.text.splitlines()]
                assert replay[0]["type"] == "recovered" and replay[-1]["replayed"]
            else:
                assert again.status_code == 409 and again.json()["code"] == "attempt_failed"
        assert client.post("/complete", json=body).json()["ok"]
        body["survey"]["boredom"] = 6
        assert client.post("/complete", json=body).json()["ok"]
        return info["condition"]

    with patch.object(httpx, "AsyncClient", mock_client), ThreadPoolExecutor(max_workers=6) as pool:
        groups = set(pool.map(exercise, range(6)))
    assert len(groups) == 6
    with api.db() as db:
        assert db.execute("SELECT count(*) n FROM experiment_chat_turns").fetchone()["n"] == 18
        assert db.execute("SELECT count(*) n FROM experiment_chat_requests").fetchone()["n"] == 24
        assert api.usage(db)["failed"] == 6
        assert db.execute("""SELECT count(*) n FROM experiment_sessions WHERE status='completed'
                           AND survey_json->>'boredom'='4'""").fetchone()["n"] == 6
    print("Six groups, 18 saved turns, 6 truncated turns rejected, 6 immutable receipts")


if __name__ == "__main__":
    run()
