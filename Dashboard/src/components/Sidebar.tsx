import React from 'react';
import {
  BarChart3,
  ChartCandlestick,
  BookOpen,
  Home,
  Layers,
  Newspaper,
  Settings2,
  TrendingUp,
  X,
} from 'lucide-react';
import type { NavSectionId } from '../types/market';

interface SidebarProps {
  activeSection: NavSectionId;
  onSelectSection: (section: NavSectionId) => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const NAV_ITEMS: Array<{
  id: NavSectionId;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { id: 'overview', label: 'Tổng quan thị trường', icon: Home },
  { id: 'analysis', label: 'Phân tích thị trường', icon: BarChart3 },
  { id: 'explainability', label: 'Giải thích & Kiểm chứng', icon: BookOpen },
  { id: 'stocks', label: 'Cổ phiếu', icon: TrendingUp },
  { id: 'technical', label: 'Biểu đồ kỹ thuật', icon: ChartCandlestick },
  { id: 'sectors', label: 'Ngành & Dòng tiền', icon: Layers },
  { id: 'news', label: 'Tin tức', icon: Newspaper },
  { id: 'methodology', label: 'Phương pháp & Mô hình', icon: BookOpen },
  { id: 'tools', label: 'Công cụ', icon: Settings2 },
];

export const Sidebar: React.FC<SidebarProps> = ({
  activeSection,
  onSelectSection,
  mobileOpen,
  onCloseMobile,
}) => {
  const handleSelect = (id: NavSectionId) => {
    onSelectSection(id);
    onCloseMobile();
  };

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/40 backdrop-blur-[1px] lg:hidden"
          onClick={onCloseMobile}
          aria-hidden="true"
        />
      )}

      <aside
        aria-label="Điều hướng chính VietPulse"
        className={`fixed lg:sticky top-0 left-0 z-50 h-screen w-[248px] shrink-0 flex flex-col justify-between overflow-hidden select-none transition-transform duration-200 ease-out ${
          mobileOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
        style={{
          background:
            'linear-gradient(180deg, #98181C 0%, #B3262A 42%, #D45650 76%, #E5827A 100%)',
        }}
      >
        {/* Subtle softly-curved 5-pointed yellow star watermark (opacity ~11%) */}
        <svg
          aria-hidden="true"
          viewBox="0 0 240 240"
          className="pointer-events-none absolute -right-11 top-48 w-56 h-56 opacity-[0.11] vp-watermark-breathe"
        >
          <path
            d="M120 22 Q124 22 128 32 L144 78 Q147 85 154 86 L204 89 Q214 90 214 94 Q214 98 206 104 L167 134 Q161 139 163 146 L176 194 Q179 204 175 206 Q171 208 162 202 L125 174 Q120 170 115 174 L78 202 Q69 208 65 206 Q61 204 64 194 L77 146 Q79 139 73 134 L34 104 Q26 98 26 94 Q26 90 36 89 L86 86 Q93 85 96 78 L112 32 Q116 22 120 22 Z"
            fill="#FDE047"
          />
        </svg>

        {/* Top brand block + navigation */}
        <div className="relative z-10 px-4 pt-6">
          <div className="flex items-start justify-between lg:justify-center mb-6">
            <button
              type="button"
              onClick={() => handleSelect('overview')}
              className="flex flex-col items-center text-center mx-auto group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FDE047] rounded-xl px-2 py-1"
            >
              {/* Softly stylized 5-point yellow star brand mark with graceful ribbon tail */}
              <svg
                viewBox="0 0 72 66"
                className="w-14 h-13 mb-1 drop-shadow-[0_4px_12px_rgba(95,12,16,0.28)] transition-transform duration-200 group-hover:scale-105"
                aria-hidden="true"
              >
                <defs>
                  <linearGradient id="vpStarGrad" x1="10%" y1="0%" x2="90%" y2="100%">
                    <stop offset="0%" stopColor="#FFF5B8" />
                    <stop offset="50%" stopColor="#F8D866" />
                    <stop offset="100%" stopColor="#EAB308" />
                  </linearGradient>
                  <linearGradient id="vpStarSwoosh" x1="0%" y1="100%" x2="100%" y2="0%">
                    <stop offset="0%" stopColor="#FDE047" stopOpacity="0.2" />
                    <stop offset="55%" stopColor="#FDE047" stopOpacity="0.85" />
                    <stop offset="100%" stopColor="#FFF7CC" stopOpacity="0.95" />
                  </linearGradient>
                </defs>

                {/* Flowing curved golden ribbon sweep behind star */}
                <path
                  d="M11 45 C22 39, 34 31, 56 17 C45 27, 34 38, 17 48 Z"
                  fill="url(#vpStarSwoosh)"
                />

                {/* Soft rounded-tip 5-pointed star */}
                <path
                  d="M36 6 Q37.5 6 39 10 L44 22.5 Q45 24.8 47.5 25 L60.5 26 Q64.5 26.5 64.5 28 Q64.5 29.5 61.5 32 L51 40 Q49 41.6 49.6 44 L53 56.5 Q54 60.2 52.5 61 Q51 61.8 48 59.5 L37.8 52 Q36 50.6 34.2 52 L24 59.5 Q21 61.8 19.5 61 Q18 60.2 19 56.5 L22.4 44 Q23 41.6 21 40 L10.5 32 Q7.5 29.5 7.5 28 Q7.5 26.5 11.5 26 L24.5 25 Q27 24.8 28 22.5 L33 10 Q34.5 6 36 6 Z"
                  fill="url(#vpStarGrad)"
                />
              </svg>
              <span className="text-[22px] font-extrabold tracking-tight text-white leading-none">
                VietPulse
              </span>
              <span className="mt-1.5 text-[11px] font-medium text-[#FCE8E6]/90 leading-snug max-w-[175px]">
                Nhịp đập thị trường chứng khoán Việt Nam
              </span>
            </button>

            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Đóng thanh điều hướng"
              className="lg:hidden p-1.5 rounded-lg text-white/80 hover:text-white hover:bg-white/10"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <nav className="space-y-1.5">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = activeSection === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleSelect(item.id)}
                  className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-[13.5px] font-semibold transition-all duration-150 whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#FDE047] ${
                    isActive
                      ? 'bg-[#FDFBF8] text-[#9E1A1E] shadow-[0_6px_18px_rgba(90,10,14,0.22)]'
                      : 'text-white/92 hover:bg-white/14 hover:translate-x-0.5'
                  }`}
                >
                  <Icon
                    className={`w-[18px] h-[18px] shrink-0 ${
                      isActive ? 'text-[#B9262A]' : 'text-white/85'
                    }`}
                  />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Bottom fluttering Vietnamese flag with silky layered ripples & cityscape */}
        <div className="relative z-0 mt-auto pt-6 pointer-events-none">
          <svg
            viewBox="0 0 248 188"
            className="w-full h-[188px] block overflow-visible"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <defs>
              <linearGradient id="flagRibbonBack" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="#A91D22" stopOpacity="0.58" />
                <stop offset="55%" stopColor="#D64541" stopOpacity="0.52" />
                <stop offset="100%" stopColor="#EEA099" stopOpacity="0.4" />
              </linearGradient>
              <linearGradient id="flagRibbonFront" x1="0%" y1="15%" x2="100%" y2="85%">
                <stop offset="0%" stopColor="#B91C1C" stopOpacity="0.94" />
                <stop offset="38%" stopColor="#DC3836" stopOpacity="0.92" />
                <stop offset="72%" stopColor="#E76A63" stopOpacity="0.86" />
                <stop offset="100%" stopColor="#F2A49C" stopOpacity="0.78" />
              </linearGradient>
              <linearGradient id="flagFoldSheen" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#FFF5F2" stopOpacity="0" />
                <stop offset="48%" stopColor="#FFF5F2" stopOpacity="0.24" />
                <stop offset="100%" stopColor="#FFF5F2" stopOpacity="0" />
              </linearGradient>
              <linearGradient id="goldRibbonStar" x1="15%" y1="0%" x2="85%" y2="100%">
                <stop offset="0%" stopColor="#FFF6B3" />
                <stop offset="55%" stopColor="#FDE047" />
                <stop offset="100%" stopColor="#EAB308" />
              </linearGradient>
              <radialGradient id="starSoftGlow" cx="50%" cy="50%" r="50%">
                <stop offset="0%" stopColor="#FEF08A" stopOpacity="0.42" />
                <stop offset="100%" stopColor="#FEF08A" stopOpacity="0" />
              </radialGradient>
            </defs>

            {/* Back silk wave rippling gently in the wind */}
            <g className="vp-flag-wave-back">
              <path
                d="M-10 86 C58 46, 128 102, 260 36 L260 192 L-10 192 Z"
                fill="url(#flagRibbonBack)"
              >
                <animate
                  attributeName="d"
                  dur="6.5s"
                  repeatCount="indefinite"
                  calcMode="spline"
                  keySplines="0.45 0 0.55 1;0.45 0 0.55 1"
                  values="
                    M-10 86 C58 46, 128 102, 260 36 L260 192 L-10 192 Z;
                    M-10 80 C66 58, 144 82, 260 44 L260 192 L-10 192 Z;
                    M-10 86 C58 46, 128 102, 260 36 L260 192 L-10 192 Z
                  "
                />
              </path>
            </g>

            {/* Front fluttering Vietnamese flag cloth */}
            <g className="vp-flag-wave-front">
              <path
                d="M-10 104 C54 68, 134 126, 260 64 L260 192 L-10 192 Z"
                fill="url(#flagRibbonFront)"
              >
                <animate
                  attributeName="d"
                  dur="5.2s"
                  repeatCount="indefinite"
                  calcMode="spline"
                  keySplines="0.45 0 0.55 1;0.45 0 0.55 1"
                  values="
                    M-10 104 C54 68, 134 126, 260 64 L260 192 L-10 192 Z;
                    M-10 96 C68 84, 148 104, 260 74 L260 192 L-10 192 Z;
                    M-10 104 C54 68, 134 126, 260 64 L260 192 L-10 192 Z
                  "
                />
              </path>

              {/* Soft silk fold highlight moving across the waving fabric */}
              <path
                className="vp-flag-sheen"
                d="M20 96 C82 78, 138 118, 224 76 L224 192 L20 192 Z"
                fill="url(#flagFoldSheen)"
              />

              {/* Delicate golden wind rim along the top edge of the flag */}
              <path
                d="M-10 104 C54 68, 134 126, 260 64"
                stroke="#FDE047"
                strokeOpacity="0.32"
                strokeWidth="1.5"
                fill="none"
              >
                <animate
                  attributeName="d"
                  dur="5.2s"
                  repeatCount="indefinite"
                  calcMode="spline"
                  keySplines="0.45 0 0.55 1;0.45 0 0.55 1"
                  values="
                    M-10 104 C54 68, 134 126, 260 64;
                    M-10 96 C68 84, 148 104, 260 74;
                    M-10 104 C54 68, 134 126, 260 64
                  "
                />
              </path>
            </g>

            {/* Softly curved golden star riding & fluttering with the flag */}
            <g className="vp-star-flutter">
              <circle cx="122" cy="108" r="24" fill="url(#starSoftGlow)" />
              <path
                d="M122 86 Q123.2 86 124.2 89 L128 98.8 Q128.8 100.6 130.8 100.8 L141 101.6 Q144 102 144 103.2 Q144 104.4 141.6 106.4 L133.4 112.6 Q131.8 113.8 132.4 115.8 L135 125.6 Q135.8 128.4 134.6 129 Q133.4 129.6 131 127.8 L123.4 122 Q122 120.8 120.6 122 L113 127.8 Q110.6 129.6 109.4 129 Q108.2 128.4 109 125.6 L111.6 115.8 Q112.2 113.8 110.6 112.6 L102.4 106.4 Q100 104.4 100 103.2 Q100 102 103 101.6 L113.2 100.8 Q115.2 100.6 116 98.8 L119.8 89 Q120.8 86 122 86 Z"
                fill="url(#goldRibbonStar)"
                opacity="0.95"
              />
            </g>

            {/* Minimalist Vietnamese urban skyline silhouette anchored at bottom */}
            <path
              d="M0 188 L0 171 L12 171 L12 162 L24 162 L24 173 L34 173 L34 154 L46 154 L46 169 L56 169 L56 158 L66 158 L66 174 L76 174 L76 145 L82 137 L88 145 L88 171 L98 171 L98 160 L114 160 L114 175 L124 175 L124 164 L138 164 L138 172 L148 172 L148 153 L158 153 L158 167 L170 167 L170 140 L178 129 L186 140 L186 169 L198 169 L198 159 L212 159 L212 173 L226 173 L226 163 L248 163 L248 188 Z"
              fill="#FCE8E6"
              opacity="0.34"
            />
          </svg>
        </div>
      </aside>
    </>
  );
};
