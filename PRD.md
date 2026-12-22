# PRD — Self-Healing Home Network ("NetPulse")

> **Author:** Luffy (IT/Digital Transformation) · **Date:** 2026-12-20
> **Owner:** Jerrison · **Status:** Draft v0.1 (awaiting 3 decisions in §15)
> **One-liner:** Stop manually restarting the Unifi router — monitor it, detect slowness, auto-heal it, and log *why* it happens.

---

## 1. Executive Summary

Home Unifi is "frequently slow" and the current fix is a manual modem/router restart, which works but is reactive and easy to skip. This PRD proposes **NetPulse** — a lightweight, self-healing automation that:

1. **Monitors** internet health continuously (latency, packet loss, DNS, throughput).
2. **Detects** degradation against thresholds.
3. **Auto-remediates** by power-cycling the router (smart plug) or soft-rebooting it (admin API).
4. Applies a **preventive scheduled reboot** so it rarely degrades in the first place.
5. **Logs + alerts** (Telegram + Mission Control) so we learn the *true* root cause instead of guessing.

**Key decision it forces (the IT-exec value):** it separates *local router* problems (fixable by reboot) from *upstream Unifi/ISP* problems and *WiFi congestion* problems (NOT fixable by reboot). Without this, we'd be automating a placebo.

**Cost:** ~RM40 for one smart plug (or RM0 if the router exposes a reboot API). **Runs on the existing always-on PC** — no new server.

---

## 2. Problem Statement

- **Symptom:** Home WiFi is intermittently slow; latency spikes, buffering, lag on calls/gaming/streaming.
- **Current workaround:** manually restart the modem/router → temporarily improves.
- **Pain:** manual, reactive, forgotten; "lazy to restart" → the fix must be **automatic**.
- **Blind spot:** we don't know *which layer* is slow (router, WiFi, or upstream Unifi), so we can't tell if a reboot is even the right treatment.

---

## 3. Root Cause Analysis — why "restart makes it faster" (reframe)

There is **no literal "WiFi cache"** to clear. What a restart actually flushes, and why it helps:

| # | Real cause | Mechanism | Fixed by reboot? |
|---|-----------|-----------|------------------|
| 1 | **Router memory / firmware degradation** | Consumer routers leak memory and grow state over long uptime | ✅ yes |
| 2 | **NAT / connection-table exhaustion** | 30+ devices × many connections fill the tracking table | ✅ yes |
| 3 | **Stale DNS / ARP cache** | Resolver cache goes stale, lookup delays | ✅ yes |
| 4 | **WiFi radio degradation / channel congestion** | Neighbour APs, 2.4 GHz interference | ⚠️ partially (channel change, not reboot) |
| 5 | **Router CPU thermal throttling / load** | Overheating under many devices | ⚠️ sometimes |
| 6 | **Upstream Unifi / ONT / fiber issue** | ISP-side or the Optical Network Terminal | ❌ **no** |

**Implication:** a naive "auto-reboot every day" treats symptoms. NetPulse's real job is to **classify** which of these we're hitting and act accordingly — rebooting when it helps, and surfacing data to escalate to Unifi or change WiFi config when it doesn't.

---

## 4. Proposed Solution

A Python service (**NetPulse**) running on the existing always-on PC (the OpenClaw host), integrated with the existing Telegram bot + Mission Control dashboard.

**Control loop (every 60s):**

```
        ┌──────────────────────────────────────────────┐
        │                 NetPulse (PC)                │
        │                                              │
        │  [Probe]  ping/DNS/TCP → targets             │
        │      │                                       │
        │      ▼                                       │
        │  [Classify] healthy / degraded / down        │
        │      │                                       │
        │      ├── healthy ─────────────► log, nothing │
        │      │                                       │
        │      └── degraded ──► [Remediate]            │
        │            │  Tier1: router API soft-reboot  │
        │            │  Tier2: smart-plug power-cycle  │
        │            ▼                                  │
        │  [Verify] connectivity restored? → log/alert  │
        └──────────────────────────────────────────────┘
              │                        │
      [Smart plug]             [Telegram + Mission Control]
      (power-cycle router)     (alerts + dashboard + history)
```

**Remediation tiers:**
- **Tier 1 (soft):** soft-reboot via the router's admin API (if the model exposes one — most Unifi ISP routers are locked, so this is often unavailable).
- **Tier 2 (hard):** power-cycle via a local-API smart plug (TP-Link Kasa / Sonoff / Tuya-Local) — works with *any* router, no admin credentials needed.

---

## 5. Functional Requirements (FR)

- **FR1** — Probe internet health every 60s: ICMP latency + packet loss to gateway *and* external targets (8.8.8.8, 1.1.1.1, Unifi DNS); DNS resolution latency; optional TCP throughput.
- **FR2** — Classify state: `healthy` / `degraded` / `down`, using configurable thresholds (§8).
- **FR3** — Auto-remediate on `degraded`/`down`: Tier 1 soft-reboot, fallback to Tier 2 power-cycle.
- **FR4** — Verify post-remediation connectivity; retry or escalate on failure.
- **FR5** — Preventive scheduled reboot (default 03:00 daily, configurable) during low-usage window.
- **FR6** — Log every event + metric to JSON (append-only) for history/trend analysis.
- **FR7** — Telegram alert on: remediation triggered, recovery confirmed, repeated failures, or sustained upstream outage.
- **FR8** — Publish a summary to the Mission Control dashboard (uptime, MTTR, reboot count, 7-day trend).
- **FR9** — WiFi channel congestion scan + report (Phase 2); auto channel-switch if the router API permits.
- **FR10** — Distinguish **local vs upstream**: if gateway is reachable but external is down → upstream (escalate, don't reboot).

---

## 6. Non-Functional Requirements (NFR)

- **NFR1 — Safety:** never reboot during an *active* real-time session (voice/video) unless the link is already `down`. Configurable do-not-disturb windows.
- **NFR2 — Idempotency & cooldown:** max N reboots/day (default 3); minimum cooldown between reboots (default 30 min); no reboot storm.
- **NFR3 — Reliability:** the monitor must survive the PC's own brief disconnect during a router reboot (retry, don't crash).
- **NFR4 — Low footprint:** idle <1% CPU / <50 MB RAM; runs as a background service, not a busy-loop.
- **NFR5 — Local-first:** smart-plug control over **local API** (no cloud round-trip, works during internet outage — which is exactly when we need it).
- **NFR6 — No secrets in plaintext:** router/smart-plug credentials in env/config, not committed.

---

## 7. Architecture & Data Flow

| Component | Where | Role |
|-----------|-------|------|
| **Probe** | Python (ping3/icmplib, dnspython, socket) | latency/loss/DNS/TCP measurements |
| **Classifier** | Python state machine | healthy/degraded/down |
| **Remediator** | python-kasa / tinytuya (smart plug), or requests (router API) | soft/hard reboot |
| **Scheduler** | Windows Task Scheduler / cron | 60s probe + 03:00 preventive reboot |
| **Logger** | JSONL → `data/netpulse/` | append-only history |
| **Alerter** | Telegram Bot API (existing) | event alerts |
| **Dashboard** | Mission Control (:18790) | summary endpoint |

**Data flow:** Probe → classify → (if degraded) remediate → verify → log JSONL → alert + dashboard.

---

## 8. Detection Logic (initial thresholds — tunable)

| Metric | Target | `degraded` if | `down` if |
|--------|--------|--------------|-----------|
| Latency (external, avg) | 8.8.8.8 / 1.1.1.1 | > 150 ms for 3 consecutive probes | > 1000 ms |
| Packet loss | external | > 5% for 3 probes | 100% |
| DNS resolution | 1.1.1.1 | > 500 ms | timeout |
| Throughput (optional) | speedtest endpoint | < 20% of baseline | n/a |

**Local vs upstream split (FR10):** gateway reachable + external down → **upstream**, escalate to Unifi (with logs), skip reboot.

---

## 9. Remediation & Safety Guardrails

- Cooldown ≥ 30 min between reboots; max 3/day (preventive + reactive combined).
- Power-cycle duration: off 15s → on → wait 60s → verify.
- Do-not-disturb windows (configurable; default: none — see §15 Q3).
- If 3 consecutive remediations fail to restore → alert "manual intervention + contact Unifi".
- Every reboot is logged with `reason` (degraded/down/scheduled) + `before/after` metrics for ROI proof.
- **GPON ONT note:** the Skyworth GN630V is a 2-in-1 GPON ONT + router. A power-cycle drops the fibre link and the ONT must re-register with Unifi's OLT — expect a **~2–4 min total outage** (off 30–60 s → re-register + re-auth). Recovery verification should wait **~2–3 min** before checking connectivity.
- **Smart-home coexistence:** a reboot is a brief power-cycle (~2–4 min), not a multi-hour blackout. The aircon and other appliances run on their own circuits — the smart plug only touches the router. Only WiFi-dependent *smart controls* (e.g., a cloud IR hub for the Daikin) could be affected; if so, schedule the reboot outside any smart-home on/off event windows (e.g., 03:45).

---

## 10. WiFi Optimization (Phase 2 — only if the router supports it)

- Periodic (e.g., nightly) channel scan of 2.4 GHz + 5 GHz.
- Report congestion + recommend channel/band; auto-switch if API permits.
- Recommend: move heavy devices to 5 GHz / ethernet; consider a mesh or access point if device count > ~30 (this is often the *real* fix for "slow WiFi", not rebooting).

---

## 11. Observability

- **JSONL logs** in `data/netpulse/` (one line per event/probe summary).
- **Mission Control endpoint** `/api/netpulse` → uptime %, MTTR, reboot count, 7-day trend, last event.
- **Telegram** alerts for: remediation, recovery, repeated failure, sustained upstream outage.

---

## 12. Phased Plan (1–10)

| Phase | Scope | Status |
|-------|-------|--------|
| **1. Discovery & PRD** | Router model, reboot mechanism, plug choice, scope | ✅ done |
| **2. Probe engine** | Gateway/external ping + DNS + TCP probes | ✅ done |
| **3. Classify & log** | healthy/degraded/down state machine + JSONL log | ✅ done |
| **4. Telegram alerting** | state-change alerts, streak + cooldown | ✅ done (code) |
| **5. 24/7 monitoring** | Task Scheduler + continuous baseline collection | ⬜ next |
| **6. Smart-plug control** | `python-kasa` power-cycle (blocked on plug arrival) | ⏳ waiting |
| **7. Auto-heal loop** | detect → reboot → verify + safety guardrails | ⏳ waiting |
| **8. Preventive schedule** | 3am daily reboot (timing ← Daikin timer) | ⏳ waiting |
| **9. Observability** | Mission Control `/api/netpulse` dashboard + trend history | ⬜ |
| **10. WiFi optimisation** | channel scan + report/recommend (optional) | ⬜ |

**Sequencing rationale:** ship monitoring (1–5) *before* auto-reboot (6–8) so we first learn whether slowness is local, WiFi, or upstream — otherwise we might automate the wrong fix.

---

## 13. Success Metrics (KPIs)

- **Manual restarts → 0** (fully automated).
- **Time-to-recovery (MTTR)** from detection to restored connectivity (target < 2 min).
- **% uptime** during active hours.
- **Reboot count/week** trending down (proving preventive schedule works) *or* stable + identified upstream cause.
- **Root-cause clarity:** after 2 weeks, we can state which bucket (router / WiFi / upstream) is dominant.

---

## 14. Risks & Assumptions

| Risk / Assumption | Mitigation |
|-------------------|-----------|
| Router model unknown → reboot mechanism uncertain | Phase 0 discovery; smart plug is model-agnostic fallback |
| ISP router admin is locked (no API/SSH) | Use smart plug (Tier 2) as the reliable path |
| Smart plug needs cloud → useless during outage | Choose a plug with a **local API** (Kasa/Sonoff/Tuya-Local) |
| Rebooting during a family video call | Do-not-disturb windows + "link already down" gating |
| Slowness is actually upstream/ISP | FR10 distinguishes it; we escalate with data instead of rebooting |
| PC (monitor host) reboots/crashes | Acceptable for home; optional Raspberry Pi hardening later |

---

## 15. BOM / Cost

| Item | Est. cost | Notes |
|------|-----------|-------|
| **TP-Link Kasa HS103 / KP115** (local API via `python-kasa`) | ~RM40–60 | power-cycle the router; KP115 adds energy monitoring. Ordered (Shopee, ~3-day delivery) |
| Router admin soft-reboot | RM0 | **N/A** — Skyworth GN630V is ISP-locked, no API |
| Monitor host | RM0 | existing 24-hr PC (OpenClaw host) |

---

## 16. Decisions (locked 2026-12-20)

1. **Router:** ✅ Skyworth GN630V AX3000 WiFi 6 GPON ONT + router (2-in-1). ISP-locked → **Tier-1 soft-reboot unavailable**; remediation = smart-plug power-cycle only.
2. **Smart plug:** ✅ TP-Link Kasa (HS103/KP115), ordered on Shopee (~3-day delivery).
3. **Monitor host:** ✅ existing 24-hr PC (OpenClaw host).
4. **Scope:** ✅ **full auto-heal** (monitor → detect → power-cycle → verify → alert + dashboard + preventive schedule).

**Pending (non-blocking):**
- **Aircon timer method** — remote / Daikin app / third-party IR hub? Determines whether the reboot must dodge any aircon schedule windows (and confirms no WiFi dependency).

---

*Next step: scaffold the monitor + classifier (Phase 1) now; wire the smart-plug control + preventive schedule once the Kasa arrives.*
