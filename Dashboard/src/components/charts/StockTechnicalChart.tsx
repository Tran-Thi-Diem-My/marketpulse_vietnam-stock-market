import { useEffect, useRef, useState } from 'react';
import { Download, Minus, Plus, RotateCcw } from 'lucide-react';
import type { TechnicalBar } from '../../types/technical';
import { chartBounds, linePath, rangeWindow, technicalCsv } from '../../lib/technicalChart';

const colors = { up: '#34d399', down: '#fb7185', ma20: '#f5c451', ma50: '#60a5fa', ma200: '#f472b6', bb: '#a5b4fc', rsi: '#c4b5fd', signal: '#fbbf24' };
const number = (v: number | null, digits = 2) => v == null ? '—' : v.toLocaleString('vi-VN', { maximumFractionDigits: digits });
const day = (v: string) => v.split('-').reverse().join('/');

export function StockTechnicalChart({ bars, symbol, timeframe }: { bars: TechnicalBar[]; symbol: string; timeframe: string }) {
  const container = useRef<HTMLDivElement>(null);
  const svg = useRef<SVGSVGElement>(null);
  const drag = useRef<{ x: number; start: number; span: number } | null>(null);
  const [width, setWidth] = useState(960);
  const [window, setWindow] = useState<[number, number]>(() => rangeWindow(bars, 6));
  const [hover, setHover] = useState<number | null>(null);
  const [overlays, setOverlays] = useState({ ma20: true, ma50: true, ma200: false, bb: false });
  useEffect(() => { setWindow(rangeWindow(bars, 6)); setHover(null); }, [bars]);
  useEffect(() => {
    const observer = new ResizeObserver(entries => setWidth(Math.max(320, entries[0].contentRect.width)));
    if (container.current) observer.observe(container.current);
    return () => observer.disconnect();
  }, []);
  const left = 14, right = 82, plotWidth = Math.max(180, width - left - right);
  const visible = bars.slice(window[0], window[1]);
  const minBars = Math.min(timeframe === '1w' ? 5 : 10, bars.length);
  const zoom = (factor: number, focus = .5) => setWindow(([start, end]) => {
    const span = end - start;
    const nextSpan = Math.max(minBars, Math.min(bars.length, Math.round(span * factor)));
    const nextStart = Math.max(0, Math.min(bars.length - nextSpan, Math.round(start + span * focus - nextSpan * focus)));
    return [nextStart, nextStart + nextSpan];
  });
  useEffect(() => {
    const element = svg.current;
    const wheel = (event: WheelEvent) => {
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault();
      const focus = Math.max(0, Math.min(1, (event.clientX - element!.getBoundingClientRect().left - left) / plotWidth));
      zoom(event.deltaY > 0 ? 1.2 : .8, focus);
    };
    element?.addEventListener('wheel', wheel, { passive: false });
    return () => element?.removeEventListener('wheel', wheel);
  }, [bars.length, plotWidth, minBars]);
  const x = (i: number) => left + (i + .5) * plotWidth / Math.max(1, visible.length);
  const candleWidth = Math.max(1, Math.min(14, plotWidth / Math.max(1, visible.length) * .68));
  const priceValues = visible.flatMap(b => [b.high, b.low,
    ...(overlays.ma20 ? [b.ma20] : []), ...(overlays.ma50 ? [b.ma50] : []),
    ...(overlays.ma200 ? [b.ma200] : []), ...(overlays.bb ? [b.bbUpper, b.bbLower] : [])]);
  const priceRange = chartBounds(priceValues);
  const volumeMax = Math.max(1, ...visible.flatMap(b => [b.volume ?? 0, b.volumeMa20 ?? 0]));
  const macdRange = chartBounds(visible.flatMap(b => [b.macd, b.macdSignal, b.macdHistogram]), true);
  const panels = {
    price: { top: 34, height: 320, range: priceRange, label: 'GIÁ · VND' },
    volume: { top: 392, height: 90, range: [0, volumeMax * 1.15] as [number, number], label: 'KHỐI LƯỢNG · CP' },
    rsi: { top: 522, height: 110, range: [0, 100] as [number, number], label: 'RSI 14 · WILDER' },
    macd: { top: 672, height: 115, range: macdRange, label: 'MACD 12 · 26 · 9' },
  };
  const scale = (panel: typeof panels.price, value: number) => panel.top + panel.height - (value - panel.range[0]) / (panel.range[1] - panel.range[0]) * panel.height;
  const activeIndex = hover == null ? Math.max(0, visible.length - 1) : Math.min(hover, visible.length - 1);
  const active = visible[activeIndex];
  const drawLine = (field: keyof TechnicalBar, panel: typeof panels.price, color: string, dash?: string) =>
    <path key={field} data-series={field} d={linePath(visible, field, x, value => scale(panel, value))} fill="none" stroke={color} strokeWidth={1.5} strokeDasharray={dash} />;
  const inspect = (clientX: number) => {
    const local = clientX - (svg.current?.getBoundingClientRect().left ?? 0);
    setHover(Math.max(0, Math.min(visible.length - 1, Math.floor((local - left) / plotWidth * visible.length))));
  };
  const exportCsv = () => {
    const url = URL.createObjectURL(new Blob([technicalCsv(visible)], { type: 'text/csv;charset=utf-8' }));
    const anchor = document.createElement('a');
    anchor.href = url; anchor.download = `${symbol}_${timeframe}_${visible[0]?.date}_${visible.at(-1)?.date}.csv`; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  return <div className="overflow-hidden rounded-2xl border border-[#26334a] bg-[#111827] text-slate-100">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-700/70 p-4">
      <div className="flex flex-wrap gap-1" aria-label="Khoảng thời gian biểu đồ">
        {[[1, '1 tháng'], [3, '3 tháng'], [6, '6 tháng'], [null, 'Toàn bộ']].map(([months, label]) => <button key={String(label)} type="button"
          onClick={() => { setWindow(rangeWindow(bars, months as number | null)); setHover(null); }}
          className="rounded-lg px-3 py-2 text-sm font-semibold hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-amber-300">{label}</button>)}
      </div>
      <div className="flex items-center gap-1">
        <button type="button" aria-label="Thu nhỏ biểu đồ" onClick={() => zoom(1.4)} className="rounded-lg p-2 hover:bg-slate-700"><Minus size={18} /></button>
        <button type="button" aria-label="Phóng to biểu đồ" onClick={() => zoom(.7)} className="rounded-lg p-2 hover:bg-slate-700"><Plus size={18} /></button>
        <button type="button" aria-label="Đặt lại biểu đồ" onClick={() => { setWindow(rangeWindow(bars, 6)); setHover(null); }} className="rounded-lg p-2 hover:bg-slate-700"><RotateCcw size={17} /></button>
        <button type="button" onClick={exportCsv} className="ml-2 inline-flex items-center gap-2 rounded-lg bg-slate-700 px-3 py-2 text-sm font-semibold"><Download size={16} /> CSV</button>
      </div>
    </div>
    <div className="flex flex-wrap gap-2 px-4 pt-4" aria-label="Chỉ báo chồng lên giá">
      {(['ma20', 'ma50', 'ma200', 'bb'] as const).map(key => <button type="button" key={key} aria-pressed={overlays[key]}
        onClick={() => setOverlays(state => ({ ...state, [key]: !state[key] }))}
        className={`rounded-lg border px-3 py-1.5 text-sm ${overlays[key] ? 'border-slate-500 bg-slate-800' : 'border-slate-700 text-slate-400'}`}
        style={{ color: overlays[key] ? colors[key] : undefined }}>{key === 'bb' ? 'Bollinger 20, 2σ' : key.toUpperCase()}</button>)}
    </div>
    {active && <div className="min-h-[88px] px-4 pt-3 text-sm" data-testid="technical-tooltip" aria-live="polite">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1"><strong>{day(active.date)}</strong>
        {active.partial && <span className="text-amber-300">Tuần chưa đủ lịch sử</span>}
        {(['open', 'high', 'low', 'close'] as const).map((field, i) => <span key={field} className="text-slate-400">{['O', 'H', 'L', 'C'][i]} <b className="font-mono text-slate-100">{number(active[field])}</b></span>)}
        <span className="text-slate-400">KL <b className="font-mono text-slate-100">{number(active.volume, 0)}</b></span></div>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-slate-400">
        <span>RSI14 <b style={{ color: colors.rsi }}>{number(active.rsi14)}</b></span>
        <span>MACD <b className="text-sky-300">{number(active.macd)}</b></span>
        <span>Signal <b className="text-amber-300">{number(active.macdSignal)}</b></span>
        <span>ATR14 <b className="text-slate-200">{number(active.atr14)} đ</b></span>
        {!active.valid && <span className="text-amber-300">Thiếu hoặc không hợp lệ: không vẽ nến/chỉ báo</span>}
      </div>
    </div>}
    <div ref={container} className="w-full">
      <svg ref={svg} width="100%" height={822} viewBox={`0 0 ${width} 822`} role="img" tabIndex={0}
        aria-label={`Biểu đồ nến ${symbol}, khối lượng, RSI và MACD; dùng phím trái phải để xem từng nến`}
        style={{ touchAction: 'pan-y', cursor: drag.current ? 'grabbing' : 'crosshair' }}
        onKeyDown={event => { if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
          event.preventDefault(); setHover(i => Math.max(0, Math.min(visible.length - 1, (i ?? visible.length - 1) + (event.key === 'ArrowLeft' ? -1 : 1))));
        } }}
        onPointerDown={event => { if (event.button !== 0) return; drag.current = { x: event.clientX, start: window[0], span: window[1] - window[0] }; event.currentTarget.setPointerCapture(event.pointerId); }}
        onPointerMove={event => { inspect(event.clientX); if (drag.current) {
          const shift = Math.round((event.clientX - drag.current.x) / plotWidth * drag.current.span);
          const start = Math.max(0, Math.min(bars.length - drag.current.span, drag.current.start - shift));
          setWindow([start, start + drag.current.span]);
        } }}
        onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
        onPointerLeave={() => { if (!drag.current) setHover(null); }}>
        <title>{symbol} · OHLCV lịch sử SSI</title>
        {Object.values(panels).map(panel => <g key={panel.label}>
          <text x={left} y={panel.top - 13} fill="#94a3b8" fontSize={12} fontWeight={600}>{panel.label}</text>
          {[0, .5, 1].map(ratio => {
            const value = panel.range[0] + (panel.range[1] - panel.range[0]) * ratio;
            const y = scale(panel, value);
            return <g key={ratio}><line x1={left} x2={width - right} y1={y} y2={y} stroke="#26334a" />
              <text x={width - right + 10} y={y + 4} fill="#94a3b8" fontSize={11}>{panel === panels.volume ? number(value / 1e6, 1) + 'tr' : number(value)}</text></g>;
          })}
        </g>)}
        {visible.map((bar, i) => bar.valid && bar.open != null && bar.close != null ? <g key={bar.date} data-testid="technical-candle">
          <line x1={x(i)} x2={x(i)} y1={scale(panels.price, bar.high!)} y2={scale(panels.price, bar.low!)} stroke={bar.close >= bar.open ? colors.up : colors.down} />
          <rect x={x(i) - candleWidth / 2} y={Math.min(scale(panels.price, bar.open), scale(panels.price, bar.close))} width={candleWidth}
            height={Math.max(1, Math.abs(scale(panels.price, bar.open) - scale(panels.price, bar.close)))} fill={bar.close >= bar.open ? colors.up : colors.down} />
          <rect x={x(i) - candleWidth / 2} y={scale(panels.volume, bar.volume!)} width={candleWidth}
            height={panels.volume.top + panels.volume.height - scale(panels.volume, bar.volume!)} fill={bar.close >= bar.open ? colors.up : colors.down} opacity={.6} />
        </g> : null)}
        {(['ma20', 'ma50', 'ma200'] as const).map(field => overlays[field] && drawLine(field, panels.price, colors[field]))}
        {overlays.bb && ['bbUpper', 'bbMiddle', 'bbLower'].map(field => drawLine(field as keyof TechnicalBar, panels.price, colors.bb, '4 3'))}
        {drawLine('volumeMa20', panels.volume, colors.ma20)}
        <rect x={left} y={scale(panels.rsi, 70)} width={plotWidth} height={scale(panels.rsi, 30) - scale(panels.rsi, 70)} fill="#a78bfa" opacity={.06} />
        {[30, 70].map(value => <g key={value}><line x1={left} x2={width - right} y1={scale(panels.rsi, value)} y2={scale(panels.rsi, value)} stroke="#8071ad" strokeDasharray="4 4" />
          <text x={width - right + 10} y={scale(panels.rsi, value) + 4} fill="#c4b5fd" fontSize={11}>{value}</text></g>)}
        {drawLine('rsi14', panels.rsi, colors.rsi)}
        <line x1={left} x2={width - right} y1={scale(panels.macd, 0)} y2={scale(panels.macd, 0)} stroke="#64748b" />
        {visible.map((bar, i) => bar.macdHistogram != null && <rect key={bar.date} x={x(i) - candleWidth / 2}
          y={Math.min(scale(panels.macd, 0), scale(panels.macd, bar.macdHistogram))} width={candleWidth}
          height={Math.max(.5, Math.abs(scale(panels.macd, 0) - scale(panels.macd, bar.macdHistogram)))}
          fill={bar.macdHistogram >= 0 ? colors.up : colors.down} opacity={.6} />)}
        {drawLine('macd', panels.macd, colors.ma50)}{drawLine('macdSignal', panels.macd, colors.signal)}
        {Array.from(new Set([0, .25, .5, .75, 1].map(r => Math.round(r * (visible.length - 1))))).map(i => visible[i] && <text key={i}
          x={Math.max(left + 20, Math.min(width - right - 20, x(i)))} y={811} fill="#94a3b8" textAnchor="middle" fontSize={11}>{day(visible[i].date).slice(0, 5)}</text>)}
        {hover != null && visible[activeIndex] && <line x1={x(activeIndex)} x2={x(activeIndex)} y1={panels.price.top} y2={panels.macd.top + panels.macd.height} stroke="#e2e8f0" opacity={.55} strokeDasharray="4 4" pointerEvents="none" />}
      </svg>
    </div>
    <div className="border-t border-slate-700/70 px-4 py-3">
      <input type="range" aria-label="Dịch khoảng thời gian biểu đồ" min={0} max={Math.max(0, bars.length - visible.length)} value={window[0]}
        onChange={event => { const start = Number(event.target.value); setWindow([start, start + visible.length]); }} className="w-full accent-amber-300" />
      <p className="mt-1 text-xs text-slate-400">{visible[0] && day(visible[0].date)} – {visible.at(-1) && day(visible.at(-1)!.date)} · {visible.length}/{bars.length} nến · Kéo để dịch, +/− để phóng; Ctrl + cuộn để zoom.</p>
    </div>
  </div>;
}
