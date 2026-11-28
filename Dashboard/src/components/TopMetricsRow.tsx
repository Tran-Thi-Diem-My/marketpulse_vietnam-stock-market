import React from 'react';
import {
  ChevronRight,
  Coins,
  TrendingDown,
  TrendingUp,
  BarChart2,
  Activity,
} from 'lucide-react';
import {
  formatSignedDelta,
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
  REGIME_META,
} from '../lib/financialLogic';
import type {
  IndexMetric,
  LiquiditySummary,
  MarketStatusSummary,
} from '../types/market';

interface TopMetricsRowProps {
  indices: IndexMetric[];
  marketStatus: MarketStatusSummary | null;
  liquidity: LiquiditySummary | null;
  isLoading: boolean;
  onOpenAnalysis: () => void;
}

const SparklineSvg: React.FC<{
  values: number[];
  positive: boolean;
  isPrimary?: boolean;
}> = ({ values, positive, isPrimary }) => {
  if (!values || values.length < 2) {
    return (
      <div className="h-9 flex items-center text-[11px] text-[#9A8581]">
        Chưa có chuỗi xu hướng
      </div>
    );
  }

  const width = 160;
  const height = 36;
  const padY = 4;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;

  const points = values.map((v, i) => {
    const x = (i / (values.length - 1)) * width;
    const y = height - padY - ((v - min) / span) * (height - padY * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const strokeColor = positive ? '#16A34A' : '#DC2626';
  const fillId = isPrimary ? 'sparkPrimary' : positive ? 'sparkPos' : 'sparkNeg';

  const areaPoints = `0,${height} ${points.join(' ')} ${width},${height}`;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full h-9 overflow-visible"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={fillId} x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stopColor={strokeColor} stopOpacity="0.18" />
          <stop offset="100%" stopColor={strokeColor} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={areaPoints} fill={`url(#${fillId})`} />
      <polyline
        fill="none"
        stroke={strokeColor}
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
        points={points.join(' ')}
      />
    </svg>
  );
};

export const TopMetricsRow: React.FC<TopMetricsRowProps> = ({
  indices,
  marketStatus,
  liquidity,
  isLoading,
  onOpenAnalysis,
}) => {
  const supportedIndices = indices.filter(item => ['VNINDEX', 'HSX', 'HNX', 'UPCOM'].includes(item.id));
  const displayIndices: IndexMetric[] =
    supportedIndices.length > 0
      ? supportedIndices
      : [
          { id: 'VNINDEX', name: 'VN-Index', value: null, change: null, changePercent: null, sparkline: [], isPrimary: true },
          { id: 'HSX', name: 'HSX', value: null, change: null, changePercent: null, sparkline: [] },
          { id: 'HNX', name: 'HNX', value: null, change: null, changePercent: null, sparkline: [] },
          { id: 'UPCOM', name: 'UPCOM', value: null, change: null, changePercent: null, sparkline: [] },
        ];

  const hasStatus = Boolean(marketStatus && marketStatus.sentimentLabel);
  const statusTone = marketStatus?.tone ?? 'unknown';
  const statusReason = marketStatus?.regime === 'Unclassified' ? ({
    NO_RULE_MATCH: 'Đủ dữ liệu nhưng chưa khớp 5 trạng thái.',
    EARLIER_RULE_NOT_EVALUABLE: 'Một quy tắc ưu tiên chưa đủ dữ liệu để đánh giá.',
    INSUFFICIENT_FEATURES_OR_HISTORY: 'Thiếu đầu vào hoặc ngưỡng lịch sử phân loại.',
    DATA_QUALITY: 'Chưa đạt điều kiện chất lượng dữ liệu.',
  } as Record<string, string>)[marketStatus.classificationReason ?? ''] : undefined;

  const toneBoxClass =
    statusTone === 'positive'
      ? 'bg-[#DCFCE7]/85 text-[#15803D]'
      : statusTone === 'negative'
      ? 'bg-[#FEE2E2]/85 text-[#B91C1C]'
      : statusTone === 'neutral'
      ? 'bg-[#FEF9C3]/85 text-[#A16207]'
      : 'bg-[#F6EFE7] text-[#6B5653]';

  const exchangeMap = new Map(
    (liquidity?.byExchange ?? []).map((item) => [item.exchange, item]),
  );

  return (
    <div className="space-y-4">
      {/* Index cards and the official market status */}
      <div className={`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 ${displayIndices.length <= 3 ? 'xl:grid-cols-4' : 'xl:grid-cols-6'} gap-3.5`}>
        {displayIndices.map((idx) => {
          const isPrimary = idx.id === 'VNINDEX' || idx.isPrimary;
          const hasValue = idx.value !== null && idx.value !== undefined;
          const isUp = (idx.changePercent ?? 0) >= 0;

          return (
            <div
              key={idx.id}
              className={`rounded-2xl p-4 border transition-all duration-150 hover:-translate-y-0.5 flex flex-col justify-between min-h-[144px] ${
                isPrimary
                  ? 'bg-gradient-to-br from-[#FBE3E1] via-[#FDF0EE] to-[#FFFDFB] border-[#F0C8C4]'
                  : 'bg-white border-[#EAE0D5] hover:border-[#DFC9B8]'
              }`}
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13.5px] font-bold text-[#2A1817]">
                    {idx.name}
                  </span>
                </div>

                {isLoading ? (
                  <div className="mt-2 space-y-2">
                    <div className="h-7 w-24 rounded bg-[#EFE6DC] animate-pulse" />
                    <div className="h-4 w-28 rounded bg-[#F5EFE8] animate-pulse" />
                  </div>
                ) : hasValue ? (
                  <>
                    <div
                      className={`mt-1 font-mono tabular-nums text-[22px] font-bold tracking-tight leading-tight ${
                        isPrimary
                          ? isUp
                            ? 'text-[#B91C1C]'
                            : 'text-[#991B1B]'
                          : isUp
                          ? 'text-[#15803D]'
                          : 'text-[#2A1817]'
                      }`}
                    >
                      {formatVnNumber(idx.value, 2)}
                    </div>
                    <div
                      className={`mt-1 flex items-center gap-1 font-mono tabular-nums text-[12px] font-semibold ${
                        isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                      }`}
                    >
                      {isUp ? (
                        <TrendingUp className="w-3.5 h-3.5 shrink-0" />
                      ) : (
                        <TrendingDown className="w-3.5 h-3.5 shrink-0" />
                      )}
                      <span>
                        {formatSignedDelta(idx.change, 2)} (
                        {formatSignedPercent(idx.changePercent, 2)})
                      </span>
                    </div>
                  </>
                ) : (
                  <div className="mt-3">
                    <div className="font-mono tabular-nums text-[19px] font-semibold text-[#A8928D]">
                      —
                    </div>
                    <p className="text-[11.5px] text-[#8E7773] mt-0.5">
                      Chưa có dữ liệu
                    </p>
                  </div>
                )}
              </div>

              <div className="mt-2.5">
                {hasValue ? (
                  <SparklineSvg
                    values={idx.sparkline}
                    positive={isUp}
                    isPrimary={isPrimary}
                  />
                ) : (
                  <div className="h-6 border-b border-dashed border-[#E6D9CC]" />
                )}
              </div>
            </div>
          );
        })}

        {/* Market Status Card with subtle yellow star motif */}
        <div className="relative overflow-hidden rounded-2xl p-4 bg-gradient-to-br from-[#FFFDF9] to-[#FCF3DE]/60 border border-[#EAE0D5] hover:border-[#DFC9B8] transition-all duration-150 hover:-translate-y-0.5 flex flex-col justify-between min-h-[144px]">
          {/* Subtle yellow 5-point star corner accent */}
          <svg
            aria-hidden="true"
            viewBox="0 0 80 80"
            className="pointer-events-none absolute -right-2 -top-2 w-16 h-16 opacity-35"
          >
            <path
              d="M40 6 L48.5 27.5 L71.5 29.2 L53.8 43.8 L59.4 66.2 L40 53.8 L20.6 66.2 L26.2 43.8 L8.5 29.2 L31.5 27.5 Z"
              fill="#F6D365"
            />
          </svg>

          <div className="relative z-10">
            <span className="text-[13.5px] font-bold text-[#2A1817]">
              Trạng thái thị trường
            </span>
            {marketStatus?.tradingDate && <p className="mt-1 text-xs text-[#6B5653]">Đã xác nhận mới nhất · {marketStatus.tradingDate} · {marketStatus.board}</p>}

            {isLoading ? (
              <div className="mt-3 h-10 rounded-xl bg-[#EFE6DC] animate-pulse" />
            ) : hasStatus ? (
              <div
                className={`mt-2.5 px-3 py-2 rounded-xl flex items-center gap-2 font-bold text-[17px] ${toneBoxClass}`}
              >
                {statusTone === 'negative' ? (
                  <TrendingDown className="w-5 h-5 shrink-0" />
                ) : statusTone === 'neutral' || statusTone === 'unknown' ? (
                  <Activity className="w-5 h-5 shrink-0" />
                ) : (
                  <TrendingUp className="w-5 h-5 shrink-0" />
                )}
                <span className="truncate">{marketStatus?.sentimentLabel}</span>
              </div>
            ) : (
              <div className="mt-2.5 px-3 py-2.5 rounded-xl bg-[#F6EFE7] text-[#6B5653] text-xs font-semibold">
                Chưa có dữ liệu
              </div>
            )}
          </div>

          {!isLoading && statusReason && <p className="relative z-10 mt-2 text-xs text-[#6B5653]" title={marketStatus?.summaryText ?? undefined}>{statusReason}</p>}
          {!isLoading && marketStatus?.explanationSummary && <p className="relative z-10 mt-2 text-xs text-[#6B5653]">{marketStatus.explanationSummary}</p>}
          {!isLoading && !!marketStatus?.contradictingSignals?.length && <p className="relative z-10 mt-2 text-xs text-amber-800">Điều kiện chính khớp; có {marketStatus.contradictingSignals.length} tín hiệu xác nhận trái chiều.</p>}
          <button
            type="button"
            onClick={onOpenAnalysis}
            className="relative z-10 mt-3 pt-2 border-t border-[#EAE0D5]/80 flex items-center justify-between text-[12px] text-[#6B5653] hover:text-[#9E1A1E] transition-colors group"
          >
            <span className="truncate">
              Chi tiết:{' '}
              <strong className="font-semibold text-[#2A1817] group-hover:text-[#9E1A1E]">
                {marketStatus?.regime
                  ? REGIME_META[marketStatus.regime]?.label ?? marketStatus.regime
                  : 'Chưa xác định'}
              </strong>
            </span>
            <ChevronRight className="w-4 h-4 shrink-0 text-[#9A8581] group-hover:text-[#9E1A1E] group-hover:translate-x-0.5 transition-transform" />
          </button>
        </div>
      </div>

      {/* Row 2: Unified Market Liquidity Summary Bar */}
      <div className="bg-white border border-[#EAE0D5] rounded-2xl px-4 py-3.5 sm:px-5">
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-12 gap-4 items-center">
          {/* Total Trading Value */}
          <div className="xl:col-span-3 flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#FDF1F0] border border-[#F3D2CE] flex items-center justify-center text-[#B9262A] shrink-0">
              <BarChart2 className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-[12px] font-medium text-[#6B5653]">
                Giá trị khớp lệnh · phạm vi chọn
              </p>
              {liquidity?.totalValueBillionVnd !== null &&
              liquidity?.totalValueBillionVnd !== undefined ? (
                <div className="flex items-baseline gap-1.5 flex-wrap">
                  <span className="font-mono tabular-nums text-[19px] font-bold text-[#2A1817]">
                    {formatVnInteger(liquidity.totalValueBillionVnd)}
                  </span>
                  <span className="text-[12.5px] font-semibold text-[#2A1817]">
                    tỷ đồng
                  </span>
                  {liquidity.totalValueChangePercent !== null && (
                    <span
                      className={`font-mono tabular-nums text-[11.5px] font-semibold ${
                        liquidity.totalValueChangePercent >= 0
                          ? 'text-[#16A34A]'
                          : 'text-[#DC2626]'
                      }`}
                    >
                      {formatSignedPercent(liquidity.totalValueChangePercent)} so với phiên trước
                    </span>
                  )}
                </div>
              ) : (
                <p className="text-[13px] font-semibold text-[#9A8581] mt-0.5">
                  Chưa có dữ liệu
                </p>
              )}
            </div>
          </div>

          {/* Total Trading Volume */}
          <div className="xl:col-span-3 flex items-center gap-3 md:border-l md:border-[#EFE6DC] md:pl-4">
            <div className="w-10 h-10 rounded-xl bg-[#FDF1F0] border border-[#F3D2CE] flex items-center justify-center text-[#B9262A] shrink-0">
              <Coins className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-[12px] font-medium text-[#6B5653]">
                Khối lượng khớp lệnh · phạm vi chọn
              </p>
              {liquidity?.totalVolumeMillionShares !== null &&
              liquidity?.totalVolumeMillionShares !== undefined ? (
                <div className="flex items-baseline gap-1.5 flex-wrap">
                  <span className="font-mono tabular-nums text-[19px] font-bold text-[#2A1817]">
                    {formatVnNumber(liquidity.totalVolumeMillionShares, 1)}
                  </span>
                  <span className="text-[12.5px] font-semibold text-[#2A1817]">
                    triệu cổ phiếu
                  </span>
                  {liquidity.totalVolumeChangePercent !== null && (
                    <span
                      className={`font-mono tabular-nums text-[11.5px] font-semibold ${
                        liquidity.totalVolumeChangePercent >= 0
                          ? 'text-[#16A34A]'
                          : 'text-[#DC2626]'
                      }`}
                    >
                      {formatSignedPercent(liquidity.totalVolumeChangePercent)}
                    </span>
                  )}
                </div>
              ) : (
                <p className="text-[13px] font-semibold text-[#9A8581] mt-0.5">
                  Chưa có dữ liệu
                </p>
              )}
            </div>
          </div>

          {/* Breakdown by Exchange: HSX, HNX, UPCOM */}
          <div className="xl:col-span-6 grid grid-cols-1 sm:grid-cols-3 gap-3 xl:border-l xl:border-[#EFE6DC] xl:pl-4">
            {(['HSX', 'HNX', 'UPCOM'] as const).map((ex) => {
              const exData = exchangeMap.get(ex);
              const badgeColor =
                ex === 'HSX'
                  ? 'bg-[#FDE8E8] text-[#9E1A1E]'
                  : ex === 'HNX'
                  ? 'bg-[#FEF3C7] text-[#92400E]'
                  : 'bg-[#EDE9FE] text-[#5B21B6]';

              return (
                <div key={ex} className="flex flex-col justify-center">
                  <div className="mb-1">
                    <span
                      className={`inline-block px-2 py-0.5 rounded-md text-[11px] font-bold tracking-wide ${badgeColor}`}
                    >
                      {ex}
                    </span>
                  </div>
                  {exData &&
                  (exData.tradingValueBillionVnd !== null ||
                    exData.tradingVolumeMillionShares !== null) ? (
                    <div className="text-[12px] space-y-0.5 tabular-nums">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[#6B5653]">GTGD:</span>
                        <span className="font-mono font-bold text-[#2A1817]">
                          {formatVnInteger(exData.tradingValueBillionVnd)} tỷ
                        </span>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[#6B5653]">KLGD:</span>
                        <span className="font-mono font-bold text-[#2A1817]">
                          {formatVnNumber(exData.tradingVolumeMillionShares, 1)} triệu
                        </span>
                      </div>
                    </div>
                  ) : (
                    <p className="text-[12px] text-[#9A8581] font-medium">
                      Chưa có dữ liệu
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
