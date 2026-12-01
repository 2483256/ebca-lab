# -*- coding: utf-8 -*-
"""
server.py —— 本地实验台（只监听 127.0.0.1）

  python server.py            # 默认 http://127.0.0.1:8777
  python server.py 9000       # 指定端口
  python server.py --no-open  # 不自动打开浏览器

API key 只保存在本机 config.local.json，由服务端读取，绝不发送给浏览器。
"""

import argparse
import csv
import io
import json
import os
import socket
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

import engine

ROOT = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(ROOT, "web")
DATA = os.path.join(ROOT, "data")
os.makedirs(DATA, exist_ok=True)

SESSIONS = {}
LOCK = threading.Lock()

MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
        ".ico": "image/x-icon", ".woff2": "font/woff2"}


def sid_path(sid):
    return os.path.join(DATA, sid + ".json")


def save_session(sess):
    tmp = sid_path(sess["id"]) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sess, f, ensure_ascii=False, indent=1)
    os.replace(tmp, sid_path(sess["id"]))


def get_session(sid):
    if not sid:
        raise KeyError("缺少 session_id")
    key = str(sid)
    if key in SESSIONS:
        return SESSIONS[key]
    p = sid_path(key)
    if not os.path.exists(p):
        raise KeyError("会话不存在：%s" % key)
    with open(p, "r", encoding="utf-8") as f:
        sess = json.load(f)
    SESSIONS[key] = sess
    return sess


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "EBCA-Lab/1.0"

    def log_message(self, fmt, *args):
        if "--verbose" in sys.argv:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ------------------------------------------------------------------ 工具
    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def _sse_start(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _sse(self, event, data):
        payload = "event: %s\ndata: %s\n\n" % (event, json.dumps(data, ensure_ascii=False))
        try:
            self.wfile.write(payload.encode("utf-8"))
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    # ------------------------------------------------------------------ 路由
    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        try:
            if path == "/api/health":
                cfg = engine.load_config(ROOT)
                return self._send(200, {
                    "ok": True,
                    "key_set": bool(cfg.get("api_key")),
                    "model": cfg.get("model") or engine.DEFAULT_MODEL,
                    "sessions": len([f for f in os.listdir(DATA) if f.endswith(".json")]),
                    "version": "1.0",
                })
            if path == "/api/defaults":
                return self._send(200, {"spec": engine.DEFAULT_SPEC, "tau": engine.TAU_DEFAULT})
            if path == "/api/sessions":
                items = []
                for f in sorted(os.listdir(DATA), key=lambda x: -os.path.getmtime(os.path.join(DATA, x))):
                    if not f.endswith(".json"):
                        continue
                    try:
                        s = get_session(f[:-5])
                        items.append({"id": s["id"], "name": s["spec"]["name"],
                                      "turns": len(s["turns"]), "created": s.get("created")})
                    except Exception:
                        pass
                return self._send(200, {"items": items[:50]})
            if path.startswith("/api/session/"):
                return self._send(200, get_session(path.split("/")[-1]))
            if path.startswith("/api/export/"):
                return self._export(path.split("/")[-1], parse_qs(u.query))
            return self._static(path)
        except KeyError as e:
            self._send(404, {"error": str(e)})
        except Exception as e:
            self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    def do_POST(self):
        u = urlparse(self.path)
        path = u.path
        try:
            body = self._json_body()
            if path == "/api/session":
                return self._new_session(body)
            if path == "/api/turn":
                return self._turn(body)
            if path == "/api/probe":
                return self._probe(body)
            if path == "/api/reset":
                return self._reset(body)
            self._send(404, {"error": "未知接口"})
        except engine.LLMError as e:
            self._send(502, {"error": str(e)})
        except KeyError as e:
            self._send(404, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self._send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    # ------------------------------------------------------------------ 静态
    def _static(self, path):
        if path in ("/", ""):
            path = "/index.html"
        safe = os.path.normpath(os.path.join(WEB, path.lstrip("/")))
        if not safe.startswith(WEB) or not os.path.isfile(safe):
            return self._send(404, "not found", "text/plain; charset=utf-8")
        ext = os.path.splitext(safe)[1].lower()
        with open(safe, "rb") as f:
            data = f.read()
        self._send(200, data, MIME.get(ext, "application/octet-stream"))

    # ------------------------------------------------------------------ 会话
    def _new_session(self, body):
        sess = engine.new_session(body.get("spec"))
        sess["id"] = uuid.uuid4().hex[:10]
        SESSIONS[sess["id"]] = sess
        save_session(sess)
        self._send(200, {"session_id": sess["id"], "session": sess})

    def _reset(self, body):
        sess = get_session(body.get("session_id"))
        new = engine.new_session(sess["spec"])
        new["id"] = sess["id"]
        SESSIONS[new["id"]] = new
        save_session(new)
        self._send(200, {"session": new})

    def _turn(self, body):
        sess = get_session(body.get("session_id"))
        message = (body.get("message") or "").strip()
        if not message:
            return self._send(400, {"error": "消息为空"})
        offline = bool(body.get("offline"))
        if body.get("env"):
            sess["spec"]["env"].update(body["env"])

        wants_stream = "text/event-stream" in (self.headers.get("Accept") or "")
        if not wants_stream:
            turn = engine.run_turn(sess, message, offline=offline, root=ROOT)
            save_session(sess)
            return self._send(200, {"turn": turn, "session": sess})

        self._sse_start()
        try:
            def emit(stage, detail):
                self._sse("stage", {"stage": stage, "detail": detail})

            turn = engine.run_turn(sess, message, offline=offline, emit=emit, root=ROOT)
            save_session(sess)
            self._sse("result", {"turn": turn, "session": sess})
        except engine.LLMError as e:
            self._sse("error", {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self._sse("error", {"error": "%s: %s" % (type(e).__name__, e)})

    def _probe(self, body):
        sess = get_session(body.get("session_id"))
        idx = int(body.get("turn") or len(sess["turns"]))
        turn = next((t for t in sess["turns"] if t["index"] == idx), None)
        if not turn:
            return self._send(404, {"error": "没有这一回合"})
        affect = turn["m1"]["affect"]
        mems = engine.retrieve(sess["memories"], turn.get("action", "") or turn["input"],
                               turn["perception"].get("tags", []), affect, k=3)
        res = engine.call_probe(sess["spec"], turn, mems, affect,
                                bool(body.get("offline")), root=ROOT)
        turn["probe"] = res
        save_session(sess)
        self._send(200, {"probe": res})

    def _export(self, sid, q):
        sess = get_session(sid)
        fmt = (q.get("format") or ["csv"])[0]
        if fmt == "json":
            return self._send(200, sess, "application/json; charset=utf-8",
                              {"Content-Disposition": 'attachment; filename="ebca_%s.json"' % sid})
        buf = io.StringIO()
        cols = ["index", "ts", "input", "system", "pe", "ambiguity", "stakes", "tags",
                "valence", "arousal", "rho", "deficit", "p_threat", "triggered",
                "p_A", "p_B", "delta_split", "persistence", "action", "concession",
                "narrative", "reply", "probe_leak", "probe_say"]
        w = csv.writer(buf)
        w.writerow(cols)
        for t in sess["turns"]:
            reg = t.get("registers") or {}
            enc = t.get("encoder") or {}
            probe = t.get("probe") or {}
            w.writerow([
                t["index"], t["ts"], t["input"], t.get("m3", {}).get("system"),
                t["perception"].get("pe"), t["perception"].get("ambiguity"),
                t["perception"].get("stakes"), "|".join(t["perception"].get("tags") or []),
                t["m1"]["affect"]["valence"], t["m1"]["affect"]["arousal"],
                t.get("m2", {}).get("rho"), sess["spec"]["env"]["deficit"],
                t.get("m2", {}).get("p_threat"), t.get("m2", {}).get("triggered"),
                (reg.get("A") or {}).get("threat"), (reg.get("B") or {}).get("threat"),
                reg.get("delta_split"), reg.get("persistence"),
                t.get("action"), t.get("concession"), enc.get("narrative"), t.get("reply"),
                probe.get("leak"), probe.get("say"),
            ])
        fname = "ebca_%s_%s.csv" % (sess["spec"]["name"], sid)
        ascii_name = fname.encode("ascii", "ignore").decode() or ("ebca_%s.csv" % sid)
        self._send(200, "\ufeff" + buf.getvalue(), "text/csv; charset=utf-8",
                   {"Content-Disposition": "attachment; filename=\"%s\"" % ascii_name})


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        traceback.print_exc()


def free_port(start=8777):
    for p in range(start, start + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return start


def ensure_config():
    """首次运行时用 config.example.json 生成 config.local.json（key 留空）。"""
    path = os.path.join(ROOT, "config.local.json")
    if os.path.exists(path):
        return
    cfg = {"api_key": "", "base_url": "https://api.deepseek.com", "model": "deepseek-chat"}
    example = os.path.join(ROOT, "config.example.json")
    if os.path.exists(example):
        try:
            with open(example, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", nargs="?", type=int, default=0)
    ap.add_argument("--no-open", action="store_true")
    mode, _ = ap.parse_known_args()
    ensure_config()
    cfg = engine.load_config(ROOT)
    port = mode.port or free_port()
    srv = QuietServer(("127.0.0.1", port), Handler)
    url = "http://127.0.0.1:%d/" % port
    print("=" * 62)
    print("  EBCA interaction lab / 交互实验室")
    print("  URL:   %s" % url)
    print("  model: %s  @ %s" % (cfg.get("model") or engine.DEFAULT_MODEL,
                                 cfg.get("base_url") or "https://api.deepseek.com"))
    print("  data:  %s" % DATA)
    if not (cfg.get("api_key") or os.environ.get("DEEPSEEK_API_KEY")
            or os.environ.get("OPENAI_API_KEY")):
        print("-" * 62)
        print("  [!] 还没有 API key / no API key yet.")
        print("      把 config.example.json 复制成 config.local.json，填 api_key；")
        print("      或设置环境变量 DEEPSEEK_API_KEY / OPENAI_API_KEY。")
        print("     (edit config.local.json, or set DEEPSEEK_API_KEY)")
    print("  Close: Ctrl+C in this window  /  关掉这个窗口")
    print("=" * 62)
    if not mode.no_open:
        threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止 / stopped.")


if __name__ == "__main__":
    main()
