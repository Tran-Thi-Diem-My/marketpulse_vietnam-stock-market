import { execFile } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { previewSignature } from './eodPreview.ts';

const execute = promisify(execFile);
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const python = process.env.VIETPULSE_PYTHON || path.join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const cache = new Map<string, { signature: string; data: any }>();
const running = new Map<string, Promise<any>>();

function signature(mode: string, date?: string) {
  const files = mode === 'news' ? ['data/news/market_news.sqlite', 'data/news/market_news.sqlite-wal', 'data/news/reports/latest.json'].map(file => path.join(root, file)) : mode === 'intraday'
    ? [path.join(root, `data/intraday/processed/vnindex_${date || new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' })}.csv`)]
    : ['market_eod_dashboard.csv', 'market_regime_methodology.json', 'market_stock_daily.csv', 'securities_summary_full.csv', 'stock_universe.csv',
       'money_flow/stock_foreign_flow_daily.csv', 'money_flow/industry_icb1_legacy_flow_daily.csv'].map(name => path.join(root, 'data/processed', name)).concat(path.join(root, 'data/reference/vn30/snapshot.json'));
  if (mode === 'eod') files.push(path.join(root, 'data/eod_sync/active.json'));
  return files.map(file => { try { const s = fs.statSync(file); return `${s.mtimeMs}:${s.size}`; } catch { return 'missing'; } }).join('|');
}

export async function localData(mode: 'eod' | 'intraday' | 'news', board = 'HOSE', date?: string, force = false, preview = false) {
  if (!['HOSE', 'HNX', 'UPCOM', 'ALL'].includes(board) || (date && !/^\d{4}-\d{2}-\d{2}$/.test(date))) {
    throw new Error('Sàn hoặc ngày giao dịch không hợp lệ.');
  }
  const key = `${mode}:${board}:${date || ''}:${preview}`;
  // Refresh intraday age/status even while the tick file is unchanged.
  const stamp = signature(mode, date) + (preview ? previewSignature(root) : '') + (mode === 'intraday' || mode === 'news' ? `:${Math.floor(Date.now() / (mode === 'news' ? 60000 : 10000))}` : '');
  const cached = cache.get(key);
  if (!force && cached?.signature === stamp) return cached.data;
  if (running.has(key)) return running.get(key);
  const job = (async () => {
    const args = [path.join(root, 'scripts/export_react_dashboard.py'), '--mode', mode, '--board', board];
    if (date) args.push('--date', date);
    if (preview && mode === 'eod') args.push('--preview');
    const { stdout } = await execute(python, args, { cwd: root, encoding: 'utf8', windowsHide: true,
      timeout: 90000, maxBuffer: 25 * 1024 * 1024, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
    const data = JSON.parse(stdout);
    if (cache.size >= 12) cache.delete(cache.keys().next().value!);
    cache.set(key, { signature: stamp, data });
    return data;
  })();
  running.set(key, job);
  try { return await job; } finally { running.delete(key); }
}

let collectingNews = false;
export async function collectNewsIfDue() {
  if (collectingNews) return;
  collectingNews = true;
  try {
    await execute(python, [path.join(root, 'scripts/collect_market_news.py'), '--if-due'], {
      cwd: root, encoding: 'utf8', windowsHide: true, timeout: 120000, maxBuffer: 1024 * 1024,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
  } catch {
    console.error('RSS collector did not complete successfully; existing cached news are retained. See data/news/reports/latest.json.');
  }
  try {
    await execute(python, [path.join(root, 'scripts/enrich_news_images.py')], {
      cwd: root, encoding: 'utf8', windowsHide: true, timeout: 90000, maxBuffer: 1024 * 1024,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
  } catch {
    console.error('News image enrichment failed; RSS articles remain available. See data/news/reports/images_latest.json.');
  } finally { collectingNews = false; }
}
