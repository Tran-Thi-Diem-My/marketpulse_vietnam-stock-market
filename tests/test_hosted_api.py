import importlib.util
from pathlib import Path
import unittest

SPEC = importlib.util.spec_from_file_location('hosted_api', Path(__file__).resolve().parents[1] / 'api/market.py')
api = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(api)


class HostedApiTests(unittest.TestCase):
    def test_invalid_input_rejected_before_reading_data(self):
        for query in ({'board': '../'}, {'date': '2026-02-30'}, {'date': '../2026-01-01'}):
            with self.subTest(query=query), self.assertRaises(ValueError):
                api.dispatch('overview', query, Path('/missing'))

    def test_unknown_endpoint(self):
        self.assertIsNone(api.dispatch('does-not-exist', {}, Path('/missing')))

    def test_calendar_out_of_bounds_is_not_up_to_date(self):
        from unittest.mock import patch
        def read(_root, name, default=None):
            return {'status': 'UP_TO_DATE'} if name.endswith('status.json') else default
        with patch.object(api, 'read_json', side_effect=read):
            result = api.sync_status(Path('/missing'))
        self.assertEqual(result['status'], 'STALE')
        self.assertTrue(result['stale'])
