"""Resumable SSI EOD download primitives; credentials stay in memory."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time

import pandas as pd
import requests


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def response_records(response):
    if isinstance(response, list):
        return response
    if not isinstance(response, dict):
        raise ValueError("SSI response must be an object/list")
    code = str(response.get("code", 200))
    data = response.get("data")
    if code == "204" or (str(response.get("msg", "")).lower() == "no content" and data in (None, [])):
        return []
    if code not in ("0", "200") or not isinstance(data, list):
        raise ValueError(f"SSI response error code={code}")
    return data


def normalize_dates(frame):
    frame = frame.copy()
    frame["tradingDate"] = pd.to_datetime(frame.tradingDate.astype(str).str[:10].str.replace("/", "-"),
                                          format="%Y-%m-%d", errors="raise")
    if frame.tradingDate.isna().any():
        raise ValueError("Missing tradingDate")
    return frame


def active_period(root):
    """Legacy entry points follow the promoted history rather than reverting to 32 sessions."""
    path = Path(root) / "configs/eod_history.json"
    if path.exists():
        config = json.loads(path.read_text(encoding="utf-8"))
        if config.get("status") == "ACTIVE":
            return config["start_date"], config["end_date"]
    return "2026-10-01", "2026-11-13"


def deduplicate_analysis_records(frame, keys, numeric_fields):
    """Only collapse copies identical in all normalized fields used in analysis.

    Full raw responses remain untouched. Conflicting financial observations
    for a key fail closed rather than selecting a convenient value.
    """
    unique = frame.drop_duplicates(keys + numeric_fields)
    if unique.duplicated(keys).any():
        raise ValueError("Conflicting EOD financial values for a duplicate key")
    counts = frame.groupby(keys, dropna=False).size().rename("source_copies").reset_index()
    audit = counts[counts.source_copies.gt(1)].copy()
    audit["removed_copies"] = audit.source_copies - 1
    return unique, audit


def select_sessions(index_records, sessions, end_date):
    data = normalize_dates(pd.DataFrame(index_records))
    if not data.symbol.eq("VNINDEX").all() or data.tradingDate.duplicated().any():
        raise ValueError("Invalid/duplicate VNINDEX calendar")
    dates = sorted(data.loc[data.tradingDate.le(pd.Timestamp(end_date)), "tradingDate"].unique())
    if len(dates) < sessions:
        raise ValueError(f"Only {len(dates)} actual SSI sessions, need {sessions}")
    return pd.DatetimeIndex(dates[-sessions:])


class CachedSSI:
    def __init__(self, requests_per_second=4):
        if not 0 < requests_per_second <= 8:
            raise ValueError("Use a rate between 0 and 8 requests/second")
        self.base = os.getenv("SSI_BASE_URL", "https://api.ssi.com.vn").rstrip("/")
        if not self.base.startswith("https://"):
            raise ValueError("SSI_BASE_URL must use HTTPS")
        self.auth_lock, self.rate_lock = threading.Lock(), threading.Lock()
        self.local = threading.local()
        self.interval, self.next_request = 1 / requests_per_second, 0.
        self.access_token = None

    def throttle(self):
        with self.rate_lock:
            wait = self.next_request - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self.next_request = time.monotonic() + self.interval

    def authenticate(self, rejected_token=None):
        with self.auth_lock:
            if self.access_token and rejected_token != self.access_token:
                return self.access_token
            key, secret = os.getenv("SSI_API_KEY"), os.getenv("SSI_API_SECRET")
            if not key or not secret:
                raise ValueError("Missing SSI_API_KEY/SSI_API_SECRET")
            self.throttle()
            response = requests.post(self.base + "/api/v3/auth/token",
                                     json={"apiKey": key, "apiSecret": secret}, timeout=30)
            response.raise_for_status()
            token = response.json().get("accessToken")
            if not isinstance(token, str) or not token:
                raise ValueError("SSI did not return an access token")
            self.access_token = token
            return token

    def request(self, endpoint, params, path):
        path = Path(path)
        if path.exists():
            cached = json.loads(path.read_text(encoding="utf-8"))
            if cached["endpoint"] != endpoint or cached["params"] != params:
                raise ValueError(f"Checkpoint query mismatch: {path.name}")
            response_records(cached["response"])
            return cached["response"]
        if not hasattr(self.local, "session"):
            self.local.session = requests.Session()
        for attempt in range(6):
            token = self.authenticate()
            self.throttle()
            try:
                result = self.local.session.get(self.base + endpoint, params=params,
                                               headers={"Authorization": "Bearer " + token}, timeout=40)
                if result.status_code == 401:
                    self.authenticate(rejected_token=token)
                    continue
                if result.status_code in (429, 500, 502, 503, 504):
                    time.sleep(min(30, 2 ** attempt + 1))
                    continue
                result.raise_for_status()
                payload = result.json()
                response_records(payload)
                write_json(path, {"fetched_at_utc": datetime.now(timezone.utc).isoformat(),
                                  "endpoint": endpoint, "params": params, "response": payload})
                return payload
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 5:
                    raise
                time.sleep(min(30, 2 ** attempt + 1))
        raise RuntimeError("SSI retry limit reached")

    def pages(self, endpoint, params, folder, prefix, workers=1):
        def get(page):
            query = dict(params, pageIndex=page, pageSize=1000)
            response = self.request(endpoint, query, Path(folder) / f"{prefix}_page{page}.json")
            return response
        first = get(1)
        pages = first.get("pagesCount", first.get("pageCount")) if isinstance(first, dict) else None
        records = response_records(first)
        if pages is not None:
            pages = int(pages)
            if pages > 10000 or pages < 0:
                raise ValueError("Invalid SSI pagesCount")
            if pages > 1:
                chunks = {1: records}
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = {pool.submit(get, page): page for page in range(2, pages + 1)}
                    for future in as_completed(futures):
                        page = futures[future]
                        chunk = response_records(future.result())
                        if not chunk:
                            raise ValueError(f"Unexpected empty page {page}/{pages}")
                        chunks[page] = chunk
                        if page % 50 == 0:
                            print(f"PAGES {prefix}: {len(chunks)}/{pages}", flush=True)
                records = [item for page in sorted(chunks) for item in chunks[page]]
            return records
        page = 1
        batch = records
        while len(batch) == 1000:
            page += 1
            if page > 10000:
                raise ValueError("SSI pagination limit")
            batch = response_records(get(page))
            records.extend(batch)
        return records
