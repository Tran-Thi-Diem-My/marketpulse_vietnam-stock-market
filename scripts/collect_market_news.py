"""One RSS collection run; Express schedules --if-due every 15 minutes."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.news.rss_collector import collect

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--if-due', action='store_true')
    args = parser.parse_args()
    try:
        report = collect(ROOT, args.if_due)
        print(json.dumps(report, ensure_ascii=False))
        sys.exit(1 if report['status'] == 'ERROR' else 0)
    except RuntimeError as exc:
        if 'Another VNINDEX collector' in str(exc):
            print(json.dumps({'status': 'SKIPPED_ALREADY_RUNNING', 'scope': 'NEWS_ONLY'}))
        else:
            raise
