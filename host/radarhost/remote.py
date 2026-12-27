"""CLI through a running radard (`--via http://balha:8180`): the same commands, executed by the service that owns the
board, so they are serialised with its poller and other clients and appear in its event log. Standard library only."""
import json
import urllib.error
import urllib.request


class RemoteError(RuntimeError):
    pass


class Remote:
    def __init__(self, url, timeout=30.0):
        self.url, self.timeout = url.rstrip("/"), timeout

    def _req(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            try:
                d = json.load(e)
            except ValueError:
                d = {}
            raise RemoteError(d.get("error") or d.get("detail") or f"HTTP {e.code}") from None
        except urllib.error.URLError as e:
            raise RemoteError(f"radard at {self.url} not reachable: {e.reason}") from None

    def get(self, path):
        return self._req("GET", path)

    def cmd(self, name, **args):
        group, _, verb = name.partition(".")
        return self._req("POST", f"/api/{group}/{verb}", {k: v for k, v in args.items() if v is not None})["result"]


def run_cli(a):
    """Map the parsed CLI arguments onto radard commands. Returns the exit code."""
    r = Remote(a.via)
    try:
        return _dispatch(r, a)
    except RemoteError as e:
        print(f"radard: {e}")
        return 1


def _dispatch(r, a):
    c = a.cmd
    if c == "info":
        print(r.get("/api/info")["board"])
    elif c == "status":
        print(r.get("/api/state")["board"])
    elif c == "clocks":
        print(r.get("/api/state")["clocks"])
    elif c == "link":
        res = r.cmd("board.link_test", n=256)
        print(f"scratch write/read: {res['errors']} errors in {res['n']}")
        return 1 if res["errors"] else 0
    elif c == "leds":
        r.cmd("board.leds", usr0=bool(a.usr0), usr1=bool(a.usr1))
    elif c == "sync":
        print(r.cmd("clock.sync", tps=_b(a.tps), v6v5=_b(a.v6v5), duty_tps=a.duty_tps, duty_6v5=a.duty_6v5,
                    phase_6v5=a.phase))
    elif c == "ad9508-reset":
        print(r.cmd("clock.ad9508_reset", us=a.us, recover=False))
    elif c == "net":
        if a.new_ip or a.new_mac:
            print("radard: changing the board address through the service is not supported (stop radard first)")
            return 1
        b = r.get("/api/info")["board"]
        print(f"ip {b.get('ip')}  mac {b.get('mac')}")
    elif c == "afe":
        num = [int(x, 0) for x in a.args]
        ch = [int(x) for x in a.channels.split(",")]
        if a.action == "bringup":
            rep = r.cmd("afe.bringup", channels=ch, gain=a.gain)
            print(f"SPI read-back: {rep['spi_readback']}\naligned: {rep['align']}\nlanes: {rep['lanes']}")
        elif a.action == "lanes":
            print(r.get("/api/state")["afe"]["lanes"])
        elif a.action == "read":
            print(f"0x{r.cmd('afe.read', reg=num[0])['value']:04X}")
        elif a.action == "write":
            r.cmd("afe.write", reg=num[0], value=num[1])
        elif a.action == "reset":
            r.cmd("afe.reset")
        elif a.action == "pdn":
            r.cmd("afe.power_down", on=bool(num[0]))
    else:
        print(f"'{c}' does not run through radard yet (UI_PLAN.md phase U2); stop radard and run it directly")
        return 1
    return 0


def _b(v):
    return None if v is None else bool(v)
