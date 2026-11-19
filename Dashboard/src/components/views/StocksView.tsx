import React, { useMemo, useState } from 'react';
import { ArrowUpDown, Search, Star } from 'lucide-react';
import {
  formatSignedDelta,
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
} from '../../lib/financialLogic';
import type { ExchangeCode, StockQuoteItem } from '../../types/market';
import { ChartSkeleton, EmptyDataState } from '../ui/CardShell';

interface StocksViewProps {
  stocks: StockQuoteItem[];
  board?: string;
  onBoardChange?: (board: string) => void;
  isLoading: boolean;
  watchlist: string[];
  onToggleWatch: (symbol: string) => void;
  onSelectStock: (stock: StockQuoteItem) => void;
}

type SortField = 'symbol' | 'price' | 'changePercent' | 'volumeShares' | 'tradingValueBillion';

const boardToExchange = (board?: string): 'ALL' | ExchangeCode => {
  if (!board || board === 'ALL') return 'ALL';
  if (board === 'HOSE' || board === 'HSX') return 'HSX';
  if (board === 'HNX') return 'HNX';
  if (board === 'UPCOM') return 'UPCOM';
  return 'ALL';
};

const exchangeToBoard = (exchange: 'ALL' | ExchangeCode): string =>
  exchange === 'HSX' ? 'HOSE' : exchange;

export const StocksView: React.FC<StocksViewProps> = ({
  stocks,
  board,
  onBoardChange,
  isLoading,
  watchlist,
  onToggleWatch,
  onSelectStock,
}) => {
  const [search, setSearch] = useState('');
  const [localExchangeFilter, setLocalExchangeFilter] = useState<'ALL' | ExchangeCode>('ALL');
  const [sectorFilter, setSectorFilter] = useState('ALL');
  const [onlyWatchlist, setOnlyWatchlist] = useState(false);
  const [sortField, setSortField] = useState<SortField>('tradingValueBillion');
  const [sortDesc, setSortDesc] = useState(true);

  const exchangeFilter: 'ALL' | ExchangeCode = onBoardChange
    ? boardToExchange(board)
    : localExchangeFilter;

  const handleExchangeChange = (ex: 'ALL' | ExchangeCode) => {
    if (onBoardChange) {
      onBoardChange(exchangeToBoard(ex));
    } else {
      setLocalExchangeFilter(ex);
    }
  };

  const sectors = useMemo(() => {
    const set = new Set(stocks.map((s) => s.sector).filter(Boolean));
    return ['ALL', ...Array.from(set)];
  }, [stocks]);

  const activeSectorFilter = sectors.includes(sectorFilter) ? sectorFilter : 'ALL';

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return stocks
      .filter((s) => {
        if (onlyWatchlist && !watchlist.includes(s.symbol)) return false;
        if (exchangeFilter !== 'ALL' && s.exchange !== exchangeFilter) return false;
        if (activeSectorFilter !== 'ALL' && s.sector !== activeSectorFilter) return false;
        if (
          q &&
          !s.symbol.toLowerCase().includes(q) &&
          !s.companyName.toLowerCase().includes(q) &&
          !s.sector.toLowerCase().includes(q)
        ) {
          return false;
        }
        return true;
      })
      .sort((a, b) => {
        const av = a[sortField];
        const bv = b[sortField];
        if (typeof av === 'string' && typeof bv === 'string') {
          return sortDesc ? bv.localeCompare(av) : av.localeCompare(bv);
        }
        const diff = Number(av) - Number(bv);
        return sortDesc ? -diff : diff;
      });
  }, [stocks, search, exchangeFilter, activeSectorFilter, onlyWatchlist, watchlist, sortField, sortDesc]);

  const handleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDesc((prev) => !prev);
    } else {
      setSortField(field);
      setSortDesc(field !== 'symbol');
    }
  };

  return (
    <div className="space-y-4">
      {/* Filter Toolbar */}
      <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex items-center gap-1 p-1 bg-[#F6EFE7] rounded-xl">
            {(['ALL', 'HSX', 'HNX', 'UPCOM'] as const).map((ex) => (
              <button
                key={ex}
                type="button"
                onClick={() => handleExchangeChange(ex)}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors whitespace-nowrap ${
                  exchangeFilter === ex
                    ? 'bg-white text-[#9E1A1E] shadow-xs'
                    : 'text-[#6B5653] hover:text-[#2A1817]'
                }`}
              >
                {ex === 'ALL' ? 'Tất cả sàn' : ex}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => setOnlyWatchlist((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border text-xs font-semibold transition-colors whitespace-nowrap ${
              onlyWatchlist
                ? 'bg-[#FEF3C7] border-[#F6D365] text-[#92400E]'
                : 'bg-[#FBF8F4] border-[#E6DACD] text-[#5E403D] hover:border-[#C7B4A3]'
            }`}
          >
            <Star className={`w-3.5 h-3.5 ${onlyWatchlist ? 'fill-current' : ''}`} />
            <span>Theo dõi ({watchlist.length})</span>
          </button>

          <select
            value={activeSectorFilter}
            onChange={(e) => setSectorFilter(e.target.value)}
            aria-label="Lọc theo ngành"
            className="h-9 px-3 rounded-xl bg-[#FBF8F4] border border-[#E6DACD] text-xs font-medium text-[#2A1817] focus:outline-none focus:border-[#B9262A]"
          >
            {sectors.map((sec) => (
              <option key={sec} value={sec}>
                {sec === 'ALL' ? 'Tất cả ngành' : sec}
              </option>
            ))}
          </select>
        </div>

        <div className="relative w-full lg:w-72">
          <Search className="w-4 h-4 text-[#9A8581] absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Lọc mã, tên công ty..."
            className="w-full h-9 pl-9 pr-3 rounded-xl bg-[#FBF8F4] border border-[#E6DACD] text-xs text-[#2A1817] placeholder:text-[#9A8581] focus:outline-none focus:border-[#B9262A]"
          />
        </div>
      </div>

      {/* Stock Quote Table */}
      <div className="bg-white border border-[#EAE0D5] rounded-2xl p-4 sm:p-5">
        {isLoading ? (
          <ChartSkeleton heightClass="h-[340px]" />
        ) : stocks.length === 0 ? (
          <EmptyDataState
            label="Chưa có dữ liệu bảng giá cổ phiếu"
            hint="Kết nối nguồn dữ liệu thực tế hoặc nạp snapshot JSON trong mục Công cụ."
          />
        ) : filtered.length === 0 ? (
          <EmptyDataState
            compact
            label="Không có cổ phiếu phù hợp bộ lọc"
            hint="Thử thay đổi sàn giao dịch, nhóm ngành hoặc từ khóa tìm kiếm."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-[#EAE0D5] text-[#6B5653] text-xs font-semibold">
                  <th className="py-2.5 w-8 text-center" aria-label="Theo dõi" />
                  <th className="py-2.5 text-left">
                    <button
                      type="button"
                      onClick={() => handleSort('symbol')}
                      className="inline-flex items-center gap-1 hover:text-[#9E1A1E]"
                    >
                      <span>Mã</span>
                      <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="py-2.5 text-left">Doanh nghiệp</th>
                  <th className="py-2.5 text-left">Sàn · Ngành</th>
                  <th className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => handleSort('price')}
                      className="inline-flex items-center gap-1 hover:text-[#9E1A1E]"
                    >
                      <span>Close SSI</span>
                      <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="py-2.5 text-right">+/-</th>
                  <th className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => handleSort('changePercent')}
                      className="inline-flex items-center gap-1 hover:text-[#9E1A1E]"
                    >
                      <span>%</span>
                      <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => handleSort('volumeShares')}
                      className="inline-flex items-center gap-1 hover:text-[#9E1A1E]"
                    >
                      <span>KLGD</span>
                      <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => handleSort('tradingValueBillion')}
                      className="inline-flex items-center gap-1 hover:text-[#9E1A1E]"
                    >
                      <span>GTGD (tỷ)</span>
                      <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F4ECE3] tabular-nums">
                {filtered.map((item) => {
                const isUp = item.changePercent != null && item.changePercent >= 0;
                  const watched = watchlist.includes(item.symbol);
                  return (
                    <tr
                      key={item.symbol}
                      onClick={() => onSelectStock(item)}
                      className="hover:bg-[#FBF8F4] cursor-pointer transition-colors"
                    >
                      <td
                        className="py-2.5 text-center"
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleWatch(item.symbol);
                        }}
                      >
                        <button
                          type="button"
                          aria-label={`Theo dõi ${item.symbol}`}
                          className={`p-1 rounded hover:bg-[#EFE6DC] ${
                            watched ? 'text-[#D97706]' : 'text-[#C7B4A3]'
                          }`}
                        >
                          <Star className={`w-3.5 h-3.5 ${watched ? 'fill-current' : ''}`} />
                        </button>
                      </td>
                      <td
                        className={`py-2.5 font-mono font-bold ${
                          isUp ? 'text-[#15803D]' : 'text-[#B91C1C]'
                        }`}
                      >
                        {item.symbol}
                      </td>
                      <td className="py-2.5 text-[#2A1817] font-medium max-w-[220px] truncate">
                        {item.companyName}
                      </td>
                      <td className="py-2.5 text-xs text-[#6B5653]">
                        <span className="font-mono font-semibold text-[#2A1817]">
                          {item.exchange}
                        </span>
                        <span aria-hidden="true"> · </span>
                        <span>{item.sector}</span>
                      </td>
                      <td className="py-2.5 text-right font-mono font-semibold text-[#2A1817]">
                        {formatVnNumber(item.price, 2)}
                      </td>
                      <td
                        className={`py-2.5 text-right font-mono font-semibold ${
                        item.changePercent == null ? 'text-[#9CA3AF]' : isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                        }`}
                      >
                        {formatSignedDelta(item.change, 2)}
                      </td>
                      <td
                        className={`py-2.5 text-right font-mono font-bold ${
                        item.changePercent == null ? 'text-[#9CA3AF]' : isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                        }`}
                      >
                        {formatSignedPercent(item.changePercent)}
                      </td>
                      <td className="py-2.5 text-right font-mono text-[#5E403D]">
                        {formatVnInteger(item.volumeShares)}
                      </td>
                      <td className="py-2.5 text-right font-mono font-semibold text-[#2A1817]">
                        {formatVnNumber(item.tradingValueBillion, 1)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
