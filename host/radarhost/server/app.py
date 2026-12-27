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
from pathlib import Path

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .device import CommandError, jsonable

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
QUEUE_MAX = 64


class Hub:
    """Fan-out to WebSocket clients; publish() may be called from any thread."""

    def __init__(self):
        self.clients = set()
        self.loop = None

    def publish(self, msg):
        if self.loop is None:
            return
        self.loop.call_soon_threadsafe(self._put, msg)

    def _put(self, msg):
        for q in list(self.clients):
            if q.full():                       # a slow client loses old messages, never blocks the others
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            q.put_nowait(msg)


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
        q = asyncio.Queue(QUEUE_MAX)
        hub.clients.add(q)
        client = sock.client.host if sock.client else "?"
        try:
            await sock.send_json({"t": "hello", "info": device.describe(), "events": list(device.events)})
            if latest["state"] is not None:
                await sock.send_json({"t": "state", "state": latest["state"]})

            async def sender():
                while True:
                    await sock.send_text(json.dumps(await q.get()))

            async def receiver():
                while True:
                    msg = await sock.receive_json()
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
            hub.clients.discard(q)

    if (WEB_DIR / "index.html").exists():
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    else:
        @app.get("/", response_class=HTMLResponse)
        def root():
            return "<h1>radard</h1><p>No bench page installed (host/web/). API console: <a href='/docs'>/docs</a></p>"

    return app
