import { useCallback, useEffect, useRef, useState } from 'react';
import { createEmptyOverviewPayload } from '../lib/financialLogic';
import type {
  DataSourceStatus,
  MarketApiResponse,
  MarketOverviewPayload,
} from '../types/market';

interface UseMarketDataResult {
  overview: MarketOverviewPayload;
  hasData: boolean;
  isLoading: boolean;
  isRefreshing: boolean;
  error: string | null;
  source: DataSourceStatus;
  refresh: (force?: boolean) => Promise<void>;
  submitSnapshot: (payload: Partial<MarketOverviewPayload>) => Promise<{ ok: boolean; message: string }>;
  clearSnapshot: () => Promise<void>;
}

const DEFAULT_SOURCE: DataSourceStatus = {
  connected: false,
  mode: 'unconfigured',
  sourceLabel: 'Đang kiểm tra kết nối nguồn dữ liệu...',
  lastFetchedAt: null,
  errorMessage: null,
};

export function useMarketData(enabled = true, board = 'HOSE', date = '', preview = false): UseMarketDataResult {
  const requestSequence = useRef(0);
  const [overview, setOverview] = useState<MarketOverviewPayload>(createEmptyOverviewPayload);
  const [hasData, setHasData] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<DataSourceStatus>(DEFAULT_SOURCE);

  const fetchOverview = useCallback(async (force = false) => {
    if (!enabled) return;
    const requestId = ++requestSequence.current;
    try {
      if (force) {
        setIsRefreshing(true);
      } else {
        setIsLoading(true);
      }
      setError(null);

      const params = new URLSearchParams({ board, ...(date ? { date } : {}), ...(force ? { refresh: 'true' } : {}) });
      const url = `/api/market/${preview ? 'preview' : 'overview'}?${params}`;
      const response = await fetch(url);
      if (!response.ok) {
        throw new Error(`Lỗi máy chủ (${response.status})`);
      }

      const json = (await response.json()) as MarketApiResponse<MarketOverviewPayload>;
      if (requestId !== requestSequence.current) return;
      setSource(json.source);

      if (json.status === 'available' && json.data) {
        setOverview(json.data);
        setHasData(true);
      } else {
        setOverview(createEmptyOverviewPayload());
        setHasData(false);
        if (json.status === 'error' && json.message) {
          setError(json.message);
        }
      }
    } catch (err) {
      if (requestId !== requestSequence.current) return;
      setOverview(createEmptyOverviewPayload());
      setHasData(false);
      setError(err instanceof Error ? err.message : 'Không thể tải dữ liệu thị trường.');
    } finally {
      if (requestId !== requestSequence.current) return;
      setIsLoading(false);
      setIsRefreshing(false);
    }
  }, [enabled, board, date, preview]);

  useEffect(() => {
    if (!enabled) return;
    void fetchOverview(false);
    return () => { requestSequence.current++; };
  }, [fetchOverview, enabled]);

  const submitSnapshot = useCallback(
    async (payload: Partial<MarketOverviewPayload>) => {
      const response = await fetch('/api/market/snapshot', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const result = (await response.json()) as { status?: string; message?: string };
      if (!response.ok) {
        return {
          ok: false,
          message: result.message || 'Không thể nạp dữ liệu.',
        };
      }
      await fetchOverview(false);
      return {
        ok: true,
        message: result.message || 'Đã nạp dữ liệu thành công.',
      };
    },
    [fetchOverview],
  );

  const clearSnapshot = useCallback(async () => {
    await fetch('/api/market/snapshot', { method: 'DELETE' });
    await fetchOverview(false);
  }, [fetchOverview]);

  const matchesDataset = Boolean(overview.metadata?.isPreview) === preview;
  return {
    overview: matchesDataset ? overview : createEmptyOverviewPayload(),
    hasData: hasData && matchesDataset,
    isLoading: isLoading || (enabled && !matchesDataset),
    isRefreshing,
    error,
    source,
    refresh: fetchOverview,
    submitSnapshot,
    clearSnapshot,
  };
}
