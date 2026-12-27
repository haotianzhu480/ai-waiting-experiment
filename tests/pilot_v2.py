"""Pilot 2.0 fixture: real 5-second holds, counterbalancing and immutable data. No model calls."""
import csv
import io
import json
import os
import tempfile
import uuid
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

def uid():
    return str(uuid.uuid4())

def exercise(api, client, access, local=False):
    pilot=api.pilot_v2
    with pilot.database(api) as db:
        assert db.execute("SELECT count(*) n FROM waiting_pilot_sessions").fetchone()["n"]==0
    group=defaultdict(set)
    starts=[]
    with patch.object(pilot.random,"choice",lambda values:values[0]):
        for i in range(12):
            body=dict(consent=True,age_confirmed=True,access_code=access,study_version=pilot.VERSION,start_id=uid())
            res=client.post("/pilot/start",json=body)
            assert res.is_success,res.text
            data=res.json()
            assert client.post("/pilot/start",json=body).json()==data
            assert "assigned_delay" not in data and "sequence_index" not in data
            seq=data["task_ids"]
            assert len(seq)==2 and pilot.DESIGN["tasks"][seq[0]]["type"]!=pilot.DESIGN["tasks"][seq[1]]["type"]
            starts.append(data)
    with pilot.database(api) as db:
        for row in db.execute("SELECT assigned_delay,sequence_index FROM waiting_pilot_sessions").fetchall():
            group[row["assigned_delay"]].add(row["sequence_index"])
    assert dict(group)=={d:{0,1,2,3} for d in [5,20,45]}
    auth={k:starts[0][k] for k in ("session_id","session_token")}
    def message(i):
        return dict(**auth,trial_index=i,request_id=uid())
    p1,p2=message(1),message(2)
    assert client.post("/pilot/response",json=p2).status_code==409
    a=client.post("/pilot/response",json=p1)
    assert a.is_success,a.text
    assert a.json()["server_ms"]>=4999 and not a.json()["replayed"]
    replay=client.post("/pilot/response",json=p1).json()
    assert replay["replayed"] and replay["response"]==a.json()["response"]
    assert client.post("/pilot/response",json=dict(p1,request_id=uid())).status_code==409
    telemetry=dict(initial_hidden=False,hidden_first=False,client_ms=5200,recovered=False,
                   visibility_events=[dict(ms=1000,hidden=True),dict(ms=3000,hidden=False)])
    record=dict(p1,final_answer="test answer",telemetry=telemetry)
    assert client.post("/pilot/record",json=record).json()["ok"]
    assert client.post("/pilot/record",json=dict(record,final_answer="changed")).json()["ok"]
    b=client.post("/pilot/response",json=p2)
    assert b.is_success and b.json()["server_ms"]>=4999
    assert client.post("/pilot/record",json=dict(p2,final_answer="task two",telemetry=dict(telemetry,recovered=True))).json()["ok"]
    resumed=client.post("/pilot/resume",json=auth).json()
    assert all(t["recorded"] for t in resumed["trials"])
    assert client.post("/pilot/resume",json=dict(auth,session_token=uid())).status_code==403
    survey=dict(activities=["watch","think"],primary="watch",reasons=["short"],engagement="none",estimate_seconds=5,estimate_unknown=False,
                ratings={s[0]:4 for s in pilot.DESIGN["scales"]})
    bg=dict(age="18-20",device="computer",frequency="weekly",context="campus")
    assert client.post("/pilot/complete",json=dict(auth,surveys=[dict(survey,primary="social"),survey],background=bg)).status_code==400
    body=dict(auth,surveys=[survey,survey],background=bg)
    assert client.post("/pilot/complete",json=body).json()["ok"]
    assert client.post("/pilot/complete",json=dict(body,background=dict(bg,age="24+"))).json()["ok"]
    with pilot.database(api) as db:
        rows=db.execute("SELECT * FROM waiting_pilot_trials WHERE session_id=%s ORDER BY trial_index",(auth["session_id"],)).fetchall()
        assert len(rows)==2
        rec=json.loads(rows[0]["response_json"])
        assert rec["final_answer"]=="test answer" and rec["hidden_ms"]==2000 and rec["client_ms"]==5200
        rec=json.loads(rows[1]["response_json"])
        assert rec["client_ms"] is None and rec["hidden_ms"] is None
        for row in rows:
            assert (datetime.fromisoformat(row["eligible_at"])-datetime.fromisoformat(row["requested_at"])).total_seconds()==5
        assert json.loads(db.execute("SELECT background_json FROM waiting_pilot_sessions WHERE id=%s",(auth["session_id"],)).fetchone()["background_json"])["age"]=="18-20"
    if local:
        h={"Authorization":"Bearer fixture"}
        assert client.get("/research/pilot-summary").status_code==403
        stats=client.get("/research/pilot-summary",headers=h).json()
        assert stats["groups"][0]["completed"]==1
        text=client.get("/research/pilot-trials",headers=h).text
        assert auth["session_token"] not in text and "test answer" not in text
        assert len(list(csv.DictReader(io.StringIO(text.lstrip("\ufeff")))))==2
        assert client.get("/pilot/").is_success and client.get("/pilot/app.js").is_success
        import sqlite3
        snap=sqlite3.connect(":memory:")
        snap.deserialize(client.get("/research/pilot-backup",headers=h).content)
        assert snap.execute("SELECT count(*) FROM waiting_pilot_sessions").fetchone()[0]==12
        assert snap.execute("SELECT count(*) FROM sqlite_master WHERE name='experiment_sessions'").fetchone()[0]==0
        from openpyxl import load_workbook
        book=load_workbook(io.BytesIO(client.get("/research/pilot-excel",headers=h).content))
        assert [s.max_row for s in book]==[13,3]
        assert book.worksheets[1]["C2"].value==5
        snap.close()
    print("2.0 pilot passed: 12 balanced allocations, two real timed standardized responses, replay, visibility, immutable survey and independent exports.")

if __name__=="__main__":
    if os.getenv("PILOT_TEST_POSTGRES"):
        from backend import main as api
        assert api.DATABASE_URL.endswith("/ai_waiting_ci")
        api.pilot_v2.ensure_schema(api)
        exercise(api,TestClient(api.app),api.STUDY_ACCESS_CODE)
    else:
        from local import ORIGIN,build
        with tempfile.TemporaryDirectory() as tmp:
            app=build(False,"","fixture",Path(tmp))
            from backend import main as api
            exercise(api,TestClient(app,base_url=ORIGIN),"local",True)
