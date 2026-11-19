import { X } from 'lucide-react';
import type { MarketNewsItem } from '../types/market';
import { newsTime } from '../lib/newsFormatting';
import { newsPalette } from './NewsArtwork';
import { NewsImage } from './NewsImage';

export function NewsArticleModal({ item, onClose }: { item: MarketNewsItem | null; onClose: () => void }) {
  if (!item) return null;
  return <div className="fixed inset-0 z-50 bg-black/45 flex items-center justify-center p-4" onClick={onClose}>
    <section role="dialog" aria-modal="true" aria-label="Chi tiết tin RSS" className="w-full max-w-xl max-h-[85vh] overflow-auto bg-white border border-slate-200 rounded-2xl p-6 shadow-xl" onClick={e => e.stopPropagation()}>
      <NewsImage item={item} className="aspect-video w-full rounded-xl mb-5" priority />
      <div className="flex justify-between gap-3"><p className="text-xs text-[#6B5653]">{item.attribution || item.source} · {newsTime(item.publishedAt || item.date)} · {item.category}</p><button type="button" onClick={onClose} aria-label="Đóng tin RSS"><X className="w-5 h-5" /></button></div>
      <span className={`inline-block mt-3 rounded-full border px-2.5 py-1 text-[10px] font-semibold ${newsPalette(item.category).badge}`}>{item.category}</span>
      <h2 className="mt-3 text-lg font-bold text-slate-900">{item.title}</h2>
      <p className="mt-4 text-sm leading-relaxed">{item.summary || 'Nguồn RSS không cung cấp đoạn trích.'}</p>
      <p className="text-xs text-[#8E7773] mt-2">Đoạn trích ngắn do RSS cung cấp; không phải toàn văn bài báo.</p>
      {!!item.symbols?.length && <p className="mt-3 font-mono text-sm">Mã được nhắc rõ trong tiêu đề: {item.symbols.join(' · ')}</p>}
      {item.score != null && <details className="mt-4 text-xs bg-[#FBF8F4] p-3 rounded-xl"><summary className="cursor-pointer font-semibold">Điểm quy tắc thử nghiệm: {item.score.toFixed(2)}</summary>
        <p className="mt-2">{Object.entries(item.scoreBreakdown || {}).map(([key, value]) => `${key}: ${value.toFixed(2)}`).join(' · ')}</p>
        <p className="mt-2">Số nhà đăng có cùng tiêu đề chuẩn hóa: {item.publisherOverlapCount ?? 1}. Chưa xác minh nguồn độc lập nên thành phần corroboration bằng 0.</p>
        <p className="mt-2">Điểm không phải tác động giá, xác suất hoặc bằng chứng tin gây ra biến động thị trường.</p>
      </details>}
      <div className="mt-5 flex justify-end gap-3">{item.url && /^https:\/\//.test(item.url) && <a href={item.url} target="_blank" rel="noopener noreferrer" className="rounded-xl px-4 py-2 bg-teal-700 hover:bg-teal-800 text-white text-sm font-semibold">Đọc bài gốc ↗</a>}<button type="button" onClick={onClose} className="px-4 py-2 text-sm">Đóng</button></div>
    </section>
  </div>;
}
