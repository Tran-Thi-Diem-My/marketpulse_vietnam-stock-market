"""Collect representative SSI index changes for existing Layer 1 dates.

Uses securitiesSummary's index parameter, with official identifiers checked
against indexList. No substitute index is assigned to ALL.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.ssi_api import SSIClient

ALIASES = {"HOSE": {"VNINDEX"}, "HNX": {"HNXINDEX", "HNX"},
           "UPCOM": {"UPCOMINDEX", "UPCOM"}}


def records(response):
    if isinstance(response, list):
        return response
    if not isinstance(response, dict) or str(response.get("code", 200)) not in ("0", "200"):
        raise ValueError("SSI error or unexpected response")
    if not isinstance(response.get("data"), list):
        raise ValueError("SSI response has no data list")
    return response["data"]


def main():
    processed = ROOT / "data/processed"
    dates = pd.to_datetime(pd.read_csv(processed / "market_indicators_daily.csv").tradingDate)
    start, end = dates.min(), dates.max()
    raw = ROOT / "data/raw/regime_indices" / f"{start:%Y-%m-%d}_{end:%Y-%m-%d}"
    raw.mkdir(parents=True, exist_ok=True)
    client = SSIClient()

    def request(endpoint, params, name):
        path = raw / name
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))["response"]
        response = client.get(endpoint, params)
        records(response)
        path.write_text(json.dumps({"fetched_at_utc": datetime.now(timezone.utc).isoformat(),
                                    "endpoint": endpoint, "params": params, "response": response},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
        time.sleep(0.5)
        return response

    index_list = pd.DataFrame(records(request("/api/v3/data/indexList", {}, "index_list.json")))
    results = []
    for board, aliases in ALIASES.items():
        names = index_list["index"].astype(str).str.upper().str.replace("-", "", regex=False)
        selected = index_list[index_list.board.str.upper().eq(board) & names.isin(aliases)]
        if len(selected) != 1:
            raise ValueError(f"Cannot unambiguously select representative index for {board}")
        symbol = selected.iloc[0]["index"]
        all_rows = []
        for page in range(1, 101):
            response = request("/api/v3/data/securitiesSummary",
                               {"index": symbol, "from": start.strftime("%Y/%m/%d"),
                                "to": end.strftime("%Y/%m/%d"), "pageIndex": page, "pageSize": 100},
                               f"{board}_page{page}.json")
            batch = records(response)
            all_rows.extend(batch)
            pages = response.get("pagesCount") if isinstance(response, dict) else None
            if (pages is not None and page >= int(pages)) or (pages is None and len(batch) < 100):
                break
            if not batch or page == 100:
                raise ValueError(f"Incomplete pagination for {board}")
        data = pd.DataFrame(all_rows)
        data["tradingDate"] = pd.to_datetime(data.tradingDate.astype(str).str[:10].str.replace("/", "-"))
        # A cached calendar query may intentionally cover a broader lookback.
        data = data[data.tradingDate.between(start, end)].copy()
        if "symbol" in data and not data.symbol.astype(str).str.upper().eq(str(symbol).upper()).all():
            raise ValueError(f"SSI returned wrong index for {board}")
        data["index_return_pct"] = pd.to_numeric(data.priceChangePercentage, errors="coerce")
        data.loc[~np.isfinite(data.index_return_pct), "index_return_pct"] = np.nan
        data["index_points"] = pd.to_numeric(data.close, errors="coerce")
        if (~np.isfinite(data.index_points) | data.index_points.le(0)).any():
            raise ValueError(f"Invalid index point values for {board}")
        data["board"], data["index_symbol"] = board, symbol
        if not data.tradingDate.between(start, end).all() or data.duplicated("tradingDate").any():
            raise ValueError(f"Invalid index dates for {board}")
        results.append(data[["board", "tradingDate", "index_symbol", "index_return_pct", "index_points"]])
    result = pd.concat(results, ignore_index=True).sort_values(["board", "tradingDate"])
    result.to_csv(processed / "market_index_returns.csv", index=False, encoding="utf-8-sig")
    print(result.groupby(["board", "index_symbol"]).index_return_pct.agg(["count", "min", "max"]).to_string())


if __name__ == "__main__":
    main()
