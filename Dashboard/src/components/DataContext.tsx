import { formatSignedDelta, formatVnNumber } from '../lib/financialLogic';
import type { MarketOverviewPayload } from '../types/market';

const INDICATORS: Record<string, string> = {
  net_breadth_pct: 'Net Breadth (%)', median_return_pct: 'Median Return (%)', ew_return_pct: 'EW Return (%)',
  ad_ratio: 'A/D Ratio', avg_absolute_return_pct: 'Average Absolute Return (%)', return_dispersion_pct: 'Return Dispersion (%)',
  up_down_value_ratio: 'Up/Down Trading Value Ratio', net_breadth_ma5: 'Net Breadth MA5 (%)', ad_line: 'Cumulative A/D Line',
};
export function DataContext({ overview }: { overview: MarketOverviewPayload }) {
  const meta = overview.metadata;
  if (!meta) return null;
  return <div className="space-y-3 mb-5">
    <div className="rounded-xl border border-[#EAE0D5] bg-white p-3 text-xs text-[#6B5653] leading-relaxed">
      <p className="font-bold text-[#7F1D1D]">EOD · {meta.tradingDate} · {meta.board} · {meta.industrySchema}</p>
      <p>{meta.isPreview ? 'Độ phủ lợi suất trong các mã có giá' : 'Độ phủ lợi suất'} {formatVnNumber(meta.returnCoveragePct)}% · {meta.nUnknownReturns}/{meta.nStocks} mã chưa xác định hướng.{meta.isPreview && ' Không phải độ phủ toàn bộ universe.'}</p>
      <p>Khối ngoại ròng {meta.foreignNetBillion != null ? formatSignedDelta(meta.foreignNetBillion) : 'chưa đủ dữ liệu tổng đầy đủ'}.
        {' '}Phần quan sát được: {formatSignedDelta(meta.observedForeignNetBillion)} tỷ đồng · coverage {formatVnNumber(meta.foreignCoveragePct)}%.</p>
      {!meta.benchmarkLabel && <p>ALL không có chỉ số đại diện. Chọn một sàn để so sánh EW Return và Net Breadth với chỉ số tương ứng.</p>}
      {meta.warnings.map(w => <p key={w}>{w}</p>)}
    </div>
    <details className="rounded-xl border border-[#EAE0D5] bg-white p-3"><summary className="cursor-pointer text-sm font-semibold text-[#7F1D1D]">9 chỉ báo thị trường · {meta.board}</summary>
      <div className="mt-3 grid grid-cols-2 md:grid-cols-3 gap-3">{Object.entries(INDICATORS).map(([key, label]) => <div key={key} className="bg-[#FBF8F4] p-3 rounded-lg"><p className="text-xs">{label}</p><p className="font-mono font-bold">{meta.indicatorSpecialValues?.[key] === 'INFINITY' ? '∞' : formatVnNumber(meta.indicators[key])}</p></div>)}</div>
    </details>
  </div>;
}
