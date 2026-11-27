import fs from 'node:fs';
import path from 'node:path';

function read(file: string): any {
  try { return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')); }
  catch { return null; }
}

export function syncStatus(root: string, now = new Date()) {
  const saved = read(path.join(root, 'data/eod_sync/status.json'));
  const pointer = read(path.join(root, 'data/eod_sync/active.json'));
  const provisionalPointer = read(path.join(root, 'data/eod_sync/provisional_active.json'));
  const cloudConsumer = read(path.join(root, 'data/eod_sync/cloud_consumer_status.json'));
  const ledger = read(path.join(root, 'data/eod_sync/session_ledger.json'));
  const manifest = read(path.join(root, 'data/processed/dashboard_data_manifest.json'));
  const calendar = read(path.join(root, 'configs/hose_collection_calendar.json'));
  const vietnam = new Date(now.getTime() + 7 * 3600_000);
  if (vietnam.toISOString().slice(11, 16) < '15:05') vietnam.setUTCDate(vietnam.getUTCDate() - 1);
  const cutoff = vietnam.toISOString().slice(0, 10);
  const knownCalendar = !!calendar && cutoff >= calendar.valid_from && cutoff <= calendar.valid_through;
  const expected = knownCalendar ? calendar.trading_dates.filter((d: string) => d <= cutoff && !calendar.closed_dates?.includes(d)).sort().at(-1) ?? null : null;
  const synced = pointer?.latest_synced_trading_date ?? saved?.latest_synced_trading_date ?? manifest?.end_date ?? null;
  const result = {
    ...saved,
    status: saved?.status ?? 'STALE',
    latest_expected_trading_date: expected,
    latest_synced_trading_date: synced,
    latest_available_trading_date: saved?.latest_available_trading_date ?? provisionalPointer?.latest_provisional_trading_date ?? null,
    historical_release_id: pointer?.release ? String(pointer.release).replace(/\\/g, '/').split('/').at(-1) : null,
    provisional_release_id: provisionalPointer?.release_id ?? null,
    latest_provisional_trading_date: provisionalPointer?.latest_provisional_trading_date ?? null,
    provisional_sessions: provisionalPointer?.provisional_sessions ?? [],
    provisional_publication_status: provisionalPointer ? 'PUBLISHED' : (ledger?.provisional_active_release ? 'PUBLISHED' : 'NOT_PUBLISHED'),
    historical_publication_status: synced ? 'PUBLISHED' : 'NOT_PUBLISHED',
    policy_version: provisionalPointer?.policy_version ?? ledger?.policy_version ?? 'EOD_QUALITY_1C_V1',
    cloud_consumer_status: cloudConsumer?.status ?? 'NOT_CHECKED',
    cloud_connected: Boolean(cloudConsumer?.connected),
    cloud_last_checked_at: cloudConsumer?.checked_at ?? null,
    cloud_last_synced_at: cloudConsumer?.last_successful_sync_at ?? null,
    cloud_error_message: cloudConsumer?.error_message ?? null,
    cloud_hosting_note: cloudConsumer?.hosting_note ?? 'EOD pipeline chạy tự động trên GitHub Actions độc lập với laptop; Dashboard local vẫn cần laptop hoạt động để truy cập.',
    calendar_health: knownCalendar ? 'BOUNDED_CALENDAR' : 'COVERAGE_UNKNOWN',
    api_health: saved?.api_health ?? 'NOT_CHECKED',
    checked_at: now.toISOString(),
    stale: !expected || !synced || synced < expected,
    coverage: saved?.coverage ?? [],
  };
  if (result.status === 'UP_TO_DATE' && result.stale) result.status = 'STALE';
  if (result.status === 'SYNCING' && now.getTime() - Date.parse(saved.started_at) > 3 * 3600_000) {
    result.status = 'ERROR'; result.reason = 'SYNC_HEARTBEAT_EXPIRED';
  }
  return result;
}
