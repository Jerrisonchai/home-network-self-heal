# NetPulse — TODO

> Owner: Jerrison · Started: 2026-12-20 · Updated: 2026-12-23

Legend: ✅ done · 🔄 in progress · ⏳ blocked / waiting · ⬜ todo

## Waiting on you
- ⏳ **Smart plug arrival** — TP-Link Kasa (HS103 / KP115). Ordered Shopee, ~3-day delivery (due ~2026-12-23).
- ⏳ **Daikin timer method** — remote / Daikin app / smart IR hub? (only affects the 3am reboot timing — non-blocking).

## Build backlog
- ⬜ **24/7 monitoring** — Windows Task Scheduler so the probe runs continuously and we build a 3-day baseline *before* the plug lands.
- ⬜ **Phase 2 — auto-heal** — smart-plug power-cycle (python-kasa), safety guardrails (cooldown, max 3/day), verify-after-reboot.
- ⬜ **Preventive schedule** — 3am daily power-cycle (timing finalised once Daikin timer is known).
- ⬜ **Phase 3 — observability** — Mission Control `/api/netpulse` dashboard (uptime, MTTR, reboot count, 7-day trend).
- ⬜ **Phase 4 — WiFi optimisation (optional)** — channel congestion scan + report/recommend.

## Done
- ✅ PRD (locked decisions: Skyworth GN630V, Kasa plug, full scope).
- ✅ Phase 1 code — `netpulse.py` (probe → classify → log → Telegram alert) + `config.json` + `README.md`.
- ✅ Smoke test — healthy (4 ms / 0% loss), gateway ICMP blocked (expected, classification uses external targets).
