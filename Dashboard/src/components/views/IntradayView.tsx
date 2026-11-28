import { useEffect, useMemo, useState, type PointerEvent } from 'react';
import { formatVnNumber } from '../../lib/financialLogic';
import { CardShell, ChartSkeleton, EmptyDataState } from '../ui/CardShell';
import { Tooltip } from '../charts/SectorChartHover';
import { INTRADAY_GAP_MS, selectIntradayPoint } from '../../lib/intradayChart';

interface Tick { received_at: string; event_time: string | null; index_value: number }
interface Snapshot {
  sessionDate: string; availableDates: string[]; source: string; series: Tick[];
  latest: Tick | null; recordCount: number; ageSeconds: number | null;
  sessionStatus: string | null; transportCoveragePct: number | null; sampledForDisplay: boolean;
}
const time = (iso: string) => new Date(iso).toLocaleTimeString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour12: false });

export function IntradayView() {
  const [date, setDate] = useState('');
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hover, setHover] = useState<{ fraction: number; x: number; y: number } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    setData(null);
    setHover(null);
    const update = async () => {
      if (busy) return;
      busy = true;
      try {
        const response = await fetch(`/api/market/intraday${date ? `?date=${date}` : ''}`, { signal: controller.signal });
        const payload = await response.json();
        if (!response.ok || payload.status !== 'available') throw new Error(payload.message || 'Không đọc được dữ liệu WebSocket.');
        if (!controller.signal.aborted) { setData(payload.data); setError(null); }
      } catch (e) {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Không đọc được dữ liệu.');
      } finally { busy = false; }
    };
    void update();
    const interval = setInterval(update, 15000);
    return () => { controller.abort(); clearInterval(interval); };
  }, [date]);
  const rows = useMemo(() => [...(data?.series || [])].sort((a, b) => Date.parse(a.received_at) - Date.parse(b.received_at)), [data?.series]);
  const times = useMemo(() => rows.map(row => Date.parse(row.received_at)), [rows]);
  const firstTime = rows.length ? Date.parse(rows[0].received_at) : 0;
  const lastTime = rows.length ? Date.parse(rows.at(-1)!.received_at) : 1;
  const min = rows.length ? Math.min(...rows.map(r => r.index_value)) : 0;
  const max = rows.length ? Math.max(...rows.map(r => r.index_value)) : 1;
  const padding = Math.max(.5, (max - min) * .1);
  const x = (t: number) => 70 + (t - firstTime) / Math.max(1, lastTime - firstTime) * 890;
  const y = (value: number) => 260 - (value - min + padding) / (max - min + padding * 2) * 230;
  const segments: Tick[][] = [];
  rows.forEach((row, index) => {
    if (!index || times[index] - times[index - 1] > INTRADAY_GAP_MS) segments.push([]);
    segments.at(-1)!.push(row);
  });
  const selected = hover ? selectIntradayPoint(times, firstTime + hover.fraction * (lastTime - firstTime)) : null;
  const active = selected && 'index' in selected ? rows[selected.index] : null;
  const guideX = active ? x(Date.parse(active.received_at)) : hover ? 70 + hover.fraction * 890 : 70;
  const inspect = (event: PointerEvent<SVGSVGElement>) => {
    const matrix = event.currentTarget.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    if (point.x < 69 || point.x > 961 || point.y < 30 || point.y > 260) { setHover(null); return; }
    setHover({ fraction: Math.max(0, Math.min(1, (point.x - 70) / 890)), x: event.clientX, y: event.clientY });
  };
  return <div className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="text-2xl font-bold text-[#7F1D1D]">VN-Index Intraday</h1>
        <p className="text-sm text-[#6B5653]">SSI WebSocket · tự đọc dữ liệu đã lưu mỗi 15 giây · UTC+7</p></div>
      <label className="text-sm">Phiên thu thập <select aria-label="Phiên Intraday" value={date} onChange={e => setDate(e.target.value)} className="ml-2 border rounded-lg p-2 bg-white">
        <option value="">Hôm nay</option>{data?.availableDates.map(d => <option key={d} value={d}>{d}</option>)}
      </select></label>
    </div>
    <p className="rounded-xl bg-[#FFF4DB] border border-[#F1D79E] p-3 text-sm">Chỉ có dữ liệu chỉ số nhận từ WebSocket. Không có Net Breadth hoặc Market Regime realtime.</p>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
      <CardShell title="VN-Index gần nhất"><p className="font-mono text-3xl font-bold">{formatVnNumber(data?.latest?.index_value)} <small className="text-sm">điểm</small></p><p className="text-xs mt-2">Phiên {data?.sessionDate || '—'}</p></CardShell>
      <CardShell title="Dữ liệu đã lưu"><p className="font-mono text-2xl">{formatVnNumber(data?.recordCount, 0)} bản ghi</p><p className="text-xs mt-2">{data?.sampledForDisplay ? 'Biểu đồ đã lấy mẫu để hiển thị; file gốc được giữ nguyên.' : 'Từ CSV của collector SSI.'}</p></CardShell>
      <CardShell title="Thời điểm nhận cuối"><p className="font-mono text-xl">{data?.latest ? time(data.latest.received_at) : '—'}</p><p className="text-xs mt-2">{data?.ageSeconds != null ? `${Math.max(0, Math.round(data.ageSeconds))} giây kể từ bản ghi cuối` : 'Chưa có bản ghi'}</p>{data?.transportCoveragePct != null && <p className="text-xs">Độ phủ kết nối {formatVnNumber(data.transportCoveragePct)}% · không phải độ đầy đủ của tick.</p>}</CardShell>
    </div>
    <CardShell title="Diễn biến VN-Index trong phiên" infoText="Trục thời gian theo thời điểm nhận bản ghi (received_at), UTC+7; không giả lập tick giữa các quan sát.">
      {!data && !error ? <ChartSkeleton heightClass="h-[320px]" /> : !rows.length ? <EmptyDataState hint="Chưa có bản ghi SSI WebSocket hợp lệ cho phiên đã chọn." /> :
        <svg role="img" aria-label="VN-Index theo thời điểm nhận dữ liệu SSI" aria-describedby={selected ? 'intraday-point-tooltip' : undefined} tabIndex={0}
          viewBox="0 0 1000 310" className="w-full min-h-[230px] cursor-crosshair touch-pan-y rounded-lg focus-visible:outline-2 focus-visible:outline-[#9E1A1E]"
          onPointerMove={inspect} onPointerDown={inspect} onPointerLeave={event => { if (event.pointerType !== 'touch') setHover(null); }} onPointerCancel={() => setHover(null)} onBlur={() => setHover(null)}
          onKeyDown={event => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
            event.preventDefault();
            const current = selected && 'index' in selected ? selected.index : selected && 'gap' in selected ? selected.gap[event.key === 'ArrowLeft' ? 0 : 1] : 0;
            const index = event.key === 'Home' ? 0 : event.key === 'End' ? rows.length - 1
              : Math.max(0, Math.min(rows.length - 1, current + (event.key === 'ArrowLeft' ? -1 : 1)));
            const matrix = event.currentTarget.getScreenCTM();
            if (!matrix) return;
            const point = new DOMPoint(x(times[index]), y(rows[index].index_value)).matrixTransform(matrix);
            setHover({ fraction: (times[index] - firstTime) / Math.max(1, lastTime - firstTime), x: point.x, y: point.y });
          }}>
          <desc>Rê chuột hoặc chạm để xem bản ghi gần nhất. Dùng phím mũi tên trái/phải, Home/End để chọn bản ghi. Giá trị không được nội suy trong khoảng trống.</desc>
          {[0, .25, .5, .75, 1].map(f => { const value = min - padding + f * (max - min + padding * 2); return <g key={f}><line x1="70" x2="960" y1={y(value)} y2={y(value)} stroke="#EAE0D5" /><text x="62" y={y(value) + 4} textAnchor="end" fontSize="12">{formatVnNumber(value)}</text></g>; })}
          {segments.map((segment, index) => segment.length > 1 ? <polyline key={index} points={segment.map(r => `${x(Date.parse(r.received_at))},${y(r.index_value)}`).join(' ')} fill="none" stroke="#B9262A" strokeWidth="2" /> : <circle key={index} cx={x(Date.parse(segment[0].received_at))} cy={y(segment[0].index_value)} r="3" fill="#B9262A" />)}
          {selected && <g pointerEvents="none">
            <line x1={guideX} x2={guideX} y1="30" y2="260" stroke="#7F1D1D" strokeDasharray="4 4" strokeOpacity="0.6" />
            {active && <><line x1="70" x2="960" y1={y(active.index_value)} y2={y(active.index_value)} stroke="#7F1D1D" strokeDasharray="4 4" strokeOpacity="0.35" />
              <circle data-testid="intraday-hover-point" cx={guideX} cy={y(active.index_value)} r="4" fill="#B9262A" stroke="white" strokeWidth="2" /></>}
          </g>}
          {[0, .25, .5, .75, 1].map(f => { const t = firstTime + f * (lastTime - firstTime); return <text key={f} x={x(t)} y="290" textAnchor="middle" fontSize="12">{time(new Date(t).toISOString())}</text>; })}
        </svg>}
      {hover && selected && <Tooltip id="intraday-point-tooltip" title={active ? `VN-Index · ${data?.sessionDate}` : 'Khoảng trống dữ liệu'} x={hover.x} y={hover.y} rows={active ? [
        { label: 'VN-Index', value: `${formatVnNumber(active.index_value)} điểm`, color: '#B9262A' },
        { label: 'Giờ nhận (UTC+7)', value: time(active.received_at) },
        { label: 'Giờ SSI (UTC+7)', value: active.event_time ? time(active.event_time) : 'Không có trong bản tin' },
      ] : 'gap' in selected ? [
        { label: 'Từ (UTC+7)', value: time(rows[selected.gap[0]].received_at) },
        { label: 'Đến (UTC+7)', value: time(rows[selected.gap[1]].received_at) },
        { label: 'VN-Index', value: 'Không có bản ghi' },
      ] : []} />}
    </CardShell>
    <p className="text-xs text-[#6B5653]">Rê chuột hoặc chạm biểu đồ để xem giá trị và thời gian nhận (UTC+7). Có thể dùng phím ←/→, Home/End khi chọn biểu đồ.</p>
    <p className="text-xs text-[#6B5653]">Đường biểu diễn ngắt tại khoảng cách giữa hai bản ghi lớn hơn 5 phút; không nối suy diễn qua khoảng trống.</p>
    {data?.latest?.event_time && <p className="text-xs text-[#6B5653]">Thời gian sự kiện SSI gần nhất: {time(data.latest.event_time)}. Thời gian sự kiện và thời gian nhận được lưu riêng.</p>}
  </div>;
}
