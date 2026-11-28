"""Local dashboard JSON bridge; no network and no writes to financial data."""
import argparse
from datetime import date
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.stock_technical import stock_catalog, stock_history

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--catalog', action='store_true')
    parser.add_argument('--board', choices=['HOSE', 'HNX', 'UPCOM'], default='HOSE')
    parser.add_argument('--symbol', default='FPT')
    parser.add_argument('--as-of', type=date.fromisoformat)
    parser.add_argument('--timeframe', choices=['1d', '1w'], default='1d')
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    as_of = args.as_of.isoformat() if args.as_of else None
    from src.eod_preview import preview_source
    with preview_source(ROOT, args.preview, as_of):
        result = stock_catalog(ROOT, as_of) if args.catalog else stock_history(ROOT, args.board, args.symbol, as_of, args.timeframe)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))
