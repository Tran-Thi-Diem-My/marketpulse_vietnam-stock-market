"""Execute Priorities 1-6 (Very High -> High -> Low) and generate thesis-ready verification artifacts."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.eod_sync.remediation_pipeline import run_all_priorities


def main() -> int:
    summary = run_all_priorities(ROOT)
    print(
        json.dumps(
            {
                'P1_BNW_quarantine': summary['priority_1_bnw_quarantine']['status'],
                'P1_250_metric_changes': summary['priority_1_bnw_quarantine']['impact_250_historical_sessions_through_2026_11_17']['metric_differences'],
                'P1_regime_changes': summary['priority_1_bnw_quarantine']['impact_257_all_sessions_through_2026_11_27']['regime_label_changes'],
                'P2_unresolved_instruments_after': summary['priority_2_unknown_instrument_types']['total_unresolved_after'],
                'P3_target_unresolved_after': summary['priority_3_no_trade_verification']['target_status_counts_after'].get('EMPTY_UNRESOLVED', 0),
                'P4_target_280_gates_verified': summary['priority_4_quality_gate_retest']['target_7_sessions_all_280_gates_verified'],
                'P5_laptop_off': summary['priority_5_laptop_off_verification']['status'],
                'P6_eligible_universe': summary['priority_6_eligible_universe']['target_window_mean_coverage_by_board'],
            },
            ensure_ascii=False,
            indent=2,
        ),
        flush=True,
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
