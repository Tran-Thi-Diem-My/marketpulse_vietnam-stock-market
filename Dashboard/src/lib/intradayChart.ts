export const INTRADAY_GAP_MS = 5 * 60 * 1000;

export type IntradaySelection = { index: number } | { gap: [number, number] };

/** Sorted receive times; select an actual observation, never interpolate a price. */
export function selectIntradayPoint(times: number[], target: number): IntradaySelection | null {
  if (!times.length || !Number.isFinite(target)) return null;
  let low = 0;
  let high = times.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (times[middle] <= target) low = middle + 1;
    else high = middle;
  }
  if (low === 0) return { index: 0 };
  if (low === times.length) return { index: times.length - 1 };
  const previous = low - 1;
  if (times[previous] === target) return { index: previous };
  if (times[low] - times[previous] > INTRADAY_GAP_MS) {
    // SVG scaling can introduce a sub-millisecond error at an observed boundary.
    if (target - times[previous] <= 1) return { index: previous };
    if (times[low] - target <= 1) return { index: low };
    return { gap: [previous, low] };
  }
  return { index: target - times[previous] <= times[low] - target ? previous : low };
}
