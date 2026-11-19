
from pathlib import Path
import sys

# Xác định thư mục gốc của dự án
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data_collector import MarketDataCollector


def main():

    print("=== MARKET PULSE DATA COLLECTOR ===")

    collector = MarketDataCollector(delay=1.0)

    # Khoảng thời gian thu thập lịch sử
    from_date = "2026/10/01 00:00:00"
    to_date = "2026/11/13 23:59:59"

    # Thử nghiệm 5 cổ phiếu trên mỗi sàn
    success, failed = collector.collect(
        from_date=from_date,
        to_date=to_date,
        max_symbols_per_board=5
    )

    print("\n=== KET QUA ===")
    print("So ma co du lieu:", success)
    print("So ma khong lay duoc:", failed)


if __name__ == "__main__":
    main()
