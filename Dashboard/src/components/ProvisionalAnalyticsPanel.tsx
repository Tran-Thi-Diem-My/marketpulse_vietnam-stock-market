import { useEffect, useState } from 'react';
import { formatVnNumber } from '../lib/financialLogic';
import type { MarketApiResponse, ProvisionalMarketPayload } from '../types/market';

interface ProvisionalAnalyticsPanelProps {
  board: string;
  onBoardChange: (board: string) => void;
  refreshTrigger?: number;
}

function formatTimestampVn(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
  } catch {
    return iso;
  }
}

export function ProvisionalAnalyticsPanel({
  board,
  onBoardChange,
  refreshTrigger = 0,
}: ProvisionalAnalyticsPanelProps) {
  const [selectedDate, setSelectedDate] = useState<string>('');
  const [payload, setPayload] = useState<ProvisionalMarketPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const load = async () => {
      try {
        setLoading(true);
        const params = new URLSearchParams({ board });
        if (selectedDate) params.set('date', selectedDate);
        if (refreshTrigger > 0) params.set('refresh', 'true');
        const res = await fetch(`/api/market/provisional?${params}`, {
          signal: controller.signal,
          cache: 'no-store',
        });
        const json = (await res.json()) as MarketApiResponse<ProvisionalMarketPayload>;
        if (!active) return;
        if (res.ok && json.status === 'available' && json.data) {
          setPayload(json.data);
          setErrorMsg(null);
        } else {
          setErrorMsg(json.message || 'Chưa có bản công bố Sơ bộ (Provisional).');
        }
      } catch (err) {
        if (!active || controller.signal.aborted) return;
        setErrorMsg(err instanceof Error ? err.message : 'Không thể tải dữ liệu kênh Provisional.');
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
      controller.abort();
    };
  }, [board, selectedDate, refreshTrigger]);

  if (!payload && !loading && errorMsg) {
    return null;
  }

  const readyIndicators = payload?.indicators.filter(i => i.publicationStatus === 'PROVISIONAL' || i.publicationStatus === 'VERIFIED') ?? [];
  const blockedIndicators = payload?.indicators.filter(i => i.publicationStatus === 'BLOCKED') ?? [];

  return (
    <section
      aria-label="Latest Market Analytics — Provisional"
      data-testid="provisional-analytics-section"
      className="my-4 min-w-0 [overflow-wrap:anywhere] rounded-2xl border-2 border-amber-500/80 bg-[#FFFDF9] p-4 sm:p-5 shadow-xs space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-amber-200 pb-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center rounded-md bg-amber-600 px-2.5 py-0.5 text-xs font-bold text-white uppercase tracking-wide">
              PROVISIONAL · Kênh Sơ bộ Độc lập
            </span>
            <h2 className="text-base sm:text-lg font-bold text-[#2A1817]">
              Latest Market Analytics — Provisional
            </h2>
            {payload && (
              <span className="text-xs font-mono text-[#6B5653] bg-amber-100/80 px-2 py-0.5 rounded">
                Phiên: {payload.tradingDate} · Phạm vi: {payload.board}
              </span>
            )}
          </div>
          <p className="mt-1.5 text-xs sm:text-sm font-semibold text-amber-950 bg-amber-100/90 border border-amber-300 rounded-lg px-3 py-2" data-testid="provisional-disclosure-banner">
            “Kết quả sơ bộ được tính trên tập cổ phiếu có dữ liệu hợp lệ, chưa xác nhận khả năng đại diện đầy đủ cho toàn thị trường.”
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-xl bg-amber-100/70 p-1 border border-amber-300" role="group" aria-label="Bộ lọc sàn Provisional">
            {(['HOSE', 'HNX', 'UPCOM', 'ALL'] as const).map(scope => (
              <button
                key={scope}
                type="button"
                onClick={() => onBoardChange(scope)}
                className={`px-2.5 py-1 rounded-lg text-xs font-bold transition-colors ${
                  board === scope ? 'bg-[#9E1A1E] text-white' : 'text-[#5E403D] hover:bg-amber-200/60'
                }`}
              >
                {scope}
              </button>
            ))}
          </div>

          {payload && payload.availableDates.length > 0 && (
            <label className="text-xs font-semibold text-[#5E403D]">
              Phiên sơ bộ
              <select
                aria-label="Phiên Sơ bộ Provisional"
                value={selectedDate || payload.tradingDate}
                onChange={e => setSelectedDate(e.target.value)}
                className="ml-1.5 rounded-lg border border-amber-300 bg-white px-2.5 py-1 text-xs font-bold text-[#2A1817]"
              >
                {payload.availableDates.slice().reverse().map(d => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            </label>
          )}
        </div>
      </div>

      {payload?.fallbackWarning && (
        <p role="alert" className="rounded-lg bg-amber-100 border border-amber-400 px-3 py-2 text-xs font-semibold text-amber-950">
          {payload.fallbackWarning} (Release: {payload.releaseId})
        </p>
      )}
      {payload?.cloudSync?.errorMessage && (
        <p role="alert" data-testid="provisional-cloud-error" className="rounded-lg bg-red-50 border border-red-300 px-3 py-2 text-xs font-semibold text-red-900">
          {payload.cloudSync.errorMessage}
        </p>
      )}
      {payload?.cloudSync?.hostingNote && (
        <p data-testid="provisional-cloud-note" className="text-[11px] text-[#6B5653] bg-stone-100/90 border border-stone-200 rounded-lg px-3 py-1.5">
          Đồng bộ Cloud ({payload.cloudSync.status}): {payload.cloudSync.hostingNote}
        </p>
      )}

      {payload && (
        <>
          {/* Coverage & Provenance Metadata Row */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5 text-xs [&>div]:min-w-0">
            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3">
              <p className="text-[#6B5653]">Observed Coverage</p>
              <p className="mt-1 text-base font-mono font-bold text-[#9E1A1E]" data-testid="provisional-observed-coverage">
                {formatVnNumber(payload.coverage.observedCoveragePct)}%
              </p>
              <p className="text-[11px] text-[#6B5653]">
                {payload.coverage.validCount}/{payload.coverage.expectedCount} mã hợp lệ
              </p>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3">
              <p className="text-[#6B5653]">Expected / Valid / Unresolved</p>
              <p className="mt-1 text-sm font-mono font-bold text-[#2A1817]" data-testid="provisional-counts">
                {payload.coverage.expectedCount} / {payload.coverage.validCount} / {payload.coverage.unresolvedCount}
              </p>
              <p className="text-[11px] text-[#6B5653]">
                Eligible: {payload.coverage.eligibleCount ?? 'UNKNOWN (null)'}
              </p>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3">
              <p className="text-[#6B5653]">Tăng / Giảm / Đứng giá (Tập hợp lệ)</p>
              <p className="mt-1 text-sm font-mono font-bold" data-testid="provisional-direction-counts">
                <span className="text-[#15803D]">{payload.coverage.advancers} ↑</span>
                {' · '}
                <span className="text-[#B91C1C]">{payload.coverage.decliners} ↓</span>
                {' · '}
                <span className="text-[#B45309]">{payload.coverage.unchanged} =</span>
              </p>
              <p className="text-[11px] text-[#6B5653]">Không suy diễn mã thiếu thành đứng giá</p>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3">
              <p className="text-[#6B5653]">Publication & Policy</p>
              <p className="mt-1 font-mono font-bold text-amber-800" data-testid="provisional-pub-status">
                {payload.publicationStatus} · {payload.policyVersion}
              </p>
              <p className="text-[11px] text-[#6B5653] truncate" title={payload.releaseId}>
                Release: {payload.releaseId}
              </p>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3">
              <p className="text-[#6B5653]">Phiên kỳ vọng / Lịch sử xác nhận</p>
              <p className="mt-1 font-mono font-bold text-[#2A1817]">
                Kỳ vọng: {payload.expectedEodTradingDate ?? '—'}
              </p>
              <p className="text-[11px] text-[#6B5653]">
                Historical active: {payload.confirmedHistoricalThrough}
              </p>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3">
              <p className="text-[#6B5653]">Cập nhật & Kiểm tra</p>
              <p className="mt-1 text-[11px] font-mono font-semibold text-[#2A1817]">
                Publish: {formatTimestampVn(payload.lastSuccessfulUpdate)}
              </p>
              <p className="text-[11px] text-[#6B5653]">
                Checked: {formatTimestampVn(payload.lastChecked)}
              </p>
            </div>
          </div>

          {/* 7 Single-Day Provisional Indicators */}
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wider text-[#7F1D1D] mb-2">
              7 Chỉ báo Đơn phiên Đạt Readiness ({payload.board} · {payload.tradingDate} · PROVISIONAL)
            </h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-7 gap-2.5" data-testid="provisional-ready-indicators">
              {readyIndicators.map(item => (
                <div key={item.key} className="rounded-xl border border-amber-200 bg-white p-3 flex flex-col justify-between">
                  <div className="flex items-start justify-between gap-1">
                    <span className="text-xs font-semibold text-[#5E403D]">{item.label}</span>
                    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-900">
                      {item.publicationStatus}
                    </span>
                  </div>
                  <p className="mt-2 text-base font-mono font-bold text-[#2A1817]" data-testid={`prov-ind-${item.key}`}>
                    {item.specialValue === 'INFINITY'
                      ? '∞'
                      : item.value !== null
                        ? `${formatVnNumber(item.value)}${item.unit === '%' ? '%' : item.unit === '×' ? '×' : ''}`
                        : '—'}
                  </p>
                  <p className="mt-1 text-[11px] text-[#6B5653]">
                    {item.validCount}/{item.expectedCount} mã ({formatVnNumber(item.coveragePct)}%)
                  </p>
                </div>
              ))}
            </div>
          </div>

          {/* Blocked Historical-Dependent Indicators & Market Regime Readiness */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 pt-1">
            <div className="lg:col-span-2 rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3 text-xs" data-testid="provisional-regime-card">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-[#7F1D1D]">
                  Phân loại Market Regime ({payload.board} · {payload.tradingDate})
                </span>
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="rounded bg-stone-200 px-2 py-0.5 font-mono text-[11px] font-bold text-stone-800">
                    Official label: null
                  </span>
                  <span className="rounded bg-red-100 px-2 py-0.5 font-mono text-[11px] font-bold text-red-900" data-testid="provisional-regime-status">
                    {payload.marketRegime.displayStatus} ({payload.marketRegime.publicationStatus})
                  </span>
                </div>
              </div>
              <p className="mt-1.5 text-[#5E403D] leading-relaxed">
                {payload.marketRegime.explanation}
              </p>
              <p className="mt-1 text-[11px] text-[#6B5653]">
                Nguồn dữ liệu: {payload.dataSource} · Mã lý do gate: <code className="font-mono">{payload.marketRegime.reasonCode}</code>
              </p>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3 text-xs" data-testid="provisional-blocked-indicators">
              <p className="font-bold text-[#7F1D1D]">Chỉ báo Phụ thuộc Chuỗi Lịch sử (BLOCKED)</p>
              <div className="mt-2 space-y-1.5">
                {blockedIndicators.map(item => (
                  <div key={item.key} className="flex items-center justify-between border-b border-[#EAE0D5] pb-1">
                    <span className="font-medium text-[#5E403D]">{item.label}</span>
                    <span className="font-mono font-bold text-red-800" data-testid={`prov-blocked-${item.key}`}>
                      BLOCKED (null)
                    </span>
                  </div>
                ))}
              </div>
              <p className="mt-1.5 text-[11px] text-[#6B5653]">
                Không thay các giá trị thiếu hoặc BLOCKED bằng số 0.
              </p>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
