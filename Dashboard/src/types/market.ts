export type NavSectionId =
  | 'overview'
  | 'analysis'
  | 'stocks'
  | 'technical'
  | 'sectors'
  | 'news'
  | 'methodology'
  | 'tools';

export type ExchangeCode = 'HSX' | 'HNX' | 'UPCOM';

export type MarketRegimeType =
  | 'Broad Rally'
  | 'Narrow Rally'
  | 'Choppy'
  | 'Quiet'
  | 'Broad Selloff'
  | 'Unclassified';

export type MarketSentimentTone = 'positive' | 'neutral' | 'negative' | 'unknown';

export interface IndexMetric {
  id: 'VNINDEX' | 'HSX' | 'HNX' | 'UPCOM';
  name: string;
  value: number | null;
  change: number | null;
  changePercent: number | null;
  sparkline: number[];
  isPrimary?: boolean;
}

export interface MarketStatusSummary {
  sentimentLabel: string | null;
  tone: MarketSentimentTone;
  regime: MarketRegimeType | null;
  summaryText: string | null;
}

export interface ExchangeLiquidityItem {
  exchange: ExchangeCode;
  tradingValueBillionVnd: number | null;
  tradingVolumeMillionShares: number | null;
}

export interface LiquiditySummary {
  totalValueBillionVnd: number | null;
  totalValueChangePercent: number | null;
  totalVolumeMillionShares: number | null;
  totalVolumeChangePercent: number | null;
  byExchange: ExchangeLiquidityItem[];
}

export interface IndexBreadthPoint {
  date: string;
  vnIndex: number;
  netBreadth: number;
}

export interface EqualWeightPoint {
  date: string;
  vnIndexReturnPct: number;
  equalWeightReturnPct: number;
}

export interface AdLinePoint {
  date: string;
  cumulativeAd: number;
}

export interface UpDownValuePoint {
  date: string;
  upValueBillion: number;
  downValueBillion: number;
}

export interface TradingValueMaPoint {
  date: string;
  tradingValueBillion: number;
  ma20Billion: number | null;
}

export interface LiquidityBreadthPoint {
  date: string;
  tradingValueBillion: number;
  netBreadth: number;
}

export interface RegimeDayPoint {
  date: string;
  regime: MarketRegimeType;
  reason?: string;
  reasonCodes?: string;
}

export interface HeatmapStockItem {
  symbol: string;
  name?: string;
  exchange: ExchangeCode;
  sector: string;
  price: number | null;
  change: number | null;
  changePercent: number | null;
  marketCapBillion: number | null;
  tradingValueBillion: number;
  isVn30?: boolean;
  vn30SnapshotDate?: string;
  vn30SourceUrl?: string;
}

export interface StockQuoteItem {
  symbol: string;
  companyName: string;
  exchange: ExchangeCode;
  sector: string;
  price: number | null;
  change: number | null;
  changePercent: number | null;
  volumeShares: number;
  tradingValueBillion: number;
  high?: number;
  low?: number;
  referencePrice?: number;
  foreignNetBillion?: number;
}

export interface SectorFlowItem {
  sector: string;
  changePercent: number;
  tradingValueBillion: number;
  advancers: number;
  decliners: number;
  unchanged: number;
  leadingSymbol?: string;
  unknownReturns?: number;
  stockCount?: number;
  foreignNetBillion?: number | null;
  observedForeignNetBillion?: number | null;
  foreignCoveragePct?: number | null;
}

/** One legacy-ICB sector in one EOD session. Matched turnover only; not net money flow. */
export interface SectorHistoryPoint {
  date: string;
  sector: string;
  ewReturnPct: number | null;
  medianReturnPct: number | null;
  stockCount: number;
  advancers: number;
  decliners: number;
  unchanged: number;
  unknownReturns: number;
  /** Complete sector matched value; null when any stock value is missing. */
  tradingValueBillion: number | null;
  observedTradingValueBillion: number | null;
  turnoverSharePct: number | null;
  /** Matched value of stocks with return > 0 / < 0 in the session. */
  upValueBillion: number | null;
  downValueBillion: number | null;
  foreignNetBillion: number | null;
  observedForeignNetBillion: number | null;
  foreignCoveragePct: number | null;
}

export interface MarketNewsItem {
  id: string;
  title: string;
  summary: string;
  date: string;
  category: string;
  source?: string;
  imageUrl?: string | null;
  imageStatus?: 'NOT_CHECKED' | 'VALID' | 'UNAVAILABLE';
  imageSource?: 'RSS' | 'OPEN_GRAPH' | null;
  imageCheckedAt?: string | null;
  imageWidth?: number | null;
  imageHeight?: number | null;
  url?: string;
  publishedAt?: string;
  attribution?: string;
  symbols?: string[];
  tags?: string[];
  score?: number;
  scoreBreakdown?: Record<string, number>;
  publisherOverlapCount?: number;
  independenceVerified?: boolean;
  rankingVersion?: string;
}

export interface NewsMetadata {
  newsDate: string; availableDates: string[]; lastCollectedAt: string | null;
  collectionStatus: string; intervalSeconds: number; autoCollectEnabled: boolean;
  sources: Array<{ id: string; publisher: string; status: string; error?: string }>;
  weights: Record<string, number>; rankingNote: string; timeNote: string; scoreAsOf: string; articleCount: number;
}

export interface MarketChartsCollection {
  indexVsBreadth: IndexBreadthPoint[];
  equalWeightVsIndex: EqualWeightPoint[];
  cumulativeAdLine: AdLinePoint[];
  upDownTradingValue: UpDownValuePoint[];
  marketTradingValue: TradingValueMaPoint[];
  liquidityVsBreadth: LiquidityBreadthPoint[];
  regimeHistory: RegimeDayPoint[];
}

export interface MarketOverviewPayload {
  lastUpdated: string | null;
  sessionStatus: string | null;
  indices: IndexMetric[];
  marketStatus: MarketStatusSummary | null;
  liquidity: LiquiditySummary | null;
  charts: MarketChartsCollection;
  heatmap: HeatmapStockItem[];
  stocks: StockQuoteItem[];
  sectors: SectorFlowItem[];
  sectorHistory?: SectorHistoryPoint[];
  news: MarketNewsItem[];
  commentary: string | null;
  methodology?: {
    returnMethod: string; regimeConfig: Record<string, number>; priority: string[];
    history: Array<RegimeDayPoint & { coveragePct: number | null; nTotal: number; nValid: number;
      indicators: Record<string, number | null>; thresholds: Record<string, number | null> }>;
  };
  metadata?: {
    isPreview?: boolean; confirmationStatus?: string; confirmedThrough?: string;
    eligibleStocks?: number; validPriceStocks?: number; unknownStockCount?: number;
    unknownStocks?: Array<{ symbol: string; board: string; date: string; state: 'UNKNOWN'; price: null; reason: string }>;
    mode: 'EOD'; board: string; tradingDate: string; availableDates: string[];
    benchmarkLabel: string | null; industrySchema: string; returnCoveragePct: number | null;
    nUnknownReturns: number; nStocks: number; foreignCoveragePct: number;
    observedForeignNetBillion: number | null; foreignNetBillion: number | null;
    warnings: string[]; indicators: Record<string, number | null>;
    indicatorSpecialValues?: Record<string, string>;
  };
}

export interface DataSourceStatus {
  connected: boolean;
  mode: 'upstream_api' | 'manual_snapshot' | 'unconfigured' | 'local_repository' | 'rss_cache';
  sourceLabel: string;
  lastFetchedAt: string | null;
  errorMessage: string | null;
}

export interface MarketApiResponse<T> {
  status: 'available' | 'unavailable' | 'error';
  source: DataSourceStatus;
  data: T | null;
  message?: string;
}
