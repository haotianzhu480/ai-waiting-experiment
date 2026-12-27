"""Windows shortcuts. No secrets on command lines, in project files or link targets."""
import ctypes
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".runtime"))
from local import ORIGIN, build
from desktop_support import settings, issue_ticket
import uvicorn


def notice(text):
    ctypes.windll.user32.MessageBoxW(None, text, "AI 等待体验研究", 0x40)


def running():
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(ORIGIN + "/desktop/status", timeout=0.6) as r:
            return json.load(r).get("app") == "ai-waiting-desktop-v1"
    except Exception:
        return False


def open_view(admin):
    url = ORIGIN + ("/admin#ticket=" + issue_ticket() if admin else "/conversation/")
    webbrowser.open(url)


def run():
    admin = "--admin" in sys.argv
    if running():
        open_view(admin)
        return
    sock = socket.socket()
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    try:
        sock.bind(("127.0.0.1", 8765))
    except OSError:
        sock.close()
        for _ in range(12):
            if running():
                open_view(admin)
                return
            time.sleep(.25)
        notice("端口 8765 正在使用。若旧版黑色窗口还开着，请先关闭它，再双击图标。")
        return

    mode, key = settings()
    app = build(mode == "deepseek", key, secrets.token_urlsafe(32))
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False,
                                          host="127.0.0.1", port=8765, loop="asyncio"))
    app.state.desktop_server = server

    def ready():
        for _ in range(100):
            if server.started:
                open_view(admin)
                return
            time.sleep(.1)
        notice("本机服务未能就绪。请检查端口 8765 和本机网络权限。")

    threading.Thread(target=ready, daemon=True).start()
    server.run(sockets=[sock])


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        notice("启动失败（" + type(exc).__name__ + "）。请确认项目文件齐全、本机数据目录可写，并关闭旧版启动窗口。")
