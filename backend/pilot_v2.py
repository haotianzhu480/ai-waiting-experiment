"""Version 2 natural-waiting pilot. Standardized replies; never calls an AI provider."""
import asyncio
import csv
import io
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Request
from fastapi.responses import Response

DESIGN = json.loads(Path(__file__).with_name("pilot_design.json").read_text(encoding="utf-8-sig"))
VERSION = DESIGN["version"]
DELAYS = DESIGN["delays"]
SEQUENCES = DESIGN["sequences"]


def now():
    return datetime.now(timezone.utc)


def parse_time(value):
    return datetime.fromisoformat(value)


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def unpack(value):
    return json.loads(value) if value else {}


def database(api):
    return getattr(api,'pilot_db',api.db)()


def ensure_schema(api):
    schema = Path(__file__).with_name("pilot_schema.sql").read_text(encoding="utf-8-sig")
    with database(api) as conn:
        conn.execute(api.LOCK_SQL)
        for statement in schema.split(";"):
            if statement.strip():
                conn.execute(statement)


async def wait_until(deadline):
    while (remaining := (deadline-now()).total_seconds()) > 0:
        await asyncio.sleep(remaining)


def session(conn, body, api):
    sid, token = api.request_id(body.get("session_id")), api.request_id(body.get("session_token"))
    if not sid or not token:
        return None
    return conn.execute("SELECT * FROM waiting_pilot_sessions WHERE id=%s AND session_token=%s", (sid, token)).fetchone()


def public_state(conn, row):
    trials = conn.execute("SELECT trial_index, request_id, released_at, recorded_at FROM waiting_pilot_trials WHERE session_id=%s ORDER BY trial_index", (row["id"],)).fetchall()
    return dict(session_id=row["id"], session_token=row["session_token"], study_version=row["study_version"],
                task_ids=SEQUENCES[row["sequence_index"]], status=row["status"],
                trials=[dict(index=t["trial_index"], request_id=t["request_id"],
                             released=bool(t["released_at"]), recorded=bool(t["recorded_at"])) for t in trials])


def choice_set(name):
    return {row[0] for row in DESIGN[name]}


def valid_list(value, allowed):
    return isinstance(value, list) and 0 < len(value) <= len(allowed) and all(isinstance(x, str) and x in allowed for x in value) and len(value) == len(set(value))


def normalize_record(body):
    answer, t = body.get("final_answer"), body.get("telemetry")
    if not isinstance(answer, str) or not 1 <= len(answer.strip()) <= 2000 or not isinstance(t, dict):
        return None
    if any(type(t.get(k)) is not bool for k in ("recovered", "initial_hidden", "hidden_first")):
        return None
    ms = t.get("client_ms")
    if t["recovered"]:
        ms = None
    elif type(ms) is not int or not 0 <= ms <= 3600000:
        return None
    events = t.get("visibility_events")
    if not isinstance(events, list) or len(events) > 200:
        return None
    clean = []
    last_ms = 0
    for entry in events:
        if not isinstance(entry, dict) or type(entry.get("ms")) is not int or type(entry.get("hidden")) is not bool:
            return None
        elapsed = entry["ms"]
        if elapsed < last_ms or not 0 <= elapsed <= 3600000 or (ms is not None and elapsed > ms):
            return None
        clean.append(dict(ms=elapsed, hidden=entry["hidden"]))
        last_ms = elapsed
    # Page visibility is a technical proxy, not evidence of the activity or attention itself.
    hidden_ms = None
    if ms is not None:
        hidden_ms, previous, hidden = 0, 0, t["initial_hidden"]
        for e in clean:
            if hidden:
                hidden_ms += e["ms"] - previous
            previous, hidden = e["ms"], e["hidden"]
        if hidden:
            hidden_ms += ms-previous
    return dict(final_answer=answer.strip(), client_ms=ms, hidden_ms=hidden_ms,
                initial_hidden=t["initial_hidden"], hidden_first=t["hidden_first"], recovered=t["recovered"],
                visibility_events=clean)


def normalize_survey(value):
    if not isinstance(value, dict):
        return None
    activities, reasons = value.get("activities"), value.get("reasons")
    if not valid_list(activities, choice_set("activities")) or not valid_list(reasons, choice_set("reasons")):
        return None
    if value.get("primary") not in activities or not isinstance(value.get("engagement"),str) or value["engagement"] not in choice_set("engagement"):
        return None
    estimate = value.get("estimate_seconds")
    if type(value.get("estimate_unknown")) is not bool:
        return None
    if value["estimate_unknown"]:
        estimate = None
    elif type(estimate) is not int or not 0 <= estimate <= 600:
        return None
    ratings = value.get("ratings")
    if not isinstance(ratings, dict) or any(type(ratings.get(k)) is not int or not 1 <= ratings[k] <= 7 for k, *_ in DESIGN["scales"]):
        return None
    note = value.get("note", "")
    if not isinstance(note, str) or len(note) > 500:
        return None
    return dict(activities=activities, reasons=reasons, primary=value["primary"], engagement=value["engagement"],
                estimate_seconds=estimate, estimate_unknown=value["estimate_unknown"],
                ratings={k:ratings[k] for k, *_ in DESIGN["scales"]}, note=note.strip())


def install(api):
    app = api.app

    @app.on_event("startup")
    def migrate_pilot():
        ensure_schema(api)

    @app.post("/pilot/start")
    async def start(request: Request):
        body = await request.json()
        if not isinstance(body, dict) or body.get("consent") is not True or body.get("age_confirmed") is not True:
            return api.error("请确认年龄及知情同意。")
        if not api.STUDY_ACCESS_CODE or body.get("access_code") != api.STUDY_ACCESS_CODE:
            return api.error("参与码不正确或未配置。",403)
        if body.get("study_version") != VERSION:
            return api.error("页面与实验版本不一致，请刷新页面。",409)
        start_id = api.request_id(body.get("start_id"))
        if not start_id:
            return api.error("请求编号无效。")
        with database(api) as conn:
            conn.execute(api.LOCK_SQL)
            row = conn.execute("SELECT * FROM waiting_pilot_sessions WHERE start_id=%s", (start_id,)).fetchone()
            if row:
                return public_state(conn, row)
            if conn.execute("SELECT count(*) n FROM waiting_pilot_sessions WHERE created_at >= %s", (api.day_start(),)).fetchone()["n"] >= api.START_LIMIT:
                return api.error("今天的预实验名额已满。",429)
            rows = conn.execute("SELECT assigned_delay,sequence_index,count(*) n FROM waiting_pilot_sessions WHERE study_version=%s GROUP BY assigned_delay, sequence_index", (VERSION,)).fetchall()
            counts = {(d,i):0 for d in DELAYS for i in range(len(SEQUENCES))}
            for r in rows:
                counts[(r["assigned_delay"],r["sequence_index"])] = r["n"]
            totals = {d:sum(counts[(d,i)] for i in range(len(SEQUENCES))) for d in DELAYS}
            delay = random.choice([d for d in DELAYS if totals[d]==min(totals.values())])
            minimum = min(counts[(delay,i)] for i in range(len(SEQUENCES)))
            seq = random.choice([i for i in range(len(SEQUENCES)) if counts[(delay,i)]==minimum])
            sid, token = str(uuid.uuid4()), str(uuid.uuid4())
            conn.execute("INSERT INTO waiting_pilot_sessions(id,session_token,start_id,study_version,assigned_delay,sequence_index,status,created_at) VALUES(%s,%s,%s,%s,%s,%s,'started',%s)",
                         (sid,token,start_id,VERSION,delay,seq,now().isoformat()))
            return public_state(conn, conn.execute("SELECT * FROM waiting_pilot_sessions WHERE id=%s",(sid,)).fetchone())

    @app.post("/pilot/resume")
    async def resume(request: Request):
        body = await request.json()
        if not isinstance(body, dict):
            return api.error("请求格式有误。")
        with database(api) as conn:
            row = session(conn, body, api)
            if not row:
                return api.error("会话无效。",403)
            return public_state(conn, row)

    @app.post("/pilot/response")
    async def response(request: Request):
        body = await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        index, rid = body.get("trial_index"), api.request_id(body.get("request_id"))
        if type(index) is not int or index not in (1,2) or not rid:
            return api.error("任务或请求编号有误。")
        with database(api) as conn:
            conn.execute(api.LOCK_SQL)
            row = session(conn, body, api)
            if not row or row["status"]!="started":
                return api.error("会话不可用。",403)
            sid = row["id"]
            material = SEQUENCES[row["sequence_index"]][index-1]
            trial = conn.execute("SELECT * FROM waiting_pilot_trials WHERE session_id=%s AND trial_index=%s",(sid,index)).fetchone()
            replayed = trial is not None
            if trial:
                if trial["request_id"] != rid:
                    return api.error("请使用原请求编号恢复该任务。",409)
                deadline = parse_time(trial["eligible_at"])
            else:
                if index == 2 and not conn.execute("SELECT 1 FROM waiting_pilot_trials WHERE session_id=%s AND trial_index=1 AND recorded_at IS NOT NULL",(sid,)).fetchone():
                    return api.error("请先完成上一任务。",409)
                if conn.execute("SELECT 1 FROM waiting_pilot_trials WHERE request_id=%s",(rid,)).fetchone():
                    return api.error("请求编号冲突。",409)
                stamp = now()
                deadline = stamp+timedelta(seconds=row["assigned_delay"])
                conn.execute("INSERT INTO waiting_pilot_trials(session_id,trial_index,material_id,request_id,requested_at,eligible_at) VALUES(%s,%s,%s,%s,%s,%s)",
                             (sid,index,material,rid,stamp.isoformat(),deadline.isoformat()))
        await wait_until(deadline)
        with database(api) as conn:
            conn.execute(api.LOCK_SQL)
            trial = conn.execute("SELECT * FROM waiting_pilot_trials WHERE session_id=%s AND trial_index=%s",(sid,index)).fetchone()
            if trial["released_at"]:
                server_ms = trial["server_ms"]
                replayed = True
            else:
                stamp = now()
                server_ms = round((stamp-parse_time(trial["requested_at"])).total_seconds()*1000)
                conn.execute("UPDATE waiting_pilot_trials SET released_at=%s,server_ms=%s WHERE session_id=%s AND trial_index=%s",
                             (stamp.isoformat(),server_ms,sid,index))
        return dict(response=DESIGN["tasks"][material]["response"], server_ms=server_ms, replayed=replayed)

    @app.post("/pilot/record")
    async def record(request: Request):
        body = await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        index, rid = body.get("trial_index"), api.request_id(body.get("request_id"))
        data = normalize_record(body)
        if type(index) is not int or index not in (1,2) or not rid or not data:
            return api.error("请填写最终答案并检查记录。")
        with database(api) as conn:
            conn.execute(api.LOCK_SQL)
            row = session(conn, body, api)
            if not row:
                return api.error("会话无效。",403)
            trial = conn.execute("SELECT * FROM waiting_pilot_trials WHERE session_id=%s AND trial_index=%s AND request_id=%s",(row["id"],index,rid)).fetchone()
            if not trial or not trial["released_at"]:
                return api.error("请先读取回复。",409)
            if not trial["recorded_at"]:
                if row["status"]!="started":
                    return api.error("会话已结束。",409)
                conn.execute("UPDATE waiting_pilot_trials SET recorded_at=%s,response_json=%s WHERE session_id=%s AND trial_index=%s",
                             (now().isoformat(),pack(data),row["id"],index))
        return {"ok":True}

    @app.post("/pilot/complete")
    async def complete(request: Request):
        body = await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        surveys = body.get("surveys")
        background = body.get("background")
        if not isinstance(surveys,list) or len(surveys)!=2 or not isinstance(background,dict):
            return api.error("请完成两个任务的体验反馈。")
        cleaned = [normalize_survey(s) for s in surveys]
        if any(s is None for s in cleaned) or any(background.get(k) not in values for k,values in DESIGN["background"].items()):
            return api.error("请检查全部必答问题。")
        note = background.get("note","")
        if not isinstance(note,str) or len(note)>1000:
            return api.error("补充说明过长。")
        bg = {k:background[k] for k in DESIGN["background"]}
        bg["note"] = note.strip()
        with database(api) as conn:
            conn.execute(api.LOCK_SQL)
            row = session(conn,body,api)
            if not row:
                return api.error("会话无效。",403)
            if row["status"]=="started":
                count=conn.execute("SELECT count(*) n FROM waiting_pilot_trials WHERE session_id=%s AND recorded_at IS NOT NULL",(row["id"],)).fetchone()["n"]
                if count!=2:
                    return api.error("仍有任务未记录。",409)
                for i,s in enumerate(cleaned,1):
                    conn.execute("UPDATE waiting_pilot_trials SET survey_json=%s WHERE session_id=%s AND trial_index=%s",(pack(s),row["id"],i))
                conn.execute("UPDATE waiting_pilot_sessions SET status='completed',completed_at=%s,background_json=%s WHERE id=%s",
                             (now().isoformat(),pack(bg),row["id"]))
        return {"ok":True,"session_id":row["id"]}


def report(conn, kind):
    if kind == "pilot-excel":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        book=Workbook()
        book.remove(book.active)
        numeric={"assigned_delay_s","sequence_index","trial_index","server_ms","client_dom_ms","page_hidden_ms","visibility_changes","estimate_seconds",*[s[0] for s in DESIGN["scales"]]}
        flags={"initial_hidden","hidden_first","recovered","estimate_unknown"}
        for name,title in (("pilot-sessions","参与会话"),("pilot-trials","任务与反馈")):
            sheet=book.create_sheet(title)
            rows=list(csv.reader(io.StringIO(report(conn,name).body.decode("utf-8-sig"))))
            sheet.append(rows[0])
            for row in rows[1:]:
                sheet.append([int(v) if v and key in numeric else (v=="True") if v and key in flags else v or None
                              for key,v in zip(rows[0],row)])
            sheet.freeze_panes="B2"
            sheet.auto_filter.ref=sheet.dimensions
            for cell in sheet[1]:
                cell.fill=PatternFill("solid",fgColor="354D8A")
                cell.font=Font(bold=True,color="FFFFFF")
                sheet.column_dimensions[cell.column_letter].width=42 if cell.column==1 else max(18,len(cell.value)+2)
        output=io.BytesIO()
        book.save(output)
        return Response(output.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    sessions = conn.execute("SELECT id,study_version,assigned_delay,sequence_index,status,created_at,completed_at,background_json FROM waiting_pilot_sessions ORDER BY created_at").fetchall()
    trials = conn.execute("SELECT session_id,trial_index,material_id,requested_at,released_at,server_ms,recorded_at,response_json,survey_json FROM waiting_pilot_trials ORDER BY session_id,trial_index").fetchall()
    if kind == "pilot-summary":
        groups=[]
        for delay in DELAYS:
            rows=[s for s in sessions if s["assigned_delay"]==delay]
            ids={s["id"] for s in rows}
            ts=[t for t in trials if t["session_id"] in ids]
            records=[unpack(t["response_json"]) for t in ts if t["recorded_at"]]
            groups.append(dict(delay=delay,started=len(rows),completed=sum(s["status"]=="completed" for s in rows),
                               saved=len(records),hidden=sum(r.get("hidden_first") is True for r in records),
                               recovered=sum(r.get("recovered") is True for r in records),
                               late=sum(t["server_ms"] is not None and t["server_ms"]>delay*1000+500 for t in ts)))
        return dict(version=VERSION,groups=groups)
    output=io.StringIO()
    writer=csv.writer(output)
    if kind=="pilot-sessions":
        keys=list(DESIGN["background"])
        writer.writerow(["session_id","version","assigned_delay_s","sequence_index","status","created_at","completed_at",*keys])
        for s in sessions:
            bg=unpack(s["background_json"])
            writer.writerow([s[k] for k in ("id","study_version","assigned_delay","sequence_index","status","created_at","completed_at")]+[bg.get(k) for k in keys])
    elif kind=="pilot-trials":
        scale_keys=[s[0] for s in DESIGN["scales"]]
        writer.writerow(["session_id","version","assigned_delay_s","trial_index","material_id","task_type","scenario","requested_at","released_at","server_ms","recorded_at","client_dom_ms","page_hidden_ms","initial_hidden","hidden_first","recovered","visibility_changes","estimate_seconds","estimate_unknown","primary","activities","engagement","reasons",*scale_keys])
        by_id={s["id"]:s for s in sessions}
        for t in trials:
            s=by_id[t["session_id"]]
            material=DESIGN["tasks"].get(t["material_id"],{})
            rec,survey=unpack(t["response_json"]),unpack(t["survey_json"])
            writer.writerow([s["id"],s["study_version"],s["assigned_delay"],t["trial_index"],t["material_id"],material.get("type"),material.get("scenario"),
                             t["requested_at"],t["released_at"],t["server_ms"],t["recorded_at"],
                             rec.get("client_ms"),rec.get("hidden_ms"),rec.get("initial_hidden"),rec.get("hidden_first"),rec.get("recovered"),
                             len(rec["visibility_events"]) if "visibility_events" in rec else None,
                             survey.get("estimate_seconds"),survey.get("estimate_unknown"),survey.get("primary"),";".join(survey.get("activities",[])),survey.get("engagement"),";".join(survey.get("reasons",[])),
                             *[survey.get("ratings",{}).get(k) for k in scale_keys]])
    else:
        return Response(status_code=404)
    return Response("\ufeff"+output.getvalue(),media_type="text/csv")
