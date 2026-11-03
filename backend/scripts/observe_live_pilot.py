"""Observe live WhatsApp pilot events from audit log."""
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUDIT_LOG = ROOT / ".private" / "meta_live_pilot_audit.jsonl"

def read_events():
    if not AUDIT_LOG.exists():
        return []
    records = []
    with AUDIT_LOG.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except Exception:
                    pass
    return records

def print_summary():
    events = read_events()
    print("=" * 70)
    print("BICONNECT — META LIVE PILOT EVENT AUDIT")
    print(f"Total Events Recorded: {len(events)}")
    print("=" * 70)
    for idx, e in enumerate(events, 1):
        ts = e.get("timestamp", "")
        ev = e.get("event", "")
        d = e.get("details", {})
        print(f"[{idx}] {ts} | {ev} | {json.dumps(d)}")

if __name__ == "__main__":
    print_summary()

