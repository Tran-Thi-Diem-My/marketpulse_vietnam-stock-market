import React, { useMemo, useState } from 'react';
import {
  formatSignedDelta,
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
} from '../../lib/financialLogic';
import {
  BASELINE_SESSIONS,
  buildSectorNarrative,
  computeSectorPeriodStats,
  marketPeriodTotals,
  PERIOD_LABEL,
  rankSectors,
  sectorNames,
  sectorStockBreakdown,
  turnoverTilt,
  type SectorPeriod,
  type SectorPeriodStat,
} from '../../lib/sectorAnalytics';
import type {
  MarketOverviewPayload,
  NavSectionId,
  SectorHistoryPoint,
} from '../../types/market';
import { HeatmapCard } from '../HeatmapCard';
import { NewsHighlightCard } from '../MoversAndNews';
import {
  MarketTurnoverUpShareChart,
  SectorConsensusBadge,
  SectorDivergingBars,
  SectorLiquidityTrendChart,
  SectorPerformanceLineChart,
  SectorShareShiftPanel,
  SectorStackedShareArea,
  SectorTreemap,
  SectorTurnoverDonut,
} from '../SectorVisuals';
import { CardShell, ChartSkeleton, EmptyDataState } from '../ui/CardShell';

type SectorTab = 'overview' | 'performance' | 'flow' | 'liquidity' | 'movers' | 'heatmap';
type BarMode = 'shareChange' | 'foreignObserved' | 'upShare';

interface SectorsFlowViewProps {
  overview: MarketOverviewPayload;
  board: string;
  date: string;
  onBoardChange: (board: string) => void;
  onDateChange: (date: string) => void;
  isLoading: boolean;
  newsIsLoading?: boolean;
  onSelectSymbol: (symbol: string) => void;
  onNavigate?: (section: NavSectionId) => void;
}

const TABS: Array<{ id: SectorTab; label: string }> = [
  { id: 'overview', label: 'Tổng quan' },
  { id: 'performance', label: 'Biểu đồ ngành' },
  { id: 'flow', label: 'Dòng tiền' },
  { id: 'liquidity', label: 'Thanh khoản' },
  { id: 'movers', label: 'Top tăng/giảm' },
  { id: 'heatmap', label: 'Bản đồ nhiệt' },
];

const PERIODS: Array<{ id: SectorPeriod; label: string }> = [
  { id: 'day', label: 'Ngày' },
  { id: 'week', label: 'Tuần (5P)' },
  { id: 'month', label: 'Tháng (20P)' },
];

export const SectorsFlowView: React.FC<SectorsFlowViewProps> = ({
  overview,
  board,
  date,
  onBoardChange,
  onDateChange,
  isLoading,
  newsIsLoading = false,
  onSelectSymbol,
  onNavigate,
}) => {
  const [tab, setTab] = useState<SectorTab>('overview');
  const [period, setPeriod] = useState<SectorPeriod>('day');
  const [selectedSector, setSelectedSector] = useState<string | null>(null);
  const [barMode, setBarMode] = useState<BarMode>('shareChange');
  const [chartWindow, setChartWindow] = useState<20 | 60 | 250>(20);

  const history = useMemo<SectorHistoryPoint[]>(() => {
    if (overview.sectorHistory && overview.sectorHistory.length > 0) return overview.sectorHistory;
    const d = overview.lastUpdated || '—';
    const total = overview.sectors.reduce((a, s) => a + s.tradingValueBillion, 0);
    return overview.sectors.map((s) => ({
      date: d,
      sector: s.sector,
      ewReturnPct: s.changePercent,
      medianReturnPct: null,
      stockCount: s.stockCount ?? s.advancers + s.decliners + s.unchanged + (s.unknownReturns || 0),
      advancers: s.advancers,
      decliners: s.decliners,
      unchanged: s.unchanged,
      unknownReturns: s.unknownReturns || 0,
      tradingValueBillion: s.tradingValueBillion,
      observedTradingValueBillion: s.tradingValueBillion,
      turnoverSharePct: total > 0 ? (s.tradingValueBillion / total) * 100 : null,
      upValueBillion: null,
      downValueBillion: null,
      foreignNetBillion: s.foreignNetBillion ?? null,
      observedForeignNetBillion: s.observedForeignNetBillion ?? null,
      foreignCoveragePct: s.foreignCoveragePct ?? null,
    }));
  }, [overview.sectorHistory, overview.sectors, overview.lastUpdated]);

  const stats = useMemo(() => computeSectorPeriodStats(history, period), [history, period]);
  const allSectors = useMemo(() => sectorNames(history), [history]);
  const activeSector = selectedSector && allSectors.includes(selectedSector) ? selectedSector : null;
  const toggleSector = (sector: string) => setSelectedSector((prev) => (prev === sector ? null : sector));

  const totals = useMemo(() => marketPeriodTotals(overview.charts, period), [overview.charts, period]);
  const tilt = useMemo(() => turnoverTilt(totals), [totals]);
  const topPositive = useMemo(() => rankSectors(stats, 'top', 5), [stats]);
  const topNegative = useMemo(() => rankSectors(stats, 'bottom', 5), [stats]);
  const narrative = useMemo(() => buildSectorNarrative(stats, period), [stats, period]);
  const sortedByValue = useMemo(
    () => [...stats].sort((a, b) => (b.tradingValueBillion ?? 0) - (a.tradingValueBillion ?? 0)),
    [stats],
  );
  const maxValue = useMemo(
    () => Math.max(1, ...stats.map((s) => s.tradingValueBillion ?? 0)),
    [stats],
  );

  const selectedStat = useMemo(
    () => stats.find((s) => s.sector === (activeSector || sortedByValue[0]?.sector)) ?? null,
    [stats, activeSector, sortedByValue],
  );
  const drillSector = activeSector || sortedByValue[0]?.sector || null;
  const stockRows = useMemo(
    () => (drillSector ? sectorStockBreakdown(overview.stocks, drillSector) : []),
    [overview.stocks, drillSector],
  );
  const topContribUp = useMemo(
    () => [...stockRows].filter((r) => (r.ewContributionPp ?? 0) > 0).sort((a, b) => b.ewContributionPp! - a.ewContributionPp!).slice(0, 3),
    [stockRows],
  );
  const topContribDown = useMemo(
    () => [...stockRows].filter((r) => (r.ewContributionPp ?? 0) < 0).sort((a, b) => a.ewContributionPp! - b.ewContributionPp!).slice(0, 3),
    [stockRows],
  );

  const sectorSymbols = useMemo(() => new Set(stockRows.map((s) => s.symbol)), [stockRows]);
  const filteredNews = useMemo(() => {
    if (!activeSector) return overview.news;
    const matched = overview.news.filter((item) => item.symbols?.some((sym) => sectorSymbols.has(sym)));
    return matched.length > 0 ? matched : overview.news;
  }, [overview.news, activeSector, sectorSymbols]);
  const hasSectorSpecificNews = useMemo(
    () => Boolean(activeSector && overview.news.some((item) => item.symbols?.some((sym) => sectorSymbols.has(sym)))),
    [overview.news, activeSector, sectorSymbols],
  );

  const showSection = (target: SectorTab) => tab === 'overview' || tab === target;

  const renderRankingTable = (title: string, rows: SectorPeriodStat[], positive: boolean) => (
    <CardShell
      title={title}
      infoText={`Xếp hạng theo lợi suất bình quân trọng số đều (EW Return) trong ${PERIOD_LABEL[period]}. Cột Δ tỷ trọng so với trung bình ${BASELINE_SESSIONS} phiên trước; không phải tiền ròng vào/ra.`}
    >
      {isLoading ? (
        <ChartSkeleton heightClass="h-[190px]" />
      ) : rows.length === 0 ? (
        <EmptyDataState
          compact
          label={positive ? 'Không có ngành tăng trong kỳ' : 'Không có ngành giảm trong kỳ'}
          hint="Chỉ liệt kê các ngành thực sự tăng (> 0%) hoặc giảm (< 0%)."
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead>
              <tr className="border-b border-[#EFE6DC] text-[#6B5653] font-semibold">
                <th className="py-2 text-left">Ngành</th>
                <th className="py-2 text-right">EW Return</th>
                <th className="py-2 text-right">GTGD (tỷ)</th>
                <th className="py-2 text-right">Δ tỷ trọng</th>
                <th className="py-2 text-right">Đồng thuận</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F4ECE3] tabular-nums">
              {rows.map((s) => (
                <tr
                  key={s.sector}
                  onClick={() => toggleSector(s.sector)}
                  className={`cursor-pointer transition-colors ${
                    activeSector === s.sector ? 'bg-[#FDF1F0]' : 'hover:bg-[#FBF8F4]'
                  }`}
                >
                  <td className="py-2 font-bold text-[#2A1817]">{s.sector}</td>
                  <td className={`py-2 text-right font-mono font-bold ${positive ? 'text-[#15803D]' : 'text-[#B91C1C]'}`}>
                    {formatSignedPercent(s.returnPct)}
                  </td>
                  <td className="py-2 text-right font-mono text-[#5E403D]">
                    {formatVnNumber(s.tradingValueBillion, 0)}
                  </td>
                  <td
                    className={`py-2 text-right font-mono font-semibold ${
                      s.shareChangePp == null
                        ? 'text-[#8E7773]'
                        : s.shareChangePp >= 0
                          ? 'text-[#15803D]'
                          : 'text-[#B91C1C]'
                    }`}
                  >
                    {s.shareChangePp == null ? '—' : `${formatSignedDelta(s.shareChangePp, 1)} đ%`}
                  </td>
                  <td className="py-2 text-right">
                    <SectorConsensusBadge stat={s} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </CardShell>
  );

  return (
    <div className="space-y-4">
      {/* Caution banner on taxonomy & money-flow semantics */}
      <div
        data-testid="sector-taxonomy-banner"
        className="rounded-2xl border border-[#F2C7C2] bg-[#FDF6F3] px-4 py-3 text-xs text-[#5E403D] leading-relaxed"
      >
        <p className="font-bold text-[#7F1D1D]">
          Hệ phân ngành đang dùng: {overview.metadata?.industrySchema || 'ICB cũ của SSI — 10 ngành'} · Chuẩn ICB 11 hiện hành: chưa nghiệm thu nguồn từng mã (0/1.517 mã VERIFIED)
        </p>
        <p className="mt-0.5">
          Theo hệ SSI cũ, <strong>Ngân hàng và Bất động sản đều nằm trong ngành Tài chính</strong>. Giá trị khớp lệnh nhóm cổ phiếu tăng/giảm phản ánh nơi thanh khoản tập trung, <strong>không phải dòng tiền mua/bán ròng</strong> vào hay rút khỏi ngành.
        </p>
      </div>

      {/* Sub-navigation + period/board/date/sector filters */}
      <div className="bg-white border border-[#EAE0D5] rounded-2xl p-3 flex flex-wrap items-center justify-between gap-3">
        <div role="tablist" aria-label="Điều hướng phân tích ngành" className="flex flex-wrap gap-1.5">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              onClick={() => setTab(item.id)}
              className={`px-3.5 py-1.5 rounded-xl text-[12.5px] font-bold transition-colors ${
                tab === item.id
                  ? 'bg-[#9E1A1E] text-white shadow-xs'
                  : 'bg-[#FBF8F4] text-[#5E403D] hover:bg-[#F3E8DD]'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex items-center gap-1 font-semibold text-[#5E403D]">
            <span>Sàn</span>
            <select
              aria-label="Sàn giao dịch ngành"
              value={board}
              onChange={(e) => onBoardChange(e.target.value)}
              className="rounded-lg border border-[#E6DACD] bg-[#FBF8F4] px-2 py-1 font-bold text-[#2A1817]"
            >
              {['HOSE', 'HNX', 'UPCOM', 'ALL'].map((b) => (
                <option key={b} value={b}>{b}</option>
              ))}
            </select>
          </label>

          <label className="flex items-center gap-1 font-semibold text-[#5E403D]">
            <span>Ngày</span>
            <select
              aria-label="Ngày phân tích ngành"
              value={date}
              onChange={(e) => onDateChange(e.target.value)}
              className="rounded-lg border border-[#E6DACD] bg-[#FBF8F4] px-2 py-1 font-mono font-bold text-[#2A1817]"
            >
              <option value="">{overview.lastUpdated || 'Mới nhất'}</option>
              {overview.metadata?.availableDates.slice().reverse().map((d) => (
                <option key={d} value={d}>{d}</option>
              ))}
            </select>
          </label>

          <label className="flex items-center gap-1 font-semibold text-[#5E403D]">
            <span>Ngành</span>
            <select
              aria-label="Lọc ngành ICB cũ"
              value={activeSector || ''}
              onChange={(e) => setSelectedSector(e.target.value || null)}
              className="rounded-lg border border-[#E6DACD] bg-[#FBF8F4] px-2 py-1 font-bold text-[#2A1817]"
            >
              <option value="">Tất cả ngành ({allSectors.length})</option>
              {allSectors.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>

          <div role="group" aria-label="Kỳ thống kê ngành" className="inline-flex rounded-xl bg-[#F6EFE7] p-0.5">
            {PERIODS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPeriod(p.id)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors ${
                  period === p.id ? 'bg-[#9E1A1E] text-white' : 'text-[#6B5653] hover:text-[#2A1817]'
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4">
          <p className="text-xs font-semibold text-[#6B5653]">Tổng GTGD khớp lệnh ({PERIOD_LABEL[period]})</p>
          <p className="mt-1 font-mono text-2xl font-extrabold text-[#2A1817] tabular-nums">
            {formatVnNumber(totals.totalValueBillion, 0)} <span className="text-sm font-semibold">tỷ đồng</span>
          </p>
          <p className="mt-1 text-xs font-mono">
            <span
              className={
                totals.totalChangePct == null
                  ? 'text-[#6B5653]'
                  : totals.totalChangePct >= 0
                    ? 'text-[#15803D] font-bold'
                    : 'text-[#B91C1C] font-bold'
              }
            >
              {formatSignedPercent(totals.totalChangePct)}
            </span>{' '}
            <span className="text-[#8E7773]">so với kỳ liền trước ({totals.sessions} phiên)</span>
          </p>
        </div>

        <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4">
          <p className="text-xs font-semibold text-[#6B5653]">GTGD nhóm cổ phiếu tăng giá</p>
          <p className="mt-1 font-mono text-2xl font-extrabold text-[#15803D] tabular-nums">
            {formatVnNumber(totals.upValueBillion, 0)} <span className="text-sm font-semibold">tỷ</span>
          </p>
          <p className="mt-1 text-xs text-[#6B5653]">
            Chiếm <span className="font-mono font-bold text-[#15803D]">{formatVnNumber(totals.upSharePct, 1)}%</span> tổng GTGD (không phải tiền vào ròng)
          </p>
        </div>

        <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4">
          <p className="text-xs font-semibold text-[#6B5653]">GTGD nhóm cổ phiếu giảm giá</p>
          <p className="mt-1 font-mono text-2xl font-extrabold text-[#B91C1C] tabular-nums">
            {formatVnNumber(totals.downValueBillion, 0)} <span className="text-sm font-semibold">tỷ</span>
          </p>
          <p className="mt-1 text-xs text-[#6B5653]">
            Chiếm <span className="font-mono font-bold text-[#B91C1C]">{formatVnNumber(totals.downSharePct, 1)}%</span> tổng GTGD (không phải tiền rút ròng)
          </p>
        </div>

        <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4">
          <p className="text-xs font-semibold text-[#6B5653]">Khối ngoại ròng & Cán cân GTGD</p>
          <p className="mt-1 font-mono text-lg font-extrabold text-[#2A1817] tabular-nums">
            {overview.metadata?.foreignNetBillion != null
              ? `${formatSignedDelta(overview.metadata.foreignNetBillion, 1)} tỷ`
              : `Quan sát: ${formatSignedDelta(overview.metadata?.observedForeignNetBillion, 1)} tỷ`}
          </p>
          <p className="mt-1 text-xs text-[#6B5653]">
            Coverage KN phiên: <span className="font-mono font-bold">{formatVnNumber(overview.metadata?.foreignCoveragePct, 1)}%</span> ·{' '}
            <span className="font-bold text-[#7F1D1D]">{tilt.label}</span>
          </p>
        </div>
      </div>

      {/* Main row matching the reference mockup: Sector Treemap + Diverging Bars + Donut */}
      {(showSection('heatmap') || showSection('flow') || showSection('liquidity')) && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
          <CardShell
            title="Bản đồ nhiệt ngành (GTGD & EW Return)"
            infoText="Diện tích tỉ lệ với giá trị khớp lệnh của ngành trong kỳ; màu thể hiện lợi suất bình quân trọng số đều (EW Return). Nhấn vào một ô để xem danh sách cổ phiếu trong ngành."
            className="xl:col-span-5"
          >
            {isLoading ? (
              <ChartSkeleton heightClass="h-[270px]" />
            ) : (
              <SectorTreemap stats={stats} selectedSector={activeSector} onSelectSector={toggleSector} />
            )}
          </CardShell>

          <CardShell
            title={
              barMode === 'shareChange'
                ? 'Thay đổi tỷ trọng GTGD theo ngành'
                : barMode === 'foreignObserved'
                  ? 'Khối ngoại ròng quan sát được theo ngành'
                  : 'Cán cân GTGD mã tăng / giảm trong ngành'
            }
            infoText="Thay cho biểu đồ 'GTGD ròng theo ngành' trong ảnh minh họa (vì khớp lệnh mỗi lệnh đều có người mua và người bán nên không có GTGD ròng). Chọn chỉ tiêu đã kiểm chứng ở góc phải."
            headerRight={
              <select
                aria-label="Chỉ tiêu thanh ngang ngành"
                value={barMode}
                onChange={(e) => setBarMode(e.target.value as BarMode)}
                className="h-7 px-2 rounded-lg bg-[#FBF8F4] border border-[#E6DACD] text-[11.5px] font-semibold text-[#2A1817]"
              >
                <option value="shareChange">Δ tỷ trọng vs TB 20P</option>
                <option value="foreignObserved">Khối ngoại quan sát</option>
                <option value="upShare">% GTGD mã tăng</option>
              </select>
            }
            className="xl:col-span-4"
          >
            {isLoading ? (
              <ChartSkeleton heightClass="h-[270px]" />
            ) : (
              <SectorDivergingBars
                stats={stats}
                mode={barMode}
                selectedSector={activeSector}
                onSelectSector={toggleSector}
              />
            )}
          </CardShell>

          <CardShell
            title="Tỷ trọng GTGD theo ngành"
            infoText="Tỷ trọng giá trị khớp lệnh của từng ngành trong phạm vi sàn và kỳ đã chọn. Tổng các ngành có dữ liệu đầy đủ bằng 100%."
            className="xl:col-span-3"
          >
            {isLoading ? (
              <ChartSkeleton heightClass="h-[270px]" />
            ) : (
              <SectorTurnoverDonut
                stats={stats}
                totalBillion={totals.totalValueBillion}
                selectedSector={activeSector}
                onSelectSector={toggleSector}
              />
            )}
          </CardShell>
        </div>
      )}

      {/* Drill-down: stocks in the selected / leading sector */}
      <CardShell
        title={`Cổ phiếu trong ngành: ${drillSector || '—'} (${stockRows.length} mã phiên ${overview.lastUpdated || '—'})`}
        infoText="Nhấn một ngành trên bất kỳ biểu đồ/bảng nào để đổi ngành. Đóng góp EW = lợi suất mã / số mã có lợi suất hợp lệ trong ngành (điểm phần trăm)."
        headerRight={
          activeSector ? (
            <button
              type="button"
              onClick={() => setSelectedSector(null)}
              className="px-2.5 py-1 rounded-lg text-xs font-semibold bg-[#FDF1F0] text-[#9E1A1E] hover:bg-[#FADBD8]"
            >
              Bỏ lọc ngành ({activeSector})
            </button>
          ) : undefined
        }
      >
        {isLoading ? (
          <ChartSkeleton heightClass="h-[210px]" />
        ) : stockRows.length === 0 ? (
          <EmptyDataState compact />
        ) : (
          <div className="space-y-3">
            {selectedStat && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#FBF8F4] border border-[#EFE6DC] px-3 py-2 text-xs">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="font-bold text-[#2A1817]">{selectedStat.sector}</span>
                  <span>EW ({PERIOD_LABEL[period]}): <strong>{formatSignedPercent(selectedStat.returnPct)}</strong></span>
                  <span>Net Breadth: <strong>{formatSignedPercent(selectedStat.netBreadthPct, 1)}</strong></span>
                  <span>GTGD mã tăng: <strong>{formatVnNumber(selectedStat.upValueSharePct, 1)}%</strong></span>
                  <SectorConsensusBadge stat={selectedStat} />
                </div>
                <div className="flex flex-wrap gap-2 font-mono text-[11.5px]">
                  {topContribUp.length > 0 && (
                    <span className="text-[#15803D]">
                      Kéo tăng EW: {topContribUp.map((r) => `${r.symbol} (${formatSignedDelta(r.ewContributionPp, 2)} đ%)`).join(', ')}
                    </span>
                  )}
                  {topContribDown.length > 0 && (
                    <span className="text-[#B91C1C]">
                      Kéo giảm EW: {topContribDown.map((r) => `${r.symbol} (${formatSignedDelta(r.ewContributionPp, 2)} đ%)`).join(', ')}
                    </span>
                  )}
                </div>
              </div>
            )}

            <div className="overflow-x-auto max-h-[280px]">
              <table className="w-full text-[12px]">
                <thead className="sticky top-0 bg-white">
                  <tr className="border-b border-[#EFE6DC] text-[#6B5653] font-semibold">
                    <th className="py-2 text-left">Mã</th>
                    <th className="py-2 text-left">Doanh nghiệp</th>
                    <th className="py-2 text-right">Sàn</th>
                    <th className="py-2 text-right">Close SSI</th>
                    <th className="py-2 text-right">% Thay đổi</th>
                    <th className="py-2 text-right">GTGD (tỷ)</th>
                    <th className="py-2 text-right">% GTGD ngành</th>
                    <th className="py-2 text-right">Đóng góp EW</th>
                    <th className="py-2 text-right">KN ròng (tỷ)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F4ECE3] tabular-nums">
                  {stockRows.slice(0, 15).map((row) => {
                    const isUp = (row.changePercent ?? 0) >= 0;
                    return (
                      <tr
                        key={`${row.exchange}-${row.symbol}`}
                        onClick={() => onSelectSymbol(row.symbol)}
                        className="hover:bg-[#FBF8F4] cursor-pointer"
                      >
                        <td className="py-2 font-mono font-bold text-[#9E1A1E]">{row.symbol}</td>
                        <td className="py-2 text-[#2A1817] max-w-[220px] truncate">{row.companyName}</td>
                        <td className="py-2 text-right font-mono text-[#6B5653]">{row.exchange}</td>
                        <td className="py-2 text-right font-mono">{formatVnNumber(row.price, 0)}</td>
                        <td
                          className={`py-2 text-right font-mono font-bold ${
                            row.changePercent == null ? 'text-[#8E7773]' : isUp ? 'text-[#15803D]' : 'text-[#B91C1C]'
                          }`}
                        >
                          {formatSignedPercent(row.changePercent)}
                        </td>
                        <td className="py-2 text-right font-mono">{formatVnNumber(row.tradingValueBillion, 2)}</td>
                        <td className="py-2 text-right font-mono">{formatVnNumber(row.sectorValueSharePct, 1)}%</td>
                        <td className="py-2 text-right font-mono">
                          {row.ewContributionPp == null ? '—' : `${formatSignedDelta(row.ewContributionPp, 2)} đ%`}
                        </td>
                        <td className="py-2 text-right font-mono">
                          {row.foreignNetBillion == null ? '—' : formatSignedDelta(row.foreignNetBillion, 2)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </CardShell>

      {/* Top positive / negative rankings + Stacked share + Share shift */}
      {(showSection('movers') || showSection('flow')) && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
          <div className="xl:col-span-4 space-y-4">
            {renderRankingTable('Ngành dẫn dắt tích cực (Top tăng)', topPositive, true)}
            {renderRankingTable('Ngành suy yếu (Top giảm)', topNegative, false)}
          </div>

          <div className="xl:col-span-4 space-y-4">
            <CardShell
              title="Diễn biến tỷ trọng GTGD các ngành lớn"
              infoText="Tỷ trọng giá trị khớp lệnh theo phiên của 5 ngành lớn nhất và nhóm còn lại."
            >
              {isLoading ? (
                <ChartSkeleton heightClass="h-[195px]" />
              ) : (
                <SectorStackedShareArea
                  history={history}
                  sessions={chartWindow}
                  onSelectSector={toggleSector}
                />
              )}
            </CardShell>

            <CardShell
              title="GTGD toàn thị trường & tỷ trọng nhóm tăng"
              infoText="Cột vàng là tổng giá trị khớp lệnh; đường đỏ là tỷ trọng GTGD thuộc các mã tăng giá trong phiên."
            >
              {isLoading ? (
                <ChartSkeleton heightClass="h-[195px]" />
              ) : (
                <MarketTurnoverUpShareChart charts={overview.charts} sessions={chartWindow} />
              )}
            </CardShell>
          </div>

          <div className="xl:col-span-4 space-y-4">
            <CardShell
              title="Dịch chuyển tỷ trọng giao dịch giữa các ngành"
              infoText="Thay thế cho sơ đồ 'Luân chuyển dòng tiền' trong ảnh mẫu: dữ liệu hiện có chỉ đo được ngành nào tăng hoặc giảm tỷ trọng khớp lệnh so với trung bình 20 phiên trước."
            >
              {isLoading ? (
                <ChartSkeleton heightClass="h-[195px]" />
              ) : (
                <SectorShareShiftPanel stats={stats} onSelectSector={toggleSector} />
              )}
            </CardShell>

            <CardShell
              title="Nhận định Ngành & Thanh khoản"
              infoText="Tổng hợp tự động bằng quy tắc từ dữ liệu thật của kỳ đang chọn: ngành dẫn dắt, nơi thanh khoản tập trung và mức độ đồng thuận."
            >
              <ul className="space-y-2 text-[12.5px] text-[#2A1817] leading-relaxed list-disc pl-4">
                {narrative.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </CardShell>
          </div>
        </div>
      )}

      {/* Multi-line sector performance & per-sector liquidity trend */}
      {(showSection('performance') || showSection('liquidity')) && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
          <CardShell
            title="Diễn biến lợi suất tích lũy theo ngành (EW Return)"
            infoText="Lợi suất tích lũy ghép theo ngày từ đầu cửa sổ hiển thị, tái cân bằng đều mỗi phiên trên các mã có lợi suất hợp lệ."
            headerRight={
              <div className="inline-flex rounded-lg bg-[#F6EFE7] p-0.5 text-[11px] font-bold">
                {([20, 60, 250] as const).map((w) => (
                  <button
                    key={w}
                    type="button"
                    onClick={() => setChartWindow(w)}
                    className={`px-2 py-0.5 rounded-md ${
                      chartWindow === w ? 'bg-[#9E1A1E] text-white' : 'text-[#6B5653]'
                    }`}
                  >
                    {w}P
                  </button>
                ))}
              </div>
            }
            className="xl:col-span-7"
          >
            {isLoading ? (
              <ChartSkeleton heightClass="h-[230px]" />
            ) : (
              <SectorPerformanceLineChart
                history={history}
                sessions={chartWindow}
                selectedSector={activeSector}
                onSelectSector={toggleSector}
              />
            )}
          </CardShell>

          <CardShell
            title={`Xu hướng thanh khoản ngành: ${drillSector || '—'} & MA20`}
            infoText="Cột là giá trị khớp lệnh theo phiên của ngành đang chọn; đường đậm là trung bình trượt 20 phiên."
            className="xl:col-span-5"
          >
            {isLoading || !drillSector ? (
              <ChartSkeleton heightClass="h-[230px]" />
            ) : (
              <SectorLiquidityTrendChart history={history} sector={drillSector} sessions={chartWindow} />
            )}
          </CardShell>
        </div>
      )}

      {/* Detailed liquidity, breadth & foreign table (preserves legacy E2E expectations) */}
      {(showSection('flow') || showSection('liquidity')) && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
          <div className="xl:col-span-5">
            <HeatmapCard
              items={activeSector ? overview.heatmap.filter((h) => h.sector === activeSector) : overview.heatmap}
              isLoading={isLoading}
              onSelectSymbol={onSelectSymbol}
              fullHeight
            />
          </div>

          <CardShell
            title="Thanh khoản & Độ rộng · ICB cũ 10 ngành"
            infoText="Giá trị khớp lệnh, EW Return, tỷ trọng GTGD mã tăng/giảm, độ rộng và khối ngoại theo ngành SSI cũ. Đây là mức độ hoạt động giao dịch, không phải tiền ròng vào ngành."
            className="xl:col-span-7"
          >
            {isLoading ? (
              <ChartSkeleton heightClass="h-[320px]" />
            ) : sortedByValue.length === 0 ? (
              <EmptyDataState />
            ) : (
              <div className="space-y-2.5 max-h-[520px] overflow-y-auto pr-1">
                {sortedByValue.map((sec) => {
                  const isUp = (sec.returnPct ?? 0) >= 0;
                  const widthPct = Math.max(4, ((sec.tradingValueBillion ?? 0) / maxValue) * 100);
                  const totalIssues = sec.advancers + sec.decliners + sec.unchanged + sec.unknownReturns || 1;
                  const advPct = (sec.advancers / totalIssues) * 100;
                  const unchPct = (sec.unchanged / totalIssues) * 100;
                  const decPct = (sec.decliners / totalIssues) * 100;
                  return (
                    <div
                      key={sec.sector}
                      onClick={() => toggleSector(sec.sector)}
                      className={`p-3 rounded-xl border cursor-pointer transition-colors ${
                        activeSector === sec.sector
                          ? 'bg-[#FDF1F0] border-[#F2C7C2]'
                          : 'bg-[#FBF8F4] border-[#EFE6DC] hover:border-[#DFC9B8]'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="font-bold text-[#2A1817] truncate">{sec.sector}</span>
                          <SectorConsensusBadge stat={sec} />
                        </div>
                        <div className="flex items-center gap-3 font-mono tabular-nums shrink-0">
                          <span className="text-xs font-semibold text-[#5E403D]">
                            {formatVnNumber(sec.tradingValueBillion, 0)} tỷ ({formatVnNumber(sec.sharePct, 1)}%)
                          </span>
                          <span className={`text-xs font-bold ${isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'}`}>
                            {formatSignedPercent(sec.returnPct)}
                          </span>
                        </div>
                      </div>

                      <div className="mt-2 h-2 w-full rounded-full bg-[#EAE0D5] overflow-hidden">
                        <div
                          className={`h-full rounded-full ${isUp ? 'bg-[#16A34A]' : 'bg-[#DC2626]'}`}
                          style={{ width: `${widthPct}%` }}
                        />
                      </div>

                      <div className="mt-2 flex flex-wrap items-center justify-between gap-3 text-[11px] text-[#6B5653]">
                        <div className="flex-1 min-w-[120px] h-1.5 rounded-full overflow-hidden flex bg-[#EAE0D5]">
                          <div className="bg-[#16A34A]" style={{ width: `${advPct}%` }} />
                          <div className="bg-[#D97706]" style={{ width: `${unchPct}%` }} />
                          <div className="bg-[#DC2626]" style={{ width: `${decPct}%` }} />
                        </div>
                        <span className="font-mono tabular-nums shrink-0">
                          Tăng {formatVnInteger(sec.advancers)} · Tham chiếu {formatVnInteger(sec.unchanged)} · Giảm {formatVnInteger(sec.decliners)} · Chưa rõ {sec.unknownReturns}
                        </span>
                      </div>

                      <p className="text-xs mt-1.5 text-[#6B5653]">
                        GTGD mã tăng: {formatVnNumber(sec.upValueBillion, 1)} tỷ ({formatVnNumber(sec.upValueSharePct, 1)}%) · GTGD mã giảm: {formatVnNumber(sec.downValueBillion, 1)} tỷ · Δ tỷ trọng: {sec.shareChangePp == null ? '—' : `${formatSignedDelta(sec.shareChangePp, 1)} đ%`}
                      </p>
                      <p className="text-xs mt-1 text-[#6B5653]">
                        Khối ngoại ròng: {sec.foreignNetBillion != null ? `${formatVnNumber(sec.foreignNetBillion)} tỷ` : 'chưa đủ dữ liệu tổng đầy đủ'} · Phần quan sát được: {formatVnNumber(sec.observedForeignNetBillion)} tỷ
                        {sec.foreignCoveragePct != null ? ` · coverage ${formatVnNumber(sec.foreignCoveragePct)}%` : ''}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </CardShell>
        </div>
      )}

      {/* Related news */}
      <div className="space-y-1">
        {activeSector && !hasSectorSpecificNews && (
          <p className="text-xs text-[#6B5653] px-1">
            Chưa có bài RSS gắn mã thuộc ngành {activeSector}; đang hiển thị tin nổi bật toàn thị trường.
          </p>
        )}
        <NewsHighlightCard
          news={filteredNews}
          isLoading={newsIsLoading}
          onViewMore={() => onNavigate?.('news')}
        />
      </div>
    </div>
  );
};
