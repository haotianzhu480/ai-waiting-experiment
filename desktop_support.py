"""Local desktop controls. The service stays on loopback."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
from fastapi import Request
from fastapi.responses import JSONResponse, Response

STATE = Path(__file__).resolve().parent / ".local-study"


class Blob(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("data", ctypes.c_void_p)]


def protect(raw, decrypt=False):
    buf = ctypes.create_string_buffer(raw)
    src, dst = Blob(len(raw), ctypes.addressof(buf)), Blob()
    dll = ctypes.windll.crypt32
    fn = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise OSError("Windows credential protection failed")
    try:
        return ctypes.string_at(dst.data, dst.length)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.data))


def settings():
    file = STATE / "settings.bin"
    if not file.exists():
        return "demo", ""
    cfg = json.loads(protect(file.read_bytes(), True))
    return cfg["mode"], cfg["key"]


def save_settings(mode, key):
    STATE.mkdir(exist_ok=True)
    tmp = STATE / "settings.tmp"
    tmp.write_bytes(protect(json.dumps(dict(mode=mode, key=key)).encode()))
    tmp.replace(STATE / "settings.bin")


def issue_ticket():
    STATE.mkdir(exist_ok=True)
    value = secrets.token_urlsafe(32)
    (STATE / "login.ticket").write_text(hashlib.sha256(value.encode()).hexdigest(), encoding="ascii")
    return value


def consume(value):
    file = STATE / "login.ticket"
    try:
        if not isinstance(value, str) or not 0 <= time.time() - file.stat().st_mtime < 45:
            return False
        if not secrets.compare_digest(file.read_text(encoding="ascii"), hashlib.sha256(value.encode()).hexdigest()):
            return False
        file.unlink()
        return True
    except OSError:
        return False


def attach(app, admin):
    @app.get("/desktop/status")
    def status():
        if not hasattr(app.state, "desktop_server"):
            return Response(status_code=404)
        return {"app":"ai-waiting-desktop-v1"}

    @app.post("/desktop/login")
    async def login(request: Request):
        if not hasattr(app.state, "desktop_server") or not consume((await request.json()).get("ticket")):
            return Response(status_code=403)
        return {"token":admin}

    @app.post("/desktop/control")
    async def control(request: Request):
        if not hasattr(app.state, "desktop_server") or not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), ("Bearer " + admin).encode()):
            return Response(status_code=403)
        body = await request.json()
        action = body.get("action")
        if action not in ("demo", "deepseek", "forget", "stop"):
            return Response(status_code=400)
        if action != "stop":
            try:
                if action == "forget":
                    (STATE / "settings.bin").unlink(missing_ok=True)
                else:
                    key = body.get("key", "").strip() or settings()[1]
                    if action == "deepseek" and not key:
                        return JSONResponse({"error":"首次启用请填写 DeepSeek 密钥。"}, status_code=400)
                    if key and (not key.isascii() or not key.isprintable() or " " in key):
                        return JSONResponse({"error":"密钥格式有误，请重新复制。"}, status_code=400)
                    save_settings(action, key)
            except (OSError, ValueError):
                return JSONResponse({"error":"Windows 未能保存设置，请检查本机权限。"},status_code=500)
        app.state.desktop_server.should_exit = True
        return {"ok":True}
