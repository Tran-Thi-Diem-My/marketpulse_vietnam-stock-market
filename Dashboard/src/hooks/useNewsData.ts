import { useCallback, useEffect, useRef, useState } from 'react';
import type { MarketNewsItem, NewsMetadata } from '../types/market';

export function useNewsData(enabled = true) {
  const [items, setItems] = useState<MarketNewsItem[]>([]);
  const [metadata, setMetadata] = useState<NewsMetadata | null>(null);
  const [date, setDate] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const generation = useRef(0);
  const refresh = useCallback(async () => {
    if (!enabled) return;
    const id = ++generation.current;
    setLoading(true);
    try {
      const response = await fetch(`/api/market/news${date ? `?date=${date}` : ''}`);
      const result = await response.json();
      if (!response.ok || result.status === 'error') throw new Error(result.message || 'Không đọc được kho tin RSS.');
      if (id !== generation.current) return;
      setItems(result.data || []); setMetadata(result.metadata); setError(null);
    } catch (e) {
      if (id === generation.current) setError(e instanceof Error ? e.message : 'Không đọc được kho tin RSS.');
    } finally { if (id === generation.current) setLoading(false); }
  }, [date, enabled]);
  useEffect(() => {
    if (!enabled) return;
    setItems([]);
    void refresh();
    const timer = setInterval(refresh, 60000);
    return () => { generation.current++; clearInterval(timer); };
  }, [refresh, enabled]);
  return { items, metadata, date, setDate, loading, error, refresh };
}
