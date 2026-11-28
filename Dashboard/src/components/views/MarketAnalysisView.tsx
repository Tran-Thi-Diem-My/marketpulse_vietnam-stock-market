import React, { useMemo, useState } from 'react';
import { REGIME_META } from '../../lib/financialLogic';
import type { MarketOverviewPayload, MarketRegimeType } from '../../types/market';
import {
  CumulativeAdLineChart,
  EqualWeightVsIndexChart,
  IndexVsBreadthChart,
  LiquidityVsBreadthChart,
  MarketRegimeTimeline,
  MarketTradingValueChart,
  UpDownTradingValueChart,
} from '../charts/InteractiveCharts';
import { CardShell, EmptyDataState } from '../ui/CardShell';
import { BenchmarkUnavailable } from '../BenchmarkUnavailable';

interface MarketAnalysisViewProps {
  overview: MarketOverviewPayload;
  isLoading: boolean;
}

type SessionWindow = 10 | 20 | 999;

export const MarketAnalysisView: React.FC<MarketAnalysisViewProps> = ({
  overview,
  isLoading,
}) => {
  const [windowSize, setWindowSize] = useState<SessionWindow>(999);

  const sliceTail = <T,>(arr: T[]): T[] =>
    windowSize === 999 ? arr : arr.slice(-windowSize);

  const regimeSummary = useMemo(() => {
    const history = sliceTail(overview.charts.regimeHistory);
    if (history.length === 0) return null;

    const counts: Record<MarketRegimeType, number> = {
      'Broad Rally': 0,
      'Narrow Rally': 0,
      Choppy: 0,
      Quiet: 0,
      'Broad Selloff': 0,
      Unclassified: 0,
    };

    for (const day of history) {
      counts[day.regime] = (counts[day.regime] || 0) + 1;
    }

    return { total: history.length, counts };
  }, [overview.charts.regimeHistory, windowSize]);

  return (
    <div className="space-y-4">
      {/* Control strip */}
      <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-[#7F1D1D]">
            Phân tích độ rộng & Chu kỳ thị trường
          </h2>
          <p className="text-xs text-[#6B5653] mt-0.5">
            Theo dõi đồng bộ tương quan giữa chỉ số, thanh khoản và phân bổ Market Regime theo số phiên.
          </p>
        </div>

        <div className="inline-flex items-center gap-1 p-1 bg-[#F6EFE7] rounded-xl self-start sm:self-auto">
          {(
            [
              { id: 10, label: '10 phiên' },
              { id: 20, label: '20 phiên' },
              { id: 999, label: 'Toàn bộ' },
            ] as const
          ).map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => setWindowSize(opt.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors whitespace-nowrap ${
                windowSize === opt.id
                  ? 'bg-white text-[#9E1A1E] shadow-xs'
                  : 'text-[#6B5653] hover:text-[#2A1817]'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Regime distribution summary */}
      <CardShell
        title="Thống kê phân bổ Market Regime"
        infoText="Tỷ trọng số phiên thuộc từng chế độ thị trường trong khoảng thời gian đang chọn."
      >
        {!regimeSummary ? (
          <EmptyDataState compact />
        ) : (
          <div className="space-y-4">
            <MarketRegimeTimeline
              data={sliceTail(overview.charts.regimeHistory)}
              isLoading={isLoading}
            />
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 pt-2 border-t border-[#F4ECE3]">
              {(Object.keys(REGIME_META) as MarketRegimeType[]).map((key) => {
                const meta = REGIME_META[key];
                const count = regimeSummary.counts[key] ?? 0;
                const pct = ((count / regimeSummary.total) * 100).toFixed(1);
                return (
                  <div
                    key={key}
                    className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3"
                  >
                    <div className="flex items-center gap-1.5">
                      <span
                        className="w-2.5 h-2.5 rounded-sm shrink-0"
                        style={{ backgroundColor: meta.color }}
                      />
                      <span className="text-xs font-bold text-[#2A1817] truncate">
                        {meta.label}
                      </span>
                    </div>
                    <p className="mt-1.5 font-mono tabular-nums text-base font-bold text-[#2A1817]">
                      {count} phiên{' '}
                      <span className="text-xs font-medium text-[#6B5653]">
                        ({pct}%)
                      </span>
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </CardShell>

      {/* Detailed charts 2x3 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <CardShell title={`${overview.metadata?.benchmarkLabel || 'Chỉ số đại diện'} và Net Breadth (%)`}>
          {overview.metadata?.comparisonScopeNote && <p className="mb-2 text-xs text-[#6B5653]">{overview.metadata.comparisonScopeNote}</p>}
          {!isLoading && overview.metadata?.board === 'ALL' && overview.charts.indexVsBreadth.length === 0 ? <BenchmarkUnavailable /> : <IndexVsBreadthChart
            indexLabel={overview.metadata?.benchmarkLabel || 'Chỉ số'}
            data={sliceTail(overview.charts.indexVsBreadth)}
            isLoading={isLoading}
          />}
        </CardShell>
        <CardShell title={`Equal-Weighted Return vs. ${overview.metadata?.benchmarkLabel || 'Chỉ số đại diện'}`}>
          {overview.metadata?.comparisonScopeNote && <p className="mb-2 text-xs text-[#6B5653]">{overview.metadata.comparisonScopeNote}</p>}
          {!isLoading && overview.metadata?.board === 'ALL' && overview.charts.equalWeightVsIndex.length === 0 ? <BenchmarkUnavailable /> : <EqualWeightVsIndexChart
            indexLabel={overview.metadata?.benchmarkLabel || 'Chỉ số'}
            data={sliceTail(overview.charts.equalWeightVsIndex)}
            isLoading={isLoading}
          />}
        </CardShell>
        <CardShell title="Cumulative A/D Line">
          <CumulativeAdLineChart
            data={sliceTail(overview.charts.cumulativeAdLine)}
            isLoading={isLoading}
          />
        </CardShell>
        <CardShell title="Up/Down Trading Value">
          <UpDownTradingValueChart
            data={sliceTail(overview.charts.upDownTradingValue)}
            isLoading={isLoading}
          />
        </CardShell>
        <CardShell title="Market Trading Value & MA20">
          <MarketTradingValueChart
            data={sliceTail(overview.charts.marketTradingValue)}
            isLoading={isLoading}
          />
        </CardShell>
        <CardShell title="Liquidity vs. Market Breadth">
          <LiquidityVsBreadthChart
            data={sliceTail(overview.charts.liquidityVsBreadth)}
            isLoading={isLoading}
          />
        </CardShell>
      </div>
    </div>
  );
};
