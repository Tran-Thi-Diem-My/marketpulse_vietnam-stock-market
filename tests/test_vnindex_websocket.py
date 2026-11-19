"""Protocol fixtures are confined to temporary test directories, never production data."""
import csv
from contextlib import redirect_stdout
import io
from datetime import date, datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from src.intraday.protocol import VN, TOPIC, InvalidMessage, normalize_index, now_vn
from src.intraday.storage import DailyStore, DurabilityError
from src.intraday.operations import CollectorLock, session_report, trading_date_allowed
from src.intraday.collector import Collector


def frame(**changes):
    payload = {"s": "VNINDEX", "t": "2026/11/17 09:15:00", "p": "1700.5", "v": "100000"}
    payload.update(changes)
    return {"channel": "DATA", "topic": TOPIC, "data": payload}


RECEIVED = datetime(2026, 11, 17, 9, 15, 1, tzinfo=VN)


class ProtocolTests(unittest.TestCase):
    def test_trade_price_not_volume(self):
        row = normalize_index(frame(), RECEIVED, "id")
        self.assertEqual(row["index_value"], 1700.5)
        self.assertTrue(row["received_at"].endswith("+07:00"))
        self.assertTrue(row["event_time"].endswith("+07:00"))
        self.assertNotEqual(row["event_time"], row["received_at"])
        self.assertIsNone(row["change"])

    def test_no_invented_event_time(self):
        self.assertIsNone(normalize_index(frame(t=None), RECEIVED, "id")["event_time"])

    def test_sdk_index_data_variant(self):
        msg = frame(c="-1.2", cr="-0.1", b="HOSE")
        del msg["data"]["p"]
        msg["data"]["v"] = "1700.5"
        self.assertEqual(normalize_index(msg, RECEIVED, "id")["index_value"], 1700.5)

    def test_required_and_optional_validation(self):
        for updates in ({"p": "NaN"}, {"p": "inf"}, {"p": 0}, {"p": -1}, {"p": True},
                        {"cr": "bad"}, {"t": "2026/11/17"}, {"s": "VN30"}):
            with self.subTest(updates=updates), self.assertRaises(InvalidMessage):
                normalize_index(frame(**updates), RECEIVED, "id")

    def test_control_and_wrong_topic_not_prices(self):
        self.assertIsNone(normalize_index({"method": "PING"}, RECEIVED, "id"))
        msg = frame()
        msg["topic"] = "trade.index.VN30"
        self.assertIsNone(normalize_index(msg, RECEIVED, "id"))


class StorageTests(unittest.TestCase):
    def test_restart_and_equal_price_events_preserved(self):
        with TemporaryDirectory() as path:
            for _ in range(2):
                store = DailyStore(path, "2026-11-17")
                store.append(json.dumps(frame()), RECEIVED)
                store.close()
            store = DailyStore(path, "2026-11-17")
            with store.csv_path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), 2)
            self.assertNotEqual(rows[0]["raw_id"], rows[1]["raw_id"])
            store.close()

    def test_raw_precedes_normalization_and_errors_do_not_stop_stream(self):
        with TemporaryDirectory() as path:
            store = DailyStore(path, "2026-11-17")
            self.assertIsNotNone(store.append("not json", RECEIVED)[2])
            self.assertIsNotNone(store.append(json.dumps(frame(p="bad")), RECEIVED)[2])
            self.assertIsNotNone(store.append(json.dumps(frame()), RECEIVED)[1])
            self.assertEqual(len(store.raw_path.read_text(encoding="utf-8").splitlines()), 3)
            self.assertEqual(len(store.error_path.read_text().splitlines()), 2)
            store.close()

    def test_crash_after_raw_commit_recovers_missing_csv(self):
        with TemporaryDirectory() as path:
            store = DailyStore(path, "2026-11-17")
            store.append(json.dumps(frame()), RECEIVED)
            csv_path = store.csv_path
            store.close()
            csv_path.write_text("", encoding="utf-8")
            store = DailyStore(path, "2026-11-17")
            with csv_path.open(encoding="utf-8", newline="") as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 1)
            store.close()

    def test_incomplete_tail_preserved_and_journal_resumes(self):
        with TemporaryDirectory() as path:
            store = DailyStore(path, "2026-11-17")
            store.append(json.dumps(frame()), RECEIVED)
            raw = store.raw_path
            store.close()
            with raw.open("ab") as handle:
                handle.write(b'{"cut":')
            store = DailyStore(path, "2026-11-17")
            store.append(json.dumps(frame()), RECEIVED)
            store.close()
            self.assertEqual(len(raw.read_text(encoding="utf-8").splitlines()), 2)
            self.assertEqual(len(list(raw.parent.glob("*.partial-*"))), 1)

    def test_complete_final_line_without_newline(self):
        with TemporaryDirectory() as path:
            store = DailyStore(path, "2026-11-17")
            store.append(json.dumps(frame()), RECEIVED)
            raw = store.raw_path
            store.close()
            raw.write_bytes(raw.read_bytes().rstrip(b"\n"))
            store = DailyStore(path, "2026-11-17")
            store.append(json.dumps(frame()), RECEIVED)
            store.close()
            self.assertEqual(len([json.loads(line) for line in raw.read_text().splitlines()]), 2)

    def test_disk_error_is_fatal(self):
        with TemporaryDirectory() as path:
            store = DailyStore(path, "2026-11-17")
            with patch.object(store, "_append", side_effect=OSError("disk full")), self.assertRaises(DurabilityError):
                store.append(json.dumps(frame()), RECEIVED)
            store.close()

    def test_single_process_lock_released(self):
        with TemporaryDirectory() as path:
            lock = Path(path) / "lock"
            with CollectorLock(lock):
                with self.assertRaises(RuntimeError):
                    with CollectorLock(lock):
                        pass
            with CollectorLock(lock):
                pass


class RuntimeTests(unittest.TestCase):
    def config(self, path):
        root = Path(__file__).resolve().parents[1]
        cfg = json.loads((root / "configs/vnindex_websocket.json").read_text())
        cfg.update(data_dir=str(Path(path) / "data"), logs_dir=str(Path(path) / "logs"),
                   calendar_file=str(root / "configs/hose_collection_calendar.json"),
                   reconnect_delays_seconds=[.001], heartbeat_interval_seconds=.01,
                   heartbeat_timeout_seconds=.5, report_interval_seconds=100)
        return cfg

    def test_reconnect_resubscribe_and_persist(self):
        with TemporaryDirectory() as path:
            cfg, stop = self.config(path), threading.Event()
            sockets = []
            class Socket:
                def __init__(self, second):
                    self.sent, self.second, self.count = [], second, 0
                def settimeout(self, _): pass
                def close(self): pass
                def send(self, text): self.sent.append(json.loads(text))
                def recv(self):
                    self.count += 1
                    if self.count == 1:
                        return json.dumps({"method": "SUBSCRIBE", "status": "ok"})
                    if not self.second:
                        return ""
                    stop.set()
                    return json.dumps(frame(t=now_vn().strftime("%Y/%m/%d %H:%M:%S")))
            def connect(*_, **__):
                sock = Socket(bool(sockets))
                sockets.append(sock)
                return sock
            collector = Collector(cfg, stop=stop, connect=connect)
            with patch.object(collector, "token", return_value="TEST_TOKEN_NOT_REAL"), redirect_stdout(io.StringIO()):
                self.assertEqual(collector.run_session(probe_seconds=1), 0)
            self.assertEqual(len(sockets), 2)
            self.assertTrue(all(any(m.get("method") == "SUBSCRIBE" for m in s.sent) for s in sockets))
            self.assertEqual(collector.run["valid_records"], 1)
            self.assertEqual(collector.run["reconnect_count"], 1)
            log = next(Path(cfg["logs_dir"]).glob("*.log")).read_text()
            self.assertNotIn("TEST_TOKEN_NOT_REAL", log)

    def test_calendar_is_bounded_and_excludes_holidays(self):
        root = Path(__file__).resolve().parents[1]
        calendar = json.loads((root / "configs/hose_collection_calendar.json").read_text())
        self.assertTrue(trading_date_allowed(date(2026, 11, 17), calendar))
        self.assertFalse(trading_date_allowed(date(2026, 11, 24), calendar))
        self.assertFalse(trading_date_allowed(date(2026, 11, 21), calendar))
        self.assertFalse(trading_date_allowed(date(2027, 1, 4), calendar))

    def test_control_only_session_does_not_prove_stored_index_stream(self):
        with TemporaryDirectory() as path:
            cfg = self.config(path)
            day = RECEIVED.date()
            store = DailyStore(cfg["data_dir"], str(day))
            store.append(json.dumps({"method": "SUBSCRIBE", "status": "ok"}), RECEIVED)
            store.close()
            report = session_report(cfg["data_dir"], day, cfg)
            self.assertEqual(report["valid_records"], 0)
            self.assertFalse(report["acceptance"]["AC-03"])
            self.assertFalse(report["minimum_functionality_proven"])

    def test_auth_rejection_reauthenticates_and_resubscribes(self):
        with TemporaryDirectory() as path:
            cfg, stop, opened = self.config(path), threading.Event(), []
            class Socket:
                def __init__(self, first): self.first = first
                def settimeout(self, _): pass
                def close(self): pass
                def send(self, _): pass
                def recv(self):
                    if self.first:
                        return json.dumps({"code": 401})
                    stop.set()
                    return json.dumps({"method": "SUBSCRIBE", "status": "ok"})
            def connect(*_, **__):
                sock = Socket(not opened)
                opened.append(sock)
                return sock
            collector = Collector(cfg, stop=stop, connect=connect)
            with patch.object(collector, "token", side_effect=["TEST_OLD", "TEST_NEW"]) as token, redirect_stdout(io.StringIO()):
                self.assertEqual(collector.run_session(probe_seconds=1), 0)
                self.assertEqual(token.call_count, 2)
            self.assertTrue(collector.run["ever_subscribed"])

    def test_idle_heartbeat_is_not_treated_as_missing_market_ticks(self):
        import time
        import websocket
        with TemporaryDirectory() as path:
            cfg, stop = self.config(path), threading.Event()
            class Socket:
                def __init__(self): self.sent, self.count = [], 0
                def settimeout(self, _): pass
                def close(self): pass
                def send(self, text): self.sent.append(json.loads(text))
                def recv(self):
                    self.count += 1
                    if self.count == 1:
                        return json.dumps({"method": "SUBSCRIBE", "status": "ok"})
                    time.sleep(.004)
                    if self.count >= 15:
                        stop.set()
                    return json.dumps({"method": "ping_pong", "status": "ok", "channel": "HEARTBEAT"})
            sock = Socket()
            collector = Collector(cfg, stop=stop, connect=lambda *a, **kw: sock)
            with patch.object(collector, "token", return_value="TEST_TOKEN"), redirect_stdout(io.StringIO()):
                self.assertEqual(collector.run_session(probe_seconds=1), 0)
            self.assertTrue(any(m["method"] == "PING_PONG" for m in sock.sent))
            self.assertEqual(collector.run["reconnect_count"], 0)
            self.assertEqual(collector.run["valid_records"], 0)

    def test_early_logon_does_not_block_daily_trigger(self):
        with TemporaryDirectory() as path:
            cfg = self.config(path)
            with patch("src.intraday.collector.now_vn", return_value=datetime(2026, 11, 17, 5, 0, tzinfo=VN)):
                collector = Collector(cfg)
                with patch.object(collector, "token") as token, redirect_stdout(io.StringIO()):
                    self.assertEqual(collector.run_session(wait_before_start=False), 0)
                    token.assert_not_called()

    def test_sleep_gap_is_not_credited_as_connected_time(self):
        with TemporaryDirectory() as path:
            collector = Collector(self.config(path))
            collector.run["subscription_intervals"] = [{"start": "2026-11-17T09:00:00+07:00", "end": None}]
            collector.run["last_server_at"] = "2026-11-17T10:00:00+07:00"
            with patch("src.intraday.collector.now_vn", return_value=datetime(2026, 11, 17, 15, 6, tzinfo=VN)):
                collector.end_interval()
            self.assertLess(datetime.fromisoformat(collector.run["subscription_intervals"][0]["end"]),
                            datetime(2026, 11, 17, 10, 1, tzinfo=VN))
            self.assertEqual(collector.run["gaps"][-1]["reason"], "unresponsive_connection_or_computer_sleep")
            collector.close_logging()


if __name__ == "__main__":
    unittest.main()
