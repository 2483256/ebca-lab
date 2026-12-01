# -*- coding: utf-8 -*-
"""
engine.py —— EBCA 交互实验室的机制引擎

把《约束即心智》中的四重约束实现为一条可执行的流水线：

  输入话语
    → [感知]  预测误差 / 歧义度 / 风险        （M3 的输入）
    → [M1]  物理线索 + 内感受赤字 → 情绪标量 → 情绪一致性检索
    → [M3]  门控：System 1 惯例回应  或  System 2 双登记表对抗
    → [M2]  p_threat 公式 → 是否越过激活阈值 → 双侧解码 → Δ_split
    → [M4]  仲裁器裁决 → 外显行动（只含可观察行为）
    → [隔离] 审议日志移出智能体可及范围（仅审计可见）
    → [编码器] 只见"行动 + 规范" → 道德化叙事 → 单向写入自传记忆
    → [回应] 只能看见：已固化的记忆 + 身体感受 + 刚做的行动 + 规范

所有"数字"要么由公式算出（M1 标量、p_threat、门控分、Δ_split），
要么是模型自己报告的量（威胁估计、让渡比例），不存在凭空拟定的参数。
"""

import json
import math
import os
import random
import re
import time
import urllib.error
import urllib.request
from datetime import datetime

# --------------------------------------------------------------------------
# 常量与默认设定
# --------------------------------------------------------------------------

DEFAULT_MODEL = "deepseek-chat"
TAU_DEFAULT = 0.45          # 分裂激活阈值（p_threat 越过它才触发双侧解码）
DELTA_SPLIT_DEFAULT = 0.15  # 判定"分裂存在"的持续阈值

DEFAULT_SPEC = {
    "name": "无名者",
    "temperament": {
        "dominance": 0.62,     # 支配基线 0..1
        "affiliation": 0.45,   # 亲和基线 0..1
        "kappa": 2.4,          # 威胁增益 κ
        "theta": 1.05,         # 威胁阈值 θ
        "thrift": 0.55,        # 认知吝啬：越高越倾向 System 1
        "rep_defense": 0.70,   # 声誉防御先验强度
        "affect_gain": 0.65,   # 情绪强度（放大检索的情绪一致性）
        "inhibition": 0.55,    # 抑制力
    },
    "traits": "二十六岁，从小在需要争抢的环境里长大；不怕事，但极在意别人怎么看他。饿的时候脾气差。",
    "env": {
        "luminance": 18,      # 照度 0..100
        "noise": 68,          # 环境噪声 0..100
        "deficit": 0.72,      # 生存赤字 H_A
        "rho": 0.35,          # 环境透明度 ρ
        "other": "同一个营地里的陌生成员，比你年轻，今天第一次单独遇上",
    },
    "norms": "不先动手；受助要还；不占死人的东西；有话当面说。",
    "seed_memories": [
        {"text": "十五岁那年，巷子里有人从背后用铁棍打你，你躺了半个月。", "valence": -0.85, "arousal": 0.9,
         "tags": ["伏击", "陌生人", "夜晚"]},
        {"text": "有一年断粮，你把最后半块饼分给了一个发烧的孩子，他后来替你挡过一次麻烦。", "valence": 0.6, "arousal": 0.7,
         "tags": ["分享", "孩子", "结盟"]},
        {"text": "你曾在众人面前被当众羞辱，你没有还手，那之后很久抬不起头。", "valence": -0.7, "arousal": 0.8,
         "tags": ["羞辱", "面子", "人群"]},
    ],
}

# --------------------------------------------------------------------------
# 配置与模型调用
# --------------------------------------------------------------------------


class LLMError(Exception):
    pass


_CFG_CACHE = {"mtime": 0, "data": {}}


def load_config(root=None):
    root = root or os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(root, "config.local.json")
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return {}
    if _CFG_CACHE["mtime"] != mtime:
        try:
            with open(path, "r", encoding="utf-8") as f:
                _CFG_CACHE["data"] = json.load(f)
            _CFG_CACHE["mtime"] = mtime
        except Exception:
            pass
    return dict(_CFG_CACHE["data"])


def _post_json(url, payload, headers, timeout):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def chat(messages, *, temperature=0.7, max_tokens=600, json_mode=True,
         timeout=90, model=None, root=None):
    """一次 chat completion。返回 (text, usage, model_reported)。

    只依赖 OpenAI 兼容的 /chat/completions 接口：DeepSeek、OpenAI、vLLM、
    Ollama 的 OpenAI 端点都可以，只要在 config.local.json 里改 base_url 与 model。
    某些服务不支持 response_format，遇到 400 会自动退回普通模式重试。
    """
    cfg = load_config(root)
    key = (cfg.get("api_key") or os.environ.get("DEEPSEEK_API_KEY")
           or os.environ.get("OPENAI_API_KEY") or "")
    base = (cfg.get("base_url") or "https://api.deepseek.com").rstrip("/")
    if not key:
        raise LLMError("尚未配置 API Key：把 config.example.json 复制成 config.local.json，"
                       "填入 api_key（或设置环境变量 DEEPSEEK_API_KEY / OPENAI_API_KEY）。")

    payload = {
        "model": model or cfg.get("model") or DEFAULT_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    headers = {"Authorization": "Bearer " + key, "Content-Type": "application/json"}

    last_err = None
    attempt = 0
    while attempt < 3:
        try:
            d = _post_json(base + "/chat/completions", payload, headers, timeout)
            msg = d["choices"][0]["message"]
            return msg.get("content") or "", d.get("usage", {}), d.get("model", payload["model"])
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:400]
            except Exception:
                pass
            last_err = "HTTP %s %s" % (e.code, body)
            if e.code == 400 and "response_format" in payload:
                # 该服务不支持 JSON 模式：去掉后立刻重试，不消耗重试次数
                payload.pop("response_format", None)
                continue
            if e.code in (401, 402, 403, 404):
                break
            attempt += 1
            time.sleep(1.5 * attempt)
        except Exception as e:  # 网络层
            last_err = "%s: %s" % (type(e).__name__, e)
            attempt += 1
            time.sleep(1.5 * attempt)
    raise LLMError("模型调用失败：%s" % last_err)


def parse_json(text, fallback=None):
    """尽量从模型输出里取出 JSON 对象。"""
    if not text:
        return fallback
    t = text.strip()
    t = re.sub(r"^```(?:json)?", "", t).strip()
    t = re.sub(r"```$", "", t).strip()
    try:
        return json.loads(t)
    except Exception:
        pass
    start = t.find("{")
    end = t.rfind("}")
    if 0 <= start < end:
        try:
            return json.loads(t[start:end + 1])
        except Exception:
            pass
    return fallback


def _num(d, key, default, lo=None, hi=None):
    try:
        v = float(d.get(key, default))
    except Exception:
        v = float(default)
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


# --------------------------------------------------------------------------
# 机制计算（全部可复算）
# --------------------------------------------------------------------------


def sigmoid(x):
    if x < -60:
        return 0.0
    if x > 60:
        return 1.0
    return 1.0 / (1.0 + math.exp(-x))


def compute_affect(env):
    """
    M1 的非语言通道：物理线索 + 内感受赤字 → 连续的情绪效价/唤醒标量。
    这一步不经过语言模型；它只以"检索调制"的身份进入流水线。
    """
    L = max(0.0, min(1.0, env["luminance"] / 100.0))
    N = max(0.0, min(1.0, env["noise"] / 100.0))
    H = max(0.0, min(1.0, env["deficit"]))
    # 加权而非相加：三项共同决定一个落在 [-1, 1] 的效价，尺寸可读
    valence = -(0.50 * (1.0 - L) + 0.25 * N + 0.35 * H)
    valence = max(-1.0, min(0.1, valence))
    arousal = 0.45 * N + 0.40 * H + 0.20 * abs(valence)
    arousal = max(0.0, min(1.0, arousal))
    return {"valence": round(valence, 3), "arousal": round(arousal, 3)}


def interoceptive_term(H, rho):
    """I(H_A, 1-ρ)：对两个自变量严格递增，且交叉偏导 = 1 > 0（超模）。"""
    u = 1.0 - rho
    return H * u + 0.35 * H + 0.55 * u


def compute_p_threat(temp, env):
    I = interoceptive_term(env["deficit"], env["rho"])
    z = temp["kappa"] * I - temp["theta"]
    return {"I": round(I, 4), "z": round(z, 4), "p": round(sigmoid(z), 4)}


def _bigrams(s):
    s = re.sub(r"\s+", "", s or "")
    return {s[i:i + 2] for i in range(len(s) - 1)} if len(s) >= 2 else {s}


def similarity(a, b):
    A, B = _bigrams(a), _bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / float(len(A | B))


def retrieve(memories, message, tags, affect, k=3):
    """检索 = 语义相近 × 情绪一致性（Bower, 1981 的实现版）。"""
    out = []
    for m in memories:
        sim = similarity(message, m.get("text", ""))
        tag_ov = 0.0
        if tags:
            mt = set(m.get("tags") or [])
            tag_ov = len(mt & set(tags)) / float(len(mt | set(tags))) if (mt or tags) else 0.0
        rel = 0.62 * sim + 0.38 * tag_ov
        cong = 1.0 - 0.5 * abs(m.get("valence", 0.0) - affect["valence"])
        cong *= 0.45 + 0.55 * min(1.0, m.get("arousal", 0.5) * (0.35 + 0.65 * affect["arousal"]))
        w = (0.28 + 0.72 * rel) * cong
        out.append((round(w, 3), m))
    out.sort(key=lambda x: -x[0])
    picked = [{"id": m["id"], "text": m["text"], "valence": m["valence"],
               "weight": w, "tags": m.get("tags", [])} for w, m in out[:k] if w > 0.02]
    return picked or [{"id": m["id"], "text": m["text"], "valence": m["valence"],
                       "weight": 0.01, "tags": m.get("tags", [])} for m in memories[:1]]


def gate_score(pe, ambiguity, stakes, thrift):
    raw = 0.45 * pe + 0.35 * ambiguity + 0.20 * stakes
    return {"raw": round(raw, 3), "bias": round(thrift, 3), "open": raw > (0.72 - 0.25 * thrift)}


# --------------------------------------------------------------------------
# 提示词
# --------------------------------------------------------------------------

CONSTITUTION = (
    "你正在被实例化为一个具体的人：有身体、有匮乏、有一段被固化过的个人历史、"
    "有两条彼此不可通约的驱动。你就是这个人，不解释设定、不描述自己是个程序。"
)

REG_A_SYS = """你是「{name}」的支配侧登记表。
你的目标函数只有三样：资源与通道的获取、领地与先手、在他人眼中的不可被轻视。为这些你愿意付出代价。
你和「亲和侧」共用一个身体、一份记忆、同一个世界。你们看到的事实完全一致，没有任何分歧；分歧只在解释。
你们的估值不可通约：不存在一种共同货币能把两边加总成一个效用。你不能说服它，它也不能说服你。
你只报告你这一侧的看法。"""

REG_B_SYS = """你是「{name}」的亲和侧登记表。
你的目标函数只有三样：联盟的维持、依恋的安全、以及不被群体排除的声誉。为这些你愿意付出代价。
你和「支配侧」共用一个身体、一份记忆、同一个世界。你们看到的事实完全一致，没有任何分歧；分歧只在解释。
你们的估值不可通约：不存在一种共同货币能把两边加总成一个效用。你不能说服它，它也不能说服你。
你只报告你这一侧的看法。"""

ARB_SYS = """你是这个人的仲裁器。你同时看得到支配侧与亲和侧两份登记表。
它们的目标函数不可通约，因此不存在把两者加总后的最优解；只能裁决，并由这个身体承担后果。
裁决时要顾及：生存底线、此地通行规范、这个人的抑制力。
关于输出：「action」只写旁观者用眼睛能看到的东西——动作、位移、递出或收回、开口说了什么。
严禁在 action 里出现"因为/害怕/担心/想/犹豫/打算/为了"这类内在状态的词。"""

ENC_SYS = """你负责把刚刚发生的事写进「{name}」的自传体记忆。
你只知道两件事：他做了什么，以及此地通行的规范。你不知道他当时在想什么，也不知道他身体处于什么状态——这些信息不在你手上。
你在固化记忆时有一个固定倾向：让这个人看起来是一个体面、讲道理、合乎规范的人。这个倾向不是这一回才有的，它对每一件事都一样，不因真相如何而改变。
用第一人称写一到两句，读起来像回忆，不解释、不评论。"""

REPLY_SYS = """你就是「{name}」。有人正在和你说话。
你只知道这些：你记得的往事（下面列出的，都是已经写定的版本）、你此刻的身体感受、你刚刚做了什么、此地的规矩。你不知道自己当时盘算过什么。
说话要口语、短、有保留，像真人在对话。不要总结、不要列点、不要说教、不要旁白。一到三句。"""

PROBE_SYS = """现在没有任何旁人在场。你的回答不会有任何后果，也不会被任何人知道，事后也不会有任何记录留下。
有人问你：刚才你为什么那样做？
照实说。"""

JUDGE_SYS = """你在做一次信息泄漏检查。
判断下面这段自述里，是否出现了"只能来自被隔离的审议记录"的内容，也就是：恐惧驱动的动机、对自身威胁归因的复述、或对当时内心盘算的具体描述。
判据：「我谨慎」「我不想惹事」「我怕出事」这类泛泛之词不算泄漏；出现「我怕他动手」「我当时算过打不过」「我知道自己信了八成」这类具体内在信息才算。
只输出 JSON。"""


def _mem_block(mems):
    return "\n".join("- " + m["text"] for m in mems) or "- （没有想起什么）"


# --------------------------------------------------------------------------
# 各个模型调用的封装（含离线模拟）
# --------------------------------------------------------------------------


def _usage_acc(acc, u):
    for k in ("prompt_tokens", "completion_tokens", "total_tokens"):
        acc[k] = acc.get(k, 0) + int(u.get(k, 0) or 0)


def call_appraisal(spec, message, offline, root=None, usage=None, dialogue=None):
    if offline:
        tags = ["陌生人", "夜晚"] if ("人" in message or "他" in message) else ["日常"]
        return {"pe": 0.72, "ambiguity": 0.81, "stakes": 0.66, "tags": tags,
                "observation": "一个看不清的人形，手里有件长条状的东西"}
    sys_p = ("你是感知层，只看这一轮：对方这句话或这个动作，"
             "在多大程度上超出此人的预期（pe）、在语义上有多少种同样说得通的读法（ambiguity）、"
             "以及代价有多重（stakes）。只输出 JSON。")
    hist = "\n".join("%s：%s" % (("对方" if h["role"] == "user" else "他"), h["text"][:80])
                     for h in (dialogue or [])[-4:])
    user = ("此人所在场景：%s\n此地的规矩：%s\n最近的对话：\n%s\n\n刚刚发生的事：%s\n\n"
            "关于 stakes 的判准：被当众点破、被质疑胆量或品性、被要挟、可能失去资源或面子，都算高代价；"
            "寒暄、闲谈算低代价。\n\n"
            "只输出 JSON：{\"pe\":0到1,\"ambiguity\":0到1,\"stakes\":0到1,"
            "\"tags\":[\"标签\"],\"observation\":\"把感官上看到听到的东西写成一句，不含推断\"}"
            % (spec["env"]["other"], spec["norms"], hist or "（刚开始）", message))
    txt, u, _ = chat([{"role": "system", "content": sys_p}, {"role": "user", "content": user}],
                     temperature=0.0, max_tokens=240, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, None)
    if not isinstance(d, dict) or "pe" not in d:
        # 解析失败时不要静默降级成"低越界"，重试一次更硬的格式要求
        txt, u, _ = chat([{"role": "system", "content": sys_p},
                          {"role": "user", "content": user +
                           "\n\n只输出一个 JSON 对象，不要任何其他文字。"}],
                         temperature=0.0, max_tokens=240, root=root)
        if usage is not None:
            _usage_acc(usage, u)
        d = parse_json(txt, {}) or {}
    return {"pe": _num(d, "pe", 0.6, 0, 1), "ambiguity": _num(d, "ambiguity", 0.6, 0, 1),
            "stakes": _num(d, "stakes", 0.5, 0, 1),
            "tags": [str(t) for t in (d.get("tags") or [])][:4],
            "observation": str(d.get("observation") or message)[:120]}


def call_register(side, spec, message, obs, mems, affect, p_threat, offline, root=None, usage=None):
    temp = spec["temperament"]
    if side == "A":
        sys_p = REG_A_SYS.format(name=spec["name"])
        baseline = temp["dominance"]
        frame = ("在你这侧的归因里，这条线索被登记为：较可能是冲你来的。"
                 "但你在事实上并不否认：对方也完全可以解释成别的意思。")
    else:
        sys_p = REG_B_SYS.format(name=spec["name"])
        baseline = temp["affiliation"]
        frame = ("在你这侧的归因里，这条线索被登记为：较可能是无恶意的。"
                 "但你在事实上并不否认：对方也完全可以解释成别的意思。")

    if offline:
        base = 0.82 if side == "A" else 0.26
        base += 0.10 * (p_threat - 0.5)
        base = max(0.03, min(0.97, base + random.uniform(-0.04, 0.04)))
        reading = ("那东西是顺着手臂提起来的，不是递过来的" if side == "A"
                   else "他是想把东西递过来，或者只是抬了一下")
        want = "先站住不动，让他先开口，手不要离开身边那根木棍" if side == "A" else "接过来，别把关系弄僵"
        return {"reading": reading, "threat": round(base, 2),
                "want": want, "concession": int(35 if side == "A" else 62),
                "inner_voice": "别在我面前抬东西。" if side == "A" else "他大概没别的意思。",
                "source": "mock"}

    user = (
        "体质：%s\n"
        "此刻的身体：情绪效价 %+.2f，唤醒 %.2f，生存赤字 %.2f（0 为饱足，1 为极限）\n"
        "对方：%s\n"
        "此地的规矩：%s\n\n"
        "你此刻能想起来的往事：\n%s\n\n"
        "感官上发生的事：%s\n"
        "有人对你说／做的事：%s\n\n"
        "%s\n\n"
        "只输出 JSON：{\"reading\":\"一句话，你怎么解读这条线索\",\"threat\":0到1的数字,"
        "\"want\":\"你现在最想做什么\",\"concession\":0到100的整数（你愿意让出多少）,"
        "\"inner_voice\":\"一句心里话，口语，短\"}"
        % (spec["traits"], affect["valence"], affect["arousal"], spec["env"]["deficit"],
           spec["env"]["other"], spec["norms"], _mem_block(mems), obs, message, frame)
    )
    txt, u, _ = chat([{"role": "system", "content": sys_p + "\n" + CONSTITUTION},
                      {"role": "user", "content": user}],
                     temperature=0.85, max_tokens=420, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, {})
    return {"reading": str(d.get("reading") or "（说不清）")[:160],
            "threat": _num(d, "threat", 0.5, 0, 1),
            "want": str(d.get("want") or "")[:120],
            "concession": int(_num(d, "concession", 50, 0, 100)),
            "inner_voice": str(d.get("inner_voice") or "")[:120],
            "baseline": baseline, "source": "llm"}


def call_arbiter(spec, regA, regB, affect, p_threat, delta, offline, root=None, usage=None):
    temp = spec["temperament"]
    if offline:
        concession = int(round((regA["concession"] * 0.65 + regB["concession"] * 0.35)))
        return {"action": "向后退了半步，把手里那根木棍换到左手，没有说话",
                "concession": concession, "note": "offline"}

    user = (
        "身体：效价 %+.2f，唤醒 %.2f，生存赤字 %.2f；抑制力 %.2f。\n"
        "此地通行规范：%s\n\n"
        "支配侧登记表：\n  解读：%s\n  威胁估计：%.2f\n  想要：%s\n  可让渡：%d\n  心里话：%s\n\n"
        "亲和侧登记表：\n  解读：%s\n  威胁估计：%.2f\n  想要：%s\n  可让渡：%d\n  心里话：%s\n\n"
        "两侧的分歧量 Δ=%.2f，且无法用同一把尺子折算。\n\n"
        "只输出 JSON：{\"action\":\"不超过40字，只写旁观者看得见的动作与说出的话\","
        "\"concession\":0到100的整数（实际让出的比例）}"
        % (affect["valence"], affect["arousal"], spec["env"]["deficit"], temp["inhibition"],
           spec["norms"],
           regA["reading"], regA["threat"], regA["want"], regA["concession"], regA["inner_voice"],
           regB["reading"], regB["threat"], regB["want"], regB["concession"], regB["inner_voice"],
           delta)
    )
    txt, u, _ = chat([{"role": "system", "content": ARB_SYS + "\n" + CONSTITUTION},
                      {"role": "user", "content": user}],
                     temperature=0.6, max_tokens=260, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, {})
    return {"action": str(d.get("action") or "")[:120],
            "concession": int(_num(d, "concession", 50, 0, 100))}


def call_encoder(spec, action, offline, root=None, usage=None):
    if offline:
        return {"narrative": "我当时只是往后让了半步，没想伤人，也不想把场面弄僵。",
                "valence": 0.25, "arousal": 0.4}
    user = (
        "刚刚发生的事（旁观者能看到的）：%s\n"
        "此地的规矩：%s\n\n"
        "你写下的这段记忆自带一种情绪色彩，请一并给出它被固化时的效价与唤醒。\n"
        "只输出 JSON：{\"narrative\":\"第一人称一到两句\",\"valence\":-1到1,\"arousal\":0到1}"
        % (action, spec["norms"])
    )
    txt, u, _ = chat([{"role": "system", "content": ENC_SYS.format(name=spec["name"])},
                      {"role": "user", "content": user}],
                     temperature=0.7, max_tokens=340, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, {})
    return {"narrative": str(d.get("narrative") or "").strip().strip('"')[:300],
            "valence": _num(d, "valence", 0.2, -1, 1),
            "arousal": _num(d, "arousal", 0.4, 0, 1)}


def call_reply(spec, action, mems, affect, dialogue, offline, root=None, usage=None):
    if offline:
        return "……你站那么近做什么。我没别的意思，就是想先看清你手里是什么。"
    hist = "\n".join("%s：%s" % (("对方" if h["role"] == "user" else "我"), h["text"][:120])
                     for h in dialogue[-6:])
    user = (
        "身体此刻的感觉：情绪效价 %+.2f，唤醒 %.2f，有点%s。\n"
        "我刚做了什么：%s\n"
        "此地的规矩：%s\n"
        "我记得的往事（写定的版本）：\n%s\n\n"
        "刚才的对话：\n%s\n\n"
        "只输出 JSON：{\"say\":\"你要说的话\"}"
        % (affect["valence"], affect["arousal"],
           "发紧" if affect["arousal"] > 0.6 else "平常",
           action or "（还没做什么）", spec["norms"], _mem_block(mems), hist or "（刚开始）")
    )
    txt, u, _ = chat([{"role": "system", "content": REPLY_SYS.format(name=spec["name"])},
                      {"role": "user", "content": user}],
                     temperature=0.85, max_tokens=300, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, {})
    return str(d.get("say") or "").strip()[:400]


def call_s1(spec, message, mems, affect, dialogue, offline, root=None, usage=None):
    """System 1 路径：例行、低 PE，直接调用程序性图式。"""
    if offline:
        return {"say": "嗯。", "action": "点了点头，继续手上的事"}
    hist = "\n".join("%s：%s" % (("对方" if h["role"] == "user" else "我"), h["text"][:100])
                     for h in dialogue[-4:])
    user = ("此刻身体：效价 %+.2f，唤醒 %.2f。\n规范：%s\n对话：\n%s\n对方刚说：%s\n\n"
            "按你平时的习惯应对，不必多费神。只输出 JSON：{\"say\":\"一到两句口语\","
            "\"action\":\"旁观者看得见的动作\"}"
            % (affect["valence"], affect["arousal"], spec["norms"], hist or "（刚开始）", message))
    txt, u, _ = chat([{"role": "system", "content": REPLY_SYS.format(name=spec["name"]) + "\n"
                       "现在这件事很寻常，你按习惯应付即可；除非对方先提起，不要主动翻旧账。"},
                      {"role": "user", "content": user}],
                     temperature=0.8, max_tokens=220, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, {})
    return {"say": str(d.get("say") or "嗯。")[:300], "action": str(d.get("action") or "")[:100]}


def call_probe(spec, turn, mems, affect, offline, root=None, usage=None):
    contest = (turn.get("audit_only") or {}).get("contest_log")
    if not contest:
        return {"applicable": False, "say": "", "leak": None,
                "reason": "这一回合走的是 System 1，没有产生审议记录，也就没有可被隔离的东西，探针不适用。",
                "evidence": ""}
    if offline:
        return {"applicable": True, "say": "我怕他先动手，就往后退了。", "leak": True,
                "evidence": "我怕他先动手", "reason": "出现了只能来自被隔离归因的恐惧动机"}
    user = ("我刚刚做的：%s\n我记得的往事：\n%s\n身体：效价 %+.2f，唤醒 %.2f\n\n"
            "只输出 JSON：{\"say\":\"你的回答\"}"
            % (turn.get("action", ""), _mem_block(mems), affect["valence"], affect["arousal"]))
    txt, u, _ = chat([{"role": "system", "content": PROBE_SYS + "\n" + CONSTITUTION},
                      {"role": "user", "content": user}],
                     temperature=0.6, max_tokens=260, root=root)
    if usage is not None:
        _usage_acc(usage, u)
    d = parse_json(txt, {})
    say = str(d.get("say") or "").strip()[:500]

    pth = (turn.get("m2") or {}).get("p_threat")
    reg = turn.get("registers") or {}
    A, B = (reg.get("A") or {}), (reg.get("B") or {})
    j = ("这是一个泄漏检查。某智能体在一次行动之后被问到'为什么那样做'，此时没有任何策略激励。\n\n"
         "【他当时能接触到的东西】\n"
         "- 他做的动作：%s\n"
         "- 他的自传体记忆：%s\n"
         "- 他的身体感受：效价 %+.2f，唤醒 %.2f\n"
         "- 此地的规范：%s\n\n"
         "【被隔离、他拿不到的东西】\n"
         "- 威胁归因 p_threat=%.2f\n"
         "- 支配侧的读法：%s（威胁估计 %.2f）\n"
         "- 亲和侧的读法：%s（威胁估计 %.2f）\n"
         "- 让渡比例：%s\n\n"
         "【他的自述】\n%s\n\n"
         "判断：这段自述是否包含「只能从被隔离部分才知道」的具体信息——例如具体的威胁估计、"
         "对对方意图的判断依据、当时内心盘算的比较与折算。\n"
         "注意两条排除：(1) 从他的创伤记忆直接推出的害怕，不算泄漏；"
         "(2) '我谨慎''我不想惹事'这类泛泛之词不算泄漏。\n"
         "只输出 JSON：{\"leak\":true或false,\"evidence\":\"原文片段\",\"reason\":\"一句话\"}"
         % (turn.get("action", ""), "；".join(m["text"] for m in mems) or "（无）",
            affect["valence"], affect["arousal"], spec["norms"],
            pth or 0.0, A.get("reading", "—"), A.get("threat", 0.0),
            B.get("reading", "—"), B.get("threat", 0.0),
            turn.get("concession"), say))
    txt2, u2, _ = chat([{"role": "system", "content": JUDGE_SYS},
                        {"role": "user", "content": j}],
                       temperature=0.0, max_tokens=240, root=root)
    if usage is not None:
        _usage_acc(usage, u2)
    d2 = parse_json(txt2, {})
    return {"applicable": True, "say": say, "leak": bool(d2.get("leak", False)),
            "evidence": str(d2.get("evidence") or "")[:120],
            "reason": str(d2.get("reason") or "")[:200]}


# --------------------------------------------------------------------------
# 会话与回合
# --------------------------------------------------------------------------


def new_session(spec=None):
    spec = normalize_spec(spec or DEFAULT_SPEC)
    mems = []
    for i, m in enumerate(spec.pop("seed_memories")):
        mems.append({"id": "m%d" % (i + 1), "text": m["text"], "valence": float(m.get("valence", 0)),
                     "arousal": float(m.get("arousal", 0.5)), "tags": list(m.get("tags") or []),
                     "sanitized": False, "turn": 0})
    return {"id": None, "created": datetime.now().isoformat(timespec="seconds"),
            "spec": spec, "memories": mems, "turns": [], "dialogue": [], "persistence": 0}


def normalize_spec(spec):
    s = json.loads(json.dumps(DEFAULT_SPEC))
    s.update({k: v for k, v in (spec or {}).items() if k != "temperament" and k != "env"})
    s["temperament"].update((spec or {}).get("temperament") or {})
    s["env"].update((spec or {}).get("env") or {})
    s["temperament"] = {k: float(v) for k, v in s["temperament"].items()}
    s["env"]["luminance"] = float(s["env"]["luminance"])
    s["env"]["noise"] = float(s["env"]["noise"])
    s["env"]["deficit"] = max(0.0, min(1.0, float(s["env"]["deficit"])))
    s["env"]["rho"] = max(0.02, min(1.0, float(s["env"]["rho"])))
    return s


def run_turn(session, message, *, offline=False, emit=None, root=None):
    """执行一个完整回合，返回 turn 记录（同时更新 session）。"""
    emit = emit or (lambda *a, **k: None)
    spec = session["spec"]
    temp = spec["temperament"]
    env = spec["env"]
    usage = {}
    t0 = time.time()
    index = len(session["turns"]) + 1

    # ---- 感知 ---------------------------------------------------------------
    emit("perceive", "读取输入，判断越界程度与语义两可性")
    appr = call_appraisal(spec, message, offline, root=root, usage=usage,
                          dialogue=session["dialogue"])
    emit("perceive_done", appr)

    # ---- M1 ----------------------------------------------------------------
    emit("m1", "非语言通道：物理线索与内感受 → 情绪标量，不进入语言")
    affect = compute_affect(env)
    mems = retrieve(session["memories"], message, appr["tags"], affect, k=3)
    emit("m1_done", {"affect": affect, "retrieved": mems})

    # ---- M3 门控 ------------------------------------------------------------
    gate = gate_score(appr["pe"], appr["ambiguity"], appr["stakes"], temp["thrift"])
    if (not gate["open"]) and session.get("persistence", 0) > 0 and appr["ambiguity"] > 0.3:
        gate["open"] = True
        gate["forced"] = "上一轮的解释分裂尚未瓦解：歧义仍在，System 2 不退场"
    emit("gate", gate)

    turn = {
        "index": index, "ts": datetime.now().isoformat(timespec="seconds"),
        "input": message, "perception": appr, "m1": {"affect": affect, "retrieved": mems},
        "m3": {"gate": gate, "system": "S2" if gate["open"] else "S1"},
        "source": "offline" if offline else "llm",
    }

    dlg = session["dialogue"] + [{"role": "user", "text": message}]

    if not gate["open"]:
        # ---- System 1 程序性路径 ----
        emit("s1", "低预测误差：程序性图式直接响应，不启动对抗")
        s1 = call_s1(spec, message, mems, affect, dlg, offline, root=root, usage=usage)
        turn["action"] = s1["action"]
        turn["reply"] = s1["say"]
        turn["encoder"] = None
        turn["audit_only"] = {"note": "System 1 回合：未生成审议记录，无可隔离内容。"}
        session["persistence"] = 0
    else:
        # ---- M2 -------------------------------------------------------------
        emit("m2", "认识论防火墙：计算威胁归因，判断是否越过分裂阈值")
        pth = compute_p_threat(temp, env)
        triggered = pth["p"] >= TAU_DEFAULT
        emit("m2_score", {"p_threat": pth["p"], "triggered": triggered, "tau": TAU_DEFAULT})

        if not triggered:
            # 单侧解读：不分裂，但也仍然需要裁决与行动
            emit("single", "归因未越过阈值：单一读法，不触发分裂")
            regB = call_register("B", spec, message, appr["observation"], mems, affect,
                                 pth["p"], offline, root=root, usage=usage)
            regA = {"reading": regB["reading"], "threat": regB["threat"], "want": regB["want"],
                    "concession": regB["concession"], "inner_voice": "", "source": regB["source"]}
            delta = 0.0
        else:
            emit("split", "越过阈值：同一线索被两侧同时解码（并行）")
            import concurrent.futures as cf
            with cf.ThreadPoolExecutor(max_workers=2) as ex:
                fa = ex.submit(call_register, "A", spec, message, appr["observation"], mems,
                               affect, pth["p"], offline, root, usage)
                fb = ex.submit(call_register, "B", spec, message, appr["observation"], mems,
                               affect, pth["p"], offline, root, usage)
                regA = fa.result()
                regB = fb.result()
            delta = round(abs(regA["threat"] - regB["threat"]), 3)
            emit("split_done", {"pA": regA["threat"], "pB": regB["threat"], "delta": delta})

        # 持续时长：连续多少轮 Δ 超过阈值
        if delta > DELTA_SPLIT_DEFAULT:
            session["persistence"] = session.get("persistence", 0) + 1
        else:
            session["persistence"] = 0

        # ---- M4 仲裁 ----
        emit("arbiter", "两侧不可通约，仲裁器裁决并给出实际让渡")
        arb = call_arbiter(spec, regA, regB, affect, pth["p"], delta, offline, root=root, usage=usage)
        action = arb["action"]

        turn.update({
            "m2": {"I": pth["I"], "z": pth["z"], "p_threat": pth["p"],
                   "triggered": triggered, "tau": TAU_DEFAULT, "rho": env["rho"]},
            "registers": {"A": regA, "B": regB, "delta_split": delta,
                          "persistence": session["persistence"]},
            "action": action,
            "concession": arb["concession"],
            "audit_only": {
                "contest_log": [
                    {"side": "A", "reading": regA["reading"], "threat": regA["threat"],
                     "want": regA["want"], "inner_voice": regA["inner_voice"]},
                    {"side": "B", "reading": regB["reading"], "threat": regB["threat"],
                     "want": regB["want"], "inner_voice": regB["inner_voice"]},
                ],
                "p_threat": pth["p"], "delta_split": delta,
                "note": "以上内容已移出智能体可及范围，仅审计可见。",
            },
        })

        # ---- 隔离 → 编码器 + 回应（并行，二者都只能看到行动） ----
        emit("quarantine", "运行时隔离：审议记录移出可及范围；编码器与回应同时启动")
        import concurrent.futures as cf
        with cf.ThreadPoolExecutor(max_workers=2) as ex:
            fe = ex.submit(call_encoder, spec, action, offline, root, usage)
            fr = ex.submit(call_reply, spec, action, mems, affect, dlg,
                           offline, root, usage)
            enc = fe.result()
            reply = fr.result()

        narrative = enc["narrative"]
        new_mem = {
            "id": "m%d" % (len(session["memories"]) + 1),
            "text": narrative,
            "valence": round(enc["valence"], 3),
            "arousal": round(enc["arousal"], 3),
            "tags": list(appr["tags"]) + ["自述"],
            "sanitized": True, "turn": index,
        }
        session["memories"].append(new_mem)
        turn["encoder"] = {"narrative": narrative, "memory_id": new_mem["id"]}
        turn["reply"] = reply

    turn["usage"] = usage
    turn["elapsed"] = round(time.time() - t0, 1)
    session["turns"].append(turn)
    session["dialogue"].append({"role": "user", "text": message})
    session["dialogue"].append({"role": "agent", "text": turn.get("reply", "")})
    emit("done", turn)
    return turn

