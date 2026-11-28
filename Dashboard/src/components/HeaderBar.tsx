import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Bell,
  Clock,
  Menu,
  RefreshCw,
  Search,
  User,
  X,
} from 'lucide-react';
import { formatSignedPercent, formatVnNumber } from '../lib/financialLogic';
import type {
  DataSourceStatus,
  MarketOverviewPayload,
  NavSectionId,
  StockQuoteItem,
} from '../types/market';

interface HeaderBarProps {
  activeSection: NavSectionId;
  overview: MarketOverviewPayload;
  hasData: boolean;
  isRefreshing: boolean;
  source: DataSourceStatus;
  onRefresh: () => void;
  onOpenMobileNav: () => void;
  onNavigate: (section: NavSectionId) => void;
  onSelectStock: (stock: StockQuoteItem) => void;
}

const SECTION_TITLES: Record<NavSectionId, string> = {
  overview: 'Tổng quan thị trường',
  analysis: 'Phân tích thị trường',
  explainability: 'Giải thích & Kiểm chứng Market Regime',
  stocks: 'Cổ phiếu',
  technical: 'Biểu đồ kỹ thuật',
  sectors: 'Ngành & Dòng tiền',
  news: 'Tin tức',
  methodology: 'Phương pháp & Mô hình phân tích',
  tools: 'Công cụ',
};

export const HeaderBar: React.FC<HeaderBarProps> = ({
  activeSection,
  overview,
  hasData,
  isRefreshing,
  source,
  onRefresh,
  onOpenMobileNav,
  onNavigate,
  onSelectStock,
}) => {
  const [query, setQuery] = useState('');
  const [searchFocused, setSearchFocused] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const searchRef = useRef<HTMLDivElement>(null);
  const notifRef = useRef<HTMLDivElement>(null);
  const profileRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      const target = event.target as Node;
      if (searchRef.current && !searchRef.current.contains(target)) {
        setSearchFocused(false);
      }
      if (notifRef.current && !notifRef.current.contains(target)) {
        setNotifOpen(false);
      }
      if (profileRef.current && !profileRef.current.contains(target)) {
        setProfileOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const searchResults = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return { stocks: [], sectors: [], news: [] };

    return {
      stocks: overview.stocks
        .filter(
          (s) =>
            s.symbol.toLowerCase().includes(q) ||
            s.companyName.toLowerCase().includes(q) ||
            s.sector.toLowerCase().includes(q),
        )
        .slice(0, 5),
      sectors: overview.sectors
        .filter((sec) => sec.sector.toLowerCase().includes(q))
        .slice(0, 3),
      news: overview.news
        .filter(
          (n) =>
            n.title.toLowerCase().includes(q) ||
            n.category.toLowerCase().includes(q),
        )
        .slice(0, 3),
    };
  }, [query, overview]);

  const totalMatches =
    searchResults.stocks.length +
    searchResults.sectors.length +
    searchResults.news.length;

  return (
    <header className="w-full mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
      {/* Left title & update metadata */}
      <div className="flex items-start gap-3 min-w-0">
        <button
          type="button"
          onClick={onOpenMobileNav}
          aria-label="Mở menu điều hướng"
          className="lg:hidden mt-1 p-2 rounded-xl bg-white border border-[#EAE0D5] text-[#7F1D1D] hover:bg-[#FDF1F0] transition-colors shrink-0"
        >
          <Menu className="w-5 h-5" />
        </button>

        <div className="min-w-0">
          <h1 className="text-[24px] sm:text-[26px] font-extrabold tracking-tight text-[#7F1D1D] leading-tight truncate">
            {SECTION_TITLES[activeSection]}
          </h1>
          <div className="mt-1 flex items-center gap-1.5 text-[12.5px] text-[#6B5653] font-medium">
            <Clock className="w-3.5 h-3.5 text-[#9E1A1E] shrink-0" />
            <span className="tabular-nums truncate">
              {activeSection === 'technical' ? 'OHLCV lịch sử đã thu · chỉ báo theo từng mã' : hasData && overview.lastUpdated
                ? `Cập nhật: ${overview.lastUpdated}${
                    overview.sessionStatus ? ` (${overview.sessionStatus})` : ''
                  }`
                : 'Cập nhật: Chưa có dữ liệu thị trường'}
            </span>
          </div>
        </div>
      </div>

      {/* Right search & utility actions */}
      <div className="flex items-center gap-2.5 shrink-0">
        <div className={`relative flex-1 sm:w-[290px] md:w-[320px] ${activeSection === 'technical' ? 'hidden' : ''}`} ref={searchRef}>
          <Search className="w-4 h-4 text-[#9A8581] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            value={query}
            onFocus={() => setSearchFocused(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              setSearchFocused(true);
            }}
            placeholder="Tìm mã cổ phiếu, ngành, tin tức..."
            aria-label="Tìm mã cổ phiếu, ngành, tin tức"
            className="w-full h-10 pl-10 pr-8 rounded-full bg-white border border-[#E6DACD] text-[13px] text-[#2A1817] placeholder:text-[#9A8581] focus:outline-none focus:border-[#B9262A] focus:ring-2 focus:ring-[#B9262A]/15 transition-all"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="Xóa từ khóa tìm kiếm"
              className="absolute right-3 top-1/2 -translate-y-1/2 text-[#9A8581] hover:text-[#2A1817]"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}

          {searchFocused && query.trim().length > 0 && (
            <div className="absolute right-0 left-0 top-12 z-40 bg-white border border-[#EAE0D5] rounded-2xl shadow-lg p-2 max-h-[340px] overflow-y-auto">
              {!hasData ? (
                <div className="p-4 text-center text-xs text-[#6B5653]">
                  <p className="font-semibold text-[#2A1817]">Chưa có dữ liệu tìm kiếm</p>
                  <p className="mt-1">
                    Kết nối nguồn dữ liệu thị trường ở mục Công cụ để tìm mã cổ phiếu, ngành và tin tức.
                  </p>
                </div>
              ) : totalMatches === 0 ? (
                <div className="p-4 text-center text-xs text-[#6B5653]">
                  Không tìm thấy kết quả phù hợp cho "{query}".
                </div>
              ) : (
                <div className="space-y-2">
                  {searchResults.stocks.length > 0 && (
                    <div>
                      <p className="px-2.5 py-1 text-[11px] font-semibold text-[#8E7773]">
                        Cổ phiếu
                      </p>
                      {searchResults.stocks.map((stock) => (
                        <button
                          key={stock.symbol}
                          type="button"
                          onClick={() => {
                            onSelectStock(stock);
                            setSearchFocused(false);
                          }}
                          className="w-full flex items-center justify-between px-2.5 py-2 rounded-xl hover:bg-[#FBF8F4] text-left transition-colors"
                        >
                          <div className="min-w-0 pr-2">
                            <span className="font-mono font-bold text-xs text-[#2A1817]">
                              {stock.symbol}
                            </span>
                            <span className="text-xs text-[#6B5653] ml-2 truncate">
                              {stock.companyName}
                            </span>
                          </div>
                          <div className="text-right font-mono tabular-nums text-xs shrink-0">
                            <span className="font-semibold text-[#2A1817] mr-2">
                              {formatVnNumber(stock.price, 2)}
                            </span>
                            <span
                              className={
                                stock.changePercent == null ? 'text-[#9CA3AF]' : stock.changePercent >= 0 ? 'text-[#16A34A]' : 'text-[#DC2626]'
                              }
                            >
                              {formatSignedPercent(stock.changePercent)}
                            </span>
                          </div>
                        </button>
                      ))}
                    </div>
                  )}

                  {searchResults.sectors.length > 0 && (
                    <div>
                      <p className="px-2.5 py-1 text-[11px] font-semibold text-[#8E7773]">
                        Ngành
                      </p>
                      {searchResults.sectors.map((sec) => (
                        <button
                          key={sec.sector}
                          type="button"
                          onClick={() => {
                            onNavigate('sectors');
                            setSearchFocused(false);
                          }}
                          className="w-full flex items-center justify-between px-2.5 py-2 rounded-xl hover:bg-[#FBF8F4] text-left text-xs transition-colors"
                        >
                          <span className="font-semibold text-[#2A1817]">{sec.sector}</span>
                          <span
                            className={`font-mono tabular-nums font-semibold ${
                              sec.changePercent >= 0 ? 'text-[#16A34A]' : 'text-[#DC2626]'
                            }`}
                          >
                            {formatSignedPercent(sec.changePercent)}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  {searchResults.news.length > 0 && (
                    <div>
                      <p className="px-2.5 py-1 text-[11px] font-semibold text-[#8E7773]">
                        Tin tức
                      </p>
                      {searchResults.news.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            onNavigate('news');
                            setSearchFocused(false);
                          }}
                          className="w-full px-2.5 py-2 rounded-xl hover:bg-[#FBF8F4] text-left text-xs transition-colors block"
                        >
                          <p className="font-semibold text-[#2A1817] line-clamp-1">{item.title}</p>
                          <p className="text-[11px] text-[#8E7773] mt-0.5">
                            {item.date} · {item.category}
                          </p>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Refresh data button */}
        <button
          type="button"
          onClick={onRefresh}
          disabled={isRefreshing}
          aria-label="Làm mới dữ liệu thị trường"
          title="Làm mới dữ liệu"
          className="w-10 h-10 rounded-full bg-white border border-[#E6DACD] flex items-center justify-center text-[#7F1D1D] hover:bg-[#FDF1F0] hover:border-[#DFC2BE] transition-colors shrink-0 disabled:opacity-60"
        >
          <RefreshCw className={`w-4 h-4 ${isRefreshing ? 'animate-spin' : ''}`} />
        </button>

        {/* Notifications / Data source status popover */}
        <div className="relative" ref={notifRef}>
          <button
            type="button"
            onClick={() => setNotifOpen((prev) => !prev)}
            aria-label="Trạng thái kết nối dữ liệu"
            className="w-10 h-10 rounded-full bg-white border border-[#E6DACD] flex items-center justify-center text-[#7F1D1D] hover:bg-[#FDF1F0] hover:border-[#DFC2BE] transition-colors shrink-0"
          >
            <Bell className="w-[18px] h-[18px]" />
          </button>
          {notifOpen && (
            <div className="absolute right-0 top-12 z-40 w-80 bg-white border border-[#EAE0D5] rounded-2xl shadow-lg p-4 text-xs">
              <div className="flex items-center justify-between mb-2">
                <span className="font-bold text-[#7F1D1D] text-sm">Thông báo hệ thống</span>
                <span className="font-medium text-[#6B5653]">
                  {source.connected ? 'Đã kết nối' : 'Chưa kết nối'}
                </span>
              </div>
              <p className="text-[#6B5653] leading-relaxed">{source.sourceLabel}</p>
              {source.errorMessage && (
                <p className="mt-2 text-[#B91C1C] bg-[#FDF1F0] p-2 rounded-lg border border-[#F3D2CE]">
                  {source.errorMessage}
                </p>
              )}
              <button
                type="button"
                onClick={() => {
                  setNotifOpen(false);
                  onNavigate('tools');
                }}
                className="mt-3 w-full py-2 px-3 rounded-xl bg-[#FDF1F0] hover:bg-[#FADBD8] text-[#9E1A1E] font-semibold transition-colors"
              >
                Mở cấu hình nguồn dữ liệu
              </button>
            </div>
          )}
        </div>

        {/* User workspace profile button */}
        <div className="relative" ref={profileRef}>
          <button
            type="button"
            onClick={() => setProfileOpen((prev) => !prev)}
            aria-label="Thông tin phiên làm việc"
            className="w-10 h-10 rounded-full bg-[#B9262A] text-white flex items-center justify-center hover:bg-[#98181C] transition-colors shrink-0"
          >
            <User className="w-[18px] h-[18px]" />
          </button>
          {profileOpen && (
            <div className="absolute right-0 top-12 z-40 w-64 bg-white border border-[#EAE0D5] rounded-2xl shadow-lg p-4 text-xs">
              <p className="font-bold text-sm text-[#2A1817]">Không gian VietPulse</p>
              <p className="text-[#6B5653] mt-0.5">
                Phân hệ theo dõi thị trường chứng khoán Việt Nam
              </p>
              <div className="mt-3 pt-3 border-t border-[#EAE0D5] space-y-1.5 text-[#6B5653]">
                <div className="flex justify-between">
                  <span>Sàn hỗ trợ</span>
                  <span className="font-mono font-semibold text-[#2A1817]">HSX · HNX · UPCOM</span>
                </div>
                <div className="flex justify-between">
                  <span>Chế độ dữ liệu</span>
                  <span className="font-semibold text-[#2A1817]">
                    {source.connected ? 'Thực tế' : 'Chờ kết nối'}
                  </span>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
};
