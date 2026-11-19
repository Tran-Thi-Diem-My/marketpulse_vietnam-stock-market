"""Feasibility reporting only. No fabricated price events qualify as SSI evidence."""
import unittest
from scripts.probe_ssi_stock_breadth import positive, safe_frame, subscription_coverage, finalize_coverage


class StockBreadthProbeTests(unittest.TestCase):
    def test_exact_listed_subscriptions_only(self):
        topics = ['trade.FPT@tick', 'market.FPT', 'quote.FPT@tick']
        result = subscription_coverage(topics, [{'data': ';'.join(topics)}])
        self.assertEqual(result['confirmed_topic_count'], 3)
        self.assertEqual(result['confirmed_symbols_by_kind']['trade'], ['FPT'])

    def test_ack_or_broad_scope_is_not_per_symbol_confirmation(self):
        topics = ['trade.FPT@tick', 'trade.SSI@tick']
        for replies in ([], [{'data': 'trade.*;quote.*'}], [{'message': 'Subscribed to 2 topic(s)'}]):
            self.assertEqual(subscription_coverage(topics, replies)['confirmed_topic_count'], 0)

    def test_only_last_observed_subscription_list_is_counted(self):
        result = subscription_coverage(['trade.FPT@tick', 'trade.SSI@tick'],
            [{'data': 'trade.FPT@tick;trade.SSI@tick'}, {'data': 'trade.FPT@tick'}])
        self.assertEqual(result['confirmed_topic_count'], 1)
        self.assertEqual(result['unconfirmed_topics'], ['trade.SSI@tick'])

    def test_references_must_be_finite_positive(self):
        for value in (None, '', 0, '-1', 'NaN', 'Infinity', True):
            self.assertIsNone(positive(value))
        self.assertEqual(str(positive('48500')), '48500')

    def test_credentials_and_trading_scope_redacted_recursively(self):
        frame = {'trading': 'private', 'data': {'api_key': 'private', 'accessToken': 'private', 's': 'FPT'}, 'more': [{'apiSecret': 'private'}]}
        cleaned = safe_frame(frame)
        self.assertEqual(cleaned['trading'], '[REDACTED]')
        self.assertEqual(cleaned['data']['api_key'], '[REDACTED]')
        self.assertEqual(cleaned['more'][0]['apiSecret'], '[REDACTED]')
        self.assertEqual(cleaned['data']['s'], 'FPT')

    def test_reference_coverage_never_implies_snapshot_or_breadth(self):
        report = {'connection_established': True, 'requested_topics': ['trade.FPT@tick'],
            'requested_symbols': ['FPT'], 'list_responses': [{'data': 'trade.FPT@tick'}],
            'pilot_rest_references': {'FPT': {'refPrice': 48500}}, 'stream_symbols': {}}
        finalize_coverage(report)
        self.assertEqual(report['pilot_coverage']['same_day_rest_reference_count'], 1)
        self.assertEqual(report['pilot_coverage']['validated_price_status_count'], 0)
        self.assertEqual(report['pilot_coverage']['unknown_price_status_count'], 1)
        self.assertIsNone(report['pilot_coverage']['net_breadth_count'])
        self.assertEqual(report['acceptance']['full_universe_stream'], 'NOT_ATTEMPTED_BEFORE_PILOT_VALIDATION')
