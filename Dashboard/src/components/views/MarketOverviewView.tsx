import React from 'react';
import { MessageSquareText } from 'lucide-react';
import type {
  MarketOverviewPayload,
  NavSectionId,
  StockQuoteItem,
} from '../../types/market';
import {
  CumulativeAdLineChart,
  EqualWeightVsIndexChart,
  IndexVsBreadthChart,
  LiquidityVsBreadthChart,
  MarketRegimeTimeline,
  MarketTradingValueChart,
  UpDownTradingValueChart,
} from '../charts/InteractiveCharts';
import { HeatmapCard } from '../HeatmapCard';
import { MoversTableCard, NewsHighlightCard } from '../MoversAndNews';
import { TopMetricsRow } from '../TopMetricsRow';
import { CardShell, EmptyDataState } from '../ui/CardShell';
import { BenchmarkUnavailable } from '../BenchmarkUnavailable';

interface MarketOverviewViewProps {
  overview: MarketOverviewPayload;
  isLoading: boolean;
  newsIsLoading?: boolean;
  onNavigate: (section: NavSectionId) => void;
  onSelectStock: (stock: StockQuoteItem) => void;
  onSelectSymbol: (symbol: string) => void;
}

export const MarketOverviewView: React.FC<MarketOverviewViewProps> = ({
  overview,
  isLoading,
  newsIsLoading,
  onNavigate,
  onSelectStock,
  onSelectSymbol,
}) => {
  return (
    <div className="space-y-4">
      {/* Tier 1 & Tier 2: Indices + Market Status + Exchange Liquidity */}
      <TopMetricsRow
        indices={overview.indices}
        marketStatus={overview.marketStatus}
        liquidity={overview.liquidity}
        isLoading={isLoading}
        onOpenAnalysis={() => onNavigate('explainability')}
      />

      {/* Tier 3: Main 12-column Analytics Grid (8 cols Left/Center + 4 cols Right) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Left/Center 8 columns: 6 Charts + Market Regime History + Commentary */}
        <div className="xl:col-span-8 space-y-4">
          {/* Charts Row 1 */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <CardShell
              title={`${overview.metadata?.benchmarkLabel || 'Chỉ số đại diện'} và Net Breadth`}
              infoText="Chỉ số (điểm, trục trái) và Net Breadth = (số mã tăng − số mã giảm) / số mã có lợi suất hợp lệ × 100 (%, trục phải), cùng phiên. Với ALL: benchmark VN-Index của HOSE; chỉ báo gộp cả ba sàn."
            >
              {overview.metadata?.comparisonScopeNote && <p className="mb-2 text-xs text-[#6B5653]">{overview.metadata.comparisonScopeNote}</p>}
              {!isLoading && overview.metadata?.board === 'ALL' && overview.charts.indexVsBreadth.length === 0 ? <BenchmarkUnavailable /> : <IndexVsBreadthChart
                indexLabel={overview.metadata?.benchmarkLabel || 'Chỉ số'}
                data={overview.charts.indexVsBreadth}
                isLoading={isLoading}
              />}
            </CardShell>

            <CardShell
              title={`Equal-Weighted Return vs. ${overview.metadata?.benchmarkLabel || 'Chỉ số đại diện'}`}
              infoText="So sánh lợi suất bình quân gia quyền đều với chỉ số cùng phiên. Với ALL: lợi suất cổ phiếu cả HOSE, HNX và UPCOM đối chiếu VN-Index của HOSE."
            >
              {overview.metadata?.comparisonScopeNote && <p className="mb-2 text-xs text-[#6B5653]">{overview.metadata.comparisonScopeNote}</p>}
              {!isLoading && overview.metadata?.board === 'ALL' && overview.charts.equalWeightVsIndex.length === 0 ? <BenchmarkUnavailable /> : <EqualWeightVsIndexChart
                indexLabel={overview.metadata?.benchmarkLabel || 'Chỉ số'}
                data={overview.charts.equalWeightVsIndex}
                isLoading={isLoading}
              />}
            </CardShell>
          </div>

          {/* Charts Row 2 */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <CardShell
              title="Cumulative A/D Line"
              infoText="Đường tích lũy Tăng/Giảm (Advance-Decline Line) cộng dồn hiệu số mã tăng và mã giảm qua các phiên."
            >
              <CumulativeAdLineChart
                data={overview.charts.cumulativeAdLine}
                isLoading={isLoading}
              />
            </CardShell>

            <CardShell
              title="Up/Down Trading Value"
              infoText="Phân tách giá trị giao dịch giữa nhóm cổ phiếu tăng giá (xanh) và nhóm cổ phiếu giảm giá (đỏ) qua từng phiên."
            >
              <UpDownTradingValueChart
                data={overview.charts.upDownTradingValue}
                isLoading={isLoading}
              />
            </CardShell>
          </div>

          {/* Charts Row 3 */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <CardShell
              title="Market Trading Value"
              infoText="Tổng giá trị giao dịch toàn thị trường theo phiên (tỷ đồng) đối chiếu với đường trung bình động 20 phiên (MA20)."
            >
              <MarketTradingValueChart
                data={overview.charts.marketTradingValue}
                isLoading={isLoading}
              />
            </CardShell>

            <CardShell
              title="Liquidity vs. Market Breadth"
              infoText="Tương quan giữa quy mô thanh khoản thị trường (cột, trục trái) và chỉ báo Net Breadth (đường, trục phải)."
            >
              <LiquidityVsBreadthChart
                data={overview.charts.liquidityVsBreadth}
                isLoading={isLoading}
              />
            </CardShell>
          </div>

          {/* Bottom Row: Market Regime History + Market Commentary */}
          <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-stretch">
            <CardShell
              title="Lịch sử Market Regime"
              infoText="Chuỗi phân loại trạng thái thị trường theo từng phiên dựa trên biến động chỉ số và độ rộng dòng tiền."
              className="md:col-span-7"
            >
              <MarketRegimeTimeline
                data={overview.charts.regimeHistory}
                isLoading={isLoading}
              />
            </CardShell>

            <section className="md:col-span-5 bg-white border border-[#EAE0D5] rounded-2xl p-4 sm:p-5 flex flex-col">
              <div className="flex items-center gap-2 mb-2.5">
                <MessageSquareText className="w-4 h-4 text-[#B9262A] shrink-0" />
                <h2 className="text-[15px] font-bold text-[#7F1D1D] tracking-tight">
                  Nhận định thị trường
                </h2>
              </div>

              {isLoading ? (
                <div className="space-y-2 flex-1">
                  <div className="h-3.5 bg-[#F5EFE8] rounded animate-pulse w-full" />
                  <div className="h-3.5 bg-[#F5EFE8] rounded animate-pulse w-11/12" />
                  <div className="h-3.5 bg-[#F5EFE8] rounded animate-pulse w-4/5" />
                </div>
              ) : overview.commentary ? (
                <p className="text-[13px] text-[#3B2624] leading-relaxed flex-1">
                  {overview.commentary}
                </p>
              ) : (
                <EmptyDataState
                  compact
                  hint="Nội dung nhận định được hiển thị khi nguồn dữ liệu thị trường sẵn sàng."
                />
              )}
            </section>
          </div>
        </div>

        {/* Right 4 columns: Heatmap + Movers Table + Highlight News */}
        <div className="xl:col-span-4 space-y-4">
          <HeatmapCard
            items={overview.heatmap}
            isLoading={isLoading}
            onSelectSymbol={onSelectSymbol}
          />

          <MoversTableCard
            stocks={overview.stocks}
            sectors={overview.sectors}
            isLoading={isLoading}
            onSelectStock={onSelectStock}
            onViewMore={() => onNavigate('stocks')}
          />

          <NewsHighlightCard
            news={overview.news}
            isLoading={newsIsLoading ?? isLoading}
            onViewMore={() => onNavigate('news')}
          />
        </div>
      </div>
    </div>
  );
};
