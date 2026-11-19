import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { syncStatus } from '../syncStatus.ts';

function setup(run: (root: string) => void) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'eod-sync-'));
  try {
    fs.mkdirSync(path.join(root, 'configs'), { recursive: true });
    fs.mkdirSync(path.join(root, 'data/eod_sync'), { recursive: true });
    fs.writeFileSync(path.join(root, 'configs/hose_collection_calendar.json'), JSON.stringify({ valid_from: '2026-11-16', valid_through: '2026-11-30', trading_dates: ['2026-11-17', '2026-11-18', '2026-11-19', '2026-11-20', '2026-11-23'], closed_dates: ['2026-11-24'] }));
    run(root);
  } finally { fs.rmSync(root, { recursive: true, force: true }); }
}

test('saved UP_TO_DATE becomes STALE after next session, and holiday does not invent a session', () => setup(root => {
  fs.writeFileSync(path.join(root, 'data/eod_sync/status.json'), JSON.stringify({ status: 'UP_TO_DATE', latest_synced_trading_date: '2026-11-18' }));
  const result = syncStatus(root, new Date('2026-11-19T10:00:00Z'));
  assert.equal(result.status, 'STALE'); assert.equal(result.latest_expected_trading_date, '2026-11-19');
  assert.equal(syncStatus(root, new Date('2026-11-24T10:00:00Z')).latest_expected_trading_date, '2026-11-23');
}));

test('partial is visible while committed generation remains independent of available data', () => setup(root => {
  fs.writeFileSync(path.join(root, 'data/eod_sync/status.json'), JSON.stringify({ status: 'PARTIAL', latest_available_trading_date: '2026-11-19', latest_synced_trading_date: '2026-11-17', api_health: 'OK' }));
  const result = syncStatus(root, new Date('2026-11-19T10:00:00Z'));
  assert.equal(result.status, 'PARTIAL'); assert.equal(result.stale, true); assert.equal(result.api_health, 'OK');
  assert.equal(result.latest_synced_trading_date, '2026-11-17');
}));

test('expired synchronization and unknown calendar are observable', () => setup(root => {
  fs.writeFileSync(path.join(root, 'data/eod_sync/status.json'), JSON.stringify({ status: 'SYNCING', started_at: '2026-11-19T00:00:00Z' }));
  assert.equal(syncStatus(root, new Date('2026-11-19T10:00:00Z')).status, 'ERROR');
  const result = syncStatus(root, new Date('2026-12-01T10:00:00Z'));
  assert.equal(result.calendar_health, 'COVERAGE_UNKNOWN'); assert.equal(result.latest_expected_trading_date, null);
}));
