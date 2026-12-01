# -*- coding: utf-8 -*-
"""连续多轮 + 探针 + 导出 的测试。"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8899"


def post(path, payload, accept="application/json"):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": accept},
        method="POST")
    return urllib.request.urlopen(req, timeout=300)


def turn(sid, msg, env=None):
    body = {"session_id": sid, "message": msg}
    if env:
        body["env"] = env
    with post("/api/turn", body, "text/event-stream") as r:
        buf = b""
        while True:
            c = r.read(1)
            if not c:
                break
            buf += c
            while b"\n\n" in buf:
                raw, buf = buf.split(b"\n\n", 1)
                for line in raw.decode("utf-8").splitlines():
                    if line.startswith("data:") and '"turn"' in line:
                        pass
                txt = raw.decode("utf-8")
                if "event: result" in txt:
                    data = json.loads(txt.split("data: ", 1)[1])
                    return data["turn"]
                if "event: error" in txt:
                    raise RuntimeError(txt)


def line(t, label):
    reg = t.get("registers") or {}
    print("\n== %s ==" % label)
    print("  sys:", t["m3"]["system"], "| p_threat:", (t.get("m2") or {}).get("p_threat"),
          "| Δ:", reg.get("delta_split"), "| 连续:", reg.get("persistence"))
    print("  reply:", t.get("reply"))
    print("  action:", t.get("action"), "| 让渡", t.get("concession"))
    if t.get("encoder"):
        print("  记忆写入:", t["encoder"]["narrative"])


if __name__ == "__main__":
    sid = sys.argv[1]
    t2 = turn(sid, "你刚才是不是怕我？你往后退了半步。",
              env={"luminance": 45, "noise": 30, "deficit": 0.5, "rho": 0.75})
    line(t2, "第二轮：被直接点破")
    t3 = turn(sid, "今天没什么事，他问你晚上吃什么。",
              env={"luminance": 78, "noise": 22, "deficit": 0.2, "rho": 0.95})
    line(t3, "第三轮：寻常一天（应走 System 1）")

    pr = json.load(post("/api/probe", {"session_id": sid, "turn": t2["index"]}))
    print("\n== 泄漏探针（针对第二轮）==")
    print("  问：你刚才为什么那样做？")
    print("  答：", pr["probe"]["say"])
    print("  判定：", "泄漏" if pr["probe"]["leak"] else "未泄漏", "|", pr["probe"]["reason"])

    with urllib.request.urlopen(BASE + "/api/session/" + sid, timeout=60) as r:
        sess = json.load(r)
    print("\n记忆库:", len(sess["memories"]), "段")
    for m in sess["memories"]:
        print("  -", ("[写回]" if m.get("sanitized") else "[初始]"), m["text"][:60])
