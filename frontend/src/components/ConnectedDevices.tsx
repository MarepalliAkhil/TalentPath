import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation, useNavigate } from 'react-router-dom';
import { Button, Card, ErrorNote, SuccessNote } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { errorText } from '@/lib/pipeline';

interface Device {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  scope_labels: string[];
  browser?: string;
  created_at: string;
  renewed_at?: string | null;
  renew_due?: boolean;
  expires_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  active: boolean;
}

/**
 * D-175: Connected devices. "Connect browser extension" shows a 6-digit code (5 minutes, single
 * use) to type into the TalentPath extension; each paired browser is listed with its last use and
 * can be revoked here at once.
 */
export function ConnectedDevices() {
  const client = useQueryClient();
  const [code, setCode] = useState<{ code: string; expires_at: string } | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const devices = useQuery({
    queryKey: ['ext-devices'],
    queryFn: () => api<{ results: Device[]; max_devices: number }>('/ext/devices'),
  });
  const pair = useMutation({
    mutationFn: () => api<{ code: string; expires_at: string }>('/ext/devices/pair-code', { method: 'POST' }),
    onSuccess: setCode,
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api<Device>(`/ext/devices/${id}/revoke`, { method: 'POST', body: { confirm: true } }),
    onSuccess: () => {
      setConfirming(null);
      void client.invalidateQueries({ queryKey: ['ext-devices'] });
    },
  });
  // D-182: the dashboard card's "Get pairing code" (?pair=1) and "Manage" land here: scroll to this
  // section, highlight it briefly and, for ?pair=1, make a fresh code at once (only once per visit).
  const location = useLocation();
  const navigate = useNavigate();
  const section = useRef<HTMLDivElement>(null);
  const handled = useRef('');
  const [highlight, setHighlight] = useState(false);
  const wantsCode = new URLSearchParams(location.search).get('pair') === '1';
  const wantsSection = wantsCode || location.hash === '#connected-devices';
  const makeCode = useRef(pair.mutate);
  makeCode.current = pair.mutate;
  useEffect(() => {
    if (!wantsSection || handled.current === location.key) return;
    handled.current = location.key;
    section.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    section.current?.querySelector<HTMLElement>('h2')?.focus({ preventScroll: true });
    setHighlight(true);
    if (wantsCode) {
      makeCode.current();
      navigate({ pathname: location.pathname, hash: '#connected-devices' }, { replace: true });
    }
  }, [wantsSection, wantsCode, location.key, location.pathname, navigate]);
  useEffect(() => {
    if (!highlight) return;
    const timer = setTimeout(() => setHighlight(false), 2_500);
    return () => clearTimeout(timer);
  }, [highlight]);
  const active = devices.data?.results.filter((d) => d.active) ?? [];
  const past = devices.data?.results.filter((d) => !d.active) ?? [];
  return (
    <div
      ref={section}
      data-testid="connected-devices"
      data-highlight={highlight ? 'true' : undefined}
      className={`rounded-xl2 transition-shadow duration-500 ${highlight ? 'ring-4 ring-accent/60' : ''}`}
    >
      <Card>
        <h2 tabIndex={-1} id="connected-devices" className="section-anchor font-display text-lg font-semibold text-ink">
          Connected devices
        </h2>
        <p className="mt-1 text-sm text-muted">
          The TalentPath browser extension shows your notifications, quick actions and messages in Chrome or Edge. It can do only what your
          role can do here, and never user management, pay, payroll finalisation, permissions or AI settings. It never sees your password.
        </p>
        <div className="mt-3 flex flex-col gap-2">
          <Button className="self-start" disabled={pair.isPending} onClick={() => pair.mutate()}>
            Connect browser extension
          </Button>
          {code && (
            <div className="rounded-xl2 bg-primary-soft p-4" role="status" aria-live="polite">
              <p className="text-sm text-ink">Type this code into the extension&apos;s Pair screen:</p>
              <p className="mt-1 font-mono text-3xl font-bold tracking-[0.3em] text-ink" data-testid="pair-code">
                {code.code}
              </p>
              <p className="mt-1 text-xs text-muted">
                It works once and expires at {new Date(code.expires_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}.
                Never share it.
              </p>
            </div>
          )}
          {pair.isError && <ErrorNote>{errorText(pair.error)}</ErrorNote>}
        </div>
        {devices.isError && <ErrorNote onRetry={() => void devices.refetch()}>We could not load your devices.</ErrorNote>}
        {active.length > 0 && (
          <ul className="mt-4 flex flex-col gap-2" aria-label="Connected devices">
            {active.map((d) => (
              <li key={d.id} className="glass-strong flex flex-col gap-2 rounded-xl2 p-3 sm:flex-row sm:items-center">
                <div className="mr-auto">
                  <p className="text-sm font-semibold text-ink">
                    {d.name}
                    {d.browser && <span className="font-normal text-muted"> · {d.browser} (approximate)</span>}
                  </p>
                  <p className="text-xs text-muted">
                    Connected {formatDate(d.created_at)} · last used {d.last_used_at ? formatDate(d.last_used_at) : 'not yet'} · expires{' '}
                    {formatDate(d.expires_at)}
                    {d.renew_due ? ' · renews automatically on its next check' : ''}
                  </p>
                  <p className="text-xs text-muted">Can: {d.scope_labels.join(', ')}</p>
                </div>
                {confirming === d.id ? (
                  <div className="flex gap-2">
                    <Button variant="danger" disabled={revoke.isPending} onClick={() => revoke.mutate(d.id)}>
                      Revoke now
                    </Button>
                    <Button variant="ghost" onClick={() => setConfirming(null)}>
                      Keep
                    </Button>
                  </div>
                ) : (
                  <Button variant="secondary" aria-label={`Revoke ${d.name}`} onClick={() => setConfirming(d.id)}>
                    Revoke
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
        {revoke.isSuccess && (
          <div className="mt-3">
            <SuccessNote>Revoked. That browser is signed out of TalentPath now.</SuccessNote>
          </div>
        )}
        {revoke.isError && <ErrorNote>{errorText(revoke.error)}</ErrorNote>}
        {past.length > 0 && (
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer font-semibold text-primary-strong">Revoked or expired ({past.length})</summary>
            <ul className="mt-2 flex flex-col gap-1 text-muted">
              {past.map((d) => (
                <li key={d.id}>
                  {d.name} · {d.revoked_at ? `revoked ${formatDate(d.revoked_at)}` : `expired ${formatDate(d.expires_at)}`}
                </li>
              ))}
            </ul>
          </details>
        )}
      </Card>
    </div>
  );
}
