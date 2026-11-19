
from pathlib import Path
import argparse
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.summary_collector import SummaryCollector
from src.eod_history import active_period


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--all",
        action="store_true",
        help="Thu thap toan bo thi truong"
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=3,
        help="So ma thu nghiem moi san"
    )

    default_start, default_end = active_period(ROOT)
    parser.add_argument("--start-date", default=default_start)
    parser.add_argument("--end-date", default=default_end)
    args = parser.parse_args()

    collector = SummaryCollector(
        start_date=args.start_date,
        end_date=args.end_date,
        delay=0.5,
        page_size=100
    )

    if args.all:
        universe = collector.run(
            limit_per_board=None
        )
    else:
        universe = collector.run(
            limit_per_board=args.limit
        )

    collector.export(universe)


if __name__ == "__main__":
    main()
