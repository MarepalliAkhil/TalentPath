import { useState, type ReactNode } from 'react';
import type { PageSection } from '@/lib/sectionSpy';
import { useStill } from '@/lib/appearance';
import { assistant } from '@/lib/brand';

/**
 * UI Part 3: building blocks of the For recruiters page: the section shell (alternating text and
 * picture rows), the left section menu with scroll-spy, the phone section bar, product screenshots and
 * the architecture diagram drawn in code.
 */
export function SectionMenu({
  sections,
  active,
  onPick,
}: {
  sections: readonly PageSection[];
  active: string;
  onPick: (id: string) => void;
}) {
  return (
    <nav aria-label="On this page" className="hidden lg:block">
      <ul className="glass-panel sticky top-24 flex flex-col gap-0.5 rounded-xl2 p-2">
        {sections.map((s) => (
          <li key={s.id}>
            <a
              href={`#${s.id}`}
              onClick={() => onPick(s.id)}
              aria-current={active === s.id ? 'location' : undefined}
              className={`relative block rounded-lg py-2 pl-4 pr-3 text-sm font-medium transition-colors ${
                active === s.id ? 'bg-primary-soft text-primary-strong' : 'text-ink-soft hover:bg-ink/5 hover:text-ink'
              }`}
            >
              {active === s.id && <span aria-hidden="true" className="absolute inset-y-2 left-1 w-1 rounded-full bg-lime" />}
              {s.label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Phones and tablets: a sticky bar with "3 of 12", the section name and Previous/Next. */
export function SectionBar({
  sections,
  active,
  onPick,
}: {
  sections: readonly PageSection[];
  active: string;
  onPick: (id: string) => void;
}) {
  const still = useStill();
  const i = Math.max(
    0,
    sections.findIndex((s) => s.id === active),
  );
  const go = (n: number) => {
    const target = sections[Math.max(0, Math.min(sections.length - 1, n))];
    onPick(target.id);
    document.getElementById(target.id)?.scrollIntoView?.({ block: 'start', behavior: still ? 'auto' : 'smooth' });
  };
  return (
    <div
      className="glass-strong sticky top-[7rem] z-10 sm:top-[5.5rem] mb-6 flex items-center gap-2 rounded-xl2 px-3 py-2 lg:hidden"
      data-testid="section-bar"
    >
      <button
        type="button"
        onClick={() => go(i - 1)}
        disabled={i === 0}
        className="min-h-10 rounded-lg px-3 text-sm font-semibold text-primary-strong disabled:opacity-40"
      >
        Previous<span className="sr-only"> section</span>
      </button>
      <p className="min-w-0 flex-1 truncate text-center text-sm">
        <span className="font-semibold tabular-nums text-ink">
          {i + 1} of {sections.length}
        </span>
        <span className="text-ink-soft"> · {sections[i].label}</span>
      </p>
      <button
        type="button"
        onClick={() => go(i + 1)}
        disabled={i === sections.length - 1}
        className="min-h-10 rounded-lg px-3 text-sm font-semibold text-primary-strong disabled:opacity-40"
      >
        Next<span className="sr-only"> section</span>
      </button>
    </div>
  );
}

/** A section: one h2, text, and an optional picture that alternates sides on wide screens. */
export function Section({
  id,
  title,
  children,
  media,
  flip = false,
}: {
  id: string;
  title: string;
  children: ReactNode;
  media?: ReactNode;
  flip?: boolean;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-heading`}
      className="snap-section scroll-mt-28 border-t border-ink/10 pt-10 first:border-t-0 first:pt-0"
    >
      <div className={media ? 'grid items-start gap-6 lg:grid-cols-2 lg:gap-10' : ''}>
        <div className={media && flip ? 'lg:order-2' : ''}>
          <h2 id={`${id}-heading`} className="font-display text-2xl font-semibold text-ink sm:text-3xl">
            {title}
          </h2>
          <div className="mt-3">{children}</div>
        </div>
        {media && <div className={flip ? 'lg:order-1' : ''}>{media}</div>}
      </div>
    </section>
  );
}

/**
 * A product screenshot from public/for-recruiters/ (made by `npm run shots:recruiters`). Until it
 * exists, a drawn window with the caption stands in: never a broken image.
 */
export function Shot({ name, alt, caption }: { name: string; alt: string; caption: string }) {
  const [missing, setMissing] = useState(false);
  return (
    <figure className="glass rounded-xl2 p-2">
      <div className="overflow-hidden rounded-xl border border-ink/10 bg-canvas-deep">
        <div className="flex gap-1.5 border-b border-ink/10 px-3 py-2" aria-hidden="true">
          <span className="h-2.5 w-2.5 rounded-full bg-ink/20" />
          <span className="h-2.5 w-2.5 rounded-full bg-ink/20" />
          <span className="h-2.5 w-2.5 rounded-full bg-lime" />
        </div>
        {missing ? (
          <div className="flex aspect-[16/10] items-center justify-center bg-gradient-to-br from-primary-soft via-canvas to-canvas-deep p-6">
            <p className="max-w-xs text-center text-sm text-ink-soft">{alt}</p>
          </div>
        ) : (
          <img
            src={`/for-recruiters/${name}.jpg`}
            alt={alt}
            loading="lazy"
            decoding="async"
            width={1280}
            height={800}
            onError={() => setMissing(true)}
            className="block aspect-[16/10] w-full object-cover object-top"
          />
        )}
      </div>
      <figcaption className="px-2 pb-1 pt-2 text-sm text-muted">{caption}</figcaption>
    </figure>
  );
}

const LAYERS: { title: string; items: string[]; tone: string }[] = [
  {
    title: 'Browser',
    items: ['React 18, Vite, TypeScript', 'Career site and six role apps', `${assistant.name} chat and tours`],
    tone: 'bg-primary-soft',
  },
  {
    title: 'API (Django 5.2, REST framework)',
    items: [
      'One permission file, deny by default',
      'Pipeline, leave and payroll rules',
      `${assistant.name}: rules first, optional AI wording`,
      'Audit log on every sensitive action',
    ],
    tone: 'bg-canvas',
  },
  {
    title: 'Data and jobs',
    items: ['PostgreSQL, personal data encrypted', 'Email outbox (simulated by default)', 'Cron hooks: every minute and nightly'],
    tone: 'bg-canvas-deep',
  },
];

/** The architecture as boxes and arrows in HTML: readable by screen readers as nested lists. */
export function ArchitectureDiagram() {
  return (
    <figure className="glass rounded-xl2 p-4" aria-labelledby="architecture-caption">
      <ol className="flex flex-col items-stretch gap-2" aria-label="Layers, top to bottom">
        {LAYERS.map((layer, i) => (
          <li key={layer.title} className="flex flex-col items-center gap-2">
            <div className={`w-full rounded-xl border border-ink/15 p-3 ${layer.tone}`}>
              <p className="font-semibold text-ink">{layer.title}</p>
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {layer.items.map((item) => (
                  <li key={item} className="glass-pill rounded-full px-2.5 py-1 text-xs font-medium text-ink-soft">
                    {item}
                  </li>
                ))}
              </ul>
            </div>
            {i < LAYERS.length - 1 && (
              <p className="text-xs font-semibold text-muted">
                <span aria-hidden="true">↓ </span>
                {i === 0 ? 'HTTPS, HttpOnly cookie session and CSRF' : 'Django ORM, transactions'}
              </p>
            )}
          </li>
        ))}
      </ol>
      <div className="mt-3 rounded-xl border border-dashed border-ink/25 p-3 text-sm text-ink-soft">
        <span className="font-semibold text-ink">Optional AI provider</span>, off by default: it only words answers from facts the rules
        already computed, and never sees identity documents or resume text.
      </div>
      <figcaption id="architecture-caption" className="mt-2 text-sm text-muted">
        How a request travels: the browser calls one API; every endpoint checks the permission file before any rule runs.
      </figcaption>
    </figure>
  );
}
