"""Веб-панель «Безопасный кампус» и приём SOS-сигналов от устройств (ESP32).

Запускается вместе с ботом, если в .env задан DASHBOARD_KEY (или PORT).
Панель открывается в браузере: http://localhost:8080/?key=ВАШ_DASHBOARD_KEY
"""
import asyncio
import hmac
import json
import logging
import os
import time
from pathlib import Path

from aiohttp import web
from dotenv import load_dotenv

import db

load_dotenv()

log = logging.getLogger("qalqan.dashboard")
BASE = Path(__file__).parent
DASH_KEY = os.getenv("DASHBOARD_KEY", "")
SOS_SECRET = os.getenv("SOS_SECRET", "")
SOS_COOLDOWN = 20  # секунд между сигналами с одного устройства
STATUSES = {"new", "working", "done", "hidden"}
_last_sos: dict[str, float] = {}


def _same(expected: str, given: str) -> bool:
    return bool(expected) and hmac.compare_digest(expected.encode("utf-8"), (given or "").encode("utf-8"))


def make_app(campus: dict, notify, scheme_names=None) -> web.Application:
    scheme_names = scheme_names or []
    devices = {d["id"]: d for d in campus.get("devices", [])}
    config = {"center": campus.get("center", [43.2389, 76.8897]), "zoom": campus.get("zoom", 16)}

    def authed(request: web.Request) -> bool:
        return _same(DASH_KEY, request.query.get("key") or request.headers.get("X-Key", ""))

    async def index(request: web.Request):
        html = (BASE / "dashboard.html").read_text(encoding="utf-8")
        html = html.replace("__CONFIG__", json.dumps(config, ensure_ascii=False))
        return web.Response(text=html, content_type="text/html")

    async def incidents(request: web.Request):
        if not authed(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        days = request.query.get("days")
        items = db.list_incidents(days=int(days) if days and days.isdigit() else None, limit=2000)
        return web.json_response({"items": items, "now": int(time.time())})

    async def threats(request: web.Request):
        if not authed(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        days = request.query.get("days")
        data = db.threat_stats(days=int(days) if days and days.isdigit() else None)
        for t in data["top"]:
            sid = t["id"]
            t["name"] = scheme_names[sid - 1] if 0 < sid <= len(scheme_names) else f"Схема №{sid}"
        return web.json_response(data)

    async def set_status(request: web.Request):
        if not authed(request):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            data = await request.json()
            iid, status = int(data["id"]), str(data["status"])
        except Exception:
            return web.json_response({"error": "bad request"}, status=400)
        if status not in STATUSES or not db.set_incident_status(iid, status):
            return web.json_response({"error": "not found"}, status=404)
        return web.json_response({"ok": True})

    async def export_csv(request: web.Request):
        if not authed(request):
            return web.Response(status=401, text="unauthorized")
        return web.Response(
            body=db.incidents_csv(),
            content_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="qalqan_incidents.csv"'},
        )

    async def sos(request: web.Request):
        if not _same(SOS_SECRET, request.query.get("secret", "")):
            return web.json_response({"error": "forbidden"}, status=403)
        device = request.query.get("device", "unknown")[:40]
        now = time.time()
        if now - _last_sos.get(device, 0) < SOS_COOLDOWN:
            return web.json_response({"ok": True, "skipped": "cooldown"})
        _last_sos[device] = now
        dev = devices.get(device, {})
        place = dev.get("name") or f"устройство {device}"
        lat, lon = dev.get("lat"), dev.get("lon")
        iid = db.add_incident("sos", place, lat, lon, "", None, f"device:{device}")
        asyncio.create_task(notify(iid, "sos", place, "", lat, lon, None, True))
        log.warning("SOS №%s с устройства %s", iid, device)
        return web.json_response({"ok": True, "id": iid})

    async def health(request: web.Request):
        return web.Response(text="Qalqan is running")

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/healthz", health)
    app.router.add_get("/api/incidents", incidents)
    app.router.add_get("/api/threats", threats)
    app.router.add_post("/api/status", set_status)
    app.router.add_get("/api/export.csv", export_csv)
    app.router.add_route("*", "/api/sos", sos)
    return app


async def start(app: web.Application, port: int):
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    log.info("Панель кампуса запущена на порту %s", port)
