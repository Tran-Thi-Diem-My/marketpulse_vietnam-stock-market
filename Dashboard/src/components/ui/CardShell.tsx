import React, { useEffect, useRef, useState } from 'react';
import { Database, Info } from 'lucide-react';

interface CardShellProps {
  title: string;
  infoText?: string;
  headerRight?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}

export const CardShell: React.FC<CardShellProps> = ({
  title,
  infoText,
  headerRight,
  children,
  className = '',
  bodyClassName = '',
}) => {
  const [infoOpen, setInfoOpen] = useState(false);
  const popoverRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!infoOpen) return;
    const handleClickOutside = (event: MouseEvent) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target as Node)) {
        setInfoOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [infoOpen]);

  return (
    <section
      className={`bg-white border border-[#EAE0D5] rounded-2xl p-4 sm:p-5 transition-colors duration-200 hover:border-[#DFC9B8] flex flex-col ${className}`}
    >
      <div className="flex items-center justify-between gap-3 mb-3">
        <div className="flex items-center gap-1.5 min-w-0 relative" ref={popoverRef}>
          <h2 className="text-[15px] font-bold text-[#7F1D1D] tracking-tight truncate">
            {title}
          </h2>
          {infoText && (
            <>
              <button
                type="button"
                onClick={() => setInfoOpen((prev) => !prev)}
                aria-label={`Thông tin về ${title}`}
                aria-expanded={infoOpen}
                className="text-[#A8928D] hover:text-[#9E1A1E] transition-colors p-0.5 rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#B9262A]"
              >
                <Info className="w-4 h-4" />
              </button>
              {infoOpen && (
                <div
                  role="dialog"
                  className="absolute left-0 top-7 z-30 w-72 bg-[#2A1817] text-[#FBF8F4] text-xs leading-relaxed rounded-xl p-3 shadow-lg border border-[#4D2E2B]"
                >
                  <p className="font-semibold text-[#F6D365] mb-1">{title}</p>
                  <p>{infoText}</p>
                </div>
              )}
            </>
          )}
        </div>
        {headerRight && <div className="shrink-0">{headerRight}</div>}
      </div>
      <div className={`flex-1 flex flex-col ${bodyClassName}`}>{children}</div>
    </section>
  );
};

interface EmptyDataStateProps {
  label?: string;
  hint?: string;
  compact?: boolean;
  actionLabel?: string;
  onAction?: () => void;
}

export const EmptyDataState: React.FC<EmptyDataStateProps> = ({
  label = 'Chưa có dữ liệu',
  hint = 'Chưa kết nối nguồn dữ liệu thị trường thực tế',
  compact = false,
  actionLabel,
  onAction,
}) => {
  return (
    <div
      className={`w-full h-full flex flex-col items-center justify-center text-center rounded-xl bg-[#FBF8F4]/80 border border-dashed border-[#E6D9CC] ${
        compact ? 'py-5 px-3 min-h-[120px]' : 'py-8 px-4 min-h-[175px]'
      }`}
    >
      <div className="w-8 h-8 rounded-lg bg-[#FDF1F0] border border-[#F3D2CE] flex items-center justify-center text-[#B9262A] mb-2">
        <Database className="w-4 h-4" />
      </div>
      <p className="text-sm font-semibold text-[#5E403D]">{label}</p>
      {!compact && <p className="text-xs text-[#8E7773] mt-1 max-w-[260px]">{hint}</p>}
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-3 px-3 py-1.5 text-xs font-semibold text-[#9E1A1E] bg-[#FDF1F0] hover:bg-[#FADBD8] border border-[#F2C7C2] rounded-lg transition-colors whitespace-nowrap"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
};

export const ChartSkeleton: React.FC<{ heightClass?: string }> = ({
  heightClass = 'h-[190px]',
}) => (
  <div
    className={`w-full ${heightClass} rounded-xl bg-[#F6EFE7]/70 animate-pulse border border-[#EFE6DC]`}
  />
);
