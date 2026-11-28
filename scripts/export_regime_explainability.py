"""Read-only JSON bridge for confirmed Market Regime evidence."""
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.regime_explainability import explain_payload
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board',choices=['HOSE','HNX','UPCOM','ALL'],default='ALL')
    parser.add_argument('--date')
    parser.add_argument('--cases',action='store_true')
    args=parser.parse_args()
    if args.cases:
        from src.regime_case_studies import build_case_studies
        result=build_case_studies(ROOT)
    else:result=explain_payload(ROOT,args.board,args.date)
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
