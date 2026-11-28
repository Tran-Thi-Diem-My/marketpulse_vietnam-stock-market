import type { ComponentType, CSSProperties } from 'react';
import { Activity, ArrowRight, BarChart2, BarChart3, CheckCircle2, Coins, Database,
  Layers, LineChart, Scale, Settings, ShieldCheck, TrendingDown, TrendingUp } from 'lucide-react';
import type { MarketRegimeType } from '../types/market';

export const RETURN_METHOD = 'current_reference_fallback';
export const RETURN_POLICY = 'Ưu tiên priceChangePercentage SSI; chỉ bù bằng priceChange / refPrice × 100 khi tỷ lệ SSI thiếu, priceChange hữu hạn và refPrice cùng ngày hữu hạn, dương. Không dùng close/previous_close hoặc close/refPrice để bù.';
export const INDICATOR_FIELDS: Record<string, string> = {
  net_breadth_pct: 'Net Breadth (%)', median_return_pct: 'Median Return (%)', ew_return_pct: 'Equal-Weighted Return (%)',
  ad_ratio: 'A/D Ratio', avg_absolute_return_pct: 'Average Absolute Return (%)',
  up_down_value_ratio: 'Up/Down Trading Value Ratio', net_breadth_ma5: 'Net Breadth MA5 (%)',
  ad_line: 'Cumulative A/D Line', return_dispersion_pct: 'Return Dispersion (điểm %)',
};
type Icon = ComponentType<{ className?: string; style?: CSSProperties }>;
interface IndicatorTheme {
  bg: string;
  color: string;
  border: string;
}
const INDICATOR_THEMES: Record<string, IndicatorTheme> = {
  '2.1': { bg: 'bg-[#FEE2E2]', color: 'text-[#DC2626]', border: 'border-[#FECACA]' },
  '2.2': { bg: 'bg-[#D1FAE5]', color: 'text-[#059669]', border: 'border-[#A7F3D0]' },
  '2.3': { bg: 'bg-[#DBEAFE]', color: 'text-[#2563EB]', border: 'border-[#BFDBFE]' },
  '2.4': { bg: 'bg-[#EDE9FE]', color: 'text-[#7C3AED]', border: 'border-[#DDD6FE]' },
  '2.5': { bg: 'bg-[#FFEDD5]', color: 'text-[#EA580C]', border: 'border-[#FED7AA]' },
  '2.6': { bg: 'bg-[#FEF3C7]', color: 'text-[#D97706]', border: 'border-[#FDE68A]' },
  '2.7': { bg: 'bg-[#CCFBF1]', color: 'text-[#0D9488]', border: 'border-[#99F6E4]' },
  '2.8': { bg: 'bg-[#E0E7FF]', color: 'text-[#4F46E5]', border: 'border-[#C7D2FE]' },
  '2.9': { bg: 'bg-[#FCE7F3]', color: 'text-[#DB2777]', border: 'border-[#FBCFE8]' },
};
interface Indicator {
  id: string; title: string; viTitle: string; shortDesc: string; formula: string; inputs: string[];
  calculationExample: string; details: string[]; icon: Icon; iconBg: string; iconColor: string; iconBorder: string;
  lineage: { rawSource: string; rawFields: string[]; processingSteps: string[]; scopeNote: string };
}
function indicator(id: string, title: string, viTitle: string, formula: string, example: string,
  details: string[], icon: Icon, fields = ['priceChangePercentage', 'priceChange', 'refPrice']): Indicator {
  const theme = INDICATOR_THEMES[id] ?? { bg: 'bg-[#FDF1F0]', color: 'text-[#B91C1C]', border: 'border-[#F2C7C2]' };
  return { id, title, viTitle, formula, shortDesc: details[0], calculationExample: example, details, icon,
    inputs: ['Tập mã–phiên quan sát của sàn đang chọn; N = số mã có return_pct hữu hạn.',
      'rᵢ là tỷ lệ thay đổi SSI theo current_reference_fallback; không phải tổng lợi suất đầu tư đã điều chỉnh.'],
    iconBg: theme.bg, iconColor: theme.color, iconBorder: theme.border,
    lineage: { rawSource: 'SSI REST v3 → market_stock_daily.csv → market_indicators_daily.csv', rawFields: fields,
      processingSteps: [RETURN_POLICY, 'Giữ UNKNOWN/MISSING riêng; không thay bằng 0 hoặc tự coi là đứng giá.',
        'Tính theo board và tradingDate; đối chiếu coverage và công thức độc lập.'],
      scopeNote: 'Chỉ EOD; không mô tả độ rộng tại một thời điểm Intraday.' } };
}
export const INDICATORS: Indicator[] = [
  indicator('2.1', 'Net Breadth', 'Độ rộng ròng chuẩn hóa',
    'NB = (n_up − n_down) / n_valid × 100; n_valid = n_up + n_down + n_flat',
    'Ví dụ minh họa: 120 mã tăng, 60 mã giảm, 20 mã đứng giá → NB = 30%; net_advance = 60 mã.',
    ['Đơn vị là %, không phải số mã. Mã đứng giá thuộc mẫu số; mã UNKNOWN bị loại khỏi mẫu số.',
      'N = 0 thì NB để thiếu, không gán 0.'], BarChart2),
  indicator('2.2', 'Median Return', 'Tỷ lệ thay đổi trung vị', 'Median = median(r₁, …, rN)',
    'Ví dụ minh họa: r = [−2%, 0%, 1%] → Median = 0%.',
    ['Trung vị của các tỷ lệ hữu hạn trong phiên.', 'N chẵn lấy trung bình hai phần tử giữa; N = 0 để thiếu.'], TrendingUp),
  indicator('2.3', 'Equal-Weighted Return', 'Tỷ lệ thay đổi bình quân', 'EW = Σrᵢ / N',
    'Ví dụ minh họa: r = [−2%, 0%, 1%] → EW = −0,3333%.',
    ['Mỗi mã hợp lệ có trọng số 1/N, không dùng vốn hóa.',
      'So sánh cùng ngày: HOSE/VN-Index, HNX/HNX-Index, UPCOM/UPCOM-Index. ALL dùng VN-Index (HOSE) làm benchmark; các chỉ báo vẫn tính trên cả ba sàn.'], Scale),
  indicator('2.4', 'A/D Ratio', 'Tỷ lệ số mã tăng/giảm', 'A/D Ratio = n_up / n_down, khi n_down > 0',
    'Ví dụ minh họa: 120 mã tăng / 60 mã giảm = 2.',
    ['Phản ánh số lượng cổ phiếu tăng so với giảm.', 'Pipeline hiện để thiếu khi không có mã giảm; không thay bằng một giá trị lớn tùy ý.'], ArrowRight),
  indicator('2.5', 'Average Absolute Return', 'Cường độ biến động bình quân', 'AAR = Σ|rᵢ| / N',
    'Ví dụ minh họa: r = [−2%, 0%, 1%] → AAR = 1%.',
    ['Đo cường độ, không cho biết hướng.', 'Giữ biến động cực trị hợp lệ; không tự cắt ngoại lai theo mức giá.'], BarChart3),
  indicator('2.6', 'Up/Down Trading Value', 'Giá trị khớp lệnh theo hướng',
    'Up = ΣtotalMatchValue khi rᵢ > 0; Down = ΣtotalMatchValue khi rᵢ < 0; Ratio = Up / Down khi Down > 0',
    'Ví dụ minh họa: nhóm tăng 100 tỷ, nhóm giảm 50 tỷ → tỷ số = 2. Không phải mua ròng 50 tỷ.',
    ['Không phải mua/bán chủ động hay tiền ròng vào thị trường; không cộng giao dịch thỏa thuận.',
      'Nhóm không có mã có tổng 0 khi N > 0. Thiếu giá trị của một mã có lợi suất hợp lệ thì các tổng để thiếu; N = 0 cũng để thiếu.'],
    Coins, ['return_pct', 'totalMatchValue']),
  indicator('2.7', 'Net Breadth MA5', 'Độ rộng bình quân năm phiên', 'MA5(NB)t = (NBt−4 + … + NBt) / 5',
    'Ví dụ minh họa: NB = [10, 20, 30, 40, 50]% → MA5 = 30%.',
    ['Rolling 5 phiên quan sát, cùng sàn, đủ cả 5 giá trị hợp lệ.', 'Bốn phiên đầu để thiếu; ngày nghỉ không được tạo thành phiên 0.'],
    Activity, ['tradingDate', 'board', 'net_breadth_pct']),
  indicator('2.8', 'Cumulative A/D Line', 'Tích lũy chênh lệch số mã', 'ADt = ADt−1 + (n_up,t − n_down,t)',
    'Ví dụ minh họa: net_advance = [60, −20, 10] mã → AD Line = [60, 40, 50].',
    ['Cộng net_advance theo số mã, không cộng Net Breadth %. Mốc ban đầu là 0 của toàn bộ lịch sử được tính.',
      'Bộ lọc hiển thị không đặt lại gốc tích lũy.'], LineChart, ['tradingDate', 'board', 'net_advance']),
  indicator('2.9', 'Return Dispersion', 'Phân tán tỷ lệ thay đổi', 'Dispersion = √[Σ(rᵢ − EW)² / N], ddof = 0',
    'Ví dụ minh họa: r = [−1%, 1%], EW = 0% → Dispersion = 1 điểm %.',
    ['Độ lệch chuẩn chéo trong cùng phiên, khác AAR và khác độ biến động theo thời gian.',
      'N = 1 cho 0; N = 0 để thiếu. Không annualize và không tính độ lệch chuẩn mẫu ddof = 1.'], BarChart2),
];

export const ARCHITECTURE_LAYERS = [
  { id: 'L3', layerLabel: 'Tầng 3', shortTitle: 'Dashboard & Interpretation', fullTitle: 'Tầng 3 — Trực quan hóa và diễn giải',
    description: 'Đọc kết quả đã tính từ dữ liệu dự án; hiển thị chỉ báo, nhãn chính thức, coverage và lý do. Không phân loại lại bằng ngưỡng JavaScript.' },
  { id: 'L2', layerLabel: 'Tầng 2', shortTitle: 'Market Regime Classification', fullTitle: 'Tầng 2 — Phân loại trạng thái thị trường',
    description: 'Narrow Rally → Broad Rally → Broad Selloff → Choppy → Quiet; UNCLASSIFIED khi thiếu điều kiện hoặc không khớp. Ngưỡng cấu hình là lựa chọn thử nghiệm, chưa phải mô hình dự báo được hiệu chỉnh.' },
  { id: 'L1', layerLabel: 'Tầng 1', shortTitle: 'Market Indicators', fullTitle: 'Tầng 1 — Chín chỉ báo thị trường',
    description: 'Chín chỉ báo từ tỷ lệ SSI, số mã và giá trị khớp lệnh. Return Dispersion bổ sung cho AAR để tách cường độ khỏi phân tán.' },
  { id: 'L0', layerLabel: 'Nền dữ liệu', shortTitle: 'Thu thập, lưu trữ & kiểm định', fullTitle: 'Nền dữ liệu hỗ trợ ba tầng',
    description: 'SSI REST v3 cho EOD; SSI WebSocket cho VN-Index Intraday. Lưu raw, chuẩn hóa, kiểm định và bảo toàn dấu thời gian. Nền dữ liệu không phải tầng phân tích thứ tư.' },
] as const;
export const SIGNAL_GROUPS = [
  { id: 'G1', title: 'Nhóm 1 — Hướng', indicators: ['Net Breadth', 'Median Return', 'Equal-Weighted Return'],
    paragraphs: ['Đánh giá chiều biến động của tập cổ phiếu; các chỉ báo có thể mâu thuẫn.', 'Thiếu hướng được giữ UNKNOWN, không gán trung tính.'] },
  { id: 'G2', title: 'Nhóm 2 — Lan tỏa và thời gian', indicators: ['A/D Ratio', 'Net Breadth MA5', 'Cumulative A/D Line'],
    paragraphs: ['Đối chiếu số mã tăng/giảm và diễn biến nhiều phiên.', 'Các xác nhận hỗ trợ không phải xác suất hoặc điều kiện bắt buộc cho mọi nhãn.'] },
  { id: 'G3', title: 'Nhóm 3 — Cường độ và phân tán', indicators: ['Average Absolute Return', 'Return Dispersion'],
    paragraphs: ['AAR đo độ lớn; Dispersion đo phân tán quanh EW.', 'Không suy hướng tăng/giảm chỉ từ một trong hai chỉ báo.'] },
  { id: 'G4', title: 'Nhóm 4 — Cấu trúc thanh khoản', indicators: ['Up/Down Trading Value'],
    paragraphs: ['Phân bổ giá trị khớp lệnh giữa các nhóm hướng.', 'Không diễn giải thành mua/bán chủ động hoặc tiền ròng.'] },
];
export const REGIME_PROCESS_STEPS = [
  { step: 1, shortTitle: 'Kiểm tra chất lượng', fullTitle: 'Bước 1 — Coverage và dữ liệu hợp lệ', description: 'Kiểm tra tập quan sát, coverage, số mã hợp lệ và các biến hướng; không tự bù dữ liệu thiếu.', output: 'Dữ liệu hợp lệ hoặc lý do chưa đủ điều kiện' },
  { step: 2, shortTitle: 'Tính 9 chỉ báo', fullTitle: 'Bước 2 — Chín chỉ báo Tầng 1', description: 'Tính theo cùng sàn/ngày, giữ riêng giá trị thiếu và không đặt lại gốc A/D Line khi lọc.', output: 'Chín chỉ báo và coverage' },
  { step: 3, shortTitle: 'Ngưỡng từ quá khứ', fullTitle: 'Bước 3 — Chỉ dùng lịch sử trước phiên', description: 'Phân vị và nền thanh khoản dùng các phiên trước (shift(1)). Không dùng phân phối toàn kỳ để phân loại ngược về quá khứ, không cộng đều chín chỉ báo thành điểm.', output: 'Ngưỡng lịch sử hoặc thiếu thời gian hiệu chỉnh' },
  { step: 4, shortTitle: 'Đánh giá theo ưu tiên', fullTitle: 'Bước 4 — Điều kiện ba trạng thái', description: 'Mỗi quy tắc có MATCH, NO_MATCH hoặc NOT_EVALUABLE. Quy tắc ưu tiên trước chưa đánh giá được sẽ chặn việc tự chọn nhãn ưu tiên sau.', output: 'Nhãn EOD đã tính hoặc UNCLASSIFIED' },
  { step: 5, shortTitle: 'Lưu vết và diễn giải', fullTitle: 'Bước 5 — Kết quả có nguồn', description: 'Giữ nhãn, lý do, chỉ báo và ngưỡng thực tế từng phiên. Dashboard chỉ đọc kết quả và không suy nhãn mới.', output: 'Nhãn, lý do và bằng chứng theo phiên' },
];
interface Regime {
  key: MarketRegimeType; displayKey: string; viTitle: string; shortSummary: string; overviewLabel: string;
  keyIndicators: string[]; conditions: string[]; paragraphs: string[]; borderAccent: string; icon: Icon;
}
function regime(key: MarketRegimeType, viTitle: string, keyIndicators: string[], conditions: string[], icon: Icon): Regime {
  return { key, displayKey: key, viTitle, shortSummary: conditions[0], overviewLabel: viTitle, keyIndicators, conditions,
    paragraphs: ['Các điều kiện dưới đây mô tả quy tắc đang triển khai; dữ liệu thực tế đọc từ pipeline Python.',
      'Q_low/Q_high lấy từ lịch sử trước phiên của cùng sàn, theo cấu hình đã lưu. Các xác nhận bổ trợ không được biến thành điều kiện bắt buộc mới.'],
    borderAccent: 'border-[#E4C2BE]', icon };
}
export const REGIMES: Regime[] = [
  regime('Narrow Rally', 'Tăng phân hóa', ['Index Return', 'Net Breadth', 'Median Return'],
    ['Index > 0 AND (NB ≤ ngưỡng độ rộng yếu/trung tính OR Median ≤ 0).',
      'Quy tắc này không cần phân vị lịch sử, nên có thể khớp khi các ngưỡng rolling còn thiếu.',
      'ALL dùng VN-Index của HOSE làm tham chiếu cho chỉ báo gộp HOSE + HNX + UPCOM; hai phạm vi được ghi rõ. Return cùng phiên được ghép vào pipeline phân loại; không đổi ngưỡng hoặc thứ tự quy tắc.'], TrendingUp),
  regime('Broad Rally', 'Tăng lan tỏa', ['Net Breadth', 'Median Return', 'Equal-Weighted Return'],
    ['NB > Q_high(NB) AND NB > 0 AND Median > 0 AND EW > 0.',
      'A/D Ratio, thanh khoản theo hướng và tín hiệu thời gian là xác nhận bổ trợ.'], TrendingUp),
  regime('Broad Selloff', 'Giảm lan tỏa', ['Net Breadth', 'Median Return', 'Equal-Weighted Return'],
    ['NB < Q_low(NB) AND NB < 0 AND Median < 0 AND EW < 0.',
      'Không thêm điều kiện thanh khoản bắt buộc ngoài bộ quy tắc.'], TrendingDown),
  regime('Choppy', 'Phân hóa, giằng co', ['Return Dispersion', 'Net Breadth', 'Median Return', 'Equal-Weighted Return'],
    ['Dispersion > Q_high(Dispersion) AND (NB gần trung tính OR các biến hướng mâu thuẫn).',
      'Số lần đổi dấu là xác nhận theo thời gian; không đồng nhất mọi phiên với Sideways.'], Activity),
  regime('Quiet', 'Biến động tương đối thấp và thanh khoản suy yếu', ['Average Absolute Return', 'Return Dispersion', 'Liquidity Ratio 20'],
    ['AAR < Q_low(AAR) AND Dispersion < Q_low(Dispersion) AND liquidity_ratio_20 < ngưỡng thấp.',
      'NB/EW/Median trung tính chỉ xác nhận, không phải điều kiện bắt buộc mới.'], Scale),
];
export const DATA_PIPELINE_STEPS = [
  { step: 1, title: 'Thu thập SSI', desc: 'REST EOD và WebSocket VN-Index độc lập.', icon: Database },
  { step: 2, title: 'Chuẩn hóa', desc: 'Mã, sàn, ngày, trường số và thời gian nhận/sự kiện.', icon: Settings },
  { step: 3, title: 'Kiểm định', desc: 'Khóa trùng, dữ liệu thiếu, coverage và đối chiếu nguồn.', icon: ShieldCheck },
  { step: 4, title: 'Chín chỉ báo', desc: 'current_reference_fallback, không dùng close để bù.', icon: BarChart3 },
  { step: 5, title: 'Phân loại EOD', desc: 'Quy tắc ưu tiên, ngưỡng quá khứ và UNCLASSIFIED.', icon: Layers },
  { step: 6, title: 'Dashboard', desc: 'CSV → Python adapter → Express → React.', icon: CheckCircle2 },
];
export const VERIFICATION_PRINCIPLES = [
  'Truy vết về raw SSI và dữ liệu đã xử lý; không coi sự có mặt của đủ tên chỉ báo là dữ liệu đã được xác minh.',
  'Không coi lợi suất thiếu là 0; công bố coverage trên tập quan sát.',
  'Không dùng giá close/previous_close hoặc close/refPrice để bù lợi suất.',
  'Giữ UNCLASSIFIED và tách lý do thiếu lịch sử khỏi không khớp quy tắc.',
  'EOD và Intraday tách riêng; chưa có Market Regime realtime.',
  'Dùng ICB cũ SSI 10 ngành khi ICB 11 chưa có coverage xác minh; khối ngoại một phần có coverage riêng.',
  'Danh mục hiện tại có survivorship bias; ngưỡng là cấu hình thử nghiệm, chưa phải kết quả dự báo đã kiểm định.',
];
