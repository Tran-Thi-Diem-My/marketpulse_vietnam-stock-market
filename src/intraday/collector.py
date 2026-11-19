"""One SSI VNINDEX stream with durable writes, bounded retry and safe shutdown."""
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import random
import signal
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

import requests
import websocket

from .operations import CollectorLock, boundary, session_report, trading_date_allowed
from .protocol import TOPIC, now_vn
from .storage import DailyStore, DurabilityError, atomic_json


class AuthFailure(RuntimeError):
    pass


class SubscriptionFailure(RuntimeError):
    pass


def load_config(root, config_path):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    config["websocket_url"] = os.getenv("SSI_WEBSOCKET_URL") or config["websocket_url"]
    url = urlsplit(config["websocket_url"])
    if url.scheme != "wss" or url.query or url.username or url.password:
        raise ValueError("WebSocket URL must use wss and contain no credentials/query")
    if config["topic"] != TOPIC or config["timezone"] != "Asia/Ho_Chi_Minh":
        raise ValueError("Collector supports only VNINDEX and Asia/Ho_Chi_Minh")
    for key in ("data_dir", "logs_dir", "calendar_file"):
        config[key] = str(Path(root) / config[key])
    if not 0 < config["heartbeat_interval_seconds"] < config["heartbeat_timeout_seconds"]:
        raise ValueError("Invalid heartbeat timing")
    if not config["reconnect_delays_seconds"] or any(d <= 0 for d in config["reconnect_delays_seconds"]):
        raise ValueError("Invalid reconnect delays")
    return config


class Collector:
    def __init__(self, config, stop=None, connect=websocket.create_connection):
        self.config, self.stop = config, stop or threading.Event()
        self.connect = connect
        self.ws = None
        self.day = now_vn().date()
        self.root = Path(config["data_dir"])
        self.run_id = uuid4().hex
        self.report_path = self.root / "reports/runs" / f"{self.day}_{self.run_id}.json"
        self.run = {"run_id": self.run_id, "session_date": str(self.day), "started_at": now_vn().isoformat(),
                    "checkpoint_at": now_vn().isoformat(), "ended_at": None, "timezone": "Asia/Ho_Chi_Minh",
                    "state": "INITIALIZING", "ever_connected": False, "ever_subscribed": False,
                    "raw_messages": 0, "valid_records": 0, "invalid_messages": 0,
                    "reconnect_count": 0, "subscription_intervals": [], "gaps": []}
        self.logger = logging.getLogger("marketpulse.websocket." + self.run_id)
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        folder = Path(config["logs_dir"])
        folder.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(folder / f"websocket_{self.day}.log", encoding="utf-8")
        # Every entry carries an explicit Vietnam timestamp supplied by state()/event().
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger.addHandler(handler)

    def event(self, kind, **data):
        self.logger.info(json.dumps({"at": now_vn().isoformat(), "run_id": self.run_id, "event": kind, **data}))

    def checkpoint(self):
        self.run["checkpoint_at"] = now_vn().isoformat()
        try:
            atomic_json(self.report_path, self.run)
        except OSError as exc:
            raise DurabilityError("Cannot save run checkpoint") from exc

    def should_stop(self):
        request = self.root / "stop_request.json"
        if request.exists():
            try:
                requested = json.loads(request.read_text(encoding="utf-8"))["requested_at"]
                if datetime.fromisoformat(requested) >= datetime.fromisoformat(self.run["started_at"]):
                    self.stop.set()
            except (OSError, ValueError, KeyError, TypeError):
                pass
        return self.stop.is_set()

    def close_logging(self):
        for handler in list(self.logger.handlers):
            handler.close()
            self.logger.removeHandler(handler)

    def state(self, name, **data):
        self.run["state"] = name
        self.event(name, **data)
        self.checkpoint()

    def token(self):
        key, secret = os.getenv("SSI_API_KEY"), os.getenv("SSI_API_SECRET")
        if not key or not secret:
            raise AuthFailure("Missing SSI_API_KEY/SSI_API_SECRET")
        base = os.getenv("SSI_BASE_URL", "https://api.ssi.com.vn").rstrip("/")
        if urlsplit(base).scheme != "https":
            raise AuthFailure("SSI_BASE_URL must use https")
        response = requests.post(base + "/api/v3/auth/token", json={"apiKey": key, "apiSecret": secret}, timeout=20)
        if response.status_code in (401, 403):
            raise AuthFailure("Authentication rejected")
        response.raise_for_status()
        token = response.json().get("accessToken")
        if not isinstance(token, str) or not token:
            raise AuthFailure("Missing access token")
        self.event("AUTHENTICATED")
        return token

    def end_interval(self):
        intervals = self.run["subscription_intervals"]
        if intervals and intervals[-1].get("end") is None:
            end = now_vn()
            if self.run.get("last_server_at"):
                from datetime import timedelta
                live_until = datetime.fromisoformat(self.run["last_server_at"]) + timedelta(seconds=self.config["heartbeat_timeout_seconds"])
                if end > live_until:
                    self.run["gaps"].append({"start": live_until.isoformat(), "end": end.isoformat(),
                                            "reason": "unresponsive_connection_or_computer_sleep"})
                    end = live_until
            intervals[-1]["end"] = end.isoformat()

    def subscribed(self):
        if self.run["state"] != "SUBSCRIBED":
            self.run["ever_subscribed"] = True
            self.run["subscription_intervals"].append({"start": now_vn().isoformat(), "end": None})
            if self.run["gaps"] and self.run["gaps"][-1].get("end") is None:
                self.run["gaps"][-1]["end"] = now_vn().isoformat()
            self.state("SUBSCRIBED")

    def serve(self, store, deadline):
        self.state("CONNECTING")
        token = self.token()
        self.ws = self.connect(self.config["websocket_url"], header=["Authorization: Bearer " + token], timeout=10)
        self.ws.settimeout(1)
        self.run["ever_connected"] = True
        self.state("CONNECTED")
        self.ws.send(json.dumps({"method": "SUBSCRIBE", "channel": "DATA", "topics": [TOPIC]}))
        self.event("SUBSCRIPTION_REQUESTED", topic=TOPIC)
        began = last_server = last_ping = last_report = time.monotonic()
        while not self.should_stop() and now_vn() < deadline:
            monotonic = time.monotonic()
            if self.run["state"] != "SUBSCRIBED" and monotonic - began > self.config["subscription_timeout_seconds"]:
                raise SubscriptionFailure("No subscription acknowledgement")
            if monotonic - last_ping >= self.config["heartbeat_interval_seconds"]:
                self.ws.send(json.dumps({"method": "PING_PONG", "channel": "HEARTBEAT"}))
                last_ping = monotonic
            if monotonic - last_server > self.config["heartbeat_timeout_seconds"]:
                raise ConnectionError("Heartbeat unanswered")
            if monotonic - last_report >= self.config["report_interval_seconds"]:
                self.checkpoint()
                try:
                    session_report(self.root, self.day, self.config)
                except OSError as exc:
                    raise DurabilityError("Cannot persist session report") from exc
                last_report = monotonic
            try:
                text = self.ws.recv()
            except websocket.WebSocketTimeoutException:
                continue
            if not text:
                raise ConnectionError("Socket closed")
            last_server = time.monotonic()
            if isinstance(text, bytes):
                text = text.decode("utf-8", errors="replace")
            received = now_vn()
            self.run["last_server_at"] = received.isoformat()
            message, row, error = store.append(text, received)
            self.run["raw_messages"] += 1
            if error:
                self.run["invalid_messages"] += 1
                self.event("VALIDATION_FAILED", reason=error)
            if row:
                self.run["valid_records"] += 1
                self.subscribed()  # Actual data also proves subscription, if ack was omitted.
                if self.run["valid_records"] == 1:
                    self.event("FIRST_INDEX_RECORD", value=row["index_value"], event_time=row["event_time"])
                    self.checkpoint()
            if not isinstance(message, dict):
                continue
            method = str(message.get("method", "")).upper()
            status = str(message.get("status", "")).lower()
            code = message.get("code")
            if code in (401, 403, "401", "403"):
                raise AuthFailure("Server rejected current authentication")
            if method == "SUBSCRIBE":
                if status == "ok":
                    self.subscribed()
                else:
                    raise SubscriptionFailure("Server refused subscription")
            if method == "PING":
                self.ws.send(json.dumps({"method": "PONG", "channel": "HEARTBEAT", "time": message.get("time")}))

    def run_session(self, probe_seconds=None, wait_before_start=True):
        calendar = json.loads(Path(self.config["calendar_file"]).read_text(encoding="utf-8"))
        start = boundary(self.day, self.config["start_time"])
        end = boundary(self.day, self.config["stop_time"])
        if probe_seconds is not None:
            from datetime import timedelta
            end = now_vn() + timedelta(seconds=probe_seconds)
            self.run["mode"] = "PROBE"
        else:
            self.run["mode"] = "SCHEDULED_SESSION"
            if not trading_date_allowed(self.day, calendar) or now_vn() >= end:
                print("SKIPPED: outside configured trading date/window", flush=True)
                self.close_logging()
                return 0
            if not wait_before_start and (start - now_vn()).total_seconds() > 120:
                # An early logon must not occupy IgnoreNew until the daily trigger,
                # or exhaust the task's 8-hour safety limit before the session ends.
                print("SKIPPED: early logon; daily 08:55 trigger will start collection", flush=True)
                self.close_logging()
                return 0
            while now_vn() < start and not self.should_stop():
                self.stop.wait(min(30, (start - now_vn()).total_seconds()))
        if self.should_stop():
            self.close_logging()
            return 0
        self.run["late_start"] = now_vn() > boundary(self.day, "09:00")
        store = None
        exit_code = 0
        try:
            with CollectorLock(self.root / "collector.lock"):
                store = DailyStore(self.root, str(self.day))
                self.state("INITIALIZING")
                for path in (self.root / "reports/runs").glob(f"{self.day}_*.json"):
                    previous = json.loads(path.read_text(encoding="utf-8"))
                    if previous["run_id"] != self.run_id and not previous.get("ended_at"):
                        self.run["gaps"].append({"start": previous["checkpoint_at"], "end": self.run["started_at"],
                                                "reason": "previous_run_stopped_without_clean_shutdown"})
                attempt = 0
                while not self.should_stop() and now_vn() < end:
                    try:
                        self.serve(store, end)
                        break
                    except DurabilityError:
                        raise
                    except Exception as exc:
                        self.end_interval()
                        status = getattr(exc, "status_code", None)
                        self.state("AUTH_FAILED" if isinstance(exc, AuthFailure) or status in (401, 403) else "RECONNECTING",
                                   error_type=type(exc).__name__, http_status=status)
                    finally:
                        if self.ws:
                            self.ws.close()
                            self.ws = None
                    if self.stop.is_set() or now_vn() >= end:
                        break
                    if not self.run["gaps"] or self.run["gaps"][-1].get("end"):
                        self.run["gaps"].append({"start": now_vn().isoformat(), "end": None,
                                                "reason": "connection_or_subscription_unavailable"})
                    self.run["reconnect_count"] += 1
                    delays = self.config["reconnect_delays_seconds"]
                    delay = min(delays[min(attempt, len(delays) - 1)] + random.uniform(0, 1), delays[-1])
                    attempt += 1
                    self.checkpoint()
                    self.stop.wait(min(delay, max(0, (end - now_vn()).total_seconds())))
                self.end_interval()
                self.state("STOPPING")
                store.close()
                store = None
                self.run["ended_at"] = now_vn().isoformat()
                self.state("STOPPED")
                report = session_report(self.root, self.day, self.config)
                print(json.dumps({"state": "STOPPED", "acceptance": report["acceptance"],
                                  "valid_records": report["valid_records"], "report": f"session_{self.day}.json"}), flush=True)
        except Exception as exc:
            exit_code = 2
            self.event("FATAL", error_type=type(exc).__name__)
            print("FAILED:", type(exc).__name__, flush=True)
        finally:
            if self.ws:
                self.ws.close()
            if store:
                store.close()
            self.close_logging()
        return exit_code
