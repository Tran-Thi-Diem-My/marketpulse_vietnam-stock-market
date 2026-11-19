"""Session calendar, single-process lock and auditable session reports."""
import csv
from datetime import datetime, time
import json
import os
from pathlib import Path

from .protocol import VN, now_vn
from .storage import atomic_json


def boundary(day, text):
    return datetime.combine(day, time.fromisoformat(text), tzinfo=VN)


def trading_date_allowed(day, calendar):
    text = str(day)
    if not calendar["valid_from"] <= text <= calendar["valid_through"]:
        return False
    return text in calendar["trading_dates"] and text not in calendar.get("closed_dates", []) and day.weekday() < 5


class CollectorLock:
    """OS lock is released automatically even after a killed Python process."""
    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        try:
            self.handle.seek(0)
            if not self.handle.read(1):
                self.handle.write(b"0")
                self.handle.flush()
            self.handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.handle.close()
            raise RuntimeError("Another VNINDEX collector is running") from exc
        return self

    def __exit__(self, *_):
        self.handle.close()


def merge_seconds(intervals):
    merged = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return sum((end - start).total_seconds() for start, end in merged)


def session_report(data_dir, day, config):
    """Availability is subscription time intersected with market windows, not tick completeness."""
    root = Path(data_dir)
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in (root / "reports/runs").glob(f"{day}_*.json")]
    windows = [(boundary(day, a), boundary(day, b)) for a, b in config["market_windows"]]
    expected_seconds = sum((b - a).total_seconds() for a, b in windows)
    connected, gaps = [], []
    for run in runs:
        checkpoint = datetime.fromisoformat(run["checkpoint_at"])
        # An interrupted run is only credited until its last durable checkpoint.
        for interval in run.get("subscription_intervals", []):
            a = datetime.fromisoformat(interval["start"])
            b = datetime.fromisoformat(interval["end"]) if interval.get("end") else checkpoint
            connected.extend((max(a, x), min(b, y)) for x, y in windows if min(b, y) > max(a, x))
        gaps.extend(run.get("gaps", []))
    covered = merge_seconds(connected)
    csv_path = root / "processed" / f"vnindex_{day}.csv"
    first, last, valid, missing_event, different_day = None, None, 0, 0, 0
    if csv_path.exists():
        with csv_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                valid += 1
                if first is None:
                    first = row
                last = row
                missing_event += int(not row["event_time"])
                different_day += int(bool(row["event_time"]) and row["event_time"][:10] != str(day))
    raw_path = root / "raw" / f"vnindex_{day}.jsonl"
    with raw_path.open(encoding="utf-8") if raw_path.exists() else open(os.devnull) as handle:
        raw_count = sum(1 for _ in handle)
    statuses = {
        "AC-01": any(r.get("ever_connected", False) for r in runs),
        "AC-02": any(r.get("ever_subscribed", False) for r in runs),
        "AC-03": valid > 0,
        "AC-04": raw_path.exists() and csv_path.exists() and valid > 0,
        "AC-05": valid > 0 and all(r.get("timezone") == "Asia/Ho_Chi_Minh" for r in runs),
    }
    error_path = root / "reports" / f"validation_{day}.jsonl"
    error_count = len(error_path.read_text(encoding="utf-8").splitlines()) if error_path.exists() else 0
    report = {"session_date": str(day), "index_code": "VNINDEX", "source": "SSI_WEBSOCKET",
              "generated_at": now_vn().isoformat(), "runs": len(runs),
              "started_at": min((r["started_at"] for r in runs), default=None),
              "ended_at": max((r.get("ended_at") or r["checkpoint_at"] for r in runs), default=None),
              "raw_messages": raw_count, "valid_records": valid,
              "invalid_messages": error_count,
              "duplicate_records_removed": 0,
              "deduplication_policy": "No reliable source sequence/event id: retain repeated prices and timestamps",
              "reconnect_count": sum(r.get("reconnect_count", 0) for r in runs),
              "ungraceful_runs": sum(not r.get("ended_at") for r in runs), "gaps": gaps,
              "first_index_value": float(first["index_value"]) if first else None,
              "last_index_value": float(last["index_value"]) if last else None,
              "first_received_at": first["received_at"] if first else None,
              "last_received_at": last["received_at"] if last else None,
              "missing_event_times": missing_event, "event_date_differs_from_receive_date": different_day,
              "subscribed_market_seconds": covered, "expected_market_seconds": expected_seconds,
              "transport_coverage_pct": covered / expected_seconds * 100 if expected_seconds else None,
              "coverage_method": "Union of acknowledged-subscription intervals clipped to configured market windows; not event completeness",
              "session_status": "NO_INDEX_DATA" if not valid else "TRANSPORT_COVERAGE_ONLY" if covered >= .995 * expected_seconds else "PARTIAL",
              "acceptance": statuses,
              "minimum_functionality_proven": all(statuses.values()),
              "multi_session_evidence": "5 sessions is an evidence recommendation, not a prerequisite for proving one persisted WebSocket stream"}
    atomic_json(root / "reports" / f"session_{day}.json", report)
    return report
