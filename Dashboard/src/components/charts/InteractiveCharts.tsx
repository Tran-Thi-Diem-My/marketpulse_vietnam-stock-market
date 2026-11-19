import React, { useState } from 'react';
import {
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
  REGIME_META,
} from '../../lib/financialLogic';
import type {
  AdLinePoint,
  EqualWeightPoint,
  IndexBreadthPoint,
  LiquidityBreadthPoint,
  MarketRegimeType,
  RegimeDayPoint,
  TradingValueMaPoint,
  UpDownValuePoint,
} from '../../types/market';
import { ChartSkeleton, EmptyDataState } from '../ui/CardShell';

interface TooltipBoxProps {
  xPercent: number;
  title: string;
  rows: Array<{ label: string; value: string; color?: string }>;
}

const ChartTooltipBox: React.FC<TooltipBoxProps> = ({ xPercent, title, rows }) => {
  const alignRight = xPercent > 62;
  return (
    <div
      className="pointer-events-none absolute top-2 z-20 min-w-[168px] rounded-xl bg-[#2A1817]/95 text-[#FBF8F4] px-3 py-2 text-[11.5px] shadow-lg border border-[#4E2E2B]"
      style={{
        left: alignRight ? undefined : `calc(${Math.min(xPercent + 2, 72)}%)`,
        right: alignRight ? `calc(${Math.max(100 - xPercent + 2, 4)}%)` : undefined,
      }}
    >
      <p className="font-mono font-bold text-[#F6D365] mb-1">{title}</p>
      <div className="space-y-0.5">
        {rows.map((row) => (
          <div key={row.label} className="flex items-center justify-between gap-3">
            <span className="text-[#E7D8D3] flex items-center gap-1.5">
              {row.color && (
                <span
                  className="w-2 h-2 rounded-full shrink-0"
                  style={{ backgroundColor: row.color }}
                />
              )}
              {row.label}
            </span>
            <span className="font-mono tabular-nums font-semibold text-white">
              {row.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};

function getTickIndices(length: number, maxTicks = 5): number[] {
  if (length <= 0) return [];
  if (length <= maxTicks) return Array.from({ length }, (_, i) => i);
  const step = (length - 1) / (maxTicks - 1);
  return Array.from({ length: maxTicks }, (_, i) => Math.round(i * step));
}

function niceDomain(minVal: number, maxVal: number): [number, number] {
  if (minVal === maxVal) {
    return [minVal - 1, maxVal + 1];
  }
  const pad = (maxVal - minVal) * 0.1;
  return [minVal - pad, maxVal + pad];
}

// ---------------------------------------------------------------------------
// 1. VN-Index và Net Breadth (Line + Positive/Negative Bar)
// ---------------------------------------------------------------------------
export const IndexVsBreadthChart: React.FC<{
  data: IndexBreadthPoint[];
  isLoading: boolean;
  indexLabel?: string;
}> = ({ data, isLoading, indexLabel = 'VN-Index' }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[210px]" />;
  if (!data || data.length === 0) return <EmptyDataState />;

  const W = 520;
  const H = 200;
  const pad = { top: 14, right: 42, bottom: 26, left: 46 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const [idxMin, idxMax] = niceDomain(
    Math.min(...data.map((d) => d.vnIndex)),
    Math.max(...data.map((d) => d.vnIndex)),
  );
  const breadthAbs = Math.max(100, ...data.map((d) => Math.abs(d.netBreadth)));
  const bMin = -breadthAbs * 1.1;
  const bMax = breadthAbs * 1.1;

  const xAt = (i: number) =>
    pad.left + ((i + 0.5) / data.length) * plotW;
  const yIdx = (v: number) =>
    pad.top + plotH - ((v - idxMin) / (idxMax - idxMin)) * plotH;
  const yBreadth = (v: number) =>
    pad.top + plotH - ((v - bMin) / (bMax - bMin)) * plotH;

  const zeroY = yBreadth(0);
  const barW = Math.max(4, Math.min(14, (plotW / data.length) * 0.62));
  const linePoints = data.map((d, i) => `${xAt(i).toFixed(1)},${yIdx(d.vnIndex).toFixed(1)}`).join(' ');
  const xTicks = getTickIndices(data.length, 6);

  const activePoint = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative">
      <div className="flex items-center justify-center gap-5 text-[11.5px] font-medium text-[#6B5653] mb-1.5">
        <span className="flex items-center gap-1.5">
          <span className="w-3.5 h-0.5 rounded bg-[#C81E2B]" />
          {indexLabel} (điểm, trái)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#FCD34D]" />
          Net Breadth (%, phải)
        </span>
      </div>

      <div className="relative">
        {activePoint && hoverIdx !== null && (
          <ChartTooltipBox
            xPercent={(hoverIdx / Math.max(1, data.length - 1)) * 100}
            title={activePoint.date}
            rows={[
              { label: indexLabel, value: formatVnNumber(activePoint.vnIndex, 2), color: '#C81E2B' },
              {
                label: 'Net Breadth',
                value: `${formatVnNumber(activePoint.netBreadth)}%`,
                color: activePoint.netBreadth >= 0 ? '#FBBF24' : '#F87171',
              },
            ]}
          />
        )}

        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full h-[195px] overflow-visible"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const y = pad.top + t * plotH;
            const leftVal = idxMax - t * (idxMax - idxMin);
            const rightVal = bMax - t * (bMax - bMin);
            return (
              <g key={t}>
                <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" strokeWidth="1" />
                <text x={pad.left - 6} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                  {formatVnInteger(leftVal)}
                </text>
                <text x={W - pad.right + 6} y={y + 3} textAnchor="start" className="fill-[#7D6864] text-[10px] font-mono">
                  {formatVnInteger(rightVal)}
                </text>
              </g>
            );
          })}

          <line x1={pad.left} x2={W - pad.right} y1={zeroY} y2={zeroY} stroke="#DFD2C5" strokeDasharray="3 3" />

          {data.map((d, i) => {
            const bx = xAt(i) - barW / 2;
            const by = yBreadth(d.netBreadth);
            const h = Math.abs(zeroY - by);
            const topY = Math.min(zeroY, by);
            return (
              <rect
                key={d.date}
                x={bx}
                y={topY}
                width={barW}
                height={Math.max(1.5, h)}
                rx="1.5"
                fill={d.netBreadth >= 0 ? '#FCD34D' : '#F28B82'}
                opacity={hoverIdx === null || hoverIdx === i ? 0.92 : 0.45}
              />
            );
          })}

          <polyline
            fill="none"
            stroke="#C81E2B"
            strokeWidth="2.2"
            strokeLinejoin="round"
            strokeLinecap="round"
            points={linePoints}
          />

          {hoverIdx !== null && (
            <>
              <line
                x1={xAt(hoverIdx)}
                x2={xAt(hoverIdx)}
                y1={pad.top}
                y2={pad.top + plotH}
                stroke="#9E1A1E"
                strokeDasharray="3 3"
                strokeOpacity="0.45"
              />
              <circle
                cx={xAt(hoverIdx)}
                cy={yIdx(data[hoverIdx].vnIndex)}
                r="4"
                fill="#FFFFFF"
                stroke="#C81E2B"
                strokeWidth="2"
              />
            </>
          )}

          {xTicks.map((idx) => (
            <text
              key={idx}
              x={xAt(idx)}
              y={H - 6}
              textAnchor="middle"
              className="fill-[#7D6864] text-[10px] font-mono"
            >
              {data[idx].date}
            </text>
          ))}

          {/* Invisible hover columns */}
          {data.map((d, i) => (
            <rect
              key={`hit-${d.date}`}
              x={pad.left + (i / data.length) * plotW}
              y={pad.top}
              width={plotW / data.length}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          ))}
        </svg>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// 2. Equal-Weighted Return vs. VN-Index
// ---------------------------------------------------------------------------
export const EqualWeightVsIndexChart: React.FC<{
  data: EqualWeightPoint[];
  isLoading: boolean;
  indexLabel?: string;
}> = ({ data, isLoading, indexLabel = 'VN-Index' }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[210px]" />;
  if (!data || data.length === 0) return <EmptyDataState />;

  const W = 520;
  const H = 200;
  const pad = { top: 14, right: 56, bottom: 26, left: 40 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const allVals = data.flatMap((d) => [d.vnIndexReturnPct, d.equalWeightReturnPct]);
  const [yMin, yMax] = niceDomain(Math.min(...allVals, 0), Math.max(...allVals, 0));

  const xAt = (i: number) =>
    pad.left + (data.length > 1 ? (i / (data.length - 1)) * plotW : plotW / 2);
  const yAt = (v: number) =>
    pad.top + plotH - ((v - yMin) / (yMax - yMin)) * plotH;

  const vnPoints = data.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.vnIndexReturnPct).toFixed(1)}`).join(' ');
  const ewPoints = data.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.equalWeightReturnPct).toFixed(1)}`).join(' ');
  const last = data[data.length - 1];
  const xTicks = getTickIndices(data.length, 6);
  const activePoint = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative">
      <div className="flex items-center justify-center gap-5 text-[11.5px] font-medium text-[#6B5653] mb-1.5">
        <span className="flex items-center gap-1.5">
          <span className="w-3.5 h-0.5 rounded bg-[#C81E2B]" />
          {indexLabel}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-3.5 h-0.5 rounded bg-[#D99B16]" />
          Equal-Weighted Return
        </span>
      </div>

      <div className="relative">
        {activePoint && hoverIdx !== null && (
          <ChartTooltipBox
            xPercent={(hoverIdx / Math.max(1, data.length - 1)) * 100}
            title={activePoint.date}
            rows={[
              {
                label: 'Equal-Weight',
                value: formatSignedPercent(activePoint.equalWeightReturnPct),
                color: '#D99B16',
              },
              {
                label: indexLabel,
                value: formatSignedPercent(activePoint.vnIndexReturnPct),
                color: '#C81E2B',
              },
            ]}
          />
        )}

        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="w-full h-[195px] overflow-visible"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const y = pad.top + t * plotH;
            const val = yMax - t * (yMax - yMin);
            return (
              <g key={t}>
                <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" strokeWidth="1" />
                <text x={pad.left - 6} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                  {val.toFixed(1)}%
                </text>
              </g>
            );
          })}

          <line
            x1={pad.left}
            x2={W - pad.right}
            y1={yAt(0)}
            y2={yAt(0)}
            stroke="#DFD2C5"
            strokeDasharray="3 3"
          />

          <polyline fill="none" stroke="#D99B16" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={ewPoints} />
          <polyline fill="none" stroke="#C81E2B" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={vnPoints} />

          {/* End-of-line labels */}
          <g transform={`translate(${W - pad.right + 4}, ${yAt(last.equalWeightReturnPct) - 9})`}>
            <rect width="48" height="18" rx="4" fill="#FDE68A" />
            <text x="24" y="12.5" textAnchor="middle" className="fill-[#78350F] text-[9.5px] font-mono font-bold">
              {formatSignedPercent(last.equalWeightReturnPct)}
            </text>
          </g>
          <g transform={`translate(${W - pad.right + 4}, ${yAt(last.vnIndexReturnPct) - 9})`}>
            <rect width="48" height="18" rx="4" fill="#F26B6B" />
            <text x="24" y="12.5" textAnchor="middle" className="fill-white text-[9.5px] font-mono font-bold">
              {formatSignedPercent(last.vnIndexReturnPct)}
            </text>
          </g>

          {hoverIdx !== null && (
            <>
              <line
                x1={xAt(hoverIdx)}
                x2={xAt(hoverIdx)}
                y1={pad.top}
                y2={pad.top + plotH}
                stroke="#9E1A1E"
                strokeDasharray="3 3"
                strokeOpacity="0.4"
              />
              <circle cx={xAt(hoverIdx)} cy={yAt(data[hoverIdx].equalWeightReturnPct)} r="4" fill="#FFFFFF" stroke="#D99B16" strokeWidth="2" />
              <circle cx={xAt(hoverIdx)} cy={yAt(data[hoverIdx].vnIndexReturnPct)} r="4" fill="#FFFFFF" stroke="#C81E2B" strokeWidth="2" />
            </>
          )}

          {xTicks.map((idx) => (
            <text key={idx} x={xAt(idx)} y={H - 6} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
              {data[idx].date}
            </text>
          ))}

          {data.map((d, i) => (
            <rect
              key={`hit-ew-${d.date}`}
              x={pad.left + (i / data.length) * plotW}
              y={pad.top}
              width={plotW / data.length}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          ))}
        </svg>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// 3. Cumulative A/D Line
// ---------------------------------------------------------------------------
export const CumulativeAdLineChart: React.FC<{
  data: AdLinePoint[];
  isLoading: boolean;
}> = ({ data, isLoading }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[190px]" />;
  if (!data || data.length === 0) return <EmptyDataState />;

  const W = 520;
  const H = 186;
  const pad = { top: 22, right: 44, bottom: 26, left: 46 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const [yMin, yMax] = niceDomain(
    Math.min(...data.map((d) => d.cumulativeAd), 0),
    Math.max(...data.map((d) => d.cumulativeAd)),
  );

  const xAt = (i: number) =>
    pad.left + (data.length > 1 ? (i / (data.length - 1)) * plotW : plotW / 2);
  const yAt = (v: number) =>
    pad.top + plotH - ((v - yMin) / (yMax - yMin)) * plotH;

  const pts = data.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.cumulativeAd).toFixed(1)}`);
  const areaPts = `${xAt(0).toFixed(1)},${pad.top + plotH} ${pts.join(' ')} ${xAt(data.length - 1).toFixed(1)},${pad.top + plotH}`;
  const last = data[data.length - 1];
  const xTicks = getTickIndices(data.length, 6);
  const activePoint = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative">
      {activePoint && hoverIdx !== null && (
        <ChartTooltipBox
          xPercent={(hoverIdx / Math.max(1, data.length - 1)) * 100}
          title={activePoint.date}
          rows={[
            {
              label: 'A/D Tích lũy',
              value: formatVnInteger(activePoint.cumulativeAd),
              color: '#C81E2B',
            },
          ]}
        />
      )}

      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="w-full h-[186px] overflow-visible"
        onMouseLeave={() => setHoverIdx(null)}
      >
        <defs>
          <linearGradient id="adAreaGrad" x1="0%" y1="0%" x2="0%" y2="100%">
            <stop offset="0%" stopColor="#EF4444" stopOpacity="0.22" />
            <stop offset="100%" stopColor="#EF4444" stopOpacity="0.02" />
          </linearGradient>
        </defs>

        {[0, 0.25, 0.5, 0.75, 1].map((t) => {
          const y = pad.top + t * plotH;
          const val = yMax - t * (yMax - yMin);
          return (
            <g key={t}>
              <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" strokeWidth="1" />
              <text x={pad.left - 6} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                {formatVnInteger(val)}
              </text>
            </g>
          );
        })}

        <polygon points={areaPts} fill="url(#adAreaGrad)" />
        <polyline fill="none" stroke="#C81E2B" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" points={pts.join(' ')} />

        {/* Latest value badge */}
        <g transform={`translate(${xAt(data.length - 1) - 24}, ${Math.max(2, yAt(last.cumulativeAd) - 24)})`}>
          <rect width="48" height="19" rx="5" fill="#EF5350" />
          <text x="24" y="13" textAnchor="middle" className="fill-white text-[10px] font-mono font-bold">
            {formatVnInteger(last.cumulativeAd)}
          </text>
        </g>
        <circle cx={xAt(data.length - 1)} cy={yAt(last.cumulativeAd)} r="3.5" fill="#C81E2B" stroke="#FFFFFF" strokeWidth="1.5" />

        {hoverIdx !== null && (
          <>
            <line x1={xAt(hoverIdx)} x2={xAt(hoverIdx)} y1={pad.top} y2={pad.top + plotH} stroke="#9E1A1E" strokeDasharray="3 3" strokeOpacity="0.4" />
            <circle cx={xAt(hoverIdx)} cy={yAt(data[hoverIdx].cumulativeAd)} r="4" fill="#FFFFFF" stroke="#C81E2B" strokeWidth="2" />
          </>
        )}

        {xTicks.map((idx) => (
          <text key={idx} x={xAt(idx)} y={H - 6} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
            {data[idx].date}
          </text>
        ))}

        {data.map((d, i) => (
          <rect
            key={`hit-ad-${d.date}`}
            x={pad.left + (i / data.length) * plotW}
            y={pad.top}
            width={plotW / data.length}
            height={plotH}
            fill="transparent"
            onMouseEnter={() => setHoverIdx(i)}
          />
        ))}
      </svg>
    </div>
  );
};

// ---------------------------------------------------------------------------
// 4. Up/Down Trading Value (Stacked Bars)
// ---------------------------------------------------------------------------
export const UpDownTradingValueChart: React.FC<{
  data: UpDownValuePoint[];
  isLoading: boolean;
}> = ({ data, isLoading }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[190px]" />;
  if (!data || data.length === 0) return <EmptyDataState />;

  const W = 520;
  const H = 186;
  const pad = { top: 12, right: 16, bottom: 26, left: 48 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const yMax = Math.max(100, ...data.map((d) => d.upValueBillion + d.downValueBillion)) * 1.1;
  const barW = Math.max(5, Math.min(16, (plotW / data.length) * 0.65));
  const xAt = (i: number) => pad.left + ((i + 0.5) / data.length) * plotW;
  const xTicks = getTickIndices(data.length, 6);
  const activePoint = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative">
      <div className="flex items-center justify-center gap-5 text-[11.5px] font-medium text-[#6B5653] mb-1.5">
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#16A34A]" />
          GTGD cổ phiếu tăng
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#E05D5D]" />
          GTGD cổ phiếu giảm
        </span>
      </div>

      <div className="relative">
        {activePoint && hoverIdx !== null && (
          <ChartTooltipBox
            xPercent={(hoverIdx / Math.max(1, data.length - 1)) * 100}
            title={activePoint.date}
            rows={[
              {
                label: 'Cổ phiếu tăng',
                value: `${formatVnInteger(activePoint.upValueBillion)} tỷ`,
                color: '#16A34A',
              },
              {
                label: 'Cổ phiếu giảm',
                value: `${formatVnInteger(activePoint.downValueBillion)} tỷ`,
                color: '#E05D5D',
              },
            ]}
          />
        )}

        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[170px] overflow-visible" onMouseLeave={() => setHoverIdx(null)}>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const y = pad.top + t * plotH;
            const val = yMax * (1 - t);
            return (
              <g key={t}>
                <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" strokeWidth="1" />
                <text x={pad.left - 6} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                  {formatVnInteger(val)}
                </text>
              </g>
            );
          })}

          {data.map((d, i) => {
            const x = xAt(i) - barW / 2;
            const downH = (d.downValueBillion / yMax) * plotH;
            const upH = (d.upValueBillion / yMax) * plotH;
            const downY = pad.top + plotH - downH;
            const upY = downY - upH;
            return (
              <g key={d.date} opacity={hoverIdx === null || hoverIdx === i ? 1 : 0.45}>
                <rect x={x} y={downY} width={barW} height={Math.max(1, downH)} fill="#E05D5D" rx="1" />
                <rect x={x} y={upY} width={barW} height={Math.max(1, upH)} fill="#16A34A" rx="1.5" />
              </g>
            );
          })}

          {xTicks.map((idx) => (
            <text key={idx} x={xAt(idx)} y={H - 6} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
              {data[idx].date}
            </text>
          ))}

          {data.map((d, i) => (
            <rect
              key={`hit-ud-${d.date}`}
              x={pad.left + (i / data.length) * plotW}
              y={pad.top}
              width={plotW / data.length}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          ))}
        </svg>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// 5. Market Trading Value + MA20
// ---------------------------------------------------------------------------
export const MarketTradingValueChart: React.FC<{
  data: TradingValueMaPoint[];
  isLoading: boolean;
}> = ({ data, isLoading }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[190px]" />;
  if (!data || data.length === 0) return <EmptyDataState />;

  const W = 520;
  const H = 186;
  const pad = { top: 12, right: 16, bottom: 26, left: 48 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const yMax = Math.max(100, ...data.map((d) => Math.max(d.tradingValueBillion, d.ma20Billion ?? 0))) * 1.12;
  const barW = Math.max(5, Math.min(16, (plotW / data.length) * 0.65));
  const xAt = (i: number) => pad.left + ((i + 0.5) / data.length) * plotW;
  const yAt = (v: number) => pad.top + plotH - (v / yMax) * plotH;

  const maPts = data
    .map((d, i) => (d.ma20Billion !== null ? `${xAt(i).toFixed(1)},${yAt(d.ma20Billion).toFixed(1)}` : null))
    .filter(Boolean)
    .join(' ');
  const xTicks = getTickIndices(data.length, 6);
  const activePoint = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative">
      <div className="flex items-center justify-center gap-5 text-[11.5px] font-medium text-[#6B5653] mb-1.5">
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#FCD34D]" />
          Giá trị khớp lệnh · phạm vi đang chọn
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-3.5 h-0.5 rounded bg-[#B91C1C]" />
          MA20
        </span>
      </div>

      <div className="relative">
        {activePoint && hoverIdx !== null && (
          <ChartTooltipBox
            xPercent={(hoverIdx / Math.max(1, data.length - 1)) * 100}
            title={activePoint.date}
            rows={[
              {
                label: 'GTGD',
                value: `${formatVnInteger(activePoint.tradingValueBillion)} tỷ`,
                color: '#FBBF24',
              },
              {
                label: 'MA20',
                value:
                  activePoint.ma20Billion !== null
                    ? `${formatVnInteger(activePoint.ma20Billion)} tỷ`
                    : '—',
                color: '#B91C1C',
              },
            ]}
          />
        )}

        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[170px] overflow-visible" onMouseLeave={() => setHoverIdx(null)}>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const y = pad.top + t * plotH;
            const val = yMax * (1 - t);
            return (
              <g key={t}>
                <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" strokeWidth="1" />
                <text x={pad.left - 6} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                  {formatVnInteger(val)}
                </text>
              </g>
            );
          })}

          {data.map((d, i) => {
            const x = xAt(i) - barW / 2;
            const h = (d.tradingValueBillion / yMax) * plotH;
            return (
              <rect
                key={d.date}
                x={x}
                y={pad.top + plotH - h}
                width={barW}
                height={Math.max(1, h)}
                fill="#FCD34D"
                rx="1.5"
                opacity={hoverIdx === null || hoverIdx === i ? 0.95 : 0.48}
              />
            );
          })}

          {maPts && (
            <polyline fill="none" stroke="#B91C1C" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" points={maPts} />
          )}

          {xTicks.map((idx) => (
            <text key={idx} x={xAt(idx)} y={H - 6} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
              {data[idx].date}
            </text>
          ))}

          {data.map((d, i) => (
            <rect
              key={`hit-mv-${d.date}`}
              x={pad.left + (i / data.length) * plotW}
              y={pad.top}
              width={plotW / data.length}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          ))}
        </svg>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// 6. Liquidity vs. Market Breadth
// ---------------------------------------------------------------------------
export const LiquidityVsBreadthChart: React.FC<{
  data: LiquidityBreadthPoint[];
  isLoading: boolean;
}> = ({ data, isLoading }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[190px]" />;
  if (!data || data.length === 0) return <EmptyDataState />;

  const W = 520;
  const H = 186;
  const pad = { top: 12, right: 42, bottom: 26, left: 48 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;

  const valMax = Math.max(100, ...data.map((d) => d.tradingValueBillion)) * 1.12;
  const [bMin, bMax] = niceDomain(
    Math.min(...data.map((d) => d.netBreadth), -100),
    Math.max(...data.map((d) => d.netBreadth), 100),
  );

  const barW = Math.max(5, Math.min(16, (plotW / data.length) * 0.65));
  const xAt = (i: number) => pad.left + ((i + 0.5) / data.length) * plotW;
  const yVal = (v: number) => pad.top + plotH - (v / valMax) * plotH;
  const yBreadth = (v: number) =>
    pad.top + plotH - ((v - bMin) / (bMax - bMin)) * plotH;

  const linePts = data.map((d, i) => `${xAt(i).toFixed(1)},${yBreadth(d.netBreadth).toFixed(1)}`).join(' ');
  const xTicks = getTickIndices(data.length, 6);
  const activePoint = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="relative">
      <div className="flex items-center justify-center gap-5 text-[11.5px] font-medium text-[#6B5653] mb-1.5">
        <span className="flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-sm bg-[#F5B7B1]" />
          GTGD (trái)
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-3.5 h-0.5 rounded bg-[#B91C1C]" />
          Net Breadth (%, phải)
        </span>
      </div>

      <div className="relative">
        {activePoint && hoverIdx !== null && (
          <ChartTooltipBox
            xPercent={(hoverIdx / Math.max(1, data.length - 1)) * 100}
            title={activePoint.date}
            rows={[
              {
                label: 'GTGD',
                value: `${formatVnInteger(activePoint.tradingValueBillion)} tỷ`,
                color: '#F5B7B1',
              },
              {
                label: 'Net Breadth',
                value: `${formatVnNumber(activePoint.netBreadth)}%`,
                color: '#B91C1C',
              },
            ]}
          />
        )}

        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[170px] overflow-visible" onMouseLeave={() => setHoverIdx(null)}>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const y = pad.top + t * plotH;
            const leftV = valMax * (1 - t);
            const rightV = bMax - t * (bMax - bMin);
            return (
              <g key={t}>
                <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" strokeWidth="1" />
                <text x={pad.left - 6} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                  {formatVnInteger(leftV)}
                </text>
                <text x={W - pad.right + 6} y={y + 3} textAnchor="start" className="fill-[#7D6864] text-[10px] font-mono">
                  {formatVnInteger(rightV)}
                </text>
              </g>
            );
          })}

          {data.map((d, i) => {
            const x = xAt(i) - barW / 2;
            const top = yVal(d.tradingValueBillion);
            const h = pad.top + plotH - top;
            return (
              <rect
                key={d.date}
                x={x}
                y={top}
                width={barW}
                height={Math.max(1, h)}
                fill="#F5B7B1"
                rx="1.5"
                opacity={hoverIdx === null || hoverIdx === i ? 0.9 : 0.45}
              />
            );
          })}

          <polyline fill="none" stroke="#B91C1C" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" points={linePts} />
          {data.map((d, i) => (
            <circle
              key={`dot-${d.date}`}
              cx={xAt(i)}
              cy={yBreadth(d.netBreadth)}
              r={hoverIdx === i ? 4.2 : 2.8}
              fill="#FFFFFF"
              stroke="#B91C1C"
              strokeWidth="1.8"
            />
          ))}

          {xTicks.map((idx) => (
            <text key={idx} x={xAt(idx)} y={H - 6} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
              {data[idx].date}
            </text>
          ))}

          {data.map((d, i) => (
            <rect
              key={`hit-lb-${d.date}`}
              x={pad.left + (i / data.length) * plotW}
              y={pad.top}
              width={plotW / data.length}
              height={plotH}
              fill="transparent"
              onMouseEnter={() => setHoverIdx(i)}
            />
          ))}
        </svg>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------------------
// 7. Lịch sử Market Regime (Daily Block Strip + 6-state Legend)
// ---------------------------------------------------------------------------
const REGIME_ORDER: MarketRegimeType[] = [
  'Broad Rally',
  'Narrow Rally',
  'Choppy',
  'Quiet',
  'Broad Selloff',
  'Unclassified',
];

export const MarketRegimeTimeline: React.FC<{
  data: RegimeDayPoint[];
  isLoading: boolean;
}> = ({ data, isLoading }) => {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [highlightedRegime, setHighlightedRegime] = useState<MarketRegimeType | null>(null);

  if (isLoading) return <ChartSkeleton heightClass="h-[115px]" />;
  if (!data || data.length === 0) return <EmptyDataState compact />;

  const xTicks = getTickIndices(data.length, 2);
  const activeDay = hoverIdx !== null ? data[hoverIdx] : null;

  return (
    <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-4">
      <div className="flex-1 relative min-w-0">
        {activeDay && hoverIdx !== null && (
          <div className="mb-1.5 text-[11.5px] font-medium text-[#2A1817] flex items-center gap-2">
            <span
              className="w-2.5 h-2.5 rounded-sm shrink-0"
              style={{ backgroundColor: REGIME_META[activeDay.regime].color }}
            />
            <span className="font-mono font-bold">{activeDay.date}:</span>
            <span className="font-semibold">{REGIME_META[activeDay.regime].label}</span>
            {activeDay.reason && <span className="font-normal">{activeDay.reason}</span>}
          </div>
        )}

        <div
          className="grid gap-0"
          style={{ gridTemplateColumns: `repeat(${data.length}, minmax(0, 1fr))` }}
          onMouseLeave={() => setHoverIdx(null)}
        >
          {data.map((day, idx) => {
            const meta = REGIME_META[day.regime] ?? REGIME_META.Unclassified;
            const dimmed =
              highlightedRegime !== null && day.regime !== highlightedRegime;
            return (
              <button
                key={`${day.date}-${idx}`}
                type="button"
                aria-label={`${day.date}: ${meta.label}. ${day.reason || ''}`}
                title={`${day.date}: ${meta.label}. ${day.reason || ''}`}
                onMouseEnter={() => setHoverIdx(idx)}
                className={`h-14 rounded-sm transition-opacity duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#9E1A1E] ${
                  dimmed ? 'opacity-25' : 'opacity-100'
                }`}
                style={{ backgroundColor: meta.color }}
              />
            );
          })}
        </div>

        <div className="mt-2 flex items-center justify-between text-[10.5px] font-mono text-[#7D6864]">
          {xTicks.map((idx) => (
            <span key={idx}>{data[idx].date}</span>
          ))}
        </div>
      </div>

      {/* Interactive 6-state legend */}
      <div className="sm:w-[140px] shrink-0 space-y-1 text-[11.5px]">
        {REGIME_ORDER.map((key) => {
          const meta = REGIME_META[key];
          const isSelected = highlightedRegime === key;
          return (
            <button
              key={key}
              type="button"
              onClick={() =>
                setHighlightedRegime((prev) => (prev === key ? null : key))
              }
              className={`w-full flex items-center gap-2 px-1.5 py-0.5 rounded text-left transition-colors ${
                isSelected ? 'bg-[#FBF8F4] font-bold text-[#2A1817]' : 'text-[#5E403D] hover:bg-[#FBF8F4]'
              }`}
            >
              <span
                className="w-3 h-3 rounded-sm shrink-0"
                style={{ backgroundColor: meta.color }}
              />
              <span className="truncate">{meta.label}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
};
