import React from 'react';
import { Star, TrendingDown, TrendingUp, X } from 'lucide-react';
import {
  formatSignedDelta,
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
} from '../lib/financialLogic';
import type { StockQuoteItem } from '../types/market';

interface StockDetailDrawerProps {
  stock: StockQuoteItem | null;
  isWatched: boolean;
  onToggleWatch: (symbol: string) => void;
  onClose: () => void;
  onOpenChart: (stock: StockQuoteItem) => void;
}

export const StockDetailDrawer: React.FC<StockDetailDrawerProps> = ({
  stock,
  isWatched,
  onToggleWatch,
  onClose,
  onOpenChart,
}) => {
  if (!stock) return null;

  const isUp = stock.changePercent != null && stock.changePercent >= 0;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/40 flex justify-end"
      onClick={onClose}
    >
      <aside
        aria-label={`Chi tiết cổ phiếu ${stock.symbol}`}
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-md bg-[#FBF8F4] h-full border-l border-[#EAE0D5] p-6 overflow-y-auto shadow-2xl flex flex-col justify-between"
      >
        <div>
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="font-mono text-2xl font-extrabold text-[#7F1D1D]">
                  {stock.symbol}
                </h2>
                <span className="text-xs font-semibold text-[#6B5653]">
                  · {stock.exchange} · {stock.sector}
                </span>
              </div>
              <p className="text-sm font-medium text-[#5E403D] mt-1">
                {stock.companyName}
              </p>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => onToggleWatch(stock.symbol)}
                aria-label={isWatched ? 'Bỏ theo dõi mã' : 'Theo dõi mã'}
                className={`p-2 rounded-xl border transition-colors ${
                  isWatched
                    ? 'bg-[#FEF3C7] border-[#F6D365] text-[#B45309]'
                    : 'bg-white border-[#EAE0D5] text-[#6B5653] hover:text-[#9E1A1E]'
                }`}
              >
                <Star className={`w-4 h-4 ${isWatched ? 'fill-current' : ''}`} />
              </button>
              <button
                type="button"
                onClick={onClose}
                aria-label="Đóng chi tiết cổ phiếu"
                className="p-2 rounded-xl bg-white border border-[#EAE0D5] text-[#6B5653] hover:text-[#2A1817]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Price banner */}
          <div className="mt-5 bg-white border border-[#EAE0D5] rounded-2xl p-4">
            <p className="text-xs font-medium text-[#6B5653]">Close EOD nguồn SSI · cơ sở giá chưa xác minh</p>
            <div className="mt-1 flex items-baseline gap-3">
              <span className="font-mono tabular-nums text-3xl font-extrabold text-[#2A1817]">
                {formatVnNumber(stock.price, 2)}
              </span>
              <span
                className={`inline-flex items-center gap-1 font-mono tabular-nums text-sm font-bold ${
                  stock.changePercent == null ? 'text-[#9CA3AF]' : isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                }`}
              >
                {isUp ? (
                  <TrendingUp className="w-4 h-4" />
                ) : (
                  <TrendingDown className="w-4 h-4" />
                )}
                {formatSignedDelta(stock.change, 2)} ({formatSignedPercent(stock.changePercent)})
              </span>
            </div>
          </div>

          {/* Key quote metrics */}
          <div className="mt-4 bg-white border border-[#EAE0D5] rounded-2xl divide-y divide-[#F4ECE3] text-sm">
            <div className="flex items-center justify-between px-4 py-3">
              <span className="text-[#6B5653]">Khối lượng giao dịch</span>
              <span className="font-mono tabular-nums font-semibold text-[#2A1817]">
                {formatVnInteger(stock.volumeShares)} cp
              </span>
            </div>
            <div className="flex items-center justify-between px-4 py-3">
              <span className="text-[#6B5653]">Giá trị giao dịch</span>
              <span className="font-mono tabular-nums font-semibold text-[#2A1817]">
                {formatVnNumber(stock.tradingValueBillion, 2)} tỷ đồng
              </span>
            </div>
            {stock.referencePrice !== undefined && (
              <div className="flex items-center justify-between px-4 py-3">
                <span className="text-[#6B5653]">Giá tham chiếu</span>
                <span className="font-mono tabular-nums font-semibold text-[#D97706]">
                  {formatVnNumber(stock.referencePrice, 2)}
                </span>
              </div>
            )}
            {stock.high !== undefined && stock.low !== undefined && (
              <div className="flex items-center justify-between px-4 py-3">
                <span className="text-[#6B5653]">Biên độ trong phiên</span>
                <span className="font-mono tabular-nums font-semibold text-[#2A1817]">
                  {formatVnNumber(stock.low, 2)} – {formatVnNumber(stock.high, 2)}
                </span>
              </div>
            )}
            {stock.foreignNetBillion !== undefined && (
              <div className="flex items-center justify-between px-4 py-3">
                <span className="text-[#6B5653]">Khối ngoại ròng</span>
                <span
                  className={`font-mono tabular-nums font-semibold ${
                    stock.foreignNetBillion >= 0 ? 'text-[#16A34A]' : 'text-[#DC2626]'
                  }`}
                >
                  {formatSignedDelta(stock.foreignNetBillion, 2)} tỷ
                </span>
              </div>
            )}
          </div>
        </div>

        <div className="mt-6 space-y-2"><button type="button" onClick={() => onOpenChart(stock)}
          className="w-full rounded-xl bg-[#9E1A1E] px-4 py-3 text-sm font-semibold text-white hover:bg-[#7F1D1D]">Mở biểu đồ kỹ thuật</button>
          <button type="button" onClick={onClose} className="w-full rounded-xl border border-[#EAE0D5] px-4 py-2.5 text-sm font-semibold text-[#6B5653]">Đóng bảng chi tiết</button>
        </div>
      </aside>
    </div>
  );
};
