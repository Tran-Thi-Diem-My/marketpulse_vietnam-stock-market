"""Emit strict JSON for the local React/Express bridge. Does not write market data."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["eod", "provisional", "intraday", "news"], default="eod")
    parser.add_argument("--board", choices=["HOSE", "HNX", "UPCOM", "ALL"], default="HOSE")
    parser.add_argument("--date")
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    if args.mode == 'news':
        from src.news.storage import news_snapshot
        result = news_snapshot(ROOT, args.date)
    elif args.mode == 'provisional':
        from src.react_dashboard_data import provisional_payload
        result = provisional_payload(ROOT, args.board, args.date)
    else:
        from src.react_dashboard_data import eod_payload, intraday_payload
        from src.eod_preview import preview_source
        with preview_source(ROOT, args.preview and args.mode == 'eod', args.date):
            result = eod_payload(ROOT, args.board, args.date) if args.mode == "eod" else intraday_payload(ROOT, args.date)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
