import { useId } from 'react';

export const newsPalette = (category: string) => category === 'Cổ phiếu'
  ? { label: 'DOANH NGHIỆP & CỔ PHIẾU', badge: 'bg-rose-50 text-rose-800 border-rose-100', dot: 'bg-rose-500', from: '#7f1d1d', to: '#c65a5b', accent: '#ffe4d0' }
  : category === 'Vĩ mô'
    ? { label: 'KINH TẾ & CHÍNH SÁCH', badge: 'bg-amber-50 text-amber-800 border-amber-100', dot: 'bg-amber-500', from: '#78350f', to: '#b77935', accent: '#fef3c7' }
    : { label: 'NHỊP CHUYỂN ĐỘNG THỊ TRƯỜNG', badge: 'bg-red-50 text-red-800 border-red-100', dot: 'bg-red-500', from: '#651a22', to: '#a8444a', accent: '#ffe8ac' };

/** Original topic illustration. Decorative geometry never represents market observations. */
export function NewsArtwork({ category, className = '' }: { category: string; className?: string }) {
  const id = useId().replace(/:/g, '');
  const color = newsPalette(category);
  return <div className={`relative overflow-hidden ${className}`}>
    <svg role="img" aria-label={`Ảnh minh họa chủ đề ${category}`} viewBox="0 0 800 440" preserveAspectRatio="xMidYMid slice" className="absolute inset-0 h-full w-full">
      <defs>
        <linearGradient id={id} x1="0" y1="1" x2="1" y2="0"><stop stopColor={color.from} /><stop offset="1" stopColor={color.to} /></linearGradient>
        <pattern id={`${id}-grid`} width="45" height="45" patternUnits="userSpaceOnUse"><path d="M45 0H0V45" fill="none" stroke="white" strokeOpacity=".07" /></pattern>
      </defs>
      <rect width="800" height="440" fill={`url(#${id})`} /><rect width="800" height="440" fill={`url(#${id}-grid)`} />
      <circle cx="655" cy="65" r="230" fill={color.accent} opacity=".08" /><circle cx="655" cy="65" r="175" fill="none" stroke={color.accent} strokeOpacity=".2" />
      <circle cx="90" cy="410" r="200" fill={color.accent} opacity=".06" />
      {category === 'Vĩ mô' ? <g transform="translate(250 60)" stroke={color.accent}>
        <circle cx="150" cy="145" r="116" fill="white" fillOpacity=".05" strokeWidth="2" />
        <ellipse cx="150" cy="145" rx="56" ry="116" fill="none" strokeWidth="2" />
        <ellipse cx="150" cy="145" rx="116" ry="43" fill="none" strokeWidth="2" />
        <path d="M34 145H266M150 29V261" strokeWidth="2" />
        <circle cx="246" cy="91" r="14" fill={color.accent} /><circle cx="72" cy="194" r="10" fill="#fbbf24" stroke="none" />
        <path d="M-50 270H350M-15 290H315" strokeOpacity=".2" />
      </g> : <g>
        <path d="M110 340H690" stroke={color.accent} strokeOpacity=".4" />
        {[{ x: 165, y: 178, w: 90 }, { x: 280, y: 100, w: 112 }, { x: 418, y: 154, w: 90 }, { x: 535, y: 205, w: 84 }].map((b, i) => <g key={b.x}>
          <rect x={b.x} y={b.y} width={b.w} height={340 - b.y} rx="5" fill={color.accent} fillOpacity={i === 1 ? '.28' : '.12'} stroke={color.accent} strokeOpacity=".5" />
          {[0, 1, 2].map(col => [0, 1, 2, 3].map(row => <rect key={`${col}-${row}`} x={b.x + 16 + col * 23} y={b.y + 24 + row * 30} width="9" height="12" rx="2" fill={color.accent} opacity={.3 + ((col + row) % 2) * .4} />))}
        </g>)}
        <circle cx="612" cy="130" r="48" fill="#fbbf24" /><circle cx="612" cy="130" r="36" fill="none" stroke="#fef3c7" strokeWidth="2" opacity=".7" />
        <path d="M600 116H622M600 128H618M609 116V146M600 146H622" stroke="#78350f" fill="none" strokeWidth="4" strokeLinecap="round" />
        <path d="M100 366H700" stroke={color.accent} strokeOpacity=".15" />
      </g>}
      <circle cx="110" cy="90" r="5" fill="#fcd34d" /><path d="M690 285V305M680 295H700" stroke={color.accent} strokeWidth="2" />
    </svg>
    <span className="absolute left-4 top-4 rounded-full border border-white/20 bg-black/15 px-2.5 py-1 text-[9px] font-semibold tracking-[.15em] text-white/85">{color.label}</span>
    <span className="absolute bottom-3 right-4 text-[9px] tracking-wide text-white/80">VietPulse · Ảnh mặc định</span>
  </div>;
}
