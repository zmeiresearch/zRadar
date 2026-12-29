"""radard HTTP/WebSocket API (design/UI_PLAN.md §2-3).

GET  /api/info          device kind, board identity, capability list (commands with argument schemas)
GET  /api/state         the latest state tree;  GET /api/events  the recent command log
POST /api/<group>/<cmd> one route per command, typed JSON body (listed in /docs and /openapi.json)
GET  /ws                WebSocket: {"t":"hello"|"state"|"event"|"reply"} out; {"t":"cmd","id","name","args"} in
GET  /                  the bench page (host/web/), when present

Open on the LAN without authentication (owner, 2026-12-27): bench LAN only, never forward the port.
"""
import asyncio
import contextlib
import json
import time
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .device import CommandError, jsonable


class NoCacheStatic(StaticFiles):
    """Static files the browser must revalidate (ETag), so an edited page
    shows on a plain reload instead of mixing new HTML with a stale style.css."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
QUEUE_MAX = 64


class Client:
    """One WebSocket client: its queue and plot subscription ({"t": "sub", "rd_hz": 0..10, "raw": bool})."""

    def __init__(self):
        self.q = asyncio.Queue(QUEUE_MAX)
        self.rd_hz, self.raw, self.last_rd = 0.0, False, 0.0

    def put(self, msg):
        if self.q.full():                      # a slow client loses old messages, never blocks the others
            with contextlib.suppress(asyncio.QueueEmpty):
                self.q.get_nowait()
        self.q.put_nowait(msg)

    def due(self, kind, now):
        if kind == "rd":
            return self.rd_hz > 0 and now - self.last_rd >= 1.0 / self.rd_hz
        return self.raw


class Hub:
    """Fan-out to WebSocket clients; publish() / publish_plot() may be called from any thread."""

    def __init__(self):
        self.clients = set()
        self.loop = None

    def publish(self, msg):
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._put, msg)

    def _put(self, msg):
        for c in list(self.clients):
            c.put(msg)

    def wants(self, kind):
        """Some client is due for this plot kind (so the producer can skip building it)."""
        now = time.monotonic()
        return any(c.due(kind, now) for c in list(self.clients))

    def publish_plot(self, kind, data):
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self._put_plot, kind, data)

    def _put_plot(self, kind, data):
        now = time.monotonic()
        for c in list(self.clients):
            if c.due(kind, now):
                if kind == "rd":
                    c.last_rd = now
                c.put(data)


def _status_for(e):
    if isinstance(e, (CommandError, PermissionError, FileNotFoundError)):
        return 409
    if isinstance(e, (ValueError, ValidationError)):
        return 422
    if isinstance(e, (TimeoutError, OSError)):
        return 503
    return 500


def create_app(device, poll_s=1.0):
    hub = Hub()
    device.on_event = lambda ev: hub.publish({"t": "event", **ev})
    device.on_plot, device.plot_wanted = hub.publish_plot, hub.wants
    latest = {"state": None}
    wake = asyncio.Event()

    async def poller():
        while True:
            st = await asyncio.to_thread(device.poll)
            latest["state"] = st
            hub.publish({"t": "state", "state": st})
            wake.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(wake.wait(), poll_s)

    def kick():
        """Poll again soon after a command, so every client sees its effect without waiting for the next tick."""
        if hub.loop is not None:
            hub.loop.call_soon_threadsafe(wake.set)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        hub.loop = asyncio.get_running_loop()
        task = asyncio.create_task(poller())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="radard", version="0.1",
                  description="zRadar bench service: carrier state and commands (design/UI_PLAN.md). "
                              "Every command is a POST below; the bench page uses the same routes.",
                  lifespan=lifespan)
    app.state.device, app.state.hub, app.state.latest = device, hub, latest

    def run(name, args, client):
        try:
            res = device.execute(name, args, client=client)
        except Exception as e:
            return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"}, status_code=_status_for(e))
        finally:
            kick()
        return {"ok": True, "result": res}

    @app.get("/api/info")
    def info():
        return device.describe()

    @app.get("/api/state")
    def state():
        return latest["state"] or device.poll()

    @app.get("/api/events")
    def events():
        return list(device.events)

    for cmd in device.commands.values():
        group, _, verb = cmd.name.partition(".")

        def make(cmd):
            def endpoint(body: cmd.model, request: Request):
                return run(cmd.name, body.model_dump(), request.client.host if request.client else "?")
            return endpoint

        app.post(f"/api/{group}/{verb}", summary=cmd.doc, tags=[group], name=cmd.name)(make(cmd))

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        cl = Client()
        hub.clients.add(cl)
        client = sock.client.host if sock.client else "?"
        try:
            await sock.send_json({"t": "hello", "info": device.describe(), "events": list(device.events)})
            if latest["state"] is not None:
                await sock.send_json({"t": "state", "state": latest["state"]})

            async def sender():
                while True:
                    m = await cl.q.get()
                    if isinstance(m, bytes):
                        await sock.send_bytes(m)
                    else:
                        await sock.send_text(json.dumps(m))

            async def receiver():
                while True:
                    msg = await sock.receive_json()
                    if msg.get("t") == "sub":
                        cl.rd_hz = max(0.0, min(10.0, float(msg.get("rd_hz", cl.rd_hz))))
                        cl.raw = bool(msg.get("raw", cl.raw))
                        continue
                    if msg.get("t") != "cmd":
                        continue
                    try:
                        res = await asyncio.to_thread(device.execute, msg.get("name"), msg.get("args") or {}, client)
                        reply = {"t": "reply", "id": msg.get("id"), "ok": True, "result": res}
                    except Exception as e:
                        reply = {"t": "reply", "id": msg.get("id"), "ok": False, "error": f"{type(e).__name__}: {e}"}
                    kick()
                    await sock.send_text(json.dumps(jsonable(reply)))

            tasks = [asyncio.create_task(sender()), asyncio.create_task(receiver())]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
            for t in done:
                if not isinstance(t.exception(), (WebSocketDisconnect, type(None))):
                    raise t.exception()
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(cl)

    if (WEB_DIR / "index.html").exists():
        app.mount("/", NoCacheStatic(directory=WEB_DIR, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def root():
            return "<h1>radard</h1><p>No bench page installed (host/web/). API console: <a href='/docs'>/docs</a></p>"

    return app
