"""Build EOD chart data offline from existing raw SSI index snapshots."""
from pathlib import Path
import json
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.dashboard_data import extract_index_levels, enrich_index_returns, make_eod_view
from src.intraday.storage import atomic_json


def write_csv(frame, path):
    temp = path.with_suffix(".tmp")
    frame.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(path)


def main():
    processed = ROOT / "data/processed"
    levels = extract_index_levels(ROOT / "data/raw/regime_indices")
    existing = pd.read_csv(processed / "market_index_returns.csv")
    indicators = pd.read_csv(processed / "market_indicators_daily.csv")
    eod_keys = indicators[["board", "tradingDate"]].copy()
    eod_keys["tradingDate"] = pd.to_datetime(eod_keys.tradingDate).dt.normalize()
    levels = levels.merge(eod_keys, on=["board", "tradingDate"], how="inner", validate="one_to_one")
    enriched = enrich_index_returns(existing, levels)
    regimes = pd.read_csv(processed / "market_regimes_daily.csv")
    config = json.loads((processed / "market_regime_methodology.json").read_text(encoding="utf-8"))["config"]
    view = make_eod_view(indicators, regimes, levels, config["min_history"])
    expected_labels = regimes[["board", "tradingDate", "regime"]].copy()
    expected_labels["tradingDate"] = pd.to_datetime(expected_labels.tradingDate)
    pd.testing.assert_frame_equal(
        view[["board", "tradingDate", "regime"]].sort_values(["board", "tradingDate"]).reset_index(drop=True),
        expected_labels.sort_values(["board", "tradingDate"]).reset_index(drop=True), check_dtype=False)
    vnindex = levels[levels.board.eq("HOSE")].sort_values("tradingDate").rename(
        columns={"tradingDate": "trading_date", "index_points": "vnindex_points"})
    vnindex = vnindex[["trading_date", "vnindex_points", "source", "source_file"]]
    vnindex_breadth = vnindex.merge(
        view[view.board.eq("HOSE")][["tradingDate", "net_breadth_pct", "coverage_pct"]].rename(
            columns={"tradingDate": "trading_date"}), on="trading_date", how="inner", validate="one_to_one")
    if len(vnindex_breadth) != len(view[view.board.eq("HOSE")]):
        raise ValueError("VNINDEX and HOSE breadth trading dates do not align")
    write_csv(enriched, processed / "market_index_returns.csv")
    write_csv(levels, processed / "market_index_levels_daily.csv")
    write_csv(vnindex, processed / "vnindex_daily.csv")
    write_csv(vnindex_breadth, processed / "vnindex_net_breadth_daily.csv")
    write_csv(view, processed / "market_eod_dashboard.csv")
    atomic_json(processed / "dashboard_data_manifest.json", {
        "mode": "EOD", "source": "SSI REST raw securitiesSummary, never WebSocket files",
        "start_date": str(view.tradingDate.min().date()), "end_date": str(view.tradingDate.max().date()),
        "rows": len(view), "vnindex_rows": len(vnindex), "unclassified_count": int(view.regime.eq("UNCLASSIFIED").sum()),
        "labels_preserved": True, "intraday_joined": False,
        "reason_counts": view[view.regime.eq("UNCLASSIFIED")].unclassified_reason_codes.value_counts().to_dict()})
    print("VNINDEX points / matched HOSE breadth:", len(vnindex), len(vnindex_breadth))
    print("EOD rows:", len(view), "UNCLASSIFIED preserved:", int(view.regime.eq("UNCLASSIFIED").sum()))
    print(view[view.regime.eq("UNCLASSIFIED")].groupby(["board", "unclassified_reason_codes"]).size().to_string())


if __name__ == "__main__":
    main()
