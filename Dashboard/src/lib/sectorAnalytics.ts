/**
 * Pure helpers for the "Ngành & Dòng tiền" page.
 *
 * Every figure is derived from matched trading value, official return_pct and the legacy SSI ICB
 * (10 industries). Up/down value groups stocks by the sign of their return; it describes where
 * turnover happened and is NOT net money flow into or out of a sector. Missing inputs stay null.
 */
import type {
  MarketChartsCollection,
  SectorHistoryPoint,
  StockQuoteItem,
} from '../types/market';

export type SectorPeriod = 'day' | 'week' | 'month';
export type SectorConsensus = 'up' | 'down' | 'mixed' | 'unknown';

export const PERIOD_SESSIONS: Record<SectorPeriod, number> = { day: 1, week: 5, month: 20 };
export const PERIOD_LABEL: Record<SectorPeriod, string> = {
  day: 'phiên đang chọn',
  week: '5 phiên gần nhất',
  month: '20 phiên gần nhất',
};
export const BASELINE_SESSIONS = 20;

export const CONSENSUS_META: Record<SectorConsensus, { label: string; color: string; bg: string }> = {
  up: { label: 'Đồng thuận tăng', color: '#15803D', bg: '#ECFDF3' },
  down: { label: 'Đồng thuận giảm', color: '#B91C1C', bg: '#FEF2F2' },
  mixed: { label: 'Phân hóa', color: '#B45309', bg: '#FFFBEB' },
  unknown: { label: 'Chưa đủ dữ liệu', color: '#6B5653', bg: '#F6EFE7' },
};

const SECTOR_COLORS: Record<string, string> = {
  'Tài chính': '#B91C1C',
  'Công nghiệp': '#2563EB',
  'Nguyên vật liệu': '#D97706',
  'Hàng tiêu dùng': '#7C3AED',
  'Dịch vụ tiêu dùng': '#DB2777',
  'Dầu khí': '#0F766E',
  'Tiện ích cộng đồng': '#65A30D',
  'Công nghệ thông tin': '#0891B2',
  'Y tế': '#E11D48',
  'Viễn thông': '#4F46E5',
  'Chưa xác định': '#A8A29E',
};
const FALLBACK_COLORS = ['#92400E', '#1E3A8A', '#9D174D', '#166534'];

export function sectorColor(sector: string): string {
  if (SECTOR_COLORS[sector]) return SECTOR_COLORS[sector];
  let hash = 0;
  for (const ch of sector) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return FALLBACK_COLORS[hash % FALLBACK_COLORS.length];
}

const isNum = (value: number | null | undefined): value is number =>
  typeof value === 'number' && Number.isFinite(value);

/** Sum that becomes null as soon as one input is missing (no zero-filling). */
function strictSum(values: Array<number | null | undefined>): number | null {
  if (values.length === 0) return null;
  let total = 0;
  for (const value of values) {
    if (!isNum(value)) return null;
    total += value;
  }
  return total;
}

/** Sum of the values that exist; null when none exist. Used only for fields labelled "observed". */
function observedSum(values: Array<number | null | undefined>): number | null {
  const present = values.filter(isNum);
  return present.length ? present.reduce((a, b) => a + b, 0) : null;
}

/** Compounded daily equal-weight returns (daily rebalanced). Null if any session is missing. */
export function compoundReturns(dailyPct: Array<number | null | undefined>): number | null {
  if (dailyPct.length === 0) return null;
  let growth = 1;
  for (const value of dailyPct) {
    if (!isNum(value)) return null;
    growth *= 1 + value / 100;
  }
  return (growth - 1) * 100;
}

export function sessionDates(history: SectorHistoryPoint[]): string[] {
  return Array.from(new Set(history.map((row) => row.date))).sort();
}

export function sectorNames(history: SectorHistoryPoint[]): string[] {
  return Array.from(new Set(history.map((row) => row.sector))).sort((a, b) => a.localeCompare(b, 'vi'));
}

function indexBy(history: SectorHistoryPoint[]) {
  const map = new Map<string, SectorHistoryPoint>();
  for (const row of history) map.set(`${row.date}|${row.sector}`, row);
  return map;
}

export interface SectorPeriodStat {
  sector: string;
  sessions: number;
  requestedSessions: number;
  returnPct: number | null;
  tradingValueBillion: number | null;
  sharePct: number | null;
  baselineSharePct: number | null;
  shareChangePp: number | null;
  stockCount: number;
  advancers: number;
  decliners: number;
  unchanged: number;
  unknownReturns: number;
  netBreadthPct: number | null;
  upValueBillion: number | null;
  downValueBillion: number | null;
  upValueSharePct: number | null;
  observedForeignNetBillion: number | null;
  foreignNetBillion: number | null;
  foreignCoveragePct: number | null;
  consensus: SectorConsensus;
}

/**
 * Consensus between price and participation:
 * EW return, net breadth and the up-value share must all point the same way.
 */
export function classifyConsensus(
  returnPct: number | null,
  netBreadthPct: number | null,
  upValueSharePct: number | null,
): SectorConsensus {
  if (!isNum(returnPct) || !isNum(netBreadthPct) || !isNum(upValueSharePct)) return 'unknown';
  if (returnPct > 0 && netBreadthPct > 0 && upValueSharePct >= 50) return 'up';
  if (returnPct < 0 && netBreadthPct < 0 && upValueSharePct < 50) return 'down';
  return 'mixed';
}

function shareOverDates(
  byKey: Map<string, SectorHistoryPoint>,
  sectors: string[],
  dates: string[],
  sector: string,
): number | null {
  if (dates.length === 0) return null;
  let sectorTotal = 0;
  let scopeTotal = 0;
  for (const date of dates) {
    for (const name of sectors) {
      const row = byKey.get(`${date}|${name}`);
      if (!row) continue;
      if (!isNum(row.tradingValueBillion)) return null;
      scopeTotal += row.tradingValueBillion;
      if (name === sector) sectorTotal += row.tradingValueBillion;
    }
  }
  return scopeTotal > 0 ? (sectorTotal / scopeTotal) * 100 : null;
}

export function computeSectorPeriodStats(
  history: SectorHistoryPoint[],
  period: SectorPeriod,
  baselineSessions = BASELINE_SESSIONS,
): SectorPeriodStat[] {
  const dates = sessionDates(history);
  if (dates.length === 0) return [];
  const requested = PERIOD_SESSIONS[period];
  const windowDates = dates.slice(-requested);
  const baselineDates = dates.slice(Math.max(0, dates.length - requested - baselineSessions), dates.length - requested);
  const sectors = sectorNames(history);
  const byKey = indexBy(history);
  const lastDate = dates[dates.length - 1];

  return sectors
    .filter((sector) => byKey.has(`${lastDate}|${sector}`))
    .map((sector) => {
      const rows = windowDates.map((date) => byKey.get(`${date}|${sector}`) ?? null);
      const present = rows.filter((row): row is SectorHistoryPoint => row !== null);
      const complete = present.length === windowDates.length && windowDates.length === requested;
      const advancers = present.reduce((a, r) => a + r.advancers, 0);
      const decliners = present.reduce((a, r) => a + r.decliners, 0);
      const unchanged = present.reduce((a, r) => a + r.unchanged, 0);
      const unknownReturns = present.reduce((a, r) => a + r.unknownReturns, 0);
      const validCount = advancers + decliners + unchanged;
      const returnPct = complete ? compoundReturns(present.map((r) => r.ewReturnPct)) : null;
      const netBreadthPct = validCount > 0 ? ((advancers - decliners) / validCount) * 100 : null;
      const upValueBillion = complete ? strictSum(present.map((r) => r.upValueBillion)) : null;
      const downValueBillion = complete ? strictSum(present.map((r) => r.downValueBillion)) : null;
      const upDownTotal = isNum(upValueBillion) && isNum(downValueBillion) ? upValueBillion + downValueBillion : null;
      const upValueSharePct = isNum(upDownTotal) && upDownTotal > 0 ? (upValueBillion! / upDownTotal) * 100 : null;
      const sharePct = complete ? shareOverDates(byKey, sectors, windowDates, sector) : null;
      const baselineSharePct = baselineDates.length === baselineSessions
        ? shareOverDates(byKey, sectors, baselineDates, sector)
        : null;
      const last = byKey.get(`${lastDate}|${sector}`)!;
      return {
        sector,
        sessions: present.length,
        requestedSessions: requested,
        returnPct,
        tradingValueBillion: complete ? strictSum(present.map((r) => r.tradingValueBillion)) : null,
        sharePct,
        baselineSharePct,
        shareChangePp: isNum(sharePct) && isNum(baselineSharePct) ? sharePct - baselineSharePct : null,
        stockCount: last.stockCount,
        advancers,
        decliners,
        unchanged,
        unknownReturns,
        netBreadthPct,
        upValueBillion,
        downValueBillion,
        upValueSharePct,
        observedForeignNetBillion: observedSum(present.map((r) => r.observedForeignNetBillion)),
        foreignNetBillion: complete ? strictSum(present.map((r) => r.foreignNetBillion)) : null,
        foreignCoveragePct: period === 'day' ? last.foreignCoveragePct : null,
        consensus: classifyConsensus(returnPct, netBreadthPct, upValueSharePct),
      };
    });
}

export function rankSectors(stats: SectorPeriodStat[], direction: 'top' | 'bottom', limit = 5) {
  const valid = stats.filter((s) => isNum(s.returnPct));
  const sorted = valid.sort((a, b) => (direction === 'top' ? b.returnPct! - a.returnPct! : a.returnPct! - b.returnPct!));
  return sorted
    .filter((s) => (direction === 'top' ? s.returnPct! > 0 : s.returnPct! < 0))
    .slice(0, limit);
}

export interface SectorSeries {
  sector: string;
  values: Array<number | null>;
}

/** Cumulative equal-weight return (%) per sector from the first displayed session. */
export function cumulativeSectorSeries(history: SectorHistoryPoint[], sessions: number) {
  const dates = sessionDates(history).slice(-sessions);
  const byKey = indexBy(history);
  const series: SectorSeries[] = sectorNames(history).map((sector) => {
    let growth = 1;
    let started = false;
    const values = dates.map((date) => {
      const value = byKey.get(`${date}|${sector}`)?.ewReturnPct;
      if (!isNum(value)) return null; // Gap: do not invent a return for the missing session.
      growth *= 1 + value / 100;
      started = true;
      return (growth - 1) * 100;
    });
    return { sector, values: started ? values : [] };
  });
  return { dates, series: series.filter((s) => s.values.length > 0) };
}

/** Daily turnover share (%) per sector. */
export function shareSeries(history: SectorHistoryPoint[], sessions: number) {
  const dates = sessionDates(history).slice(-sessions);
  const byKey = indexBy(history);
  const series = sectorNames(history).map((sector) => ({
    sector,
    values: dates.map((date) => byKey.get(`${date}|${sector}`)?.turnoverSharePct ?? null),
  }));
  return { dates, series };
}

export function sectorValueSeries(history: SectorHistoryPoint[], sector: string, sessions: number, maPeriod = 20) {
  const dates = sessionDates(history);
  const byKey = indexBy(history);
  const values = dates.map((date) => byKey.get(`${date}|${sector}`)?.tradingValueBillion ?? null);
  const ma = values.map((_, i) => {
    if (i + 1 < maPeriod) return null;
    const slice = values.slice(i + 1 - maPeriod, i + 1);
    const sum = strictSum(slice);
    return sum === null ? null : sum / maPeriod;
  });
  const start = Math.max(0, dates.length - sessions);
  return dates.slice(start).map((date, i) => ({
    date,
    valueBillion: values[start + i],
    ma20Billion: ma[start + i],
  }));
}

export interface MarketPeriodTotals {
  sessions: number;
  totalValueBillion: number | null;
  previousTotalValueBillion: number | null;
  totalChangePct: number | null;
  upValueBillion: number | null;
  downValueBillion: number | null;
  upSharePct: number | null;
  downSharePct: number | null;
}

/** Scope-level totals over the period, compared with the immediately preceding equal window. */
export function marketPeriodTotals(charts: MarketChartsCollection, period: SectorPeriod): MarketPeriodTotals {
  const n = PERIOD_SESSIONS[period];
  const trading = charts.marketTradingValue;
  const current = trading.slice(-n);
  const previous = trading.slice(-2 * n, -n);
  const totalValueBillion = current.length === n ? strictSum(current.map((r) => r.tradingValueBillion)) : null;
  const previousTotalValueBillion = previous.length === n ? strictSum(previous.map((r) => r.tradingValueBillion)) : null;
  const currentDates = new Set(current.map((r) => r.date));
  const updown = charts.upDownTradingValue.filter((r) => currentDates.has(r.date));
  const updownComplete = updown.length === n && current.length === n;
  const upValueBillion = updownComplete ? strictSum(updown.map((r) => r.upValueBillion)) : null;
  const downValueBillion = updownComplete ? strictSum(updown.map((r) => r.downValueBillion)) : null;
  const share = (value: number | null) =>
    isNum(value) && isNum(totalValueBillion) && totalValueBillion > 0 ? (value / totalValueBillion) * 100 : null;
  return {
    sessions: current.length,
    totalValueBillion,
    previousTotalValueBillion,
    totalChangePct:
      isNum(totalValueBillion) && isNum(previousTotalValueBillion) && previousTotalValueBillion > 0
        ? (totalValueBillion / previousTotalValueBillion - 1) * 100
        : null,
    upValueBillion,
    downValueBillion,
    upSharePct: share(upValueBillion),
    downSharePct: share(downValueBillion),
  };
}

export function turnoverTilt(totals: MarketPeriodTotals): { label: string; tone: 'up' | 'down' | 'neutral' | 'unknown' } {
  const { upValueBillion: up, downValueBillion: down } = totals;
  if (!isNum(up) || !isNum(down) || up + down <= 0) return { label: 'Chưa đủ dữ liệu', tone: 'unknown' };
  const upShare = (up / (up + down)) * 100;
  if (upShare >= 55) return { label: 'GTGD nghiêng về nhóm tăng', tone: 'up' };
  if (upShare <= 45) return { label: 'GTGD nghiêng về nhóm giảm', tone: 'down' };
  return { label: 'GTGD cân bằng tăng/giảm', tone: 'neutral' };
}

export interface SectorStockRow extends StockQuoteItem {
  sectorValueSharePct: number | null;
  /** Contribution to the sector equal-weight return, in percentage points (r_i / n_valid). */
  ewContributionPp: number | null;
}

export function sectorStockBreakdown(stocks: StockQuoteItem[], sector: string): SectorStockRow[] {
  const members = stocks.filter((s) => s.sector === sector);
  const validReturns = members.filter((s) => isNum(s.changePercent)).length;
  const valueTotal = strictSum(members.map((s) => s.tradingValueBillion));
  return members
    .map((s) => ({
      ...s,
      sectorValueSharePct:
        isNum(valueTotal) && valueTotal > 0 && isNum(s.tradingValueBillion)
          ? (s.tradingValueBillion / valueTotal) * 100
          : null,
      ewContributionPp: isNum(s.changePercent) && validReturns > 0 ? s.changePercent / validReturns : null,
    }))
    .sort((a, b) => (b.tradingValueBillion ?? 0) - (a.tradingValueBillion ?? 0));
}

/** Descriptive, rule-based summary. It never claims net inflow/outflow. */
export function buildSectorNarrative(stats: SectorPeriodStat[], period: SectorPeriod): string[] {
  const lines: string[] = [];
  const label = PERIOD_LABEL[period];
  const fmt = (v: number, d = 2) => `${v > 0 ? '+' : ''}${v.toFixed(d).replace('.', ',')}`;
  const ranked = stats.filter((s) => isNum(s.returnPct)).sort((a, b) => b.returnPct! - a.returnPct!);
  if (ranked.length) {
    const best = ranked[0];
    const worst = ranked[ranked.length - 1];
    lines.push(
      `Trong ${label}, ${best.sector} dẫn đầu với lợi suất EW ${fmt(best.returnPct!)}%; ` +
        `${worst.sector} yếu nhất (${fmt(worst.returnPct!)}%).`,
    );
  }
  const byShare = stats.filter((s) => isNum(s.sharePct)).sort((a, b) => b.sharePct! - a.sharePct!);
  if (byShare.length) {
    const top = byShare.slice(0, 2).map((s) => `${s.sector} (${s.sharePct!.toFixed(1).replace('.', ',')}%)`);
    lines.push(`Thanh khoản tập trung ở ${top.join(' và ')} tổng giá trị khớp lệnh.`);
  }
  const byChange = stats.filter((s) => isNum(s.shareChangePp)).sort((a, b) => b.shareChangePp! - a.shareChangePp!);
  if (byChange.length && byChange[0].shareChangePp! > 0) {
    lines.push(
      `${byChange[0].sector} tăng tỷ trọng giao dịch mạnh nhất (${fmt(byChange[0].shareChangePp!, 1)} điểm % so với TB ${BASELINE_SESSIONS} phiên trước).`,
    );
  }
  const known = stats.filter((s) => s.consensus !== 'unknown');
  if (known.length) {
    const up = known.filter((s) => s.consensus === 'up').length;
    const down = known.filter((s) => s.consensus === 'down').length;
    lines.push(
      `${up}/${known.length} ngành đồng thuận tăng và ${down}/${known.length} ngành đồng thuận giảm giữa giá, độ rộng và GTGD; số còn lại phân hóa.`,
    );
  }
  return lines;
}

export interface TreemapRect<T> {
  item: T;
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Squarified treemap layout (Bruls et al.). Items with non-positive weight are skipped. */
export function squarify<T>(items: Array<{ item: T; weight: number }>, width: number, height: number): TreemapRect<T>[] {
  const data = items.filter((d) => d.weight > 0).sort((a, b) => b.weight - a.weight);
  const total = data.reduce((a, d) => a + d.weight, 0);
  if (!total || width <= 0 || height <= 0) return [];
  const scale = (width * height) / total;
  const nodes = data.map((d) => ({ item: d.item, area: d.weight * scale }));
  const result: TreemapRect<T>[] = [];
  let x = 0;
  let y = 0;
  let w = width;
  let h = height;

  const worst = (row: typeof nodes, side: number) => {
    const sum = row.reduce((a, n) => a + n.area, 0);
    const max = Math.max(...row.map((n) => n.area));
    const min = Math.min(...row.map((n) => n.area));
    return Math.max((side * side * max) / (sum * sum), (sum * sum) / (side * side * min));
  };

  const layoutRow = (row: typeof nodes) => {
    const sum = row.reduce((a, n) => a + n.area, 0);
    if (w >= h) {
      const rowW = sum / h;
      let cy = y;
      for (const n of row) {
        const nh = n.area / rowW;
        result.push({ item: n.item, x, y: cy, w: rowW, h: nh });
        cy += nh;
      }
      x += rowW;
      w -= rowW;
    } else {
      const rowH = sum / w;
      let cx = x;
      for (const n of row) {
        const nw = n.area / rowH;
        result.push({ item: n.item, x: cx, y, w: nw, h: rowH });
        cx += nw;
      }
      y += rowH;
      h -= rowH;
    }
  };

  let row: typeof nodes = [];
  for (const node of nodes) {
    const side = Math.min(w, h);
    if (row.length === 0 || worst([...row, node], side) <= worst(row, side)) {
      row.push(node);
    } else {
      layoutRow(row);
      row = [node];
    }
  }
  if (row.length) layoutRow(row);
  return result;
}
