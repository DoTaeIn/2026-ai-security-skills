"""실시간 시연 서버. 이 컴퓨터에서만 접속된다(127.0.0.1).

저장된 DataSense 트래픽을 1초마다 한 줄씩 흘려 보내고, 모델이 그 자리에서 판정한 결과를 관리자 화면에 보낸다.
실제 네트워크로 공격을 보내지 않는다.

    python src/live_server.py      # 브라우저가 열리지 않으면 http://127.0.0.1:8770
"""
from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import CRITICAL, SEVERITY, WEIGHTS, device_importance  # noqa: E402
from export_dashboard import PLACE, SHORT  # noqa: E402
from factory_scenario import DEVICES  # noqa: E402
from live_engine import Engine, Feed  # noqa: E402
from preprocess import ROOT  # noqa: E402

DASH = ROOT / "dashboard"
AUTO = 0.25  # 자동 공격: 1초에 새 공격이 시작될 확률
BURST = 5


def short(v) -> list:
    return [int(x) if float(x).is_integer() else float(f"{x:.4g}") for x in np.asarray(v, float)]


def dumps(o) -> str:
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"), default=lambda x: x.item())


class Demo:
    def __init__(self, engine: Engine):
        self.G, self.lock, self.clients = engine, threading.Lock(), []
        self.running = self.auto = False
        self.err, self.sent = "", 0  # sent: 원본 행까지 보낸 공격 수
        F, T = engine.F, engine.F.T
        devs = [{"id": d, "name": SHORT[d], "zone": z, "place": PLACE.get(d, z), "role": r, "imp": device_importance(d),
                 "critical": device_importance(d) >= CRITICAL, "can": sorted(F.runs.get(d, {}))} for d, (z, r) in DEVICES.items()]
        self.data_js = "const DATA=" + dumps({
            "live": True, "T": T, "open": 0, "severity": SEVERITY, "weights": WEIGHTS, "devices": devs, "traffic": [""] * len(devs),
            "phases": [[f"{s // 60}분", s, min(s + 120, T)] for s in range(0, T, 120)], "attacks": [], "incidents": [], "sounds": [], "caution": []}) + ";\n"
        self.rows_js = "const ROWS=" + dumps({"feats": F.feats, "variant": [], "source": [], "source_sec": [], "rows": [],
                                              "normal": [[short(v) for v in F.normal[d]] for d in DEVICES]}) + ";\n"

    def state(self, full: bool = False, since: int = 0) -> dict:
        G = self.G
        new = G.attacks if full else G.attacks[since:]
        s = {"t": G.t - 1, "running": self.running, "auto": self.auto, "ms": round(G.ms), "calls": G.calls, "end": G.t >= G.F.T, "err": self.err,
             "attacks": [[a["d"], a["s"], a["e"], a["type"], a["det"]] for a in G.attacks], "incidents": G.incidents, "sounds": G.sounds,
             "caution": [{k: c[k] for k in ("d", "s", "t", "real")} for c in G.caution],
             "traces": [{"d": d, "start": start, "steps": steps} for (d, start), steps in G.traces.items()],
             "from": 0 if full else since,
             "rows": [{"variant": a["variant"], "source": a["source"], "source_sec": a["source_sec"],
                       "rows": [0 if r is None else short(r) for r in G.attack_rows(a)]} for a in new]}
        if full:
            s["full"], s["on"] = True, G.on[:, :G.t].astype(int).T.tolist()
        elif G.t:
            s["on"] = [G.on[:, G.t - 1].astype(int).tolist()]
        return s

    def push(self, full: bool = False) -> None:  # lock 안에서 부른다
        msg = f"data: {dumps(self.state(full, self.sent))}\n\n".encode()
        self.sent = len(self.G.attacks)
        for q in list(self.clients):
            if q.qsize() > 60:  # 오래 멈춘 화면은 끊는다. 다시 연결하면 전체 상태를 받는다
                self.clients.remove(q)
                q.put(None)
            else:
                q.put(msg)

    def loop(self) -> None:
        nxt = time.monotonic()
        while True:
            nxt = max(nxt + 1, time.monotonic())
            time.sleep(max(nxt - time.monotonic(), 0))
            with self.lock:
                if not self.running:
                    continue
                try:
                    if self.auto and self.G.rng.rand() < AUTO:
                        self.random_attack()
                    self.G.step()
                except Exception as e:  # 화면에 알리고 멈춘다
                    self.running, self.err = False, f"판정 중 오류: {e}"
                    print(self.err, file=sys.stderr, flush=True)
                if self.G.t >= self.G.F.T:
                    self.running = False
                self.push()

    def random_attack(self) -> dict | None:
        kinds = sorted({k for v in self.G.F.runs.values() for k in v})
        try:
            return self.G.inject(kinds[self.G.rng.randint(len(kinds))])
        except ValueError:
            return None

    def command(self, c: dict) -> dict:
        with self.lock:
            do = c.get("do")
            if do == "run":
                self.running = bool(c.get("on")) and self.G.t < self.G.F.T
            elif do == "auto":
                self.auto = bool(c.get("on"))
                self.running = self.running or self.auto and self.G.t < self.G.F.T
            elif do == "reset":
                self.G.reset()
                self.running = self.auto = False
                self.err, self.sent = "", 0
            elif do in ("attack", "burst"):
                if do == "attack":
                    if c.get("kind") not in SEVERITY or c.get("dev") not in (None, *DEVICES):
                        raise ValueError("알 수 없는 공격이나 장비입니다")
                    got = [self.G.inject(c["kind"], c.get("dev"), int(c["dur"]) if c.get("dur") else None)]
                else:
                    got = []
                    for _ in range(40):  # 고른 종류를 받을 장비가 없으면 다른 종류로 다시 뽑는다
                        got += [a for a in [self.random_attack()] if a]
                        if len(got) == BURST:
                            break
                    if not got:
                        raise ValueError("시연 시간이 얼마 남지 않았습니다. 처음부터 다시 시작하세요")
                self.running = True
                return {"sent": [[a["d"], a["type"], a["e"] - a["s"]] for a in got]}
            else:
                raise ValueError("알 수 없는 명령입니다")
            self.push(full=True)
            return {}


def handler(demo: Demo, port: int):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    static = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"), "/plant3d.js": ("plant3d.js", "text/javascript")}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code: int, body: bytes, kind: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def ok_host(self) -> bool:  # 다른 사이트가 이 서버를 부르지 못하게 한다
            o = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (o is None or o.removeprefix("http://") in hosts)

        def do_GET(self):
            path = self.path.split("?")[0]
            if not self.ok_host():
                return self.reply(403, b"forbidden", "text/plain")
            if path in static:
                return self.reply(200, (DASH / static[path][0]).read_bytes(), static[path][1])
            if path == "/data.js":
                return self.reply(200, demo.data_js.encode(), "text/javascript")
            if path == "/decision_traces.js":
                # Live decisions arrive with each server event, independently of the offline replay.
                return self.reply(200, b"const DECISIONS=[];", "text/javascript")
            if path == "/attack_rows.js":
                return self.reply(200, demo.rows_js.encode(), "text/javascript")
            if path != "/events":
                return self.reply(404, b"not found", "text/plain")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            q: queue.Queue = queue.Queue()
            with demo.lock:
                q.put(f"data: {dumps(demo.state(full=True))}\n\n".encode())
                demo.clients.append(q)
            try:
                while True:
                    try:
                        msg = q.get(timeout=15)
                    except queue.Empty:
                        msg = b": ping\n\n"
                    if msg is None:
                        break
                    self.wfile.write(msg)
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                with demo.lock:
                    if q in demo.clients:
                        demo.clients.remove(q)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not self.ok_host() or self.headers.get("Content-Type") != "application/json" or self.path != "/cmd" or n > 2000:
                return self.reply(403, b"forbidden", "text/plain")
            try:
                out, code = demo.command(json.loads(self.rfile.read(n))), 200
            except ValueError as e:
                out, code = {"error": str(e)}, 400
            except (TypeError, AttributeError):
                out, code = {"error": "알 수 없는 명령입니다"}, 400
            self.reply(code, dumps(out).encode(), "application/json")
    return H


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # 윈도우에서 같은 포트를 두 번 여는 것을 막는다


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--no-open", action="store_true", help="브라우저를 자동으로 열지 않음")
    a = ap.parse_args()
    if not (ROOT / "artifacts" / "live" / "feed.joblib").exists():
        sys.exit("artifacts/live 폴더가 없습니다. python src/live_prepare.py 를 먼저 실행하세요.")
    print("모델 20개와 트래픽을 읽는 중입니다...", flush=True)
    demo = Demo(Engine(Feed()))
    try:
        srv = Server(("127.0.0.1", a.port), handler(demo, a.port))
    except OSError:
        sys.exit(f"{a.port}번 포트를 이미 쓰고 있습니다. --port 8771 처럼 다른 번호를 쓰세요.")
    threading.Thread(target=demo.loop, daemon=True).start()
    url = f"http://127.0.0.1:{a.port}"
    print(f"준비됐습니다. {url}  (끝내려면 Ctrl+C)", flush=True)
    if not a.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
