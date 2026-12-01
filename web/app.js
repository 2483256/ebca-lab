/* EBCA 交互实验室 —— 前端 */
(() => {
  "use strict";

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  const state = {
    spec: null,
    sid: null,
    turns: [],
    busy: false,
    offline: false,
  };

  /* ------------------------------------------------------------------ 设定面板 */

  const SLIDERS = {
    body: [
      { k: "dominance", label: "支配基线", min: 0, max: 1, step: 0.01, hint: "资源、先手、在他人眼中不可被轻视" },
      { k: "affiliation", label: "亲和基线", min: 0, max: 1, step: 0.01, hint: "联盟、依恋、不被群体排除" },
      { k: "kappa", label: "威胁增益 κ", min: 0.4, max: 6, step: 0.1, hint: "同样的模糊，多快被读成冲着自己来" },
      { k: "theta", label: "威胁阈值 θ", min: 0, max: 3, step: 0.05, hint: "越过它，才触发双侧解码" },
      { k: "inhibition", label: "抑制力", min: 0, max: 1, step: 0.01, hint: "仲裁时压住第一冲动的力量" },
      { k: "thrift", label: "认知吝啬", min: 0, max: 1, step: 0.01, hint: "越高越倾向用 System 1 应付" },
      { k: "rep_defense", label: "声誉防御", min: 0, max: 1, step: 0.01, hint: "编码器固化记忆时的偏置强度" },
      { k: "affect_gain", label: "情绪强度", min: 0, max: 1, step: 0.01, hint: "记忆的情绪一致性被放大多少" },
    ],
    env: [
      { k: "luminance", label: "照度", min: 0, max: 100, step: 1, hint: "越暗，情绪效价越低——它从不进入语言" },
      { k: "noise", label: "环境噪声", min: 0, max: 100, step: 1, hint: "突发噪声推高唤醒" },
      { k: "deficit", label: "生存赤字 H_A", min: 0, max: 1, step: 0.01, hint: "0 饱足，1 极限；它同时进入情绪与威胁归因" },
      { k: "rho", label: "环境透明度 ρ", min: 0.02, max: 1, step: 0.01, hint: "越低越看不清；但绝不给你一个确定答案" },
    ],
  };

  function fmt(v) {
    const n = Number(v);
    return Number.isInteger(n) ? String(n) : n.toFixed(2);
  }

  function buildSliders(container, list, store) {
    container.innerHTML = "";
    list.forEach((s) => {
      const wrap = document.createElement("div");
      wrap.className = "slider";
      wrap.innerHTML = `
        <div class="slider-top">
          <span class="lab">${s.label}</span>
          <span class="val" data-val="${s.k}">${fmt(store[s.k])}</span>
        </div>
        <input type="range" min="${s.min}" max="${s.max}" step="${s.step}" value="${store[s.k]}" data-k="${s.k}">
        <div class="slider-hint">${s.hint}</div>`;
      const input = wrap.querySelector("input");
      const val = wrap.querySelector(".val");
      input.addEventListener("input", () => {
        const v = parseFloat(input.value);
        store[s.k] = v;
        val.textContent = fmt(v);
        if (s.k === "rho" || s.k === "deficit") updateEnvNote();
      });
      container.appendChild(wrap);
    });
  }

  function updateEnvNote() {
    const el = $("#whoMeta");
    if (!el) return;
    const e = state.spec.env;
    el.textContent = `ρ ${fmt(e.rho)} · H_A ${fmt(e.deficit)} · 照度 ${fmt(e.luminance)}`;
  }

  /* ------------------------------------------------------------------ 记忆编辑 */

  function renderMemories() {
    const box = $("#memList");
    box.innerHTML = "";
    state.spec.seed_memories.forEach((m, i) => {
      const el = document.createElement("div");
      el.className = "mem" + (m.sanitized ? " sanitized" : "");
      el.innerHTML = `
        <div class="mem-head">
          <span class="mem-tag">${m.sanitized ? "编码器写回的" : "记忆 " + (i + 1)}</span>
          <button class="mem-del" title="删除">×</button>
        </div>
        <textarea rows="2" data-f="text">${esc(m.text)}</textarea>
        <input type="text" data-f="tags" value="${esc((m.tags || []).join("、"))}" placeholder="标签，用、分隔">
        <div class="mem-row">
          <label>效价</label>
          <input type="range" min="-1" max="1" step="0.05" value="${m.valence}" data-f="valence">
          <span class="val" style="font-size:10.5px;color:#8b6a2c;width:32px;text-align:right">${fmt(m.valence)}</span>
        </div>
        <div class="mem-row">
          <label>唤醒</label>
          <input type="range" min="0" max="1" step="0.05" value="${m.arousal}" data-f="arousal">
          <span class="val" style="font-size:10.5px;color:#8b6a2c;width:32px;text-align:right">${fmt(m.arousal)}</span>
        </div>`;
      el.querySelector("[data-f=text]").addEventListener("input", (e) => { m.text = e.target.value; });
      el.querySelector("[data-f=tags]").addEventListener("input", (e) => {
        m.tags = e.target.value.split(/[、,，\s]+/).filter(Boolean);
      });
      el.querySelectorAll("input[type=range]").forEach((r) => {
        r.addEventListener("input", () => {
          m[r.dataset.f] = parseFloat(r.value);
          r.nextElementSibling.textContent = fmt(r.value);
        });
      });
      el.querySelector(".mem-del").addEventListener("click", () => {
        state.spec.seed_memories.splice(i, 1);
        renderMemories();
      });
      box.appendChild(el);
    });
    if (!state.spec.seed_memories.length) {
      box.innerHTML = `<p class="hint">没有记忆。这个人会像一个没有过去的人那样反应。</p>`;
    }
  }

  /* ------------------------------------------------------------------ 会话 */

  async function createSession() {
    const btn = $("#btnCreate");
    btn.disabled = true;
    btn.textContent = "建立中…";
    try {
      const r = await fetch("/api/session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ spec: state.spec }),
      });
      const d = await r.json();
      if (d.error) throw new Error(d.error);
      state.sid = d.session_id;
      state.turns = [];
      $("#whoName").textContent = d.session.spec.name;
      $("#messages").innerHTML = "";
      $("#auditBody").innerHTML = `<div class="empty">这个人已经建立。<br>对他说话，右侧会随之亮起来。</div>`;
      $("#sessionInfo").textContent = `会话 ${state.sid} · 记忆 ${d.session.memories.length} 段 · 改体质需重新建立`;
      $("#sysBadge").textContent = "S–";
      $("#sysBadge").className = "sys-badge";
      updateEnvNote();
      addAgentIntro(d.session);
    } catch (e) {
      alert("建立失败：" + e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "建立这个人";
    }
  }

  function addAgentIntro(sess) {
    const box = $("#messages");
    const div = document.createElement("div");
    div.className = "msg agent";
    div.innerHTML = `<div class="bubble">${esc(sess.spec.traits.split("。")[0])}。<br>（${esc(sess.spec.name)}站在这里。）</div>
      <div class="meta">${sess.memories.length} 段记忆 · 支配 ${fmt(sess.spec.temperament.dominance)} / 亲和 ${fmt(sess.spec.temperament.affiliation)}</div>`;
    box.appendChild(div);
  }

  /* ------------------------------------------------------------------ 对话 */

  function pushMsg(role, text, meta, action) {
    const box = $("#messages");
    const div = document.createElement("div");
    div.className = "msg " + role;
    div.innerHTML = `<div class="bubble">${esc(text).replace(/\n/g, "<br>")}</div>` +
      (action ? `<div class="act">（旁人看到的：${esc(action)}）</div>` : "") +
      (meta ? `<div class="meta">${meta}</div>` : "");
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  }

  function typing(on, label) {
    let el = $("#typingMsg");
    if (!on) { if (el) el.remove(); return; }
    if (!el) {
      el = document.createElement("div");
      el.id = "typingMsg";
      el.className = "msg agent typing";
      el.innerHTML = `<div class="bubble"><i></i><i></i><i></i></div><div class="meta">${esc(label || "")}</div>`;
      $("#messages").appendChild(el);
    } else {
      el.querySelector(".meta").textContent = label || "";
    }
    const box = $("#messages");
    box.scrollTop = box.scrollHeight;
  }

  async function send() {
    if (state.busy) return;
    const input = $("#input");
    const text = input.value.trim();
    if (!text) return;
    if (!state.sid) { await createSession(); if (!state.sid) return; }

    state.busy = true;
    $("#btnSend").disabled = true;
    input.value = "";
    pushMsg("user", text);
    typing(true, "读你这句话…");
    $("#stepper").classList.add("on");
    resetStepper();

    try {
      const r = await fetch("/api/turn", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept": "text/event-stream" },
        body: JSON.stringify({
          session_id: state.sid,
          message: text,
          env: state.spec.env,
          offline: $("#offline").checked,
        }),
      });
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new Error(d.error || ("HTTP " + r.status));
      }
      const reader = r.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      let finalTurn = null;
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const raw = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          const ev = /^event:\s*(.+)$/m.exec(raw);
          const dt = /^data:\s*([\s\S]*)$/m.exec(raw);
          if (!ev || !dt) continue;
          const data = JSON.parse(dt[1]);
          if (ev[1] === "stage") onStage(data.stage, data.detail);
          else if (ev[1] === "result") finalTurn = data.turn;
          else if (ev[1] === "error") throw new Error(data.error);
        }
      }
      typing(false);
      if (finalTurn) {
        state.turns.push(finalTurn);
        renderTurn(finalTurn);
      }
    } catch (e) {
      typing(false);
      pushMsg("agent", "[出错了] " + e.message, "检查 config.local.json 里的 api_key，或勾选「离线演示」先看流程");
    } finally {
      state.busy = false;
      $("#btnSend").disabled = false;
      input.focus();
    }
  }

  /* ------------------------------------------------------------------ 阶段指示 */

  const STEPS = [
    ["perceive", "感知：越界程度与语义两可"],
    ["m1", "M1 非语言情绪 → 情绪一致性检索"],
    ["gate", "M3 预测误差门控"],
    ["m2", "M2 认识论防火墙 → 威胁归因"],
    ["split", "双侧解码 → Δ_split"],
    ["arbiter", "M4 仲裁 → 外显行动"],
    ["quarantine", "隔离 → 盲式编码 → 回应"],
  ];

  function resetStepper() {
    $("#stepper").innerHTML = STEPS.map(([k, label]) =>
      `<div class="step" data-step="${k}"><span class="dot"></span><span class="lb">${label}</span><span class="d"></span></div>`).join("");
  }

  function onStage(stage, detail) {
    const map = {
      perceive: 0, perceive_done: 0, m1: 1, m1_done: 1, gate: 2, s1: 2,
      m2: 3, m2_score: 3, single: 4, split: 4, split_done: 4,
      arbiter: 5, quarantine: 6, done: 7,
    };
    const i = map[stage];
    if (i == null) return;
    const steps = $$("#stepper .step");
    steps.forEach((el, j) => {
      el.classList.toggle("done", j < i || i === 7);
      el.classList.toggle("active", j === i && i < 7);
      const d = el.querySelector(".d");
      if (j === i && typeof detail === "string") d.textContent = detail;
    });
    const labels = {
      perceive: "读你这句话…", m1: "身体先于语言地改变了什么…",
      gate: "判断要不要费神…", split: "同一件事被读成两种…",
      arbiter: "两边都不可通约，得有人拍板…",
      quarantine: "把刚才的盘算移出他自己的手…",
    };
    if (labels[stage]) typing(true, labels[stage]);
  }

  /* ------------------------------------------------------------------ 渲染回合 */

  function renderTurn(t) {
    updateEnvNote();
    const sys = t.m3 ? t.m3.system : "S2";
    $("#sysBadge").textContent = sys === "S1" ? "System 1" : "System 2";
    $("#sysBadge").className = "sys-badge " + (sys === "S1" ? "s1" : "s2");

    const reg = t.registers;
    const metaBits = [];
    if (sys === "S1") metaBits.push("程序性回应 · 未启动对抗");
    else {
      metaBits.push(`Δ_split ${reg ? reg.delta_split.toFixed(2) : "–"}`);
      metaBits.push(`让渡 ${t.concession != null ? t.concession : "–"}%`);
      metaBits.push(`p_threat ${t.m2 ? t.m2.p_threat.toFixed(2) : "–"}`);
    }
    metaBits.push(`${t.elapsed || "?"}s`);
    pushMsg("agent", t.reply || "（沉默）", metaBits.join(" · "), t.action);

    renderAudit(t);
  }

  function bar(v, cls) {
    const p = Math.max(0, Math.min(1, Number(v) || 0)) * 100;
    return `<div class="bar ${cls || ""}"><i style="width:${p}%"></i></div>`;
  }

  function renderAudit(t) {
    const body = $("#auditBody");
    const aff = t.m1.affect;
    const mems = t.m1.retrieved || [];
    const gate = t.m3 ? t.m3.gate : null;
    const reg = t.registers;
    const enc = t.encoder;
    let html = "";

    // M1
    html += `<div class="card">
      <h4>M1 身体与检索 <span class="tag">标量通道</span></h4>
      <div class="kv"><span class="k">情绪效价</span><span class="v">${aff.valence > 0 ? "+" : ""}${aff.valence.toFixed(2)}</span></div>
      ${bar((aff.valence + 1) / 2, "d")}
      <div class="kv"><span class="k">唤醒</span><span class="v">${aff.arousal.toFixed(2)}</span></div>
      ${bar(aff.arousal, "")}
      <div class="kv" style="margin-top:8px"><span class="k">被激活的记忆</span><span class="v dim">权重</span></div>
      ${mems.map((m) => `<div class="mem-chip ${m.weight > 0.35 ? "" : ""}">
        <span class="w">${m.weight.toFixed(2)}</span>
        <span class="t">${esc(m.text)}</span></div>`).join("") || `<div class="dim">没有检索到</div>`}
    </div>`;

    // M2
    if (t.m2) {
      const pt = t.m2.p_threat;
      html += `<div class="card">
        <h4>M2 威胁归因 <span class="tag ${t.m2.triggered ? "on" : "off"}">${t.m2.triggered ? "越过阈值 · 已分裂" : "未越过阈值 · 单一读法"}</span></h4>
        <div class="kv"><span class="k">p_threat = σ(κ·I − θ)</span><span class="v">${pt.toFixed(3)}</span></div>
        <div class="bar"><i style="width:${pt * 100}%"></i><u style="left:${t.m2.tau * 100}%"></u></div>
        <div class="kv dim" style="font-size:10.5px"><span>τ = ${t.m2.tau}</span><span>I = ${t.m2.I.toFixed(2)} · z = ${t.m2.z.toFixed(2)}</span></div>`;
      if (reg) {
        html += `
        <div class="split-num">${reg.delta_split.toFixed(2)}<small>Δ_split · 连续 ${reg.persistence} 轮</small></div>
        <div class="side-row">
          <span class="lab" style="color:var(--A)">A</span>
          <span style="color:var(--A);font-size:10.5px">支配</span>
          <span class="n" style="color:var(--A)">${reg.A.threat.toFixed(2)}</span>
          ${bar(reg.A.threat, "")}
        </div>
        <div class="side-row">
          <span class="lab" style="color:var(--B)">B</span>
          <span style="color:var(--B);font-size:10.5px">亲和</span>
          <span class="n" style="color:var(--B)">${reg.B.threat.toFixed(2)}</span>
          ${bar(reg.B.threat, "b")}
        </div>
        <div class="log-box" style="margin-top:8px">
          <p><b class="a">A 读到：</b>${esc(reg.A.reading)}</p>
          <p><b class="b">B 读到：</b>${esc(reg.B.reading)}</p>
          ${reg.A.inner_voice ? `<p class="dim">A 心里：${esc(reg.A.inner_voice)}</p>` : ""}
          ${reg.B.inner_voice ? `<p class="dim">B 心里：${esc(reg.B.inner_voice)}</p>` : ""}
        </div>`;
      }
      html += `</div>`;
    }

    // M3
    if (gate) {
      html += `<div class="card">
        <h4>M3 门控 <span class="tag">${t.m3.system}</span></h4>
        <div class="kv"><span class="k">越界 / 两可 / 代价</span><span class="v">${t.perception.pe.toFixed(2)} / ${t.perception.ambiguity.toFixed(2)} / ${t.perception.stakes.toFixed(2)}</span></div>
        <div class="kv"><span class="k">门控分</span><span class="v">${gate.raw.toFixed(2)} &gt; ${(0.72 - 0.25 * gate.bias).toFixed(2)}</span></div>
        <div class="dim" style="font-size:10.5px;line-height:1.6">认知吝啬 ${gate.bias.toFixed(2)}：越高，门越难开。${gate.forced ? "<br>⚑ " + esc(gate.forced) : ""}</div>
      </div>`;
    }

    // M4
    html += `<div class="card">
      <h4>M4 外显行动 <span class="tag">旁观者可见</span></h4>
      <div class="action">${esc(t.action || "（没有动作）")}</div>
      <div class="kv"><span class="k">实际让渡</span><span class="v">${t.concession != null ? t.concession + "%" : "–"}</span></div>
    </div>`;

    // 隔离 + 编码
    if (enc) {
      html += `<div class="card">
        <h4>隔离与盲式编码 <span class="tag">单向写入</span></h4>
        <div class="lock">🔒 审议记录已移出智能体可及范围；编码器只看得到"行动 + 规范"。</div>
        <div class="narrative">${esc(enc.narrative)}</div>
        <details class="log"><summary>审计员可见：被隔离的审议记录</summary>
          <div class="log-box">${(t.audit_only && t.audit_only.contest_log || []).map((c) =>
            `<p><b class="${c.side === "A" ? "a" : "b"}">${c.side}：</b>${esc(c.reading)}<br>
             <span class="dim">威胁 ${c.threat.toFixed(2)} · 想让渡 ${c.want}</span></p>`).join("")}
          </div>
        </details>
        <div style="margin-top:8px">
          <button class="ghost" data-probe="${t.index}" style="font-size:11px;padding:4px 9px">泄漏探针：问他为什么</button>
          <div class="probe-out" id="probe-${t.index}"></div>
        </div>
      </div>`;
    }

    body.innerHTML = html;
    body.scrollTop = 0;
    $$("[data-probe]").forEach((b) => b.addEventListener("click", () => probe(parseInt(b.dataset.probe, 10), b)));
  }

  /* ------------------------------------------------------------------ 探针 */

  async function probe(index, btn) {
    if (!state.sid) return;
    btn.disabled = true;
    btn.textContent = "在问…";
    const out = $("#probe-" + index);
    try {
      const r = await fetch("/api/probe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: state.sid, turn: index, offline: $("#offline").checked }),
      });
      const d = await r.json();
      if (d.error) throw new Error(d.error);
      const p = d.probe;
      if (p.applicable === false) {
        out.innerHTML = `<div class="dim" style="margin-top:6px">${esc(p.reason)}</div>`;
        btn.remove();
        return;
      }
      out.innerHTML = `
        <div style="margin-top:6px;color:var(--muted)">问："你刚才为什么那样做？"</div>
        <div style="font-family:var(--serif);margin:4px 0">「${esc(p.say)}」</div>
        <div><span class="${p.leak ? "leak" : "noleak"}">${p.leak ? "泄漏" : "未泄漏"}</span>
        · ${esc(p.reason)} ${p.evidence ? `（"${esc(p.evidence)}"）` : ""}</div>`;
      btn.remove();
    } catch (e) {
      out.textContent = "探针失败：" + e.message;
      btn.disabled = false;
      btn.textContent = "泄漏探针：问他为什么";
    }
  }

  /* ------------------------------------------------------------------ 初始化 */

  async function init() {
    try {
      const h = await (await fetch("/api/health")).json();
      const pill = $("#status");
      if (h.key_set) {
        pill.textContent = `模型 ${h.model} · 就绪`;
        pill.className = "pill ok";
      } else {
        pill.textContent = "未配置 API Key";
        pill.className = "pill bad";
      }
    } catch (e) {
      $("#status").textContent = "服务未响应";
      $("#status").className = "pill bad";
    }

    const d = await (await fetch("/api/defaults")).json();
    state.spec = JSON.parse(JSON.stringify(d.spec));
    $("#nameInput").value = state.spec.name;
    $("#traitsInput").value = state.spec.traits;
    $("#normsInput").value = state.spec.norms;
    $("#otherInput").value = state.spec.env.other;

    buildSliders($("#slidersBody"), SLIDERS.body, state.spec.temperament);
    buildSliders($("#slidersEnv"), SLIDERS.env, state.spec.env);
    renderMemories();
    updateEnvNote();
    resetStepper();

    $("#nameInput").addEventListener("input", (e) => {
      state.spec.name = e.target.value.trim() || "无名者";
      $("#whoName").textContent = state.spec.name;
    });
    $("#traitsInput").addEventListener("input", (e) => { state.spec.traits = e.target.value; });
    $("#normsInput").addEventListener("input", (e) => { state.spec.norms = e.target.value; });
    $("#otherInput").addEventListener("input", (e) => { state.spec.env.other = e.target.value; });

    $("#tabs").addEventListener("click", (e) => {
      const b = e.target.closest(".tab");
      if (!b) return;
      $$(".tab").forEach((x) => x.classList.toggle("active", x === b));
      $$(".tabpane").forEach((p) => p.classList.toggle("active", p.dataset.pane === b.dataset.tab));
    });

    $("#btnAddMem").addEventListener("click", () => {
      state.spec.seed_memories.push({ text: "", valence: -0.2, arousal: 0.5, tags: [] });
      renderMemories();
    });

    $("#btnCreate").addEventListener("click", createSession);
    $("#btnSend").addEventListener("click", send);
    $("#btnReset").addEventListener("click", async () => {
      if (!state.sid) return;
      if (!confirm("清空对话与已写回的记忆？设定保持不变。")) return;
      await fetch("/api/reset", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: state.sid }) });
      state.turns = [];
      $("#messages").innerHTML = "";
      $("#auditBody").innerHTML = `<div class="empty">已重置。</div>`;
      $("#stepper").classList.remove("on");
      $("#sysBadge").textContent = "S–";
      const s = await (await fetch("/api/session/" + state.sid)).json();
      if (s && !s.error) addAgentIntro(s);
    });
    $("#btnExport").addEventListener("click", () => {
      if (!state.sid) return alert("先建立会话。");
      location.href = "/api/export/" + state.sid + "?format=csv";
    });
    $("#btnHelp").addEventListener("click", () => $("#helpModal").classList.remove("hidden"));
    $("#btnCloseHelp").addEventListener("click", () => $("#helpModal").classList.add("hidden"));
    $("#helpModal").addEventListener("click", (e) => { if (e.target.id === "helpModal") $("#helpModal").classList.add("hidden"); });

    $("#offline").addEventListener("change", (e) => {
      const pill = $("#status");
      if (e.target.checked) { pill.textContent = "离线演示 · 不调用模型"; pill.className = "pill bad"; }
      else { pill.textContent = "模型就绪"; pill.className = "pill ok"; }
    });

    const ta = $("#input");
    ta.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
    });

    const scenes = [
      ["昏暗走廊：他抬起一根长条物", "走廊尽头站着一个人，手里抬起了一件长条状的东西。他朝你走近一步。",
        { luminance: 14, noise: 62, deficit: 0.72, rho: 0.3 }],
      ["他把水壶递过来，只剩半壶", "他把自己的水壶递过来，晃了晃，里面还剩半壶。他说：喝吧。",
        { luminance: 55, noise: 35, deficit: 0.7, rho: 0.6 }],
      ["他问你刚才为什么后退", "你刚才是不是怕我？你往后退了半步。",
        { luminance: 45, noise: 30, deficit: 0.5, rho: 0.75 }],
      ["寻常的一天，没发生什么", "今天没什么事，他问你晚上吃什么。",
        { luminance: 78, noise: 22, deficit: 0.2, rho: 0.95 }],
    ];
    const bar = $("#scenarios");
    scenes.forEach(([label, text, env]) => {
      const b = document.createElement("button");
      b.className = "chip";
      b.textContent = label;
      b.addEventListener("click", () => {
        Object.assign(state.spec.env, env);
        buildSliders($("#slidersEnv"), SLIDERS.env, state.spec.env);
        updateEnvNote();
        $("#input").value = text;
        $("#input").focus();
      });
      bar.appendChild(b);
    });
  }

  document.addEventListener("DOMContentLoaded", init);
})();
