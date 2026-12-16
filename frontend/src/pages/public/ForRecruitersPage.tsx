import facts from 'virtual:repo-facts';
import { lazy, Suspense, useRef, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { DemoButtons, useDemoConfig } from '@/components/growth';
import { demoLoginOn } from '@/lib/growth';
import { HiraAvatar, type HiraPose } from '@/components/HiraAvatar';
import { Icon } from '@/components/Icon';
import { AboutMe } from '@/components/AboutMe';
import { ArchitectureDiagram, ExtensionShowcase, Section, SectionBar, SectionMenu, Shot } from '@/components/RecruiterSections';
import { useActiveSection, useScrollToHash, useSnapSections } from '@/lib/sectionSpy';
import { Button, ErrorNote, SuccessNote, TextAreaField, TextField, buttonClass } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import { assistant, brand } from '@/lib/brand';
import { useSeo } from '@/lib/hooks';
import { STORY_SECONDS, openStory } from '@/lib/story';
import type { Score } from '../../../build/repoFacts';

const SEO = {
  title: `For recruiters | ${brand.name}`,
  description: `${brand.name}: a portfolio hiring-to-payroll platform with explainable screening, interviews scheduled by ${assistant.name}, onboarding and payroll, on synthetic data.`,
};

/** The sections, in order; the menu, the phone bar and the scroll highlight follow this list. */
const SECTIONS = [
  { id: 'overview', label: 'Overview' },
  { id: 'journey', label: 'The journey' },
  { id: 'hira', label: `${assistant.name} for every role` },
  { id: 'hiring', label: 'Hiring features' },
  { id: 'people', label: 'HR, onboarding and payroll' },
  { id: 'architecture', label: 'Architecture' },
  { id: 'quality', label: 'Quality evidence' },
  { id: 'security', label: 'Security and privacy' },
  { id: 'limits', label: 'Honest limits' },
  { id: 'try', label: 'Try it' },
  { id: 'me', label: 'About me' },
  { id: 'contact', label: 'Contact' },
] as const;

const FLOW = [
  ['Job post', 'A recruiter or HR opens a job with skills and an assignment.'],
  ['Apply', 'A candidate applies with a resume and a short form.'],
  ['Shortlist', 'Ranked by an explainable fit score, screened blind.'],
  ['Assignment', 'A timed, single-use test, scored by rule.'],
  ['Technical interview', `${assistant.name} books it from the panel's free time.`],
  ['HR round', 'HR meets the candidate and records the outcome.'],
  ['Offer', 'Approved by the department manager, then HR.'],
  ['Onboarding', 'Joining documents reviewed, then one confirmed action.'],
  ['Employee', 'Employee ID, checklist, buddy and first week.'],
  ['Attendance and leave', 'Check-in, sign-in times, leave with clash warnings.'],
  ['Payroll', 'Monthly pay calculated, reviewed and finalised; payslips.'],
] as const;

const ROLES = [
  [
    'Candidate',
    'Finds a job, applies with a resume, takes the assignment from a single-use link, picks interview slots, accepts the offer and uploads joining documents.',
  ],
  [
    'Recruiter',
    'Owns jobs up to "Selected, send to HR": ranked lists with reasons, the pipeline board, the assignment and its analysis, interviews and scorecards.',
  ],
  ['HR', 'Runs the HR round, offers, joining documents and Complete onboarding; analytics, the fairness check and leave rules.'],
  [
    'Manager',
    'Approves offers for their department, interviews, approves leave, sees the team’s work time and reviews and finalises payroll.',
  ],
  ['Employee', 'Checks in, applies for leave, reads payslips, explores internal jobs and a skill-gap career map.'],
  [
    'Admin',
    'Manages accounts, roles, companies, departments and locations, reads the audit and email logs, and approves payroll corrections. Never sees candidates’ documents.',
  ],
] as const;

const HIRA_DOES: { pose: HiraPose; title: string; text: string }[] = [
  {
    pose: 'welcome',
    title: 'Candidates',
    text: 'Which jobs fit (from the deterministic fit score), resume feedback, private practice interviews and interview preparation.',
  },
  {
    pose: 'explain',
    title: 'Recruiters',
    text: 'Job description drafts with a wording check, blind-safe candidate summaries, message drafts, interview kits and scheduling cards.',
  },
  {
    pose: 'thinking',
    title: 'HR',
    text: 'Who is stuck in onboarding, a rule-based document checker, compliance flags, handbook answers with the section cited, offer letter wording.',
  },
  {
    pose: 'attention',
    title: 'Employees and new joiners',
    text: 'Leave, attendance corrections, payslips and why pay changed, holidays, learning links and the joining checklist.',
  },
  {
    pose: 'celebrate',
    title: 'Managers',
    text: 'Approved team reports, workload numbers with their usual ranges (never a label), pending approvals, goal and review-comment drafts.',
  },
  {
    pose: 'welcome',
    title: 'Admin',
    text: 'Approved audit reports (role changes, failed sign-ins, inactive users, failed emails, AI cost), access review and payroll monitoring.',
  },
];

const HUMAN_STEPS = [
  'Every change HIRA prepares is a card that the person confirms; then the normal rules and approvals run.',
  'Hiring decisions, ratings, approvals and offers are made by people. HIRA drafts and explains; she never rates or approves.',
  'Pay is calculated by fixed rules and approved by people: the manager prepares, HR approves after checking every anomaly flag, admin finalises and locks. The AI never calculates or changes pay.',
  'Identity documents and resume text are never sent to an AI provider; summaries are checked for protected information.',
  'The AI layer is off by default. Switched off, failing or over budget, HIRA falls back to her rule-based answers.',
];

function score(s: Score | null): string {
  return s ? `${s.correct} / ${s.total}` : 'see the docs';
}

function num(n: number | null): string {
  return n === null ? 'see the repository' : String(n);
}

function ContactForm() {
  const started = useRef(Date.now());
  const [form, setForm] = useState({ name: '', email: '', message: '', website: '' });
  const send = useMutation({
    mutationFn: () => api<{ detail: string }>('/contact', { method: 'POST', body: { ...form, started_at: String(started.current) } }),
  });
  const fields = send.error instanceof ApiError ? send.error.fieldErrors : {};
  if (send.isSuccess) return <SuccessNote>{send.data.detail}</SuccessNote>;
  return (
    <form
      aria-label="Contact form"
      className="grid gap-3 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        send.mutate();
      }}
    >
      <TextField
        label="Your name"
        autoComplete="name"
        value={form.name}
        onChange={(e) => setForm({ ...form, name: e.target.value })}
        error={fields.name}
        required
      />
      <TextField
        label="Your email"
        type="email"
        autoComplete="email"
        value={form.email}
        onChange={(e) => setForm({ ...form, email: e.target.value })}
        error={fields.email}
        required
      />
      <div className="sm:col-span-2">
        <TextAreaField
          label="Message"
          rows={5}
          value={form.message}
          onChange={(e) => setForm({ ...form, message: e.target.value })}
          error={fields.message}
          hint="At least 20 characters."
          required
        />
      </div>
      {/* People never see or fill this field; automated senders do. */}
      <div className="absolute -left-[9999px]" aria-hidden="true">
        <label htmlFor="contact-website">Website</label>
        <input
          id="contact-website"
          tabIndex={-1}
          autoComplete="off"
          value={form.website}
          onChange={(e) => setForm({ ...form, website: e.target.value })}
        />
      </div>
      {send.isError && !Object.keys(fields).length && (
        <ErrorNote>{send.error instanceof Error ? send.error.message : 'We could not send it.'}</ErrorNote>
      )}
      <div className="sm:col-span-2">
        <Button type="submit" disabled={send.isPending}>
          {send.isPending ? 'Sending…' : 'Send message'}
        </Button>
      </div>
    </form>
  );
}

// The muted inline film loads after the page's text.
const StoryFilm = lazy(() => import('@/components/StoryFilm').then((m) => ({ default: m.StoryFilm })));

const HIRING = [
  ['Explainable fit score', 'A deterministic score from skills and evidence in the resume, with the reasons and what would raise it.'],
  ['Blind screening', 'Name, photo and other identity details stay hidden until the stage the job sets; the reveal is audited.'],
  ['Pipeline board', 'Drag a card or use Move to; every move asks “Are you sure?” and the server checks the order.'],
  ['Timed assignments', 'Single-use links, rule-based scoring and an analysis per question for the recruiter.'],
  [
    `Interviews booked by ${assistant.name}`,
    'Slots from the panel’s working hours, calendar invites, reschedules and scorecard reminders.',
  ],
  ['Offers with approvals', 'Drafted by HR, approved by the department manager and HR, accepted online with an acknowledgement.'],
] as const;

const PEOPLE = [
  ['Onboarding', 'Joining documents encrypted and reviewed by HR, then one confirmed action creates the employee.'],
  ['First week', 'Employee ID, buddy, checklist and first-week sessions on day one.'],
  ['Attendance and leave', 'Check-in without location, sign-in times, leave rules per location with clash warnings.'],
  ['Payroll', 'Calculated by fixed rules: the manager prepares, HR checks every flag, admin finalises and locks.'],
  ['Performance', 'Goals, self reviews and manager reviews; an approved rating can feed a bonus.'],
  ['Analytics', 'Hiring and people charts, each with a table and a CSV download.'],
] as const;

const SECURITY = [
  'Deny by default: every endpoint names an action in one permission file, with an allowed and a denied test each.',
  'Personal data, documents and pay encrypted at rest (AES-GCM); blind indexes for lookups.',
  'HttpOnly cookie sessions with CSRF, rate limits on sign-in, assistant and contact.',
  'Admins manage accounts but cannot open candidates’ documents, resumes or offers.',
  'An audit log of every sensitive action, without personal data in it.',
  `${assistant.name} only sees what the person asking may see; identity documents and resume text never go to an AI provider.`,
];

function FeatureList({ items }: { items: readonly (readonly [string, string])[] }) {
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      {items.map(([title, text]) => (
        <li key={title} className="glass rounded-xl2 p-4">
          <h3 className="font-semibold text-ink">{title}</h3>
          <p className="mt-1 text-sm text-ink-soft">{text}</p>
        </li>
      ))}
    </ul>
  );
}

export function ForRecruitersPage() {
  useSeo(SEO);
  useSnapSections();
  useScrollToHash();
  const config = useDemoConfig();
  const author = brand.author;
  const e = facts.evaluations;
  const [active, setActive] = useActiveSection(SECTIONS);
  return (
    <div className="mx-auto max-w-6xl">
      <header className="mb-10">
        <h1 className="font-display text-3xl font-semibold tracking-tight text-ink sm:text-5xl">For recruiters</h1>
        <p className="mt-3 max-w-2xl text-lg text-ink-soft">
          {brand.name} is an independent portfolio project by {author.name}. It follows one person from a job search to their first payslip.
          All people, companies and data are synthetic.
        </p>
        <div className="mt-6">
          <Suspense fallback={<div className="story-panel aspect-[4/5] rounded-xl2 sm:aspect-video" aria-hidden="true" />}>
            <StoryFilm mode="inline" />
          </Suspense>
          <p className="mt-3 flex flex-wrap items-center gap-3 text-sm text-ink-soft">
            <button type="button" onClick={openStory} className={buttonClass('primary', 'min-h-11')}>
              <Icon name="play" className="h-4 w-4" /> Watch full screen ({STORY_SECONDS} s)
            </button>
            It plays without sound while it is on screen, and pauses when you scroll away.
          </p>
        </div>
      </header>

      <SectionBar sections={SECTIONS} active={active} onPick={setActive} />
      <div className="lg:grid lg:grid-cols-[14rem_1fr] lg:gap-10">
        <SectionMenu sections={SECTIONS} active={active} onPick={setActive} />
        <div className="min-w-0 space-y-14">
          <Section
            id="overview"
            title="Overview"
            media={
              <Shot
                name="home"
                alt="The career site home page with the climbing hero"
                caption="The career site: search, the climb and the latest roles."
              />
            }
          >
            <p className="max-w-2xl text-ink-soft">
              One connected hiring-to-payroll flow, with every step enforced on the server, explained to the people it affects and recorded
              in an audit log. Six roles share it:
            </p>
            <ul className="mt-4 grid gap-2">
              {ROLES.map(([role, text]) => (
                <li key={role} className="glass rounded-xl2 p-3">
                  <h3 className="font-semibold text-ink">{role}</h3>
                  <p className="text-sm text-ink-soft">{text}</p>
                </li>
              ))}
            </ul>
          </Section>

          <Section id="journey" title="The journey">
            <ol className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-label="The flow, step by step">
              {FLOW.map(([title, text], i) => (
                // "Shortlist" is where the home page's "Explainable matching" link lands.
                <li
                  key={title}
                  id={title === 'Shortlist' ? 'matching' : undefined}
                  className="glass flex section-anchor gap-3 rounded-xl2 p-4"
                >
                  <span
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-lime text-sm font-semibold text-midnight"
                    aria-hidden="true"
                  >
                    {i + 1}
                  </span>
                  <span>
                    <span className="block font-semibold text-ink">
                      <span className="sr-only">Step {i + 1}: </span>
                      {title}
                    </span>
                    <span className="text-sm text-ink-soft">{text}</span>
                  </span>
                </li>
              ))}
            </ol>
          </Section>

          <Section
            id="hira"
            title={`${assistant.name} for every role`}
            flip
            media={
              <div className="glass flex flex-col items-center gap-3 rounded-xl2 p-6 text-center">
                <HiraAvatar pose="welcome" size={160} />
                <p className="text-sm text-ink-soft">{assistant.display}</p>
              </div>
            }
          >
            <p className="max-w-2xl text-ink-soft">
              Each role gets its own assistant over the same rules engines. With the optional AI layer switched on (off by default), a
              language model words her answers; the facts, numbers and decisions still come from the rules and from people, and she only
              sees what the person asking may see.
            </p>
            <ul className="mt-4 grid gap-3 sm:grid-cols-2">
              {HIRA_DOES.map((item) => (
                <li key={item.title} className="glass flex gap-3 rounded-xl2 p-3">
                  <HiraAvatar pose={item.pose} size={40} />
                  <span>
                    <span className="block font-semibold text-ink">{item.title}</span>
                    <span className="text-sm text-ink-soft">{item.text}</span>
                  </span>
                </li>
              ))}
            </ul>
            <h3 id="fair-screening" className="mt-6 section-anchor font-semibold text-ink">
              Where people decide
            </h3>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-ink-soft">
              {HUMAN_STEPS.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ul>
          </Section>

          <Section
            id="hiring"
            title="Hiring features"
            media={
              <Shot
                name="recruiter-board"
                alt="A recruiter's pipeline board with candidate cards in each stage"
                caption="The pipeline board: blind cards, Move to, and an “Are you sure?” on every move."
              />
            }
          >
            <FeatureList items={HIRING} />
          </Section>

          <ExtensionShowcase />

          <Section
            id="people"
            title="HR, onboarding and payroll"
            flip
            media={
              <Shot
                name="payroll"
                alt="A month of payroll with each person's paid days and net pay"
                caption="Payroll: the days behind every amount, flags to check, then finalise."
              />
            }
          >
            <FeatureList items={PEOPLE} />
          </Section>

          <Section id="architecture" title="Architecture" media={<ArchitectureDiagram />}>
            <ul className="list-disc space-y-1 pl-5 text-ink-soft">
              <li>
                React 18, Vite, TypeScript, Tailwind and TanStack Query on the front; Django 5.2 and Django REST framework on the back;
                PostgreSQL.
              </li>
              <li>
                One permission file, deny by default: {num(facts.policy.actions)} actions across {facts.policy.roles.length} roles (
                {facts.policy.roles.join(', ')}).
              </li>
              <li>Live board and notification updates over WebSockets; scheduled work through two cron hooks.</li>
              <li>Every stage change is one button and an “Are you sure?”; the API refuses it without that confirmation.</li>
            </ul>
          </Section>

          <Section id="quality" title="Quality evidence">
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label="Numbers from the repository">
              {[
                ['Backend test functions', num(facts.tests.backend)],
                ['Frontend unit tests', num(facts.tests.frontendUnit)],
                ['End-to-end tests', num(facts.tests.endToEnd)],
                ['API routes', num(facts.apiRoutes)],
                ['Permission actions', num(facts.policy.actions)],
                ['Roles', String(facts.policy.roles.length)],
              ].map(([label, value]) => (
                <div key={label} className="glass rounded-xl2 p-4">
                  <dt className="text-sm text-muted">{label}</dt>
                  <dd className="mt-1 font-display text-2xl font-semibold text-ink" data-testid={`fact-${label}`}>
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="mt-4 overflow-x-auto" role="region" aria-label="Measured evaluation results" tabIndex={0}>
              <table className="w-full text-left text-sm">
                <caption className="mb-1 text-left text-sm font-semibold text-ink">
                  Measured evaluation results (from the project docs)
                </caption>
                <thead>
                  <tr className="border-b border-ink/10 text-muted">
                    <th scope="col" className="py-2 pr-3">
                      Evaluation
                    </th>
                    <th scope="col" className="py-2 pr-3">
                      Tuning set
                    </th>
                    <th scope="col" className="py-2 pr-3">
                      Held-out set
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    ['Matching (fit band)', e.matching],
                    ['Ask HIRA for candidates (intent)', e.askHira],
                    ['HR assistant for employees (intent)', e.hrAssistant],
                  ].map(([label, s]) => {
                    const pair = s as { tune: Score | null; holdout: Score | null };
                    return (
                      <tr key={label as string} className="border-b border-ink/5">
                        <th scope="row" className="py-1.5 pr-3 font-medium text-ink">
                          {label as string}
                        </th>
                        <td className="py-1.5 pr-3 tabular-nums">{score(pair.tune)}</td>
                        <td className="py-1.5 pr-3 tabular-nums">{score(pair.holdout)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="mt-1 text-xs text-muted">
                Counted from the repository when this page was built ({facts.generatedAt}). Held-out questions were never used for tuning.
                Accessibility is checked with axe in unit and end-to-end tests, light and dark, from 320 px wide.
              </p>
            </div>
          </Section>

          <Section
            id="security"
            title="Security and privacy"
            flip
            media={
              <Shot
                name="audit-log"
                alt="The admin audit log listing sensitive actions with who and when"
                caption="The audit log: who did what and when, without personal data."
              />
            }
          >
            <ul className="list-disc space-y-1 pl-5 text-ink-soft">
              {SECURITY.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </Section>

          <Section id="limits" title="Honest limits">
            <ul className="list-disc space-y-1 pl-5 text-ink-soft">
              <li>All data is synthetic: no real candidates, employees or companies.</li>
              <li>
                Emails are simulated unless an email provider is configured; meeting links are placeholders until a real one is pasted.
              </li>
              <li>Payroll is a calculation only: nothing is paid, and there is no tax, provident fund or statutory deduction.</li>
              <li>No real calendar integration: interviewer free time comes from hours set in the app.</li>
              <li>It runs on free hosting, so the first request after a quiet spell can take a while to wake up.</li>
              <li>The assistant is rule based: answers are predictable but narrower than a chatbot’s.</li>
              <li>The story film is made from still pictures in code; it is an illustration, not a recording of real use.</li>
            </ul>
          </Section>

          <Section id="try" title="Try it">
            {demoLoginOn(config.data) ? (
              <DemoButtons heading="Pick a role and you are signed in with demo data:" />
            ) : (
              <p className="text-ink-soft">
                One-click demo sign-in is switched off on this server.{' '}
                <Link to="/login" className="font-semibold text-primary-strong underline">
                  Sign in
                </Link>{' '}
                with a demo account from the project’s START_HERE guide, or{' '}
                <Link to="/jobs" className="font-semibold text-primary-strong underline">
                  browse the career site
                </Link>
                .
              </p>
            )}
          </Section>

          <Section id="me" title="About me">
            <AboutMe />
          </Section>

          <Section id="contact" title="Contact">
            <p className="mb-4 text-ink-soft">
              Write to{' '}
              <a href={`mailto:${author.email}`} className="font-semibold text-primary-strong underline">
                {author.email}
              </a>{' '}
              or use the form; it goes to the same inbox.
            </p>
            <ContactForm />
          </Section>
        </div>
      </div>
    </div>
  );
}
