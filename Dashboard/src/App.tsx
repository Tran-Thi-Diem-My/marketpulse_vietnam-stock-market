import { lazy,Suspense,useEffect, useState } from 'react';
import { HeaderBar } from './components/HeaderBar';
import { Sidebar } from './components/Sidebar';
import { StockDetailDrawer } from './components/StockDetailDrawer';
import { MarketAnalysisView } from './components/views/MarketAnalysisView';
import { MarketOverviewView } from './components/views/MarketOverviewView';
import { NewsView } from './components/views/NewsView';
import { SectorsFlowView } from './components/views/SectorsFlowView';
import { StocksView } from './components/views/StocksView';
import { ToolsView } from './components/views/ToolsView';
import { useMarketData } from './hooks/useMarketData';
import { useNewsData } from './hooks/useNewsData';
import { newsTime } from './lib/newsFormatting';
import { IntradayView } from './components/views/IntradayView';
import { DataContext } from './components/DataContext';
import { MethodologyView } from './components/views/MethodologyView';
import { StockTechnicalView } from './components/views/StockTechnicalView';
import { EodSyncStatus } from './components/EodSyncStatus';
import { EodPreviewNotice } from './components/EodPreviewNotice';
import { ProvisionalAnalyticsPanel } from './components/ProvisionalAnalyticsPanel';
const RegimeExplainabilityView=lazy(()=>import('./components/views/RegimeExplainabilityView').then(module=>({default:module.RegimeExplainabilityView})));
import type { NavSectionId, StockQuoteItem } from './types/market';

const WATCHLIST_STORAGE_KEY = 'vietpulse_watchlist_v1';

export default function App() {
  const [activeSection, setActiveSection] = useState<NavSectionId>('overview');
  const [mode, setMode] = useState<'eod' | 'intraday'>('eod');
  const [board, setBoard] = useState('HOSE');
  const [date, setDate] = useState('');
  const [preview, setPreview] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [selectedStock, setSelectedStock] = useState<StockQuoteItem | null>(null);
  const [technicalSelection, setTechnicalSelection] = useState({ board: 'HOSE', symbol: 'FPT' });
  const [technicalRefresh, setTechnicalRefresh] = useState(0);
  const [explanationRefresh,setExplanationRefresh]=useState(0);
  const [watchlist, setWatchlist] = useState<string[]>(() => {
    try {
      const saved = localStorage.getItem(WATCHLIST_STORAGE_KEY);
      return saved ? (JSON.parse(saved) as string[]) : [];
    } catch {
      return [];
    }
  });

  const {
    overview,
    hasData,
    isLoading,
    isRefreshing,
    source,
    refresh,
    submitSnapshot,
    clearSnapshot,
    error,
  } = useMarketData(mode === 'eod' && activeSection !== 'news' && activeSection !== 'technical', board, date, preview);
  const news = useNewsData(mode === 'eod' && activeSection !== 'technical');
  const overviewWithNews = { ...overview, news: news.items };
  const navigate = (section: NavSectionId) => { setMode('eod'); setActiveSection(section); setSelectedStock(null); if(section==='explainability'){setPreview(false);setDate('');} };

  useEffect(() => {
    try {
      localStorage.setItem(WATCHLIST_STORAGE_KEY, JSON.stringify(watchlist));
    } catch {
      // Ignore storage quota issues
    }
  }, [watchlist]);

  const handleToggleWatch = (symbol: string) => {
    setWatchlist((prev) =>
      prev.includes(symbol) ? prev.filter((s) => s !== symbol) : [...prev, symbol],
    );
  };

  const handleSelectSymbol = (symbol: string) => {
    const matchedStock = overview.stocks.find((s) => s.symbol === symbol);
    if (matchedStock) {
      setSelectedStock(matchedStock);
      return;
    }
    const matchedTile = overview.heatmap.find((h) => h.symbol === symbol);
    if (matchedTile) {
      setSelectedStock({
        symbol: matchedTile.symbol,
        companyName: matchedTile.name || matchedTile.symbol,
        exchange: matchedTile.exchange,
        sector: matchedTile.sector,
        price: matchedTile.price,
        change: matchedTile.change,
        changePercent: matchedTile.changePercent,
        volumeShares: 0,
        tradingValueBillion: matchedTile.tradingValueBillion,
      });
    }
  };

  return (
    <div className="min-h-screen bg-[#FBF8F4] text-[#2A1817] flex">
      <Sidebar
        activeSection={activeSection}
        onSelectSection={navigate}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />

      <main className="flex-1 min-w-0 px-4 py-4 sm:px-6 sm:py-5 lg:px-7 lg:py-6 max-w-[1600px] mx-auto">
        <div className="flex flex-wrap items-center gap-3 mb-4">
          <div className="flex rounded-xl border border-[#EAE0D5] bg-white p-1">{(['eod', 'intraday'] as const).map(value => <button key={value} type="button" onClick={() => { setMode(value); setSelectedStock(null); }} className={`rounded-lg px-4 py-2 text-sm font-bold ${mode === value ? 'bg-[#9E1A1E] text-white' : 'text-[#6B5653]'}`}>{value === 'eod' ? 'EOD — Lịch sử theo phiên' : 'Intraday — SSI WebSocket'}</button>)}</div>
          {mode === 'eod' && activeSection !== 'news' && activeSection !== 'explainability' && <label className="text-sm">Dữ liệu <select aria-label="Nguồn dữ liệu EOD" value={preview ? 'preview' : 'confirmed'} onChange={event => { setPreview(event.target.value === 'preview'); setDate(''); setSelectedStock(null); }} className="ml-2 rounded-lg border bg-white p-2"><option value="confirmed">Đã xác nhận</option><option value="preview">Xem trước 18–19/11 · Chưa xác nhận</option></select></label>}
          {mode === 'eod' && activeSection !== 'news' && activeSection !== 'technical' && <><label className="text-sm">Phạm vi <select aria-label="Phạm vi EOD" value={board} onChange={e => { setBoard(e.target.value); setSelectedStock(null); }} className="border rounded-lg p-2 ml-2 bg-white">{['HOSE', 'HNX', 'UPCOM', 'ALL'].map(b => <option key={b}>{b}</option>)}</select></label>
            <label className="text-sm">Phiên <select aria-label="Phiên EOD" value={date} onChange={e => { setDate(e.target.value); setSelectedStock(null); }} className="border rounded-lg p-2 ml-2 bg-white"><option value="">Mới nhất</option>{overview.metadata?.availableDates.slice().reverse().map(d => <option key={d}>{d}</option>)}</select></label></>}
        </div>
        {mode === 'intraday' ? <IntradayView /> : <>
        <EodSyncStatus preview={preview} />
        {preview && activeSection !== 'news' && <EodPreviewNotice metadata={activeSection === 'technical' ? undefined : overview.metadata} />}
        <HeaderBar
          activeSection={activeSection}
          overview={activeSection === 'news' ? { ...overviewWithNews, lastUpdated: news.metadata?.lastCollectedAt ? newsTime(news.metadata.lastCollectedAt) : null, sessionStatus: `RSS · ${news.metadata?.newsDate || '—'}` } : overviewWithNews}
          hasData={activeSection === 'news' ? !!news.items.length : hasData}
          isRefreshing={activeSection === 'news' ? news.loading : isRefreshing}
          source={activeSection === 'news' ? { connected: !!news.items.length, mode: 'rss_cache', sourceLabel: 'CafeF / Vietstock RSS', lastFetchedAt: news.metadata?.lastCollectedAt || null, errorMessage: news.error } : source}
          onRefresh={() => activeSection === 'explainability' ? setExplanationRefresh(v=>v+1) : activeSection === 'technical' ? setTechnicalRefresh(v => v + 1) : activeSection === 'news' ? void news.refresh() : void refresh(true)}
          onOpenMobileNav={() => setMobileNavOpen(true)}
          onNavigate={navigate}
          onSelectStock={setSelectedStock}
        />
        {error && activeSection !== 'news' && activeSection !== 'technical' && <p role="alert" className="text-red-700 p-3">{error}</p>}
        {!isLoading && activeSection !== 'methodology' && activeSection !== 'news' && activeSection !== 'technical' && activeSection !== 'explainability' && (
          <>
            <ProvisionalAnalyticsPanel
              board={board}
              onBoardChange={(value) => { setBoard(value); setSelectedStock(null); }}
            />
            <DataContext overview={overview} />
          </>
        )}

        {activeSection === 'overview' && (
          <MarketOverviewView
            overview={overviewWithNews}
            newsIsLoading={news.loading}
            isLoading={isLoading}
            onNavigate={navigate}
            onSelectStock={setSelectedStock}
            onSelectSymbol={handleSelectSymbol}
          />
        )}

        {activeSection === 'technical' && <StockTechnicalView selection={technicalSelection} onSelectionChange={setTechnicalSelection} asOf={date} onAsOfChange={setDate} refreshVersion={technicalRefresh} preview={preview} />}

        {activeSection === 'analysis' && (
          <MarketAnalysisView overview={overview} isLoading={isLoading} />
        )}

        {activeSection === 'explainability' && <Suspense fallback={<p role="status">Đang mở phần giải thích…</p>}><RegimeExplainabilityView board={board} date={date} refreshVersion={explanationRefresh} onSessionChange={(selectedBoard,selectedDate)=>{setBoard(selectedBoard);setDate(selectedDate);}} /></Suspense>}

        {activeSection === 'stocks' && (
          <StocksView
            stocks={overview.stocks}
            board={board}
            onBoardChange={(value) => { setBoard(value); setSelectedStock(null); }}
            isLoading={isLoading}
            watchlist={watchlist}
            onToggleWatch={handleToggleWatch}
            onSelectStock={setSelectedStock}
          />
        )}

        {activeSection === 'sectors' && (
          <SectorsFlowView
            overview={overviewWithNews}
            board={board}
            date={date}
            onBoardChange={(value) => { setBoard(value); setSelectedStock(null); }}
            onDateChange={(value) => { setDate(value); setSelectedStock(null); }}
            isLoading={isLoading}
            newsIsLoading={news.loading}
            onSelectSymbol={handleSelectSymbol}
            onNavigate={navigate}
          />
        )}

        {activeSection === 'news' && (
          <NewsView news={news.items} isLoading={news.loading} metadata={news.metadata} selectedDate={news.date} onDateChange={news.setDate} error={news.error} />
        )}

        {activeSection === 'methodology' && <MethodologyView overview={overview} hasData={hasData && !isLoading} source={source} />}

        {activeSection === 'tools' && (
          <ToolsView
            source={source}
            hasData={hasData}
            onRefresh={() => void refresh(true)}
            onSubmitSnapshot={submitSnapshot}
            onClearSnapshot={clearSnapshot}
          />
        )}
        </>}
      </main>

      <StockDetailDrawer
        stock={selectedStock}
        isWatched={selectedStock ? watchlist.includes(selectedStock.symbol) : false}
        onToggleWatch={handleToggleWatch}
        onClose={() => setSelectedStock(null)}
        onOpenChart={stock => { setTechnicalSelection({ symbol: stock.symbol, board: stock.exchange === 'HSX' ? 'HOSE' : stock.exchange }); navigate('technical'); }}
      />
    </div>
  );
}
