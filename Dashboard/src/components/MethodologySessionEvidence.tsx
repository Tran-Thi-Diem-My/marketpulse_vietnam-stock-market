import type { MarketOverviewPayload } from '../types/market';
import { formatVnNumber, REGIME_META } from '../lib/financialLogic';
import { INDICATOR_FIELDS } from '../lib/methodologyContent';

const THRESHOLDS: Record<string, string> = {
  breadth_q25: 'Ngưỡng thấp NB', breadth_q75: 'Ngưỡng cao NB', dispersion_q25: 'Ngưỡng thấp Dispersion',
  dispersion_q75: 'Ngưỡng cao Dispersion', aar_q25: 'Ngưỡng thấp AAR', aar_q75: 'Ngưỡng cao AAR',
  liquidity_ma20_previous: 'Nền thanh khoản 20 phiên trước (tỷ)', liquidity_ratio_20: 'Tỷ lệ thanh khoản / nền 20 phiên',
};
export function MethodologySessionEvidence({ overview, date }: { overview: MarketOverviewPayload; date?: string }) {
  const session = overview.methodology?.history.find(row => row.date === date);
  if (!session) return <p className="mt-3 text-xs text-[#6B5653]">Chưa có bằng chứng chỉ báo/ngưỡng cho phiên này. Không dùng dữ liệu phiên mới nhất thay thế.</p>;
  const line = (name: string, value: string) => <div key={name} className="flex justify-between gap-3 py-1 border-b border-[#F4ECE3]"><span className="text-[#6B5653]">{name}</span><span className="font-mono font-semibold text-right">{value}</span></div>;
  return <div className="mt-3 space-y-2 text-xs" data-testid="methodology-session-evidence">
    {line('Phiên / sàn', `${session.date} / ${overview.metadata?.board || '—'}`)}
    {line('Phân loại thực tế', REGIME_META[session.regime].label)}
    {line('Coverage / số mã hợp lệ', `${formatVnNumber(session.coveragePct)}% · ${session.nValid}/${session.nTotal}`)}
    {Object.entries(INDICATOR_FIELDS).map(([key, label]) => line(label, formatVnNumber(session.indicators[key])))}
    <p className="font-bold text-[#7F1D1D] pt-2">Ngưỡng thực tế từ lịch sử trước phiên</p>
    {Object.entries(THRESHOLDS).map(([key, label]) => line(label, formatVnNumber(
      key === 'liquidity_ma20_previous' && session.thresholds[key] != null ? session.thresholds[key]! / 1e9 : session.thresholds[key])))}
    <p className="pt-2" data-testid="methodology-session-reason">{session.reason}</p>
    {session.reasonCodes && <p className="text-[#8E7773]">{session.reasonCodes}</p>}
    <p className="text-[#6B5653]">Nhãn và chỉ báo được đọc từ pipeline EOD. Việc mở một thẻ quy tắc không phân loại lại phiên.</p>
  </div>;
}
