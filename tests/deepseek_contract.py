"""Check request shape in an isolated process. No external model calls."""
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient
from local import ORIGIN, build

with tempfile.TemporaryDirectory() as tmp:
    app = build(True, "dummy-fixture", "test-admin", Path(tmp))
    from backend import main as api
    client = TestClient(app, base_url=ORIGIN)
    assert "dummy-fixture" not in client.get("/config.js").text
    with patch.object(api.random, "choice", lambda choices: choices[0]):
        start = client.post("/start", json=dict(consent=True, age_confirmed=True, access_code="local")).json()
    real = httpx.AsyncClient
    def provider(request):
        data = json.loads(request.content)
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["Authorization"] == "Bearer dummy-fixture"
        assert "X-Pilot-Task" not in request.headers
        assert data["model"] == "deepseek-flash" and data["stream"]
        assert data["thinking"] == {"type":"disabled"}
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"hello"}}]}\n\ndata: [DONE]\n\n')
    def intercepted(**kwargs):
        kwargs["transport"] = httpx.MockTransport(provider)
        return real(**kwargs)
    with patch.object(httpx, "AsyncClient", intercepted):
        res = client.post("/chat", json=dict(**start, prompt="test", task_index=1))
        assert json.loads(res.text.splitlines()[-1])["type"] == "done"
    assert not (Path(tmp)/"demo.sqlite3").exists()
    print("DeepSeek request contract passed with intercepted HTTP.")
