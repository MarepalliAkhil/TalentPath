import type { ReactNode } from 'react';
import { BrandMark } from '@/components/BrandMark';
import { Reveal } from '@/components/motion';

/** Sign-in, registration and password pages: a centred glass card over bg-auth, with the logo slot. */
export function AuthCard({ title, intro, children, footer }: { title: string; intro?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="mx-auto flex w-full max-w-md flex-col justify-center sm:min-h-[calc(100dvh-14rem)]">
      <Reveal className="glass-strong rounded-xl2 p-6 sm:p-8">
        <div className="mb-5">
          <BrandMark />
        </div>
        <h1 className="font-display text-2xl font-semibold tracking-tight text-ink">{title}</h1>
        {intro && <p className="mt-1 text-muted">{intro}</p>}
        <div className="mt-6">{children}</div>
      </Reveal>
      {footer && <div className="mt-4 text-center text-sm text-muted">{footer}</div>}
    </div>
  );
}
