import json
import unittest
import numpy as np
from src.market_regime_classifier import RegimeConfig,classify_one,primary_rule_evidence
from src.regime_explainability import explain_regime
from tests.test_market_regime import feature


def published(**updates):
    row=feature(board='ALL',tradingDate='2026-11-17',index_symbol='VNINDEX',**updates)
    row.update(classify_one(row))
    return row


class ExplainabilityTests(unittest.TestCase):
    def quiet(self,**updates):
        values=dict(index_return_pct=-.59,net_breadth_pct=-16.0946745562,median_return_pct=0,ew_return_pct=-.2018461538,
            avg_absolute_return_pct=2.0984852071,aar_q25=2.1837327596,return_dispersion_pct=3.7105739392,dispersion_q25=3.9246818537,
            dispersion_q75=4.5217203096,liquidity_ratio_20=.7896116162,breadth_q25=-14.1284119107)
        values.update(updates)
        return published(**values)

    def test_quiet_three_main_conditions_direction_down_and_two_contradictions(self):
        e=explain_regime(self.quiet())
        self.assertEqual(e['publishedRegime'],'QUIET')
        self.assertEqual(e['quietDimensions'],dict(e['quietDimensions'],direction='DOWN',volatility='LOW',liquidity='LOW'))
        self.assertEqual(len(e['signals']['contradicting']),2)
        self.assertEqual(e['rules'][-1]['state'],'TRUE')
        self.assertEqual(e['validation']['ruleConsistency'],'PASS')
        self.assertEqual(e['validation']['independentEconomicValidation'],'NOT_AVAILABLE')

    def test_narrow_branch_is_data_specific_breadth_median_or_both(self):
        for breadth,median,expected in [(2,1,'breadth không vượt'),(12,0,'Median Return không dương'),(-10,-.2,'cả breadth yếu')]:
            e=explain_regime(published(index_return_pct=1,net_breadth_pct=breadth,median_return_pct=median))
            self.assertEqual(e['publishedRegime'],'NARROW_RALLY')
            self.assertIn(expected,e['summary'])
            self.assertIn('chưa chứng minh',e['benchmark']['caveat'])
            self.assertEqual(e['benchmark']['gapPercentagePoints'],1-e['benchmark']['ewReturnPct'])

    def test_config_values_drive_trace_not_fixed_example_thresholds(self):
        cfg=RegimeConfig(neutral_breadth_pct=2,low_liquidity_ratio=.7)
        row=self.quiet(net_breadth_pct=3,median_return_pct=1,index_return_pct=1)
        evidence=primary_rule_evidence(row,cfg)
        self.assertEqual(evidence['NARROW_RALLY']['children'][1]['children'][0]['right'],2)
        self.assertFalse(evidence['NARROW_RALLY']['value'])
        self.assertEqual(evidence['QUIET']['children'][2]['right'],.7)

    def test_nondefault_quantile_labels_and_gap_are_explanatory_not_new_rule(self):
        cfg=RegimeConfig(low_quantile=.2,high_quantile=.8)
        e=explain_regime(self.quiet(),cfg)
        self.assertEqual(e['rules'][-1]['children'][0]['thresholdLabel'],'Q20 AAR')
        self.assertIn('Q20',e['summary'])
        for ew in [-2,2]:
            narrow=explain_regime(published(index_return_pct=1,net_breadth_pct=-2,ew_return_pct=ew))
            self.assertEqual(narrow['publishedRegime'],'NARROW_RALLY')
            self.assertEqual(narrow['benchmark']['gapPercentagePoints'],1-ew)

    def test_false_confirmation_is_not_automatically_contradiction(self):
        e=explain_regime(self.quiet(net_breadth_pct=0,ew_return_pct=0,net_breadth_ma5=10))
        self.assertTrue(e['signals']['notSupporting'])
        self.assertEqual(e['signals']['contradicting'],[])

    def test_missing_prior_rule_blocks_later_quiet_and_is_not_evaluable(self):
        e=explain_regime(self.quiet(index_return_pct=np.nan))
        self.assertEqual(e['publishedRegime'],'UNCLASSIFIED')
        self.assertEqual(e['classificationReason'],'EARLIER_RULE_NOT_EVALUABLE')
        self.assertEqual(e['rules'][0]['state'],'NOT_EVALUABLE')
        self.assertEqual(e['rules'][-1]['state'],'TRUE')

    def test_mismatch_is_exposed_not_certified(self):
        row=self.quiet();row['regime']='BROAD_RALLY'
        e=explain_regime(row)
        self.assertEqual(e['validation']['ruleConsistency'],'FAIL')
        self.assertIn('Không xác minh',e['summary'])

    def test_optional_missing_values_stay_null_strict_json(self):
        e=explain_regime(published(index_return_pct=1,ad_ratio=np.nan))
        self.assertTrue(e['signals']['unavailable'])
        self.assertIsNone(e['signals']['unavailable'][0]['left'])
        json.dumps(e,allow_nan=False)

    def test_data_quality_gates_match_actual_classifier(self):
        e=explain_regime(self.quiet(coverage_pct=90))
        self.assertFalse(e['quality']['pass'])
        self.assertEqual(e['classificationReason'],'DATA_QUALITY')
        self.assertIsNone(e['selectedRule'])

    def test_choppy_conflict_trace_has_inputs_and_configured_neutral_bounds(self):
        row=published(index_return_pct=-1,net_breadth_pct=-10,median_return_pct=.3,ew_return_pct=-.3,return_dispersion_pct=5)
        e=explain_regime(row)
        self.assertEqual(e['publishedRegime'],'CHOPPY')
        conflict=e['rules'][3]['children'][1]['children'][1]
        self.assertEqual(conflict['state'],'TRUE')
        self.assertEqual(conflict['neutralBounds']['median_return_pct'],.1)


if __name__=='__main__':unittest.main()
