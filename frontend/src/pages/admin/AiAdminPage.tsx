import { useEffect, useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Button, Card, ErrorNote, PageHeader, PageLoader, StatTile, SuccessNote, TextField } from '@/components/ui';
import type { AiSettings, AiUsage } from '@/lib/ai';
import { api, ApiError } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';

const AGENT_LABELS: Record<string, string> = {
  hiring: 'Hiring (jobs, applications, pipeline)',
  onboarding: 'Onboarding (joining documents, checklist)',
  employee: 'Employee self-service (leave, policies)',
  performance: 'Team (attendance and leave of direct reports)',
  payroll: 'Payroll (your own payslip only)',
  admin: 'Admin (AI usage)',
  hr: 'HR (onboarding tracker, document checker, compliance flags, offer letter drafts)',
};

type NumberKey =
  | 'per_user_daily_requests'
  | 'global_daily_requests'
  | 'monthly_budget_inr'
  | 'timeout_seconds'
  | 'retries'
  | 'breaker_failures'
  | 'breaker_cooldown_seconds'
  | 'max_tool_calls'
  | 'max_output_tokens'
  | 'memory_turns';

const NUMBERS: { key: NumberKey; label: string; hint: string }[] = [
  { key: 'per_user_daily_requests', label: 'Questions per person per day', hint: 'Over this, the person gets basic mode.' },
  { key: 'global_daily_requests', label: 'Questions per day, everyone', hint: 'Over this, everyone gets basic mode.' },
  { key: 'monthly_budget_inr', label: 'Monthly budget (rupees)', hint: 'Reaching it switches AI off until next month.' },
  { key: 'timeout_seconds', label: 'Timeout (seconds)', hint: '2 to 120.' },
  { key: 'retries', label: 'Retries', hint: '0 to 3.' },
  { key: 'breaker_failures', label: 'Failures before pausing', hint: 'Circuit breaker.' },
  { key: 'breaker_cooldown_seconds', label: 'Pause after failures (seconds)', hint: 'Basic mode meanwhile.' },
  { key: 'max_tool_calls', label: 'Tool calls per question', hint: '1 to 8.' },
  { key: 'max_output_tokens', label: 'Longest answer (tokens)', hint: '64 to 4000.' },
  { key: 'memory_turns', label: 'Conversation turns remembered', hint: '0 turns off memory.' },
];

function Switch({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return (
    <label className="flex items-start gap-2 text-sm text-ink">
      <input type="checkbox" className="mt-0.5 h-4 w-4" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {label}
        {hint && <span className="block text-xs text-muted">{hint}</span>}
      </span>
    </label>
  );
}

function SettingsForm({ initial }: { initial: AiSettings }) {
  const client = useQueryClient();
  const [form, setForm] = useState(initial);
  const [saved, setSaved] = useState(false);
  useEffect(() => setForm(initial), [initial]);
  const save = useMutation({
    mutationFn: (body: Partial<AiSettings>) => api<AiSettings>('/ai/settings', { method: 'PUT', body }),
    onSuccess: (data) => {
      client.setQueryData(['ai-settings'], data);
      void client.invalidateQueries({ queryKey: ['ai-status'] });
      setSaved(true);
    },
  });
  const fieldErrors = save.error instanceof ApiError ? save.error.fieldErrors : {};
  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    setSaved(false);
    const body: Partial<AiSettings> = { enabled: form.enabled, agents: form.agents, embeddings_enabled: form.embeddings_enabled };
    for (const { key } of NUMBERS) (body as Record<string, unknown>)[key] = form[key];
    save.mutate(body);
  };
  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-6">
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Switches</h2>
        <p className="mt-1 text-sm text-muted">
          Everything starts off. When AI is off, fails or hits a limit, HIRA quietly answers with its rule-based mode.
        </p>
        <div className="mt-3 flex flex-col gap-3">
          <Switch
            label="Use the AI service for HIRA"
            hint="Master switch. Each person accepts a notice first."
            checked={form.enabled}
            onChange={(v) => setForm({ ...form, enabled: v })}
          />
          <fieldset className="flex flex-col gap-2">
            <legend className="text-sm font-semibold text-ink">Specialist agents</legend>
            {Object.keys(form.agents).map((agent) => (
              <Switch
                key={agent}
                label={AGENT_LABELS[agent] ?? agent}
                checked={form.agents[agent]}
                onChange={(v) => setForm({ ...form, agents: { ...form.agents, [agent]: v } })}
              />
            ))}
          </fieldset>
          <Switch
            label="Embeddings for knowledge search"
            hint="Off: keyword search. Run ai_reindex after switching on."
            checked={form.embeddings_enabled}
            onChange={(v) => setForm({ ...form, embeddings_enabled: v })}
          />
        </div>
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold text-ink">Limits</h2>
        <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2">
          {NUMBERS.map(({ key, label, hint }) => (
            <TextField
              key={key}
              label={label}
              hint={hint}
              inputMode="numeric"
              value={String(form[key])}
              error={fieldErrors[key]}
              onChange={(e) => setForm({ ...form, [key]: key === 'monthly_budget_inr' ? e.target.value : Number(e.target.value) || 0 })}
            />
          ))}
        </div>
      </Card>
      {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
      {saved && <SuccessNote>Saved. The change is in the audit log.</SuccessNote>}
      <Button type="submit" className="self-start" disabled={save.isPending}>
        Save AI settings
      </Button>
    </form>
  );
}

function UsageCard({ usage }: { usage: AiUsage }) {
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold text-ink">Usage, last {usage.days} days</h2>
      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Questions" value={usage.turns} />
        <StatTile label="Tokens in" value={usage.input_tokens} />
        <StatTile label="Tokens out" value={usage.output_tokens} />
        <StatTile label="Spend this month (Rs)" value={usage.month_spend_inr} />
      </div>
      <p className="mt-3 text-sm text-ink-soft">
        {Object.entries(usage.by_outcome)
          .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`)
          .join(' · ') || 'No questions yet.'}
        {usage.breaker_open && ' · Paused after repeated failures (basic mode meanwhile).'}
      </p>
      {usage.recent.length > 0 && (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Recent questions (no question text is stored)</caption>
            <thead className="text-xs text-muted">
              <tr>
                <th scope="col" className="py-1 pr-3">
                  When
                </th>
                <th scope="col" className="py-1 pr-3">
                  Role
                </th>
                <th scope="col" className="py-1 pr-3">
                  Agent
                </th>
                <th scope="col" className="py-1 pr-3">
                  Tools
                </th>
                <th scope="col" className="py-1 pr-3">
                  Outcome
                </th>
                <th scope="col" className="py-1">
                  Time
                </th>
              </tr>
            </thead>
            <tbody>
              {usage.recent.map((r) => (
                <tr key={r.at + r.agent + r.latency_ms} className="border-t border-ink/10">
                  <td className="py-1 pr-3">{formatDate(r.at)}</td>
                  <td className="py-1 pr-3">{r.role}</td>
                  <td className="py-1 pr-3">{r.agent || '—'}</td>
                  <td className="py-1 pr-3">{r.tools.join(', ') || '—'}</td>
                  <td className="py-1 pr-3">{r.outcome}</td>
                  <td className="py-1">{r.latency_ms} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

/** Prompt 8: the admin's AI switches, caps and usage. Provider keys are never shown, only "set" or "missing". */
export function AiAdminPage() {
  useDocumentTitle('HIRA AI settings');
  const settings = useQuery({ queryKey: ['ai-settings'], queryFn: () => api<AiSettings>('/ai/settings') });
  const usage = useQuery({ queryKey: ['ai-usage'], queryFn: () => api<AiUsage>('/ai/usage') });
  const s = settings.data;
  return (
    <>
      <PageHeader
        title="HIRA AI settings"
        intro="The AI drafts and explains; rules engines and people decide. Every change here is audited."
      />
      {settings.isPending && <PageLoader />}
      {settings.isError && <ErrorNote onRetry={() => void settings.refetch()}>Could not load the AI settings.</ErrorNote>}
      {s && (
        <div className="flex flex-col gap-6">
          <section aria-labelledby="ai-provider" className="glass rounded-xl2 p-4 text-sm">
            <h2 id="ai-provider" className="font-semibold text-ink">
              Provider
            </h2>
            <p className="mt-1 text-ink-soft">
              {[
                `chat: ${s.provider}${s.chat_model ? ` (${s.chat_model})` : ''}`,
                `embeddings: ${s.embed_provider}`,
                `key ${s.provider_key}`,
                s.budget_shutoff_month ? `switched off for ${s.budget_shutoff_month} (budget reached)` : 'within budget',
              ].join(' · ')}
            </p>
            <p className="mt-1 text-xs text-muted">Keys live only in backend/.env on the server.</p>
          </section>
          <SettingsForm initial={s} />
          {usage.data && <UsageCard usage={usage.data} />}
        </div>
      )}
    </>
  );
}
