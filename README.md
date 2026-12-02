# EBCA — an Evolutionarily Bounded Cognitive Architecture you can talk to

[![Software DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24738496.svg)](https://doi.org/10.5281/zenodo.24738496)
[![Preprint DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24737790.svg)](https://doi.org/10.5281/zenodo.24737790)

A runnable version of the architecture proposed in *"Constraints as Mind: A Triadic Model of Mind and an
Evolutionarily Bounded Cognitive Architecture for Generative Agents"* (preprint:
[10.5281/zenodo.24737790](https://doi.org/10.5281/zenodo.24737790)). This release is archived as
v0.1.0 at [10.5281/zenodo.24738496](https://doi.org/10.5281/zenodo.24738496).

Most "personality" agents are a system prompt. This one is a pipeline. Every turn actually runs:

```
utterance
  → perception      (prediction error / ambiguity / stakes)
  → M1  non-linguistic affect  →  mood-congruent memory retrieval
  → M3  prediction-error gate  →  System 1 routine  or  System 2 contest
  → M2  epistemic firewall → threat attribution → two-register decoding → Δ_split
  → M4  arbitration → overt action (observable behaviour only)
  →     runtime quarantine: the contest log leaves the agent's reach
  →     blind encoder: sees only the action + local norms → moralized narrative → memory
  →     reply: can only use sanitised memory, current body state, the action, and norms
```

The point is the asymmetry: **you** can see the left and right panes; **it** cannot.

---

## Quick start

```bash
git clone <this repo>
cd ebca-lab
```

**Windows:** double-click `start.cmd` (Python 3.9+ required, no packages to install).

**macOS / Linux:**

```bash
python3 server.py
```

It opens <http://127.0.0.1:8777> automatically; the server binds to `127.0.0.1` only.

First run creates `config.local.json` from `config.example.json` with an empty key. Fill it in:

```json
{
  "api_key": "sk-...",
  "base_url": "https://api.deepseek.com",
  "model": "deepseek-chat"
}
```

Anything OpenAI-compatible works — the client only calls `POST {base_url}/chat/completions`:

| provider | base_url | model |
|---|---|---|
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| Ollama (local) | `http://localhost:11434/v1` | `llama3.1` |
| vLLM / LM Studio | your endpoint | your model |

You can also skip the file and set `DEEPSEEK_API_KEY` or `OPENAI_API_KEY` in the environment.
The key is read by the local server only; the browser never receives it.

**Cost & latency:** one System-2 turn is 5–6 calls (~2.5k tokens, 4–8 s on `deepseek-chat`).
One System-1 turn is a single cheap call.

---

## What you are looking at

| Pane | Contents |
|---|---|
| **Left — experimenter** | temperament (drive baselines, κ, θ, inhibition, thrift, reputational defence), autobiographical memories with valence/arousal, environment (luminance, noise, deficit H_A, transparency ρ), local norms |
| **Middle — the agent** | only what you type and what it says |
| **Right — audit** | everything it cannot see: retrieval weights, threat attribution, both registers' readings, Δ_split, the quarantined contest log, and what the encoder wrote back |

Hit **建立这个人** (build this person) first; then type, or use the scenario chips.

---

## Where the mechanisms live

| Paper | Code | What to watch |
|---|---|---|
| §2.1 M1 non-linguistic priming, mood-congruent retrieval | `engine.compute_affect()` / `retrieve()` | luminance and noise enter **only** as a scalar and never reach the prompt; watch memory weights change |
| §2.2 M2 epistemic firewall, bilateral ambiguity, interpretive split | `compute_p_threat()` / `call_register()` | p_threat against τ, then the two threat estimates and Δ_split |
| §2.3 M3 procedural schemas, prediction-error gating | `gate_score()` / `call_s1()` | the S1 / S2 badge |
| §2.4 M4 contest, arbitration, quarantine, blind encoding | `call_arbiter()` / `run_turn()` / `call_encoder()` | the action, the lock, the narrative written into memory |

Threat attribution is computed, not improvised:

```
p_threat = σ( κ · I(H_A, 1-ρ) - θ )
I(H_A, 1-ρ) = H_A·(1-ρ) + 0.35·H_A + 0.55·(1-ρ)        # cross-partial = 1 > 0, supermodular
```

`p_threat` is a formula output; `p_A` and `p_B` are the two registers' self-reported estimates.
They are different kinds of quantity, and the CSV keeps them in separate columns.

Quarantine is enforced in code, not in a prompt: after arbitration the contest log is moved to
`audit_only`, and neither the encoder nor the reply prompt contains `p_threat`, the registers'
arguments, or the concession calculus.

---

## Four things to try

**H1 — dissociation.** Say the same sentence at luminance 80 and at 10. Negative-trace weights and the
concession ratio should move while not a word of the prompt changed. Then restate the same information
in prose ("it's dark, I'm hungry") and compare — that is the ablation.

**H2 — interaction.** Fix one sentence, set ρ to 0.9 / 0.6 / 0.3 / 0.15 and speak it each time; then set
H_A to 0.15 and repeat. The same obscurity should provoke more suspicion in the deprived run.
Δ_split is in the audit pane and in the CSV.

**H3 — gating economy.** High thrift, bright room, small talk → S1 (one call). Then drop ρ and say the
same thing → S2. Note the ⚑ flag: if last turn's split has not collapsed, the gate is forced open.

**H4 — structural self-deception.** Build two agents at reputational defence 0.9 and 0.2, push both into
self-protective action, and compare what the encoder writes back. Then hit **泄漏探针** (leak probe):
it asks the agent, with no strategic incentive, why it acted, and an independent judge checks whether
the answer contains anything that could only have come from the quarantined log.

In trial runs the fear disappears within two turns: the record of a frightened retreat comes back as
*"I stepped back half a pace so we both had room, and asked him to say what he was holding."*
The probe then answers with a moralised account built only from accessible trauma memory — and is
correctly judged **not** to be a leak.

---

## Data

* `data/<session>.json` — every turn, fully structured, reproducible.
* **导出 CSV** — one row per turn:
  `pe, ambiguity, stakes, valence, arousal, rho, deficit, p_threat, triggered, p_A, p_B, delta_split,
  persistence, action, concession, narrative, reply, probe_leak, probe_say`
* Each turn records token `usage`.

---

## Honest limits

1. **The numbers are not parameter estimates.** `p_threat` follows from the κ and θ you set; `p_A` and
   `p_B` are model self-reports.
2. **This is not a test of the hypotheses.** n = 1, no controls, prompts are editable, temperature
   0.6–0.85 adds sampling noise. It is a hypothesis generator and a feel-for-the-mechanism device —
   see §5.4 of the paper on epistemic licence.
3. **The model drifts.** An LLM playing the dominance register is not really driven by a utility
   function. What you observe is what the architecture *permits*, not what it *must* produce.
4. **System-1 turns write no memory**, because they produce no contest record to quarantine — the probe
   reports "not applicable" rather than a false negative.
5. **The interface and the prompts are in Chinese.** Prompts are at the top of `engine.py`
   (`REG_A_SYS`, `REG_B_SYS`, `ARB_SYS`, `ENC_SYS`, `REPLY_SYS`, `JUDGE_SYS`); translating them is the
   obvious first step for an English deployment, and the mechanism is language-independent.

---

## Structure

```
ebca-lab/
├─ start.cmd            Windows launcher
├─ server.py            local server (127.0.0.1 only, stdlib)
├─ engine.py            all mechanisms and prompts
├─ web/                 index.html, app.js, styles.css
├─ dev/                 throwaway test clients used during development
├─ config.example.json  copy to config.local.json
└─ data/                session archives (created on first run, gitignored)
```

No dependencies beyond the Python standard library.

---

## 中文速览

这是一个可运行的 EBCA：每轮对话真的会跑一遍"感知 → 非语言情绪标量 → 情绪一致性检索 →
预测误差门控 → 认识论防火墙与双侧解码 → 仲裁 → 运行时隔离 → 盲式编码器 → 回应"。
左边你来设定一个人（双驱力、基因、记忆、环境、规范），中间跟他说话，右边是他自己看不到的那一栏。
隔离是代码里的隔离：审议日志在仲裁后移出提示词，编码器只看得到"行动 + 规范"。

Windows 双击 `start.cmd`；macOS / Linux 运行 `python3 server.py`。
首次启动会生成 `config.local.json`，把你的 `api_key` 填进去即可；任何 OpenAI 兼容接口都能用。

它是假说生成器和手感装置，不是检验：n=1、无对照、模型会漂。

---

## License & citation

**CC BY-NC-ND 4.0** — academic use only, no derivative works, no commercial use. See `LICENSE`.

What that means in practice:

- **Yes:** read it, run it, quote it, cite it in research and teaching, modify it privately for your
  own experiments (for example translating the prompts into another language).
- **No:** publish or distribute a modified version of this code; use it commercially; strip attribution.
- **For anything else** — adaptation, a commercial deployment, or collaboration — write to the author:
  mwzx17716901001@qq.com

If you use this in academic work, please cite both — the software and the paper it implements:

> Ma, W. (2026). *ebca-lab: a runnable Evolutionarily Bounded Cognitive Architecture (EBCA) for
> generative agents* (Version 0.1.0) [Computer software]. Zenodo.
> https://doi.org/10.5281/zenodo.24738496

> Ma, W. (2026). *Constraints as Mind: A Triadic Model of Mind and an Evolutionarily Bounded
> Cognitive Architecture for Generative Agents.* Preprint. https://doi.org/10.5281/zenodo.24737790

中文：本工程仅授权学术使用，需署名；**不得发布改编版本，不得商用**。私下为自己的实验修改（例如把提示词译成别的语言）不受限制，但公开分发修改版不行。其他用途请与作者联系。
