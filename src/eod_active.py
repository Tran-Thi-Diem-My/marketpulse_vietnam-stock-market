"""Resolve one immutable EOD generation. Legacy files are never overwritten."""
import json
from pathlib import Path


def active_base(root: Path | str) -> Path:
    from src.eod_preview import current_preview
    preview = current_preview(root)
    if preview:
        return preview.base
    root = Path(root).resolve()
    pointer = root / 'data/eod_sync/active.json'
    if not pointer.exists():
        return root / 'data'
    info = json.loads(pointer.read_text(encoding='utf-8'))
    base = (root / info['release']).resolve()
    allowed = (root / 'data/eod_sync/releases').resolve()
    if not base.is_relative_to(allowed) or not (base / 'manifest.json').is_file():
        raise ValueError('Invalid EOD release pointer')
    return base


def processed_dir(root: Path | str) -> Path:
    return active_base(root) / 'processed'
