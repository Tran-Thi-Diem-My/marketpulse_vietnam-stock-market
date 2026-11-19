"""Synthetic fixtures only: no fixture classification is published as real data."""
import hashlib
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal

from src.industry_icb11 import (build_mapping, group_industry_statistics, make_heatmap,
                                reconcile_statistics, validate_source_review)
from src.money_flow import ICB_LEVEL1_CURRENT
from scripts.build_industry_icb11 import acceptance_status, snapshot_paths


class ICB11Tests(unittest.TestCase):
    def setUp(self):
        self.universe = pd.DataFrame({"symbol": ["TEST_A", "TEST_B", "TEST_C"],
                                      "icbCode": ["9537", "8633", "8355"]})
        self.panel = pd.DataFrame({"board": ["HOSE", "HOSE", "HNX"], "symbol": self.universe.symbol,
            "tradingDate": ["2026-11-17"] * 3, "return_pct": [2., -1., np.nan], "totalMatchValue": [100., 200., 300.]})
        self.summary = self.panel[["board", "symbol", "tradingDate", "totalMatchValue"]].assign(totalMatch=[10., 20., 30.])
        self.candidates = pd.DataFrame({"symbol": ["TEST_A", "TEST_B"], "industry_code": ["10", "35"],
            "industry_name": ["Technology", "Real Estate"], "source": ["SYNTHETIC_TEST_ONLY"] * 2,
            "classification_version": ["TEST_VERSION"] * 2, "verification_status": ["VERIFIED"] * 2})
        self.content = self.candidates.to_csv(index=False).encode()
        self.review = {"source_id": "SYNTHETIC_TEST_ONLY", "source_url": "https://example.invalid/test-fixture",
            "classification_version": "TEST_VERSION", "classification_as_of": "2026-11-18", "reviewed_by": "UNIT_TEST_FIXTURE",
            "reviewed_at": "2026-11-18", "permission_evidence": "SYNTHETIC_TEST_ONLY", "classification_evidence": "SYNTHETIC_TEST_ONLY",
            "taxonomy": "ICB11", "industry_codes": list(ICB_LEVEL1_CURRENT), "review_status": "VERIFIED",
            "usage_permission": "AUTHORIZED_LOCAL_ANALYSIS", "dataset_sha256": hashlib.sha256(self.content).hexdigest()}

    def mapping(self):
        return build_mapping(self.universe, self.candidates, self.review, self.content)

    def test_no_source_leaves_every_symbol_unverified_and_no_legacy_conversion(self):
        mapping = build_mapping(self.universe)
        self.assertTrue(mapping.verification_status.eq("UNVERIFIED").all())
        self.assertTrue(mapping.industry_code.eq("").all())
        self.assertEqual(set(mapping.symbol), set(self.universe.symbol))

    def test_candidate_claims_cannot_self_verify_without_source_review(self):
        mapping = build_mapping(self.universe, self.candidates)
        self.assertTrue(mapping.verification_status.eq("UNVERIFIED").all())
        self.assertTrue(mapping.industry_code.eq("").all())
        self.assertEqual(mapping.candidate_industry_code.iloc[0], "10")

    def test_reviewed_provider_rows_and_missing_symbols(self):
        mapping = self.mapping()
        self.assertEqual(mapping.verification_status.tolist(), ["VERIFIED", "VERIFIED", "UNVERIFIED"])
        self.assertEqual(mapping.industry_code.tolist(), ["10", "35", ""])
        self.assertTrue(mapping.iloc[:2].dataset_sha256.eq(self.review["dataset_sha256"]).all())

    def test_rights_missing_or_taxonomy_old_cannot_verify(self):
        for field, value in (("usage_permission", "UNKNOWN"), ("taxonomy", "ICB10"),
                             ("reviewed_by", ""), ("classification_evidence", "")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_source_review({**self.review, field: value}, self.content)

    def test_taxonomy_count_alone_not_sufficient(self):
        with self.assertRaises(ValueError):
            validate_source_review({**self.review, "industry_codes": [str(i) for i in range(11)]}, self.content)

    def test_dataset_hash_binds_review_to_exact_export(self):
        with self.assertRaises(ValueError):
            validate_source_review(self.review, self.content + b"\n")

    def test_dataframe_cannot_substitute_classifications_after_hash_review(self):
        candidate = self.candidates.copy()
        candidate.loc[0, ["industry_code", "industry_name"]] = ["30", "Financials"]
        with self.assertRaises(ValueError):
            build_mapping(self.universe, candidate, self.review, self.content)

    def test_old_codes_not_renamed_or_split(self):
        self.candidates.loc[0, "industry_code"] = "9537"
        with self.assertRaises(ValueError):
            build_mapping(self.universe, self.candidates)

    def test_name_code_and_provenance_conflicts_rejected(self):
        for field, value in (("industry_name", "Financials"), ("source", "OTHER_SOURCE"),
                             ("classification_version", "DIFFERENT")):
            candidate = self.candidates.copy()
            candidate.loc[0, field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                build_mapping(self.universe, candidate, self.review, self.content)

    def test_duplicate_or_unknown_symbols_rejected(self):
        with self.assertRaises(ValueError):
            build_mapping(self.universe, pd.concat([self.candidates, self.candidates.iloc[:1]]))
        candidate = self.candidates.copy()
        candidate.loc[0, "symbol"] = "UNKNOWN_STOCK"
        with self.assertRaises(ValueError):
            build_mapping(self.universe, candidate)

    def test_all_eleven_industries_and_unverified_bucket_preserve_values(self):
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        self.assertEqual(len(stats), 3 * 12)  # ALL, HOSE, HNX; eleven industries plus unverified
        self.assertEqual(set(stats.industry_code), set(ICB_LEVEL1_CURRENT) | {"UNVERIFIED"})
        self.assertEqual(reconcile_statistics(self.panel, self.summary, stats)["status"], "PASS")
        all_rows = stats[stats.board.eq("ALL")]
        self.assertEqual(all_rows.observed_matched_value.sum(), 600.)
        self.assertEqual(all_rows[all_rows.industry_code.eq("UNVERIFIED")].matched_value.iloc[0], 300.)
        self.assertAlmostEqual(all_rows.turnover_share_pct.sum(), 100.)
        self.assertAlmostEqual(all_rows.scope_classification_coverage_pct.iloc[0], 200 / 3)
        self.assertEqual(all_rows.scope_verified_observed_value_share_pct.iloc[0], 50.)

    def test_breadth_uses_official_returns_and_preserves_unknown_returns(self):
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        all_rows = stats[stats.board.eq("ALL")].set_index("industry_code")
        self.assertEqual(all_rows.loc["10", "net_breadth_pct"], 100.)
        self.assertEqual(all_rows.loc["35", "net_breadth_pct"], -100.)
        self.assertEqual(all_rows.loc["35", "ew_return_pct"], -1.)
        self.assertTrue(pd.isna(all_rows.loc["UNVERIFIED", "net_breadth_pct"]))
        self.assertEqual(all_rows.loc["UNVERIFIED", "n_unknown_returns"], 1)

    def test_empty_industries_have_missing_measurements(self):
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        empty = stats[stats.industry_code.eq("65")]
        self.assertTrue(empty.n_stocks.eq(0).all())
        self.assertTrue(empty[["net_breadth_pct", "ew_return_pct", "matched_value", "matched_volume"]].isna().all().all())

    def test_missing_value_does_not_get_zero_filled_or_complete_share(self):
        self.panel.loc[0, "totalMatchValue"] = np.nan
        self.summary.loc[0, "totalMatchValue"] = np.nan
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        self.assertTrue(stats[stats.board.eq("ALL")].turnover_share_pct.isna().all())
        self.assertTrue(reconcile_statistics(self.panel, self.summary, stats))

    def test_invalid_volume_excluded_without_dropping_stock(self):
        self.summary.loc[0, "totalMatch"] = -1.
        self.summary.loc[1, "totalMatch"] = 2.5
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        all_rows = stats[stats.board.eq("ALL")]
        self.assertEqual(all_rows.observed_matched_volume.sum(), 30.)
        self.assertEqual(all_rows.n_stocks.sum(), 3)
        self.assertTrue(reconcile_statistics(self.panel, self.summary, stats))

    def test_grouping_does_not_mutate_inputs_or_global_returns(self):
        panel, summary, mapping = self.panel.copy(deep=True), self.summary.copy(deep=True), self.mapping()
        mapping_copy = mapping.copy(deep=True)
        group_industry_statistics(self.panel, self.summary, mapping)
        assert_frame_equal(panel, self.panel)
        assert_frame_equal(summary, self.summary)
        assert_frame_equal(mapping, mapping_copy)

    def test_summary_key_value_conflicts_and_duplicates_fail(self):
        for summary in (self.summary.iloc[:2], pd.concat([self.summary, self.summary.iloc[:1]]),
                        self.summary.assign(totalMatchValue=[101., 200., 300.])):
            with self.subTest(rows=len(summary)), self.assertRaises(ValueError):
                group_industry_statistics(self.panel, summary, self.mapping())

    def test_unverified_code_cannot_leak_into_sector_statistics(self):
        mapping = build_mapping(self.universe)
        mapping.loc[0, "industry_code"] = "10"
        with self.assertRaises(ValueError):
            group_industry_statistics(self.panel, self.summary, mapping)

    def test_unverified_values_remain_out_of_colored_heatmap(self):
        stats = group_industry_statistics(self.panel, self.summary, build_mapping(self.universe))
        figure = make_heatmap(stats)
        self.assertEqual(len(figure.data[0].y), 11)
        self.assertTrue(np.isnan(np.asarray(figure.data[0].z, dtype=float)).all())
        self.assertIn("No verified", figure.layout.annotations[0].text)

    def test_snapshot_is_explicitly_not_historical_point_in_time(self):
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        self.assertTrue(stats.classification_mode.eq("SNAPSHOT_APPLIED_TO_HISTORY_NOT_POINT_IN_TIME").all())

    def test_tampered_aggregates_fail_reconciliation(self):
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        index = stats[stats.board.eq("ALL") & stats.industry_code.eq("10")].index[0]
        stats.loc[index, "observed_matched_value"] += 1
        with self.assertRaises(ValueError):
            reconcile_statistics(self.panel, self.summary, stats)

    def test_breadth_count_swap_that_keeps_identity_still_fails(self):
        stats = group_industry_statistics(self.panel, self.summary, self.mapping())
        index = stats[stats.board.eq("ALL") & stats.industry_code.eq("10")].index[0]
        stats.loc[index, ["n_up", "n_down"]] = [0, 1]
        with self.assertRaises(ValueError):
            reconcile_statistics(self.panel, self.summary, stats)

    def test_completion_requires_source_complete_coverage_and_all_checks(self):
        mapping = self.mapping()
        self.assertEqual(acceptance_status(mapping, False, True, True, True), "INCOMPLETE_AWAITING_VERIFIED_SOURCE")
        self.assertEqual(acceptance_status(mapping, True, True, True, True), "INCOMPLETE_UNVERIFIED_STOCKS")
        self.assertEqual(acceptance_status(mapping, True, False, True, True), "FAILED_VALIDATION")
        self.assertEqual(acceptance_status(mapping.assign(verification_status="VERIFIED"), True, True, True, True), "COMPLETE")

    def test_snapshot_path_cannot_traverse_or_overwrite_existing_data(self):
        root = Path(__file__).resolve().parents[1]
        for name in ("../money_flow", "..", "a/b", "a\\b", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                snapshot_paths(root, name)
        with patch.object(Path, "exists", return_value=True), self.assertRaises(FileExistsError):
            snapshot_paths(root, "EXISTING_SNAPSHOT")


if __name__ == "__main__":
    unittest.main()
