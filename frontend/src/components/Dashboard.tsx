import { ExtensionCard } from './ExtensionCard';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ChartBlock, TableBlock } from '@/pages/growth/AnalyticsPage';
import { ApiError, api } from '@/lib/api';
import { assistant } from '@/lib/brand';
import {
  DASHBOARD_KEY,
  useDashboard,
  actionsFor,
  briefingDismissed,
  changeText,
  dismissBriefing,
  greeting,
  localBriefing,
  type Activity,
  type DashboardData,
  type InlineAction,
  type Kpi,
  type NeedItem,
} from '@/lib/dashboard';
import type { Section } from '@/lib/growth';
import { firstName } from '@/lib/format';
import { canAct, canVisit, matchRoute } from '@/lib/policy';
import { availableVoices, pickVoice, readVoice, speakText, stopSpeech } from '@/lib/voice';
import { AssignManagerDialog, type AssignTarget } from './AssignManager';
import { ConfirmDialog } from './ConfirmDialog';
import { HiraAvatar } from './HiraAvatar';
import { Icon, type AnyIcon } from './Icon';
import { CountUp, Reveal } from './motion';
import { Button, EmptyState, ErrorNote, PageLoader, SelectField, TextAreaField, TextField, buttonClass } from './ui';

/* Shared parts of every role dashboard (D-164): greeting, HIRA's briefing card, Needs you with inline
   actions, KPI tiles, charts with a table view, quick actions and recent activity. Data comes from
   GET /api/dashboard/home; every action calls the existing endpoint with the existing confirmation. */

const LONG_DATE = new Intl.DateTimeFormat('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Asia/Kolkata' });

/** The top of every dashboard: greeting with the name and date, then the page title (the one h1). */
export function DashboardFrame({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  const { user } = useAuth();
  return (
    <div data-testid="dashboard">
      <header className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-medium text-ink-soft">
            {greeting()}
            {user ? `, ${firstName(user.full_name)}` : ''} · <time>{LONG_DATE.format(new Date())}</time>
          </p>
          <h1 className="mt-1 font-display text-3xl font-semibold tracking-tight text-ink sm:text-4xl">{title}</h1>
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </header>
      {children}
      <ExtensionCard />
    </div>
  );
}

/** Skeleton while loading, and a Retry when the dashboard could not load. */
export function DashboardStatus({ query }: { query: ReturnType<typeof useDashboard> }) {
  if (query.isPending) return <PageLoader label="Loading your dashboard" />;
  if (query.isError)
    return <ErrorNote onRetry={() => void query.refetch()}>We could not load your dashboard. Your data is safe.</ErrorNote>;
  return null;
}

interface ServerBriefing {
  message: string;
  needs_you_count: number;
}

const SERVER_BRIEFING = ['recruiter', 'manager', 'hr'];

/** HIRA's compact briefing card: counts only, the matching pose, Play for the spoken version, dismiss for today. */
export function BriefingCard({ data }: { data: DashboardData }) {
  const { user } = useAuth();
  const fromServer = !!user && SERVER_BRIEFING.includes(user.role);
  const briefing = useQuery({
    queryKey: ['hira-briefing'],
    queryFn: () => api<ServerBriefing>('/hira/briefing'),
    enabled: fromServer,
    staleTime: 300_000,
  });
  const [hidden, setHidden] = useState(() => (user ? briefingDismissed(user.id, data.today) : false));
  const [speaking, setSpeaking] = useState(false);
  useEffect(() => () => stopSpeech(), []);
  if (!user || hidden) return null;
  const message = (fromServer && briefing.data?.message) || localBriefing(data);
  const needs = fromServer ? (briefing.data?.needs_you_count ?? data.needs.length) : data.needs.length;
  const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window;
  const play = () => {
    if (speaking) {
      stopSpeech();
      setSpeaking(false);
      return;
    }
    const voice = pickVoice(availableVoices(), readVoice(user.id)).voice;
    if (speakText(message, voice, () => setSpeaking(false))) setSpeaking(true);
  };
  return (
    <section
      aria-labelledby="briefing-heading"
      className="glass-strong mb-6 flex flex-col gap-3 rounded-xl2 p-4 sm:flex-row sm:items-center sm:p-5"
    >
      <HiraAvatar pose={needs ? 'attention' : 'report'} size={64} />
      <div className="min-w-0 flex-1">
        <h2 id="briefing-heading" className="font-display text-base font-semibold text-ink">
          {assistant.name}&apos;s briefing
        </h2>
        <p className="mt-0.5 text-sm text-ink-soft" data-testid="briefing-text">
          {message}
        </p>
      </div>
      <div className="flex shrink-0 gap-2">
        {canSpeak && (
          <Button variant="secondary" onClick={play} aria-pressed={speaking}>
            <Icon name={speaking ? 'pause' : 'play'} className="h-4 w-4" /> {speaking ? 'Stop' : 'Play'}
          </Button>
        )}
        <Button
          variant="ghost"
          onClick={() => {
            stopSpeech();
            dismissBriefing(user.id, data.today);
            setHidden(true);
          }}
        >
          Dismiss for today
        </Button>
      </div>
    </section>
  );
}

/** KPI tiles with count-up numbers and the change versus last week (in words, never colour alone). */
export function KpiTiles({ kpis }: { kpis: Kpi[] }) {
  if (kpis.length === 0) return null;
  return (
    <section aria-labelledby="kpi-heading" className="mb-8">
      <h2 id="kpi-heading" className="sr-only">
        Key numbers
      </h2>
      <ul className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        {kpis.map((k, i) => {
          const change = changeText(k);
          return (
            <Reveal key={k.key} as="li" index={i} className="glass lift relative min-h-28 rounded-xl2 p-4">
              <p className="text-sm text-muted" id={`kpi-${k.key}`}>
                {k.label}
              </p>
              <p className="mt-1 font-display text-3xl font-semibold tabular-nums text-ink" data-kpi={k.key}>
                <CountUp value={k.value} />
              </p>
              {change && (
                <p className="mt-0.5 flex items-center gap-1 text-xs font-medium text-ink-soft">
                  <span aria-hidden="true">{change.direction === 'up' ? '▲' : change.direction === 'down' ? '▼' : '='}</span>
                  {change.text}
                </p>
              )}
              {k.link && canOpen(k.link) && (
                <Link to={k.link} className="absolute inset-0 rounded-xl2">
                  <span className="sr-only">Open {k.label.toLowerCase()}</span>
                </Link>
              )}
            </Reveal>
          );
        })}
      </ul>
    </section>
  );
}

function canOpen(link: string): boolean {
  return !!matchRoute(link);
}

interface Pending {
  item: NeedItem;
  action: InlineAction;
}

/**
 * "Needs you": the most important pending items, each with its buttons. A click asks "Are you sure?" (with a
 * reason where the server needs one); OK removes the item at once and puts it back if the server says no.
 */
export function NeedsYou({ data, empty }: { data: DashboardData; empty?: ReactNode }) {
  const { user } = useAuth();
  const client = useQueryClient();
  const [pending, setPending] = useState<Pending | null>(null);
  const [assigning, setAssigning] = useState<AssignTarget[] | null>(null);
  const [reason, setReason] = useState('');
  const [due, setDue] = useState('');
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const run = useMutation({
    mutationFn: ({ item, action, input }: Pending & { input: { reason: string; due: string } }) => {
      const r = action.request(item, input);
      return api(r.path, { method: 'POST', body: r.body });
    },
    onMutate: async ({ item }) => {
      await client.cancelQueries({ queryKey: DASHBOARD_KEY });
      const previous = client.getQueryData<DashboardData>(DASHBOARD_KEY);
      if (previous) client.setQueryData(DASHBOARD_KEY, { ...previous, needs: previous.needs.filter((n) => n.id !== item.id) });
      return { previous };
    },
    onError: (error, { item, action }, ctx) => {
      if (ctx?.previous) client.setQueryData(DASHBOARD_KEY, ctx.previous);
      // Field errors ({"reason": "..."}) carry the server's own words; show those rather than a generic line.
      const fields = error instanceof ApiError ? Object.values(error.fieldErrors) : [];
      const why = error instanceof ApiError ? (fields.length ? fields[0] : error.message) : 'Please try again.';
      setResult({ ok: false, text: `${action.label} for ${item.title} did not go through: ${why}` });
    },
    onSuccess: (_d, { item, action }) => setResult({ ok: true, text: `Done: ${action.label.toLowerCase()} for ${item.title}.` }),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: DASHBOARD_KEY });
      void client.invalidateQueries({ queryKey: ['notifications'] });
    },
  });
  if (!user) return null;
  const items = data.needs;
  const field = pending?.action.reason;
  const tooShort = !!field && (field.choices ? !reason : reason.trim().length < field.min);
  const needsDue = !!field?.dueDate && !due;
  const open = (item: NeedItem, action: InlineAction) => {
    setReason('');
    setDue('');
    setResult(null);
    setPending({ item, action });
  };
  return (
    // Not a named region: HIRA's login briefing dialog has its own "Needs you" region (axe landmark-unique).
    <section className="mb-8" data-testid="needs-you">
      <h2 id="dash-needs-heading" className="font-display text-xl font-semibold text-ink">
        Needs you
        {items.length > 0 && <span className="ml-2 rounded-full bg-accent-soft px-2 py-0.5 text-sm text-accent">{items.length}</span>}
      </h2>
      <p role="status" aria-live="polite" className="min-h-6 text-sm">
        {result && <span className={result.ok ? 'text-success' : 'text-danger'}>{result.text}</span>}
      </p>
      {items.length === 0 ? (
        <EmptyState title="You're all caught up">{empty ?? 'Nothing is waiting for you right now.'}</EmptyState>
      ) : (
        <ul className="mt-1 flex flex-col gap-3">
          {items.map((item) => {
            const buttons = actionsFor(item, user.role);
            const warnings = item.meta.warnings ?? [];
            return (
              <li
                key={item.id}
                className="glass flex flex-col gap-3 rounded-xl2 p-4 md:flex-row md:items-center"
                data-need={item.kind}
                data-need-id={item.id}
              >
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-ink">{item.title}</p>
                  <p className="text-sm text-ink-soft">{item.detail}</p>
                  {warnings.length > 0 && (
                    <ul className="mt-1 text-sm text-warning" aria-label="Clash warnings">
                      {warnings.map((w) => (
                        <li key={w}>⚠ {w}</li>
                      ))}
                    </ul>
                  )}
                </div>
                <div className="flex flex-wrap gap-2">
                  {item.kind === 'unassigned_employees' && canAct('people.assign_manager', user.role) && (
                    <Button className="min-h-10" onClick={() => setAssigning((item.meta.employees as AssignTarget[] | undefined) ?? [])}>
                      Assign<span className="sr-only"> a reporting manager: {item.title}</span>
                    </Button>
                  )}
                  {buttons.map((action) => (
                    <Button
                      key={action.key}
                      variant={action.danger ? 'ghost' : 'primary'}
                      className="min-h-10"
                      onClick={() => open(item, action)}
                    >
                      {action.label}
                      <span className="sr-only"> for {item.title}</span>
                    </Button>
                  ))}
                  {item.link && canOpen(item.link) && (
                    <Link to={item.link} className={buttonClass('secondary', 'min-h-10')}>
                      Open<span className="sr-only"> {item.title}</span>
                    </Link>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {assigning && (
        <AssignManagerDialog people={assigning} onClose={() => setAssigning(null)} onDone={(text) => setResult({ ok: true, text })} />
      )}
      {pending && (
        <ConfirmDialog
          title={pending.action.confirm(pending.item)}
          okLabel={pending.action.okLabel ?? 'OK'}
          danger={pending.action.danger}
          okDisabled={tooShort || needsDue}
          onCancel={() => setPending(null)}
          onConfirm={() => {
            if (tooShort || needsDue) return;
            const p = pending;
            setPending(null);
            run.mutate({ ...p, input: { reason: reason.trim(), due } });
          }}
        >
          {field && (
            <div className="flex flex-col gap-3">
              {field.choices ? (
                <SelectField label={field.label} value={reason} onChange={(e) => setReason(e.target.value)} required>
                  <option value="">Choose a reason</option>
                  {field.choices.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </SelectField>
              ) : (
                <TextAreaField
                  label={field.label}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  hint={`At least ${field.min} characters.`}
                  required
                />
              )}
              {field.dueDate && <TextField label="Due date" type="date" value={due} onChange={(e) => setDue(e.target.value)} required />}
            </div>
          )}
        </ConfirmDialog>
      )}
    </section>
  );
}

function ChartCard({ section }: { section: Section }) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  const id = `dash-chart-${section.key}`;
  const hasRows = section.rows.length > 0 && !!section.chart;
  return (
    <section aria-labelledby={id} className="glass flex flex-col rounded-xl2 p-4">
      <div className="mb-2 flex items-start justify-between gap-2">
        <div>
          <h3 id={id} className="font-display text-lg font-semibold text-ink">
            {section.title}
          </h3>
          <p className="text-sm text-ink-soft">{section.summary}</p>
        </div>
        {hasRows && (
          <div role="group" aria-label={`${section.title}: view`} className="flex shrink-0 gap-1">
            <Button
              variant={view === 'chart' ? 'secondary' : 'ghost'}
              className="min-h-9 px-2 text-xs"
              aria-pressed={view === 'chart'}
              onClick={() => setView('chart')}
            >
              Chart
            </Button>
            <Button
              variant={view === 'table' ? 'secondary' : 'ghost'}
              className="min-h-9 px-2 text-xs"
              aria-pressed={view === 'table'}
              onClick={() => setView('table')}
            >
              Table
            </Button>
          </div>
        )}
      </div>
      {!hasRows ? (
        <p className="rounded-xl bg-canvas/60 px-3 py-6 text-center text-sm text-muted">
          Nothing to chart yet. Numbers appear here as the work happens.
        </p>
      ) : view === 'chart' ? (
        <ChartBlock section={section} />
      ) : (
        <TableBlock section={section} />
      )}
    </section>
  );
}

export function ChartGrid({ charts }: { charts: Section[] }) {
  if (charts.length === 0) return null;
  return (
    <section aria-labelledby="charts-heading" className="mb-8">
      <h2 id="charts-heading" className="mb-3 font-display text-xl font-semibold text-ink">
        Trends
      </h2>
      <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-3">
        {charts.map((c) => (
          <ChartCard key={c.key} section={c} />
        ))}
      </div>
    </section>
  );
}

export interface QuickAction {
  to: string;
  label: string;
  icon: AnyIcon;
}

/** Every operation the role can perform, as links. Pages the role may not open are left out. */
export function QuickActions({ items }: { items: QuickAction[] }) {
  const { user } = useAuth();
  const visible = useMemo(
    () =>
      items.filter((a) => {
        const route = matchRoute(a.to);
        return !!user && !!route && canVisit(route, user.role);
      }),
    [items, user],
  );
  if (visible.length === 0) return null;
  return (
    <section aria-labelledby="quick-heading" className="mb-8">
      <h2 id="quick-heading" className="mb-3 font-display text-xl font-semibold text-ink">
        Quick actions
      </h2>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
        {visible.map((a) => (
          <li key={a.to + a.label}>
            <Link
              to={a.to}
              className="glass lift flex min-h-20 flex-col justify-between gap-2 rounded-xl2 p-3 text-sm font-semibold text-ink hover:text-primary-strong"
            >
              <Icon name={a.icon} className="h-5 w-5 text-primary-strong" />
              {a.label}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

const WHEN = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'Asia/Kolkata',
});

export function RecentActivity({ items, title = 'Recent activity' }: { items: Activity[]; title?: string }) {
  return (
    <section aria-labelledby="recent-heading" className="glass mb-8 rounded-xl2 p-4">
      <h2 id="recent-heading" className="font-display text-xl font-semibold text-ink">
        {title}
      </h2>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-muted">No activity yet. Updates appear here as they happen.</p>
      ) : (
        <ol className="mt-3 flex flex-col divide-y divide-ink/10">
          {items.map((a) => (
            <li key={a.id} className="flex items-start justify-between gap-3 py-2 text-sm">
              {a.link && canOpen(a.link) ? (
                <Link to={a.link} className="text-ink hover:text-primary-strong hover:underline">
                  {a.title}
                </Link>
              ) : (
                <span className="text-ink">{a.title}</span>
              )}
              <time className="shrink-0 text-xs text-muted" dateTime={a.at}>
                {WHEN.format(new Date(a.at))}
              </time>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

/** The shared middle of every dashboard: briefing, Needs you, KPIs, charts, quick actions, recent activity. */
export function DashboardBody({
  data,
  quick,
  before,
  between,
  after,
  needsEmpty,
}: {
  data: DashboardData;
  quick: QuickAction[];
  before?: ReactNode;
  between?: ReactNode;
  after?: ReactNode;
  needsEmpty?: ReactNode;
}) {
  return (
    <>
      <BriefingCard data={data} />
      {before}
      <KpiTiles kpis={data.kpis} />
      <NeedsYou data={data} empty={needsEmpty} />
      {between}
      <ChartGrid charts={data.charts} />
      <QuickActions items={quick} />
      {after}
      <RecentActivity items={data.recent} />
    </>
  );
}
