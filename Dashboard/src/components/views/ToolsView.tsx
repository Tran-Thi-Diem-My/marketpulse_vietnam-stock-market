import React, { useMemo, useState } from 'react';
import {
  Calculator,
  CheckCircle2,
  Database,
  RefreshCw,
  Server,
  Trash2,
  Upload,
} from 'lucide-react';
import {
  calculateVietnamStockTrade,
  formatSignedPercent,
  formatVnInteger,
  formatVnNumber,
} from '../../lib/financialLogic';
import type { DataSourceStatus, MarketOverviewPayload } from '../../types/market';
import { CardShell } from '../ui/CardShell';

interface ToolsViewProps {
  source: DataSourceStatus;
  hasData: boolean;
  onRefresh: () => void;
  onSubmitSnapshot: (
    payload: Partial<MarketOverviewPayload>,
  ) => Promise<{ ok: boolean; message: string }>;
  onClearSnapshot: () => Promise<void>;
}

export const ToolsView: React.FC<ToolsViewProps> = ({
  source,
  hasData,
  onRefresh,
  onSubmitSnapshot,
  onClearSnapshot,
}) => {
  // Real JSON Snapshot Importer State
  const [jsonInput, setJsonInput] = useState('');
  const [feedback, setFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  // Vietnam Stock Trade Profit & Fee Calculator State (Pure math, no fake market feed)
  const [buyPrice, setBuyPrice] = useState('25000');
  const [sellPrice, setSellPrice] = useState('27500');
  const [quantity, setQuantity] = useState('1000');
  const [feeRate, setFeeRate] = useState('0.15');

  const tradeCalc = useMemo(
    () =>
      calculateVietnamStockTrade({
        buyPriceVnd: Number(buyPrice) || 0,
        sellPriceVnd: Number(sellPrice) || 0,
        quantity: Number(quantity) || 0,
        brokerFeeRatePct: Number(feeRate) || 0,
      }),
    [buyPrice, sellPrice, quantity, feeRate],
  );

  const handleUploadFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      setJsonInput(text);
      setFeedback(null);
    } catch {
      setFeedback({ ok: false, text: 'Không thể đọc tệp JSON đã chọn.' });
    }
  };

  const handleApplyJson = async () => {
    if (!jsonInput.trim()) {
      setFeedback({ ok: false, text: 'Vui lòng dán hoặc chọn tệp JSON dữ liệu thị trường thực tế.' });
      return;
    }

    try {
      setIsSubmitting(true);
      const parsed = JSON.parse(jsonInput) as Partial<MarketOverviewPayload>;
      const res = await onSubmitSnapshot(parsed);
      setFeedback({ ok: res.ok, text: res.message });
    } catch {
      setFeedback({
        ok: false,
        text: 'Chuỗi JSON không hợp lệ. Vui lòng kiểm tra lại cú pháp trước khi nạp.',
      });
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
      {/* Left 7 columns: Backend Connection Status & Real Data Ingestion */}
      <div className="xl:col-span-7 space-y-4">
        <CardShell
          title="Trạng thái kết nối Backend API"
          infoText="VietPulse sử dụng máy chủ Express (/api/market/*) làm lớp trung gian kết nối nguồn dữ liệu chứng khoán thực tế và giữ nguyên toàn bộ logic tính toán ở phía backend."
        >
          <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-4 space-y-3 text-sm">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <Server className="w-4 h-4 text-[#9E1A1E]" />
                <span className="font-bold text-[#2A1817]">Nguồn dữ liệu hiện tại</span>
              </div>
              <span
                className={`text-xs font-bold ${
                  source.connected ? 'text-[#15803D]' : 'text-[#9A8581]'
                }`}
              >
                {source.connected ? 'Đã có dữ liệu' : 'Chưa có dữ liệu'}
              </span>
            </div>

            <p className="text-xs text-[#6B5653] leading-relaxed">{source.sourceLabel}</p>

            {source.errorMessage && (
              <p className="text-xs text-[#B91C1C] bg-[#FDF1F0] border border-[#F3D2CE] rounded-lg p-2.5">
                {source.errorMessage}
              </p>
            )}

            <div className="pt-2 border-t border-[#EAE0D5] grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs text-[#6B5653]">
              <div>
                Endpoint tổng quan:{' '}
                <code className="font-mono text-[#2A1817]">GET /api/market/overview</code>
              </div>
              <div>
                Endpoint nạp snapshot:{' '}
                <code className="font-mono text-[#2A1817]">POST /api/market/snapshot</code>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button
                type="button"
                onClick={onRefresh}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#9E1A1E] hover:bg-[#7F1D1D] text-white text-xs font-semibold transition-colors"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                <span>Kiểm tra lại kết nối</span>
              </button>

              {hasData && (
                <button
                  type="button"
                  onClick={onClearSnapshot}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#FDF1F0] hover:bg-[#FADBD8] border border-[#F3D2CE] text-[#9E1A1E] text-xs font-semibold transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Xóa snapshot hiện tại</span>
                </button>
              )}
            </div>
          </div>
        </CardShell>

        <CardShell
          title="Tiếp nhận dữ liệu thị trường thực tế (JSON)"
          infoText="Cho phép hệ thống hoặc người dùng đẩy trực tiếp dữ liệu JSON thực tế theo hợp đồng MarketOverviewPayload vào backend để hiển thị."
        >
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-[#6B5653]">
                Dán JSON từ nguồn dữ liệu thực tế hoặc tải tệp <code className="font-mono">.json</code> lên máy chủ.
              </p>

              <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#F6EFE7] hover:bg-[#EAE0D5] text-xs font-semibold text-[#2A1817] cursor-pointer transition-colors">
                <Upload className="w-3.5 h-3.5" />
                <span>Chọn tệp JSON</span>
                <input
                  type="file"
                  accept="application/json,.json"
                  onChange={handleUploadFile}
                  className="hidden"
                />
              </label>
            </div>

            <textarea
              rows={8}
              value={jsonInput}
              onChange={(e) => setJsonInput(e.target.value)}
              placeholder='{"lastUpdated": "...", "indices": [...], "stocks": [...]}'
              className="w-full rounded-xl bg-[#FBF8F4] border border-[#E6DACD] p-3 font-mono text-xs text-[#2A1817] placeholder:text-[#A8928D] focus:outline-none focus:border-[#B9262A]"
            />

            {feedback && (
              <div
                className={`flex items-center gap-2 text-xs font-medium px-3 py-2 rounded-xl border ${
                  feedback.ok
                    ? 'bg-[#DCFCE7]/60 border-[#BBF7D0] text-[#15803D]'
                    : 'bg-[#FDF1F0] border-[#F3D2CE] text-[#B91C1C]'
                }`}
              >
                {feedback.ok ? (
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                ) : (
                  <Database className="w-4 h-4 shrink-0" />
                )}
                <span>{feedback.text}</span>
              </div>
            )}

            <button
              type="button"
              disabled={isSubmitting}
              onClick={handleApplyJson}
              className="px-4 py-2 rounded-xl bg-[#9E1A1E] hover:bg-[#7F1D1D] text-white text-xs font-semibold transition-colors disabled:opacity-60"
            >
              {isSubmitting ? 'Đang gửi dữ liệu...' : 'Gửi dữ liệu lên Backend'}
            </button>
          </div>
        </CardShell>
      </div>

      {/* Right 5 columns: Pure Financial Profit & Tax Calculator */}
      <div className="xl:col-span-5">
        <CardShell
          title="Tính toán Lợi nhuận & Điểm hòa vốn"
          infoText="Công cụ tính toán chi phí giao dịch thực tế theo chuẩn thị trường Việt Nam (bao gồm phí mua, phí bán và thuế TNCN 0.1% khi bán)."
        >
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <label className="block text-xs">
                <span className="font-semibold text-[#5E403D]">Giá mua (VND)</span>
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={buyPrice}
                  onChange={(e) => setBuyPrice(e.target.value)}
                  className="mt-1 w-full h-9 px-3 rounded-xl bg-[#FBF8F4] border border-[#E6DACD] font-mono tabular-nums text-xs text-[#2A1817] focus:outline-none focus:border-[#B9262A]"
                />
              </label>

              <label className="block text-xs">
                <span className="font-semibold text-[#5E403D]">Giá bán dự kiến (VND)</span>
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={sellPrice}
                  onChange={(e) => setSellPrice(e.target.value)}
                  className="mt-1 w-full h-9 px-3 rounded-xl bg-[#FBF8F4] border border-[#E6DACD] font-mono tabular-nums text-xs text-[#2A1817] focus:outline-none focus:border-[#B9262A]"
                />
              </label>

              <label className="block text-xs">
                <span className="font-semibold text-[#5E403D]">Khối lượng (cổ phiếu)</span>
                <input
                  type="number"
                  min="0"
                  step="100"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="mt-1 w-full h-9 px-3 rounded-xl bg-[#FBF8F4] border border-[#E6DACD] font-mono tabular-nums text-xs text-[#2A1817] focus:outline-none focus:border-[#B9262A]"
                />
              </label>

              <label className="block text-xs">
                <span className="font-semibold text-[#5E403D]">Phí giao dịch (%)</span>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={feeRate}
                  onChange={(e) => setFeeRate(e.target.value)}
                  className="mt-1 w-full h-9 px-3 rounded-xl bg-[#FBF8F4] border border-[#E6DACD] font-mono tabular-nums text-xs text-[#2A1817] focus:outline-none focus:border-[#B9262A]"
                />
              </label>
            </div>

            <div className="mt-4 rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] divide-y divide-[#EFE6DC] text-xs">
              <div className="flex items-center justify-between px-3.5 py-2.5">
                <span className="text-[#6B5653]">Tổng giá trị mua</span>
                <span className="font-mono tabular-nums font-semibold text-[#2A1817]">
                  {formatVnInteger(tradeCalc.grossBuyValue)} đ
                </span>
              </div>
              <div className="flex items-center justify-between px-3.5 py-2.5">
                <span className="text-[#6B5653]">Phí mua + Phí bán</span>
                <span className="font-mono tabular-nums font-semibold text-[#2A1817]">
                  {formatVnInteger(tradeCalc.buyFee + tradeCalc.sellFee)} đ
                </span>
              </div>
              <div className="flex items-center justify-between px-3.5 py-2.5">
                <span className="text-[#6B5653]">Thuế bán (0.1%)</span>
                <span className="font-mono tabular-nums font-semibold text-[#2A1817]">
                  {formatVnInteger(tradeCalc.sellTax)} đ
                </span>
              </div>
              <div className="flex items-center justify-between px-3.5 py-2.5">
                <span className="text-[#6B5653]">Giá hòa vốn tối thiểu</span>
                <span className="font-mono tabular-nums font-bold text-[#9E1A1E]">
                  {formatVnNumber(tradeCalc.breakevenSellPrice, 0)} đ
                </span>
              </div>
              <div className="flex items-center justify-between px-3.5 py-3 bg-white rounded-b-xl">
                <span className="font-bold text-[#2A1817] flex items-center gap-1.5">
                  <Calculator className="w-3.5 h-3.5 text-[#9E1A1E]" />
                  Lợi nhuận ròng
                </span>
                <span
                  className={`font-mono tabular-nums font-extrabold text-sm ${
                    tradeCalc.netProfit >= 0 ? 'text-[#16A34A]' : 'text-[#DC2626]'
                  }`}
                >
                  {formatVnInteger(tradeCalc.netProfit)} đ (
                  {formatSignedPercent(tradeCalc.netReturnPercent)})
                </span>
              </div>
            </div>
          </div>
        </CardShell>
      </div>
    </div>
  );
};
