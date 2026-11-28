import { useState } from 'react';
import type { MarketOverviewPayload } from '../types/market';

export function EodPreviewNotice({ metadata }: { metadata?: MarketOverviewPayload['metadata'] }) {
  const [query, setQuery] = useState('');
  const unknown = (metadata?.unknownStocks ?? []).filter(row => `${row.symbol} ${row.board}`.toLowerCase().includes(query.toLowerCase().trim()));
  return <section aria-label="Dữ liệu xem trước chưa xác nhận" className="my-3 rounded-xl border-2 border-amber-400 bg-amber-50 p-4 text-sm text-amber-950">
    <strong>XEM TRƯỚC · CHƯA XÁC NHẬN ĐẦY ĐỦ</strong>
    <p className="mt-1">Giá hợp lệ đã thu ngày 18–19/11 có thể xem tại đây. Các số tổng hợp chỉ tính trên mã đã có dữ liệu, chưa đại diện đầy đủ toàn sàn. Timeline Market Regime phiên chưa xác nhận giữ UNCLASSIFIED; ô trạng thái lấy phiên đã xác nhận mới nhất và ghi rõ ngày.</p>
    <p className="mt-1">Mã thiếu giữ UNKNOWN; không tự điền giá hoặc dùng giá phiên trước thay thế. Dữ liệu chính thức và lịch đồng bộ được giữ nguyên.</p>
    {metadata?.isPreview && metadata.eligibleStocks !== undefined && metadata.eligibleStocks > 0 && <>
      <p className="mt-2 font-semibold">{metadata.tradingDate} · {metadata.board}: {metadata.validPriceStocks}/{metadata.eligibleStocks} mã có giá hợp lệ · {metadata.unknownStockCount} UNKNOWN</p>
      <details className="mt-2"><summary className="cursor-pointer font-semibold">Danh sách mã UNKNOWN ({metadata.unknownStockCount})</summary>
        <input aria-label="Tìm mã UNKNOWN" value={query} onChange={event => setQuery(event.target.value)} placeholder="Tìm mã hoặc sàn…" className="my-2 rounded-lg border border-amber-300 bg-white p-2" />
        <div className="max-h-64 overflow-auto"><table className="w-full text-left"><thead><tr><th className="p-2">Mã</th><th>Sàn</th><th>Phiên</th><th>Trạng thái</th><th>Giá</th></tr></thead>
          <tbody>{unknown.map(row => <tr key={`${row.board}:${row.symbol}:${row.date}`}><td className="p-2 font-mono">{row.symbol}</td><td>{row.board}</td><td>{row.date}</td><td>UNKNOWN</td><td>—</td></tr>)}</tbody></table>
          {!unknown.length && <p className="p-2">Không có mã UNKNOWN phù hợp.</p>}</div>
      </details>
    </>}
  </section>;
}
