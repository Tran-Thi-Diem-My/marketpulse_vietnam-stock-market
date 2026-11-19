import React, { useMemo, useState } from 'react';
import { AlertCircle, ArrowRight, BarChart3, CheckCircle2, ChevronDown, ChevronUp, Clock, Database, GitBranch, HelpCircle, Layers, Settings, Sparkles, Target, TrendingUp } from 'lucide-react';
import {
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
  REGIME_META,
} from '../../lib/financialLogic';
import type {
  DataSourceStatus,
  MarketOverviewPayload,
  MarketRegimeType,
} from '../../types/market';

interface MethodologyViewProps {
  overview: MarketOverviewPayload;
  hasData: boolean;
  source: DataSourceStatus;
}

type MethodologyTabId =
  | 'overview'
  | 'pipeline'
  | 'indicators'
  | 'regimes'
  | 'architecture';

import { MethodologySessionEvidence } from '../MethodologySessionEvidence';
import { INDICATORS, ARCHITECTURE_LAYERS, SIGNAL_GROUPS, REGIME_PROCESS_STEPS, REGIMES, DATA_PIPELINE_STEPS, VERIFICATION_PRINCIPLES, RETURN_POLICY, RETURN_METHOD } from '../../lib/methodologyContent';

export const MethodologyView: React.FC<MethodologyViewProps> = ({
  overview,
  hasData,
  source,
}) => {
  const [activeTab, setActiveTab] = useState<MethodologyTabId>('overview');
  const [selectedLayerId, setSelectedLayerId] = useState<'L3' | 'L2' | 'L1' | 'L0'>('L3');

  // Accordion & Data Lineage state for 8 indicators
  const [expandedIndicatorIds, setExpandedIndicatorIds] = useState<string[]>([]);
  const [lineageIndicatorId, setLineageIndicatorId] = useState<string>('2.1');

  // Interactive Regime Process step & 5 Expandable Regime cards + Session selector
  const [activeProcessStep, setActiveProcessStep] = useState<number>(1);
  const [selectedRegimeKey, setSelectedRegimeKey] = useState<MarketRegimeType>('Broad Rally');
  const [selectedSessionDate, setSelectedSessionDate] = useState<string>('');

  // Derive real session dates & snapshots from connected overview charts (zero fake data)
  const availableSessions = useMemo(() => {
    if (!hasData) return [];
    const map = new Map<
      string,
      {
        date: string;
        vnIndex?: number;
        netBreadth?: number;
        equalWeightReturnPct?: number;
        vnIndexReturnPct?: number;
        cumulativeAd?: number;
        upValueBillion?: number;
        downValueBillion?: number;
        regime?: MarketRegimeType;
      }
    >();

    for (const pt of overview.charts.indexVsBreadth) {
      map.set(pt.date, {
        ...(map.get(pt.date) ?? { date: pt.date }),
        vnIndex: pt.vnIndex,
        netBreadth: pt.netBreadth,
      });
    }
    for (const pt of overview.charts.equalWeightVsIndex) {
      map.set(pt.date, {
        ...(map.get(pt.date) ?? { date: pt.date }),
        equalWeightReturnPct: pt.equalWeightReturnPct,
        vnIndexReturnPct: pt.vnIndexReturnPct,
      });
    }
    for (const pt of overview.charts.cumulativeAdLine) {
      map.set(pt.date, {
        ...(map.get(pt.date) ?? { date: pt.date }),
        cumulativeAd: pt.cumulativeAd,
      });
    }
    for (const pt of overview.charts.upDownTradingValue) {
      map.set(pt.date, {
        ...(map.get(pt.date) ?? { date: pt.date }),
        upValueBillion: pt.upValueBillion,
        downValueBillion: pt.downValueBillion,
      });
    }
    for (const pt of overview.charts.regimeHistory) {
      map.set(pt.date, {
        ...(map.get(pt.date) ?? { date: pt.date }),
        regime: pt.regime,
      });
    }

    return Array.from(map.values()).sort((a, b) => a.date.localeCompare(b.date));
  }, [overview.charts, hasData]);

  const effectiveSession = useMemo(() => {
    if (availableSessions.length === 0) return null;
    if (selectedSessionDate) {
      const found = availableSessions.find((s) => s.date === selectedSessionDate);
      if (found) return found;
    }
    return availableSessions[availableSessions.length - 1];
  }, [availableSessions, selectedSessionDate]);

  const activeLineageIndicator = useMemo(
    () => INDICATORS.find((ind) => ind.id === lineageIndicatorId) ?? INDICATORS[0],
    [lineageIndicatorId],
  );

  const activeProcessStepObj =
    REGIME_PROCESS_STEPS.find((s) => s.step === activeProcessStep) ??
    REGIME_PROCESS_STEPS[0];

  const tabs: Array<{ id: MethodologyTabId; label: string }> = [
    { id: 'overview', label: 'Tổng quan' },
    { id: 'pipeline', label: 'Dữ liệu & Xử lý' },
    { id: 'indicators', label: 'Bộ chỉ báo' },
    { id: 'regimes', label: 'Phân loại trạng thái thị trường' },
    { id: 'architecture', label: 'Kiến trúc phân tích' },
  ];

  const toggleIndicatorAccordion = (id: string) => {
    setExpandedIndicatorIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
    setLineageIndicatorId(id);
  };

  const handleOpenIndicatorFromOverview = (id: string) => {
    setExpandedIndicatorIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
    setLineageIndicatorId(id);
    setActiveTab('indicators');
  };

  const handleOpenRegimeFromOverview = (regimeKey: MarketRegimeType) => {
    setSelectedRegimeKey(regimeKey);
    setActiveTab('regimes');
  };

  return (
    <div className="space-y-4">
      <section className="rounded-2xl bg-[#FFF9ED] border border-[#EAD9B8] p-4 text-xs leading-relaxed" data-testid="methodology-return-policy">
        <p className="font-bold text-[#7F1D1D]">Phương pháp đang áp dụng: {RETURN_METHOD}</p>
        <p>{RETURN_POLICY}</p>
        <p>Tỷ lệ thay đổi SSI không mặc nhiên là tổng lợi suất đầu tư đã điều chỉnh. Nhóm ngành hiện dùng ICB cũ SSI 10 ngành; ICB 11 chưa có coverage xác minh.</p>
        <p>Nội dung có 9 chỉ báo, gồm Return Dispersion; ví dụ minh họa công thức không phải số liệu thị trường thực tế.</p>
      </section>
      {/* Segmented Navigation Pill Tabs */}
      <div
        role="tablist"
        aria-label="Phân mục phương pháp và mô hình phân tích"
        className="flex flex-wrap items-center gap-2"
      >
        {tabs.map((tab) => {
          const isActive = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => setActiveTab(tab.id)}
              className={`px-4 py-2 rounded-xl text-[13px] font-semibold transition-all duration-150 whitespace-nowrap ${
                isActive
                  ? 'bg-[#9E1A1E] text-white shadow-[0_4px_12px_rgba(158,26,30,0.22)]'
                  : 'bg-white border border-[#EAE0D5] text-[#5E403D] hover:border-[#DFC9B8] hover:text-[#7F1D1D]'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* =================================================================== */}
      {/* TAB 1: TỔNG QUAN (Layout faithful to reference image)               */}
      {/* =================================================================== */}
      {activeTab === 'overview' && (
        <div className="space-y-4">
          {/* Hero Intro Card */}
          <section className="relative overflow-hidden bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6">
            <svg
              aria-hidden="true"
              viewBox="0 0 320 120"
              className="pointer-events-none absolute right-0 top-0 w-72 h-28 opacity-35"
            >
              <path d="M60 0 C130 58, 220 18, 320 62 L320 0 Z" fill="#FCE8E6" />
              <path
                d="M268 18 Q269.5 18 271 22 L275.5 34 Q276.5 36.2 279 36.4 L291.5 37.4 Q295 37.8 295 39.2 Q295 40.6 292 43 L282 50.6 Q280 52.2 280.6 54.6 L283.8 66.5 Q284.6 70 283.2 70.6 Q281.8 71.2 279 69 L269.6 62 Q268 60.8 266.4 62 L257 69 Q254.2 71.2 252.8 70.6 Q251.4 70 252.2 66.5 L255.4 54.6 Q256 52.2 254 50.6 L244 43 Q241 40.6 241 39.2 Q241 37.8 244.5 37.4 L257 36.4 Q259.5 36.2 260.5 34 L265 22 Q266.5 18 268 18 Z"
                fill="#FDE047"
              />
            </svg>

            <div className="relative z-10 grid grid-cols-1 xl:grid-cols-12 gap-6 items-center">
              <div className="xl:col-span-7 flex flex-col sm:flex-row items-start sm:items-center gap-5">
                <div className="w-32 h-28 shrink-0 flex items-center justify-center rounded-2xl bg-[#FBF8F4] border border-[#F0E6DC] p-2">
                  <svg viewBox="0 0 132 108" className="w-full h-full" aria-hidden="true">
                    <defs>
                      <linearGradient id="methFlagGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                        <stop offset="0%" stopColor="#B91C1C" />
                        <stop offset="60%" stopColor="#DF4A45" />
                        <stop offset="100%" stopColor="#F29B93" />
                      </linearGradient>
                    </defs>
                    <path
                      d="M14 26 C42 8, 76 40, 114 14 L104 68 C70 90, 38 60, 10 78 Z"
                      fill="url(#methFlagGrad)"
                      opacity="0.9"
                    />
                    <path
                      d="M66 23 Q67 23 68 25.5 L71 33 Q71.6 34.5 73.2 34.7 L81.2 35.3 Q83.6 35.6 83.6 36.5 Q83.6 37.4 81.6 39 L75.2 44 Q73.8 45 74.3 46.6 L76.4 54.4 Q77 56.6 76 57 Q75 57.4 73.2 56 L67.2 51.4 Q66 50.5 64.8 51.4 L58.8 56 Q57 57.4 56 57 Q55 56.6 55.6 54.4 L57.7 46.6 Q58.2 45 56.8 44 L50.4 39 Q48.4 37.4 48.4 36.5 Q48.4 35.6 50.8 35.3 L58.8 34.7 Q60.4 34.5 61 33 L64 25.5 Q65 23 66 23 Z"
                      fill="#FDE047"
                    />
                    <rect x="34" y="76" width="12" height="22" rx="2.5" fill="#EF8B82" />
                    <rect x="52" y="66" width="12" height="32" rx="2.5" fill="#DC443E" />
                    <rect x="70" y="54" width="12" height="44" rx="2.5" fill="#C42529" />
                    <rect x="88" y="42" width="12" height="56" rx="2.5" fill="#9E1A1E" />
                  </svg>
                </div>

                <div className="space-y-2">
                  <h2 className="text-[19px] sm:text-[21px] font-extrabold text-[#7F1D1D] tracking-tight">
                    VietPulse – Giải mã nhịp thị trường chứng khoán Việt Nam
                  </h2>
                  <p className="text-[13px] text-[#3B2624] leading-relaxed">
                    VietPulse là hệ thống phân tích thị trường chứng khoán Việt Nam dựa trên dữ liệu giao dịch thực tế, tập trung đánh giá độ rộng thị trường, mức độ biến động, thanh khoản và sự đồng thuận giữa các cổ phiếu.
                  </p>
                  <p className="text-[13px] text-[#5E403D] leading-relaxed">
                    Thay vì chỉ quan sát mức tăng hoặc giảm của VN-Index, VietPulse kết hợp nhiều chỉ báo định lượng nhằm đánh giá liệu xu hướng thị trường có đang được hỗ trợ bởi phần lớn cổ phiếu hay chỉ tập trung ở một số mã có ảnh hưởng lớn đến chỉ số.
                  </p>
                </div>
              </div>

              <div className="xl:col-span-5">
                <h3 className="text-[15px] font-bold text-[#7F1D1D] mb-2.5">
                  Giá trị mang lại
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  {[
                    { icon: Target, label: 'Đánh giá nhanh bức tranh tổng thể' },
                    { icon: Layers, label: 'Hiểu rõ động lực thị trường' },
                    { icon: TrendingUp, label: 'Hỗ trợ ra quyết định có cơ sở' },
                  ].map((val) => {
                    const Icon = val.icon;
                    return (
                      <div
                        key={val.label}
                        className="rounded-xl bg-[#FBF8F4] border border-[#EFE6DC] p-3.5 flex flex-col items-center text-center justify-center gap-2 hover:border-[#DFC9B8] transition-colors"
                      >
                        <div className="w-8 h-8 rounded-lg bg-[#FDF1F0] text-[#B9262A] flex items-center justify-center">
                          <Icon className="w-4 h-4" />
                        </div>
                        <p className="text-[12px] font-semibold text-[#2A1817] leading-snug">
                          {val.label}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          </section>

          {/* Middle Row: 4-Layer Architecture Pyramid + 8 Indicators List */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-stretch">
            <section className="xl:col-span-6 bg-white border border-[#EAE0D5] rounded-2xl p-5 flex flex-col justify-between">
              <div className="flex items-center justify-between gap-2 mb-4">
                <h2 className="text-[16px] font-bold text-[#7F1D1D]">
                  1. Hệ thống phân tích tài chính
                </h2>
                <button
                  type="button"
                  onClick={() => setActiveTab('architecture')}
                  className="text-xs font-semibold text-[#9E1A1E] hover:underline whitespace-nowrap"
                >
                  Chi tiết kiến trúc →
                </button>
              </div>

              <div className="space-y-3 my-auto">
                {ARCHITECTURE_LAYERS.map((layer, index) => {
                  const isSelected = selectedLayerId === layer.id;
                  const widthClasses = [
                    'w-[62%] sm:w-[44%]',
                    'w-[74%] sm:w-[46%]',
                    'w-[86%] sm:w-[48%]',
                    'w-[96%] sm:w-[50%]',
                  ];
                  const paletteClasses = [
                    'bg-gradient-to-r from-[#9E1A1E] to-[#C8373B] text-white border-[#9E1A1E]',
                    'bg-gradient-to-r from-[#F6D6D3] to-[#FCE9E7] text-[#7F1D1D] border-[#EEB9B4]',
                    'bg-gradient-to-r from-[#FDEFC7] to-[#FEF6DC] text-[#5C3D0E] border-[#F2D583]',
                    'bg-gradient-to-r from-[#F7EFE6] to-[#FBF7F2] text-[#2A1817] border-[#E5D7C8]',
                  ];
                  const dotColors = ['#B9262A', '#DC6B67', '#D99B16', '#9A8581'];

                  return (
                    <div
                      key={layer.id}
                      onClick={() => setSelectedLayerId(layer.id)}
                      className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5 sm:gap-0 cursor-pointer group"
                    >
                      <div
                        className={`${widthClasses[index]} mx-auto sm:mx-0 shrink-0 rounded-xl border px-3.5 py-2.5 transition-transform duration-150 group-hover:scale-[1.015] ${paletteClasses[index]} ${
                          isSelected ? 'ring-2 ring-[#9E1A1E]/25' : ''
                        }`}
                      >
                        <p className="text-[13px] font-extrabold leading-tight">
                          {layer.layerLabel}
                        </p>
                        <p className="text-[11.5px] font-medium opacity-90 leading-snug mt-0.5">
                          {layer.shortTitle}
                        </p>
                      </div>

                      <div className="hidden sm:flex items-center px-1.5 shrink-0">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: dotColors[index] }}
                        />
                        <span className="w-5 h-[1.5px] bg-[#E2D6C9]" />
                      </div>

                      <div
                        className={`flex-1 rounded-xl border px-3 py-2 text-[11.5px] leading-relaxed transition-colors ${
                          isSelected
                            ? 'bg-[#FDFBF8] border-[#DFC9B8] text-[#2A1817]'
                            : 'bg-[#FBF8F4] border-[#EFE6DC] text-[#5E403D]'
                        }`}
                      >
                        {layer.description}
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            {/* Right 6 cols: 8 Indicators (click opens accordion + data lineage) */}
            <section className="xl:col-span-6 bg-white border border-[#EAE0D5] rounded-2xl p-5 flex flex-col">
              <div className="flex items-center justify-between gap-2 mb-3">
                <h2 className="text-[16px] font-bold text-[#7F1D1D]">
                  2. Bộ chỉ báo phân tích (9 chỉ báo)
                </h2>
                <button
                  type="button"
                  onClick={() => setActiveTab('indicators')}
                  className="text-xs font-semibold text-[#9E1A1E] hover:underline whitespace-nowrap"
                >
                  Mở Accordion & Data Lineage →
                </button>
              </div>

              <div className="divide-y divide-[#F3ECE4] flex-1">
                {INDICATORS.map((ind) => {
                  const Icon = ind.icon;
                  return (
                    <button
                      key={ind.id}
                      type="button"
                      onClick={() => handleOpenIndicatorFromOverview(ind.id)}
                      className="w-full py-2.5 flex items-center justify-between gap-3 text-left hover:bg-[#FBF8F4] px-2 -mx-2 rounded-xl transition-colors group"
                    >
                      <div className="flex items-center gap-2.5 min-w-0 sm:w-[46%] shrink-0">
                        <div
                          className={`w-7 h-7 rounded-lg border ${ind.iconBg} ${ind.iconColor} ${ind.iconBorder} flex items-center justify-center shrink-0 shadow-xs transition-transform group-hover:scale-105`}
                        >
                          <Icon className="w-3.5 h-3.5" />
                        </div>
                        <span className="text-[13px] font-bold text-[#2A1817] group-hover:text-[#9E1A1E] truncate">
                          {ind.title}
                        </span>
                      </div>
                      <p className="text-[12px] text-[#5E403D] flex-1 text-left sm:border-l sm:border-[#EFE6DC] sm:pl-3 truncate">
                        {ind.shortDesc}
                      </p>
                    </button>
                  );
                })}
              </div>
            </section>
          </div>

          {/* Bottom Row: Market Regime + Data Pipeline + Notes & Transparency */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
            <section className="lg:col-span-4 bg-white border border-[#EAE0D5] rounded-2xl p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <h2 className="text-[16px] font-bold text-[#7F1D1D]">
                    3. Phân loại trạng thái thị trường
                  </h2>
                  <button
                    type="button"
                    onClick={() => setActiveTab('regimes')}
                    className="text-xs font-semibold text-[#9E1A1E] hover:underline whitespace-nowrap"
                  >
                    Chi tiết & Sơ đồ →
                  </button>
                </div>
                <p className="text-[12px] text-[#5E403D] leading-relaxed mb-3">
                  VietPulse sử dụng phương pháp phân loại dựa trên quy tắc (Rule-based Classification), kết hợp 4 nhóm tín hiệu về hướng biến động, độ rộng, cường độ và giá trị giao dịch.
                </p>

                <div className="space-y-2">
                  {REGIMES.map((reg) => {
                    const Icon = reg.icon;
                    return (
                      <button
                        key={reg.key}
                        type="button"
                        onClick={() => handleOpenRegimeFromOverview(reg.key)}
                        className="w-full flex items-center gap-2.5 rounded-xl bg-[#FBF8F4] hover:bg-[#FDF1F0]/60 border border-[#EFE6DC] hover:border-[#E4C2BE] px-2.5 py-2 text-left transition-colors"
                      >
                        <span
                          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11.5px] font-bold shrink-0 w-[132px] ${REGIME_META[reg.key].textClass}`}
                          style={{ backgroundColor: REGIME_META[reg.key].bgSoft }}
                        >
                          <Icon className="w-3.5 h-3.5 shrink-0" style={{ color: REGIME_META[reg.key].color }} />
                          <span className="truncate">{reg.displayKey}</span>
                        </span>
                        <span className="text-[12px] text-[#3B2624] truncate">
                          {reg.shortSummary}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="mt-3 pt-2.5 border-t border-[#F4ECE3] text-[11.5px] text-[#6B5653]">
                Nhấn vào từng trạng thái để xem tín hiệu đặc trưng, điều kiện và dữ liệu phiên.
              </div>
            </section>

            <section className="lg:col-span-5 bg-white border border-[#EAE0D5] rounded-2xl p-5 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between gap-2 mb-3">
                  <h2 className="text-[16px] font-bold text-[#7F1D1D]">
                    4. Dữ liệu & Quy trình xử lý
                  </h2>
                  <button
                    type="button"
                    onClick={() => setActiveTab('pipeline')}
                    className="text-xs font-semibold text-[#9E1A1E] hover:underline whitespace-nowrap"
                  >
                    6 bước đầy đủ →
                  </button>
                </div>

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                  {[
                    {
                      icon: Database,
                      title: 'Thu thập dữ liệu',
                      desc: 'SSI REST v3 EOD và SSI WebSocket riêng biệt',
                    },
                    {
                      icon: Settings,
                      title: 'Chuẩn hóa & kiểm tra',
                      desc: 'Chuẩn hóa mã, sàn, kiểm tra trùng lặp & thiếu',
                    },
                    {
                      icon: BarChart3,
                      title: 'Tính toán chỉ báo',
                      desc: '9 chỉ báo định lượng theo tập cổ phiếu EOD',
                    },
                    {
                      icon: Layers,
                      title: 'Phân loại & hiển thị',
                      desc: 'Xác định Market Regime & trực quan hóa',
                    },
                  ].map((step) => {
                    const Icon = step.icon;
                    return (
                      <div
                        key={step.title}
                        className="rounded-xl bg-[#FBF8F4] border border-[#EFE6DC] p-3 flex flex-col items-center text-center"
                      >
                        <div className="w-9 h-9 rounded-full bg-[#FDF1F0] border border-[#F3D2CE] text-[#B9262A] flex items-center justify-center mb-2">
                          <Icon className="w-4 h-4" />
                        </div>
                        <p className="text-[12px] font-bold text-[#9E1A1E] leading-snug">
                          {step.title}
                        </p>
                        <p className="mt-1 text-[11px] text-[#5E403D] leading-relaxed">
                          {step.desc}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="mt-4 rounded-xl bg-[#FDFBF8] border border-[#EFE6DC] p-3 text-[12px] text-[#5E403D] leading-relaxed">
                <strong className="text-[#2A1817]">Phân tách EOD & Trong phiên:</strong> Với dữ liệu lịch sử cuối phiên, các kết quả được tính theo ngày giao dịch (EOD). Dữ liệu WebSocket trong phiên được xử lý riêng và không mặc nhiên thay thế các chỉ báo độ rộng EOD.
              </div>
            </section>

            <section className="lg:col-span-3 bg-white border border-[#EAE0D5] rounded-2xl overflow-hidden flex flex-col">
              <div className="bg-[#FDF1F0] border-b border-[#F3D2CE] px-5 py-3.5 flex items-center gap-2">
                <AlertCircle className="w-4 h-4 text-[#B9262A] shrink-0" />
                <h2 className="text-[15px] font-bold text-[#7F1D1D]">
                  Lưu ý phương pháp
                </h2>
              </div>

              <div className="p-4 sm:p-5 flex-1 flex flex-col justify-between space-y-3 text-[12px] text-[#3B2624]">
                <ul className="space-y-2.5">
                  <li className="flex items-start gap-2">
                    <CheckCircle2 className="w-4 h-4 text-[#B9262A] shrink-0 mt-0.5" />
                    <span>Sử dụng dữ liệu cuối phiên theo ngày (EOD) để phân tích và phân loại.</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <CheckCircle2 className="w-4 h-4 text-[#B9262A] shrink-0 mt-0.5" />
                    <span>Ngưỡng lịch sử chỉ dùng các phiên trước; cấu hình thử nghiệm chưa phải kết quả dự báo đã hiệu chỉnh.</span>
                  </li>
                  <li className="flex items-start gap-2">
                    <CheckCircle2 className="w-4 h-4 text-[#B9262A] shrink-0 mt-0.5" />
                    <span>Truy vết từ kết quả phân loại về dữ liệu SSI REST v3; không dùng close để bù lợi suất.</span>
                  </li>
                </ul>

                <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3 text-[11.5px] text-[#5E403D] leading-relaxed">
                  <strong className="text-[#7F1D1D]">Miễn trừ trách nhiệm:</strong> VietPulse là công cụ hỗ trợ phân tích thị trường phục vụ nghiên cứu và học thuật. Nội dung được trình bày không cấu thành khuyến nghị mua, bán hoặc nắm giữ bất kỳ chứng khoán nào.
                </div>
              </div>
            </section>
          </div>
        </div>
      )}

      {/* =================================================================== */}
      {/* TAB 2: DỮ LIỆU & XỬ LÝ (Sections 4 & 5)                             */}
      {/* =================================================================== */}
      {activeTab === 'pipeline' && (
        <div className="space-y-4">
          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6">
            <h2 className="text-lg font-extrabold text-[#7F1D1D]">
              4. Dữ liệu và quy trình xử lý
            </h2>
            <p className="mt-1.5 text-sm text-[#3B2624] leading-relaxed">
              VietPulse sử dụng <strong>SSI REST v3 cho EOD</strong> và <strong>SSI WebSocket cho VN-Index Intraday</strong>, với hai luồng hiển thị riêng biệt.
            </p>

            <div className="mt-5 grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
              {DATA_PIPELINE_STEPS.map((s) => {
                const Icon = s.icon;
                return (
                  <div
                    key={s.step}
                    className="rounded-2xl bg-[#FBF8F4] border border-[#EAE0D5] p-4 flex items-start gap-3.5"
                  >
                    <div className="w-9 h-9 rounded-xl bg-[#9E1A1E] text-white font-mono font-bold text-sm flex items-center justify-center shrink-0">
                      {s.step}
                    </div>
                    <div>
                      <div className="flex items-center gap-1.5">
                        <Icon className="w-4 h-4 text-[#B9262A]" />
                        <h3 className="text-sm font-bold text-[#2A1817]">{s.title}</h3>
                      </div>
                      <p className="mt-1 text-xs text-[#5E403D] leading-relaxed">{s.desc}</p>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="mt-5 rounded-xl bg-[#FDF1F0] border border-[#F3D2CE] p-4 text-xs text-[#7F1D1D] leading-relaxed">
              <strong>Phân biệt EOD và WebSocket trong phiên:</strong> Với dữ liệu lịch sử cuối phiên, các kết quả được tính theo ngày giao dịch (EOD). Dữ liệu WebSocket trong phiên được xử lý riêng và không mặc nhiên thay thế các chỉ báo độ rộng EOD.
            </div>
          </section>

          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6">
            <h2 className="text-lg font-extrabold text-[#7F1D1D]">
              5. Kiểm chứng và tính minh bạch
            </h2>
            <p className="mt-1.5 text-sm text-[#5E403D]">
              Để bảo đảm khả năng kiểm tra lại kết quả, VietPulse chú trọng các nguyên tắc:
            </p>
            <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-3">
              {VERIFICATION_PRINCIPLES.map((principle, i) => (
                <div
                  key={i}
                  className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5 flex items-start gap-2.5 text-xs text-[#2A1817] leading-relaxed"
                >
                  <CheckCircle2 className="w-4 h-4 text-[#16A34A] shrink-0 mt-0.5" />
                  <span>{principle}</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* =================================================================== */}
      {/* TAB 3: BỘ CHỈ BÁO (Accordion 9 chỉ báo + Data Lineage Panel)        */}
      {/* =================================================================== */}
      {activeTab === 'indicators' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* Left 8 cols: Accordion for all 8 indicators */}
          <div className="xl:col-span-8 space-y-3">
            <div className="bg-white border border-[#EAE0D5] rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
              <div>
                <h2 className="text-lg font-extrabold text-[#7F1D1D]">
                  2. Bộ chín chỉ báo phân tích
                </h2>
                <p className="mt-0.5 text-xs text-[#5E403D]">
                  Mặc định hiển thị tên và ý nghĩa; nhấn vào từng chỉ báo để mở công thức, dữ liệu đầu vào, cách tính và truy vết nguồn (Data Lineage).
                </p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() =>
                    setExpandedIndicatorIds(
                      expandedIndicatorIds.length === INDICATORS.length
                        ? []
                        : INDICATORS.map((i) => i.id),
                    )
                  }
                  className="px-3 py-1.5 rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] hover:border-[#DFC9B8] text-xs font-semibold text-[#7F1D1D] whitespace-nowrap"
                >
                  {expandedIndicatorIds.length === INDICATORS.length
                    ? 'Thu gọn tất cả'
                    : 'Mở rộng tất cả'}
                </button>
              </div>
            </div>

            {INDICATORS.map((ind) => {
              const Icon = ind.icon;
              const isExpanded = expandedIndicatorIds.includes(ind.id);
              const isLineageActive = lineageIndicatorId === ind.id;

              return (
                <article
                  key={ind.id}
                  className={`bg-white rounded-2xl border transition-all ${
                    isLineageActive
                      ? 'border-[#B9262A] ring-2 ring-[#B9262A]/12'
                      : 'border-[#EAE0D5] hover:border-[#DFC9B8]'
                  }`}
                >
                  {/* Accordion Header: Tên & Ý nghĩa ngắn gọn */}
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    onClick={() => toggleIndicatorAccordion(ind.id)}
                    className="w-full p-4 sm:px-5 flex items-center justify-between gap-4 text-left"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <div
                        className={`w-9 h-9 rounded-xl border ${ind.iconBg} ${ind.iconColor} ${ind.iconBorder} flex items-center justify-center shrink-0 shadow-xs`}
                      >
                        <Icon className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <h3 className="text-[15px] font-bold text-[#2A1817] leading-snug">
                          <span className={`font-mono ${ind.iconColor} mr-1.5`}>
                            {ind.id}.
                          </span>
                          {ind.title} – {ind.viTitle}
                        </h3>
                        <p className="text-xs text-[#6B5653] mt-0.5 truncate sm:whitespace-normal">
                          {ind.shortDesc}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <span className="hidden sm:inline text-[11.5px] font-semibold text-[#9E1A1E]">
                        {isExpanded ? 'Thu gọn' : 'Xem công thức'}
                      </span>
                      {isExpanded ? (
                        <ChevronUp className="w-4 h-4 text-[#9E1A1E]" />
                      ) : (
                        <ChevronDown className="w-4 h-4 text-[#8E7773]" />
                      )}
                    </div>
                  </button>

                  {/* Accordion Body: Công thức, Dữ liệu đầu vào, Ví dụ tính & Giải thích */}
                  {isExpanded && (
                    <div className="px-4 sm:px-5 pb-5 pt-1 border-t border-[#F4ECE3] space-y-3.5">
                      {ind.formula && (
                        <div className="rounded-xl bg-[#FDF1F0]/70 border border-[#F3D2CE] px-3.5 py-2.5">
                          <p className="text-[11px] font-bold text-[#9E1A1E] mb-0.5">
                            Công thức
                          </p>
                          <p className="font-mono text-xs font-semibold text-[#2A1817]">
                            {ind.formula}
                          </p>
                        </div>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5">
                          <p className="text-[11.5px] font-bold text-[#7F1D1D] mb-1.5">
                            Dữ liệu đầu vào
                          </p>
                          <ul className="space-y-1 text-xs text-[#3B2624] list-disc pl-4">
                            {ind.inputs.map((inp) => (
                              <li key={inp}>{inp}</li>
                            ))}
                          </ul>
                        </div>

                        <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5">
                          <p className="text-[11.5px] font-bold text-[#7F1D1D] mb-1.5">
                            Ví dụ cách tính & áp dụng
                          </p>
                          <p className="text-xs text-[#3B2624] leading-relaxed">
                            {ind.calculationExample}
                          </p>
                        </div>
                      </div>

                      <div className="space-y-1.5 text-[13px] text-[#3B2624] leading-relaxed">
                        {ind.details.map((para, i) => (
                          <p key={i}>{para}</p>
                        ))}
                      </div>

                      <div className="pt-1 flex items-center justify-between gap-2">
                        <button
                          type="button"
                          onClick={() => setLineageIndicatorId(ind.id)}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#F6EFE7] hover:bg-[#EAE0D5] text-xs font-semibold text-[#7F1D1D] transition-colors"
                        >
                          <GitBranch className="w-3.5 h-3.5" />
                          <span>Xem Data Lineage của chỉ báo này</span>
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })}
          </div>

          {/* Right 4 cols: Interactive Data Lineage Panel */}
          <aside className="xl:col-span-4 xl:sticky xl:top-6 bg-white border border-[#EAE0D5] rounded-2xl overflow-hidden">
            <div className="bg-[#FDF1F0] border-b border-[#F3D2CE] px-5 py-4 flex items-center gap-2.5">
              <GitBranch className="w-4 h-4 text-[#9E1A1E] shrink-0" />
              <div>
                <h3 className="text-[15px] font-bold text-[#7F1D1D]">
                  Data Lineage — Truy vết dữ liệu
                </h3>
                <p className="text-[11.5px] text-[#6B5653]">
                  Nhấn vào một chỉ báo bên trái để xem nguồn gốc & thời điểm cập nhật
                </p>
              </div>
            </div>

            <div className="p-5 space-y-4 text-xs">
              <div>
                <p className="text-[11px] font-bold text-[#8E7773]">Chỉ báo đang chọn</p>
                <p className="mt-0.5 text-sm font-extrabold text-[#2A1817]">
                  {activeLineageIndicator.id}. {activeLineageIndicator.title} (
                  {activeLineageIndicator.viTitle})
                </p>
              </div>

              <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5 space-y-1.5">
                <div className="flex items-center gap-1.5 font-bold text-[#7F1D1D]">
                  <Database className="w-3.5 h-3.5" />
                  <span>1. Nguồn dữ liệu gốc</span>
                </div>
                <p className="font-semibold text-[#2A1817]">
                  {activeLineageIndicator.lineage.rawSource}
                </p>
                <p className="text-[11px] text-[#6B5653]">
                  Trường dữ liệu:{' '}
                  <code className="font-mono text-[#9E1A1E]">
                    {activeLineageIndicator.lineage.rawFields.join(', ')}
                  </code>
                </p>
              </div>

              <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5 space-y-1.5">
                <div className="flex items-center gap-1.5 font-bold text-[#7F1D1D]">
                  <Settings className="w-3.5 h-3.5" />
                  <span>2. Quy trình xử lý & chuẩn hóa</span>
                </div>
                <ul className="space-y-1 text-[#3B2624] leading-relaxed">
                  {activeLineageIndicator.lineage.processingSteps.map((step) => (
                    <li key={step}>{step}</li>
                  ))}
                </ul>
                <p className="pt-1 text-[11px] text-[#6B5653] border-t border-[#EFE6DC]">
                  {activeLineageIndicator.lineage.scopeNote}
                </p>
              </div>

              <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5 space-y-1.5">
                <div className="flex items-center gap-1.5 font-bold text-[#7F1D1D]">
                  <Clock className="w-3.5 h-3.5" />
                  <span>3. Trạng thái & thời điểm cập nhật kết quả</span>
                </div>
                <p className="text-[#3B2624]">
                  Nguồn hệ thống hiện tại:{' '}
                  <strong className="text-[#2A1817]">{source.sourceLabel}</strong>
                </p>
                <p className="font-mono tabular-nums text-[11.5px] font-semibold text-[#9E1A1E]">
                  {hasData && (overview.lastUpdated || source.lastFetchedAt)
                    ? `Cập nhật lúc: ${overview.lastUpdated || source.lastFetchedAt}`
                    : 'Chưa có dữ liệu (Chưa ghi nhận lần cập nhật gần nhất)'}
                </p>
              </div>
            </div>
          </aside>
        </div>
      )}

      {/* =================================================================== */}
      {/* TAB 4: PHÂN LOẠI TRẠNG THÁI THỊ TRƯỜNG (Section 3.1 - 3.6)          */}
      {/* =================================================================== */}
      {activeTab === 'regimes' && (
        <div className="space-y-4">
          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-4" data-testid="methodology-config">
            <h3 className="font-bold text-[#7F1D1D] text-sm">Cấu hình đã dùng cho kết quả EOD</h3>
            <p className="text-xs mt-1 text-[#6B5653]">Thiết lập thử nghiệm; không phải bộ ngưỡng dự báo đã được hiệu chỉnh chính thức.</p>
            {Object.keys(overview.methodology?.regimeConfig || {}).length ? <dl className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-3 text-xs">{Object.entries(overview.methodology!.regimeConfig).map(([key, value]) => <div key={key} className="flex justify-between gap-2 bg-[#FBF8F4] p-2 rounded-lg"><dt className="font-mono">{key}</dt><dd className="font-mono font-bold">{formatVnNumber(value)}</dd></div>)}</dl> : <p className="text-xs mt-2">Chưa có snapshot cấu hình; không tự gán ngưỡng.</p>}
            {overview.methodology?.priority.length ? <p className="text-xs mt-3 break-words">Ưu tiên: {overview.methodology.priority.join(' → ')}</p> : null}
            <p className="text-xs mt-2">NOT_EVALUABLE ở quy tắc ưu tiên trước có thể chặn nhãn phía sau; không tự coi thiếu dữ liệu là NO_MATCH.</p>
          </section>
          {/* Section 3 Intro + 3.1 Nguyên tắc phân loại (4 signal groups) */}
          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6 space-y-4">
            <div>
              <h2 className="text-lg font-extrabold text-[#7F1D1D]">
                3. Phân loại trạng thái thị trường – Market Regime Classification
              </h2>
              <p className="mt-1.5 text-[13.5px] text-[#3B2624] leading-relaxed">
                VietPulse sử dụng phương pháp phân loại thị trường dựa trên quy tắc (Rule-based Classification), kết hợp các tín hiệu về hướng biến động, độ rộng thị trường, mức độ biến động và giá trị giao dịch. Mục tiêu của mô hình là xác định không chỉ thị trường đang tăng hay giảm, mà còn đánh giá mức độ lan tỏa và sự đồng thuận của xu hướng giữa các cổ phiếu.
              </p>
            </div>

            <div>
              <h3 className="text-[15px] font-bold text-[#7F1D1D] mb-3">
                3.1. Nguyên tắc phân loại (Bốn nhóm tín hiệu chính)
              </h3>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {SIGNAL_GROUPS.map((grp) => (
                  <div
                    key={grp.id}
                    className="rounded-2xl bg-[#FBF8F4] border border-[#EAE0D5] p-4 space-y-2"
                  >
                    <h4 className="text-sm font-bold text-[#2A1817]">{grp.title}</h4>
                    <p className="text-[11.5px] font-mono font-semibold text-[#9E1A1E]">
                      {grp.indicators.join(' · ')}
                    </p>
                    {grp.paragraphs.map((p, idx) => (
                      <p key={idx} className="text-xs text-[#5E403D] leading-relaxed">
                        {p}
                      </p>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* 3.2 Interactive Diagram: Quy trình xác định Market Regime (5 steps) */}
          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 mb-4">
              <div>
                <h3 className="text-[16px] font-extrabold text-[#7F1D1D]">
                  3.2. Quy trình xác định Market Regime (Sơ đồ tương tác)
                </h3>
                <p className="text-xs text-[#5E403D] mt-0.5">
                  Nhấn vào từng bước trong sơ đồ để xem quy tắc kiểm tra và đầu ra tương ứng.
                </p>
              </div>
            </div>

            {/* Interactive 5-step horizontal flowchart */}
            <div className="grid grid-cols-1 sm:grid-cols-5 gap-2.5 items-stretch">
              {REGIME_PROCESS_STEPS.map((st, idx) => {
                const isActive = activeProcessStep === st.step;
                return (
                  <div key={st.step} className="flex items-stretch gap-1.5">
                    <button
                      type="button"
                      onClick={() => setActiveProcessStep(st.step)}
                      className={`flex-1 rounded-xl p-3 text-left border transition-all flex flex-col justify-between ${
                        isActive
                          ? 'bg-[#9E1A1E] text-white border-[#9E1A1E] shadow-[0_6px_16px_rgba(158,26,30,0.22)]'
                          : 'bg-[#FBF8F4] text-[#2A1817] border-[#EAE0D5] hover:border-[#DFC9B8]'
                      }`}
                    >
                      <span
                        className={`font-mono text-[11px] font-bold ${
                          isActive ? 'text-[#FDE047]' : 'text-[#9E1A1E]'
                        }`}
                      >
                        Bước {st.step}
                      </span>
                      <span className="mt-1 text-[12.5px] font-bold leading-snug">
                        {st.shortTitle}
                      </span>
                    </button>
                    {idx < REGIME_PROCESS_STEPS.length - 1 && (
                      <div className="hidden sm:flex items-center text-[#C7B4A3] shrink-0">
                        <ArrowRight className="w-4 h-4" />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>

            {/* Active step detail box */}
            <div className="mt-4 rounded-2xl bg-[#FDFBF8] border border-[#EAE0D5] p-4 flex flex-col md:flex-row md:items-center md:justify-between gap-4">
              <div className="space-y-1.5">
                <h4 className="text-sm font-bold text-[#7F1D1D]">
                  {activeProcessStepObj.fullTitle}
                </h4>
                <p className="text-xs text-[#3B2624] leading-relaxed">
                  {activeProcessStepObj.description}
                </p>
              </div>
              <div className="md:w-72 shrink-0 rounded-xl bg-white border border-[#EAE0D5] p-3">
                <p className="text-[11px] font-bold text-[#8E7773]">Đầu ra của bước</p>
                <p className="mt-1 text-xs font-semibold text-[#2A1817]">
                  {activeProcessStepObj.output}
                </p>
              </div>
            </div>
          </section>

          {/* 3.3 Cách nhận diện năm trạng thái (5 Expandable Cards + Session Indicator Readout) */}
          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6 space-y-4">
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
              <div>
                <h3 className="text-[16px] font-extrabold text-[#7F1D1D]">
                  3.3. Cách nhận diện năm trạng thái thị trường
                </h3>
                <p className="text-xs text-[#5E403D] mt-0.5">
                  Nhấn vào một trạng thái để mở rộng chỉ báo, điều kiện phân loại, cách diễn giải và đối chiếu kết quả phiên thực tế.
                </p>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <label className="text-xs font-semibold text-[#5E403D]">
                  Phiên đối chiếu:
                </label>
                {availableSessions.length > 0 ? (
                  <select
                    value={effectiveSession?.date ?? ''}
                    onChange={(e) => setSelectedSessionDate(e.target.value)}
                    aria-label="Chọn phiên giao dịch đối chiếu"
                    className="h-8 px-2.5 rounded-lg bg-[#FBF8F4] border border-[#E6DACD] font-mono text-xs font-semibold text-[#2A1817]"
                  >
                    {availableSessions.map((s) => (
                      <option key={s.date} value={s.date}>
                        {s.date}
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="px-2.5 py-1 rounded-lg bg-[#F6EFE7] text-xs font-medium text-[#8E7773]">
                    Chưa có dữ liệu phiên
                  </span>
                )}
              </div>
            </div>

            <div className="space-y-3">
              {REGIMES.map((reg) => {
                const Icon = reg.icon;
                const isExpanded = selectedRegimeKey === reg.key;

                return (
                  <article
                    key={reg.key}
                    className={`rounded-2xl border transition-all ${
                      isExpanded
                        ? `${reg.borderAccent} bg-[#FDFBF8]`
                        : 'border-[#EAE0D5] bg-white hover:border-[#DFC9B8]'
                    }`}
                  >
                    <button
                      type="button"
                      aria-expanded={isExpanded}
                      onClick={() => setSelectedRegimeKey(reg.key)}
                      className="w-full p-4 flex items-center justify-between gap-3 text-left"
                    >
                      <div className="flex flex-wrap items-center gap-3 min-w-0">
                        <span
                          className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-bold shrink-0 ${REGIME_META[reg.key].textClass}`}
                          style={{ backgroundColor: REGIME_META[reg.key].bgSoft }}
                        >
                          <Icon className="w-3.5 h-3.5" style={{ color: REGIME_META[reg.key].color }} />
                          <span>{reg.displayKey}</span>
                        </span>
                        <div className="min-w-0">
                          <h4 className="text-sm font-bold text-[#2A1817]">
                            {reg.displayKey} – {reg.viTitle}
                          </h4>
                          <p className="text-xs text-[#6B5653]">{reg.shortSummary}</p>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        <span className="hidden sm:inline text-xs font-semibold text-[#9E1A1E]">
                          {isExpanded ? 'Đang mở' : 'Xem chi tiết'}
                        </span>
                        {isExpanded ? (
                          <ChevronUp className="w-4 h-4 text-[#9E1A1E]" />
                        ) : (
                          <ChevronDown className="w-4 h-4 text-[#8E7773]" />
                        )}
                      </div>
                    </button>

                    {isExpanded && (
                      <div className="px-4 pb-4 pt-2 border-t border-[#EFE6DC] grid grid-cols-1 lg:grid-cols-12 gap-4">
                        <div className="lg:col-span-7 space-y-2.5">
                          <div>
                            <p className="text-[11.5px] font-bold text-[#7F1D1D] mb-1">
                              Định nghĩa & Diễn giải
                            </p>
                            <div className="space-y-1.5 text-xs text-[#3B2624] leading-relaxed">
                              {reg.paragraphs.map((p, idx) => (
                                <p key={idx}>{p}</p>
                              ))}
                            </div>
                          </div>

                          <div className="rounded-xl bg-white border border-[#EAE0D5] p-3">
                            <p className="text-[11.5px] font-bold text-[#7F1D1D] mb-1.5">
                              Các chỉ báo & Điều kiện phân loại đặc trưng
                            </p>
                            <p className="text-[11px] font-mono font-semibold text-[#9E1A1E] mb-1.5">
                              Chỉ báo trọng tâm: {reg.keyIndicators.join(' · ')}
                            </p>
                            <ul className="space-y-1 text-xs text-[#3B2624] list-disc pl-4">
                              {reg.conditions.map((cond) => (
                                <li key={cond}>{cond}</li>
                              ))}
                            </ul>
                          </div>
                        </div>

                        {/* Right 5 cols: Real Session Indicator Results */}
                        <div className="lg:col-span-5 rounded-xl bg-white border border-[#EAE0D5] p-4 flex flex-col justify-between">
                          <div>
                            <p className="text-[11.5px] font-bold text-[#7F1D1D]">
                              Kết quả chỉ báo của phiên được lựa chọn
                            </p>
                            <MethodologySessionEvidence overview={overview} date={effectiveSession?.date} />
                          </div>

                          <p className="mt-3 pt-2 border-t border-[#F4ECE3] text-[11px] text-[#6B5653]">
                            Nhãn tổng quan tương ứng: <strong>{reg.overviewLabel}</strong>
                          </p>
                        </div>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          </section>

          {/* 3.4 Cơ chế ngưỡng phân loại, 3.5 UNCLASSIFIED, 3.6 Trạng thái tổng quan */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
            <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 space-y-2">
              <h3 className="text-[15px] font-bold text-[#7F1D1D]">
                3.4. Cơ chế ngưỡng phân loại
              </h3>
              <p className="text-xs text-[#3B2624] leading-relaxed">
                Việc xác định các trạng thái không dựa trên một chỉ báo đơn lẻ mà sử dụng tổ hợp điều kiện được xây dựng từ cơ sở tài chính và dữ liệu lịch sử.
              </p>
              <p className="text-xs text-[#3B2624] leading-relaxed">
                Các ngưỡng cần xét đến đặc điểm phân phối của từng chỉ báo, mức biến động thông thường và phạm vi cổ phiếu được đưa vào phân tích. Bộ ngưỡng phải được xác định trước khi đánh giá kết quả của phiên mục tiêu, nhằm tránh sử dụng thông tin tương lai.
              </p>
              <p className="text-xs text-[#5E403D] leading-relaxed">
                Để bảo đảm tính minh bạch, VietPulse công bố phiên bản quy tắc phân loại, cách xác định ngưỡng và những điều kiện cần thiết để gán nhãn trạng thái.
              </p>
            </section>

            <section className="bg-[#FBF8F4] border border-[#E2D6C9] rounded-2xl p-5 space-y-2">
              <div className="flex items-center gap-2">
                <HelpCircle className="w-4 h-4 text-[#4B5563]" />
                <h3 className="text-[15px] font-bold text-[#2A1817]">
                  3.5. UNCLASSIFIED – Chưa phân loại
                </h3>
              </div>
              <p className="text-xs text-[#3B2624] leading-relaxed">
                Trong một số trường hợp, hệ thống không thể xác định một trong năm trạng thái thị trường do hai nguyên nhân chính:
              </p>
              <ul className="space-y-1.5 text-xs text-[#3B2624] list-disc pl-4">
                <li>
                  <strong>Không đủ dữ liệu:</strong> Lịch sử giao dịch hoặc các chỉ báo cần thiết chưa đáp ứng điều kiện hiệu chỉnh và phân loại.
                </li>
                <li>
                  <strong>Không khớp quy tắc:</strong> Các chỉ báo đã được tính toán nhưng tổ hợp tín hiệu không thỏa mãn đầy đủ điều kiện của bất kỳ trạng thái nào.
                </li>
              </ul>
              <p className="text-xs font-medium text-[#7F1D1D] leading-relaxed">
                Những phiên này được giữ nguyên nhãn UNCLASSIFIED thay vì tự động chuyển thành Sideways/Mixed nhằm phản ánh trung thực giới hạn của mô hình.
              </p>
            </section>

            <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 space-y-2">
              <h3 className="text-[15px] font-bold text-[#7F1D1D]">
                3.6. Trạng thái tổng quan: Tích cực / Tiêu cực
              </h3>
              <p className="text-xs text-[#3B2624] leading-relaxed">
                Bên cạnh năm trạng thái chi tiết, VietPulse cung cấp một nhãn đánh giá ngắn gọn phục vụ trang tổng quan. Nhãn này là lớp diễn giải rút gọn, không thay thế kết quả Market Regime.
              </p>
              <p className="text-xs text-[#3B2624] leading-relaxed">
                <strong>Broad Rally</strong> và <strong>Narrow Rally</strong> thuộc hướng tích cực; <strong>Broad Selloff</strong> thuộc hướng tiêu cực. <strong>Choppy</strong> và <strong>Quiet</strong> mô tả phân hóa hoặc trầm lắng; <strong>UNCLASSIFIED</strong> giữ lý do chưa phân loại và không bị đổi sang một nhãn khác.
              </p>
              <p className="text-xs text-[#5E403D] leading-relaxed">
                Nếu xây dựng cơ chế tích cực/tiêu cực độc lập theo dữ liệu trong phiên, VietPulse công bố rõ bộ chỉ báo và quy tắc riêng, tránh đồng nhất tín hiệu intraday với phân loại EOD.
              </p>
            </section>
          </div>
        </div>
      )}

      {/* =================================================================== */}
      {/* TAB 5: KIẾN TRÚC PHÂN TÍCH (Sections 1 & 6 + Disclaimer)            */}
      {/* =================================================================== */}
      {activeTab === 'architecture' && (
        <div className="space-y-4">
          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6">
            <h2 className="text-lg font-extrabold text-[#7F1D1D]">
              1. Hệ thống phân tích tài chính (Ba tầng và nền dữ liệu)
            </h2>
            <p className="mt-1.5 text-sm text-[#5E403D]">
              Kiến trúc phân tích gồm ba tầng: Market Indicators → Market Regime Classification → Dashboard & Interpretation. Nền thu thập và kiểm định hỗ trợ cả ba tầng, không phải tầng phân tích thứ tư.
            </p>

            <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4">
              {[...ARCHITECTURE_LAYERS].reverse().map((layer) => (
                <div
                  key={layer.id}
                  className="rounded-2xl bg-[#FBF8F4] border border-[#EAE0D5] p-4"
                >
                  <h3 className="text-[15px] font-bold text-[#7F1D1D]">
                    {layer.fullTitle}
                  </h3>
                  <p className="mt-2 text-[13px] text-[#3B2624] leading-relaxed">
                    {layer.description}
                  </p>
                </div>
              ))}
            </div>
          </section>

          <section className="bg-white border border-[#EAE0D5] rounded-2xl p-5 sm:p-6 space-y-4">
            <div>
              <h2 className="text-lg font-extrabold text-[#7F1D1D]">
                6. Giới hạn của phương pháp
              </h2>
              <div className="mt-2 space-y-2 text-[13.5px] text-[#3B2624] leading-relaxed">
                <p>
                  Các chỉ báo phản ánh trạng thái của tập cổ phiếu được quan sát và có thể bị ảnh hưởng bởi phạm vi dữ liệu, mức độ đầy đủ của dữ liệu, cách xác định lợi suất, điều kiện giao dịch và các ngưỡng phân loại.
                </p>
                <p>
                  Market Regime là phân loại theo quy tắc, không phải dự báo chắc chắn. Ngưỡng cấu hình đang ở mức thử nghiệm; danh mục hiện tại có survivorship bias và cơ sở close SSI còn là giới hạn dữ liệu.
                </p>
              </div>
            </div>

            <div className="rounded-2xl bg-[#FDF1F0] border border-[#F3D2CE] p-4 flex items-start gap-3">
              <Sparkles className="w-5 h-5 text-[#9E1A1E] shrink-0 mt-0.5" />
              <div className="text-[13px] text-[#7F1D1D] leading-relaxed">
                <strong>Miễn trừ trách nhiệm:</strong> VietPulse là công cụ hỗ trợ phân tích thị trường phục vụ nghiên cứu và học thuật. Nội dung được trình bày không cấu thành khuyến nghị mua, bán hoặc nắm giữ bất kỳ chứng khoán nào.
              </div>
            </div>
          </section>
        </div>
      )}
    </div>
  );
};
