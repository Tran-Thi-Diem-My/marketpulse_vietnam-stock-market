"""Request graceful stop of a hidden/scheduled collector without killing Python."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.intraday.collector import load_config
from src.intraday.protocol import now_vn
from src.intraday.storage import atomic_json


if __name__ == "__main__":
    config = load_config(ROOT, ROOT / "configs/vnindex_websocket.json")
    atomic_json(Path(config["data_dir"]) / "stop_request.json", {"requested_at": now_vn().isoformat()})
    print("Graceful stop requested. Existing committed data is preserved.")
