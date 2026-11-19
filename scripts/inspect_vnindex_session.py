"""Inspect actual session evidence. Control frames alone never pass AC-03."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.protocol import now_vn


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=now_vn().date())
    args = parser.parse_args()
    root = ROOT / "data/intraday"
    path = root / "reports" / f"session_{args.date}.json"
    if not path.exists():
        print("No session evidence yet:", args.date)
        return 1
    report = json.loads(path.read_text(encoding="utf-8"))
    for code, passed in report["acceptance"].items():
        print(code, "PASS" if passed else "PENDING")
    print("Actual stored index records:", report["valid_records"])
    print("Raw frames (includes control):", report["raw_messages"])
    print("Session status:", report["session_status"])
    print("Subscribed market-time coverage (%):", report["transport_coverage_pct"])
    print("Report updated:", report["generated_at"])
    print("5 sessions recommended; not required to prove one real persisted stream.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
