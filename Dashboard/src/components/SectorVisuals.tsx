import React from 'react';
import { HoverGuide, SectorHover, TimeSeriesHover } from './charts/SectorChartHover';
import { formatSignedDelta, formatSignedPercent, formatVnNumber } from '../lib/financialLogic';
import {
  BASELINE_SESSIONS,
  CONSENSUS_META,
  cumulativeSectorSeries,
  sectorColor,
  sectorValueSeries,
  shareSeries,
  squarify,
  type SectorPeriodStat,
} from '../lib/sectorAnalytics';
import type { MarketChartsCollection, SectorHistoryPoint } from '../types/market';

function tileColor(pct: number | null) {
  if (pct == null) return '#9CA3AF';
  if (pct >= 2) return '#15803D';
  if (pct >= 0.6) return '#16A34A';
  if (pct > 0) return '#22C55E';
  if (pct === 0) return '#D97706';
  if (pct > -0.6) return '#EF4444';
  if (pct > -2) return '#DC2626';
  return '#991B1B';
}

export const SectorTreemap: React.FC<{
  stats: SectorPeriodStat[];
  selectedSector: string | null;
  onSelectSector: (sector: string) => void;
}> = ({ stats, selectedSector, onSelectSector }) => {
  const rects = squarify(
    stats.map((s) => ({ item: s, weight: Math.max(0, s.tradingValueBillion ?? 0) })),
    100,
    100,
  );
  if (rects.length === 0) {
    return <p className="text-xs text-[#6B5653] py-8 text-center">Chưa có giá trị khớp lệnh theo ngành.</p>;
  }
  return (
    <SectorHover stats={stats}>
    <div className="relative w-full h-[270px] rounded-xl overflow-hidden bg-[#F6EFE7] p-1">
      {rects.map(({ item: s, x, y, w, h }) => {
        const selected = selectedSector === s.sector;
        const small = w < 18 || h < 20;
        const tiny = w < 12 || h < 13;
        return (
          <button
            key={s.sector}
            data-sector={s.sector}
            type="button"
            onClick={() => onSelectSector(s.sector)}
            style={{
              left: `${x}%`,
              top: `${y}%`,
              width: `${w}%`,
              height: `${h}%`,
              backgroundColor: tileColor(s.returnPct),
            }}
            className={`absolute p-1.5 border-2 border-white text-white flex flex-col items-center justify-center text-center overflow-hidden transition-opacity ${
              selected ? 'ring-2 ring-[#2A1817] z-10' : selectedSector ? 'opacity-70 hover:opacity-100' : 'hover:opacity-95'
            }`}
          >
            {!tiny && (
              <span className={`font-bold leading-tight line-clamp-2 ${small ? 'text-[10.5px]' : 'text-[12.5px]'}`}>
                {s.sector}
              </span>
            )}
            <span className={`font-mono font-bold tabular-nums leading-tight ${small ? 'text-[10px]' : 'text-[13px]'}`}>
              {formatSignedPercent(s.returnPct)}
            </span>
            {!small && (
              <span className="font-mono tabular-nums text-[10.5px] opacity-90">
                ({formatVnNumber(s.sharePct, 1)}%)
              </span>
            )}
          </button>
        );
      })}
    </div>
    </SectorHover>
  );
};

export const SectorTurnoverDonut: React.FC<{
  stats: SectorPeriodStat[];
  totalBillion: number | null;
  selectedSector: string | null;
  onSelectSector: (sector: string) => void;
}> = ({ stats, totalBillion, selectedSector, onSelectSector }) => {
  const sorted = [...stats]
    .filter((s) => (s.sharePct ?? 0) > 0)
    .sort((a, b) => (b.sharePct ?? 0) - (a.sharePct ?? 0));
  const R = 52;
  const C = 2 * Math.PI * R;
  let offset = 0;

  return (
    <SectorHover stats={stats}>
    <div className="flex flex-col items-center gap-2.5">
      <svg viewBox="0 0 140 140" className="w-[136px] h-[136px] shrink-0">
        <circle cx="70" cy="70" r={R} fill="none" stroke="#F1E8DF" strokeWidth="20" />
        {sorted.map((s) => {
          const len = ((s.sharePct ?? 0) / 100) * C;
          const dash = `${Math.max(0, len - 1.2)} ${C}`;
          const cur = offset;
          offset += len;
          const active = !selectedSector || selectedSector === s.sector;
          return (
            <circle
              key={s.sector}
              data-sector={s.sector}
              cx="70"
              cy="70"
              r={R}
              fill="none"
              stroke={sectorColor(s.sector)}
              strokeWidth={selectedSector === s.sector ? 23 : 20}
              strokeDasharray={dash}
              strokeDashoffset={-cur}
              transform="rotate(-90 70 70)"
              opacity={active ? 1 : 0.35}
              className="cursor-pointer transition-opacity"
              onClick={() => onSelectSector(s.sector)}
            />
          );
        })}
        <text x="70" y="66" textAnchor="middle" className="fill-[#2A1817] font-mono text-[14px] font-extrabold">
          {formatVnNumber(totalBillion, 0)}
        </text>
        <text x="70" y="82" textAnchor="middle" className="fill-[#6B5653] text-[10px] font-semibold">
          tỷ đồng
        </text>
      </svg>
      <div className="w-full grid grid-cols-1 gap-0.5 max-h-[145px] overflow-y-auto pr-1">
        {sorted.map((s) => (
          <button
            key={s.sector}
            data-sector={s.sector}
            type="button"
            onClick={() => onSelectSector(s.sector)}
            className={`w-full flex items-center justify-between gap-2 px-2 py-0.5 rounded-lg text-[11.5px] text-left transition-colors ${
              selectedSector === s.sector ? 'bg-[#FDF1F0] font-bold text-[#9E1A1E]' : 'hover:bg-[#FBF8F4]'
            }`}
          >
            <span className="flex items-center gap-1.5 min-w-0">
              <span className="w-2.5 h-2.5 rounded-xs shrink-0" style={{ backgroundColor: sectorColor(s.sector) }} />
              <span className="truncate">{s.sector}</span>
            </span>
            <span className="font-mono tabular-nums font-semibold shrink-0">{formatVnNumber(s.sharePct, 1)}%</span>
          </button>
        ))}
      </div>
    </div>
    </SectorHover>
  );
};

export const SectorDivergingBars: React.FC<{
  stats: SectorPeriodStat[];
  mode: 'shareChange' | 'foreignObserved' | 'upShare';
  selectedSector: string | null;
  onSelectSector: (sector: string) => void;
}> = ({ stats, mode, selectedSector, onSelectSector }) => {
  const valueOf = (s: SectorPeriodStat): number | null => {
    if (mode === 'shareChange') return s.shareChangePp;
    if (mode === 'foreignObserved') return s.observedForeignNetBillion;
    return s.upValueSharePct == null ? null : s.upValueSharePct - 50;
  };
  const rows = [...stats]
    .map((s) => ({ s, v: valueOf(s) }))
    .sort((a, b) => (b.v ?? -Infinity) - (a.v ?? -Infinity));
  const maxAbs = Math.max(1, ...rows.map((r) => Math.abs(r.v ?? 0)));
  const unit = mode === 'shareChange' ? ' đ%' : mode === 'foreignObserved' ? ' tỷ' : '%';

  return (
    <SectorHover stats={stats}>
    <div className="space-y-1.5">
      {rows.map(({ s, v }) => {
        const pct = v == null ? 0 : (Math.abs(v) / maxAbs) * 50;
        const pos = (v ?? 0) >= 0;
        const label =
          v == null
            ? '—'
            : mode === 'upShare'
              ? `${formatVnNumber(s.upValueSharePct, 1)}${unit} tăng`
              : `${formatSignedDelta(v, 1)}${unit}`;
        return (
          <button
            key={s.sector}
            data-sector={s.sector}
            type="button"
            onClick={() => onSelectSector(s.sector)}
            className={`w-full grid grid-cols-12 items-center gap-2 py-1 px-1.5 rounded-lg text-[12px] text-left ${
              selectedSector === s.sector ? 'bg-[#FDF1F0] ring-1 ring-[#F2C7C2]' : 'hover:bg-[#FBF8F4]'
            }`}
          >
            <span className="col-span-4 font-semibold text-[#2A1817] truncate">{s.sector}</span>
            <div className="col-span-5 relative h-4 bg-[#F6EFE7] rounded overflow-hidden">
              <div className="absolute left-1/2 top-0 bottom-0 w-px bg-[#C7B6AE]" />
              {v != null && (
                <div
                  style={{
                    left: pos ? '50%' : `${50 - pct}%`,
                    width: `${Math.max(1.5, pct)}%`,
                    backgroundColor: pos ? '#16A34A' : '#DC2626',
                  }}
                  className="absolute top-0.5 bottom-0.5 rounded-xs"
                />
              )}
            </div>
            <span
              className={`col-span-3 text-right font-mono tabular-nums font-bold ${
                v == null ? 'text-[#8E7773]' : pos ? 'text-[#15803D]' : 'text-[#B91C1C]'
              }`}
            >
              {label}
            </span>
          </button>
        );
      })}
    </div>
    </SectorHover>
  );
};

export const SectorShareShiftPanel: React.FC<{
  stats: SectorPeriodStat[];
  onSelectSector: (sector: string) => void;
}> = ({ stats, onSelectSector }) => {
  const valid = stats.filter((s) => s.shareChangePp != null);
  const losers = [...valid].filter((s) => s.shareChangePp! < 0).sort((a, b) => a.shareChangePp! - b.shareChangePp!).slice(0, 4);
  const gainers = [...valid].filter((s) => s.shareChangePp! > 0).sort((a, b) => b.shareChangePp! - a.shareChangePp!).slice(0, 4);
  if (valid.length === 0) {
    return (
      <p className="text-xs text-[#6B5653] py-6 text-center">
        Cần tối thiểu {BASELINE_SESSIONS} phiên trước kỳ đang chọn để so sánh tỷ trọng giao dịch.
      </p>
    );
  }
  return (
    <SectorHover stats={stats}>
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 text-[12px]">
        <div className="space-y-1.5">
          <p className="text-[11px] font-bold uppercase tracking-wide text-[#8E7773]">Giảm tỷ trọng mạnh nhất</p>
          {losers.map((s) => (
            <button
              key={s.sector}
              data-sector={s.sector}
              type="button"
              onClick={() => onSelectSector(s.sector)}
              className="w-full flex items-center justify-between gap-2 p-2 rounded-lg bg-[#FEF2F2] hover:bg-[#FEE2E2] text-left"
            >
              <span className="font-semibold text-[#2A1817] truncate">{s.sector}</span>
              <span className="font-mono font-bold text-[#B91C1C] shrink-0">
                {formatSignedDelta(s.shareChangePp, 1)} đ%
              </span>
            </button>
          ))}
        </div>
        <div className="space-y-1.5">
          <p className="text-[11px] font-bold uppercase tracking-wide text-[#8E7773]">Tăng tỷ trọng mạnh nhất</p>
          {gainers.map((s) => (
            <button
              key={s.sector}
              data-sector={s.sector}
              type="button"
              onClick={() => onSelectSector(s.sector)}
              className="w-full flex items-center justify-between gap-2 p-2 rounded-lg bg-[#ECFDF3] hover:bg-[#DCFCE7] text-left"
            >
              <span className="font-semibold text-[#2A1817] truncate">{s.sector}</span>
              <span className="font-mono font-bold text-[#15803D] shrink-0">
                {formatSignedDelta(s.shareChangePp, 1)} đ%
              </span>
            </button>
          ))}
        </div>
      </div>
      <p className="text-[11px] text-[#6B5653] leading-relaxed">
        So sánh tỷ trọng GTGD của kỳ đang chọn với trung bình {BASELINE_SESSIONS} phiên liền trước. Đây là dịch chuyển
        tỷ trọng thanh khoản khớp lệnh, không phải luồng vốn rút từ ngành này chảy sang ngành khác.
      </p>
    </div>
    </SectorHover>
  );
};

export const SectorPerformanceLineChart: React.FC<{
  history: SectorHistoryPoint[];
  sessions: number;
  selectedSector: string | null;
  onSelectSector: (sector: string) => void;
}> = ({ history, sessions, selectedSector, onSelectSector }) => {
  const { dates, series } = cumulativeSectorSeries(history, sessions);
  if (dates.length < 2 || series.length === 0) {
    return <p className="text-xs text-[#6B5653] py-8 text-center">Cần ít nhất 2 phiên để vẽ diễn biến ngành.</p>;
  }
  const allVals = series.flatMap((s) => s.values.filter((v): v is number => v != null));
  const min = Math.min(-1, ...allVals);
  const max = Math.max(1, ...allVals);
  const pad = { top: 12, right: 14, bottom: 24, left: 44 };
  const W = 560;
  const H = 220;
  const pw = W - pad.left - pad.right;
  const ph = H - pad.top - pad.bottom;
  const xAt = (i: number) => pad.left + (i / (dates.length - 1)) * pw;
  const yAt = (v: number) => pad.top + ph - ((v - min) / (max - min || 1)) * ph;

  return (
    <TimeSeriesHover dates={dates} width={W} height={H} pad={pad}
      rows={(i) => series.map((s) => ({ label: s.sector, value: formatSignedPercent(s.values[i], 2), color: sectorColor(s.sector) }))}>
      {(hoverIdx) => <>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[215px]">
        {[0, 0.5, 1].map((t) => {
          const y = pad.top + t * ph;
          const val = max - t * (max - min);
          return (
            <g key={t}>
              <line x1={pad.left} x2={W - pad.right} y1={y} y2={y} stroke="#F1E8DF" />
              <text x={pad.left - 5} y={y + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
                {formatSignedPercent(val, 1)}
              </text>
            </g>
          );
        })}
        <line x1={pad.left} x2={W - pad.right} y1={yAt(0)} y2={yAt(0)} stroke="#C7B6AE" strokeDasharray="3 3" />
        {series.map((s) => {
          const d = s.values
            .map((v, i) => (v == null ? null : `${i === 0 || s.values[i - 1] == null ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(v).toFixed(1)}`))
            .filter(Boolean)
            .join(' ');
          const active = !selectedSector || selectedSector === s.sector;
          return (
            <path
              key={s.sector}
              d={d}
              fill="none"
              stroke={sectorColor(s.sector)}
              strokeWidth={selectedSector === s.sector ? 2.8 : 1.7}
              opacity={active ? 0.95 : 0.22}
              className="cursor-pointer"
              onClick={() => onSelectSector(s.sector)}
            />
          );
        })}
        {[0, Math.floor((dates.length - 1) / 2), dates.length - 1].map((i) => (
          <text key={i} x={xAt(i)} y={H - 6} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
            {dates[i]?.slice(5)}
          </text>
        ))}
        {hoverIdx != null && <>
          <HoverGuide x={xAt(hoverIdx)} top={pad.top} bottom={pad.top + ph} />
          {series.map((s) => s.values[hoverIdx] == null ? null : <circle key={s.sector} cx={xAt(hoverIdx)} cy={yAt(s.values[hoverIdx]!)} r="3.5" fill="white" stroke={sectorColor(s.sector)} strokeWidth="2" pointerEvents="none" />)}
        </>}
      </svg>
      <div className="flex flex-wrap gap-1.5 mt-2">
        {series.map((s) => {
          const v = hoverIdx != null ? s.values[hoverIdx] : s.values[s.values.length - 1];
          return (
            <button
              key={s.sector}
              type="button"
              onClick={() => onSelectSector(s.sector)}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] border ${
                selectedSector === s.sector ? 'border-[#9E1A1E] bg-[#FDF1F0] font-bold' : 'border-[#EAE0D5] bg-[#FBF8F4]'
              }`}
            >
              <span className="w-2 h-2 rounded-full" style={{ backgroundColor: sectorColor(s.sector) }} />
              <span>{s.sector}</span>
              <span className="font-mono">{formatSignedPercent(v, 1)}</span>
            </button>
          );
        })}
      </div>
      </>}
    </TimeSeriesHover>
  );
};

export const SectorStackedShareArea: React.FC<{
  history: SectorHistoryPoint[];
  sessions: number;
  onSelectSector: (sector: string) => void;
}> = ({ history, sessions, onSelectSector }) => {
  const { dates, series } = shareSeries(history, sessions);
  if (dates.length < 2) return <p className="text-xs text-[#6B5653] py-8 text-center">Cần ít nhất 2 phiên để vẽ tỷ trọng.</p>;
  const ranked = [...series].sort((a, b) => (b.values.at(-1) ?? 0) - (a.values.at(-1) ?? 0));
  const top = ranked.slice(0, 5);
  const rest = ranked.slice(5);
  const bands = [
    ...top,
    ...(rest.length
      ? [{ sector: 'Ngành khác', values: dates.map((_, i) => rest.reduce((a, s) => a + (s.values[i] ?? 0), 0)) }]
      : []),
  ];
  const W = 520;
  const H = 190;
  const pad = { top: 8, right: 12, bottom: 22, left: 36 };
  const pw = W - pad.left - pad.right;
  const ph = H - pad.top - pad.bottom;
  const xAt = (i: number) => pad.left + (i / (dates.length - 1)) * pw;
  const yAt = (pct: number) => pad.top + ph - (Math.min(100, Math.max(0, pct)) / 100) * ph;

  return (
    <TimeSeriesHover dates={dates} width={W} height={H} pad={pad}
      rows={(i) => bands.map((b) => ({ label: b.sector, value: b.values[i] == null ? '—' : `${formatVnNumber(b.values[i], 2)}%`, color: sectorColor(b.sector) }))}>
      {(hoverIdx) => {
        const cum = dates.map(() => 0);
        return <>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[185px]">
        {bands.map((b) => {
          const lower = [...cum];
          const upper = cum.map((c, i) => c + (b.values[i] ?? 0));
          upper.forEach((u, i) => { cum[i] = u; });
          const pts = [
            ...upper.map((u, i) => `${xAt(i).toFixed(1)},${yAt(u).toFixed(1)}`),
            ...lower.map((l, i) => `${xAt(dates.length - 1 - i).toFixed(1)},${yAt(lower[dates.length - 1 - i]).toFixed(1)}`),
          ].join(' ');
          return (
            <polygon
              key={b.sector}
              points={pts}
              fill={sectorColor(b.sector)}
              fillOpacity="0.68"
              stroke={sectorColor(b.sector)}
              strokeWidth="1"
              className="cursor-pointer"
              onClick={() => b.sector !== 'Ngành khác' && onSelectSector(b.sector)}
            />
          );
        })}
        {[0, 50, 100].map((v) => (
          <text key={v} x={pad.left - 4} y={yAt(v) + 3} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
            {v}%
          </text>
        ))}
        {[0, Math.floor((dates.length - 1) / 2), dates.length - 1].map((i) => (
          <text key={i} x={xAt(i)} y={H - 5} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
            {dates[i]?.slice(5)}
          </text>
        ))}
        {hoverIdx != null && <HoverGuide x={xAt(hoverIdx)} top={pad.top} bottom={pad.top + ph} />}
      </svg>
      <div className="flex flex-wrap gap-2 mt-1 text-[11px]">
        {bands.map((b) => (
          <span key={b.sector} className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-xs" style={{ backgroundColor: sectorColor(b.sector) }} />
            <span>{b.sector}</span>
          </span>
        ))}
      </div>
      </>;
      }}
    </TimeSeriesHover>
  );
};

export const MarketTurnoverUpShareChart: React.FC<{
  charts: MarketChartsCollection;
  sessions: number;
}> = ({ charts, sessions }) => {
  const trading = charts.marketTradingValue.slice(-sessions);
  const upByDate = new Map(charts.upDownTradingValue.map((r) => [r.date, r]));
  if (trading.length === 0) return <p className="text-xs text-[#6B5653] py-8 text-center">Chưa có lịch sử GTGD.</p>;
  const maxVal = Math.max(1, ...trading.map((r) => r.tradingValueBillion));
  const W = 520;
  const H = 190;
  const pad = { top: 10, right: 34, bottom: 22, left: 42 };
  const pw = W - pad.left - pad.right;
  const ph = H - pad.top - pad.bottom;
  const xAt = (i: number) => pad.left + ((i + 0.5) / trading.length) * pw;
  const yVal = (v: number) => pad.top + ph - (v / maxVal) * ph;
  const yPct = (p: number) => pad.top + ph - (p / 100) * ph;
  const bw = Math.max(3, Math.min(16, (pw / trading.length) * 0.68));
  const line = trading
    .map((r, i) => {
      const ud = upByDate.get(r.date);
      const pct = ud && r.tradingValueBillion > 0 ? (ud.upValueBillion / r.tradingValueBillion) * 100 : null;
      return pct == null ? null : `${xAt(i).toFixed(1)},${yPct(pct).toFixed(1)}`;
    })
    .filter(Boolean)
    .join(' ');

  return (
    <TimeSeriesHover dates={trading.map((r) => r.date)} width={W} height={H} pad={pad} centered
      rows={(i) => {
        const r = trading[i];
        const ud = upByDate.get(r.date);
        return [
          { label: 'Tổng GTGD khớp lệnh', value: `${formatVnNumber(r.tradingValueBillion, 2)} tỷ đồng`, color: '#FCD34D' },
          { label: 'GTGD nhóm tăng', value: ud == null ? '—' : `${formatVnNumber(ud.upValueBillion, 2)} tỷ đồng` },
          { label: 'GTGD nhóm giảm', value: ud == null ? '—' : `${formatVnNumber(ud.downValueBillion, 2)} tỷ đồng` },
          { label: 'Tỷ trọng GTGD nhóm tăng', value: ud && r.tradingValueBillion > 0 ? `${formatVnNumber(ud.upValueBillion / r.tradingValueBillion * 100, 2)}%` : '—', color: '#B91C1C' },
        ];
      }}>
    {(hoverIdx) =>
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[185px]">
      {trading.map((r, i) => (
        <rect
          key={r.date}
          x={xAt(i) - bw / 2}
          y={yVal(r.tradingValueBillion)}
          width={bw}
          height={pad.top + ph - yVal(r.tradingValueBillion)}
          rx="1.5"
          fill="#FCD34D"
          opacity={hoverIdx == null || hoverIdx === i ? 1 : 0.5}
        />
      ))}
      {line && <polyline fill="none" stroke="#B91C1C" strokeWidth="2" points={line} />}
      {hoverIdx != null && <>
        <HoverGuide x={xAt(hoverIdx)} top={pad.top} bottom={pad.top + ph} />
        {upByDate.has(trading[hoverIdx].date) && trading[hoverIdx].tradingValueBillion > 0 && <circle cx={xAt(hoverIdx)} cy={yPct(upByDate.get(trading[hoverIdx].date)!.upValueBillion / trading[hoverIdx].tradingValueBillion * 100)} r="3.5" fill="white" stroke="#B91C1C" strokeWidth="2" pointerEvents="none" />}
      </>}
      <text x={pad.left - 4} y={pad.top + 8} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
        {formatVnNumber(maxVal, 0)}
      </text>
      <text x={W - pad.right + 4} y={yPct(50) + 3} className="fill-[#B91C1C] text-[10px] font-mono">50%</text>
      {[0, Math.floor((trading.length - 1) / 2), trading.length - 1].map((i) => (
        <text key={i} x={xAt(i)} y={H - 5} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
          {trading[i]?.date.slice(5)}
        </text>
      ))}
    </svg>
    }
    </TimeSeriesHover>
  );
};

export const SectorLiquidityTrendChart: React.FC<{
  history: SectorHistoryPoint[];
  sector: string;
  sessions: number;
}> = ({ history, sector, sessions }) => {
  const rows = sectorValueSeries(history, sector, sessions);
  const vals = rows.map((r) => r.valueBillion).filter((v): v is number => v != null);
  if (vals.length === 0) return <p className="text-xs text-[#6B5653] py-6 text-center">Chưa có dữ liệu thanh khoản.</p>;
  const max = Math.max(1, ...vals, ...rows.map((r) => r.ma20Billion ?? 0));
  const W = 520;
  const H = 180;
  const pad = { top: 10, right: 12, bottom: 22, left: 44 };
  const pw = W - pad.left - pad.right;
  const ph = H - pad.top - pad.bottom;
  const xAt = (i: number) => pad.left + ((i + 0.5) / rows.length) * pw;
  const yAt = (v: number) => pad.top + ph - (v / max) * ph;
  const bw = Math.max(3, Math.min(16, (pw / rows.length) * 0.68));
  const maPts = rows
    .map((r, i) => (r.ma20Billion == null ? null : `${xAt(i).toFixed(1)},${yAt(r.ma20Billion).toFixed(1)}`))
    .filter(Boolean)
    .join(' ');
  return (
    <TimeSeriesHover key={sector} dates={rows.map((r) => r.date)} width={W} height={H} pad={pad} centered
      rows={(i) => [
        { label: `${sector} · GTGD`, value: rows[i].valueBillion == null ? '—' : `${formatVnNumber(rows[i].valueBillion, 2)} tỷ đồng`, color: sectorColor(sector) },
        { label: 'MA20 GTGD', value: rows[i].ma20Billion == null ? '—' : `${formatVnNumber(rows[i].ma20Billion, 2)} tỷ đồng`, color: '#2A1817' },
      ]}>
    {(hoverIdx) =>
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[175px]">
      {rows.map((r, i) =>
        r.valueBillion == null ? null : (
          <rect
            key={r.date}
            x={xAt(i) - bw / 2}
            y={yAt(r.valueBillion)}
            width={bw}
            height={pad.top + ph - yAt(r.valueBillion)}
            fill={sectorColor(sector)}
            fillOpacity="0.78"
            rx="1.5"
            opacity={hoverIdx == null || hoverIdx === i ? 1 : 0.4}
          />
        ),
      )}
      {maPts && <polyline fill="none" stroke="#2A1817" strokeWidth="2" points={maPts} />}
      {hoverIdx != null && <>
        <HoverGuide x={xAt(hoverIdx)} top={pad.top} bottom={pad.top + ph} />
        {rows[hoverIdx].ma20Billion != null && <circle cx={xAt(hoverIdx)} cy={yAt(rows[hoverIdx].ma20Billion!)} r="3.5" fill="white" stroke="#2A1817" strokeWidth="2" pointerEvents="none" />}
      </>}
      <text x={pad.left - 4} y={pad.top + 8} textAnchor="end" className="fill-[#7D6864] text-[10px] font-mono">
        {formatVnNumber(max, 0)}
      </text>
      {[0, Math.floor((rows.length - 1) / 2), rows.length - 1].map((i) => (
        <text key={i} x={xAt(i)} y={H - 5} textAnchor="middle" className="fill-[#7D6864] text-[10px] font-mono">
          {rows[i]?.date.slice(5)}
        </text>
      ))}
    </svg>
    }
    </TimeSeriesHover>
  );
};

export const SectorConsensusBadge: React.FC<{ stat: SectorPeriodStat }> = ({ stat }) => {
  const meta = CONSENSUS_META[stat.consensus];
  return (
    <span
      style={{ color: meta.color, backgroundColor: meta.bg }}
      className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold whitespace-nowrap"
    >
      {meta.label}
    </span>
  );
};
