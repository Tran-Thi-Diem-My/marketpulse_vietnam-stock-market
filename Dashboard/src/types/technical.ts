export interface TechnicalBar {
  date: string;
  weekStart?: string;
  partial?: boolean;
  valid: boolean;
  reason: string | null;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  ma20: number | null;
  ma50: number | null;
  ma200: number | null;
  bbUpper: number | null;
  bbMiddle: number | null;
  bbLower: number | null;
  volumeMa20: number | null;
  rsi14: number | null;
  macd: number | null;
  macdSignal: number | null;
  macdHistogram: number | null;
  atr14: number | null;
}

export interface TechnicalStock {
  symbol: string; board: string; name: string; firstDate: string; lastDate: string; sessions: number;
}

export interface TechnicalHistory {
  metadata: {
    symbol: string; board: string; timeframe: '1d' | '1w'; source: string; priceUnit: string;
    priceBasisLabel: string; requestedAsOf: string | null; invalidCandles: number;
    missingSessions: number; duplicateCopies: number; indicatorConvention: string;
    isPreview?: boolean; unknownDates?: string[];
    firstDate: string | null; lastDate: string | null; sessions: number; bars: number; partialWeeks?: number;
  };
  bars: TechnicalBar[];
}
