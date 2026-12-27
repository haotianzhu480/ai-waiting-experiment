"""Exercise admission limits using a temporary SQLite database and no remote AI."""
import json
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from local import ORIGIN, build

def uid():
    return str(uuid.uuid4())

with tempfile.TemporaryDirectory() as tmp:
    app = build(False, "", "test-admin", Path(tmp))
    from backend import main as api
    api.SESSION_LIMIT, api.DAILY_LIMIT, api.CONCURRENT_LIMIT, api.START_LIMIT = 2, 3, 1, 2
    provider_calls = []
    def provider(request):
        prompt = json.loads(request.content)["messages"][-1]["content"]
        provider_calls.append(prompt)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"ok"}}]}\n\n' +
                               ("" if prompt == "cut" else "data: [DONE]\n\n"))
    api.provider_transport = httpx.MockTransport(provider)
    client = TestClient(app, base_url=ORIGIN)
    start = dict(consent=True, age_confirmed=True, access_code="local", start_id=uid())
    with patch.object(api.random, "choice", lambda choices: choices[0]):
        a = client.post("/start", json=start).json()
        assert client.post("/start", json=start).json() == a
        b = client.post("/start", json=dict(start, start_id=uid())).json()
    assert client.post("/start", json=dict(start, start_id=uid())).json()["code"] == "start_limit"
    with patch.object(api, "START_LIMIT", 3):
        c = client.post("/start", json=dict(start, start_id=uid())).json()

    def payload(session, prompt="ok"):
        return dict(session_id=session["session_id"], session_token=session["session_token"],
                    request_id=uid(), task_index=1, prompt=prompt)

    p = payload(a)
    assert json.loads(client.post("/chat", json=p).text.splitlines()[-1])["type"] == "done"
    assert json.loads(client.post("/chat", json=p).text.splitlines()[0])["type"] == "recovered"
    assert client.post("/chat", json=dict(p, prompt="changed")).json()["code"] == "request_conflict"
    cut = payload(a, "cut")
    assert json.loads(client.post("/chat", json=cut).text.splitlines()[-1])["type"] == "error"
    assert client.post("/chat", json=cut).json()["code"] == "attempt_failed"
    assert client.post("/chat", json=payload(a)).json()["code"] == "session_limit"

    # Simulate another worker's outstanding reservation. No external request is started.
    pending = payload(b)
    fp = api.hashlib.sha256(json.dumps([1,"ok",[]], ensure_ascii=False,
                                      separators=(",",":")).encode()).hexdigest()
    with api.db() as conn:
        conn.execute("INSERT INTO experiment_chat_requests(request_id,session_id,fingerprint,status,created_at) VALUES(%s,%s,%s,'running',%s)",
                     (pending["request_id"], b["session_id"], fp, api.utcnow()))
    assert client.post("/chat", json=pending).json()["code"] == "in_progress"
    with patch.object(api, "DAILY_LIMIT", 4):
        assert client.post("/chat", json=payload(c)).json()["code"] == "busy"
    with api.db() as conn:
        conn.execute("UPDATE experiment_chat_requests SET created_at=%s WHERE request_id=%s",
                     ((datetime.now(timezone.utc)-timedelta(seconds=api.LEASE_SECONDS+1)).isoformat(),pending["request_id"]))
    # Daily budget is still exhausted, including the expired reservation.
    # Pin day_start for the test near UTC midnight.
    with patch.object(api, "day_start", lambda: "2000-01-01T00:00:00+00:00"):
        assert client.post("/chat", json=pending).json()["code"] == "attempt_failed"
        assert client.post("/chat", json=payload(b)).json()["code"] == "daily_limit"
        report = client.get("/research/summary", headers={"Authorization":"Bearer test-admin"}).json()
        assert report["calls"]["attempts"] == 3 and report["calls"]["failed"] == 2
    assert provider_calls == ["ok", "cut"]
    print("Request limits: start replay, chat replay/conflict, failed/expired requests, session/day limits.")
