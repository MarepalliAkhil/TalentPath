import { useCallback, useId, useRef, useState, type ReactNode } from 'react';
import type { PageSection } from '@/lib/sectionSpy';
import { useStill } from '@/lib/appearance';
import { assistant } from '@/lib/brand';
import { useOverlay } from '@/lib/overlay';
import { Icon } from './Icon';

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

/**
 * Phones and tablets: a sticky bar right under the floating top bar (D-171). The middle is a pill ("2 of 12 ·
 * The journey") that opens the list of all sections; Previous and Next are small icon buttons.
 */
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
  const listId = useId();
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const close = useCallback((refocus: boolean) => {
    setOpen(false);
    if (refocus) toggleRef.current?.focus();
  }, []);
  useOverlay({ id: 'section-list', open, onClose: close, panelRef, toggleRef, closeWhen: '(min-width: 1024px)' });
  const i = Math.max(
    0,
    sections.findIndex((s) => s.id === active),
  );
  const jump = (id: string) => {
    onPick(id);
    document.getElementById(id)?.scrollIntoView?.({ block: 'start', behavior: still ? 'auto' : 'smooth' });
  };
  const go = (n: number) => jump(sections[Math.max(0, Math.min(sections.length - 1, n))].id);
  return (
    <div
      className="section-bar section-sticky glass-strong sticky z-10 mb-6 flex items-center gap-1 rounded-xl2 px-1.5 py-1 lg:hidden"
      data-testid="section-bar"
    >
      <button
        type="button"
        onClick={() => go(i - 1)}
        disabled={i === 0}
        aria-label="Previous section"
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-primary-strong hover:bg-ink/5 disabled:opacity-40"
      >
        <Icon name="chevronLeft" className="h-5 w-5" />
      </button>
      <div className="min-w-0 flex-1">
        <button
          ref={toggleRef}
          type="button"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          onClick={() => setOpen((v) => !v)}
          data-testid="section-toggle"
          className="flex min-h-11 w-full items-center justify-center gap-1.5 rounded-xl px-2 text-sm hover:bg-ink/5"
        >
          <span className="min-w-0 truncate">
            <span className="font-semibold tabular-nums text-ink">
              {i + 1} of {sections.length}
            </span>
            <span className="text-ink-soft"> · {sections[i].label}</span>
          </span>
          <span className="sr-only">, choose a section</span>
          <Icon
            name="chevronDown"
            className={`h-4 w-4 shrink-0 text-primary-strong motion-safe:transition-transform ${open ? 'rotate-180' : ''}`}
          />
        </button>
        {open && (
          <div
            ref={panelRef}
            id={listId}
            data-testid="section-list"
            className="section-list glass-strong absolute inset-x-0 top-full z-30 mt-2 max-h-[min(60vh,28rem)] overflow-y-auto overscroll-contain rounded-xl2 p-1.5 shadow-lift motion-safe:animate-[menu_160ms_ease-out]"
          >
            <nav aria-label="Sections">
              <ul className="flex flex-col gap-0.5">
                {sections.map((s, n) => (
                  <li key={s.id}>
                    <a
                      href={`#${s.id}`}
                      aria-current={active === s.id ? 'location' : undefined}
                      onClick={(event) => {
                        event.preventDefault();
                        close(false);
                        jump(s.id);
                      }}
                      className={`flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm font-medium ${
                        active === s.id ? 'bg-primary-soft text-primary-strong' : 'text-ink hover:bg-ink/5'
                      }`}
                    >
                      <span className="w-5 text-right tabular-nums text-muted">{n + 1}</span>
                      {s.label}
                    </a>
                  </li>
                ))}
              </ul>
            </nav>
          </div>
        )}
      </div>
      <button
        type="button"
        onClick={() => go(i + 1)}
        disabled={i === sections.length - 1}
        aria-label="Next section"
        className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-primary-strong hover:bg-ink/5 disabled:opacity-40"
      >
        <Icon name="chevronRight" className="h-5 w-5" />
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
      className="snap-section section-anchor border-t border-ink/10 pt-10 first:border-t-0 first:pt-0"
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

const EXTENSION_SHOTS = [
  {
    name: 'notifications',
    alt: 'The TalentPath extension popup listing new notifications, three of them unread',
    caption: 'Notifications, with the unread count on the toolbar badge.',
  },
  {
    name: 'actions',
    alt: 'The popup’s Actions tab: new applications with Shortlist and Reject, and a reject confirmation asking for a reason',
    caption: 'Quick actions for your role; each one asks first, and a rejection needs a reason.',
  },
  {
    name: 'messages',
    alt: 'A conversation with a blind candidate in the popup, with a template list and Draft with HIRA',
    caption: 'Messages with templates and Draft with HIRA; nothing is sent by itself.',
  },
] as const;

/**
 * D-175: the browser extension on the For recruiters page (inside Hiring features, so the page keeps
 * its twelve sections). Screenshots of the real popup in light and dark, matching the site's theme.
 */
export function ExtensionShowcase() {
  return (
    <div className="section-anchor border-t border-ink/10 pt-10" id="extension" aria-labelledby="extension-heading">
      <h3 id="extension-heading" className="font-display text-xl font-semibold text-ink sm:text-2xl">
        TalentPath extension for Chrome and Edge
      </h3>
      <p className="mt-2 max-w-3xl text-ink-soft">
        Pair it from your profile with a 6-digit code, and TalentPath sits in the toolbar: grouped notifications with quiet hours and a
        Morning summary, your role’s quick actions with a confirmation step, your conversations, and for recruiters a right-click “Save page
        to TalentPath” that keeps only the address, the title and your note. It can do only what your role can do on the website, never user
        management, pay or permissions, and asks for four permissions plus this site.
      </p>
      <p className="mt-2 max-w-3xl text-sm text-muted">
        For this demo the extension is not in the Chrome Web Store: it is installed by loading the extension folder from the project’s
        repository (Load unpacked), as the setup guide describes.
      </p>
      <div className="mt-6 grid gap-4 sm:grid-cols-3">
        {EXTENSION_SHOTS.map((shot) => (
          <figure key={shot.name} className="glass rounded-xl2 p-2">
            <img
              src={`/extension/popup-${shot.name}-light.webp`}
              alt={shot.alt}
              loading="lazy"
              decoding="async"
              width={760}
              height={1200}
              className="block w-full rounded-xl border border-ink/10 dark:hidden"
            />
            <img
              src={`/extension/popup-${shot.name}-dark.webp`}
              alt={shot.alt}
              loading="lazy"
              decoding="async"
              width={760}
              height={1200}
              className="hidden w-full rounded-xl border border-ink/10 dark:block"
            />
            <figcaption className="px-2 pb-1 pt-2 text-sm text-muted">{shot.caption}</figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}
