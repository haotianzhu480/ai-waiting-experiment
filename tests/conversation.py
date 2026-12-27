"""3.0 real-stream contract using a synthetic transport. Never calls external AI."""
import csv
import io
import json
import os
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient

def uid():
    return str(uuid.uuid4())

def exercise(api,client,access,local=False):
    module=api.conversation
    with api.db() as conn:
        baseline=api.usage(conn)["attempts"]
        assert conn.execute("SELECT count(*) n FROM conversation_sessions").fetchone()["n"]==0
    starts=[]
    with patch.object(module.random,"choice",lambda c:c[0]):
        for i in range(6):
            body=dict(study_version=module.VERSION,age_confirmed=True,consent=True,access_code=access,start_id=uid())
            r=client.post("/conversation/start",json=body)
            assert r.is_success,r.text
            assert client.post("/conversation/start",json=body).json()==r.json()
            assert "assigned_delay" not in r.json()
            starts.append(r.json())
    with api.db() as conn:
        counts=conn.execute("SELECT assigned_delay,count(*) n FROM conversation_sessions GROUP BY assigned_delay ORDER BY assigned_delay").fetchall()
        assert [(r["assigned_delay"],r["n"]) for r in counts]==[(5,2),(20,2),(45,2)]
    auth={k:starts[0][k] for k in ("session_id","session_token")}
    sent=[]
    real=httpx.AsyncClient
    def provider(request):
        data=json.loads(request.content);sent.append(data)
        if local:
            assert request.url.host=="api.deepseek.com"
            assert request.headers["Authorization"]=="Bearer fixture-key"
            assert data["model"]=="deepseek-flash" and data["thinking"]=={"type":"disabled"} and data["stream_options"]["include_usage"]
        assert data["max_tokens"]==700 and data["stream"]
        prompt=data["messages"][-1]["content"]
        line='data: {"choices":[{"delta":{"reasoning_content":"not shown"}}]}\n\n'
        line+='data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
        if prompt!="cut":
            line+='data: {"choices":[{"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":14,"completion_tokens":5}}\n\ndata: [DONE]\n\n'
        return httpx.Response(200,text=line)
    def intercept(**kwargs):
        kwargs["transport"]=httpx.MockTransport(provider)
        return real(**kwargs)

    def chat(prompt):
        body=dict(**auth,request_id=uid(),prompt=prompt)
        r=client.post("/conversation/chat",json=body)
        assert r.is_success,r.text
        return body,[json.loads(x) for x in r.text.splitlines()]
    t=dict(recovered=False,client_ms=5100,hidden_first=False,initial_hidden=False,visibility_events=[dict(ms=1000,hidden=True),dict(ms=2000,hidden=False)])
    rows=[]
    with patch.object(httpx,"AsyncClient",intercept):
        for i in range(3):
            p,events=chat("question "+str(i))
            assert events[0]["server_ms"]>=4999 and events[-1]["type"]=="done"
            assert "".join(e.get("delta","") for e in events)=="hello"
            replay=client.post("/conversation/chat",json=p)
            assert json.loads(replay.text.splitlines()[0])["type"]=="recovered"
            assert client.post("/conversation/chat",json=dict(p, prompt="changed")).status_code==409
            assert len(sent[-1]["messages"])==2+2*i
            if i:
                assert sent[-1]["messages"][-3]["content"]=="question "+str(i-1)
                assert sent[-1]["messages"][-2]["content"]=="hello"
            assert client.post("/conversation/chat",json=dict(auth,request_id=uid(),prompt="no record")).json()["code"]=="record_required"
            assert client.post("/conversation/record",json=dict(auth,request_id=p["request_id"],telemetry=t)).json()["ok"]
            rows.append(p["request_id"])
        p,events=chat("cut")
        assert events[-1]["type"]=="error"
        assert client.post("/conversation/chat",json=p).json()["code"]=="attempt_failed"
    assert len(sent)==4
    resp=client.post("/conversation/resume",json=auth).json()
    assert len(resp["turns"])==3 and all(r["recorded"] for r in resp["turns"])
    assert client.post("/conversation/resume",json=dict(auth,session_token=uid())).status_code==403
    survey=lambda rid:dict(request_id=rid,activities=["watch","think"],primary="watch",engagement="none",estimate_unknown=False,estimate_seconds=5,ratings={x[0]:4 for x in module.D["turn_scales"]})
    overall=dict(reasons=["short"],ratings={x[0]:4 for x in module.D["overall_scales"]},background=dict(age="18-20",device="phone",frequency="daily",context="campus"))
    body=dict(auth,turn_surveys=[survey(r) for r in rows],overall=overall)
    assert client.post("/conversation/complete",json=dict(body,turn_surveys=body["turn_surveys"][:2])).status_code==400
    assert client.post("/conversation/complete",json=body).json()["ok"]
    assert client.post("/conversation/complete",json=body).json()["ok"]
    with api.db() as conn:
        assert api.usage(conn)["attempts"]==baseline+4
        records=conn.execute("SELECT * FROM conversation_requests WHERE session_id=%s AND status='completed' ORDER BY turn_index",(auth["session_id"],)).fetchall()
        assert len(records)==3 and records[0]["prompt_tokens"]==14
        assert records[0]["assistant_response"]=="hello" and json.loads(records[0]["telemetry_json"])["hidden_ms"]==1000
    if local:
        h={"Authorization":"Bearer fixture"}
        assert client.get("/research/conversation-summary").status_code==403
        assert client.get("/research/conversation-summary",headers=h).json()["groups"][0]["completed"]==1
        csv_text=client.get("/research/conversation-turns",headers=h).text
        assert len(list(csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))))==4
        assert "question 0" not in csv_text and auth["session_token"] not in csv_text and "fixture-key" not in csv_text
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(client.get("/research/conversation-excel",headers=h).content))
        assert [s.max_row for s in book]==[7,5]
        assert client.get("/conversation/").is_success and client.get("/conversation/app.js").is_success
    print("3.0: balanced groups, live API shape, full multi-turn history, streaming, failed/replayed requests, shared limits and exports passed.")

if __name__=="__main__":
    if os.getenv("CONVERSATION_TEST_POSTGRES"):
        from backend import main as api
        assert api.DATABASE_URL.endswith("/ai_waiting_ci")
        api.ensure_request_schema()
        exercise(api,TestClient(api.app),api.STUDY_ACCESS_CODE)
    else:
        from local import build,ORIGIN
        with tempfile.TemporaryDirectory() as tmp:
            app=build(True,"fixture-key","fixture",Path(tmp))
            from backend import main as api
            exercise(api,TestClient(app,base_url=ORIGIN),"local",True)
