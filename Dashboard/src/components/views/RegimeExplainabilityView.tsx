import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Compass,
  Copy,
  Download,
  Eye,
  FileCheck2,
  Filter,
  GitBranch,
  HelpCircle,
  Info,
  Layers,
  Scale,
  ShieldCheck,
  Sparkles,
  TrendingDown,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import type { EvidenceNode, RegimeCases, RegimeExplanation } from '../../types/regimeEvidence';
import { EqualWeightVsIndexChart, LiquidityVsBreadthChart } from '../charts/InteractiveCharts';

const names: Record<string, string> = {
  BROAD_RALLY: 'Broad Rally',
  BROAD_SELL_OFF: 'Broad Sell-off',
  NARROW_RALLY: 'Narrow Rally',
  CHOPPY: 'Choppy',
  QUIET: 'Quiet',
  UNCLASSIFIED: 'UNCLASSIFIED',
};

const regimeSubtitles: Record<string, string> = {
  BROAD_RALLY: 'Tăng lan tỏa toàn thị trường',
  BROAD_SELL_OFF: 'Giảm lan tỏa trên diện rộng',
  NARROW_RALLY: 'Chỉ số tăng nhưng độ rộng phân hóa/hẹp',
  CHOPPY: 'Giằng co mạnh, phân hóa & xung đột hướng',
  QUIET: 'Biến động hẹp & thanh khoản suy yếu tương đối',
  UNCLASSIFIED: 'Chưa khớp quy tắc hoặc thiếu dữ liệu lịch sử',
};

const regimeDescriptions: Record<string, string> = {
  BROAD_RALLY:
    'Dòng tiền lan tỏa tích cực: độ rộng thị trường vượt ngưỡng phân vị cao (Q75), lợi suất trung vị (Median) và bình quân đều (EW) cùng mang dấu dương.',
  BROAD_SELL_OFF:
    'Áp lực bán áp đảo diện rộng: độ rộng thị trường rơi xuống dưới phân vị thấp (Q25), lợi suất trung vị (Median) và bình quân đều (EW) cùng mang dấu âm.',
  NARROW_RALLY:
    'Chỉ số tham chiếu tăng điểm nhưng sắc xanh không lan tỏa rộng (độ rộng yếu/trung tính hoặc cổ phiếu trung vị không tăng), thường gặp khi trụ kéo chỉ số.',
  CHOPPY:
    'Độ phân tán lợi suất giữa các cổ phiếu rất cao (Dispersion > Q75) đi kèm độ rộng giằng co quanh vùng trung tính hoặc các thước đo hướng xung đột nhau.',
  QUIET:
    'Biến động tuyệt đối (AAR) và độ phân tán (Dispersion) cùng nằm dưới phân vị thấp (Q25), đồng thời thanh khoản thấp hơn 0,8 lần trung bình 20 phiên trước.',
  UNCLASSIFIED:
    'Phiên giao dịch có các chỉ báo nằm ở vùng chuyển tiếp giữa các ngưỡng quy tắc nên hệ thống giữ nguyên trạng thái chưa phân loại thay vì ép gán nhãn.',
};

const regimeStyles: Record<
  string,
  {
    badgeBg: string;
    badgeText: string;
    border: string;
    softBg: string;
    accentText: string;
    dot: string;
  }
> = {
  BROAD_RALLY: {
    badgeBg: 'bg-emerald-100 border-emerald-300',
    badgeText: 'text-emerald-900',
    border: 'border-emerald-200',
    softBg: 'bg-emerald-50/60',
    accentText: 'text-emerald-800',
    dot: 'bg-emerald-500',
  },
  BROAD_SELL_OFF: {
    badgeBg: 'bg-rose-100 border-rose-300',
    badgeText: 'text-rose-900',
    border: 'border-rose-200',
    softBg: 'bg-rose-50/60',
    accentText: 'text-rose-800',
    dot: 'bg-rose-500',
  },
  NARROW_RALLY: {
    badgeBg: 'bg-amber-100 border-amber-300',
    badgeText: 'text-amber-900',
    border: 'border-amber-200',
    softBg: 'bg-amber-50/60',
    accentText: 'text-amber-800',
    dot: 'bg-amber-500',
  },
  CHOPPY: {
    badgeBg: 'bg-purple-100 border-purple-300',
    badgeText: 'text-purple-900',
    border: 'border-purple-200',
    softBg: 'bg-purple-50/60',
    accentText: 'text-purple-800',
    dot: 'bg-purple-500',
  },
  QUIET: {
    badgeBg: 'bg-sky-100 border-sky-300',
    badgeText: 'text-sky-900',
    border: 'border-sky-200',
    softBg: 'bg-sky-50/60',
    accentText: 'text-sky-800',
    dot: 'bg-sky-500',
  },
  UNCLASSIFIED: {
    badgeBg: 'bg-stone-200 border-stone-300',
    badgeText: 'text-stone-800',
    border: 'border-stone-300',
    softBg: 'bg-stone-100/70',
    accentText: 'text-stone-700',
    dot: 'bg-stone-500',
  },
};

const fmt = (v: number | null | undefined) =>
  v == null ? '—' : v.toLocaleString('vi-VN', { maximumFractionDigits: 4 });

const ops: Record<string, string> = {
  GT: '>',
  LT: '<',
  LE: '≤',
  GE: '≥',
  ABS_LE: '≤',
  ABS_GT: '>',
};

const opDescriptions: Record<string, string> = {
  GT: 'Phải lớn hơn ngưỡng',
  LT: 'Phải nhỏ hơn ngưỡng',
  LE: 'Phải nhỏ hơn hoặc bằng ngưỡng',
  GE: 'Phải lớn hơn hoặc bằng ngưỡng',
  ABS_LE: 'Biên độ tuyệt đối nằm trong vùng trung tính',
  ABS_GT: 'Biên độ tuyệt đối vượt ra ngoài vùng trung tính',
};

const direction: Record<string, string> = {
  UP: 'Tăng',
  DOWN: 'Giảm',
  NEUTRAL: 'Trung tính',
  MIXED: 'Phân hóa',
  UNKNOWN: 'Chưa xác định',
  LOW: 'Thấp tương đối',
  NOT_LOW: 'Chưa thỏa điều kiện thấp',
};

const classificationReasonLabels: Record<string, string> = {
  MATCHED_PRIMARY_RULE: 'Khớp trực tiếp quy tắc phân loại chính theo thứ tự ưu tiên',
  NO_RULE_MATCH: 'Các chỉ báo nằm ở vùng trung gian, không khớp toàn vẹn bộ quy tắc nào',
  DATA_QUALITY: 'Chưa đạt ngưỡng chất lượng dữ liệu tối thiểu hoặc thiếu biến cốt lõi',
  EARLIER_RULE_NOT_EVALUABLE: 'Một quy tắc ưu tiên cao hơn chưa đủ dữ liệu lịch sử để kết luận',
  INSUFFICIENT_FEATURES_OR_HISTORY: 'Chưa đủ cửa sổ lịch sử (MA20 / phân vị 60 phiên) để đánh giá',
};

function countLeafStats(node: EvidenceNode): { total: number; passed: number } {
  if (!node.children || node.children.length === 0) {
    return { total: 1, passed: node.state === 'TRUE' ? 1 : 0 };
  }
  return node.children.reduce(
    (acc, child) => {
      const s = countLeafStats(child);
      return { total: acc.total + s.total, passed: acc.passed + s.passed };
    },
    { total: 0, passed: 0 }
  );
}

function Condition({ node, contrary = false, depth = 0 }: { node: EvidenceNode; contrary?: boolean; depth?: number }) {
  const isPass = node.state === 'TRUE';
  const isFail = node.state === 'FALSE';

  const badgeClass = contrary
    ? 'bg-amber-100 text-amber-900 border border-amber-300'
    : isPass
    ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
    : isFail
    ? 'bg-rose-50 text-rose-800 border border-rose-200'
    : 'bg-amber-50 text-amber-900 border border-amber-200';

  const cardBg = node.children
    ? depth === 0
      ? 'bg-[#FBF8F4]/70 border-[#EAE0D5]'
      : 'bg-white border-[#EAE0D5]'
    : contrary
    ? 'bg-amber-50/40 border-amber-200'
    : isPass
    ? 'bg-emerald-50/30 border-emerald-200/80'
    : isFail
    ? 'bg-white border-[#EAE0D5]'
    : 'bg-amber-50/30 border-amber-200';

  const stateExplanation = contrary
    ? 'Tín hiệu ngược chiều xuất hiện'
    : isPass
    ? 'Thỏa điều kiện'
    : isFail
    ? 'Chưa thỏa'
    : 'Thiếu dữ liệu';

  return (
    <div className={`my-2 rounded-xl border p-3 text-sm transition-colors ${cardBg}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          {contrary ? (
            <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
          ) : isPass ? (
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          ) : isFail ? (
            <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
          ) : (
            <HelpCircle className="w-4 h-4 text-amber-500 shrink-0" />
          )}
          <span className="font-semibold text-[#1E1110] break-words">
            {node.children
              ? node.operator === 'AND'
                ? 'Tất cả điều kiện bên dưới phải đồng thời thỏa mãn (AND)'
                : 'Chỉ cần ít nhất một nhánh bên dưới thỏa mãn (OR)'
              : node.label}
          </span>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <span className="text-[11px] text-[#6B5653] hidden sm:inline">{stateExplanation}</span>
          <span className={`rounded-md px-2 py-0.5 text-xs font-bold ${badgeClass}`}>{node.state}</span>
        </div>
      </div>

      {node.children ? (
        <div className="mt-2.5 border-l-2 border-[#D8C8B8] pl-3 space-y-2">
          {node.children.map((n, i) => (
            <Condition key={i} node={n} contrary={contrary} depth={depth + 1} />
          ))}
        </div>
      ) : node.operator === 'DIRECTION_CONFLICT' ? (
        <div className="mt-2.5 rounded-lg bg-[#FBF8F4] border border-[#EAE0D5] p-2.5 text-xs space-y-1.5">
          <p className="font-medium text-[#6B5653]">
            Kiểm tra xem có ít nhất 2 chỉ báo hướng (Net Breadth, Median Return, EW Return) vượt ra ngoài vùng trung tính theo hai chiều ngược nhau hay không:
          </p>
          <div className="grid gap-2 sm:grid-cols-3">
            {Object.entries(node.inputs ?? {}).map(([field, value]) => {
              const label =
                {
                  net_breadth_pct: 'Net Breadth',
                  median_return_pct: 'Median Return',
                  ew_return_pct: 'EW Return',
                }[field] ?? field;
              const bound = node.neutralBounds?.[field];
              return (
                <div key={field} className="rounded bg-white border border-[#EAE0D5] px-2.5 py-1.5">
                  <p className="font-semibold text-[#1E1110]">{label}</p>
                  <p className="font-mono text-[#6B5653] mt-0.5">
                    {fmt(value)} · ngưỡng trung tính ±{fmt(bound)}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[#FBF8F4] px-3 py-2 border border-[#EAE0D5]/80">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-[#6B5653]">Thực tế phiên:</span>
            <span className="font-mono font-bold text-[#1E1110] bg-white px-2 py-0.5 rounded border border-[#EAE0D5]">
              {node.operator.startsWith('ABS_') ? `|${fmt(node.left)}|` : fmt(node.left)}
            </span>
            <span className="font-mono font-bold text-[#9E1A1E] px-1">
              {ops[node.operator] ?? node.operator}
            </span>
            <span className="text-[#6B5653]">Ngưỡng:</span>
            <span className="font-mono font-semibold text-[#1E1110] bg-white px-2 py-0.5 rounded border border-[#EAE0D5]">
              {fmt(node.right)}
              {node.thresholdField ? ` (${node.thresholdLabel ?? node.thresholdField})` : ''}
            </span>
          </div>
          <span className="text-[11px] text-[#6B5653]">
            {opDescriptions[node.operator] ?? ''}
          </span>
        </div>
      )}
    </div>
  );
}

function conditionText(node: EvidenceNode): string[] {
  if (node.children) return [`${node.operator}: ${node.state}`, ...node.children.flatMap(conditionText)];
  return [
    `${node.label}: ${node.operator.startsWith('ABS_') ? `|${fmt(node.left)}|` : fmt(node.left)} ${
      ops[node.operator] ?? node.operator
    } ${fmt(node.right)} ${node.thresholdLabel ?? ''} → ${node.state}`,
  ];
}

function template(d: RegimeExplanation, calculation = 'Chưa chạy kiểm chứng độc lập cho phiên này') {
  return [
    `${d.title} · ${d.board} · ${d.tradingDate} · Đã xác nhận`,
    d.summary,
    `Nhãn đã công bố: ${d.publishedRegime}; tính lại: ${d.recomputedRegime}`,
    `Phép tính độc lập: ${calculation}; nhất quán quy tắc: ${d.validation.ruleConsistency}; xác nhận kinh tế độc lập: chưa có`,
    `Benchmark ${d.benchmark.symbol} (${d.benchmark.board}); chỉ báo: ${d.benchmark.indicatorScope}`,
    ...d.rules.flatMap((r) => [`${r.priority}. ${names[r.regime]}: ${r.state}`, ...conditionText(r)]),
    `Ủng hộ: ${d.signals.supporting.map((s) => s.label).join('; ') || 'chưa có'}`,
    `Trái chiều: ${d.signals.contradicting.map((s) => s.label).join('; ') || 'chưa có'}`,
    d.validation.note,
    `Nguồn: ${d.source.file}`,
  ].join('\n');
}

export function RegimeExplainabilityView({
  board,
  date,
  onSessionChange,
  refreshVersion = 0,
}: {
  board: string;
  date: string;
  onSessionChange: (board: string, date: string) => void;
  refreshVersion?: number;
}) {
  const [data, setData] = useState<RegimeExplanation | null>(null);
  const [cases, setCases] = useState<RegimeCases | null>(null);
  const [error, setError] = useState('');
  const [caseError, setCaseError] = useState('');
  const [reload, setReload] = useState(0);
  const [copied, setCopied] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    setData(null);
    setError('');
    setCopied('');
    fetch(`/api/market/regime/explain?${new URLSearchParams({ board, ...(date ? { date } : {}) })}`, {
      signal: controller.signal,
    })
      .then(async (r) => {
        const j = await r.json();
        if (!r.ok) throw new Error(j.message);
        return j.data;
      })
      .then(setData)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [board, date, reload, refreshVersion]);

  useEffect(() => {
    const controller = new AbortController();
    setCaseError('');
    fetch('/api/market/regime/cases', { signal: controller.signal })
      .then(async (r) => {
        const j = await r.json();
        if (!r.ok) throw new Error(j.message);
        return j.data;
      })
      .then(setCases)
      .catch((e) => {
        if (!controller.signal.aborted) setCaseError(e.message);
      });
    return () => controller.abort();
  }, [reload, refreshVersion]);

  const d = data?.board === board && (!date || data.tradingDate === date) ? data : null;
  const selectedCase =
    cases?.source.release === d?.source.release
      ? cases?.cases.find(
          (c) => c.explanation.board === d?.board && c.explanation.tradingDate === d?.tradingDate
        )
      : undefined;

  async function copy() {
    if (!d) return;
    try {
      await navigator.clipboard.writeText(template(d, selectedCase?.verification.calculation));
      setCopied('Đã sao chép khung kiểm chứng.');
    } catch {
      setCopied('Chọn và sao chép nội dung bên dưới.');
    }
  }

  function download() {
    if (!d) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(d, null, 2)], { type: 'application/json' })
    );
    const a = document.createElement('a');
    a.href = url;
    a.download = `regime_${d.board}_${d.tradingDate}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const activeStyle = regimeStyles[d?.publishedRegime ?? 'UNCLASSIFIED'] ?? regimeStyles.UNCLASSIFIED;
  const totalSignals = d
    ? d.signals.supporting.length + d.signals.contradicting.length + d.signals.notSupporting.length
    : 0;

  return (
    <section
      aria-label="Giải thích và kiểm chứng Market Regime"
      className="space-y-5 overflow-x-hidden"
    >
      {/* HERO & ONBOARDING BANNER: Explain WHY this page exists and WHAT information it provides */}
      <div className="rounded-2xl border border-[#EAE0D5] bg-white overflow-hidden shadow-xs">
        <div className="bg-gradient-to-r from-[#7F1D1D] via-[#9E1A1E] to-[#B9262A] px-5 py-4 text-white">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex items-center justify-center w-8 h-8 rounded-xl bg-white/15 backdrop-blur-xs">
                <Sparkles className="w-4 h-4 text-amber-200" />
              </span>
              <div>
                <p className="text-[11px] uppercase tracking-wider font-semibold text-amber-200/90">
                  Minh bạch hóa thuật toán · Mở hộp đen phân loại thị trường
                </p>
                <h2 className="text-lg sm:text-xl font-bold tracking-tight">
                  Giải thích & Kiểm chứng Market Regime
                </h2>
              </div>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-medium text-white">
              <ShieldCheck className="w-3.5 h-3.5 text-amber-200" />
              Dữ liệu lịch sử đã xác nhận
            </span>
          </div>
          <p className="mt-2.5 text-xs sm:text-sm text-white/90 leading-relaxed max-w-4xl">
            Thay vì chỉ đưa ra một nhãn trạng thái như <em>Broad Rally</em> hay <em>Quiet</em>, trang này giúp bạn trả lời câu hỏi:{' '}
            <strong className="text-amber-100">
              “Tại sao phiên giao dịch này được gán nhãn đó, có tín hiệu nào đang đi ngược lại không, và các con số có khớp với dữ liệu cổ phiếu gốc không?”
            </strong>
          </p>
        </div>

        {/* 4 Key Value Pillars */}
        <div className="p-4 sm:p-5 bg-[#FBF8F4]/60 border-b border-[#EAE0D5]">
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3.5 flex gap-3 items-start">
              <div className="p-2 rounded-lg bg-red-50 text-[#9E1A1E] shrink-0">
                <Filter className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <p className="text-xs font-bold text-[#1E1110]">1. Giải phẫu Phễu 5 Quy tắc</p>
                <p className="mt-1 text-xs text-[#6B5653] leading-relaxed">
                  Hiển thị từng phép so sánh toán học theo thứ tự ưu tiên từ #1 đến #5 để biết vì sao nhãn này được chọn và nhãn kia bị loại.
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3.5 flex gap-3 items-start">
              <div className="p-2 rounded-lg bg-amber-50 text-amber-800 shrink-0">
                <Scale className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <p className="text-xs font-bold text-[#1E1110]">2. Cân đối Ủng hộ & Trái chiều</p>
                <p className="mt-1 text-xs text-[#6B5653] leading-relaxed">
                  Tách riêng các chỉ báo phụ trợ đang củng cố cho nhãn chính và các tín hiệu ngược chiều để tránh góc nhìn một chiều.
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3.5 flex gap-3 items-start">
              <div className="p-2 rounded-lg bg-emerald-50 text-emerald-800 shrink-0">
                <FileCheck2 className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <p className="text-xs font-bold text-[#1E1110]">3. Kiểm chứng Độc lập 3 Lớp</p>
                <p className="mt-1 text-xs text-[#6B5653] leading-relaxed">
                  Đối chiếu kết quả tái tính trực tiếp từ bảng cổ phiếu gốc, kiểm tra tính nhất quán quy tắc và xuất hồ sơ JSON/văn bản.
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-[#EAE0D5] bg-white p-3.5 flex gap-3 items-start">
              <div className="p-2 rounded-lg bg-sky-50 text-sky-800 shrink-0">
                <Compass className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <p className="text-xs font-bold text-[#1E1110]">4. 6 Hồ sơ Điển hình Thực tế</p>
                <p className="mt-1 text-xs text-[#6B5653] leading-relaxed">
                  Cung cấp 6 phiên giao dịch mẫu đại diện cho 6 trạng thái thị trường (trên 1.000 bản ghi) để bấm xem và đối chiếu ngay.
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* How to use strip */}
        <div className="px-5 py-3 bg-white flex flex-wrap items-center justify-between gap-2 text-xs text-[#6B5653]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 font-semibold text-[#9E1A1E]">
              <BookOpen className="w-3.5 h-3.5" /> Cách tra cứu:
            </span>
            <span>
              Chọn phạm vi và phiên ở phía trên (hoặc bấm vào <strong>Sáu phiên đại diện</strong> ở cuối trang). Trang này dùng đúng phiên xác nhận được chọn; ô trạng thái ở Tổng quan luôn dùng phiên xác nhận mới nhất.
            </span>
          </div>
          <span className="text-amber-900 font-medium">
            Điều kiện chính, xác nhận bổ trợ và tín hiệu trái chiều được tách riêng. Không đổi ngưỡng hoặc ép gán nhãn.
          </span>
        </div>
      </div>

      {error ? (
        <div role="alert" className="rounded-2xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-900 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-5 h-5 text-rose-600 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            className="rounded-lg bg-white border border-rose-300 px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
            onClick={() => setReload((v) => v + 1)}
          >
            Thử lại
          </button>
        </div>
      ) : !d ? (
        <div role="status" className="rounded-2xl border border-[#EAE0D5] bg-white p-8 text-center space-y-2">
          <div className="inline-flex items-center justify-center w-10 h-10 rounded-full bg-[#FBF8F4] text-[#9E1A1E] animate-pulse">
            <Eye className="w-5 h-5" />
          </div>
          <p className="text-sm font-medium text-[#1E1110]">
            Đang truy xuất bằng chứng của phiên xác nhận…
          </p>
          <p className="text-xs text-[#6B5653]">
            Hệ thống đang dựng cây điều kiện, tín hiệu xác nhận và cửa sổ lịch sử 30 phiên cho {board} {date ? `(${date})` : ''}.
          </p>
        </div>
      ) : (
        <>
          {/* PART 1: SESSION VERDICT SPOTLIGHT CARD */}
          <div className={`rounded-2xl border ${activeStyle.border} bg-white overflow-hidden shadow-xs`}>
            <div className={`px-5 py-4 ${activeStyle.softBg} border-b ${activeStyle.border}`}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-[#9E1A1E] px-3 py-1 text-xs font-bold text-white">
                    {d.board} · {d.tradingDate}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-full bg-white border border-[#EAE0D5] px-2.5 py-1 text-xs font-medium text-[#6B5653]">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                    Dữ liệu đã xác nhận
                  </span>
                  {selectedCase && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 border border-amber-300 px-2.5 py-1 text-xs font-semibold text-amber-900">
                      <Sparkles className="w-3.5 h-3.5" />
                      Hồ sơ kiểm chứng điển hình
                    </span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 font-bold ${activeStyle.badgeBg} ${activeStyle.badgeText}`}>
                    <span className={`w-2 h-2 rounded-full ${activeStyle.dot}`} />
                    Nhãn công bố: {names[d.publishedRegime] ?? d.publishedRegime}
                  </span>
                  <span className="inline-flex items-center gap-1 rounded-lg bg-white border border-[#EAE0D5] px-2.5 py-1 font-medium text-[#1E1110]">
                    Tính lại: <strong>{names[d.recomputedRegime] ?? d.recomputedRegime}</strong>
                  </span>
                </div>
              </div>

              <h3 className="mt-3 text-xl sm:text-2xl font-bold text-[#1E1110]">{d.title}</h3>
              <p className="mt-1 text-xs font-medium text-[#6B5653]">
                <strong>Ý nghĩa trạng thái:</strong> {regimeDescriptions[d.publishedRegime] ?? ''}
              </p>
            </div>

            <div className="p-5 space-y-4">
              {/* Executive Verdict Box */}
              <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-4">
                <div className="flex items-center justify-between flex-wrap gap-2 mb-1.5">
                  <span className="text-xs font-bold uppercase tracking-wider text-[#9E1A1E]">
                    Tóm tắt bằng chứng phân loại của phiên {d.tradingDate}
                  </span>
                  <span className="text-xs text-[#6B5653]">
                    Cơ sở quyết định:{' '}
                    <strong className="text-[#1E1110]">
                      {classificationReasonLabels[d.classificationReason] ?? d.classificationReason}
                    </strong>
                  </span>
                </div>
                <p className="text-sm text-[#1E1110] leading-relaxed font-medium">{d.summary}</p>
              </div>

              {/* Signal Balance Visual Strip */}
              <div className="rounded-xl border border-[#EAE0D5] bg-white p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs mb-2">
                  <span className="font-bold text-[#1E1110] flex items-center gap-1.5">
                    <Scale className="w-4 h-4 text-[#9E1A1E]" />
                    Cán cân tín hiệu xác nhận phụ trợ trong phiên
                  </span>
                  <div className="flex flex-wrap items-center gap-3">
                    <span className="inline-flex items-center gap-1 font-semibold text-emerald-800">
                      <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
                      Ủng hộ: {d.signals.supporting.length}
                    </span>
                    <span className="inline-flex items-center gap-1 font-semibold text-amber-800">
                      <span className="w-2.5 h-2.5 rounded-full bg-amber-500" />
                      Trái chiều: {d.signals.contradicting.length}
                    </span>
                    <span className="inline-flex items-center gap-1 text-[#6B5653]">
                      <span className="w-2.5 h-2.5 rounded-full bg-stone-300" />
                      Trung tính / Chưa ủng hộ: {d.signals.notSupporting.length + d.signals.unavailable.length}
                    </span>
                  </div>
                </div>
                {totalSignals > 0 && (
                  <div className="h-2.5 w-full rounded-full bg-stone-200 overflow-hidden flex">
                    {d.signals.supporting.length > 0 && (
                      <div
                        className="bg-emerald-500 h-full"
                        style={{ width: `${(d.signals.supporting.length / totalSignals) * 100}%` }}
                        title={`Ủng hộ: ${d.signals.supporting.length}`}
                      />
                    )}
                    {d.signals.contradicting.length > 0 && (
                      <div
                        className="bg-amber-500 h-full"
                        style={{ width: `${(d.signals.contradicting.length / totalSignals) * 100}%` }}
                        title={`Trái chiều: ${d.signals.contradicting.length}`}
                      />
                    )}
                  </div>
                )}
              </div>

              {!!d.signals.contradicting.length && (
                <div className="rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-sm text-amber-950 flex items-start gap-2.5">
                  <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-semibold">
                      Có {d.signals.contradicting.length} tín hiệu trái chiều. Không diễn giải nhãn như kết luận đồng thuận tuyệt đối.
                    </p>
                    <p className="text-xs text-amber-900 mt-0.5">
                      Nhãn chính thức vẫn hợp lệ theo bộ quy tắc ưu tiên, nhưng sự xuất hiện của tín hiệu trái chiều cho thấy độ đồng thuận nội tại của thị trường chưa trọn vẹn (xem chi tiết ở khung <em>Tín hiệu trái chiều</em> bên dưới).
                    </p>
                  </div>
                </div>
              )}

              {/* 6 Key Input Metrics Grid */}
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-[#6B5653]">
                    Các chỉ số đầu vào cốt lõi của phiên {d.tradingDate}
                  </h4>
                  <p className="text-xs text-[#6B5653]">{d.benchmark.caveat}</p>
                </div>
                <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
                  {[
                    [
                      'Benchmark Return (%)',
                      d.benchmark.returnPct,
                      `Biến động chỉ số chuẩn (${d.benchmark.symbol})`,
                    ],
                    [
                      'Net Breadth (%)',
                      d.values.net_breadth_pct,
                      '(Số mã tăng − Số mã giảm) / Tổng mã hợp lệ',
                    ],
                    [
                      'Median Return (%)',
                      d.values.median_return_pct,
                      'Lợi suất của cổ phiếu nằm chính giữa phân phối',
                    ],
                    [
                      'Equal-Weighted Return (%)',
                      d.benchmark.ewReturnPct,
                      'Lợi suất bình quân gia quyền đều toàn bộ mã',
                    ],
                    [
                      'Benchmark − EW (điểm %)',
                      d.benchmark.gapPercentagePoints,
                      'Độ lệch giữa chỉ số vốn hóa và bình quân đều',
                    ],
                  ].map(([label, value, hint]) => {
                    const num = value as number | null;
                    const colorClass =
                      num == null
                        ? 'text-[#1E1110]'
                        : num > 0
                        ? 'text-emerald-700'
                        : num < 0
                        ? 'text-rose-700'
                        : 'text-[#1E1110]';
                    return (
                      <div
                        key={String(label)}
                        className="rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3.5 flex flex-col justify-between"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <p className="text-xs font-semibold text-[#6B5653]">{label}</p>
                          {num != null && num > 0 ? (
                            <TrendingUp className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                          ) : num != null && num < 0 ? (
                            <TrendingDown className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                          ) : null}
                        </div>
                        <p className={`mt-1.5 text-lg font-mono font-bold ${colorClass}`}>
                          {fmt(num)}
                        </p>
                        <p className="mt-1 text-[11px] text-[#6B5653]/90">{hint}</p>
                      </div>
                    );
                  })}
                  <div className="rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3.5 flex flex-col justify-between">
                    <p className="text-xs font-semibold text-[#6B5653]">Benchmark / phạm vi chỉ báo</p>
                    <p className="mt-1.5 text-sm font-bold text-[#1E1110]">
                      {d.benchmark.symbol} ({d.benchmark.board}) / {d.benchmark.indicatorScope}
                    </p>
                    <p className="mt-1 text-[11px] text-[#6B5653]/90">
                      {d.board === 'ALL'
                        ? 'VN-Index (HOSE) dùng làm tham chiếu cho rổ cổ phiếu 3 sàn'
                        : 'Chỉ số và độ rộng cùng phạm vi sàn'}
                    </p>
                  </div>
                </div>
              </div>

              {/* Quiet 3-Dimension Diagnostic Panel */}
              {d.publishedRegime === 'QUIET' && (
                <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-4">
                  <p className="text-xs font-bold uppercase tracking-wider text-sky-900 mb-2">
                     Giải thích 3 chiều của trạng thái Quiet (Tránh hiểu lầm “Quiet = Giá đi ngang”)
                  </p>
                  <p className="text-xs text-sky-900/90 mb-3">
                    Nhãn <strong>Quiet</strong> phản ánh biên độ dao động và thanh khoản thấp tương đối so với lịch sử 60 phiên, nhưng <strong>hướng thị trường</strong> trong phiên vẫn có thể nghiêng về chiều tăng hoặc giảm nhẹ:
                  </p>
                  <div className="grid gap-3 sm:grid-cols-3">
                    {[
                      ['Biến động', d.quietDimensions.volatility],
                      ['Thanh khoản', d.quietDimensions.liquidity],
                      ['Hướng thị trường', d.quietDimensions.direction],
                    ].map(([label, value]) => (
                      <p
                        key={label}
                        className="rounded-lg border border-sky-200 bg-white p-3 text-sm text-[#1E1110] shadow-2xs"
                      >
                        {label}: <strong className="text-sky-950">{direction[value] ?? value}</strong>
                      </p>
                    ))}
                  </div>
                </div>
              )}

              {/* Export & Copy Actions */}
              <div className="pt-2 border-t border-[#EAE0D5] flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-[#6B5653]">
                  Bạn có thể xuất toàn bộ cây bằng chứng của phiên <strong>{d.board} · {d.tradingDate}</strong> để lưu trữ hoặc đưa vào báo cáo phân tích:
                </p>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => void copy()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#9E1A1E] hover:bg-[#7F1D1D] px-3.5 py-2 text-xs sm:text-sm font-semibold text-white transition-colors cursor-pointer"
                  >
                    <Copy className="w-3.5 h-3.5" />
                    Sao chép khung kiểm chứng
                  </button>
                  <button
                    onClick={download}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#EAE0D5] bg-white hover:bg-[#FBF8F4] px-3.5 py-2 text-xs sm:text-sm font-semibold text-[#1E1110] transition-colors cursor-pointer"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Tải bằng chứng JSON
                  </button>
                </div>
              </div>

              {copied && (
                <div className="mt-2 rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3">
                  <p role="status" className="text-xs font-semibold text-[#9E1A1E]">
                    {copied}
                  </p>
                  <textarea
                    aria-label="Khung kiểm chứng"
                    readOnly
                    value={template(d, selectedCase?.verification.calculation)}
                    className="mt-2 h-40 w-full rounded-lg border border-[#EAE0D5] bg-white p-2.5 font-mono text-xs text-[#1E1110]"
                  />
                </div>
              )}
            </div>
          </div>

          {/* PART 2: 5-STEP PRIORITY WATERFALL & RULE TREE EXPLORER */}
          <div className="rounded-2xl border border-[#EAE0D5] bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2">
                  <GitBranch className="w-4 h-4 text-[#9E1A1E]" />
                  <h3 className="font-bold text-base sm:text-lg text-[#1E1110]">
                    Điều kiện phân loại chính · thứ tự ưu tiên thực tế
                  </h3>
                </div>
                <p className="mt-1 text-xs sm:text-sm text-[#6B5653]">
                  Thuật toán kiểm tra lần lượt từ Ưu tiên #1 đến #5. <strong>Quy tắc nào thỏa mãn (`TRUE`) đầu tiên sẽ quyết định nhãn của phiên.</strong> Nếu cả 5 quy tắc đều trả về `FALSE`, phiên được giữ là `UNCLASSIFIED`.
                </p>
              </div>
              <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] px-3.5 py-2 text-xs text-[#1E1110]">
                Chất lượng: <strong className={d.quality.pass ? 'text-emerald-700' : 'text-rose-700'}>{d.quality.pass ? 'Đạt' : 'Chưa đạt'}</strong> · coverage{' '}
                <strong>{fmt(d.quality.coveragePct)}%</strong> / tối thiểu {d.quality.minimumCoveragePct}% ·{' '}
                <strong>{fmt(d.quality.validStocks)}</strong> mã hợp lệ.
              </div>
            </div>

            {/* Visual 5-Step Priority Funnel Strip */}
            <div className="rounded-xl bg-[#FBF8F4] border border-[#EAE0D5] p-3.5">
              <p className="text-[11px] font-bold uppercase tracking-wider text-[#6B5653] mb-2.5">
                Sơ đồ đường đi của quyết định phân loại trong phiên {d.tradingDate}:
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
                {d.rules.map((r) => {
                  const isSelected = d.selectedRule === r.regime;
                  const stats = countLeafStats(r);
                  return (
                    <div
                      key={r.regime}
                      className={`rounded-lg border p-2.5 text-xs flex flex-col justify-between ${
                        isSelected
                          ? 'border-emerald-400 bg-emerald-50 text-emerald-950 ring-2 ring-emerald-500/20'
                          : r.state === 'TRUE'
                          ? 'border-amber-300 bg-amber-50/60 text-amber-900'
                          : 'border-[#EAE0D5] bg-white text-[#6B5653]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-mono text-[11px] font-bold">#{r.priority}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                            isSelected
                              ? 'bg-emerald-600 text-white'
                              : r.state === 'TRUE'
                              ? 'bg-amber-200 text-amber-900'
                              : 'bg-stone-100 text-stone-600'
                          }`}
                        >
                          {isSelected ? 'ĐƯỢC CHỌN' : r.state}
                        </span>
                      </div>
                      <p className="mt-1.5 font-bold text-[#1E1110] truncate">{names[r.regime]}</p>
                      <p className="mt-0.5 text-[11px] text-[#6B5653]">
                        {stats.passed}/{stats.total} điều kiện nhánh đạt
                      </p>
                    </div>
                  );
                })}
                <div
                  className={`rounded-lg border p-2.5 text-xs flex flex-col justify-between ${
                    d.publishedRegime === 'UNCLASSIFIED'
                      ? 'border-stone-400 bg-stone-200/70 text-stone-900 ring-2 ring-stone-400/30'
                      : 'border-dashed border-[#EAE0D5] bg-white/60 text-[#6B5653]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-1">
                    <span className="font-mono text-[11px] font-bold">Dự phòng</span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                        d.publishedRegime === 'UNCLASSIFIED'
                          ? 'bg-stone-800 text-white'
                          : 'bg-stone-100 text-stone-500'
                      }`}
                    >
                      {d.publishedRegime === 'UNCLASSIFIED' ? 'ĐƯỢC CHỌN' : 'BỎ QUA'}
                    </span>
                  </div>
                  <p className="mt-1.5 font-bold text-[#1E1110] truncate">UNCLASSIFIED</p>
                  <p className="mt-0.5 text-[11px] text-[#6B5653]">Khi #1–#5 đều FALSE</p>
                </div>
              </div>
            </div>

            {/* Detailed Expandable Rule Trees */}
            <div className="space-y-2.5">
              {d.rules.map((r) => {
                const isSelected = d.selectedRule === r.regime;
                const stats = countLeafStats(r);
                return (
                  <details
                    key={`${d.board}:${d.tradingDate}:${r.regime}`}
                    open={isSelected || d.publishedRegime === 'UNCLASSIFIED'}
                    className={`rounded-xl border p-3.5 transition-colors ${
                      isSelected
                        ? 'border-emerald-300 bg-emerald-50/20'
                        : 'border-[#EAE0D5] bg-white'
                    }`}
                  >
                    <summary className="cursor-pointer text-sm font-semibold flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex items-center justify-center w-6 h-6 rounded-full bg-[#FBF8F4] border border-[#EAE0D5] text-xs font-mono font-bold text-[#9E1A1E]">
                          {r.priority}
                        </span>
                        <span className="text-[#1E1110]">
                          {r.priority}. {names[r.regime]} · {r.state}
                          {isSelected ? ' · Nhãn đã công bố' : ''}
                        </span>
                        <span className="text-xs font-normal text-[#6B5653] hidden md:inline">
                          — {regimeSubtitles[r.regime]}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-normal text-[#6B5653]">
                          ({stats.passed}/{stats.total} điều kiện con thỏa mãn)
                        </span>
                        <span
                          className={`rounded-md px-2 py-0.5 text-xs font-bold ${
                            isSelected
                              ? 'bg-emerald-600 text-white'
                              : r.state === 'TRUE'
                              ? 'bg-emerald-100 text-emerald-800'
                              : r.state === 'FALSE'
                              ? 'bg-rose-50 text-rose-800 border border-rose-200'
                              : 'bg-amber-50 text-amber-900'
                          }`}
                        >
                          {isSelected ? 'KÍCH HOẠT NHÃN' : r.state}
                        </span>
                      </div>
                    </summary>
                    <div className="mt-3 pt-3 border-t border-[#EAE0D5]">
                      <p className="text-xs text-[#6B5653] mb-2">
                        <strong>Mục tiêu kiểm tra của quy tắc {names[r.regime]}:</strong>{' '}
                        {regimeDescriptions[r.regime]}
                      </p>
                      <Condition node={r} />
                    </div>
                  </details>
                );
              })}
            </div>
          </div>

          {/* PART 3: SUPPORTING VS CONTRADICTING SIGNALS */}
          <div className="space-y-3">
            <div className="px-1">
              <h3 className="text-base font-bold text-[#1E1110] flex items-center gap-2">
                <Scale className="w-4 h-4 text-[#9E1A1E]" />
                Đối chiếu Tín hiệu Phụ trợ: Xác nhận Ủng hộ vs. Cảnh báo Trái chiều
              </h3>
              <p className="text-xs sm:text-sm text-[#6B5653] mt-0.5">
                Sau khi quy tắc chính chọn ra nhãn, hệ thống kiểm tra tiếp các chỉ báo dòng tiền & xu hướng ngắn hạn (GTGD nhóm tăng/giảm, A/D Ratio, Net Breadth MA5, A/D Line 5 phiên) để đánh giá mức độ đồng thuận nội tại.
              </p>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              {[
                {
                  title: 'Tín hiệu xác nhận ủng hộ',
                  subtitle: 'Các chỉ báo phụ trợ vận động cùng chiều, củng cố thêm độ tin cậy cho nhãn đã gán',
                  items: d.signals.supporting,
                  contrary: false,
                  headerClass: 'bg-emerald-50/70 border-emerald-200 text-emerald-950',
                  badgeClass: 'bg-emerald-100 text-emerald-800',
                },
                {
                  title: 'Tín hiệu trái chiều',
                  subtitle: 'Các chỉ báo phụ trợ phát tín hiệu lệch pha hoặc ngược hướng với nhãn chính — cần lưu ý khi giải thích',
                  items: d.signals.contradicting,
                  contrary: true,
                  headerClass: 'bg-amber-50/80 border-amber-200 text-amber-950',
                  badgeClass: 'bg-amber-100 text-amber-900',
                },
              ].map((group) => (
                <div
                  key={group.title}
                  className="rounded-2xl border border-[#EAE0D5] bg-white overflow-hidden flex flex-col"
                >
                  <div className={`px-5 py-3.5 border-b ${group.headerClass} flex items-center justify-between gap-2`}>
                    <div>
                      <h3 className="font-bold text-sm sm:text-base">{group.title}</h3>
                      <p className="text-xs opacity-85 mt-0.5">{group.subtitle}</p>
                    </div>
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-bold shrink-0 ${group.badgeClass}`}>
                      {group.items.length} tín hiệu
                    </span>
                  </div>
                  <div className="p-4 flex-1">
                    {group.items.length ? (
                      group.items.map((n, i) => <Condition key={i} node={n} contrary={group.contrary} />)
                    ) : (
                      <div className="rounded-xl bg-[#FBF8F4] border border-dashed border-[#EAE0D5] p-4 text-sm text-[#6B5653]">
                        Không có tín hiệu thuộc nhóm này; không suy ra xác suất đúng.
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <details className="rounded-2xl border border-[#EAE0D5] bg-white p-4">
              <summary className="cursor-pointer font-semibold text-sm text-[#1E1110] flex flex-wrap items-center justify-between gap-2">
                <span>
                  Xác nhận chưa ủng hộ hoặc chưa đánh giá được ({d.signals.notSupporting.length + d.signals.unavailable.length} chỉ báo)
                </span>
                <span className="text-xs font-normal text-[#6B5653]">
                  Bấm để xem các chỉ báo trung tính (không ủng hộ nhưng cũng không phản bác nhãn chính)
                </span>
              </summary>
              <p className="mt-2 text-xs sm:text-sm text-[#6B5653]">
                FALSE của một xác nhận không tự động là tín hiệu trái chiều.
              </p>
              <div className="mt-2">
                {[...d.signals.notSupporting, ...d.signals.unavailable].map((n, i) => (
                  <Condition key={i} node={n} />
                ))}
              </div>
            </details>
          </div>

          {/* PART 4: 30-SESSION HISTORICAL CONTEXT CHARTS */}
          <div className="space-y-3">
            <div className="px-1">
              <h3 className="text-base font-bold text-[#1E1110] flex items-center gap-2">
                <Layers className="w-4 h-4 text-[#9E1A1E]" />
                Bối cảnh 30 Phiên Kết thúc Tại Phiên {d.tradingDate} (Không rò rỉ dữ liệu tương lai)
              </h3>
              <p className="text-xs sm:text-sm text-[#6B5653] mt-0.5">
                Hai biểu đồ dưới đây chỉ cắt dữ liệu lịch sử tính đến đúng ngày <strong>{d.tradingDate}</strong> để bạn đặt phiên đang xem vào bối cảnh xu hướng lợi suất và thanh khoản 30 phiên liền trước.
              </p>
            </div>

            <div className="grid gap-4 lg:grid-cols-2">
              <div className="rounded-2xl border border-[#EAE0D5] bg-white p-4">
                <div className="mb-2">
                  <h3 className="font-semibold text-sm sm:text-base text-[#1E1110]">
                    Benchmark Return và EW Return · cùng phiên
                  </h3>
                  <p className="text-xs text-[#6B5653]">
                    Giúp nhận diện hiện tượng “xanh vỏ đỏ lòng” khi chỉ số chuẩn ({d.benchmark.symbol}) lệch xa lợi suất bình quân đều (EW Return).
                  </p>
                </div>
                <EqualWeightVsIndexChart
                  indexLabel={d.benchmark.symbol}
                  data={d.chart
                    .filter((p) => p.benchmarkReturnPct != null && p.ewReturnPct != null)
                    .map((p) => ({
                      date: p.date,
                      vnIndexReturnPct: p.benchmarkReturnPct!,
                      equalWeightReturnPct: p.ewReturnPct!,
                    }))}
                  isLoading={false}
                />
              </div>

              <div className="rounded-2xl border border-[#EAE0D5] bg-white p-4">
                <div className="mb-2">
                  <h3 className="font-semibold text-sm sm:text-base text-[#1E1110]">
                    Thanh khoản và Net Breadth
                  </h3>
                  <p className="text-xs text-[#6B5653]">
                    Đặt giá trị giao dịch (tỷ đồng) cạnh độ rộng thị trường (%) để kiểm tra dòng tiền có thực sự đồng hành cùng độ lan tỏa hay không.
                  </p>
                </div>
                <LiquidityVsBreadthChart
                  data={d.chart
                    .filter((p) => p.tradingValueBillion != null && p.netBreadthPct != null)
                    .map((p) => ({
                      date: p.date,
                      tradingValueBillion: p.tradingValueBillion!,
                      netBreadth: p.netBreadthPct!,
                    }))}
                  isLoading={false}
                />
              </div>
            </div>
          </div>

          {/* PART 5: 3-TIER VERIFICATION CONCLUSION */}
          <div className="rounded-2xl border border-[#EAE0D5] bg-white p-5 space-y-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-[#9E1A1E]" />
              <h3 className="font-bold text-base sm:text-lg text-[#1E1110]">
                Kết luận kiểm chứng · ba tiêu chí riêng
              </h3>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3.5">
                <p className="text-xs font-bold text-[#6B5653] uppercase">1. Phép tính độc lập</p>
                <p className="mt-1 text-sm font-bold text-[#1E1110]">
                  {selectedCase?.verification.calculation ?? 'Chưa chạy bộ kiểm chứng độc lập cho phiên này'}
                </p>
                <p className="mt-1 text-xs text-[#6B5653]">
                  Tái tính toàn bộ chỉ báo, phân vị Q25/Q75 và MA20 trực tiếp từ bảng dữ liệu cổ phiếu gốc.
                </p>
              </div>

              <div className="rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3.5">
                <p className="text-xs font-bold text-[#6B5653] uppercase">2. Nhất quán quy tắc</p>
                <p className="mt-1 text-sm font-bold text-emerald-800">{d.validation.ruleConsistency}</p>
                <p className="mt-1 text-xs text-[#6B5653]">
                  Đối chiếu nhãn công bố trong CSV với kết quả chạy lại cây quy tắc phân loại.
                </p>
              </div>

              <div className="rounded-xl border border-[#EAE0D5] bg-[#FBF8F4] p-3.5">
                <p className="text-xs font-bold text-[#6B5653] uppercase">3. Diễn giải tài chính</p>
                <p className="mt-1 text-sm font-bold text-amber-900">Có giới hạn ({d.validation.financialInterpretation})</p>
                <p className="mt-1 text-xs text-[#6B5653]">
                  Mô tả thống kê trạng thái trong phiên, không thay thế phân tích định giá hay dự báo xu hướng.
                </p>
              </div>
            </div>

            <p className="text-xs sm:text-sm text-[#6B5653]">
              Phép tính độc lập: {selectedCase?.verification.calculation ?? 'Chưa chạy bộ kiểm chứng độc lập cho phiên này'}. Nhất quán quy tắc: {d.validation.ruleConsistency}. Diễn giải tài chính: có giới hạn.
            </p>
            <p className="rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs sm:text-sm text-amber-900">
              {d.validation.note}
            </p>
          </div>

          <details className="rounded-2xl border border-[#EAE0D5] bg-white p-4">
            <summary className="cursor-pointer font-semibold text-sm text-[#1E1110]">
              Nguồn, phiên bản và cấu hình
            </summary>
            <p className="mt-2 break-all text-xs text-[#6B5653]">{d.source.file}</p>
            <p className="text-xs text-[#6B5653]">{d.source.configuration}</p>
            <pre className="mt-2 overflow-auto rounded-lg bg-[#FBF8F4] border border-[#EAE0D5] p-3 text-xs">
              {JSON.stringify(d.config, null, 2)}
            </pre>
          </details>
        </>
      )}

      {/* PART 6: 6 VERIFIED ARCHETYPE CASE STUDIES & CONTRADICTION STATISTICS */}
      <div className="rounded-2xl border border-[#EAE0D5] bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Compass className="w-5 h-5 text-[#9E1A1E]" />
              <h3 className="font-bold text-base sm:text-lg text-[#1E1110]">
                Sáu phiên đại diện đã kiểm chứng
              </h3>
            </div>
            <p className="mt-1 text-xs sm:text-sm text-[#6B5653]">
              Bấm vào bất kỳ thẻ nào bên dưới để nạp ngay phiên giao dịch mẫu tương ứng lên phần giải thích chi tiết phía trên. Đây là 6 hồ sơ thực tế đại diện cho đủ 6 trạng thái thị trường.
            </p>
          </div>
        </div>

        {caseError ? (
          <p role="alert" className="rounded-xl bg-rose-50 p-4 text-sm text-rose-900">
            {caseError}
          </p>
        ) : !cases ? (
          <p role="status" className="text-sm text-[#6B5653]">
            Đang kiểm tra sáu trường hợp từ dữ liệu xác nhận…
          </p>
        ) : (
          <>
            <p className="text-xs sm:text-sm text-[#6B5653] bg-[#FBF8F4] border border-[#EAE0D5] rounded-xl p-3">
              <strong>{cases.publishedSessionsVerified}</strong> bản ghi đã đối chiếu quy tắc. Ưu tiên giữ trường hợp có tín hiệu trái chiều; không chọn ngẫu nhiên.
            </p>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {cases.cases.map((item) => {
                const st = regimeStyles[item.id] ?? regimeStyles.UNCLASSIFIED;
                const isCurrent =
                  d?.board === item.explanation.board &&
                  d?.tradingDate === item.explanation.tradingDate;
                return (
                  <button
                    key={item.id}
                    onClick={() =>
                      onSessionChange(item.explanation.board, item.explanation.tradingDate)
                    }
                    className={`rounded-xl border p-4 text-left text-sm transition-all cursor-pointer flex flex-col justify-between ${
                      isCurrent
                        ? `${st.border} ${st.softBg} ring-2 ring-[#9E1A1E]`
                        : 'border-[#EAE0D5] bg-white hover:bg-[#FBF8F4] hover:border-[#D8C8B8]'
                    }`}
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <strong className="text-base text-[#1E1110]">{names[item.id]}</strong>
                        <span
                          className={`rounded-md border px-2 py-0.5 text-xs font-bold ${st.badgeBg} ${st.badgeText}`}
                        >
                          {item.explanation.board} · {item.explanation.tradingDate}
                        </span>
                      </div>
                      <p className="mt-1 text-xs font-medium text-[#6B5653]">
                        {regimeSubtitles[item.id]}
                      </p>
                      <p className="mt-2 text-xs text-[#1E1110] line-clamp-2 leading-relaxed">
                        {item.explanation.shortSummary}
                      </p>
                    </div>

                    <div className="mt-3 pt-2.5 border-t border-[#EAE0D5]/80 flex items-center justify-between gap-2 text-xs">
                      <span className="text-[#6B5653]">
                        Phép tính <strong>{item.verification.calculation}</strong> · quy tắc{' '}
                        <strong>{item.verification.ruleConsistency}</strong>
                      </span>
                      <span className="inline-flex items-center gap-1 font-semibold text-[#9E1A1E]">
                        {isCurrent ? 'Đang xem' : 'Xem hồ sơ'}
                        <ArrowRight className="w-3.5 h-3.5" />
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="pt-3 border-t border-[#EAE0D5]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="font-bold text-sm sm:text-base text-[#1E1110]">
                    Tần suất tín hiệu trái chiều · không phải xác suất đúng
                  </h4>
                  <p className="text-xs text-[#6B5653] mt-0.5">
                    Thống kê trên toàn bộ 1.000 bản ghi lịch sử (250 phiên × 4 phạm vi) cho thấy tỷ lệ các phiên dù đã khớp quy tắc chính nhưng vẫn xuất hiện ít nhất 1 chỉ báo phụ trợ đi ngược chiều:
                  </p>
                </div>
              </div>

              <div className="mt-3 overflow-x-auto rounded-xl border border-[#EAE0D5]">
                <table className="w-full text-left text-sm">
                  <thead className="bg-[#FBF8F4] text-xs uppercase text-[#6B5653] border-b border-[#EAE0D5]">
                    <tr>
                      <th className="py-2.5 px-3">Nhãn</th>
                      <th className="py-2.5 px-3">Số nhãn</th>
                      <th className="py-2.5 px-3">Có trái chiều</th>
                      <th className="py-2.5 px-3">Tỷ lệ</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#EAE0D5]">
                    {cases.contradictionStatistics.map((r) => {
                      const pct = r.sharePct ?? 0;
                      return (
                        <tr key={r.regime} className="hover:bg-[#FBF8F4]/50">
                          <td className="py-2.5 px-3 font-semibold text-[#1E1110]">
                            {names[r.regime]}
                          </td>
                          <td className="py-2.5 px-3 font-mono">{r.total}</td>
                          <td className="py-2.5 px-3 font-mono">{r.withContradictions}</td>
                          <td className="py-2.5 px-3">
                            <div className="flex items-center gap-2">
                              <span className="font-mono font-semibold w-14">
                                {fmt(r.sharePct)}%
                              </span>
                              <div className="hidden sm:block h-2 w-24 rounded-full bg-stone-200 overflow-hidden">
                                <div
                                  className="h-full bg-amber-500 rounded-full"
                                  style={{ width: `${Math.min(100, Math.max(0, pct))}%` }}
                                />
                              </div>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              <p className="mt-3 rounded-xl bg-amber-50 border border-amber-200 p-3 text-xs sm:text-sm text-amber-900 flex items-start gap-2">
                <Info className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
                <span>{cases.limitation}</span>
              </p>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
