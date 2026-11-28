import { useRef } from 'react';
import { ChartNoAxesCombined, Check, ShieldCheck } from 'lucide-react';

export type AnalyticsChannel = 'verified' | 'provisional';

const CHANNELS = [
  {
    id: 'verified', title: 'Verified Analytics', subtitle: 'Dữ liệu đã kiểm định', icon: ShieldCheck,
    details: ['Đáp ứng quality gate', 'Chuỗi lịch sử chính thức', 'Market Regime theo phiên xác nhận', 'Đầu vào chính thức cho phân tích'],
  },
  {
    id: 'provisional', title: 'Provisional Analytics', subtitle: 'Dữ liệu phân tích sơ bộ', icon: ChartNoAxesCombined,
    details: ['Cập nhật theo phiên mới', 'Tính trên tập quan sát hợp lệ', 'Công khai coverage và missingness', 'Không thay thế lịch sử chính thức'],
  },
] as const;

export function AnalyticsChannelTabs({ value, onChange }: {
  value: AnalyticsChannel;
  onChange: (value: AnalyticsChannel) => void;
}) {
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  return (
    <div role="tablist" aria-label="Luồng dữ liệu phân tích" className="mb-5 grid grid-cols-2 gap-3 sm:gap-4">
      {CHANNELS.map((channel, index) => {
        const selected = value === channel.id;
        const Icon = channel.icon;
        const verified = channel.id === 'verified';
        return (
          <button
            key={channel.id}
            ref={element => { buttons.current[index] = element; }}
            type="button"
            role="tab"
            id={`analytics-tab-${channel.id}`}
            aria-controls={`analytics-panel-${channel.id}`}
            aria-selected={selected}
            aria-label={channel.title}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(channel.id)}
            onKeyDown={event => {
              const next = event.key === 'Home' ? 0 : event.key === 'End' ? 1
                : event.key === 'ArrowLeft' || event.key === 'ArrowRight' ? 1 - index : null;
              if (next === null) return;
              event.preventDefault();
              onChange(CHANNELS[next].id);
              buttons.current[next]?.focus();
            }}
            className={`min-w-0 rounded-2xl border p-3 text-left transition-colors sm:p-5 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#9E1A1E] ${
              selected
                ? verified ? 'border-emerald-600 bg-emerald-50/40 ring-1 ring-emerald-600' : 'border-amber-600 bg-amber-50/50 ring-1 ring-amber-600'
                : 'border-[#E4E1DC] bg-white hover:border-[#BAADA0] hover:bg-[#FFFCF8]'
            }`}
          >
            <span className="mb-3 flex items-center justify-between gap-2">
              <Icon aria-hidden="true" className={`h-6 w-6 shrink-0 ${verified ? 'text-emerald-700' : 'text-amber-800'}`} />
              <span className={`flex h-6 w-6 items-center justify-center rounded-full ${selected ? verified ? 'bg-emerald-100 text-emerald-700' : 'bg-amber-100 text-amber-800' : 'invisible'}`}>
                <Check aria-hidden="true" className="h-4 w-4" />
              </span>
            </span>
            <span className="block text-sm font-semibold leading-snug text-[#231F1C] sm:text-lg">{channel.title}</span>
            <span className="mt-1.5 block text-xs leading-relaxed text-[#73706C] sm:text-sm">{channel.subtitle}</span>
            <span className="mt-4 hidden space-y-2 border-t border-[#E7E3DD] pt-4 text-sm leading-relaxed text-[#3D3731] sm:block">
              {channel.details.map(detail => <span key={detail} className="block">{detail}</span>)}
            </span>
          </button>
        );
      })}
    </div>
  );
}
