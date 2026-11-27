import 'dotenv/config';
import express from 'express';
import fs from 'fs';
import http from 'http';
import path from 'path';
import { fileURLToPath } from 'url';
import { localData, collectNewsIfDue, syncCloudReleasesIfDue } from './localData.ts';
import { technicalData, TechnicalInputError } from './technicalData.ts';
import { syncStatus } from './syncStatus.ts';
import { regimeExplainability, ExplainabilityInputError } from './regimeExplainability.ts';
import {
  computeMovingAverage,
  createEmptyOverviewPayload,
} from './src/lib/financialLogic.ts';
import type {
  DataSourceStatus,
  MarketApiResponse,
  MarketOverviewPayload,
} from './src/types/market.ts';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const portArgument = process.argv.find(value => value.startsWith('--port='))?.split('=')[1];
const portPosition = process.argv.indexOf('--port');
const PORT = Number(portArgument ?? (portPosition >= 0 ? process.argv[portPosition + 1] : process.env.PORT || 3000));
if (!Number.isInteger(PORT) || PORT < 1024 || PORT > 65535) {
  console.error('Port phải là số nguyên từ 1024 đến 65535. Ví dụ: npm.cmd run dev -- --port 3001');
  process.exit(1);
}
const UPSTREAM_URL = (process.env.VIETPULSE_MARKET_API_URL || '').trim();
const UPSTREAM_KEY = (process.env.VIETPULSE_MARKET_API_KEY || '').trim();

let manualSnapshot: MarketOverviewPayload | null = null;
let manualSnapshotUpdatedAt: string | null = null;
let cachedUpstreamPayload: MarketOverviewPayload | null = null;
let lastUpstreamFetchedAt: string | null = null;
let lastUpstreamError: string | null = null;

function normalizeOverviewPayload(raw: Partial<MarketOverviewPayload>): MarketOverviewPayload {
  const base = createEmptyOverviewPayload();
  const supportedIndices = (Array.isArray(raw.indices) ? raw.indices : [])
    .filter(item => ['VNINDEX', 'HSX', 'HNX', 'UPCOM'].includes(item.id));
  const charts = raw.charts ?? base.charts;

  // Enrich MA20 if upstream trading values omit precomputed MA20
  const rawTrading = charts.marketTradingValue ?? [];
  const computedMa = computeMovingAverage(
    rawTrading.map((item) => item.tradingValueBillion),
    20,
  );
  const normalizedTrading = rawTrading.map((item, idx) => ({
    date: item.date,
    tradingValueBillion: item.tradingValueBillion,
    ma20Billion:
      item.ma20Billion !== undefined && item.ma20Billion !== null
        ? item.ma20Billion
        : computedMa[idx] ?? null,
  }));

  // Derive regime history if omitted but indexVsBreadth exists
  const rawBreadth = charts.indexVsBreadth ?? [];
  const normalizedRegime = charts.regimeHistory ?? [];

  return {
    lastUpdated: raw.lastUpdated ?? null,
    sessionStatus: raw.sessionStatus ?? null,
    indices:
      supportedIndices.length > 0 ? supportedIndices : base.indices,
    marketStatus: raw.marketStatus ?? null,
    liquidity: raw.liquidity ?? null,
    charts: {
      indexVsBreadth: rawBreadth,
      equalWeightVsIndex: charts.equalWeightVsIndex ?? [],
      cumulativeAdLine: charts.cumulativeAdLine ?? [],
      upDownTradingValue: charts.upDownTradingValue ?? [],
      marketTradingValue: normalizedTrading,
      liquidityVsBreadth: charts.liquidityVsBreadth ?? [],
      regimeHistory: normalizedRegime,
    },
    heatmap: Array.isArray(raw.heatmap) ? raw.heatmap : [],
    stocks: Array.isArray(raw.stocks) ? raw.stocks : [],
    sectors: Array.isArray(raw.sectors) ? raw.sectors : [],
    sectorHistory: Array.isArray(raw.sectorHistory) ? raw.sectorHistory : [],
    news: Array.isArray(raw.news) ? raw.news : [],
    commentary: raw.commentary ?? null,
    metadata: raw.metadata,
    methodology: raw.methodology,
  };
}

async function fetchUpstreamMarketData(forceRefresh = false): Promise<MarketOverviewPayload | null> {
  if (!UPSTREAM_URL) {
    return null;
  }
  if (!forceRefresh && cachedUpstreamPayload) {
    return cachedUpstreamPayload;
  }

  try {
    const headers: Record<string, string> = {
      Accept: 'application/json',
    };
    if (UPSTREAM_KEY) {
      headers.Authorization = `Bearer ${UPSTREAM_KEY}`;
    }

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 8000);

    const response = await fetch(UPSTREAM_URL, {
      headers,
      signal: controller.signal,
    });
    clearTimeout(timeoutId);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status} từ nguồn dữ liệu thị trường`);
    }

    const json = (await response.json()) as Partial<MarketOverviewPayload>;
    const normalized = normalizeOverviewPayload(json);
    cachedUpstreamPayload = normalized;
    lastUpstreamFetchedAt = new Date().toISOString();
    lastUpstreamError = null;
    return normalized;
  } catch (err) {
    lastUpstreamError =
      err instanceof Error ? err.message : 'Không thể kết nối nguồn dữ liệu thị trường.';
    return null;
  }
}

async function resolveActiveMarketData(
  forceRefresh = false,
  board = 'HOSE',
  date?: string,
): Promise<{ payload: MarketOverviewPayload | null; source: DataSourceStatus }> {
  if (manualSnapshot) {
    return {
      payload: manualSnapshot,
      source: {
        connected: true,
        mode: 'manual_snapshot',
        sourceLabel: 'Dữ liệu thực tế đã nạp qua API (/api/market/snapshot)',
        lastFetchedAt: manualSnapshotUpdatedAt,
        errorMessage: null,
      },
    };
  }

  if (UPSTREAM_URL) {
    const upstream = await fetchUpstreamMarketData(forceRefresh);
    return {
      payload: upstream,
      source: {
        connected: Boolean(upstream),
        mode: 'upstream_api',
        sourceLabel: 'Nguồn API thị trường cấu hình ở máy chủ',
        lastFetchedAt: lastUpstreamFetchedAt,
        errorMessage: lastUpstreamError,
      },
    };
  }

  try {
    const payload = await localData('eod', board, date, forceRefresh);
    return { payload, source: { connected: true, mode: 'local_repository',
      sourceLabel: 'SSI EOD · dữ liệu lịch sử trong dự án', lastFetchedAt: new Date().toISOString(), errorMessage: null } };
  } catch (error) {
    return { payload: null, source: { connected: false, mode: 'local_repository',
      sourceLabel: 'Dữ liệu cục bộ', lastFetchedAt: null,
      errorMessage: error instanceof Error ? error.message.split('\n')[0] : 'Không đọc được dữ liệu dự án.' } };
  }
}

async function startServer() {
  let closeDevelopmentServer: (() => Promise<void>) | undefined;
  const app = express();
  app.get('/api/market/sync-status', (_req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    res.json(syncStatus(path.resolve(__dirname, '..')));
  });
  app.post('/api/market/cloud-sync', async (_req, res) => {
    res.setHeader('Cache-Control', 'no-store');
    const syncRes = await syncCloudReleasesIfDue(true);
    res.json({
      cloudSync: syncRes,
      syncStatus: syncStatus(path.resolve(__dirname, '..')),
    });
  });
  app.use(express.json({ limit: '5mb' }));
  app.use('/api', (_req, res, next) => { res.setHeader('Cache-Control', 'no-store'); next(); });
  app.get('/api/market/regime/explain',async(req,res)=>{
    try{res.json({status:'available',data:await regimeExplainability(req.query)});}
    catch(error){res.status(error instanceof ExplainabilityInputError?400:503).json({status:'error',data:null,
      message:error instanceof ExplainabilityInputError?error.message:'Không đọc được bằng chứng cho phiên xác nhận đã chọn. Ngày xem trước không có nhãn xác nhận.'});}
  });
  app.get('/api/market/regime/cases',async(_req,res)=>{
    try{res.json({status:'available',data:await regimeExplainability({},true)});}
    catch{res.status(503).json({status:'error',data:null,message:'Chưa xác minh được bộ trường hợp từ dữ liệu xác nhận hiện tại.'});}
  });

  app.get('/api/market/preview', async (req, res) => {
    const board = req.query.board ?? 'HOSE';
    const date = req.query.date;
    if (typeof board !== 'string' || !['HOSE', 'HNX', 'UPCOM', 'ALL'].includes(board)
      || (date !== undefined && (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)))) {
      return res.status(400).json({ status: 'error', data: null, message: 'Sàn hoặc ngày xem trước không hợp lệ.' });
    }
    try {
      const data = await localData('eod', board, date as string | undefined, req.query.refresh === 'true', true);
      res.json({ status: 'available', data, source: { connected: true, mode: 'local_repository',
        sourceLabel: 'XEM TRƯỚC · SSI EOD chưa xác nhận', lastFetchedAt: new Date().toISOString(), errorMessage: null } });
    } catch {
      res.status(503).json({ status: 'error', data: null, message: 'Chưa có bản xem trước hợp lệ. Dữ liệu đã xác nhận vẫn được giữ nguyên.' });
    }
  });

  app.get('/api/market/provisional', async (req, res) => {
    const board = req.query.board ?? 'HOSE';
    const date = req.query.date;
    if (typeof board !== 'string' || !['HOSE', 'HNX', 'UPCOM', 'ALL'].includes(board)
      || (date !== undefined && (typeof date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(date)))) {
      return res.status(400).json({ status: 'error', data: null, message: 'Sàn hoặc ngày dữ liệu sơ bộ không hợp lệ.' });
    }
    try {
      if (req.query.refresh === 'true') {
        await syncCloudReleasesIfDue(true);
      }
      const data = await localData('provisional', board, date as string | undefined, req.query.refresh === 'true');
      res.json({
        status: 'available',
        data,
        source: {
          connected: true,
          mode: 'local_repository',
          sourceLabel: 'SƠ BỘ (PROVISIONAL) · SSI EOD tập quan sát hợp lệ',
          lastFetchedAt: new Date().toISOString(),
          errorMessage: data?.fallbackWarning || null,
        },
      });
    } catch {
      res.status(503).json({
        status: 'unavailable',
        data: null,
        message: 'Chưa có bản công bố Sơ bộ (Provisional) hợp lệ. Kênh Lịch sử đã xác nhận vẫn giữ nguyên.',
        source: {
          connected: false,
          mode: 'local_repository',
          sourceLabel: 'Kênh Sơ bộ (Provisional)',
          lastFetchedAt: null,
          errorMessage: 'Chưa công bố hoặc không đọc được Provisional release.',
        },
      });
    }
  });

  for (const kind of ['catalog', 'history']) app.get(`/api/market/technical/${kind}`, async (req, res) => {
    try {
      res.json({ status: 'available', data: await technicalData(req.query, kind === 'catalog') });
    } catch (error) {
      res.status(error instanceof TechnicalInputError ? 400 : 503).json({ status: 'error', data: null,
        message: error instanceof TechnicalInputError ? error.message : 'Không đọc được OHLCV lịch sử trong dự án.' });
    }
  });

  app.get('/api/market/intraday', async (req, res) => {
    try {
      res.json({ status: 'available', data: await localData('intraday', 'HOSE', req.query.date ? String(req.query.date) : undefined) });
    } catch {
      res.status(503).json({ status: 'error', data: null, message: 'Không đọc được dữ liệu SSI WebSocket cho ngày đã chọn.' });
    }
  });

  app.get('/api/market/health', async (_req, res) => {
    const { payload, source } = await resolveActiveMarketData(false);
    res.json({
      ok: true,
      hasData: Boolean(payload),
      source,
    });
  });

  app.get('/api/market/overview', async (req, res) => {
    const forceRefresh = req.query.refresh === 'true';
    const { payload, source } = await resolveActiveMarketData(forceRefresh, String(req.query.board || 'HOSE'), req.query.date ? String(req.query.date) : undefined);

    if (!payload) {
      const emptyResponse: MarketApiResponse<MarketOverviewPayload> = {
        status: source.errorMessage ? 'error' : 'unavailable',
        source,
        data: null,
        message:
          source.errorMessage ||
          'Chưa có dữ liệu thị trường thực tế. Vui lòng kết nối nguồn API hoặc nạp dữ liệu hợp lệ.',
      };
      return res.json(emptyResponse);
    }

    const okResponse: MarketApiResponse<MarketOverviewPayload> = {
      status: 'available',
      source,
      data: payload,
    };
    return res.json(okResponse);
  });

  app.get('/api/market/stocks', async (req, res) => {
    const query = String(req.query.q || '').trim().toLowerCase();
    const exchange = String(req.query.exchange || '').trim().toUpperCase();
    const scope = String(req.query.board || (exchange === 'HSX' || exchange === 'HOSE' ? 'HOSE' : ['HNX', 'UPCOM'].includes(exchange) ? exchange : 'ALL'));
    const { payload, source } = await resolveActiveMarketData(false, scope, req.query.date ? String(req.query.date) : undefined);

    if (!payload) {
      return res.json({
        status: 'unavailable',
        source,
        data: [],
        message: 'Chưa có dữ liệu cổ phiếu thực tế.',
      });
    }

    let items = payload.stocks;
    if (exchange && exchange !== 'ALL') {
      items = items.filter((item) => item.exchange === (exchange === 'HOSE' ? 'HSX' : exchange));
    }
    if (query) {
      items = items.filter(
        (item) =>
          item.symbol.toLowerCase().includes(query) ||
          item.companyName.toLowerCase().includes(query) ||
          item.sector.toLowerCase().includes(query),
      );
    }

    return res.json({
      status: 'available',
      source,
      data: items,
    });
  });

  app.get('/api/market/sectors', async (req, res) => {
    const { payload, source } = await resolveActiveMarketData(false, String(req.query.board || 'ALL'), req.query.date ? String(req.query.date) : undefined);
    if (!payload) {
      return res.json({
        status: 'unavailable',
        source,
        data: { sectors: [], heatmap: [] },
        message: 'Chưa có dữ liệu ngành và dòng tiền thực tế.',
      });
    }

    return res.json({
      status: 'available',
      source,
      data: {
        sectors: payload.sectors,
        heatmap: payload.heatmap,
      },
    });
  });

  app.get('/api/market/news', async (req, res) => {
    try {
      const news = await localData('news', 'HOSE', req.query.date ? String(req.query.date) : undefined);
      const category = String(req.query.category || '').trim();
      const symbol = String(req.query.symbol || '').trim().toUpperCase();
      let items = news.items;
      if (category && category !== 'Tất cả') items = items.filter((item: any) => item.category === category);
      if (symbol) items = items.filter((item: any) => item.symbols.includes(symbol));
      res.json({ status: items.length ? 'available' : 'unavailable', data: items,
        metadata: { ...news.metadata, autoCollectEnabled: process.env.VIETPULSE_NEWS_AUTOCOLLECT !== 'false' },
        source: { mode: 'rss_cache', sourceLabel: 'CafeF / Vietstock RSS · kho tin đã lưu', connected: news.items.length > 0 },
      });
    } catch {
      res.status(503).json({ status: 'error', data: [], message: 'Không đọc được kho tin RSS; dữ liệu thị trường vẫn độc lập.' });
    }
  });

  app.post('/api/market/snapshot', (req, res) => {
    const body = req.body as Partial<MarketOverviewPayload> | null;
    if (!body || typeof body !== 'object') {
      return res.status(400).json({
        status: 'error',
        message: 'Dữ liệu gửi lên không đúng định dạng JSON MarketOverviewPayload.',
      });
    }

    const hasRecognizedField =
      Array.isArray(body.indices) ||
      Array.isArray(body.stocks) ||
      Array.isArray(body.heatmap) ||
      Array.isArray(body.sectors) ||
      Array.isArray(body.news) ||
      Boolean(body.charts);

    if (!hasRecognizedField) {
      return res.status(400).json({
        status: 'error',
        message:
          'Payload không chứa trường dữ liệu thị trường hợp lệ (indices, stocks, charts, heatmap, sectors hoặc news).',
      });
    }

    manualSnapshot = normalizeOverviewPayload(body);
    manualSnapshotUpdatedAt = new Date().toISOString();

    return res.json({
      status: 'available',
      message: 'Đã tiếp nhận và chuẩn hóa dữ liệu thị trường thành công.',
      data: manualSnapshot,
    });
  });

  app.delete('/api/market/snapshot', (_req, res) => {
    manualSnapshot = null;
    manualSnapshotUpdatedAt = null;
    return res.json({
      status: 'unavailable',
      message: 'Đã bỏ snapshot thủ công. Tiếp tục dùng dữ liệu dự án hoặc API được cấu hình.',
    });
  });

  const server = http.createServer(app);

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: {
        middlewareMode: true,
        ws: process.env.DISABLE_HMR === 'true' ? false : { server },
      },
      appType: 'spa',
    });
    closeDevelopmentServer = () => vite.close();
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      const indexFile = path.join(distDir, 'index.html');
      if (fs.existsSync(indexFile)) {
        res.sendFile(indexFile);
      } else {
        res.status(404).send('Build not found. Run npm run build first.');
      }
    });
  }

  server.listen(PORT, '127.0.0.1', () => {
    console.log(`VietPulse server listening on http://127.0.0.1:${PORT}`);
    if (process.env.VIETPULSE_NEWS_AUTOCOLLECT !== 'false') {
      void collectNewsIfDue();
      const timer = setInterval(() => void collectNewsIfDue(), 15 * 60 * 1000);
      timer.unref();
      server.once('close', () => clearInterval(timer));
    }
    if (process.env.VIETPULSE_CLOUD_AUTOSYNC !== 'false') {
      void syncCloudReleasesIfDue();
      const cloudTimer = setInterval(() => void syncCloudReleasesIfDue(), 2 * 60 * 1000);
      cloudTimer.unref();
      server.once('close', () => clearInterval(cloudTimer));
    }
  });
  server.on('error', async (error: NodeJS.ErrnoException) => {
    if (error.code === 'EADDRINUSE') {
      console.error(`Cổng 127.0.0.1:${PORT} đang được sử dụng. Dừng server cũ bằng Ctrl+C trong cửa sổ đã mở server, hoặc chọn cổng khác:`);
      console.error(`npm.cmd run dev -- --port ${PORT < 65535 ? PORT + 1 : 3001}`);
    } else {
      console.error(`Không thể mở dashboard: ${error.message}`);
    }
    process.exitCode = 1;
    await closeDevelopmentServer?.();
  });
}

startServer();
