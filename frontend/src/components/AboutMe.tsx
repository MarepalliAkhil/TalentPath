import { useState, type MouseEvent, type ReactNode } from 'react';
import aboutJson from '@shared/about-me.json';
import { brand } from '@/lib/brand';
import { Icon } from './Icon';
import { Reveal } from './motion';
import { buttonClass } from './ui';

/**
 * About me on /for-recruiters. Every word comes from shared/about-me.json, so it can be edited without code;
 * the links come from shared/brand.json. A profile card (photo slot public/brand/me.webp with an initials
 * fallback), then headed rows, a skills chip grid, project cards and a "What I'm looking for" call to action.
 */
export interface AboutMeContent {
  name: string;
  title: string;
  location: string;
  intro: string;
  howIWork: string;
  whatIBring: string[];
  skills: string[];
  projects: { name: string; line: string; siteUrl: string; codeUrl: string }[];
  certifications: string;
  lookingFor: string;
}

// eslint-disable-next-line react-refresh/only-export-components -- the content is shared with the tests
export const about: AboutMeContent = aboutJson;

const PHOTO = typeof __ABOUT_PHOTO__ === 'string' ? __ABOUT_PHOTO__ : '';
const RESUME = typeof __ABOUT_RESUME__ === 'string' ? __ABOUT_RESUME__ : '';

/**
 * A project's live-site link. "SITE_URL" means this site: VITE_SITE_URL when set, else the address the page is
 * opened on. Anything that is not a web address (empty, or the PASTE_LINK_OR_LEAVE_EMPTY placeholder) is "no link".
 */
// eslint-disable-next-line react-refresh/only-export-components -- shared with the tests
export function projectUrl(value: string): string {
  if (value === 'SITE_URL') {
    const fromEnv = (import.meta.env.VITE_SITE_URL as string | undefined)?.trim();
    return fromEnv || (typeof window !== 'undefined' ? window.location.origin : '');
  }
  return /^https?:\/\//.test(value) ? value : '';
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join('');
}

function ExternalLink({ href, children, className }: { href: string; children: ReactNode; className?: string }) {
  const external = /^https?:/.test(href);
  return (
    <a href={href} className={className} {...(external ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>
      {children}
      {external && <span className="sr-only"> (opens in a new tab)</span>}
    </a>
  );
}

function ProjectCard({ project: p }: { project: AboutMeContent['projects'][number] }) {
  const site = projectUrl(p.siteUrl);
  const code = projectUrl(p.codeUrl);
  const main = site || code;
  // The whole card is a mouse target for the main link; the two buttons are the keyboard and screen-reader way in.
  const open = (e: MouseEvent<HTMLLIElement>) => {
    if (!main || (e.target as HTMLElement).closest('a')) return;
    window.open(main, '_blank', 'noopener,noreferrer');
  };
  return (
    <li
      onClick={open}
      data-project={p.name}
      className={`glass flex flex-col rounded-xl2 p-4 ${main ? 'cursor-pointer transition hover:-translate-y-0.5 hover:shadow-glass' : ''}`}
    >
      <h4 className="font-display font-semibold text-ink">{p.name}</h4>
      <p className="mt-1 flex-1 text-sm text-ink-soft">{p.line}</p>
      {(site || code) && (
        <p className="mt-3 flex flex-wrap gap-2">
          {site && (
            <a
              href={site}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`Visit site: ${p.name} (opens in a new tab)`}
              className={buttonClass('primary', 'min-h-10 px-4')}
            >
              Visit site <Icon name="arrow" className="h-4 w-4" />
            </a>
          )}
          {code && (
            <a
              href={code}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`View code: ${p.name} (opens in a new tab)`}
              className={buttonClass('secondary', 'min-h-10 px-4')}
            >
              View code <Icon name="code" className="h-4 w-4" />
            </a>
          )}
        </p>
      )}
    </li>
  );
}

function Row({ title, children, index }: { title: string; children: ReactNode; index: number }) {
  return (
    <Reveal index={index} className="glass rounded-xl2 p-5">
      <h3 className="font-display text-lg font-semibold text-ink">{title}</h3>
      <div className="mt-2 text-ink-soft">{children}</div>
    </Reveal>
  );
}

export function AboutMe({
  content = about,
  resume = RESUME,
  photo = PHOTO,
}: {
  content?: AboutMeContent;
  resume?: string;
  photo?: string;
}) {
  const [photoFailed, setPhotoFailed] = useState(false);
  const author = brand.author;
  const showPhoto = Boolean(photo) && !photoFailed;
  return (
    <div className="grid gap-5 lg:grid-cols-[17rem_minmax(0,1fr)]" data-testid="about-me">
      {/* Profile card */}
      <Reveal className="glass-strong h-fit rounded-xl2 p-5 lg:sticky lg:top-24">
        <div className="flex items-center gap-4 lg:flex-col lg:items-start">
          {showPhoto ? (
            <img
              src={photo}
              alt={`Photo of ${content.name}`}
              width={96}
              height={96}
              onError={() => setPhotoFailed(true)}
              className="h-24 w-24 shrink-0 rounded-full object-cover ring-4 ring-lime/70"
            />
          ) : (
            <span
              aria-hidden="true"
              data-testid="about-initials"
              className="flex h-24 w-24 shrink-0 items-center justify-center rounded-full bg-midnight font-display text-3xl font-bold text-lime ring-4 ring-lime/50"
            >
              {initials(content.name)}
            </span>
          )}
          <div className="min-w-0">
            <h3 className="font-display text-xl font-semibold text-ink">{content.name}</h3>
            <p className="mt-1 text-sm text-ink-soft">{content.title}</p>
            <p className="mt-2 flex items-start gap-1.5 text-sm text-muted">
              <Icon name="pin" className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{content.location}</span>
            </p>
          </div>
        </div>
        <ul className="mt-4 flex flex-wrap gap-2 lg:flex-col" aria-label="Links">
          <li>
            <ExternalLink href={author.github} className={buttonClass('secondary', 'w-full')}>
              <Icon name="code" className="h-4 w-4" /> GitHub
            </ExternalLink>
          </li>
          <li>
            <ExternalLink href={author.linkedin} className={buttonClass('secondary', 'w-full')}>
              LinkedIn
            </ExternalLink>
          </li>
          <li>
            <a href={`mailto:${author.email}`} className={buttonClass('secondary', 'w-full')}>
              <Icon name="mail" className="h-4 w-4" /> Email
            </a>
          </li>
          {resume && (
            <li>
              <a href={resume} download className={buttonClass('primary', 'w-full')}>
                <Icon name="download" className="h-4 w-4" /> Download resume
              </a>
            </li>
          )}
        </ul>
      </Reveal>

      <div className="flex min-w-0 flex-col gap-4">
        <Row title="Who I am" index={1}>
          <p>{content.intro}</p>
        </Row>
        <Row title="How I work" index={2}>
          <p>{content.howIWork}</p>
        </Row>
        <Row title="What I bring" index={3}>
          <ul className="flex flex-col gap-2">
            {content.whatIBring.map((item) => {
              const [lead, ...rest] = item.split(': ');
              return (
                <li key={item} className="flex gap-2">
                  <Icon name="check" className="mt-1 h-4 w-4 shrink-0 text-success" />
                  <span>
                    {rest.length ? (
                      <>
                        <strong className="font-semibold text-ink">{lead}:</strong> {rest.join(': ')}
                      </>
                    ) : (
                      item
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        </Row>
        <Row title="Skills" index={4}>
          <ul className="flex flex-wrap gap-2" aria-label="Skills">
            {content.skills.map((s) => (
              <li key={s}>
                <span className="skill-chip">{s}</span>
              </li>
            ))}
          </ul>
        </Row>
        <Reveal index={5}>
          <h3 className="font-display text-lg font-semibold text-ink">Projects</h3>
          <ul className="mt-3 grid gap-3 sm:grid-cols-2">
            {content.projects.map((p) => (
              <ProjectCard key={p.name} project={p} />
            ))}
          </ul>
        </Reveal>
        <Row title="Certifications and learning" index={6}>
          <p>{content.certifications}</p>
        </Row>
        <Reveal index={7} className="glass-strong relative overflow-hidden rounded-xl2 p-6">
          <span aria-hidden="true" className="pointer-events-none absolute -right-16 -top-16 h-48 w-48 rounded-full bg-lime/30 blur-3xl" />
          <h3 className="relative font-display text-xl font-semibold text-ink">What I&apos;m looking for</h3>
          <p className="relative mt-2 max-w-prose text-ink-soft">{content.lookingFor}</p>
          <div className="relative mt-4 flex flex-wrap gap-3">
            <a href="#contact" className={buttonClass('primary', 'min-h-12 px-5')}>
              Contact me <Icon name="arrow" className="h-4 w-4" />
            </a>
            <a href={`mailto:${author.email}`} className={buttonClass('secondary', 'min-h-12 px-5')}>
              <Icon name="mail" className="h-4 w-4" /> Email me
            </a>
          </div>
        </Reveal>
      </div>
    </div>
  );
}
