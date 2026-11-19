import type { TechnicalBar } from '../types/technical';

export function linePath(bars: TechnicalBar[], field: keyof TechnicalBar, x: (i: number) => number, y: (value: number) => number) {
  let drawing = false;
  return bars.map((bar, i) => {
    const value = bar[field];
    if (typeof value !== 'number' || !Number.isFinite(value)) { drawing = false; return ''; }
    const prefix = drawing ? 'L' : 'M';
    drawing = true;
    return `${prefix}${x(i).toFixed(2)},${y(value).toFixed(2)}`;
  }).join(' ');
}

export function chartBounds(values: Array<number | null>, includeZero = false): [number, number] {
  const finite = values.filter((v): v is number => v !== null && Number.isFinite(v));
  if (!finite.length) return [0, 1];
  const low = Math.min(...finite, ...(includeZero ? [0] : []));
  const high = Math.max(...finite, ...(includeZero ? [0] : []));
  const padding = Math.max((high - low) * .08, Math.abs(high) * .002, .01);
  return [low - padding, high + padding];
}

export function rangeWindow(bars: TechnicalBar[], months: number | null): [number, number] {
  if (!bars.length) return [0, 0];
  if (months === null) return [0, bars.length];
  const last = new Date(`${bars.at(-1)!.date}T00:00:00Z`);
  const day = last.getUTCDate();
  last.setUTCDate(1);
  last.setUTCMonth(last.getUTCMonth() - months);
  const days = new Date(Date.UTC(last.getUTCFullYear(), last.getUTCMonth() + 1, 0)).getUTCDate();
  last.setUTCDate(Math.min(day, days));
  const cutoff = last.toISOString().slice(0, 10);
  const start = bars.findIndex(b => b.date >= cutoff);
  return [Math.max(0, start), bars.length];
}

export function technicalCsv(bars: TechnicalBar[]) {
  const fields: Array<keyof TechnicalBar> = ['date', 'valid', 'reason', 'open', 'high', 'low', 'close', 'volume',
    'ma20', 'ma50', 'ma200', 'bbUpper', 'bbMiddle', 'bbLower', 'volumeMa20', 'rsi14', 'macd', 'macdSignal', 'macdHistogram', 'atr14'];
  const escape = (value: unknown) => `"${String(value ?? '').replaceAll('"', '""')}"`;
  return '\uFEFF' + fields.join(',') + '\r\n' + bars.map(bar => fields.map(field => escape(bar[field])).join(',')).join('\r\n');
}
