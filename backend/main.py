import json
import os
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

DATABASE_URL = os.environ["DATABASE_URL"]
LLM_API_KEY = os.environ["LLM_API_KEY"]
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
LLM_MODEL = os.environ["LLM_MODEL"]
STUDY_ACCESS_CODE = os.getenv("STUDY_ACCESS_CODE", "").strip()
ALLOWED_ORIGINS = [x.strip() for x in os.getenv(
    "ALLOWED_ORIGINS", "https://haotianzhu480.github.io"
).split(",") if x.strip()]

app = FastAPI(title="AI Waiting Experience Study API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["POST", "GET", "OPTIONS"],
    allow_headers=["Content-Type"],
)

CONDITIONS = [
    {"condition": "creation-2", "task_type": "creation", "delay_seconds": 2},
    {"condition": "creation-9", "task_type": "creation", "delay_seconds": 9},
    {"condition": "creation-20", "task_type": "creation", "delay_seconds": 20},
    {"condition": "advice-2", "task_type": "advice", "delay_seconds": 2},
    {"condition": "advice-9", "task_type": "advice", "delay_seconds": 9},
    {"condition": "advice-20", "task_type": "advice", "delay_seconds": 20},
]

def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()

provider_transport = None


def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)

def error(message: str, status: int = 400):
    return JSONResponse({"error": message}, status_code=status)

def session_for(conn, sid: str, token: str):
    try:
        uuid.UUID(sid)
        uuid.UUID(token)
    except (ValueError, TypeError, AttributeError):
        return None
    return conn.execute(
        "SELECT id, session_token, condition, task_type, delay_seconds, status "
        "FROM experiment_sessions WHERE id=%s AND session_token=%s",
        (sid, token),
    ).fetchone()

@app.get("/health")
def health():
    try:
        with db() as conn:
            conn.execute("SELECT id, survey_json, event_log_json FROM experiment_sessions LIMIT 0")
            conn.execute("SELECT id, first_token_server_ms FROM experiment_chat_turns LIMIT 0")
        if not all((STUDY_ACCESS_CODE, LLM_API_KEY.strip(), LLM_MODEL.strip(), ALLOWED_ORIGINS)):
            return error("服务配置未完成。", 503)
        return {"ok": True, "service": "ai-waiting-experiment"}
    except Exception:
        return JSONResponse({"ok": False}, status_code=503)

@app.post("/start")
async def start(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        return error("请求格式有误。")
    if body.get("consent") is not True or body.get("age_confirmed") is not True:
        return error("请先确认年龄及知情同意。")
    if not STUDY_ACCESS_CODE:
        return error("研究者尚未配置参与码。", 503)
    if body.get("access_code", "") != STUDY_ACCESS_CODE:
        return error("参与码不正确。", 403)

    # Serialize allocation to avoid simultaneous participants being assigned
    # using the same stale group counts.
    with db() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(72419026)")
        rows = conn.execute(
            "SELECT condition, COUNT(*) AS n FROM experiment_sessions GROUP BY condition"
        ).fetchall()
        counts = {c["condition"]: 0 for c in CONDITIONS}
        for row in rows:
            if row["condition"] in counts:
                counts[row["condition"]] = row["n"]
        smallest = min(counts.values())
        choices = [c for c in CONDITIONS if counts[c["condition"]] == smallest]
        chosen = random.choice(choices)
        sid, token, now = str(uuid.uuid4()), str(uuid.uuid4()), utcnow()
        conn.execute(
            """INSERT INTO experiment_sessions
            (id, session_token, condition, task_type, delay_seconds,
             experiment_version, consented_at, status, created_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'started',%s)""",
            (sid, token, chosen["condition"], chosen["task_type"],
             chosen["delay_seconds"], str(body.get("experiment_version", "unknown")),
             now, now),
        )
    return {
        "session_id": sid, "session_token": token,
        "condition": chosen["condition"], "task_type": chosen["task_type"],
        "delay_seconds": chosen["delay_seconds"],
    }

@app.post("/resume")
async def resume(request: Request):
    body = await request.json()
    if not isinstance(body, dict):
        return error("请求格式有误。")
    sid, token = body.get("session_id"), body.get("session_token")
    with db() as conn:
        session = session_for(conn, sid, token)
        if not session:
            return error("无法恢复此会话。", 403)
        turns = conn.execute(
            "SELECT task_index, user_prompt, assistant_response FROM experiment_chat_turns "
            "WHERE session_id=%s ORDER BY id",
            (sid,),
        ).fetchall()
    return {"status": session["status"], "task_type": session["task_type"],
            "delay_seconds": session["delay_seconds"], "turns": [dict(row) for row in turns]}


@app.post("/chat")
async def chat(request: Request):
    request_started = time.monotonic()
    body = await request.json()
    if not isinstance(body, dict):
        return error("请求格式有误。")
    sid, token = body.get("session_id"), body.get("session_token")
    with db() as conn:
        session = session_for(conn, sid, token)
        if not session or session["status"] != "started":
            return error("实验会话无效或已结束。", 403)
        count = conn.execute(
            "SELECT COUNT(*) AS n FROM experiment_chat_turns WHERE session_id=%s",
            (sid,),
        ).fetchone()["n"]
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 4000:
        return error("提示词不能为空且不能超过4000字符。")
    task_index = body.get("task_index")
    if type(task_index) is not int or task_index not in (1, 2, 3):
        return error("任务序号无效。")
    if count >= 30:
        return error("本次实验已达到30轮上限。", 429)

    history = body.get("history", [])
    if not isinstance(history, list):
        history = []
    safe_history = []
    for item in history[-12:]:
        if isinstance(item, dict) and item.get("role") in ("user", "assistant") and isinstance(item.get("content"), str):
            safe_history.append({"role": item["role"], "content": item["content"][:4000]})

    instructions = (
        "你是一名友好、认真、富有创造力的中文 AI 助手。请帮助参与者完成创作类任务，回答具体、清晰、自然。"
        if session["task_type"] == "creation" else
        "你是一名审慎、友好、实用的中文 AI 助手。请帮助参与者分析问题并提出可执行建议，必要时说明权衡因素。"
    )
    messages = [{"role": "system", "content": instructions}, *safe_history,
                {"role": "user", "content": prompt.strip()}]
    headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
    if provider_transport is not None:
        headers["X-Pilot-Task"] = f"{session['task_type']}/{task_index}"
    payload = {"model": LLM_MODEL, "messages": messages, "stream": True,
               "temperature": 0.7, "max_tokens": 1200}

    if LLM_BASE_URL in ("https://api.deepseek.com", "https://api.deepseek.com/v1"):
        payload["thinking"] = {"type": "disabled"}

    async def generate():
        answer = []
        first_ms = None
        first_sent = False
        stream_done = False
        try:
            async with httpx.AsyncClient(transport=provider_transport, timeout=httpx.Timeout(120.0, connect=20.0)) as client:
                async with client.stream(
                    "POST", f"{LLM_BASE_URL}/chat/completions",
                    headers=headers, json=payload
                ) as upstream:
                    if upstream.status_code >= 400:
                        print("LLM provider status:", upstream.status_code)
                        yield json.dumps({"type": "error", "message": "AI 服务暂时不可用，请联系研究者。" }, ensure_ascii=False) + "\n"
                        return
                    async for line in upstream.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        raw = line[5:].strip()
                        if raw == "[DONE]":
                            stream_done = True
                            break
                        event = None
                        try:
                            event = json.loads(raw)
                            if isinstance(event, dict) and event.get("error"):
                                raise RuntimeError("Upstream error")
                            delta = event.get("choices", [{}])[0].get("delta", {}).get("content")
                        except (ValueError, IndexError, AttributeError, TypeError):
                            if isinstance(event, dict) and event.get("choices") == []:
                                continue
                            raise
                        if not isinstance(delta, str) or not delta:
                            continue
                        if not first_sent:
                            remaining = session["delay_seconds"] - (time.monotonic() - request_started)
                            if remaining > 0:
                                import asyncio
                                await asyncio.sleep(remaining)
                            first_ms = int((time.monotonic() - request_started) * 1000)
                            first_sent = True
                            yield json.dumps({
                                "type": "first_token", "server_ms": first_ms,
                                "assigned_delay_seconds": session["delay_seconds"]
                            }) + "\n"
                        else:
                            import asyncio
                            await asyncio.sleep(0.04)
                        answer.append(delta)
                        yield json.dumps({"type": "delta", "delta": delta}, ensure_ascii=False) + "\n"

            if not stream_done:
                raise RuntimeError("Incomplete provider stream")
            full_answer = "".join(answer)
            if not full_answer.strip():
                yield json.dumps({"type": "error", "message": "模型未返回文本，请重试。"}, ensure_ascii=False) + "\n"
                return
            total_ms = int((time.monotonic() - request_started) * 1000)
            with db() as conn:
                conn.execute(
                    """INSERT INTO experiment_chat_turns
                    (session_id, task_index, user_prompt, assistant_response,
                     first_token_server_ms, total_server_ms, created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (sid, task_index, prompt.strip(), full_answer, first_ms, total_ms, utcnow()),
                )
            yield json.dumps({"type": "done", "server_total_ms": total_ms,
                              "first_token_server_ms": first_ms}) + "\n"
        except Exception as exc:
            print("chat stream error:", type(exc).__name__)
            yield json.dumps({"type": "error", "message": "连接中断或服务异常，请重试。"}, ensure_ascii=False) + "\n"

    return StreamingResponse(generate(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})

SCALES = (
    "perceived_wait", "time_passed", "uncertainty", "boredom", "anxiety",
    "annoyance", "pleasantness", "thoughtful", "useful", "satisfaction",
)


def valid_submission(body):
    survey, tasks = body.get("survey"), body.get("task_records")
    if not isinstance(survey, dict) or not isinstance(tasks, list) or len(tasks) != 3:
        return False
    if not isinstance(body.get("event_log", []), list):
        return False
    if any(type(survey.get(k)) is not int or not 1 <= survey[k] <= 7 for k in SCALES):
        return False
    for i, task in enumerate(tasks, 1):
        if not isinstance(task, dict) or type(task.get("task_index")) is not int or task["task_index"] != i:
            return False
        answer = task.get("final_answer")
        if not isinstance(answer, str) or not answer.strip():
            return False
    return True


@app.post("/complete")
async def complete(request: Request):
    body = await request.json()
    if not isinstance(body, dict) or not valid_submission(body):
        return error("请完成三个任务，并检查全部量表题。")
    sid, token = body.get("session_id"), body.get("session_token")
    with db() as conn:
        session = session_for(conn, sid, token)
        if not session:
            return error("实验会话无效。", 403)
        # Retrying after a lost HTTP response must not overwrite a completed record.
        if session["status"] == "started":
            count = conn.execute(
                "SELECT COUNT(DISTINCT task_index) AS n FROM experiment_chat_turns WHERE session_id=%s",
                (sid,),
            ).fetchone()["n"]
            if count != 3:
                return error("仍有任务缺少已保存的 AI 回复。", 409)
            conn.execute(
                """UPDATE experiment_sessions
                SET survey_json=%s, task_records_json=%s, event_log_json=%s,
                    completed_at=NOW(), status='completed'
                WHERE id=%s AND session_token=%s AND status='started'""",
                (json.dumps(body["survey"], ensure_ascii=False),
                 json.dumps(body["task_records"], ensure_ascii=False),
                 json.dumps(body.get("event_log", []), ensure_ascii=False), sid, token),
            )
    return {"ok": True, "session_id": sid}
