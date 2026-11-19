import { useEffect, useState } from 'react';

type Coverage = { board: string; trading_date: string; eligible: number; valid_prices: number; explicit_no_trade: number; unresolved: number; price_coverage_pct: number };
type Status = { status: string; latest_expected_trading_date: string | null; latest_available_trading_date: string | null; latest_synced_trading_date: string | null;
  api_health: string; calendar_health: string; stale: boolean; finished_at?: string; coverage: Coverage[] };

export function EodSyncStatus({ preview = false }: { preview?: boolean }) {
  const [data, setData] = useState<Status | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    const poll = async () => {
      try {
        const response = await fetch('/api/market/sync-status', { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error();
        setData(await response.json()); setError(false);
      } catch { if (!controller.signal.aborted) setError(true); }
    };
    void poll();
    const timer = setInterval(() => void poll(), 15000);
    return () => { controller.abort(); clearInterval(timer); };
  }, []);
  if (!data) return <div role="status" className="px-6 py-2 text-sm">{error ? 'Không đọc được trạng thái đồng bộ EOD.' : 'Đang đọc trạng thái đồng bộ EOD…'}</div>;
  const latestCoverage = data.coverage.filter(row => row.trading_date === data.latest_available_trading_date);
  return <section aria-label="Trạng thái đồng bộ EOD" className="mx-4 my-3 rounded-xl border border-[#DFD5C9] bg-white p-4 text-sm">
    <div className="flex flex-wrap gap-x-6 gap-y-2"><strong>EOD · {data.status}</strong><span>API: {data.api_health}</span>
      <span>Phiên kỳ vọng: {data.latest_expected_trading_date ?? 'Chưa xác minh lịch'}</span>
      <span>Nhận từ SSI: {data.latest_available_trading_date ?? 'Chưa kiểm tra'}</span>
      <span>Đã xác nhận: {data.latest_synced_trading_date ?? '—'}</span></div>
    {(data.stale || data.status === 'PARTIAL' || error) && <p role="status" className="mt-2 text-amber-800">{error ? 'Mất kết nối kiểm tra trạng thái. ' : ''}{preview ? 'Đang xem bản dữ liệu chưa xác nhận. Phiên đã xác nhận không thay đổi; đây là dữ liệu EOD.' : 'Dữ liệu mới chưa được xác nhận đầy đủ. Biểu đồ tiếp tục dùng phiên đã xác nhận; đây là dữ liệu EOD.'}</p>}
    {latestCoverage.length > 0 && <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-[#6B5653]">{latestCoverage.map(row => <span key={row.board}>{row.board}: giá hợp lệ {row.valid_prices}/{row.eligible} ({row.price_coverage_pct.toFixed(1)}%) · chưa xác minh {row.unresolved}</span>)}</div>}
    {data.finished_at && <p className="mt-2 text-xs text-[#6B5653]">Kiểm tra gần nhất: {new Date(data.finished_at).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}</p>}
  </section>;
}
