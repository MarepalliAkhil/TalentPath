import { useState } from 'react';
import { brand } from '@/lib/brand';

/** The logo from public/brand/ when it exists (checked at build time), else the text logo. */
export function BrandMark({ tone = 'dark' }: { tone?: 'dark' | 'light' }) {
  const [failed, setFailed] = useState(false);
  const text = tone === 'light' ? 'text-snow' : 'text-ink';
  const logo = typeof __BRAND_LOGO__ === 'string' ? __BRAND_LOGO__ : '';
  if (logo && !failed) {
    return (
      <span className={`inline-flex items-center gap-2 font-display text-lg font-semibold tracking-tight ${text}`}>
        <img src={logo} alt="" className="h-7 w-auto max-w-[8rem]" onError={() => setFailed(true)} />
        {brand.name}
      </span>
    );
  }
  return (
    <span className={`inline-flex items-center gap-2 font-display text-lg font-semibold tracking-tight ${text}`}>
      <svg viewBox="0 0 32 32" className="h-7 w-7" aria-hidden="true" focusable="false">
        {/* Lime tile, midnight path (Prompt 13): the same in light and dark mode. */}
        <rect width="32" height="32" rx="7" className="fill-lime" />
        <path d="M8 21c4.5 0 5.5-10 10-10s3.5 6 6 6" fill="none" stroke="#0B3048" strokeWidth="3" strokeLinecap="round" />
      </svg>
      {brand.name}
    </span>
  );
}
