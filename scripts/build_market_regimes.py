"""Build Layer 2 outputs using configurable experimental project rules."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.market_regime_classifier import RegimeConfig, prepare_regime_features, classify_market_regimes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/market_regime.json")
    parser.add_argument("--indices", type=Path, default=ROOT / "data/processed/market_index_returns.csv")
    args = parser.parse_args()
    cfg = RegimeConfig(**json.loads(args.config.read_text(encoding="utf-8")))
    folder = ROOT / "data/processed"
    index = pd.read_csv(args.indices) if args.indices.exists() else None
    features = prepare_regime_features(pd.read_csv(folder / "market_indicators_daily.csv"),
                                       pd.read_csv(folder / "market_stock_daily.csv"), index, cfg)
    result = classify_market_regimes(features, cfg)
    features.to_csv(folder / "market_regime_features.csv", index=False, encoding="utf-8-sig")
    result.to_csv(folder / "market_regimes_daily.csv", index=False, encoding="utf-8-sig")
    result.groupby(["board", "regime", "classification_reason"]).size().rename("sessions").reset_index().to_csv(
        folder / "market_regime_summary.csv", index=False, encoding="utf-8-sig")
    metadata = {"method": "literature-informed project rule-based classification",
                "status": "experimental thresholds, not validated predictive regimes",
                "source_document": "Idea final GPM1 (1).docx",
                "config": asdict(cfg), "threshold_history": "previous sessions only, per board",
                "liquidity_baseline": "previous 20 sessions, excluding current",
                "priority": ["NARROW_RALLY", "BROAD_RALLY", "BROAD_SELL_OFF", "CHOPPY", "QUIET"],
                "index_rows_available": int(result.index_return_pct.notna().sum()),
                "missing_index_policy": "Narrow candidate NOT_EVALUABLE; do not silently treat as false",
                "ALL_benchmark": "Same-date VNINDEX return from HOSE; reference only, not a three-board composite; ALL indicators retain HOSE+HNX+UPCOM",
                "neutral_thresholds": "project implementation defaults, not specified numerically by source document",
                "confirmation": "counts and named signals, never probabilities"}
    (folder / "market_regime_methodology.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    print(result.groupby(["board", "regime"]).size().to_string())
    print("\nIndex data status:")
    print(result.groupby(["board", "index_data_status"]).size().to_string())
    print("\nOutput:", folder / "market_regimes_daily.csv")


if __name__ == "__main__":
    main()
