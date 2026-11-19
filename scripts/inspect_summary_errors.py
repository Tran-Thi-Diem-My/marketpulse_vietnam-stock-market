
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]

ERROR_FOLDER = (
    ROOT / "data" / "raw"
    / "summary_checkpoints"
    / "2026-10-01_2026-11-13"
)

error_files = sorted(
    ERROR_FOLDER.rglob("*.error.txt")
)

print("=== SUMMARY ERROR DIAGNOSTICS ===")
print("So file loi:", len(error_files))

counter = Counter()
rows = []

for file in error_files:
    board = file.parent.name
    symbol = file.name.replace(".error.txt", "")

    message = file.read_text(
        encoding="utf-8"
    ).strip()

    if "thieu gia tri so" in message:
        category = "MISSING_NUMERIC"
    elif "SSI API" in message:
        category = "API_ERROR"
    elif "trung ngay" in message:
        category = "DUPLICATE"
    else:
        category = "OTHER"

    counter[category] += 1

    rows.append({
        "board": board,
        "symbol": symbol,
        "category": category,
        "message": message
    })

print("\n=== ERROR CATEGORIES ===")

for category, count in counter.items():
    print(f"{category}: {count}")

print("\n=== ERROR DETAILS ===")

for row in rows:
    print(
        f"{row['board']} - {row['symbol']}: "
        f"{row['message']}"
    )
