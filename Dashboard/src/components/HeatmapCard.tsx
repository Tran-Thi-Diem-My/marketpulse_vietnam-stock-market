import React, { useMemo, useState } from 'react';
import { formatSignedPercent, formatVnNumber } from '../lib/financialLogic';
import type { HeatmapStockItem } from '../types/market';
import { CardShell, ChartSkeleton, EmptyDataState } from './ui/CardShell';

interface HeatmapCardProps {
  items: HeatmapStockItem[];
  isLoading: boolean;
  onSelectSymbol?: (symbol: string) => void;
  fullHeight?: boolean;
}

type ScopeFilter = 'ALL' | 'VN30' | 'HSX' | 'HNX' | 'UPCOM';

function getTileColor(pct: number | null): { bg: string; text: string } {
  if (pct == null) return { bg: '#9CA3AF', text: '#FFFFFF' };
  if (pct >= 3) return { bg: '#15803D', text: '#FFFFFF' };
  if (pct >= 1.5) return { bg: '#16A34A', text: '#FFFFFF' };
  if (pct > 0.2) return { bg: '#65A30D', text: '#FFFFFF' };
  if (pct >= -0.2) return { bg: '#D97706', text: '#FFFFFF' };
  if (pct > -1.5) return { bg: '#E05D5D', text: '#FFFFFF' };
  return { bg: '#B91C1C', text: '#FFFFFF' };
}

export const HeatmapCard: React.FC<HeatmapCardProps> = ({
  items,
  isLoading,
  onSelectSymbol,
  fullHeight = false,
}) => {
  const [scope, setScope] = useState<ScopeFilter>('ALL');
  const [hovered, setHovered] = useState<HeatmapStockItem | null>(null);
  const vn30Reference = items.find(item => item.vn30SnapshotDate && item.vn30SourceUrl);

  const filtered = useMemo(() => {
    const base = items.filter((item) => {
      if (scope === 'ALL') return true;
      if (scope === 'VN30') return Boolean(item.isVn30);
      return item.exchange === scope;
    });
    return [...base]
      .sort((a, b) => (b.marketCapBillion || b.tradingValueBillion) - (a.marketCapBillion || a.tradingValueBillion))
      .slice(0, 18);
  }, [items, scope]);

  const majorTiles = filtered.slice(0, 9);
  const minorTiles = filtered.slice(9, 18);

  return (
    <CardShell
      title="Bản đồ nhiệt thị trường"
      infoText="Hiển thị tối đa 18 mã có giá trị khớp lệnh cao nhất trong phạm vi chọn. Màu biểu thị tỷ lệ thay đổi SSI; xám là chưa xác định. Chưa có dữ liệu vốn hóa. VN30 dùng danh sách quan sát từ Vietstock, không phải thành phần lịch sử."
      headerRight={
        <select
          value={scope}
          onChange={(e) => setScope(e.target.value as ScopeFilter)}
          aria-label="Phạm vi bản đồ nhiệt"
          className="h-7 px-2.5 rounded-lg bg-[#FBF8F4] border border-[#E6DACD] text-[12px] font-medium text-[#2A1817] focus:outline-none focus:border-[#B9262A]"
        >
          <option value="ALL">Toàn thị trường</option>
          <option value="VN30" disabled={!vn30Reference}>VN30{vn30Reference ? ' — danh sách tham chiếu' : ' — chưa có danh sách xác minh'}</option>
          <option value="HSX">HSX</option>
          <option value="HNX">HNX</option>
          <option value="UPCOM">UPCOM</option>
        </select>
      }
      className={fullHeight ? 'h-full' : ''}
    >
      {scope === 'VN30' && vn30Reference && <p className="mb-3 text-[11px] leading-relaxed text-[#8E7773]">Danh sách quan sát ngày {vn30Reference.vn30SnapshotDate} từ <a href={vn30Reference.vn30SourceUrl} target="_blank" rel="noopener noreferrer" className="underline">Vietstock</a>. Đang có {items.filter(item => item.isVn30).length}/30 mã trong phạm vi EOD đã chọn; hiển thị tối đa 18 mã. Bộ lọc không đại diện thành phần VN30 lịch sử.</p>}
      {isLoading ? (
        <ChartSkeleton heightClass={fullHeight ? 'h-[320px]' : 'h-[200px]'} />
      ) : filtered.length === 0 ? (
        <EmptyDataState compact />
      ) : (
        <div className="relative">
          {hovered && (
            <div className="mb-2 px-3 py-1.5 rounded-xl bg-[#2A1817] text-[#FBF8F4] text-[11.5px] flex items-center justify-between gap-2">
              <div className="truncate">
                <span className="font-mono font-bold text-[#F6D365]">{hovered.symbol}</span>
                <span className="mx-1.5 text-[#A8928D]">·</span>
                <span>{hovered.sector}</span>
              </div>
              <div className="font-mono tabular-nums shrink-0">
                <span className="mr-2">{formatVnNumber(hovered.price, 2)}</span>
                <span
                  className={
                    hovered.changePercent == null ? 'text-[#9CA3AF]' : hovered.changePercent >= 0 ? 'text-[#4ADE80]' : 'text-[#FCA5A5]'
                  }
                >
                  {formatSignedPercent(hovered.changePercent)}
                </span>
              </div>
            </div>
          )}

          <div
            className={`grid grid-cols-12 gap-1 ${
              fullHeight ? 'min-h-[300px]' : 'min-h-[196px]'
            }`}
          >
            {/* Major 3x3 weighted tiles */}
            <div className="col-span-9 grid grid-cols-3 gap-1">
              {majorTiles.map((tile) => {
                const { bg, text } = getTileColor(tile.changePercent);
                return (
                  <button
                    key={tile.symbol}
                    type="button"
                    onMouseEnter={() => setHovered(tile)}
                    onMouseLeave={() => setHovered(null)}
                    onClick={() => onSelectSymbol?.(tile.symbol)}
                    style={{ backgroundColor: bg, color: text }}
                    className="rounded-md p-2 flex flex-col items-center justify-center text-center transition-transform duration-150 hover:scale-[1.02] hover:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2A1817]"
                  >
                    <span className="font-mono font-bold text-[13px] leading-tight">
                      {tile.symbol}
                    </span>
                    <span className="font-mono tabular-nums text-[11.5px] opacity-95 mt-0.5">
                      {formatSignedPercent(tile.changePercent)}
                    </span>
                  </button>
                );
              })}
            </div>

            {/* Secondary cluster tiles */}
            <div className="col-span-3 grid grid-cols-2 gap-1">
              {minorTiles.map((tile) => {
                const { bg, text } = getTileColor(tile.changePercent);
                return (
                  <button
                    key={tile.symbol}
                    type="button"
                    onMouseEnter={() => setHovered(tile)}
                    onMouseLeave={() => setHovered(null)}
                    onClick={() => onSelectSymbol?.(tile.symbol)}
                    style={{ backgroundColor: bg, color: text }}
                    className="rounded-sm p-1 flex flex-col items-center justify-center text-center transition-transform duration-150 hover:scale-105 hover:z-10"
                  >
                    <span className="font-mono font-bold text-[10px] leading-none">
                      {tile.symbol}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </CardShell>
  );
};
