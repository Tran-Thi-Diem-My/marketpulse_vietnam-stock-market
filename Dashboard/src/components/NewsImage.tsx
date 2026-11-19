import { useState } from 'react';
import type { MarketNewsItem } from '../types/market';
import { NewsArtwork } from './NewsArtwork';

function allowedImage(item: MarketNewsItem) {
  if (item.imageStatus !== 'VALID' || !item.imageUrl) return null;
  try {
    const url = new URL(item.imageUrl);
    return ['http:', 'https:'].includes(url.protocol) && ['cafefcdn.com', 'image.vietstock.vn'].includes(url.hostname)
      && !url.username && !url.password && !url.port ? url.href : null;
  } catch { return null; }
}

function ArticleImage({ item, url, className, priority, compact }: { item: MarketNewsItem; url: string | null; className: string; priority: boolean; compact: boolean }) {
  const [state, setState] = useState<'loading' | 'loaded' | 'failed'>(url ? 'loading' : 'failed');
  return <div className={`relative overflow-hidden bg-[#F6EFE7] ${className}`} data-testid="news-media">
    {state === 'failed' ? <div className="absolute inset-0"><NewsArtwork category={item.category} className="h-full w-full" /></div> : <>
      {state === 'loading' && <div data-testid="news-image-skeleton" aria-hidden="true" className="absolute inset-0 animate-pulse bg-gradient-to-br from-[#F6EFE7] via-[#FCE4DF] to-[#FFF3CE] motion-reduce:animate-none" />}
      <img src={url!} alt={`Ảnh đại diện bài: ${item.title} · ${item.source || 'Nguồn bài viết'}`} loading={priority ? 'eager' : 'lazy'} fetchPriority={priority ? 'high' : 'auto'} decoding="async" width={item.imageWidth || 800} height={item.imageHeight || 450}
        className={`absolute inset-0 h-full w-full object-cover transition-opacity duration-200 ${state === 'loaded' ? 'opacity-100' : 'opacity-0'}`}
        onLoad={event => setState(event.currentTarget.naturalWidth >= 320 && event.currentTarget.naturalHeight >= 180 ? 'loaded' : 'failed')}
        onError={() => setState('failed')} />
      {!compact && state === 'loaded' && <span className="absolute bottom-0 left-0 right-0 bg-gradient-to-t from-black/65 to-transparent px-3 pb-2 pt-7 text-right text-[9px] text-white">Ảnh: {item.source} · {item.imageSource === 'RSS' ? 'RSS' : 'Bài gốc'}</span>}
    </>}
  </div>;
}

/** Reset image state immediately when an article/URL changes; never retain the previous article's image. */
export function NewsImage({ item, className = 'aspect-video w-full', priority = false, compact = false }: { item: MarketNewsItem; className?: string; priority?: boolean; compact?: boolean }) {
  const url = allowedImage(item);
  return <ArticleImage key={`${item.id}:${url || 'placeholder'}`} item={item} url={url} className={className} priority={priority} compact={compact} />;
}
