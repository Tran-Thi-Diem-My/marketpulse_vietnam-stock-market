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
  return <div className="space-y-3 mb-5" data-testid="historical-analytics-section">
    <div className="rounded-xl border border-[#EAE0D5] bg-white p-3 text-xs text-[#6B5653] leading-relaxed">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
        <span className="inline-flex items-center rounded bg-[#9E1A1E]/10 px-2 py-0.5 text-[11px] font-bold text-[#9E1A1E]">
          {meta.isPreview ? `Preview Analytics · Chưa xác nhận (${meta.tradingDate})` : `Historical Analytics · Kênh Lịch sử Đã công bố (${meta.confirmedHistoricalThrough || meta.tradingDate})`}
        </span>
        {meta.releaseId && <span className="font-mono text-[11px] text-[#6B5653]">Release: {meta.releaseId}</span>}
      </div>
      <p className="font-bold text-[#7F1D1D]">EOD · {meta.tradingDate} · {meta.board} · {meta.industrySchema}</p>
      <p>{meta.isPreview ? 'Độ phủ lợi suất trong các mã có giá' : 'Độ phủ lợi suất'} {formatVnNumber(meta.returnCoveragePct)}% · {meta.nUnknownReturns}/{meta.nStocks} mã chưa xác định hướng.{meta.isPreview && ' Không phải độ phủ toàn bộ universe.'}</p>
      <p>Khối ngoại ròng {meta.foreignNetBillion != null ? formatSignedDelta(meta.foreignNetBillion) : 'chưa đủ dữ liệu tổng đầy đủ'}.
        {' '}Phần quan sát được: {formatSignedDelta(meta.observedForeignNetBillion)} tỷ đồng · coverage {formatVnNumber(meta.foreignCoveragePct)}%.</p>
      {!meta.benchmarkLabel && <p>ALL không có chỉ số đại diện. Chọn một sàn để so sánh EW Return và Net Breadth với chỉ số tương ứng.</p>}
      {meta.comparisonScopeNote && <p className="font-semibold">{meta.comparisonScopeNote}</p>}
      {meta.warnings.map(w => <p key={w}>{w}</p>)}
      <p className="text-[11px] text-[#6B5653] mt-1">
        {(meta.confirmedHistoricalThrough || '2026-11-17') > '2026-11-17'
          ? `Chính sách chất lượng đã phê duyệt: Nến BNW ngày 14/04/2026 (UPCOM) đã được cách ly có phê duyệt khỏi bản phân tích (raw gốc vẫn bảo toàn); chuỗi lịch sử xác nhận đã cập nhật đến ${meta.confirmedHistoricalThrough}.`
          : `Giới hạn chất lượng dữ liệu legacy: Nến BNW ngày 14/04/2026 (UPCOM) được giữ nguyên trong Quarantine Registry (chưa áp quarantine vào lịch sử chính thức); chuỗi lịch sử xác nhận dừng ở ${meta.confirmedHistoricalThrough || '2026-11-17'}, tách biệt hoàn toàn với kênh Provisional.`}
      </p>
    </div>
    <details className="rounded-xl border border-[#EAE0D5] bg-white p-3"><summary className="cursor-pointer text-sm font-semibold text-[#7F1D1D]">9 chỉ báo thị trường · {meta.board}</summary>
      <div className="mt-3 grid grid-cols-2 md:grid-cols-3 gap-3">{Object.entries(INDICATORS).map(([key, label]) => <div key={key} className="bg-[#FBF8F4] p-3 rounded-lg"><p className="text-xs">{label}</p><p className="font-mono font-bold">{meta.indicatorSpecialValues?.[key] === 'INFINITY' ? '∞' : formatVnNumber(meta.indicators[key])}</p></div>)}</div>
    </details>
  </div>;
}
