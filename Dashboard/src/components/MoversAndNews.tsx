import React, { useMemo, useState } from 'react';
import { NewsImage } from './NewsImage';
import { ArrowRight, Newspaper, X } from 'lucide-react';
import {
  formatSignedDelta,
  formatSignedPercent,
  formatVnNumber,
  getTopMovers,
} from '../lib/financialLogic';
import type {
  MarketNewsItem,
  SectorFlowItem,
  StockQuoteItem,
} from '../types/market';
import { CardShell, ChartSkeleton, EmptyDataState } from './ui/CardShell';
import { NewsArticleModal } from './NewsArticleModal';
import { newsTime } from '../lib/newsFormatting';

// ---------------------------------------------------------------------------
// Movers Table Card (Top tăng / Top giảm / Theo ngành)
// ---------------------------------------------------------------------------
interface MoversTableCardProps {
  stocks: StockQuoteItem[];
  sectors: SectorFlowItem[];
  isLoading: boolean;
  onSelectStock: (stock: StockQuoteItem) => void;
  onViewMore: () => void;
}

type MoverTab = 'gainers' | 'losers' | 'sectors';

export const MoversTableCard: React.FC<MoversTableCardProps> = ({
  stocks,
  sectors,
  isLoading,
  onSelectStock,
  onViewMore,
}) => {
  const [tab, setTab] = useState<MoverTab>('gainers');

  const topGainers = useMemo(() => getTopMovers(stocks, 'gainers', 5), [stocks]);
  const topLosers = useMemo(() => getTopMovers(stocks, 'losers', 5), [stocks]);
  const topSectors = useMemo(
    () => [...sectors].sort((a, b) => b.changePercent - a.changePercent).slice(0, 5),
    [sectors],
  );

  return (
    <section className="bg-white border border-[#EAE0D5] rounded-2xl p-4 sm:p-5 flex flex-col">
      {/* Segmented filter tabs */}
      <div className="grid grid-cols-3 gap-1 p-1 bg-[#F6EFE7] rounded-xl mb-3">
        {(
          [
            { id: 'gainers', label: 'Top tăng' },
            { id: 'losers', label: 'Top giảm' },
            { id: 'sectors', label: 'Theo ngành' },
          ] as const
        ).map((item) => {
          const active = tab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`py-1.5 px-2 rounded-lg text-[12.5px] font-semibold transition-all whitespace-nowrap ${
                active
                  ? 'bg-white text-[#9E1A1E] shadow-xs'
                  : 'text-[#6B5653] hover:text-[#2A1817]'
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {isLoading ? (
        <ChartSkeleton heightClass="h-[190px]" />
      ) : tab === 'sectors' ? (
        topSectors.length === 0 ? (
          <EmptyDataState compact />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[12.5px]">
              <thead>
                <tr className="border-b border-[#EFE6DC] text-[#6B5653] font-semibold">
                  <th className="py-2 text-left">Ngành</th>
                  <th className="py-2 text-right">GTGD (tỷ)</th>
                  <th className="py-2 text-right">%</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#F4ECE3] tabular-nums">
                {topSectors.map((sec) => {
                  const isUp = sec.changePercent >= 0;
                  return (
                    <tr key={sec.sector} className="hover:bg-[#FBF8F4] transition-colors">
                      <td className="py-2.5 font-semibold text-[#2A1817]">{sec.sector}</td>
                      <td className="py-2.5 text-right font-mono text-[#5E403D]">
                        {formatVnNumber(sec.tradingValueBillion, 0)}
                      </td>
                      <td
                        className={`py-2.5 text-right font-mono font-bold ${
                          isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                        }`}
                      >
                        {formatSignedPercent(sec.changePercent)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )
      ) : (tab === 'gainers' ? topGainers : topLosers).length === 0 ? (
        <EmptyDataState compact />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead>
              <tr className="border-b border-[#EFE6DC] text-[#6B5653] font-semibold">
                <th className="py-2 text-left">Mã</th>
                <th className="py-2 text-right">Close SSI</th>
                <th className="py-2 text-right">+/-</th>
                <th className="py-2 text-right">%</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#F4ECE3] tabular-nums">
              {(tab === 'gainers' ? topGainers : topLosers).map((row) => {
                const isUp = row.changePercent != null && row.changePercent >= 0;
                return (
                  <tr
                    key={row.symbol}
                    onClick={() => onSelectStock(row)}
                    className="hover:bg-[#FBF8F4] cursor-pointer transition-colors"
                  >
                    <td
                      className={`py-2.5 font-mono font-bold ${
                        isUp ? 'text-[#15803D]' : 'text-[#B91C1C]'
                      }`}
                    >
                      {row.symbol}
                    </td>
                    <td className="py-2.5 text-right font-mono font-semibold text-[#2A1817]">
                      {formatVnNumber(row.price, 2)}
                    </td>
                    <td
                      className={`py-2.5 text-right font-mono font-semibold ${
                        isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                      }`}
                    >
                      {formatSignedDelta(row.change, 2)}
                    </td>
                    <td
                      className={`py-2.5 text-right font-mono font-bold ${
                        isUp ? 'text-[#16A34A]' : 'text-[#DC2626]'
                      }`}
                    >
                      {formatSignedPercent(row.changePercent)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div className="mt-3 pt-2 border-t border-[#F4ECE3] flex justify-center">
        <button
          type="button"
          onClick={onViewMore}
          className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-[#9E1A1E] hover:text-[#7F1D1D] transition-colors"
        >
          <span>Xem thêm</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </button>
      </div>
    </section>
  );
};

// ---------------------------------------------------------------------------
// News Highlight Card (Tin tức nổi bật)
// ---------------------------------------------------------------------------
interface NewsHighlightCardProps {
  news: MarketNewsItem[];
  isLoading: boolean;
  onViewMore: () => void;
}

export const NewsHighlightCard: React.FC<NewsHighlightCardProps> = ({
  news,
  isLoading,
  onViewMore,
}) => {
  const [selectedArticle, setSelectedArticle] = useState<MarketNewsItem | null>(null);
  const items = news.slice(0, 3);

  return (
    <>
      <CardShell
        title="Tin RSS nổi bật"
        headerRight={
          <button
            type="button"
            onClick={onViewMore}
            className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-[#9E1A1E] hover:text-[#7F1D1D] transition-colors whitespace-nowrap"
          >
            <span>Xem thêm</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        }
      >
        {isLoading ? (
          <ChartSkeleton heightClass="h-[195px]" />
        ) : items.length === 0 ? (
          <EmptyDataState compact />
        ) : (
          <div className="divide-y divide-[#F4ECE3]">
            {items.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setSelectedArticle(item)}
                className="w-full py-2.5 first:pt-0 last:pb-0 flex items-start gap-3 text-left group"
              >
                <NewsImage item={item} className="w-20 h-14 rounded-lg border border-[#EAE0D5] shrink-0" compact />

                <div className="min-w-0 flex-1">
                  <h3 className="text-[13px] font-bold text-[#2A1817] leading-snug line-clamp-2 group-hover:text-[#9E1A1E] transition-colors">
                    {item.title}
                  </h3>
                  <p className="mt-1 text-[11.5px] text-[#8E7773] font-medium">
                    <span className="font-mono tabular-nums">{newsTime(item.publishedAt || item.date)}</span>
                    <span aria-hidden="true"> · </span>
                    <span>{item.attribution || item.source} · {item.category}</span>
                  </p>
                </div>
              </button>
            ))}
          </div>
        )}
      </CardShell>

      <NewsArticleModal item={selectedArticle} onClose={() => setSelectedArticle(null)} />
    </>
  );
};
