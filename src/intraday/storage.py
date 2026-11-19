"""Durable raw journal and daily CSV views. Raw journal is the recovery source."""
import csv
import json
import os
from pathlib import Path
from uuid import uuid4

from .protocol import VN, InvalidMessage, normalize_index

FIELDS = ["source", "index_code", "raw_id", "received_at", "event_time", "index_value",
          "change", "change_percent", "schema", "raw_message"]


class DurabilityError(RuntimeError):
    """Fatal persistence failure; do not keep receiving into a broken writer."""


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


class DailyStore:
    def __init__(self, root, session_date):
        self.root, self.session_date = Path(root), session_date
        self.raw_path = self.root / "raw" / f"vnindex_{session_date}.jsonl"
        self.csv_path = self.root / "processed" / f"vnindex_{session_date}.csv"
        self.error_path = self.root / "reports" / f"validation_{session_date}.jsonl"
        for path in (self.raw_path, self.csv_path, self.error_path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.recover()  # repair CSV from committed journal before append, including restart mid-session
        self.raw = self.raw_path.open("a", encoding="utf-8", newline="")
        self.csv = self.csv_path.open("a", encoding="utf-8", newline="")
        self.writer = csv.DictWriter(self.csv, fieldnames=FIELDS)
        if self.csv_path.stat().st_size == 0:
            self.writer.writeheader()
            self.flush(self.csv)

    @staticmethod
    def flush(handle):
        handle.flush()
        os.fsync(handle.fileno())

    def recover(self):
        """Rebuild normalized view; preserve a truncated raw tail for investigation."""
        if not self.raw_path.exists():
            return
        temporary = self.csv_path.with_suffix(".recovering.csv")
        good_end = 0
        needs_newline = False
        with self.raw_path.open("rb") as raw, temporary.open("w", encoding="utf-8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=FIELDS)
            writer.writeheader()
            while line := raw.readline():
                try:
                    envelope = json.loads(line)
                except (ValueError, UnicodeDecodeError):
                    # Only an incomplete final write may be truncated. Middle corruption fails safely.
                    tail = line + raw.read()
                    if b"\n" in tail.rstrip(b"\r\n"):
                        raise OSError("Corrupt journal before final line")
                    backup = self.raw_path.with_name(self.raw_path.name + f".partial-{uuid4().hex}")
                    backup.write_bytes(tail)
                    break
                good_end = raw.tell()
                needs_newline = not line.endswith(b"\n")
                try:
                    message = json.loads(envelope["raw_message"])
                    from datetime import datetime
                    row = normalize_index(message, datetime.fromisoformat(envelope["received_at"]), envelope["raw_id"]) if isinstance(message, dict) else None
                    if row:
                        row["raw_message"] = envelope["raw_message"]
                        writer.writerow(row)
                except (ValueError, KeyError, TypeError, InvalidMessage):
                    continue
            self.flush(out)
        # Valid journal entries are append-only; only preserve-and-remove incomplete tail.
        with self.raw_path.open("r+b") as raw:
            raw.truncate(good_end)
            if needs_newline:
                raw.seek(0, os.SEEK_END)
                raw.write(b"\n")
            self.flush(raw)
        temporary.replace(self.csv_path)

    def append(self, text, received_at):
        try:
            return self._append(text, received_at)
        except OSError as exc:
            raise DurabilityError("Cannot persist incoming frame") from exc

    def _append(self, text, received_at):
        raw_id = uuid4().hex
        envelope = {"source": "SSI_WEBSOCKET", "raw_id": raw_id,
                    "received_at": received_at.astimezone(VN).isoformat(), "raw_message": text}
        self.raw.write(json.dumps(envelope, ensure_ascii=False) + "\n")
        self.flush(self.raw)  # commit raw before parsing or writing processed output
        try:
            message = json.loads(text)
            if not isinstance(message, dict):
                raise InvalidMessage("message_not_object")
            row = normalize_index(message, received_at, raw_id)
        except (ValueError, TypeError) as exc:
            reason = str(exc) if isinstance(exc, InvalidMessage) else "invalid_json"
            with self.error_path.open("a", encoding="utf-8") as errors:
                errors.write(json.dumps({"raw_id": raw_id, "received_at": envelope["received_at"], "reason": reason}) + "\n")
                self.flush(errors)
            return None, None, reason
        if row:
            row["raw_message"] = text
            self.writer.writerow(row)
            self.flush(self.csv)
        return message, row, None

    def close(self):
        self.raw.close()
        self.csv.close()
