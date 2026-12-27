"""Live multi-turn single-context pilot, with durable admissions and timing."""
import asyncio
import csv
import io
import itertools
import json
import random
import time
import uuid
from pathlib import Path

import httpx
from fastapi import Request
from fastapi.responses import Response
if __package__:
    from . import pilot_v2 as helpers
else:
    import pilot_v2 as helpers

D = json.loads(Path(__file__).with_name("conversation_design.json").read_text(encoding="utf-8-sig"))
VERSION = D["version"]
MIN_TURNS, MAX_TURNS = D["min_turns"], D["max_turns"]
MAX_ATTEMPTS = 12
SYSTEM = "你是一名友好、实用的中文学习助手，帮助大学生制定切实可行的期末复习方案。根据对话历史回应当前问题，自然开展多轮对话。尽量简洁具体，每轮约150至300字；必要时可调整。不要主动提及模型品牌或技术供应商；如果用户明确询问，不要虚构身份。不要声称知道用户未提供的个人信息，不作时间或研究条件的推断。"


def pack(value):
    return helpers.pack(value)


def unpack(value):
    return helpers.unpack(value)


def session(conn, body, api):
    sid, token = api.request_id(body.get("session_id")), api.request_id(body.get("session_token"))
    if not sid or not token:
        return None
    return conn.execute("SELECT * FROM conversation_sessions WHERE id=%s AND session_token=%s",(sid,token)).fetchone()


def completed(conn, sid):
    return conn.execute("SELECT * FROM conversation_requests WHERE session_id=%s AND status='completed' ORDER BY turn_index",(sid,)).fetchall()


def state(conn, row):
    turns = [dict(request_id=t["request_id"],turn_index=t["turn_index"],prompt=t["prompt"],reply=t["assistant_response"],
                  recorded=bool(t["telemetry_json"])) for t in completed(conn,row["id"])]
    pending=conn.execute("SELECT request_id,prompt,status FROM conversation_requests WHERE session_id=%s AND turn_index=%s AND status!='completed' ORDER BY created_at DESC LIMIT 1",
                         (row["id"],len(turns)+1)).fetchone()
    return dict(session_id=row["id"],session_token=row["session_token"],study_version=row["study_version"],
                mode=row["mode"],status=row["status"],turns=turns,pending=dict(pending) if pending and pending["status"]=="running" else None)


def round_plan(conn, mode):
    # Balance all six orderings across participants, not just the first delay.
    counts={order:0 for order in itertools.permutations(D["delays"])}
    rows=conn.execute("SELECT p1.assigned_delay d1,p2.assigned_delay d2,p3.assigned_delay d3,count(*) n FROM conversation_sessions s JOIN conversation_round_plans p1 ON p1.session_id=s.id AND p1.turn_index=1 JOIN conversation_round_plans p2 ON p2.session_id=s.id AND p2.turn_index=2 JOIN conversation_round_plans p3 ON p3.session_id=s.id AND p3.turn_index=3 WHERE s.study_version=%s AND s.mode=%s GROUP BY p1.assigned_delay,p2.assigned_delay,p3.assigned_delay",(VERSION,mode)).fetchall()
    for r in rows:
        counts[(r["d1"],r["d2"],r["d3"])]=r["n"]
    order=random.choice([order for order,n in counts.items() if n==min(counts.values())])
    return list(order)+[random.choice(D["delays"]) for _ in range(MAX_TURNS-MIN_TURNS)]


def delay_for_round(conn, row, index):
    plan=conn.execute("SELECT assigned_delay FROM conversation_round_plans WHERE session_id=%s AND turn_index=%s",(row["id"],index)).fetchone()
    if plan:
        return plan["assigned_delay"]
    if row["study_version"]=="waiting-conversation-3.0":
        return row["assigned_delay"]
    raise RuntimeError("Missing round assignment")


async def hold_until_target(delay, received):
    remaining=delay-(time.monotonic()-received)
    if remaining>0:
        await asyncio.sleep(remaining)


def rating_set(value, keys):
    if not isinstance(value,dict) or any(type(value.get(k)) is not int or not 1 <= value[k] <= 7 for k in keys):
        return None
    return {k:value[k] for k in keys}


def turn_survey(s, api):
    if not isinstance(s,dict):
        return None
    activities=s.get("activities")
    allowed={row[0] for row in D["activities"]}
    if not helpers.valid_list(activities,allowed) or s.get("primary") not in activities or s.get("engagement") not in [r[0] for r in D["engagement"]]:
        return None
    estimate=s.get("estimate_seconds")
    if type(s.get("estimate_unknown")) is not bool:
        return None
    if s["estimate_unknown"]:
        estimate=None
    elif type(estimate) is not int or not 0 <= estimate <= 600:
        return None
    ratings=rating_set(s.get("ratings"),[row[0] for row in D["turn_scales"]])
    rid=api.request_id(s.get("request_id"))
    if not ratings or not rid:
        return None
    return dict(request_id=rid,activities=activities,primary=s["primary"],engagement=s["engagement"],
                estimate_seconds=estimate,estimate_unknown=s["estimate_unknown"],ratings=ratings)


def install(api):
    app=api.app

    @app.post("/conversation/start")
    async def start(request: Request):
        body=await request.json()
        if not isinstance(body,dict) or body.get("consent") is not True or body.get("age_confirmed") is not True:
            return api.error("请确认年龄及知情同意。")
        if not api.STUDY_ACCESS_CODE or body.get("access_code")!=api.STUDY_ACCESS_CODE:
            return api.error("参与码不正确或未配置。",403)
        if body.get("study_version")!=VERSION:
            return api.error("页面版本已改变，请刷新。",409)
        start_id=api.request_id(body.get("start_id"))
        if not start_id:
            return api.error("请求编号无效。")
        mode=getattr(api,"RUN_MODE","live")
        if not api.LLM_API_KEY.strip() or not api.LLM_MODEL.strip():
            return api.error("模型服务尚未配置。",503)
        with api.db() as conn:
            conn.execute(api.LOCK_SQL)
            old=conn.execute("SELECT * FROM conversation_sessions WHERE start_id=%s",(start_id,)).fetchone()
            if old:
                return state(conn,old)
            today=conn.execute("SELECT count(*) n FROM conversation_sessions WHERE created_at>=%s",(api.day_start(),)).fetchone()["n"]
            if today>=api.START_LIMIT:
                return api.error("今日参与名额已满。",429)
            plan=round_plan(conn,mode)
            delay=plan[0]
            sid,token=str(uuid.uuid4()),str(uuid.uuid4())
            conn.execute("INSERT INTO conversation_sessions(id,session_token,start_id,study_version,mode,model,assigned_delay,status,created_at) VALUES(%s,%s,%s,%s,%s,%s,%s,'started',%s)",
                         (sid,token,start_id,VERSION,mode,api.LLM_MODEL,delay,api.utcnow()))
            for index,target in enumerate(plan,1):
                conn.execute("INSERT INTO conversation_round_plans(session_id,turn_index,assigned_delay) VALUES(%s,%s,%s)",(sid,index,target))
            return state(conn,conn.execute("SELECT * FROM conversation_sessions WHERE id=%s",(sid,)).fetchone())

    @app.post("/conversation/resume")
    async def resume(request: Request):
        body=await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        with api.db() as conn:
            conn.execute(api.LOCK_SQL)
            api.expire_requests(conn)
            row=session(conn,body,api)
            if not row:
                return api.error("会话无效。",403)
            return state(conn,row)

    @app.post("/conversation/chat")
    async def chat(request: Request):
        received=time.monotonic()
        body=await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        rid,prompt=api.request_id(body.get("request_id")),body.get("prompt")
        if not rid or not isinstance(prompt,str) or not 1<=len(prompt.strip())<=2000:
            return api.error("消息不能为空且不超过 2000 字。")
        prompt=prompt.strip()
        with api.db() as conn:
            conn.execute(api.LOCK_SQL)
            api.expire_requests(conn)
            row=session(conn,body,api)
            if not row:
                return api.error("会话无效。",403)
            sid=row["id"]
            existing=conn.execute("SELECT * FROM conversation_requests WHERE request_id=%s AND session_id=%s",(rid,sid)).fetchone()
            if existing:
                if existing["prompt"]!=prompt:
                    return api.error("请先恢复原请求。",409,"request_conflict")
                if existing["status"]=="completed":
                    async def replay():
                        yield api.stream_line(dict(type="recovered",turn_index=existing["turn_index"]))
                        yield api.stream_line(dict(type="delta",delta=existing["assistant_response"]))
                        yield api.stream_line(dict(type="done",request_id=rid,turn_index=existing["turn_index"],replayed=True))
                    return api.streaming(replay())
                if existing["status"]=="running":
                    return api.error("原请求仍在处理，请稍候查回。",409,"in_progress")
                return api.error("上次请求未完整保存，可手动再次发送。",409,"attempt_failed")
            if row["status"]!="started":
                return api.error("会话已结束。",403,"closed")
            if row["mode"]!=getattr(api,"RUN_MODE","live") or row["model"]!=api.LLM_MODEL:
                return api.error("实验模式已改变，请联系研究者。",409,"mode_changed")
            if conn.execute("SELECT 1 FROM conversation_requests WHERE request_id=%s",(rid,)).fetchone():
                return api.error("请求编号冲突。",409,"request_conflict")
            if conn.execute("SELECT 1 FROM conversation_requests WHERE session_id=%s AND status='running'",(sid,)).fetchone():
                return api.error("上一个请求仍在处理。",409,"in_progress")
            turns=completed(conn,sid)
            if turns and not turns[-1]["telemetry_json"]:
                return api.error("请先保存上一轮记录。",409,"record_required")
            index=len(turns)+1
            if index>MAX_TURNS:
                return api.error("已完成最多对话轮次，可结束对话。",409,"turn_limit")
            if conn.execute("SELECT count(*) n FROM conversation_requests WHERE session_id=%s",(sid,)).fetchone()["n"]>=min(MAX_ATTEMPTS,api.SESSION_LIMIT):
                return api.error("已达到本会话尝试上限，请联系研究者。",429,"session_limit")
            usage=api.usage(conn)
            if usage["attempts"]>=api.DAILY_LIMIT:
                return api.error("今日调用额度已用完。",429,"daily_limit")
            if usage["active"]>=api.CONCURRENT_LIMIT:
                return api.error("服务繁忙，请稍后手动重试。",429,"busy")
            conn.execute("INSERT INTO conversation_requests(request_id,session_id,turn_index,prompt,status,created_at) VALUES(%s,%s,%s,%s,'running',%s)",
                         (rid,sid,index,prompt,api.utcnow()))
            delay=delay_for_round(conn,row,index)
            messages=[dict(role="system",content=SYSTEM)]
            for t in turns:
                messages += [dict(role="user",content=t["prompt"]),dict(role="assistant",content=t["assistant_response"])]
            messages.append(dict(role="user",content=prompt))
        headers={"Authorization":"Bearer "+api.LLM_API_KEY,"Content-Type":"application/json"}
        if api.provider_transport is not None:
            headers["X-Pilot-Task"]="conversation/"+str(index)
        payload=dict(model=api.LLM_MODEL,messages=messages,stream=True,temperature=.7,max_tokens=700)
        if api.LLM_BASE_URL in ("https://api.deepseek.com","https://api.deepseek.com/v1"):
            payload["thinking"]={"type":"disabled"}
            payload["stream_options"]={"include_usage":True}

        async def generate():
            answer=[]
            first=None
            provider_first=None
            finished=False
            finish_reason=None
            tokens={}
            try:
                provider_started=time.monotonic()
                async with asyncio.timeout(api.STREAM_DEADLINE_SECONDS), httpx.AsyncClient(transport=api.provider_transport,timeout=httpx.Timeout(120.0,connect=20.0)) as client:
                    async with client.stream("POST",api.LLM_BASE_URL+"/chat/completions",headers=headers,json=payload) as upstream:
                        if upstream.status_code>=400:
                            print("conversation provider status:",upstream.status_code)
                            yield api.stream_line(dict(type="error",message="AI 服务暂不可用，请检查研究者配置。"))
                            return
                        async for line in upstream.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            raw=line[5:].strip()
                            if raw=="[DONE]":
                                finished=True
                                break
                            ev=json.loads(raw)
                            if ev.get("error"):
                                raise RuntimeError("Provider error")
                            if isinstance(ev.get("usage"),dict):
                                tokens=ev["usage"]
                            choices=ev.get("choices",[])
                            if not choices:
                                continue
                            choice=choices[0]
                            if isinstance(choice.get("finish_reason"),str):
                                finish_reason=choice["finish_reason"][:32]
                            delta=choice.get("delta",{}).get("content")
                            if not isinstance(delta,str) or not delta:
                                continue
                            if first is None:
                                provider_first=int((time.monotonic()-provider_started)*1000)
                                await hold_until_target(delay,received)
                                first=int((time.monotonic()-received)*1000)
                                yield api.stream_line(dict(type="first_token",server_ms=first))
                            else:
                                await asyncio.sleep(.03)
                            answer.append(delta)
                            yield api.stream_line(dict(type="delta",delta=delta))
                full="".join(answer)
                if not finished or not full.strip():
                    raise RuntimeError("Unconfirmed stream")
                total=int((time.monotonic()-received)*1000)
                def token_count(key):
                    v=tokens.get(key)
                    return v if type(v) is int and 0<=v<=10000000 else None
                with api.db() as conn:
                    conn.execute(api.LOCK_SQL)
                    current=conn.execute("SELECT status FROM conversation_requests WHERE request_id=%s",(rid,)).fetchone()
                    if not current or current["status"]!="running":
                        raise RuntimeError("Request expired")
                    conn.execute("UPDATE conversation_requests SET status='completed',assistant_response=%s,provider_first_ms=%s,server_first_ms=%s,total_server_ms=%s,prompt_tokens=%s,completion_tokens=%s,finish_reason=%s,finished_at=%s WHERE request_id=%s",
                                 (full,provider_first,first,total,token_count("prompt_tokens"),token_count("completion_tokens"),finish_reason,api.utcnow(),rid))
                yield api.stream_line(dict(type="done",request_id=rid,turn_index=index,replayed=False))
            except Exception as exc:
                print("conversation stream error:",type(exc).__name__)
                yield api.stream_line(dict(type="error",message="连接中断或生成失败，请查回原请求。"))
            finally:
                try:
                    with api.db() as conn:
                        conn.execute(api.LOCK_SQL)
                        conn.execute("UPDATE conversation_requests SET status='failed',finished_at=%s WHERE request_id=%s AND status='running'",(api.utcnow(),rid))
                except Exception as exc:
                    print("conversation finalization error:",type(exc).__name__)
        return api.streaming(generate())

    @app.post("/conversation/record")
    async def record(request: Request):
        body=await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        rid=api.request_id(body.get("request_id"))
        telemetry=helpers.normalize_record(dict(final_answer="not-applicable",telemetry=body.get("telemetry")))
        if not rid or not telemetry:
            return api.error("计时记录格式有误。")
        telemetry.pop("final_answer",None)
        with api.db() as conn:
            conn.execute(api.LOCK_SQL)
            row=session(conn,body,api)
            if not row:
                return api.error("会话无效。",403)
            found=conn.execute("SELECT telemetry_json FROM conversation_requests WHERE session_id=%s AND request_id=%s AND status='completed'",(row["id"],rid)).fetchone()
            if not found:
                return api.error("回复尚未确认保存。",409)
            if not found["telemetry_json"]:
                conn.execute("UPDATE conversation_requests SET telemetry_json=%s WHERE request_id=%s",(pack(telemetry),rid))
        return {"ok":True}

    @app.post("/conversation/complete")
    async def complete(request: Request):
        body=await request.json()
        if not isinstance(body,dict):
            return api.error("请求格式有误。")
        surveys=body.get("turn_surveys")
        ov=body.get("overall")
        if not isinstance(surveys,list) or not MIN_TURNS<=len(surveys)<=MAX_TURNS or not isinstance(ov,dict):
            return api.error("请完成各轮反馈。")
        surveys=[turn_survey(s,api) for s in surveys]
        reasons=ov.get("reasons")
        ratings=rating_set(ov.get("ratings"),[r[0] for r in D["overall_scales"]])
        bg=ov.get("background")
        note=ov.get("note","")
        if any(s is None for s in surveys) or not helpers.valid_list(reasons,{r[0] for r in D["reasons"]}) or not ratings or not isinstance(bg,dict) or any(bg.get(k) not in values for k,values in D["background"].items()) or not isinstance(note,str) or len(note)>1000:
            return api.error("请检查所有必答题。")
        with api.db() as conn:
            conn.execute(api.LOCK_SQL)
            row=session(conn,body,api)
            if not row:
                return api.error("会话无效。",403)
            if row["status"]=="completed":
                return {"ok":True,"session_id":row["id"]}
            api.expire_requests(conn)
            if conn.execute("SELECT 1 FROM conversation_requests WHERE session_id=%s AND status='running'",(row["id"],)).fetchone():
                return api.error("仍有回复处理，请稍后提交。",409)
            turns=completed(conn,row["id"])
            if len(turns)!=len(surveys) or any(not t["telemetry_json"] or t["request_id"]!=s["request_id"] for t,s in zip(turns,surveys)):
                return api.error("轮次记录不一致，请联系研究者。",409)
            for s in surveys:
                conn.execute("UPDATE conversation_requests SET turn_survey_json=%s WHERE request_id=%s",(pack(s),s["request_id"]))
            conn.execute("UPDATE conversation_sessions SET status='completed',completed_at=%s,survey_json=%s WHERE id=%s",(api.utcnow(),pack(dict(reasons=reasons,ratings=ratings,background={k:bg[k] for k in D["background"]},note=note.strip())),row["id"]))
        return {"ok":True,"session_id":row["id"]}


def report(conn,kind,usage=None):
    sessions=conn.execute("SELECT id,study_version,mode,model,assigned_delay,status,created_at,completed_at,survey_json FROM conversation_sessions ORDER BY created_at").fetchall()
    requests=conn.execute("SELECT request_id,session_id,turn_index,status,created_at,finished_at,provider_first_ms,server_first_ms,total_server_ms,prompt_tokens,completion_tokens,finish_reason,telemetry_json,turn_survey_json FROM conversation_requests ORDER BY session_id,turn_index,created_at").fetchall()
    by_id={s["id"]:s for s in sessions}
    plans={(p["session_id"],p["turn_index"]):p["assigned_delay"] for p in conn.execute("SELECT session_id,turn_index,assigned_delay FROM conversation_round_plans").fetchall()}
    def target(s,index):
        if s["study_version"]=="waiting-conversation-3.0":
            return s["assigned_delay"]
        return plans[(s["id"],index)]
    if kind=="conversation-summary":
        current=[s for s in sessions if s["study_version"]==VERSION]
        ids={s["id"] for s in current}
        groups=[]
        for delay in D["delays"]:
            rr=[r for r in requests if r["session_id"] in ids and target(by_id[r["session_id"]],r["turn_index"])==delay]
            groups.append(dict(delay=delay,attempts=len(rr),first_round=sum(s["assigned_delay"]==delay for s in current),
                               turns=sum(r["status"]=="completed" for r in rr),failed=sum(r["status"] in ("failed","expired") for r in rr),
                               late=sum(r["server_first_ms"] is not None and r["server_first_ms"]>delay*1000+500 for r in rr),
                               hidden=sum(unpack(r["telemetry_json"]).get("hidden_first") is True for r in rr)))
        return dict(version=VERSION,started=len(current),completed=sum(s["status"]=="completed" for s in current),legacy_sessions=len(sessions)-len(current),groups=groups,usage=usage)
    if kind=="conversation-excel":
        from openpyxl import Workbook
        from openpyxl.styles import Font,PatternFill
        book=Workbook();book.remove(book.active)
        numeric={"delay_s","first_delay_s","turn_index","provider_first_ms","server_first_ms","total_server_ms","prompt_tokens","completion_tokens","client_dom_ms","hidden_ms","visibility_changes","estimate_seconds",*[x[0] for x in D["turn_scales"]+D["overall_scales"]]}
        for k,title in (("conversation-sessions","会话与整体评价"),("conversation-turns","对话尝试与逐轮行为")):
            rows=list(csv.reader(io.StringIO(report(conn,k).body.decode("utf-8-sig"))))
            sheet=book.create_sheet(title);sheet.append(rows[0])
            for row in rows[1:]:
                sheet.append([int(v) if v and key in numeric else v or None for key,v in zip(rows[0],row)])
            sheet.freeze_panes="B2";sheet.auto_filter.ref=sheet.dimensions
            for cell in sheet[1]:
                cell.fill=PatternFill("solid",fgColor="354D8A");cell.font=Font(bold=True,color="FFFFFF")
                sheet.column_dimensions[cell.column_letter].width=42 if cell.column==1 else max(18,len(cell.value)+2)
        output=io.BytesIO();book.save(output)
        return Response(output.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    output=io.StringIO();writer=csv.writer(output)
    if kind=="conversation-sessions":
        scales=[r[0] for r in D["overall_scales"]]
        bg=list(D["background"])
        writer.writerow(["session_id","version","mode","model","first_delay_s","planned_delays_s","status","created_at","completed_at","reasons",*bg,*scales])
        for s in sessions:
            q=unpack(s["survey_json"])
            writer.writerow([s[k] for k in ("id","study_version","mode","model","assigned_delay")]+[";".join(str(target(s,i)) for i in range(1,MAX_TURNS+1))]+[s[k] for k in ("status","created_at","completed_at")]+[";".join(q.get("reasons",[])),*[q.get("background",{}).get(k) for k in bg],*[q.get("ratings",{}).get(k) for k in scales]])
    elif kind=="conversation-turns":
        fields=["request_id","turn_index","status","created_at","finished_at","provider_first_ms","server_first_ms","total_server_ms","prompt_tokens","completion_tokens","finish_reason"]
        scales=[r[0] for r in D["turn_scales"]]
        writer.writerow(["session_id","version","mode","delay_s",*fields,"client_dom_ms","hidden_ms","initial_hidden","hidden_first","recovered","visibility_changes","primary","activities","engagement","estimate_seconds","estimate_unknown",*scales])
        for r in requests:
            s=by_id[r["session_id"]];t=unpack(r["telemetry_json"]);q=unpack(r["turn_survey_json"])
            writer.writerow([s["id"],s["study_version"],s["mode"],target(s,r["turn_index"]),*[r[k] for k in fields],t.get("client_ms"),t.get("hidden_ms"),t.get("initial_hidden"),t.get("hidden_first"),t.get("recovered"),len(t["visibility_events"]) if "visibility_events" in t else None,q.get("primary"),";".join(q.get("activities",[])),q.get("engagement"),q.get("estimate_seconds"),q.get("estimate_unknown"),*[q.get("ratings",{}).get(k) for k in scales]])
    else:
        return Response(status_code=404)
    return Response("\ufeff"+output.getvalue(),media_type="text/csv")
