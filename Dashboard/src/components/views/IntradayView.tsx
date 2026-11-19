import { useEffect, useState } from 'react';
import { formatVnNumber } from '../../lib/financialLogic';
import { CardShell, ChartSkeleton, EmptyDataState } from '../ui/CardShell';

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
  useEffect(() => {
    const controller = new AbortController();
    let busy = false;
    setData(null);
    const update = async () => {
      if (busy) return;
      busy = true;
      try {
        const response = await fetch(`/api/market/intraday${date ? `?date=${date}` : ''}`, { signal: controller.signal });
        const payload = await response.json();
        if (!response.ok || payload.status !== 'available') throw new Error(payload.message || 'Không đọc được dữ liệu WebSocket.');
        setData(payload.data); setError(null);
      } catch (e) {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Không đọc được dữ liệu.');
      } finally { busy = false; }
    };
    void update();
    const interval = setInterval(update, 15000);
    return () => { controller.abort(); clearInterval(interval); };
  }, [date]);
  const rows = data?.series || [];
  const firstTime = rows.length ? Date.parse(rows[0].received_at) : 0;
  const lastTime = rows.length ? Date.parse(rows.at(-1)!.received_at) : 1;
  const min = rows.length ? Math.min(...rows.map(r => r.index_value)) : 0;
  const max = rows.length ? Math.max(...rows.map(r => r.index_value)) : 1;
  const padding = Math.max(.5, (max - min) * .1);
  const x = (t: number) => 70 + (t - firstTime) / Math.max(1, lastTime - firstTime) * 890;
  const y = (value: number) => 260 - (value - min + padding) / (max - min + padding * 2) * 230;
  const segments: Tick[][] = [];
  rows.forEach((row, index) => {
    if (!index || Date.parse(row.received_at) - Date.parse(rows[index - 1].received_at) > 5 * 60 * 1000) segments.push([]);
    segments.at(-1)!.push(row);
  });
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
        <svg role="img" aria-label="VN-Index theo thời điểm nhận dữ liệu SSI" viewBox="0 0 1000 310" className="w-full min-h-[230px]">
          {[0, .25, .5, .75, 1].map(f => { const value = min - padding + f * (max - min + padding * 2); return <g key={f}><line x1="70" x2="960" y1={y(value)} y2={y(value)} stroke="#EAE0D5" /><text x="62" y={y(value) + 4} textAnchor="end" fontSize="12">{formatVnNumber(value)}</text></g>; })}
          {segments.map((segment, index) => segment.length > 1 ? <polyline key={index} points={segment.map(r => `${x(Date.parse(r.received_at))},${y(r.index_value)}`).join(' ')} fill="none" stroke="#B9262A" strokeWidth="2" /> : <circle key={index} cx={x(Date.parse(segment[0].received_at))} cy={y(segment[0].index_value)} r="3" fill="#B9262A" />)}
          {[0, .25, .5, .75, 1].map(f => { const t = firstTime + f * (lastTime - firstTime); return <text key={f} x={x(t)} y="290" textAnchor="middle" fontSize="12">{time(new Date(t).toISOString())}</text>; })}
        </svg>}
    </CardShell>
    <p className="text-xs text-[#6B5653]">Đường biểu diễn ngắt tại khoảng cách giữa hai bản ghi lớn hơn 5 phút; không nối suy diễn qua khoảng trống.</p>
    {data?.latest?.event_time && <p className="text-xs text-[#6B5653]">Thời gian sự kiện SSI gần nhất: {time(data.latest.event_time)}. Thời gian sự kiện và thời gian nhận được lưu riêng.</p>}
  </div>;
}
