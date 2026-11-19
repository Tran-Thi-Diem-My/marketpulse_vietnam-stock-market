"""Read-only integration adapter. It never labels daily breadth as realtime."""
import csv
from datetime import datetime
import json
import math
from pathlib import Path

from .protocol import VN, now_vn


def intraday_snapshot(data_dir, session_date=None):
    day = session_date or now_vn().date()
    root = Path(data_dir)
    path = root / "processed" / f"vnindex_{day}.csv"
    series = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    if row.get("source") != "SSI_WEBSOCKET" or row.get("index_code") != "VNINDEX":
                        continue
                    value = float(row["index_value"])
                    received = datetime.fromisoformat(row["received_at"])
                    if not math.isfinite(value) or value <= 0 or received.tzinfo is None:
                        continue
                    series.append({"event_time": row["event_time"] or None,
                                   "received_at": received.isoformat(), "index_value": value})
                except (KeyError, TypeError, ValueError):
                    continue  # May be a row still being appended; never invent a value.
    report = root / "reports" / f"session_{day}.json"
    result = {"session_date": str(day), "source": "SSI_WEBSOCKET", "series": series,
              "latest": series[-1] if series else None,
              "daily_market_breadth_is_realtime": False,
              "note": "Daily breadth belongs to its own tradingDate; it is not tick-level breadth"}
    if series:
        result["seconds_since_last_receive"] = (now_vn() - datetime.fromisoformat(series[-1]["received_at"])).total_seconds()
    try:
        result["session_report"] = json.loads(report.read_text(encoding="utf-8")) if report.exists() else None
    except (OSError, ValueError):
        result["session_report"] = None  # Atomic report replacement can coincide with a read.
    return result
