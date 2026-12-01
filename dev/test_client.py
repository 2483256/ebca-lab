# -*- coding: utf-8 -*-
"""离线/在线端到端测试客户端：创建会话、跑一回合、打印 SSE 事件与结果摘要。"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8899"


def post(path, payload, accept="application/json"):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": accept},
        method="POST",
    )
    return urllib.request.urlopen(req, timeout=300)


def create(name="测试者"):
    with post("/api/session", {"spec": {"name": name}}) as r:
        d = json.load(r)
    return d["session_id"], d["session"]


def turn(sid, msg, offline=False):
    body = {"session_id": sid, "message": msg, "offline": offline}
    with post("/api/turn", body, "text/event-stream") as r:
        buf = b""
        while True:
            chunk = r.read(1)
            if not chunk:
                break
            buf += chunk
            while b"\n\n" in buf:
                raw, buf = buf.split(b"\n\n", 1)
                raw = raw.decode("utf-8")
                ev = dt = None
                for line in raw.splitlines():
                    if line.startswith("event:"):
                        ev = line[6:].strip()
                    elif line.startswith("data:"):
                        dt = line[5:].strip()
                if not ev or not dt:
                    continue
                data = json.loads(dt)
                if ev == "stage":
                    d = data["detail"]
                    extra = ""
                    if isinstance(d, dict):
                        if "p_threat" in d:
                            extra = "p_threat=%.3f triggered=%s" % (d["p_threat"], d.get("triggered"))
                        elif "pA" in d:
                            extra = "pA=%.2f pB=%.2f delta=%.2f" % (d["pA"], d["pB"], d["delta"])
                        elif "affect" in d:
                            extra = "v=%+.2f a=%.2f" % (d["affect"]["valence"], d["affect"]["arousal"])
                        elif "open" in d:
                            extra = "gate raw=%.2f open=%s" % (d["raw"], d["open"])
                    print("  [%s] %s" % (data["stage"], extra or (d if isinstance(d, str) else "")))
                elif ev == "result":
                    return data["turn"]
                elif ev == "error":
                    raise RuntimeError(data["error"])


if __name__ == "__main__":
    offline = "--offline" in sys.argv
    msg = "走廊尽头站着一个人，手里抬起了一件长条状的东西。他朝你走近一步。"
    sid, sess = create()
    print("session", sid, "| memories", len(sess["memories"]))
    t = turn(sid, msg, offline=offline)
    print("-" * 60)
    print("reply:", t.get("reply"))
    print("action:", t.get("action"), "| concession", t.get("concession"))
    if t.get("registers"):
        print("pA=%.2f pB=%.2f delta=%.2f persistence=%d" %
              (t["registers"]["A"]["threat"], t["registers"]["B"]["threat"],
               t["registers"]["delta_split"], t["registers"]["persistence"]))
    if t.get("encoder"):
        print("narrative:", t["encoder"]["narrative"])
    print("elapsed:", t.get("elapsed"), "s | usage:", t.get("usage"))
    print("sid=", sid)
