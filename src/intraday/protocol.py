"""SSI v3 DATA protocol, verified against portal and official SDK 3.3.2."""
from datetime import datetime
import math
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")
TOPIC = "trade.index.VNINDEX"


class InvalidMessage(ValueError):
    pass


def now_vn():
    return datetime.now(VN)


def event_timestamp(value):
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise InvalidMessage("event_time_not_string")
    if " " not in value and "T" not in value:
        raise InvalidMessage("event_time_missing_clock")
    try:
        stamp = datetime.fromisoformat(value.replace("/", "-"))
    except ValueError as exc:
        raise InvalidMessage("invalid_event_time") from exc
    return (stamp.replace(tzinfo=VN) if stamp.tzinfo is None else stamp.astimezone(VN)).isoformat()


def number(value, field, required=False):
    if value is None or value == "":
        if required:
            raise InvalidMessage("missing_" + field)
        return None
    if isinstance(value, bool):
        raise InvalidMessage("invalid_" + field)
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise InvalidMessage("invalid_" + field) from exc
    if not math.isfinite(result):
        raise InvalidMessage("nonfinite_" + field)
    return result


def normalize_index(message, received_at, raw_id):
    """None is a control/unrelated frame; malformed target data raises.

    No dedup without a documented event identity. Equal prices/times may be
    legitimate distinct updates; retain them all. Source provides no reliable
    sequence contract for this topic, so raw_id is local provenance only.
    """
    topic = message.get("topic", "")
    if not isinstance(topic, str) or topic.upper().split("@")[0] != TOPIC.upper():
        return None
    if "@" in topic and not topic.lower().endswith("@tick"):
        raise InvalidMessage("unexpected_candle_topic")
    payload = message.get("data")
    if isinstance(payload, str):
        import json
        try:
            payload = json.loads(payload)
        except ValueError as exc:
            raise InvalidMessage("invalid_nested_json") from exc
    if not isinstance(payload, dict):
        raise InvalidMessage("missing_data_object")
    source_code = payload.get("s")
    if source_code != "VNINDEX" and not (source_code == "VNIND" and payload.get("b") == "HOSE"):
        raise InvalidMessage("wrong_index_code")
    # Portal tick schema: p=index points, v=volume. SDK also documents a
    # summary-shaped IndexData variant with v=index points and c/cr/b fields.
    if "p" in payload:
        value = payload["p"]
        schema = "trade_index_p"
    elif "v" in payload and any(k in payload for k in ("c", "cr", "b")):
        value = payload["v"]
        schema = "index_data_v"
    else:
        raise InvalidMessage("missing_index_value")
    value = number(value, "index_value", required=True)
    if value <= 0:
        raise InvalidMessage("nonpositive_index_value")
    if received_at.tzinfo is None:
        raise InvalidMessage("receive_time_missing_timezone")
    return {"source": "SSI_WEBSOCKET", "index_code": "VNINDEX", "raw_id": raw_id,
            "received_at": received_at.astimezone(VN).isoformat(),
            "event_time": event_timestamp(payload.get("t")), "index_value": value,
            "change": number(payload.get("c"), "change"),
            "change_percent": number(payload.get("cr"), "change_percent"),
            "schema": schema, "raw_message": ""}
