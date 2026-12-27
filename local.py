"""Loopback-only pilot. Start via python local.py [--live]."""
import argparse
import csv
import getpass
import io
import json
import os
from pathlib import Path
import secrets
import sqlite3
from contextlib import contextmanager

import httpx
import uvicorn
import threading
import webbrowser
from fastapi import Request
from fastapi.responses import FileResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

ROOT = Path(__file__).resolve().parent
DATA = ROOT / ".local-study"
ORIGIN = "http://127.0.0.1:8765"

SAMPLES = {
    "creation": [
        "五条口号：① 走一步，少一点碳。② 带杯出门，给地球减负。③ 旧物新生，校园常青。④ 光盘行动，从我这餐开始。⑤ 今天，把车留给风。\n我推荐第三条。它简短押韵，也适合配合校园闲置物品交换活动。",
        "可以试试旧书盲盒、书名接龙、夜读一小时、手写推荐卡、书店寻宝和封面临摹。\n优先尝试推荐卡与旧书盲盒。前者只需纸笔，后者可以由读者带书交换，都适合小场地。",
        "搬来第三个月，我终于不用看地图就能走回住处。巷口卖早点的阿姨记住了我不加葱，楼下的小狗也肯让我摸摸它的脑袋。周六下午，我把窗边那盆长出新叶的薄荷分了一半送给邻居。回家的路上，风里有刚出炉的面包香。我忽然发现，我已经开始期待这里的明天了。"
    ],
    "advice": [
        "先试一天：上午安排两段 25 分钟的专注时间，关闭非紧急通知，把手机留在另一个房间。事先告诉同事回复消息的时间，紧急情况可电话联系。晚些时候回顾打断来源，再调整时段。",
        "把两个岗位按实际到手收入、通勤时间、成长机会和管理风格列成表格。先向新团队询问典型工作日和试用期标准，再向现公司确认晋升后的职责与资源。给自己设一条不能接受的通勤上限，再比较其余收益。",
        "亲爱的朋友，我知道你为艺术投入了很多，也理解你想拥有完整创作时间的心情。辞职前，不妨先做一次三个月的试验，记录订单、支出和创作时间。等收入和储备能支持你的基本生活，再一起讨论转型的时机。我愿意陪你梳理第一份计划。"
    ]
}


def sample(request):
    data = json.loads(request.content)
    kind, number = request.headers["X-Pilot-Task"].split("/")
    if kind == "conversation":
        from backend import main as api
        text = api.conversation.D["mock_replies"][int(number)-1]
    else:
        text = SAMPLES[kind][int(number) - 1]
        if len(data["messages"]) > 2:
            text = "这是模拟追问示例，未调用真实模型。可根据以下内容继续调整：\n" + text
    chunks = [json.dumps({"choices": [{"delta": {"content": text[i:i+5]}}]})
              for i in range(0, len(text), 5)]
    return httpx.Response(200, text="".join("data: " + c + "\n\n" for c in chunks + ["[DONE]"]))


class LocalConnection(sqlite3.Connection):
    def execute(self, sql, params=()):
        if sql == "SELECT pg_advisory_xact_lock(72419026)":
            return super().execute("BEGIN IMMEDIATE")
        return super().execute(sql.replace("%s", "?"), params)


def build(live, key, admin, data_dir=DATA):
    mode = "deepseek" if live else "demo"
    data_dir.mkdir(exist_ok=True, mode=0o700)
    path = data_dir / (mode + ".sqlite3")
    if live and not key.strip():
        raise ValueError("缺少 DeepSeek 密钥")
    os.environ.update(DATABASE_URL="local", LLM_API_KEY=key if live else "demo",
                      LLM_BASE_URL="https://api.deepseek.com" if live else "https://example.invalid",
                      LLM_MODEL="deepseek-flash" if live else "demo",
                      STUDY_ACCESS_CODE="local", ALLOWED_ORIGINS=ORIGIN)
    from backend import main as api

    @contextmanager
    def database(file_path=path):
        conn = sqlite3.connect(file_path, factory=LocalConnection)
        conn.row_factory = sqlite3.Row
        conn.create_function("NOW", 0, api.utcnow)
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    with database() as conn:
        schema = (ROOT / "backend/schema.sql").read_text(encoding="utf-8")
        conn.executescript(schema.replace("BIGSERIAL PRIMARY KEY", "INTEGER PRIMARY KEY")
                           .replace("UUID", "TEXT").replace("JSONB", "TEXT").replace("::jsonb", ""))
    api.db = database
    api.RUN_MODE = 'live' if live else 'mock'
    api.pilot_db = lambda: database(data_dir / 'pilot-v2.sqlite3')
    api.ensure_request_schema()
    api.pilot_v2.ensure_schema(api)
    if not live:
        api.provider_transport = httpx.MockTransport(sample)
    app = api.app
    from desktop_support import attach
    attach(app, admin)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])

    @app.middleware("http")
    async def restrict(request, call_next):
        if request.headers.get("origin", ORIGIN) != ORIGIN or request.headers.get("sec-fetch-site") == "cross-site" and request.method != "GET":
            return Response(status_code=403)
        if request.method == "POST" and request.headers.get("content-type","").split(";")[0] != "application/json":
            return Response(status_code=415)
        res = await call_next(request)
        res.headers["Cache-Control"] = "no-store"
        res.headers["X-Frame-Options"] = "DENY"
        return res

    @app.get("/")
    def page():
        return FileResponse(ROOT / "index.html")

    @app.get("/conversation/")
    def conversation_page():
        return FileResponse(ROOT / "conversation/index.html")

    @app.get("/conversation/{asset}")
    def conversation_asset(asset: str):
        if asset not in ("design.js","app.js","style.css"):
            return Response(status_code=404)
        return FileResponse(ROOT / "conversation" / asset)

    @app.get("/pilot/")
    def pilot_page():
        return FileResponse(ROOT / "pilot/index.html")

    @app.get("/pilot/{asset}")
    def pilot_asset(asset: str):
        if asset not in ("design.js","app.js","style.css"):
            return Response(status_code=404)
        return FileResponse(ROOT / "pilot" / asset)

    @app.get("/admin")
    def dashboard():
        return FileResponse(ROOT / "admin.html")

    @app.get("/config.js")
    def config():
        return Response('window.API_BASE=location.origin;window.PILOT="' + mode + '";',
                        media_type="text/javascript")

    @app.get("/research/{kind}")
    def report(kind: str, request: Request):
        if not secrets.compare_digest(request.headers.get("authorization","").encode(),
                                      ("Bearer " + admin).encode()):
            return Response(status_code=403)
        if kind.startswith("conversation-"):
            with database() as conn:
                conn.execute("BEGIN")
                return api.conversation.report(conn,kind,api.usage(conn) if kind=="conversation-summary" else None)
        if kind.startswith("pilot-") and kind != "pilot-backup":
            with api.pilot_db() as conn:
                conn.execute("BEGIN")
                return api.pilot_v2.report(conn,kind)
        if kind in ("backup","pilot-backup"):
            # The SQLite backup API reads a consistent snapshot, even during writes.
            snapshot = sqlite3.connect(":memory:")
            try:
                with (api.pilot_db() if kind == 'pilot-backup' else database()) as conn:
                    conn.backup(snapshot)
                if snapshot.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    return Response(status_code=500)
                return Response(snapshot.serialize(), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{("pilot-v2" if kind=="pilot-backup" else mode)}-backup.sqlite3"'})
            finally:
                snapshot.close()
        with database() as conn:
            conn.execute("BEGIN")
            calls = api.usage(conn)
            sessions = conn.execute("""SELECT id, condition, status, created_at, completed_at,
                survey_json, task_records_json, event_log_json, experiment_version FROM experiment_sessions
                ORDER BY created_at DESC""").fetchall()
            turns = conn.execute("""SELECT session_id, id, task_index, first_token_server_ms,
                total_server_ms, created_at FROM experiment_chat_turns ORDER BY id""").fetchall()
        groups = {c["condition"]: c for c in api.CONDITIONS}
        selected_group = request.query_params.get("condition", "")
        selected_status = request.query_params.get("status", "")
        selected_version = request.query_params.get("version", "")
        if (selected_group and selected_group not in groups) or selected_status not in ("", "started", "completed"):
            return Response(status_code=400)
        versions = sorted({r["experiment_version"] for r in sessions})
        sessions = [r for r in sessions if
                    (not selected_group or r["condition"] == selected_group) and
                    (not selected_status or r["status"] == selected_status) and
                    (not selected_version or r["experiment_version"] == selected_version)]
        session_ids = {r["id"]: r for r in sessions}
        turns = [t for t in turns if t["session_id"] in session_ids]
        by_session = {r["id"]: [] for r in sessions}
        for turn in turns:
            by_session[turn["session_id"]].append(turn)
        quality_fields = ["session_id","condition","status","version","saved_tasks",
                          "late_turns","hidden_first","unconfirmed","recovered"]
        quality_rows = []
        for row in sessions:
            saved = by_session[row["id"]]
            events = [e for e in json.loads(row["event_log_json"]) if isinstance(e,dict)]
            target = groups[row["condition"]]["delay_seconds"] * 1000
            quality_rows.append([row["id"],row["condition"],row["status"],row["experiment_version"],
                len({t["task_index"] for t in saved}),
                sum(t["first_token_server_ms"] is not None and t["first_token_server_ms"] > target+500 for t in saved),
                sum(e.get("type")=="first_text_dom" and e.get("hidden") is True for e in events),
                sum(e.get("type")=="turn_unconfirmed" for e in events),
                sum(e.get("type")=="turn_recovered" for e in events)])
        if kind == "summary":
            summary = []
            for name, c in groups.items():
                rows = [r for r in sessions if r["condition"] == name]
                times = [t["first_token_server_ms"] for r in rows for t in by_session[r["id"]]
                         if t["first_token_server_ms"] is not None]
                summary.append(dict(name=name, started=len(rows), completed=sum(r["status"]=="completed" for r in rows),
                    turns=sum(len(by_session[r["id"]]) for r in rows),
                    mean_ms=round(sum(times)/len(times)) if times else None,
                    late_turns=sum(ms > c["delay_seconds"]*1000+500 for ms in times)))
            return dict(mode=mode, desktop=hasattr(app.state, "desktop_server"),
                groups=summary, turns=len(turns), versions=versions, calls=calls,
                quality=dict(incomplete_tasks=sum(r[2]=='completed' and r[4]!=3 for r in quality_rows),
                    late=sum(r[5]>0 for r in quality_rows), hidden=sum(r[6]>0 for r in quality_rows),
                    unconfirmed=sum(r[7]>0 for r in quality_rows), recovered=sum(r[8]>0 for r in quality_rows)),
                recent=[dict(id=r["id"], condition=r["condition"], status=r["status"],
                    version=r["experiment_version"], created_at=r["created_at"],
                    completed_at=r["completed_at"], turns=len(by_session[r["id"]])) for r in sessions[:100]])
        if kind == "excel":
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            book = Workbook()
            sheet = book.active
            sheet.title = "会话与问卷"
            sheet.append(["会话编号","实验条件","状态","开始时间 UTC","完成时间 UTC","首段隐藏次数","未确认次数",*api.SCALES])
            for row in sessions:
                survey = json.loads(row["survey_json"])
                events = [e for e in json.loads(row["event_log_json"]) if isinstance(e,dict)]
                sheet.append([*list(row)[:5],
                    sum(e.get("type")=="first_text_dom" and e.get("hidden") is True for e in events),
                    sum(e.get("type")=="turn_unconfirmed" for e in events),
                    *[survey.get(k) for k in api.SCALES]])
            times = book.create_sheet("对话计时")
            times.append(["会话编号","轮次编号","任务序号","服务端首段毫秒","服务端总毫秒","保存时间 UTC"])
            for row in turns:
                times.append(list(row))
            quality = book.create_sheet("质量检查")
            quality.append(["会话编号","实验条件","状态","版本","有回复的任务数","首段超目标500ms轮次","首段隐藏次数","未确认次数","恢复回复次数"])
            for row in quality_rows:
                quality.append(row)
            for ws in book:
                ws.freeze_panes = "B2"
                ws.auto_filter.ref = ws.dimensions
                for cell in ws[1]:
                    cell.fill = PatternFill("solid",fgColor="105E54")
                    cell.font = Font(color="FFFFFF",bold=True)
                    ws.column_dimensions[cell.column_letter].width = 40 if cell.column == 1 else (36 if "UTC" in cell.value else 20)
            output = io.BytesIO()
            book.save(output)
            return Response(output.getvalue(),media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        if kind not in ("sessions","turns","quality"):
            return Response(status_code=404)
        buf = io.StringIO()
        writer = csv.writer(buf)
        if kind == "sessions":
            writer.writerow(["id","condition","status","created_at","completed_at","hidden_first",
                             "unconfirmed",*api.SCALES])
            for row in sessions:
                survey = json.loads(row["survey_json"])
                events = [e for e in json.loads(row["event_log_json"]) if isinstance(e,dict)]
                writer.writerow([*list(row)[:5],
                    sum(e.get("type")=="first_text_dom" and e.get("hidden") is True for e in events),
                    sum(e.get("type")=="turn_unconfirmed" for e in events),
                    *[survey.get(k) for k in api.SCALES]])
        elif kind == "quality":
            writer.writerow(quality_fields)
            writer.writerows(quality_rows)
        else:
            writer.writerow(["session_id","turn_id","task_index","first_token_server_ms",
                             "total_server_ms","created_at"])
            writer.writerows(turns)
        return Response("\ufeff"+buf.getvalue(), media_type="text/csv")
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    secret = ""
    if args.live:
        secret = os.getenv("DEEPSEEK_API_KEY","").strip() or getpass.getpass("DeepSeek API Key (hidden): ").strip()
        if not secret:
            raise SystemExit("No key supplied")
    admin = secrets.token_urlsafe(12)
    app = build(args.live, secret, admin)
    print("Participant:", ORIGIN, "\nResearcher:", ORIGIN+"/admin", "\nResearcher password:", admin, flush=True)
    threading.Timer(1.0, webbrowser.open, args=(ORIGIN,)).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
