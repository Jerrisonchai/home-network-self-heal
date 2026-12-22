"""
NetPulse — Self-Healing Home Network
Phase 1: Monitor + Classify + Log + Telegram alert

Target: Unifi Skyworth GN630V AX3000 GPON ONT + WiFi 6 router (2-in-1).

Probes internet health, classifies healthy/degraded/down, logs to JSONL,
and alerts on state changes. Phase 2 (smart-plug auto-reboot) plugs in here.

Usage:
    python netpulse.py            # continuous loop (Ctrl+C to stop)
    python netpulse.py --once     # single probe, print + log, then exit
"""
import os
import re
import sys
import json
import time
import socket
import datetime
import subprocess
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

BASE = Path(__file__).resolve().parent
CONFIG_PATH = BASE / "config.json"
LOG_DIR = BASE / "data"
LOG_PATH = LOG_DIR / "netpulse.jsonl"

# Telegram creds live in the same .env the trading bot uses.
ENV_FILE = Path(r"C:\Users\ADMIN\Desktop\Scan Outliers\.env")


# ---------------------------------------------------------------- config
def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def load_telegram():
    token = admin_id = None
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                token = line.split("=", 1)[1].strip()
            elif line.startswith("TELEGRAM_ADMIN_ID="):
                admin_id = line.split("=", 1)[1].strip()
    return token, admin_id


def get_default_gateway():
    """Return the LAN default gateway IP (fallback to config gateway)."""
    try:
        out = subprocess.run(
            ["ipconfig"], capture_output=True, text=True, timeout=10
        ).stdout
        # First non-0.0.0.0 default gateway found across adapters
        m = re.search(r"Default Gateway[ .]*:\s*(\d+\.\d+\.\d+\.\d+)", out)
        if m and m.group(1) != "0.0.0.0":
            return m.group(1)
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- probes
def ping_probe(host, count=4, timeout_ms=1000):
    """Ping a host and return {ok, latency_ms, loss_pct, received}. Windows ping."""
    try:
        out = subprocess.run(
            ["ping", "-n", str(count), "-w", str(timeout_ms), host],
            capture_output=True, text=True, timeout=count * timeout_ms / 1000 + 5,
        ).stdout
    except Exception as e:
        return {"ok": False, "latency_ms": None, "loss_pct": 100.0, "received": 0, "error": str(e)}

    loss_m = re.search(r"(\d+)%\s*loss", out)
    avg_m = re.search(r"Average\s*=\s*(\d+)ms", out)
    recv_m = re.search(r"Received\s*=\s*(\d+)", out)

    loss_pct = float(loss_m.group(1)) if loss_m else 100.0
    avg_ms = int(avg_m.group(1)) if avg_m else None
    received = int(recv_m.group(1)) if recv_m else 0

    return {"ok": received > 0, "latency_ms": avg_ms, "loss_pct": loss_pct, "received": received}


def dns_probe(domain):
    """Time a DNS resolution; return latency in ms (or None on failure)."""
    try:
        t0 = time.perf_counter()
        socket.getaddrinfo(domain, None)
        return round((time.perf_counter() - t0) * 1000, 1)
    except Exception:
        return None


# ---------------------------------------------------------------- classify
def classify(gw, ext, dns_ms, th):
    """Classify overall state from gateway + external + dns probes."""
    # Down: external unreachable AND gateway unreachable (or 100% loss)
    if ext["loss_pct"] >= th["down_loss_pct"]:
        if gw["loss_pct"] >= th["down_loss_pct"]:
            return "down"
        # external down but gateway up -> upstream outage (still 'down' for the user)
        return "down"
    # Degraded: high latency/loss/dns
    if ext["loss_pct"] >= th["degraded_loss_pct"]:
        return "degraded"
    if ext["latency_ms"] is not None and ext["latency_ms"] >= th["degraded_latency_ms"]:
        return "degraded"
    if dns_ms is not None and dns_ms >= th["degraded_dns_ms"]:
        return "degraded"
    return "healthy"


# ---------------------------------------------------------------- log / alert
def log_event(entry):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def send_telegram(text, token, admin_id):
    if not token or not admin_id:
        print("[alert] Telegram not configured; skipping")
        return False
    import requests
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": admin_id, "text": text},
            timeout=10,
        )
        return r.status_code == 200
    except Exception as e:
        print(f"[alert] send failed: {e}")
        return False


# ---------------------------------------------------------------- run
def run_once(cfg, token, admin_id, verbose=True):
    gw = get_default_gateway() or cfg.get("gateway")
    tgt = cfg["targets"][0]
    n = cfg.get("ping_count", 4)
    th = cfg["thresholds"]

    gw_r = ping_probe(gw, n)
    ext_r = ping_probe(tgt, n)
    dns_ms = dns_probe(cfg["dns_domain"])

    state = classify(gw_r, ext_r, dns_ms, th)
    now = datetime.datetime.now().astimezone().isoformat()

    entry = {
        "ts": now,
        "state": state,
        "gateway": gw,
        "target": tgt,
        "gw": gw_r,
        "ext": ext_r,
        "dns_ms": dns_ms,
    }
    log_event(entry)

    if verbose:
        print(json.dumps(entry, ensure_ascii=False, indent=2))
    return state, entry


def run_forever(cfg, token, admin_id):
    interval = cfg.get("probe_interval_seconds", 60)
    deg_needed = cfg.get("consecutive_for_degraded", 3)
    alert_cooldown = cfg.get("alert_cooldown_seconds", 600)

    state = "healthy"
    deg_streak = 0
    last_alert = 0.0

    print(f"NetPulse running: interval={interval}s, targets={cfg['targets']}")
    while True:
        try:
            new_state, entry = run_once(cfg, token, admin_id, verbose=False)
        except Exception as e:
            print(f"[error] {e}")
            new_state, entry = "error", {"state": "error", "error": str(e)}

        # degraded streak logic (avoid flapping)
        if new_state == "degraded":
            deg_streak += 1
        else:
            deg_streak = 0

        effective = new_state
        if new_state == "degraded" and deg_streak < deg_needed:
            effective = "healthy"  # not yet confirmed degraded

        # state change -> alert (with cooldown)
        if effective != state:
            now = time.time()
            if now - last_alert >= alert_cooldown:
                ts = datetime.datetime.now().astimezone().strftime("%H:%M:%S")
                emoji = {"healthy": "✅", "degraded": "⚠️", "down": "🔴", "error": "❌"}.get(effective, "ℹ️")
                msg = f"{emoji} NetPulse: {state} → {effective} ({ts})\n"
                if new_state in ("degraded", "down"):
                    msg += f"latency={entry.get('ext',{}).get('latency_ms')}ms, loss={entry.get('ext',{}).get('loss_pct')}%"
                send_telegram(msg, token, admin_id)
                last_alert = now
            state = effective
            print(f"[state] {state}")

        time.sleep(interval)


def main():
    cfg = load_config()
    token, admin_id = load_telegram()
    if "--once" in sys.argv:
        run_once(cfg, token, admin_id, verbose=True)
    else:
        run_forever(cfg, token, admin_id)


if __name__ == "__main__":
    main()
