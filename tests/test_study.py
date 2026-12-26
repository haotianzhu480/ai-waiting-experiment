"""Use a disposable empty PostgreSQL test database only. No provider calls."""
import json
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

    client = TestClient(api.app)
    assert client.get("/health").status_code == 200
    start = dict(consent=True, age_confirmed=True, experiment_version="ci")
    assert client.post("/start", json=start).status_code == 403
    start["access_code"] = api.STUDY_ACCESS_CODE
    groups = set()
    real_client = httpx.AsyncClient

    def fake_stream(request):
        data = json.loads(request.content)
        text = data["messages"][-1]["content"]
        line = 'data: {"choices":[{"delta":{"content":"test"}}]}\n\n'
        return httpx.Response(200, text=line + ("" if text == "cut" else "data: [DONE]\n\n"))

    def mock_client(**kwargs):
        return real_client(transport=httpx.MockTransport(fake_stream), **kwargs)

    for _ in range(6):
        info = client.post("/start", json=start).json()
        groups.add(info["condition"])
        auth = {k: info[k] for k in ("session_id", "session_token")}
        body = dict(**auth, survey={k: 4 for k in api.SCALES},
                    task_records=[dict(task_index=i, final_answer="test") for i in (1, 2, 3)])
        assert client.post("/complete", json=body).status_code == 409
        assert client.post("/complete", json=dict(body, survey={})).status_code == 400
        with patch.object(httpx, "AsyncClient", mock_client):
            for i in (0, 1, 2, 3):
                payload = dict(**auth, prompt="test" if i else "cut", task_index=i or 1)
                res = client.post("/chat", json=payload)
                events = [json.loads(row) for row in res.text.splitlines()]
                assert events[0]["server_ms"] >= info["delay_seconds"] * 1000
                assert events[-1]["type"] == ("done" if i else "error")
        assert client.post("/complete", json=body).json()["ok"]
        body["survey"]["boredom"] = 6
        assert client.post("/complete", json=body).json()["ok"]
    assert len(groups) == 6
    with api.db() as db:
        assert db.execute("SELECT count(*) n FROM experiment_chat_turns").fetchone()["n"] == 18
        assert db.execute("""SELECT count(*) n FROM experiment_sessions WHERE status='completed'
                           AND survey_json->>'boredom'='4'""").fetchone()["n"] == 6
    print("Six groups, 18 saved turns, 6 truncated turns rejected, 6 immutable receipts")


if __name__ == "__main__":
    run()
