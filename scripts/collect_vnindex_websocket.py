"""Standalone VNINDEX collector. Default: configured trading day, 08:55 to 15:05."""
import argparse
from pathlib import Path
import os
import signal
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
from src.intraday.collector import Collector, load_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/vnindex_websocket.json")
    parser.add_argument("--probe", action="store_true", help="Bounded real connection test outside normal schedule; never creates prices")
    parser.add_argument("--seconds", type=float, default=30, help="Probe duration only")
    parser.add_argument("--check-config", action="store_true")
    parser.add_argument("--scheduled", action="store_true", help="Skip very early logon; rely on the daily 08:55 trigger")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    if not os.getenv("SSI_API_KEY") or not os.getenv("SSI_API_SECRET"):
        parser.error("Missing SSI_API_KEY / SSI_API_SECRET in .env or environment")
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    config = load_config(ROOT, args.config)
    if args.check_config:
        import json
        from datetime import date
        from src.intraday.operations import trading_date_allowed
        calendar = json.loads(Path(config["calendar_file"]).read_text(encoding="utf-8"))
        print("Configuration valid; credentials present (values hidden)")
        print("2026-11-17 enabled:", trading_date_allowed(date(2026, 11, 17), calendar))
        return 0
    stop = threading.Event()
    def halt(*_):
        stop.set()
    signal.signal(signal.SIGINT, halt)
    signal.signal(signal.SIGTERM, halt)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, halt)
    return Collector(config, stop=stop).run_session(args.seconds if args.probe else None, wait_before_start=not args.scheduled)


if __name__ == "__main__":
    raise SystemExit(main())
