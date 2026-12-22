# NetPulse — Self-Healing Home Network

Automatically detects and (Phase 2) fixes a frequently-slow Unifi home network.

**Target:** Unifi Skyworth GN630V AX3000 WiFi 6 GPON ONT + router (2-in-1).

## Status (Phase 1–10 — see PRD §12)
- **Phase 1–4 ✅ done:** discovery + PRD · probe engine · classify & log · Telegram alert.
- **Phase 5 ⬜ next:** 24/7 monitoring (Task Scheduler).
- **Phase 6–8 ⏳ waiting:** smart-plug control → auto-heal loop → preventive 3am reboot (blocked on Kasa plug arrival).
- **Phase 9–10 ⬜:** Mission Control dashboard · WiFi optimisation.

## Run

```powershell
# single probe (smoke test)
python netpulse.py --once

# continuous loop (every 60s)
python netpulse.py
```

## Config

`config.json` — targets, thresholds, intervals. Gateway is auto-detected from
`ipconfig` (falls back to `config.gateway`). Telegram creds are read from
`C:\Users\ADMIN\Desktop\Scan Outliers\.env` (same as the trading bot).

## Scheduling (production)

Windows Task Scheduler — run `python netpulse.py` at logon, or via OpenClaw cron.
Continuous mode is the intended deployment.

## Data

JSONL append-only log at `data/netpulse.jsonl` — one line per probe, with
`state`, latency, loss, and DNS timing. This is the evidence base for the
"local router vs WiFi vs upstream Unifi" root-cause call (PRD §3).

## Full design

See `PRD.md`.
