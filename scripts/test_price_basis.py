
from pathlib import Path
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ssi_api import SSIClient

PROCESSED = ROOT / "data" / "processed"

SYMBOLS = ["SJD", "TCB", "CTP", "SSI"]


def main():
    client = SSIClient()
    client.authenticate()

    historical = pd.read_csv(
        PROCESSED / "market_enriched.csv"
    )

    historical["tradingDate"] = pd.to_datetime(
        historical["tradingDate"]
    )

    results = []

    for symbol in SYMBOLS:
        print(f"\n=== KIEM TRA {symbol} ===")

        response = client.get(
            "/api/v3/data/securitiesSummary",
            {
                "symbol": symbol,
                "from": "2026/10/01",
                "to": "2026/11/13",
                "pageIndex": 1,
                "pageSize": 100
            }
        )

        summary = pd.DataFrame(
            response.get("data", [])
        )

        if summary.empty:
            print("Khong co Securities Summary")
            continue

        required = [
            "symbol", "tradingDate", "close",
            "priceChangePercentage",
            "totalMatchValue"
        ]

        missing = set(required) - set(summary.columns)

        if missing:
            print("Thieu cot:", sorted(missing))
            continue

        summary["tradingDate"] = pd.to_datetime(
            summary["tradingDate"],
            errors="coerce"
        )

        summary = summary.rename(
            columns={
                "close": "summary_close",
                "priceChangePercentage": "summary_return_pct",
                "totalMatchValue": "summary_value"
            }
        )

        subset = historical[
            historical["symbol"] == symbol
        ].copy()

        comparison = subset.merge(
            summary[
                [
                    "symbol", "tradingDate",
                    "summary_close",
                    "summary_return_pct",
                    "summary_value"
                ]
            ],
            on=["symbol", "tradingDate"],
            how="left",
            validate="one_to_one"
        )

        for col in [
            "summary_close",
            "summary_return_pct",
            "summary_value"
        ]:
            comparison[col] = pd.to_numeric(
                comparison[col],
                errors="coerce"
            )

        comparison["close_difference"] = (
            comparison["summary_close"]
            - comparison["close"]
        )

        columns = [
            "board", "symbol", "tradingDate",
            "close", "summary_close",
            "close_difference",
            "refPrice", "floor", "ceiling",
            "summary_return_pct"
        ]

        print(
            comparison[columns]
            .head(10)
            .to_string(index=False)
        )

        results.append(comparison)

    if results:
        final = pd.concat(
            results, ignore_index=True
        )

        output = (
            PROCESSED / "price_basis_comparison.csv"
        )

        final.to_csv(
            output,
            index=False,
            encoding="utf-8-sig"
        )

        print("\nDa luu:", output)


if __name__ == "__main__":
    main()
