import { useEffect, useMemo, useState } from 'react';
import { Search } from 'lucide-react';
import type { TechnicalHistory, TechnicalStock } from '../../types/technical';
import { StockTechnicalChart } from '../charts/StockTechnicalChart';

export interface TechnicalSelection { board: string; symbol: string }
const format = (value: number | null) => value == null ? '—' : value.toLocaleString('vi-VN', { maximumFractionDigits: 2 });

export function StockTechnicalView({ selection, onSelectionChange, asOf, onAsOfChange, refreshVersion = 0, preview = false }: {
  selection: TechnicalSelection; onSelectionChange: (selection: TechnicalSelection) => void; asOf: string;
  onAsOfChange: (value: string) => void; refreshVersion?: number; preview?: boolean;
}) {
  const [catalog, setCatalog] = useState<TechnicalStock[]>([]);
  const [query, setQuery] = useState('');
  const [timeframe, setTimeframe] = useState<'1d' | '1w'>('1d');
  const [rawPayload, setPayload] = useState<TechnicalHistory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setCatalogError(null);
    setCatalog([]);
    fetch(`/api/market/technical/catalog?${new URLSearchParams({ dataset: preview ? 'preview' : 'confirmed', ...(asOf ? { date: asOf } : {}) })}`, { signal: controller.signal })
      .then(async response => { if (!response.ok) throw new Error('Không tải được danh sách OHLCV.'); return response.json(); })
      .then(json => setCatalog(json.data.items))
      .catch(error => { if (!controller.signal.aborted) setCatalogError(error.message); });
    return () => controller.abort();
  }, [asOf, reload, refreshVersion, preview]);
  useEffect(() => {
    const controller = new AbortController();
    setPayload(null); setError(null); setLoading(true);
    const params = new URLSearchParams({ ...selection, timeframe, dataset: preview ? 'preview' : 'confirmed', ...(asOf ? { date: asOf } : {}) });
    fetch(`/api/market/technical/history?${params}`, { signal: controller.signal })
      .then(async response => { const json = await response.json(); if (!response.ok) throw new Error(json.message || 'Không tải được lịch sử giá.'); return json; })
      .then(json => setPayload(json.data))
      .catch(error => { if (!controller.signal.aborted) setError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [selection.board, selection.symbol, timeframe, asOf, reload, refreshVersion, preview]);
  const payload = Boolean(rawPayload?.metadata.isPreview) === preview
    && rawPayload?.metadata.symbol === selection.symbol && rawPayload.metadata.board === selection.board
    && rawPayload.metadata.timeframe === timeframe && rawPayload.metadata.requestedAsOf === (asOf || null) ? rawPayload : null;
  const selected = catalog.find(s => s.symbol === selection.symbol && s.board === selection.board);
  const choices = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('vi');
    return catalog.filter(s => (s.symbol === selection.symbol && s.board === selection.board)
      || `${s.symbol} ${s.board} ${s.name}`.toLocaleLowerCase('vi').includes(q));
  }, [catalog, query, selection]);
  const visiblePayload = Boolean(payload?.metadata.isPreview) === preview ? payload : null;
  const latest = visiblePayload?.bars.at(-1);
  const previous = payload?.bars.at(-2);
  const change = latest?.close != null && previous?.close != null && previous.close > 0 ? (latest.close / previous.close - 1) * 100 : null;
  return <section className="space-y-4" aria-label="Phân tích kỹ thuật cổ phiếu">
    <div className="rounded-2xl border border-[#EAE0D5] bg-white p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div><p className="text-sm font-semibold text-[#9E1A1E]">LỊCH SỬ GIÁ · SSI</p>
          <h2 className="mt-1 text-2xl font-extrabold">{selection.symbol} <span className="text-base font-medium text-[#6B5653]">· {selection.board}</span></h2>
          <p className="mt-1 text-sm text-[#6B5653]">{selected?.name || 'Biểu đồ từ dữ liệu OHLCV đã thu'}</p>
          <p className="mt-2 text-sm text-[#8C6726]">Giá OHLCV ngày SSI · điều chỉnh quyền chưa xác minh</p>
        </div>
        <div className="text-sm text-[#6B5653] sm:text-right"><p>{payload?.metadata.lastDate ? `Dữ liệu tới ${payload.metadata.lastDate.split('-').reverse().join('/')}` : 'Đang đọc lịch sử…'}</p>
          <p className="mt-1">{payload ? `${payload.metadata.sessions} phiên · ${payload.metadata.bars} nến ${timeframe === '1d' ? 'ngày' : 'tuần'}` : 'Chỉ sử dụng dữ liệu đã lưu'}</p></div>
      </div>
      <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-[minmax(150px,1fr)_minmax(200px,2fr)_120px_160px]">
        <label className="text-sm text-[#6B5653]">Tìm mã / doanh nghiệp<span className="relative mt-1 block"><Search size={16} className="absolute left-3 top-3 text-[#9A8581]" />
          <input aria-label="Tìm mã kỹ thuật" value={query} onChange={event => setQuery(event.target.value)} placeholder="FPT, HPG, ngân hàng…" className="w-full rounded-xl border border-[#EAE0D5] py-2.5 pl-9 pr-3 text-sm text-[#2A1817]" /></span></label>
        <label className="text-sm text-[#6B5653]">Mã cổ phiếu<select aria-label="Mã biểu đồ kỹ thuật" value={`${selection.board}:${selection.symbol}`}
          onChange={event => { const [board, symbol] = event.target.value.split(':'); onSelectionChange({ board, symbol }); }}
          className="mt-1 w-full rounded-xl border border-[#EAE0D5] bg-white p-2.5 text-sm text-[#2A1817]">
          {!selected && <option value={`${selection.board}:${selection.symbol}`}>{selection.symbol} · {selection.board}</option>}
          {choices.map(s => <option key={`${s.board}:${s.symbol}`} value={`${s.board}:${s.symbol}`}>{s.symbol} · {s.board} · {s.name}</option>)}
        </select></label>
        <label className="text-sm text-[#6B5653]">Khung nến<select aria-label="Khung nến kỹ thuật" value={timeframe} onChange={event => setTimeframe(event.target.value as '1d' | '1w')}
          className="mt-1 w-full rounded-xl border border-[#EAE0D5] bg-white p-2.5 text-sm text-[#2A1817]"><option value="1d">Ngày · 1D</option><option value="1w">Tuần · 1W</option></select></label>
        <label className="text-sm text-[#6B5653]">Đến phiên <input type="date" aria-label="Đến phiên kỹ thuật" value={asOf} onChange={event => onAsOfChange(event.target.value)}
          className="mt-1 w-full min-w-0 rounded-xl border border-[#EAE0D5] p-2.5 text-sm text-[#2A1817]" /></label>
      </div>
      {catalogError && <p role="alert" className="mt-2 text-sm text-red-700">{catalogError} <button type="button" onClick={() => setReload(v => v + 1)} className="underline">Thử lại</button></p>}
      {visiblePayload?.metadata.unknownDates?.length ? <p role="status" className="mt-3 text-amber-900">UNKNOWN · Chưa có giá hợp lệ cho {selection.symbol} ở phiên {visiblePayload.metadata.unknownDates.join(', ')}. Các nến này để trống, không dùng lại giá cũ.</p> : null}
      <div className="mt-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[['Close OHLCV (đ)', format(latest?.close ?? null)], ['Thay đổi so nến trước', change == null ? '—' : `${change > 0 ? '+' : ''}${format(change)}%`],
          ['RSI14 · Wilder', format(latest?.rsi14 ?? null)], ['MA200 (đ)', format(latest?.ma200 ?? null)]].map(([label, value]) =>
          <div key={label} className="rounded-xl bg-[#F6EFE7]/60 px-3 py-3"><p className="text-sm text-[#6B5653]">{label}</p><p className="mt-1 font-mono text-lg font-bold">{value}</p></div>)}
      </div>
    </div>
    {loading || (!visiblePayload && !error) ? <div role="status" className="flex min-h-[520px] items-center justify-center rounded-2xl bg-[#111827] text-slate-300">Đang tải nến và chỉ báo {selection.symbol}…</div>
      : error ? <div role="alert" className="rounded-2xl border border-red-200 bg-white p-8 text-red-700">{error} <button type="button" className="ml-3 underline" onClick={() => setReload(v => v + 1)}>Thử lại</button></div>
      : visiblePayload && visiblePayload.bars.length > 0 ? <StockTechnicalChart bars={visiblePayload.bars} symbol={selection.symbol} timeframe={timeframe} />
      : <div className="rounded-2xl border border-[#EAE0D5] bg-white p-8 text-center text-[#6B5653]">Chưa có OHLCV của {selection.symbol} trên {selection.board} trong khoảng lịch sử đã chọn.</div>}
    {payload && <details className="rounded-2xl border border-[#EAE0D5] bg-white p-4 text-sm text-[#6B5653]">
      <summary className="cursor-pointer font-semibold text-[#2A1817]">Nguồn dữ liệu và cách tính chỉ báo</summary>
      <div className="mt-3 space-y-2 leading-relaxed"><p>{payload.metadata.priceBasisLabel}. Đơn vị giá VND; không ghép giá realtime hoặc tham chiếu vào OHLC.</p>
        <p>MA20/50/200 là trung bình đơn giản. Bollinger: SMA20 ± 2 độ lệch chuẩn tổng thể. RSI14 và ATR14 dùng Wilder; MACD dùng EMA12−EMA26, Signal EMA9, EMA khởi tạo bằng SMA.</p>
        <p>Chỉ báo tính trên toàn bộ lịch sử tới phiên đã chọn trước khi cắt khoảng hiển thị. Chưa đủ số nến thì hiển thị “—”; nến lỗi hoặc phiên thiếu làm ngắt đường và khởi tạo lại chỉ báo.</p>
        <p>Đã ghi nhận {payload.metadata.invalidCandles} nến không hợp lệ, {payload.metadata.missingSessions} phiên thiếu bên trong lịch sử mã, {payload.metadata.duplicateCopies} bản ghi trùng. {timeframe === '1w' && `${payload.metadata.partialWeeks || 0} tuần ở biên dữ liệu chưa đủ lịch sử; tuần cuối chỉ gồm phiên đã thu.`}</p>
      </div>
    </details>}
  </section>;
}
