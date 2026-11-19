import type {
  MarketOverviewPayload,
  MarketRegimeType,
  StockQuoteItem,
} from '../types/market';

export const REGIME_META: Record<
  MarketRegimeType,
  { label: string; color: string; bgSoft: string; textClass: string; description: string }
> = {
  'Broad Rally': {
    label: 'Broad Rally',
    color: '#15803D',
    bgSoft: '#DCFCE7',
    textClass: 'text-[#15803D]',
    description: 'Dòng tiền lan tỏa rộng khắp các nhóm ngành với độ rộng thị trường dương mạnh.',
  },
  'Narrow Rally': {
    label: 'Narrow Rally',
    color: '#65A30D',
    bgSoft: '#ECFCCB',
    textClass: 'text-[#4D7C0F]',
    description: 'Chỉ số tăng chủ yếu nhờ một số cổ phiếu trụ vốn hóa lớn dẫn dắt.',
  },
  Choppy: {
    label: 'Choppy',
    color: '#EAB308',
    bgSoft: '#FEF9C3',
    textClass: 'text-[#A16207]',
    description: 'Phân tán lợi suất cao và tín hiệu hướng phân hóa theo bộ quy tắc dự án.',
  },
  Quiet: {
    label: 'Quiet',
    color: '#F87171',
    bgSoft: '#FEE2E2',
    textClass: 'text-[#B91C1C]',
    description: 'Biến động và phân tán thấp, thanh khoản yếu theo ngưỡng lịch sử.',
  },
  'Broad Selloff': {
    label: 'Broad Selloff',
    color: '#DC2626',
    bgSoft: '#FECACA',
    textClass: 'text-[#991B1B]',
    description: 'Áp lực bán lan rộng trên toàn thị trường với độ rộng âm sâu.',
  },
  Unclassified: {
    label: 'UNCLASSIFIED',
    color: '#9CA3AF',
    bgSoft: '#F3F4F6',
    textClass: 'text-[#4B5563]',
    description: 'Trạng thái chuyển tiếp chưa đủ tín hiệu để phân loại xu hướng rõ ràng.',
  },
};

export function formatVnNumber(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  return new Intl.NumberFormat('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(value);
}

export function formatVnInteger(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  return new Intl.NumberFormat('en-US', {
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatSignedDelta(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  const sign = value > 0 ? '+' : '';
  return `${sign}${formatVnNumber(value, decimals)}`;
}

export function formatSignedPercent(value: number | null | undefined, decimals = 2): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  const sign = value > 0 ? '+' : '';
  return `${sign}${formatVnNumber(value, decimals)}%`;
}

/**
 * Missing official regime data must stay unclassified. Regimes are calculated
 * only by the existing Python pipeline, never from UI thresholds.
 */
export function classifyMarketRegime(
  indexChangePct: number,
  netBreadth: number,
): MarketRegimeType {
  return 'Unclassified';
}

/**
 * Computes simple moving average (MA20 by default) over trading value series
 * if upstream payload provides tradingValueBillion without pre-calculated ma20Billion.
 */
export function computeMovingAverage(values: number[], period = 20): Array<number | null> {
  return values.map((_, idx) => {
    if (idx < period - 1) return null;
    const start = idx - period + 1;
    const slice = values.slice(start, idx + 1);
    if (!slice.every(v => typeof v === 'number' && Number.isFinite(v))) return null;
    const sum = slice.reduce((acc, v) => acc + v, 0);
    return Number((sum / slice.length).toFixed(2));
  });
}

export function getTopMovers(
  stocks: StockQuoteItem[],
  mode: 'gainers' | 'losers',
  limit = 5,
): StockQuoteItem[] {
  const filtered = stocks.filter((s): s is StockQuoteItem & { changePercent: number } =>
    s.changePercent != null && (mode === 'gainers' ? s.changePercent > 0 : s.changePercent < 0),
  );
  return [...filtered]
    .sort((a, b) =>
      mode === 'gainers'
        ? b.changePercent - a.changePercent
        : a.changePercent - b.changePercent,
    )
    .slice(0, limit);
}

export function createEmptyOverviewPayload(): MarketOverviewPayload {
  return {
    lastUpdated: null,
    sessionStatus: null,
    indices: [
      { id: 'VNINDEX', name: 'VN-Index', value: null, change: null, changePercent: null, sparkline: [], isPrimary: true },
      { id: 'HSX', name: 'HSX', value: null, change: null, changePercent: null, sparkline: [] },
      { id: 'HNX', name: 'HNX', value: null, change: null, changePercent: null, sparkline: [] },
      { id: 'UPCOM', name: 'UPCOM', value: null, change: null, changePercent: null, sparkline: [] },
    ],
    marketStatus: null,
    liquidity: null,
    charts: {
      indexVsBreadth: [],
      equalWeightVsIndex: [],
      cumulativeAdLine: [],
      upDownTradingValue: [],
      marketTradingValue: [],
      liquidityVsBreadth: [],
      regimeHistory: [],
    },
    heatmap: [],
    stocks: [],
    sectors: [],
    news: [],
    commentary: null,
  };
}

export interface TradeSimulationResult {
  grossBuyValue: number;
  buyFee: number;
  grossSellValue: number;
  sellFee: number;
  sellTax: number;
  netProfit: number;
  netReturnPercent: number;
  breakevenSellPrice: number;
}

/**
 * Pure financial calculator for Vietnam stock transaction fees & 0.1% PIT selling tax.
 */
export function calculateVietnamStockTrade(params: {
  buyPriceVnd: number;
  sellPriceVnd: number;
  quantity: number;
  brokerFeeRatePct: number;
  sellTaxRatePct?: number;
}): TradeSimulationResult {
  const {
    buyPriceVnd,
    sellPriceVnd,
    quantity,
    brokerFeeRatePct,
    sellTaxRatePct = 0.1,
  } = params;

  const grossBuyValue = Math.max(0, buyPriceVnd * quantity);
  const grossSellValue = Math.max(0, sellPriceVnd * quantity);
  const feeRate = Math.max(0, brokerFeeRatePct) / 100;
  const taxRate = Math.max(0, sellTaxRatePct) / 100;

  const buyFee = grossBuyValue * feeRate;
  const sellFee = grossSellValue * feeRate;
  const sellTax = grossSellValue * taxRate;

  const totalCost = grossBuyValue + buyFee;
  const netProceeds = grossSellValue - sellFee - sellTax;
  const netProfit = netProceeds - totalCost;
  const netReturnPercent = totalCost > 0 ? (netProfit / totalCost) * 100 : 0;

  const netSellFactor = 1 - feeRate - taxRate;
  const breakevenSellPrice =
    quantity > 0 && netSellFactor > 0 ? totalCost / (quantity * netSellFactor) : 0;

  return {
    grossBuyValue,
    buyFee,
    grossSellValue,
    sellFee,
    sellTax,
    netProfit,
    netReturnPercent,
    breakevenSellPrice,
  };
}
