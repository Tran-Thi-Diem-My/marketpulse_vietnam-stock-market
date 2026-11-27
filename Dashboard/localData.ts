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
const lastGoodByChannel = new Map<string, { releaseId: string; data: any }>();
const running = new Map<string, Promise<any>>();

function readJsonSafe(filePath: string): any {
  try {
    return JSON.parse(fs.readFileSync(filePath, 'utf8').replace(/^\uFEFF/, ''));
  } catch {
    return null;
  }
}

function activeReleaseSignature(pointerRel: string): string {
  const pointerPath = path.join(root, pointerRel);
  const pointer = readJsonSafe(pointerPath);
  const releaseRel = typeof pointer?.release === 'string' ? pointer.release.replace(/\\/g, '/') : '';
  const releaseId = pointer?.release_id || (releaseRel ? releaseRel.split('/').at(-1) : 'none');
  const files = [pointerPath];
  if (releaseRel && !releaseRel.includes('..') && !path.isAbsolute(releaseRel)) {
    files.push(path.join(root, releaseRel, 'manifest.json'));
  }
  const stats = files.map(file => {
    try {
      const s = fs.statSync(file);
      return `${s.mtimeMs}:${s.size}`;
    } catch {
      return 'missing';
    }
  }).join('|');
  return `${releaseId}:${stats}`;
}

export function signature(mode: string, date?: string, rootDir = root) {
  if (mode === 'provisional') {
    const pointerPath = path.join(rootDir, 'data/eod_sync/provisional_active.json');
    const pointer = readJsonSafe(pointerPath);
    const releaseRel = typeof pointer?.release === 'string' ? pointer.release.replace(/\\/g, '/') : '';
    const releaseId = pointer?.release_id || (releaseRel ? releaseRel.split('/').at(-1) : 'none');
    const files = [
      pointerPath,
      path.join(rootDir, 'data/eod_sync/session_ledger.json'),
      path.join(rootDir, 'data/eod_sync/status.json'),
    ];
    if (releaseRel && !releaseRel.includes('..') && !path.isAbsolute(releaseRel)) {
      files.push(path.join(rootDir, releaseRel, 'manifest.json'));
      files.push(path.join(rootDir, releaseRel, 'coverage_sidecar.csv'));
      files.push(path.join(rootDir, releaseRel, 'scoped_readiness.csv'));
    }
    return `provisional:${releaseId}:` + files.map(file => {
      try { const s = fs.statSync(file); return `${s.mtimeMs}:${s.size}`; } catch { return 'missing'; }
    }).join('|');
  }
  const files = mode === 'news'
    ? ['data/news/market_news.sqlite', 'data/news/market_news.sqlite-wal', 'data/news/reports/latest.json'].map(file => path.join(rootDir, file))
    : mode === 'intraday'
      ? [path.join(rootDir, `data/intraday/processed/vnindex_${date || new Date().toLocaleDateString('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' })}.csv`)]
      : ['market_eod_dashboard.csv', 'market_regime_methodology.json', 'market_stock_daily.csv', 'securities_summary_full.csv', 'stock_universe.csv',
         'money_flow/stock_foreign_flow_daily.csv', 'money_flow/industry_icb1_legacy_flow_daily.csv'].map(name => path.join(rootDir, 'data/processed', name)).concat(path.join(rootDir, 'data/reference/vn30/snapshot.json'));
  if (mode === 'eod') {
    files.push(path.join(rootDir, 'data/eod_sync/active.json'));
    const pointer = readJsonSafe(path.join(rootDir, 'data/eod_sync/active.json'));
    const rel = typeof pointer?.release === 'string' ? pointer.release.replace(/\\/g, '/') : '';
    if (rel && !rel.includes('..') && !path.isAbsolute(rel)) {
      files.push(path.join(rootDir, rel, 'manifest.json'));
    }
  }
  return files.map(file => { try { const s = fs.statSync(file); return `${s.mtimeMs}:${s.size}`; } catch { return 'missing'; } }).join('|');
}

export async function localData(mode: 'eod' | 'provisional' | 'intraday' | 'news', board = 'HOSE', date?: string, force = false, preview = false) {
  if (!['HOSE', 'HNX', 'UPCOM', 'ALL'].includes(board) || (date && !/^\d{4}-\d{2}-\d{2}$/.test(date))) {
    throw new Error('Sàn hoặc ngày giao dịch không hợp lệ.');
  }
  const channel = mode === 'provisional' ? 'PROVISIONAL' : (preview ? 'PREVIEW' : mode.toUpperCase());
  const relSig = mode === 'provisional'
    ? activeReleaseSignature('data/eod_sync/provisional_active.json')
    : mode === 'eod'
      ? activeReleaseSignature('data/eod_sync/active.json')
      : mode;
  const key = `${channel}:${board}:${date || ''}:${preview}`;
  const fallbackKey = `${channel}:${board}:${date || ''}`;
  // Refresh intraday age/status even while the tick file is unchanged.
  const stamp = `${relSig}|` + signature(mode, date) + (preview ? previewSignature(root) : '') + (mode === 'intraday' || mode === 'news' ? `:${Math.floor(Date.now() / (mode === 'news' ? 60000 : 10000))}` : '');
  const cached = cache.get(key);
  if (!force && cached?.signature === stamp) return cached.data;
  if (running.has(key)) return running.get(key);
  const job = (async () => {
    try {
      const args = [path.join(root, 'scripts/export_react_dashboard.py'), '--mode', mode, '--board', board];
      if (date) args.push('--date', date);
      if (preview && mode === 'eod') args.push('--preview');
      const { stdout } = await execute(python, args, { cwd: root, encoding: 'utf8', windowsHide: true,
        timeout: 90000, maxBuffer: 25 * 1024 * 1024, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } });
      const data = JSON.parse(stdout);
      if (cache.size >= 24) cache.delete(cache.keys().next().value!);
      cache.set(key, { signature: stamp, data });
      lastGoodByChannel.set(fallbackKey, {
        releaseId: data?.releaseId || data?.metadata?.releaseId || 'confirmed',
        data,
      });
      return data;
    } catch (error) {
      const fallback = lastGoodByChannel.get(fallbackKey);
      if (fallback) {
        return {
          ...fallback.data,
          fallbackUsed: true,
          fallbackReleaseId: fallback.releaseId,
          fallbackWarning: 'Không thể tải release mới; đang giữ bản phát hành hợp lệ trước đó.',
        };
      }
      throw error;
    }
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

let syncingCloud = false;
export async function syncCloudReleasesIfDue(force = false) {
  if (syncingCloud) return null;
  if (!force && process.env.VIETPULSE_CLOUD_AUTOSYNC === 'false') return null;
  syncingCloud = true;
  try {
    const { stdout } = await execute(python, [path.join(root, 'scripts/sync_cloud_to_dashboard.py')], {
      cwd: root, encoding: 'utf8', windowsHide: true, timeout: 120000, maxBuffer: 4 * 1024 * 1024,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8' },
    });
    return JSON.parse(stdout);
  } catch (error) {
    console.error('Cloud-to-Dashboard sync check did not complete; retaining existing verified local releases.');
    return null;
  } finally {
    syncingCloud = false;
  }
}
