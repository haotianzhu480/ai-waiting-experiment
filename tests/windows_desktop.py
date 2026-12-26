"""Run only on an isolated Windows runner, using synthetic credentials."""
import os
import pathlib
import runpy
import sys
import tempfile
import threading
import webbrowser
from unittest.mock import patch

import httpx
import desktop_support as desktop
import local

assert os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
with tempfile.TemporaryDirectory() as tmp:
    desktop.STATE = pathlib.Path(tmp)
    desktop.save_settings("demo", "synthetic-fixture")
    assert b"synthetic-fixture" not in (desktop.STATE / "settings.bin").read_bytes()
    assert desktop.settings() == ("demo","synthetic-fixture")
    outcome = []
    real_build = local.build

    def build(live,key,admin):
        assert not live
        return real_build(live,key,admin,data_dir=desktop.STATE)

    def browser(url):
        assert url.startswith(local.ORIGIN + "/admin#ticket=")
        with httpx.Client(base_url=local.ORIGIN, trust_env=False, timeout=8) as client:
            assert client.get("/admin").is_success
            assert client.get("/").is_success
            assert client.get("/desktop/status").is_success
            data = {"ticket":url.split("#ticket=")[1]}
            login = client.post("/desktop/login",json=data)
            assert login.is_success
            assert client.post("/desktop/login",json=data).status_code == 403
            client.headers["Authorization"] = "Bearer " + login.json()["token"]
            assert client.get("/research/summary").json()["desktop"]
            assert client.get("/research/excel").content[:2] == b"PK"
            assert client.post("/desktop/control",json={"action":"deepseek","key":""}).is_success
            outcome.append("ok")

    timer = threading.Timer(35, os._exit, args=[1])
    timer.daemon = True
    timer.start()
    with patch.object(local,"build",build), patch.object(webbrowser,"open",browser), patch.object(sys,"argv",["desktop.pyw","--admin"]):
        launcher = runpy.run_path("desktop.pyw", run_name="desktop_test")
        launcher["run"]()
    assert outcome == ["ok"]
    assert desktop.settings() == ("deepseek","synthetic-fixture")
    timer.cancel()
    print("Desktop launch, one-time login, workbook, Windows encryption and mode persistence passed")
