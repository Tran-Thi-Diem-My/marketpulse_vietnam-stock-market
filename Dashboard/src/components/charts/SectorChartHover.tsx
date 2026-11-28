import React, { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { formatSignedDelta, formatSignedPercent, formatVnNumber } from '../../lib/financialLogic';
import type { SectorPeriodStat } from '../../lib/sectorAnalytics';

export interface TooltipRow { label: string; value: string; color?: string }

export function Tooltip({ title, rows, x, y, id }: { title: string; rows: TooltipRow[]; x: number; y: number; id?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 12, top: 12 });
  useLayoutEffect(() => {
    const box = ref.current?.getBoundingClientRect();
    if (!box) return;
    setPosition({
      left: Math.max(12, Math.min(x + 16, window.innerWidth - box.width - 12)),
      top: Math.max(12, y + 16 + box.height <= window.innerHeight - 12 ? y + 16 : y - box.height - 12),
    });
  }, [x, y, title, rows]);
  return createPortal(
    <div ref={ref} id={id} role="tooltip" className="fixed z-[100] pointer-events-none rounded-xl border border-[#E6DACD] bg-white/95 p-3 shadow-xl text-xs text-[#2A1817]" style={{ ...position, width: 'min(320px, calc(100vw - 24px))' }}>
      <p className="font-bold mb-2">{title}</p>
      <div className="space-y-1.5">
        {rows.map((row) => <div key={row.label} className="flex items-center justify-between gap-3">
          <span className="flex items-center gap-1.5 min-w-0">{row.color && <span className="w-2 h-2 rounded-full shrink-0" style={{ background: row.color }} />}{row.label}</span>
          <span className="font-mono font-semibold whitespace-nowrap">{row.value}</span>
        </div>)}
      </div>
    </div>, document.body,
  );
}

// Convert screen coordinates through the SVG transform, including its letterboxing.
export function TimeSeriesHover({ dates, width, height, pad, centered = false, rows, children }: {
  dates: string[]; width: number; height: number;
  pad: { left: number; right: number; top: number; bottom: number };
  centered?: boolean; rows: (index: number) => TooltipRow[];
  children: (index: number | null) => React.ReactNode;
}) {
  const [hover, setHover] = useState<{ index: number; x: number; y: number } | null>(null);
  const index = hover && hover.index < dates.length ? hover.index : null;
  return <div className="relative" data-testid="sector-time-chart"
    onPointerMove={(event) => {
      const svg = event.currentTarget.querySelector('svg');
      const matrix = svg?.getScreenCTM();
      if (!svg || !matrix) return;
      const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
      // Allow a pixel of rounding at the first/last point after SVG scaling.
      if (point.x < pad.left - 1 || point.x > width - pad.right + 1 || point.y < pad.top || point.y > height - pad.bottom) { setHover(null); return; }
      const fraction = (point.x - pad.left) / (width - pad.left - pad.right);
      const next = centered ? Math.floor(fraction * dates.length) : Math.round(fraction * (dates.length - 1));
      setHover({ index: Math.max(0, Math.min(dates.length - 1, next)), x: event.clientX, y: event.clientY });
    }} onPointerLeave={() => setHover(null)} onPointerCancel={() => setHover(null)}>
    {children(index)}
    {hover && index != null && <Tooltip title={dates[index]} rows={rows(index)} x={hover.x} y={hover.y} />}
  </div>;
}

export function HoverGuide({ x, top, bottom }: { x: number; top: number; bottom: number }) {
  return <line x1={x} x2={x} y1={top} y2={bottom} stroke="#7F1D1D" strokeDasharray="4 3" strokeOpacity="0.6" pointerEvents="none" />;
}

export function SectorHover({ stats, children }: { stats: SectorPeriodStat[]; children: React.ReactNode }) {
  const [hover, setHover] = useState<{ sector: string; x: number; y: number } | null>(null);
  const stat = hover && stats.find((s) => s.sector === hover.sector);
  return <div className="relative" onPointerMove={(event) => {
    const target = (event.target as Element).closest('[data-sector]');
    const sector = target?.getAttribute('data-sector');
    setHover(sector ? { sector, x: event.clientX, y: event.clientY } : null);
  }} onPointerLeave={() => setHover(null)} onPointerCancel={() => setHover(null)}>
    {children}
    {hover && stat && <Tooltip title={stat.sector} x={hover.x} y={hover.y} rows={[
      { label: 'EW Return', value: formatSignedPercent(stat.returnPct) },
      { label: 'GTGD khớp lệnh', value: stat.tradingValueBillion == null ? '—' : `${formatVnNumber(stat.tradingValueBillion, 2)} tỷ đồng` },
      { label: 'Tỷ trọng GTGD', value: stat.sharePct == null ? '—' : `${formatVnNumber(stat.sharePct, 2)}%` },
      { label: 'Thay đổi tỷ trọng', value: stat.shareChangePp == null ? '—' : `${formatSignedDelta(stat.shareChangePp, 2)} đ%` },
      { label: 'Khối ngoại ròng quan sát', value: stat.observedForeignNetBillion == null ? '—' : `${formatSignedDelta(stat.observedForeignNetBillion, 2)} tỷ đồng` },
      { label: 'Coverage khối ngoại', value: stat.foreignCoveragePct == null ? '—' : `${formatVnNumber(stat.foreignCoveragePct, 2)}%` },
      { label: 'Tỷ trọng GTGD nhóm tăng', value: stat.upValueSharePct == null ? '—' : `${formatVnNumber(stat.upValueSharePct, 2)}%` },
    ]} />}
  </div>;
}
