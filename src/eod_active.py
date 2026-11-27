"""Resolve one immutable EOD generation per channel (Historical/Verified vs Provisional). Legacy files are never overwritten."""
import json
from pathlib import Path
from src.eod_sync.core import resolve_manifest_path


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
    allowed = (root / 'data/eod_sync/releases').resolve()
    try:
        base = resolve_manifest_path(root, info['release'], allowed)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Invalid EOD release pointer') from exc
    if not (base / 'manifest.json').is_file():
        raise ValueError('Invalid EOD release pointer')
    return base


def processed_dir(root: Path | str) -> Path:
    return active_base(root) / 'processed'


def provisional_pointer_info(root: Path | str) -> dict | None:
    root = Path(root).resolve()
    pointer = root / 'data/eod_sync/provisional_active.json'
    if not pointer.is_file():
        return None
    return json.loads(pointer.read_text(encoding='utf-8'))


def provisional_base(root: Path | str) -> Path:
    """Resolve the active immutable Provisional release without touching Historical/Verified active_base."""
    from src.eod_sync.scoped_quality import verify_candidate_manifest
    root = Path(root).resolve()
    info = provisional_pointer_info(root)
    if not info:
        raise ValueError('No active Provisional EOD release')
    allowed = (root / 'data/eod_sync/provisional/releases').resolve()
    try:
        base = resolve_manifest_path(root, info['release'], allowed)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('Invalid Provisional EOD release pointer') from exc
    manifest_path = base / 'manifest.json'
    if not manifest_path.is_file():
        raise ValueError('Invalid Provisional EOD release pointer: missing manifest.json')
    verify_candidate_manifest(base)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('channel') != 'PROVISIONAL':
        raise ValueError('Release manifest channel mismatch: expected PROVISIONAL')
    return base
