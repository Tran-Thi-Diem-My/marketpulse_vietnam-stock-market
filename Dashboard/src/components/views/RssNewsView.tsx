import { useMemo, useState } from 'react';
import { ArrowUpRight, ArrowRight, Newspaper, Radio, Search, SlidersHorizontal, Sparkles, Clock3, Globe2, Building2, Layers3 } from 'lucide-react';
import type { MarketNewsItem, NewsMetadata } from '../../types/market';
import { newsSearch, newsTime } from '../../lib/newsFormatting';
import { NewsArticleModal } from '../NewsArticleModal';
import { newsPalette } from '../NewsArtwork';
import { NewsImage } from '../NewsImage';
import { ChartSkeleton, EmptyDataState } from '../ui/CardShell';

interface Props {
  news: MarketNewsItem[]; isLoading: boolean; metadata?: NewsMetadata | null;
  selectedDate?: string; onDateChange?: (date: string) => void; error?: string | null;
}
const categories = [
  { name: 'Tất cả', icon: Layers3, selected: 'bg-slate-900 text-white shadow-slate-900/15' },
  { name: 'Thị trường', icon: Radio, selected: 'bg-[#9E1A1E] text-white shadow-rose-600/15' },
  { name: 'Cổ phiếu', icon: Building2, selected: 'bg-amber-600 text-white shadow-amber-600/15' },
  { name: 'Vĩ mô', icon: Globe2, selected: 'bg-orange-600 text-white shadow-orange-600/15' },
];

function NewsCard({ item, featured = false, onSelect }: { item: MarketNewsItem; featured?: boolean; onSelect: (item: MarketNewsItem) => void }) {
  const palette = newsPalette(item.category);
  return <article data-testid="rss-news-card" className={`group flex min-w-0 flex-col overflow-hidden rounded-2xl border border-[#EAE0D5] bg-white text-left shadow-sm transition duration-200 hover:-translate-y-1 hover:border-[#D6B7AA] hover:shadow-lg ${featured ? 'h-full' : ''}`}>
      <a href={item.url} target="_blank" rel="noopener noreferrer" aria-label={`Đọc bài gốc: ${item.title}`} className="block focus-visible:outline-2 focus-visible:outline-[#9E1A1E]"><div className="relative"><NewsImage item={item} priority={featured} />{featured && <span className="absolute bottom-4 left-4 flex items-center gap-1.5 rounded-full bg-amber-200 px-3 py-1.5 text-[10px] font-bold text-amber-950"><Sparkles className="h-3 w-3" />TIN NỔI BẬT</span>}</div></a>
    <div className={`flex flex-1 flex-col ${featured ? 'p-5 sm:p-6' : 'p-5'}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <span className={`rounded-full border px-2.5 py-1 font-semibold ${palette.badge}`}>{item.category}</span>
        <span className="flex items-center gap-1.5 text-slate-500"><span className={`h-1.5 w-1.5 rounded-full ${item.source === 'CafeF' ? 'bg-amber-500' : 'bg-amber-500'}`} />{item.attribution || item.source}</span>
      </div>
      <h3 className={`mt-3 font-bold leading-snug text-[#2A1817] transition-colors group-hover:text-[#9E1A1E] ${featured ? 'text-xl sm:text-2xl' : 'text-base'}`}><a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a></h3>
      <p className={`mt-3 line-clamp-3 leading-relaxed text-slate-500 ${featured ? 'text-sm' : 'text-xs'}`}>{item.summary}</p>
      <div className="mt-4 flex flex-wrap gap-1.5">{item.symbols?.slice(0, 4).map(symbol => <span key={symbol} className="rounded-md bg-slate-100 px-2 py-1 font-mono text-[10px] font-semibold text-slate-600">{symbol}</span>)}{!item.symbols?.length && item.tags?.slice(0, 1).map(tag => <span key={tag} className="rounded-md bg-slate-50 px-2 py-1 text-[10px] text-slate-500">{tag}</span>)}</div>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-4 text-[10px] text-slate-400" style={{ marginTop: 18 }}><span className="flex items-center gap-1.5"><Clock3 className="h-3 w-3 shrink-0" />{newsTime(item.publishedAt || item.date)}</span><button type="button" onClick={() => onSelect(item)} className="flex items-center gap-1 font-semibold text-[#9E1A1E]">Xem trích đoạn<ArrowUpRight className="h-3 w-3" /></button></div>
    </div>
  </article>;
}

export function RssNewsView({ news, isLoading, metadata, selectedDate = '', onDateChange, error }: Props) {
  const [category, setCategory] = useState('Tất cả');
  const [source, setSource] = useState('Tất cả');
  const [search, setSearch] = useState('');
  const [symbol, setSymbol] = useState('');
  const [selected, setSelected] = useState<MarketNewsItem | null>(null);
  const sources = useMemo(() => ['Tất cả', ...new Set(news.map(row => row.source).filter(Boolean))], [news]);
  const filtered = useMemo(() => news.filter(item => {
    const tickers = symbol.toUpperCase().split(/[,;\s]+/).filter(Boolean);
    return (category === 'Tất cả' || item.category === category) && (source === 'Tất cả' || item.source === source)
      && (!tickers.length || tickers.some(t => item.symbols?.includes(t)))
      && newsSearch(`${item.title} ${item.summary}`).includes(newsSearch(search));
  }), [news, category, source, symbol, search]);
  const featured = filtered[0];
  const other = filtered.slice(1);
  const hasFilters = category !== 'Tất cả' || source !== 'Tất cả' || search || symbol;
  return <div className="space-y-6 text-slate-800">
    <section className="relative overflow-hidden rounded-3xl border border-[#EAD2C7] bg-gradient-to-br from-[#FFF8EB] via-[#FDF0ED] to-[#FFF5DA] p-5 sm:p-7" data-testid="rss-status">
      <div className="pointer-events-none absolute -right-16 -top-24 h-72 w-72 rounded-full border-[40px] border-rose-200/20" />
      <div className="relative flex flex-col justify-between gap-5 xl:flex-row xl:items-center">
        <div className="max-w-xl">
          <p className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[.2em] text-[#9E1A1E]"><Radio className="h-3.5 w-3.5" /> Market News · RSS</p>
          <h2 className="mt-3 text-2xl font-bold tracking-tight text-slate-900 sm:text-3xl">Góc nhìn mới, mỗi ngày<span className="text-rose-500">.</span></h2>
          <p className="mt-2 text-sm leading-relaxed text-slate-500">Kết nối những câu chuyện thị trường, doanh nghiệp và kinh tế.</p>
          <p className="mt-3 flex flex-wrap items-center gap-2 text-[11px] text-slate-500"><span className="rounded-full border border-white bg-white/80 px-2.5 py-1 font-semibold text-slate-700">Ngày {metadata?.newsDate || '—'} · UTC+7</span><span>Kiểm tra nguồn: {newsTime(metadata?.lastCollectedAt)}</span></p>
        </div>
        <div className="grid grid-cols-3 gap-2 sm:gap-3 xl:min-w-80">
          {[
            { label: 'Tin trong ngày', value: metadata?.articleCount ?? news.length, icon: Newspaper, color: 'text-[#9E1A1E] bg-rose-100/80' },
            { label: 'Nhà xuất bản', value: new Set(news.map(row => row.source).filter(Boolean)).size, icon: Globe2, color: 'text-amber-600 bg-amber-100/80' },
            { label: 'Mã được nhắc', value: new Set(news.flatMap(row => row.symbols || [])).size, icon: Building2, color: 'text-orange-600 bg-orange-100/80' },
          ].map(stat => <div key={stat.label} className="rounded-2xl border border-white/90 bg-white/70 p-3 sm:p-4"><stat.icon className={`mb-3 h-8 w-8 rounded-lg p-1.5 ${stat.color}`} /><p className="text-2xl font-bold text-slate-800">{stat.value}</p><p className="mt-1 text-[10px] text-slate-500">{stat.label}</p></div>)}
        </div>
      </div>
      <details className="relative mt-5 border-t border-slate-200/60 pt-3 text-[11px] leading-relaxed text-slate-500"><summary className="w-fit cursor-pointer font-medium text-slate-600">Nguồn và cách xếp hạng</summary>
        <div className="mt-3 space-y-1.5">
          <p>{metadata?.autoCollectEnabled ? `Collector kiểm tra nguồn mỗi ${(metadata.intervalSeconds || 900) / 60} phút khi server chạy.` : 'Đang đọc kho tin đã lưu.'} Giao diện kiểm tra kho mỗi 60 giây; đây không phải cam kết độ trễ xuất bản.</p>
          <p>{metadata?.timeNote || 'Tin RSS có ngày riêng, không phải dữ liệu giá SSI.'}</p><p>{metadata?.rankingNote}</p>
          <p>{Object.entries(metadata?.weights || {}).map(([k, v]) => `${k}: ${Math.round(v * 100)}%`).join(' · ')}</p>
          <p>Chỉ gắn mã có trong danh mục SSI khi mã xuất hiện rõ ở tiêu đề; có thể bỏ sót cách gọi tên doanh nghiệp. Ảnh lấy từ RSS hoặc metadata của đúng bài gốc, có ghi nguồn; thiếu ảnh sẽ dùng SVG mặc định VietPulse.</p>
          {metadata?.sources.map(row => <p key={row.id}>{row.publisher} · {row.id}: {row.status}{row.error ? ` · ${row.error}` : ''}</p>)}
        </div>
      </details>
      {(error || metadata?.collectionStatus === 'ERROR' || metadata?.collectionStatus === 'PARTIAL') && <p role="alert" className="relative mt-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">{error || 'Một hoặc nhiều feed lỗi; tin đã lưu được giữ lại. Xem tình trạng từng nguồn.'}</p>}
    </section>

    <section className="space-y-3" aria-label="Bộ lọc tin tức">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5 rounded-xl border border-slate-200 bg-white p-1.5">{categories.map(cat => <button key={cat.name} type="button" aria-pressed={category === cat.name} onClick={() => setCategory(cat.name)} className={`flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-semibold transition-colors ${category === cat.name ? `${cat.selected} shadow-sm` : 'text-slate-500 hover:bg-slate-50 hover:text-slate-900'}`}><cat.icon className="h-3.5 w-3.5" />{cat.name}</button>)}</div>
        <span className="text-xs text-slate-400">{filtered.length} tin phù hợp</span>
      </div>
      <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200 bg-white p-3">
        <SlidersHorizontal className="mx-1 hidden h-4 w-4 text-slate-400 sm:block" />
        <select aria-label="Ngày tin RSS" value={selectedDate} onChange={e => { onDateChange?.(e.target.value); setSelected(null); }} className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs text-slate-600 sm:flex-none"><option value="">Hôm nay</option>{metadata?.availableDates.map(day => <option key={day}>{day}</option>)}</select>
        <select aria-label="Nguồn tin RSS" value={source} onChange={e => setSource(e.target.value)} className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs text-slate-600 sm:flex-none">{sources.map(s => <option key={s}>{s}</option>)}</select>
        <input aria-label="Lọc tin theo mã" placeholder="Mã: FPT, HPG…" value={symbol} onChange={e => setSymbol(e.target.value)} className="w-32 min-w-0 flex-1 rounded-lg border border-slate-200 bg-slate-50/70 p-2.5 text-xs sm:flex-none" />
        <label className="flex min-w-0 basis-full items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3 sm:basis-auto sm:flex-1"><Search className="h-4 w-4 shrink-0 text-slate-400" /><input aria-label="Tìm tin RSS" placeholder="Tìm câu chuyện bạn quan tâm…" value={search} onChange={e => setSearch(e.target.value)} className="min-w-0 flex-1 bg-transparent py-2.5 text-xs outline-none" /></label>
        {hasFilters && <button type="button" onClick={() => { setCategory('Tất cả'); setSource('Tất cả'); setSearch(''); setSymbol(''); }} className="px-2 py-1 text-xs font-semibold text-[#9E1A1E]">Xóa bộ lọc</button>}
      </div>
    </section>

    {isLoading && !news.length ? <ChartSkeleton heightClass="h-[320px]" /> : !featured ? <EmptyDataState label={news.length ? 'Không tìm thấy tin tức phù hợp' : 'Chưa có dữ liệu tin tức cho ngày đã chọn'} hint="Không tự lấy tin ngày khác để lấp khoảng trống. Collector RSS và dữ liệu SSI hoạt động độc lập." /> : <>
      <section aria-label="Tin nổi bật" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="flex items-center gap-2 text-lg font-bold text-slate-900"><Sparkles className="h-5 w-5 text-amber-500" />Tâm điểm trong ngày</h2><span className="text-[10px] text-slate-400">Theo điểm quy tắc thử nghiệm · Không phải tác động giá</span></div>
        <div className="grid items-stretch gap-5 lg:grid-cols-5">
          <div className="min-w-0 lg:col-span-3"><NewsCard item={featured} featured onSelect={setSelected} /></div>
          <aside className="flex min-w-0 flex-col rounded-2xl border border-slate-200 bg-white p-5 lg:col-span-2">
            <div className="flex items-center justify-between border-b border-slate-100 pb-4"><h3 className="flex items-center gap-2 text-sm font-bold text-slate-800"><span className="h-2 w-2 rounded-full bg-rose-500" />Điểm tin đáng chú ý</h3><Newspaper className="h-4 w-4 text-slate-400" /></div>
            {other.length ? other.slice(0, 3).map((item, i) => <button key={item.id} type="button" onClick={() => setSelected(item)} className="group flex gap-3 border-b border-slate-100 py-4 text-left last:border-0"><span className="pt-0.5 text-xl font-light text-slate-300">{String(i + 2).padStart(2, '0')}</span><NewsImage item={item} compact className="hidden sm:block w-16 h-14 shrink-0 rounded-lg mt-1" /><span className="min-w-0 flex-1"><span className={`text-[10px] font-semibold ${item.category === 'Cổ phiếu' ? 'text-amber-600' : item.category === 'Vĩ mô' ? 'text-orange-600' : 'text-[#9E1A1E]'}`}>{item.category} · {item.attribution || item.source}</span><span className="mt-1.5 block text-sm font-semibold leading-relaxed text-slate-800 group-hover:text-[#9E1A1E]">{item.title}</span><span className="mt-2 block text-[10px] text-slate-400">{newsTime(item.publishedAt || item.date)}</span></span></button>) : <p className="py-8 text-xs text-slate-400">Đang hiển thị tin duy nhất phù hợp bộ lọc.</p>}
            <p className="mt-auto pt-4 text-[10px] leading-relaxed text-slate-400">CafeF & Vietstock RSS. Mở từng tin để xem đoạn trích và liên kết bài gốc.</p>
          </aside>
        </div>
      </section>
      {!!other.length && <section className="space-y-4" aria-label="Dòng tin trong ngày"><div className="flex items-center gap-2"><h2 className="text-lg font-bold text-slate-900">Dòng tin trong ngày</h2><ArrowRight className="h-4 w-4 text-[#9E1A1E]" /><span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] text-slate-500">{other.length}</span></div><div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">{other.map(item => <NewsCard key={item.id} item={item} onSelect={setSelected} />)}</div></section>}
    </>}
    <NewsArticleModal item={selected} onClose={() => setSelected(null)} />
  </div>;
}
