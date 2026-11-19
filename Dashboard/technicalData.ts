import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { previewSignature } from './eodPreview.ts';

const execute = promisify(execFile);
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const python = process.env.VIETPULSE_PYTHON || path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const cache = new Map<string, { signature: string; data: unknown }>();
const running = new Map<string, Promise<unknown>>();

export class TechnicalInputError extends Error {}

export function technicalQuery(query: Record<string, unknown>, catalog = false) {
  const board = query.board ?? 'HOSE';
  const symbol = query.symbol ?? 'FPT';
  const timeframe = query.timeframe ?? '1d';
  const date = query.date ?? '';
  const dataset = query.dataset ?? 'confirmed';
  if (dataset !== 'confirmed' && dataset !== 'preview') throw new TechnicalInputError('Nguồn dữ liệu không hợp lệ.');
  if (typeof board !== 'string' || !['HOSE', 'HNX', 'UPCOM'].includes(board)
    || typeof symbol !== 'string' || !/^[A-Z][A-Z0-9]{1,9}$/.test(symbol)
    || typeof timeframe !== 'string' || !['1d', '1w'].includes(timeframe)
    || typeof date !== 'string') throw new TechnicalInputError('Mã, sàn hoặc khung thời gian không hợp lệ.');
  if (date && (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date < '1900-01-01' || date > '2100-12-31'
    || Number.isNaN(Date.parse(date)) || new Date(`${date}T00:00:00Z`).toISOString().slice(0, 10) !== date)) {
    throw new TechnicalInputError('Ngày lịch sử không hợp lệ.');
  }
  return { board, symbol, timeframe, date, catalog, dataset };
}

export async function technicalData(query: Record<string, unknown>, catalog = false) {
  const params = technicalQuery(query, catalog);
  const key = JSON.stringify(params);
  const signature = ['data/processed/market_ohlcv_full.csv', 'data/processed/stock_universe.csv', 'data/eod_sync/active.json'].map(name => {
    try { const s = fs.statSync(path.join(root, name)); return `${s.mtimeMs}:${s.size}`; } catch { return 'missing'; }
  }).join('|') + (params.dataset === 'preview' ? previewSignature(root) : '');
  const saved = cache.get(key);
  if (saved?.signature === signature) return saved.data;
  if (running.has(key)) return running.get(key);
  const job = (async () => {
    const args = ['-X', 'utf8', path.join(root, 'scripts/export_stock_technical.py')];
    if (catalog) args.push('--catalog');
    else args.push('--board', params.board, '--symbol', params.symbol, '--timeframe', params.timeframe);
    if (params.date) args.push('--as-of', params.date);
    if (params.dataset === 'preview') args.push('--preview');
    const { stdout } = await execute(python, args, { cwd: root, encoding: 'utf8', windowsHide: true,
      timeout: 60000, maxBuffer: 5 * 1024 * 1024, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    const data: unknown = JSON.parse(stdout);
    if (cache.size >= 32) cache.delete(cache.keys().next().value!);
    cache.set(key, { signature, data });
    return data;
  })();
  running.set(key, job);
  try { return await job; } finally { running.delete(key); }
}
