
from pathlib import Path
import sys
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.ssi_api import SSIClient

MASTER_FILE = ROOT / "data" / "raw" / "masterdata.csv"

SYMBOLS = ["SJD", "TCB", "CTP", "SSI"]


def main():
    client = SSIClient()
    client.authenticate()

    master = pd.read_csv(MASTER_FILE)
    master["tradingDate"] = pd.to_datetime(
        master["tradingDate"]
    )

    results = []

    for symbol in SYMBOLS:
        print(f"\n=== {symbol} ===")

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

        data = pd.DataFrame(response.get("data", []))

        if data.empty:
            print("Khong co du lieu")
            continue

        required = [
            "symbol", "tradingDate",
            "priceChange", "priceChangePercentage"
        ]

        if not set(required).issubset(data.columns):
            print("Thieu cot can thiet")
            continue

        data["tradingDate"] = pd.to_datetime(
            data["tradingDate"]
        )

        for col in [
            "priceChange", "priceChangePercentage"
        ]:
            data[col] = pd.to_numeric(
                data[col], errors="coerce"
            )

        reference = master[
            master["symbol"] == symbol
        ][["board", "symbol", "tradingDate", "refPrice"]]

        merged = data.merge(
            reference,
            on=["symbol", "tradingDate"],
            how="left",
            validate="one_to_one"
        )

        merged["expected_pct"] = (
            merged["priceChange"]
            / merged["refPrice"].replace(0, float("nan"))
            * 100
        )

        merged["difference_pct"] = (
            merged["expected_pct"]
            - merged["priceChangePercentage"]
        ).abs()

        merged["verified"] = (
            merged["difference_pct"] <= 0.05
        )

        print(
            merged[
                [
                    "tradingDate", "priceChange",
                    "refPrice", "priceChangePercentage",
                    "expected_pct", "verified"
                ]
            ].head(5).to_string(index=False)
        )

        results.append(merged)

    if results:
        final = pd.concat(results, ignore_index=True)

        output = (
            ROOT / "data" / "processed"
            / "summary_return_verification.csv"
        )

        final.to_csv(
            output,
            index=False,
            encoding="utf-8-sig"
        )

        valid = final["verified"].fillna(False)

        print("\n=== VERIFICATION RESULT ===")
        print("Tong ban ghi:", len(final))
        print("Khop cong thuc:", int(valid.sum()))
        print("Khong khop hoac thieu:", int((~valid).sum()))
        print("Da luu:", output)


if __name__ == "__main__":
    main()
