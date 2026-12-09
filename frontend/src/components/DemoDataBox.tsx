import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ConfirmDialog } from './ConfirmDialog';
import { Button, TextField } from './ui';
import { Icon } from './Icon';
import { ApiError, api } from '@/lib/api';

/** Demo data prompt: GET/POST /api/admin/demo-data (admin only). */
export interface DemoDataStatus {
  rows: { key: string; label: string; count: number; minimum: number; ok: boolean }[];
  complete: boolean;
  /** Demo roles whose "Try as" account is missing (D-161); empty when all six exist. */
  try_accounts_missing?: string[];
  missing_stages: string[];
  applications: number;
  demo_mode: boolean;
  can_reset: boolean;
  blocked_reason: string;
  reset: { state: 'idle' | 'running' | 'done' | 'failed'; started_at: string | null; finished_at: string | null; message: string };
}

const STATE_TEXT: Record<DemoDataStatus['reset']['state'], string> = {
  idle: '',
  running: 'Rebuilding the demo data. This takes about a minute; the page updates by itself.',
  done: 'The demo data was rebuilt.',
  failed: 'The last reset stopped and changed nothing.',
};

/** The admin dashboard's Demo data box: what demo data exists, and a guarded "Reset demo data". */
export function DemoDataBox() {
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState('');
  const [typoError, setTypoError] = useState('');
  const status = useQuery({
    queryKey: ['demo-data'],
    queryFn: () => api<DemoDataStatus>('/admin/demo-data'),
    refetchInterval: (q) => (q.state.data?.reset.state === 'running' ? 3000 : false),
  });
  const reset = useMutation({
    mutationFn: () => api<{ state: string }>('/admin/demo-data', { method: 'POST', body: { confirm: typed.trim() } }),
    onSuccess: () => {
      setAsking(false);
      setTyped('');
      void client.invalidateQueries({ queryKey: ['demo-data'] });
    },
  });
  const d = status.data;
  const missing = d ? d.rows.filter((r) => !r.ok) : [];
  const running = d?.reset.state === 'running';
  const resetError =
    typoError || (reset.error instanceof ApiError ? reset.error.message : reset.error ? 'The reset could not be started.' : '');

  return (
    <section aria-labelledby="demo-heading" className="glass mb-8 rounded-xl2 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="demo-heading" className="font-display text-xl font-semibold text-ink">
            Demo data
          </h2>
          <p className="mt-1 max-w-prose text-sm text-ink-soft">
            Fictional accounts on the reserved <code>.example</code> domains and everything they own. A reset rebuilds only these; real
            accounts, including yours, are never deleted or changed.
          </p>
        </div>
        <Button variant="danger" onClick={() => setAsking(true)} disabled={!d?.can_reset || running}>
          Reset demo data
        </Button>
      </div>
      {status.isPending && <p className="mt-3 text-sm text-muted">Counting the demo data…</p>}
      {status.isError && <p className="mt-3 text-sm text-danger">The demo data status could not be loaded.</p>}
      {d && (
        <>
          <p className="mt-3 text-sm font-semibold text-ink" role="status">
            {d.complete
              ? 'Complete: every area has demo data.'
              : `${missing.length} ${missing.length === 1 ? 'area needs' : 'areas need'} demo data: run python manage.py seed_demo.`}
          </p>
          {(d.try_accounts_missing?.length ?? 0) > 0 && (
            <p className="mt-1 text-sm text-danger" data-testid="try-accounts-missing">
              The Try it buttons on For recruiters need the demo accounts ({d.try_accounts_missing!.join(', ')} missing). Run seed_demo:{' '}
              <code>python manage.py seed_demo</code>
            </p>
          )}
          {!d.can_reset && d.blocked_reason && <p className="mt-1 text-sm text-ink-soft">{d.blocked_reason}</p>}
          {d.reset.state !== 'idle' && (
            <p className={`mt-1 text-sm ${d.reset.state === 'failed' ? 'text-danger' : 'text-ink-soft'}`} aria-live="polite">
              {STATE_TEXT[d.reset.state]} {d.reset.state === 'failed' && d.reset.message}
            </p>
          )}
          <details className="mt-3">
            <summary className="cursor-pointer text-sm font-semibold text-primary-strong">What is there ({d.rows.length} areas)</summary>
            <ul className="mt-2 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
              {d.rows.map((r) => (
                <li key={r.key} className="flex items-center gap-2">
                  <Icon name={r.ok ? 'check' : 'close'} className={`h-4 w-4 shrink-0 ${r.ok ? 'text-success' : 'text-danger'}`} />
                  <span className="text-ink-soft">
                    {r.label}: <span className="tabular-nums text-ink">{r.count}</span>
                    <span className="sr-only">{r.ok ? ', enough' : `, needs at least ${r.minimum}`}</span>
                  </span>
                </li>
              ))}
            </ul>
          </details>
        </>
      )}
      {asking && (
        <ConfirmDialog
          title="Reset the demo data?"
          okLabel="Reset demo data"
          danger
          busy={reset.isPending}
          error={resetError}
          onCancel={() => {
            setAsking(false);
            setTyped('');
            setTypoError('');
            reset.reset();
          }}
          onConfirm={() => {
            if (typed.trim() !== 'RESET') {
              setTypoError('Type RESET in capital letters to confirm.');
              return;
            }
            setTypoError('');
            reset.mutate();
          }}
        >
          <p>
            Every demo account and its data are removed and built again. Anyone signed in with a demo account is signed out. Real accounts
            are not touched. If a real record would change, the reset stops and nothing changes.
          </p>
          <div className="mt-3">
            <TextField label="Type RESET to confirm" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
          </div>
        </ConfirmDialog>
      )}
    </section>
  );
}
