"""Build a new immutable ICB11 mapping/analytics snapshot, preserving legacy data."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eod_history import normalize_dates, write_json
from src.industry_icb11 import build_mapping, group_industry_statistics, make_heatmap, reconcile_statistics
from src.money_flow import ICB_LEVEL1_CURRENT


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def protected_inventory(root):
    paths = []
    for folder in (root / "data/processed", root / "data/raw"):
        if folder.exists():
            paths.extend(p for p in folder.rglob("*") if p.is_file()
                         and not p.is_relative_to(root / "data/processed/industry_icb11"))
    paths += [root / name for name in (
        "src/market_indicators.py", "src/market_regime_classifier.py", "src/market_breadth.py",
        "src/analytics/market_breadth.py", "src/analytics/market_regime.py", "src/money_flow.py",
        "scripts/build_money_flow.py", "configs/market_regime.json", "configs/eod_history.json")]
    paths = [path for path in sorted(set(paths)) if path.exists()]
    # Thousands of small cached REST responses: bounded independent reads keep
    # the preservation audit practical without changing source files.
    with ThreadPoolExecutor(max_workers=8) as pool:
        values = list(pool.map(digest, paths))
    return {str(path.relative_to(root)): value for path, value in zip(paths, values)}


def save_csv(frame, path):
    temp = path.with_suffix(".tmp")
    frame.to_csv(temp, index=False, encoding="utf-8-sig")
    temp.replace(path)


def snapshot_paths(root, snapshot_id):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", snapshot_id):
        raise ValueError("Invalid snapshot ID")
    reference = root / "data/reference/icb11" / snapshot_id
    output = root / "data/processed/industry_icb11" / snapshot_id
    if any(not path.resolve().is_relative_to(root.resolve()) for path in (reference, output)):
        raise ValueError("Snapshot destinations must remain in the repository")
    if reference.exists() or output.exists():
        raise FileExistsError("Snapshot already exists; choose a new ID. Existing history is never overwritten.")
    return reference, output


def acceptance_status(mapping, source_reviewed, tests_passed, reconciled, preserved):
    if not tests_passed or not reconciled or not preserved:
        return "FAILED_VALIDATION"
    if not source_reviewed:
        return "INCOMPLETE_AWAITING_VERIFIED_SOURCE"
    if not mapping.verification_status.eq("VERIFIED").all():
        return "INCOMPLETE_UNVERIFIED_STOCKS"
    return "COMPLETE"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-id", default=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    parser.add_argument("--classifications", type=Path, help="Provider export normalized to documented CSV schema")
    parser.add_argument("--source-review", type=Path, help="Reviewed provenance/authorization manifest bound to the export SHA-256")
    args = parser.parse_args()
    reference, output = snapshot_paths(ROOT, args.snapshot_id)
    if args.source_review and not args.classifications:
        parser.error("--source-review requires --classifications")
    baseline = protected_inventory(ROOT)
    universe = pd.read_csv(ROOT / "data/processed/stock_universe.csv", dtype=str)
    universe = universe[universe.board.isin(["HOSE", "HNX", "UPCOM"]) & universe.stockType.eq("Stock")]
    candidates, review, content = None, None, None
    if args.classifications:
        content = args.classifications.read_bytes()
        candidates = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False)
    if args.source_review:
        review = json.loads(args.source_review.read_text(encoding="utf-8"))
    mapping = build_mapping(universe, candidates, review, content)
    panel_path = ROOT / "data/processed/market_stock_daily.csv"
    summary_path = ROOT / "data/processed/securities_summary_full.csv"
    panel = normalize_dates(pd.read_csv(panel_path))
    summary = normalize_dates(pd.read_csv(summary_path))
    if baseline != protected_inventory(ROOT):
        raise RuntimeError("Protected inputs changed while reading; retry from a consistent snapshot")
    print(f"Protected baseline: {len(baseline)} files. Mapping verified: {int(mapping.verification_status.eq('VERIFIED').sum())}/{len(mapping)}", flush=True)
    result = subprocess.run([sys.executable, "-X", "utf8", "-m", "unittest", "tests.test_industry_icb11", "-q"], cwd=ROOT, check=False)
    if result.returncode:
        raise RuntimeError("ICB11 acceptance tests failed; no snapshot published")
    stats = group_industry_statistics(panel, summary, mapping)
    reconciliation = reconcile_statistics(panel, summary, stats)
    preserved = baseline == protected_inventory(ROOT)
    if not preserved:
        raise RuntimeError("Protected inputs changed during the build; no snapshot published")
    reference.mkdir(parents=True, exist_ok=False)
    output.mkdir(parents=True, exist_ok=False)
    save_csv(mapping, reference / "stock_industry_icb11.csv")
    taxonomy = pd.DataFrame([{"industry_code": code, "industry_name": names[0], "industry_name_vi": names[1]}
                             for code, names in ICB_LEVEL1_CURRENT.items()])
    save_csv(taxonomy, reference / "icb11_taxonomy.csv")
    if content is not None:
        (reference / "provider_classifications.csv").write_bytes(content)
    if review is not None:
        write_json(reference / "source_review.json", review)
    save_csv(stats, output / "industry_icb11_daily.csv")
    scope_columns = ["board", "tradingDate"] + [c for c in stats if c.startswith("scope_")]
    coverage = stats[scope_columns].drop_duplicates().sort_values(["board", "tradingDate"])
    save_csv(coverage, output / "classification_coverage_daily.csv")
    save_csv(stats[stats.industry_code.ne("UNVERIFIED")], output / "heatmap_cells.csv")
    make_heatmap(stats).write_html(output / "heatmap_net_breadth.html", include_plotlyjs=True, full_html=True)
    write_json(output / "preserved_inputs.json", baseline)
    current = protected_inventory(ROOT)
    if current != baseline:
        raise RuntimeError("Protected inputs changed while writing the snapshot; completion manifest withheld")
    report = {
        "status": acceptance_status(mapping, review is not None, True, True, True),
        "snapshot_id": args.snapshot_id, "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "taxonomy": "ICB11", "taxonomy_industry_count": 11,
        "universe_symbols": len(mapping), "verified_symbols": int(mapping.verification_status.eq("VERIFIED").sum()),
        "unverified_symbols": int(mapping.verification_status.eq("UNVERIFIED").sum()),
        "classification_coverage_pct": float(mapping.verification_status.eq("VERIFIED").mean() * 100),
        "trading_sessions": int(panel.tradingDate.nunique()), "stock_observations": len(panel),
        "start_date": str(panel.tradingDate.min().date()), "end_date": str(panel.tradingDate.max().date()),
        "source_verified": review is not None,
        "classification_mode": "SNAPSHOT_APPLIED_TO_HISTORY_NOT_POINT_IN_TIME",
        "value_basis": "SSI securitiesSummary totalMatchValue; matched trades only, not negotiated trades or net inflow",
        "volume_basis": "SSI securitiesSummary totalMatch; no OHLCV value/close conversion",
        "money_units": "SSI source units, no rescaling",
        "returns": "Existing official panel.return_pct, unchanged; unknown returns remain unknown",
        "empty_groups": "All eleven industries present. Zero counts; missing measurements, never fabricated zero returns/turnover.",
        "reconciliation": reconciliation, "protected_file_count": len(baseline), "preservation": "PASS",
        "tests": {"command": "python -m unittest tests.test_industry_icb11 -q", "status": "PASS"},
        "source_research": json.loads((ROOT / "configs/icb11_sources.json").read_text(encoding="utf-8")),
        "mapping_path": str((reference / "stock_industry_icb11.csv").relative_to(ROOT)),
        "implementation_hashes": {name: digest(ROOT / name) for name in (
            "src/industry_icb11.py", "scripts/build_industry_icb11.py", "tests/test_industry_icb11.py", "configs/icb11_sources.json")},
        "files": {str(path.relative_to(ROOT)): digest(path) for folder in (reference, output)
                  for path in folder.iterdir() if path.is_file()},
    }
    write_json(output / "manifest.json", report)
    print(json.dumps({k: report[k] for k in ("status", "mapping_path", "universe_symbols", "verified_symbols",
        "unverified_symbols", "classification_coverage_pct", "trading_sessions", "reconciliation", "preservation")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
