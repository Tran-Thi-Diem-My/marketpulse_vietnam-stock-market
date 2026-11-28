"""Read-only opt-in candidate context. Never changes the confirmed active pointer."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import json
from pathlib import Path
import pandas as pd


@dataclass(frozen=True)
class Preview:
    root: Path
    base: Path
    run: Path
    confirmed_date: str
    available_dates: tuple[str, ...] = ()


_preview: ContextVar[Preview | None] = ContextVar('eod_preview', default=None)


def current_preview(root: Path | str) -> Preview | None:
    context = _preview.get()
    return context if context and context.root == Path(root).resolve() else None


def candidate_preview(root: Path | str, trading_date: str | None = None) -> Preview:
    from src.eod_active import active_base
    root = Path(root).resolve()
    candidates = root / 'data/eod_sync/candidates'
    manifests = sorted(candidates.glob('*/manifest.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    if not manifests:
        raise ValueError('No validated candidate is available for preview')
    confirmed = active_base(root)
    dates = pd.read_csv(confirmed / 'processed/market_ohlcv_full.csv', usecols=['tradingDate'])
    confirmed_date = str(dates.tradingDate.max())[:10]
    selected = None
    available_dates = set()
    for path in manifests:
        base = path.parent.resolve()
        if not base.is_relative_to(candidates.resolve()):
            continue
        try:
            manifest = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            continue
        from src.eod_sync.core import resolve_manifest_path
        try:
            run = resolve_manifest_path(root, manifest.get('input_run', ''), root / 'data/eod_sync/runs')
        except ValueError:
            continue
        if (manifest.get('status') not in ('PARTIAL', 'PASS')
                or not (run / 'stock_day_audit.csv').is_file()
                or not (base / 'processed/market_eod_dashboard.csv').is_file()):
            continue
        audit_dates = set(pd.read_csv(run / 'stock_day_audit.csv', usecols=['tradingDate']).tradingDate.astype(str))
        available_dates.update(audit_dates)
        if selected is None and (not trading_date or trading_date <= confirmed_date or trading_date in audit_dates):
            selected = (base, run)
    if selected:
        return Preview(root, *selected, confirmed_date, tuple(sorted(available_dates)))
    raise ValueError('No validated candidate is available for preview')


@contextmanager
def preview_source(root: Path | str, enabled: bool = False, trading_date: str | None = None):
    token = _preview.set(candidate_preview(root, trading_date) if enabled else None)
    try:
        yield
    finally:
        _preview.reset(token)


def preview_audit(root: Path | str) -> pd.DataFrame:
    context = current_preview(root)
    return pd.read_csv(context.run / 'stock_day_audit.csv') if context else pd.DataFrame()


def preview_metadata(root: Path | str, board: str, day: str) -> dict:
    context = current_preview(root)
    if not context:
        return {'isPreview': False}
    audit = preview_audit(root)
    selected = audit[audit.tradingDate.eq(day)]
    if board != 'ALL': selected = selected[selected.board.eq(board)]
    unknown = selected[~selected.result.eq('VALID')]
    return {'isPreview': True, 'confirmationStatus': 'PARTIAL', 'confirmedThrough': context.confirmed_date,
        'availablePreviewDates': list(context.available_dates),
        'eligibleStocks': len(selected), 'validPriceStocks': int(selected.result.eq('VALID').sum()),
        'unknownStockCount': len(unknown),
        'unknownStocks': [{'symbol': r.symbol, 'board': r.board, 'date': r.tradingDate,
                           'state': 'UNKNOWN', 'price': None, 'reason': r.result} for r in unknown.itertuples()],
        'warning': 'XEM TRƯỚC · Dữ liệu chưa đầy đủ. Chỉ số tổng hợp chỉ tính trên mã đã có dữ liệu; mã thiếu là UNKNOWN, không tự điền giá.'}
