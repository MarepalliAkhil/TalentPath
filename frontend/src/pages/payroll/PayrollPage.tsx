import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { Dialog } from '@/components/Dialog';
import { Button, EmptyState, ErrorNote, PageHeader, PageLoader, StatusBadge, TextAreaField, TextField } from '@/components/ui';
import { ChartBlock, TableBlock } from '@/pages/growth/AnalyticsPage';
import { api, qs } from '@/lib/api';
import type { Section } from '@/lib/growth';
import { useDocumentTitle } from '@/lib/hooks';
import type {
  AnomalyFlag,
  Correction,
  PayrollLine,
  PayrollMonth,
  PayrollOverview,
  PayrollRun,
  RatePreview,
  TeamPayRow,
} from '@/lib/payroll';
import { hoursFromMinutes, rupees } from '@/lib/payroll';
import { errorText } from '@/lib/pipeline';

function lastMonth(): string {
  const now = new Date(Date.now() + 330 * 60_000);
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
  return d.toISOString().slice(0, 7);
}

// ---------------------------------------------------------------- my payslips
function MyPayslips() {
  const data = useQuery({ queryKey: ['payslips'], queryFn: () => api<{ results: PayrollLine[] }>('/payroll/payslips') });
  if (data.isPending) return <PageLoader />;
  if (data.isError) return <ErrorNote onRetry={() => void data.refetch()}>We could not load your payslips.</ErrorNote>;
  const rows = data.data.results;
  if (!rows.length)
    return (
      <EmptyState title="No payslips yet">
        Payslips appear here once a month is finalised (your manager submits, HR approves, admin locks).
      </EmptyState>
    );
  return (
    <div className="glass overflow-x-auto rounded-xl2" role="region" aria-label="My payslips" tabIndex={0}>
      <table className="w-full min-w-[36rem] text-left text-sm">
        <caption className="sr-only">My payslips</caption>
        <thead className="sticky top-0 bg-white">
          <tr className="border-b border-ink/10 text-muted">
            {['Month', 'Paid days', 'Loss-of-pay days', 'Net pay', 'Payslip'].map((h) => (
              <th key={h} scope="col" className="px-3 py-2 font-semibold">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((p) => (
            <tr key={p.id} className="border-b border-ink/5">
              <th scope="row" className="px-3 py-2 font-medium text-ink">
                {p.month_label}
              </th>
              <td className="px-3 py-2 tabular-nums">{p.paid_days}</td>
              <td className="px-3 py-2 tabular-nums">{p.lop_days}</td>
              <td className="px-3 py-2 tabular-nums">{rupees(p.corrections_total ? p.net_after_corrections : p.net)}</td>
              <td className="px-3 py-2">
                <Link to={`/payroll/payslips/${p.id}`} className="font-semibold text-primary-strong underline">
                  Open<span className="sr-only"> the payslip for {p.month_label}</span>
                </Link>
                {' · '}
                <a href={`/api/payroll/payslips/${p.id}/pdf`} className="font-semibold text-primary-strong underline" download>
                  PDF<span className="sr-only"> for {p.month_label}</span>
                </a>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------- monthly pay entry
function PayDialog({ person, onClose }: { person: TeamPayRow; onClose: () => void }) {
  const client = useQueryClient();
  const [amount, setAmount] = useState(person.pay.monthly_in_hand ? String(person.pay.monthly_in_hand / 100) : '');
  const [sure, setSure] = useState(false);
  const preview = useMutation({
    mutationFn: () => api<RatePreview>(`/payroll/pay/${person.id}/preview`, { method: 'POST', body: { monthly_in_hand: amount } }),
  });
  const save = useMutation({
    mutationFn: () => api(`/payroll/pay/${person.id}`, { method: 'PUT', body: { monthly_in_hand: amount, confirm: true } }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['payroll'] });
      onClose();
    },
    onError: () => setSure(false),
  });
  const p = preview.data;
  if (sure && p) {
    return (
      <ConfirmDialog
        title={`Save ${p.monthly_text} a month for ${person.name}?`}
        busy={save.isPending}
        error={save.isError ? errorText(save.error) : undefined}
        onCancel={() => setSure(false)}
        onConfirm={() => save.mutate()}
      >
        Hourly rate {p.hourly_text}, daily rate {p.daily_text}. Draft payroll uses it straight away; finalised months do not change.
      </ConfirmDialog>
    );
  }
  return (
    <Dialog title={`Monthly in-hand pay: ${person.name}`} onClose={onClose}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          preview.mutate();
        }}
      >
        <TextField
          label="Monthly in-hand pay (INR)"
          inputMode="decimal"
          value={amount}
          onChange={(e) => {
            setAmount(e.target.value);
            preview.reset();
          }}
          hint="Calculation only: TalentPath never pays anyone. Stored encrypted; seen by the employee, you and admin."
          error={preview.isError ? errorText(preview.error) : undefined}
          required
        />
        {p && (
          <div className="rounded-xl bg-canvas p-3 text-sm" role="status">
            <p>
              Hourly rate <strong>{p.hourly_text}</strong> = {p.explanation}
            </p>
            <p>
              Daily rate <strong>{p.daily_text}</strong> (monthly pay / {p.policy.working_days_per_month} working days)
            </p>
          </div>
        )}
        <div className="flex gap-2">
          {p ? (
            <Button type="button" onClick={() => setSure(true)}>
              Save
            </Button>
          ) : (
            <Button type="submit" disabled={!amount || preview.isPending}>
              Show the rates
            </Button>
          )}
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function TeamPay({ team }: { team: TeamPayRow[] }) {
  const [editing, setEditing] = useState<TeamPayRow | null>(null);
  return (
    <section className="glass mb-6 rounded-xl2 p-5" aria-labelledby="pay-heading">
      <h2 id="pay-heading" className="mb-1 font-display text-xl font-semibold text-ink">
        Monthly pay
      </h2>
      <p className="mb-3 text-sm text-ink-soft">
        When someone joins, enter their monthly in-hand pay; the rates are shown before you save.
      </p>
      <ul className="flex flex-col divide-y divide-ink/5">
        {team.map((p) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span>
              <span className="font-semibold text-ink">{p.name}</span> <span className="text-muted">{p.designation}</span>
            </span>
            <span className="flex items-center gap-3">
              {p.pay.set ? (
                <span className="tabular-nums">{p.pay.monthly_text}</span>
              ) : (
                <StatusBadge status="rejected" label="Pay not entered" />
              )}
              <Button variant={p.pay.set ? 'ghost' : 'primary'} className="min-h-9 px-3" onClick={() => setEditing(p)}>
                {p.pay.set ? 'Change' : 'Enter pay'}
                <span className="sr-only"> for {p.name}</span>
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {editing && <PayDialog person={editing} onClose={() => setEditing(null)} />}
    </section>
  );
}

// ---------------------------------------------------------------- lines, adjustments and corrections
function EditLine({ line, onClose }: { line: PayrollLine; onClose: () => void }) {
  const client = useQueryClient();
  const [adjustment, setAdjustment] = useState(line.adjustment ? String(line.adjustment / 100) : '');
  const [reason, setReason] = useState(line.adjustment_reason);
  const [overtime, setOvertime] = useState(line.approved_overtime_minutes ? String(line.approved_overtime_minutes / 60) : '');
  const save = useMutation({
    mutationFn: () =>
      api(`/payroll/lines/${line.id}`, {
        method: 'PATCH',
        body: { adjustment: adjustment || '0', reason, ...(line.policy.overtime_enabled ? { overtime_hours: overtime || '0' } : {}) },
      }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['payroll'] });
      onClose();
    },
  });
  return (
    <Dialog title={`Edit ${line.employee.name}'s line`} onClose={onClose}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <TextField
          label="Adjustment (INR, use a minus sign to deduct)"
          inputMode="decimal"
          value={adjustment}
          onChange={(e) => setAdjustment(e.target.value)}
        />
        <TextAreaField
          label="Reason (required for an adjustment)"
          rows={2}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint="At least 10 characters. Recorded in the audit log."
        />
        {line.policy.overtime_enabled && (
          <TextField
            label={`Approved overtime hours (recorded: ${hoursFromMinutes(line.overtime_minutes)})`}
            inputMode="decimal"
            value={overtime}
            onChange={(e) => setOvertime(e.target.value)}
          />
        )}
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <div className="flex gap-2">
          <Button type="submit" disabled={save.isPending}>
            Save
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function AskCorrection({ line, onClose }: { line: PayrollLine; onClose: () => void }) {
  const client = useQueryClient();
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const save = useMutation({
    mutationFn: () => api(`/payroll/lines/${line.id}/corrections`, { method: 'POST', body: { amount, reason } }),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ['payroll'] });
      onClose();
    },
  });
  return (
    <Dialog title={`Ask admin for a correction: ${line.employee.name}`} onClose={onClose}>
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <p className="text-sm text-ink-soft">
          This month is finalised and locked. An approved correction is added to the payslip as its own line.
        </p>
        <TextField
          label="Amount (INR, minus to deduct)"
          inputMode="decimal"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          required
        />
        <TextAreaField
          label="Reason"
          rows={2}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          hint="At least 10 characters."
          required
        />
        {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        <div className="flex gap-2">
          <Button type="submit" disabled={save.isPending}>
            Send to admin
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function RunCard({ run }: { run: PayrollRun }) {
  const client = useQueryClient();
  const [editing, setEditing] = useState<PayrollLine | null>(null);
  const [correcting, setCorrecting] = useState<PayrollLine | null>(null);
  const [sure, setSure] = useState<'submit' | 'finalise' | null>(null);
  const finalise = useMutation({
    mutationFn: (step: 'submit' | 'finalise') => api(`/payroll/runs/${run.id}/${step}`, { method: 'POST', body: { confirm: true } }),
    onSuccess: () => {
      setSure(null);
      void client.invalidateQueries({ queryKey: ['payroll'] });
    },
    onError: () => setSure(null),
  });
  const overtime = run.lines.some((l) => l.policy.overtime_enabled);
  const id = `run-${run.id}`;
  return (
    <section className="glass mb-6 min-w-0 rounded-xl2 p-5" aria-labelledby={id}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 id={id} className="font-display text-lg font-semibold text-ink">
            {run.manager}: {run.month_label}
          </h3>
          <p className="text-sm text-muted">
            {run.lines.length} people · net {rupees(run.totals.net)} · paid days {run.totals.paid_days} · loss-of-pay days{' '}
            {run.totals.lop_days} · {hoursFromMinutes(run.totals.minutes_worked)} hours
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={run.status === 'finalised' ? 'offer' : 'applied'} label={run.status_label} />
          {run.status === 'draft' && run.can_edit && (
            <Button onClick={() => setSure('submit')} disabled={!run.can_submit}>
              Submit to HR<span className="sr-only"> {run.month_label}</span>
            </Button>
          )}
          {run.can_finalise && (
            <Button onClick={() => setSure('finalise')}>
              Finalise and lock<span className="sr-only"> {run.month_label}</span>
            </Button>
          )}
        </div>
      </div>
      {run.returned_reason && run.status === 'draft' && (
        <p className="mb-2 rounded-xl border border-danger/30 bg-danger-soft px-3 py-2 text-sm text-danger">
          HR returned this payroll: {run.returned_reason}
        </p>
      )}
      {run.finalise_blocker && run.status === 'draft' && <p className="mb-2 text-sm text-ink-soft">{run.finalise_blocker}</p>}
      {run.status !== 'draft' && (
        <p className="mb-2 text-sm text-ink-soft">
          {run.submitted_by ? `Submitted by ${run.submitted_by}. ` : ''}
          {run.hr_approved_by ? `Approved by ${run.hr_approved_by} (HR). ` : run.status === 'submitted' ? 'Waiting for HR. ' : ''}
          {run.finalised_by
            ? `Finalised by ${run.finalised_by}. Locked: changes need a correction approved by admin.`
            : run.status === 'approved'
              ? 'Waiting for admin to finalise and lock.'
              : ''}
        </p>
      )}
      {finalise.isError && <ErrorNote>{errorText(finalise.error)}</ErrorNote>}
      <div
        className="max-h-[60vh] overflow-auto"
        role="region"
        aria-label={`Payroll lines, ${run.manager}, ${run.month_label}`}
        tabIndex={0}
      >
        <table className="w-full min-w-[60rem] text-left text-sm">
          <caption className="sr-only">Payroll lines for {run.month_label}, amounts in INR</caption>
          <thead className="sticky top-0 z-10 bg-white">
            <tr className="border-b border-ink/10 text-muted">
              {[
                'Employee',
                'Paid days',
                'LOP days',
                'Hours',
                'Monthly pay',
                'LOP deduction',
                ...(overtime ? ['Overtime'] : []),
                'Adjustment',
                'Net pay',
                '',
              ].map((h, i) => (
                <th key={`${h}-${i}`} scope="col" className="px-3 py-2 font-semibold">
                  {h || <span className="sr-only">Actions</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {run.lines.map((line) => (
              <tr key={line.id} className="border-b border-ink/5 align-top">
                <th scope="row" className="px-3 py-2 font-medium text-ink">
                  {line.employee.name}
                  <span className="block text-xs font-normal text-muted">{line.employee.designation}</span>
                </th>
                <td className="px-3 py-2 tabular-nums">{line.paid_days}</td>
                <td className="px-3 py-2 tabular-nums">{line.lop_days}</td>
                <td className="px-3 py-2 tabular-nums">{line.hours_worked}</td>
                <td className="px-3 py-2 tabular-nums">
                  {line.pay_set ? rupees(line.monthly) : <StatusBadge status="rejected" label="Pay not entered" />}
                </td>
                <td className="px-3 py-2 tabular-nums">{rupees(line.lop === null ? null : -line.lop)}</td>
                {overtime && <td className="px-3 py-2 tabular-nums">{rupees(line.overtime)}</td>}
                <td className="px-3 py-2 tabular-nums">
                  {line.adjustment ? rupees(line.adjustment) : '–'}
                  {line.adjustment_reason && <span className="block text-xs text-muted">{line.adjustment_reason}</span>}
                </td>
                <td className="px-3 py-2 font-semibold tabular-nums">
                  {rupees(line.net)}
                  {line.corrections_total !== 0 && (
                    <span className="block text-xs font-normal text-muted">after corrections {rupees(line.net_after_corrections)}</span>
                  )}
                </td>
                <td className="whitespace-nowrap px-3 py-2">
                  {run.can_edit && (
                    <Button variant="ghost" className="min-h-9 px-2" onClick={() => setEditing(line)}>
                      Edit<span className="sr-only"> {line.employee.name}</span>
                    </Button>
                  )}
                  {run.status === 'finalised' && (
                    <>
                      <Link to={`/payroll/payslips/${line.id}`} className="font-semibold text-primary-strong underline">
                        Payslip<span className="sr-only"> of {line.employee.name}</span>
                      </Link>
                      <Button variant="ghost" className="ml-1 min-h-9 px-2" onClick={() => setCorrecting(line)}>
                        Correction<span className="sr-only"> for {line.employee.name}</span>
                      </Button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editing && <EditLine line={editing} onClose={() => setEditing(null)} />}
      {correcting && <AskCorrection line={correcting} onClose={() => setCorrecting(null)} />}
      {sure && (
        <ConfirmDialog
          title={
            sure === 'submit'
              ? `Submit ${run.month_label} for ${run.lines.length} people to HR?`
              : `Finalise and lock ${run.month_label} for ${run.lines.length} people?`
          }
          okLabel={sure === 'submit' ? 'OK, submit' : 'OK, finalise'}
          busy={finalise.isPending}
          onCancel={() => setSure(null)}
          onConfirm={() => finalise.mutate(sure)}
        >
          {sure === 'submit'
            ? 'The figures freeze and HR reviews them with the anomaly checks. HR can return it to you with a reason.'
            : 'Payslips are published and the month is locked. After this, only a correction approved by admin can change it.'}
        </ConfirmDialog>
      )}
    </section>
  );
}

function Corrections({ items, canDecide }: { items: Correction[]; canDecide: boolean }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState<{ c: Correction; decision: 'approve' | 'reject' } | null>(null);
  const [note, setNote] = useState('');
  const decide = useMutation({
    mutationFn: () =>
      api(`/payroll/corrections/${asking!.c.id}/decide`, { method: 'POST', body: { decision: asking!.decision, note, confirm: true } }),
    onSuccess: () => {
      setAsking(null);
      setNote('');
      void client.invalidateQueries({ queryKey: ['payroll'] });
    },
  });
  if (!items.length) return null;
  return (
    <section className="glass mb-6 rounded-xl2 p-5" aria-labelledby="corrections-heading">
      <h2 id="corrections-heading" className="mb-3 font-display text-xl font-semibold text-ink">
        Corrections waiting for admin
      </h2>
      <ul className="flex flex-col gap-2">
        {items.map((c) => (
          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-canvas p-3 text-sm">
            <span>
              <span className="font-semibold text-ink">{c.employee}</span> · {c.month_label} · {c.amount_text} · {c.reason}
              <span className="block text-xs text-muted">Asked by {c.requested_by}</span>
            </span>
            {canDecide && (
              <span className="flex gap-2">
                <Button className="min-h-9 px-3" onClick={() => setAsking({ c, decision: 'approve' })}>
                  Approve<span className="sr-only"> the correction for {c.employee}</span>
                </Button>
                <Button variant="ghost" className="min-h-9 px-3" onClick={() => setAsking({ c, decision: 'reject' })}>
                  Reject<span className="sr-only"> the correction for {c.employee}</span>
                </Button>
              </span>
            )}
          </li>
        ))}
      </ul>
      {asking && (
        <ConfirmDialog
          title={
            asking.decision === 'approve'
              ? `Approve ${asking.c.amount_text} for ${asking.c.employee}?`
              : `Reject the correction for ${asking.c.employee}?`
          }
          busy={decide.isPending}
          error={decide.isError ? errorText(decide.error) : undefined}
          onCancel={() => setAsking(null)}
          onConfirm={() => decide.mutate()}
        >
          {asking.decision === 'reject' ? (
            <TextAreaField label="Why (at least 10 characters)" rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          ) : (
            'It is added to the payslip as its own line; the finalised figures stay as they were.'
          )}
        </ConfirmDialog>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- charts
function Charts() {
  const data = useQuery({ queryKey: ['payroll', 'history'], queryFn: () => api<{ months: PayrollMonth[] }>('/payroll/history?months=6') });
  const [views, setViews] = useState<Record<string, 'chart' | 'table'>>({});
  if (!data.data) return null;
  const months = data.data.months;
  const rows = months.map((m) => ({
    month: m.label,
    cost: Math.round(m.cost / 100),
    paid_days: m.paid_days,
    lop_days: m.lop_days,
    hours: m.hours,
    status: m.status === 'finalised' ? 'Finalised' : 'Draft',
  }));
  const sections: Section[] = [
    {
      key: 'cost',
      title: 'Team cost per month',
      summary: `Net pay of everyone in the payrolls you review, in INR. ${months.filter((m) => m.status === 'draft').length} of ${months.length} months are still drafts.`,
      chart: { type: 'bar', x: 'month', series: [{ key: 'cost', label: 'Net pay (INR)' }] },
      columns: [
        { key: 'month', label: 'Month' },
        { key: 'cost', label: 'Net pay (INR)' },
        { key: 'status', label: 'Status' },
      ],
      rows,
      note: '',
    },
    {
      key: 'days',
      title: 'Paid versus loss-of-pay days',
      summary:
        'Paid days (worked, paid leave and holidays) against loss-of-pay days (unpaid leave, unexplained absences, days before joining).',
      chart: {
        type: 'bar',
        x: 'month',
        series: [
          { key: 'paid_days', label: 'Paid days' },
          { key: 'lop_days', label: 'Loss-of-pay days' },
        ],
      },
      columns: [
        { key: 'month', label: 'Month' },
        { key: 'paid_days', label: 'Paid days' },
        { key: 'lop_days', label: 'Loss-of-pay days' },
      ],
      rows,
      note: '',
    },
    {
      key: 'hours',
      title: 'Hours worked',
      summary: 'Total hours from check-in and check-out (or sign-in times) per month.',
      chart: { type: 'line', x: 'month', series: [{ key: 'hours', label: 'Hours' }] },
      columns: [
        { key: 'month', label: 'Month' },
        { key: 'hours', label: 'Hours' },
      ],
      rows,
      note: '',
    },
  ];
  return (
    <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-3">
      {sections.map((s) => {
        const view = views[s.key] ?? 'chart';
        return (
          <section key={s.key} className="glass min-w-0 rounded-xl2 p-5" aria-labelledby={`chart-${s.key}`}>
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <h3 id={`chart-${s.key}`} className="font-display text-lg font-semibold text-ink">
                {s.title}
              </h3>
              <div role="group" aria-label={`${s.title}: chart or table`} className="flex gap-1">
                {(['chart', 'table'] as const).map((v) => (
                  <Button
                    key={v}
                    variant={view === v ? 'primary' : 'ghost'}
                    aria-pressed={view === v}
                    onClick={() => setViews({ ...views, [s.key]: v })}
                  >
                    {v === 'chart' ? 'Chart' : 'Table'}
                  </Button>
                ))}
              </div>
            </div>
            <p className="mb-2 text-sm text-ink">{s.summary}</p>
            {view === 'chart' ? <ChartBlock section={s} /> : <TableBlock section={s} />}
          </section>
        );
      })}
    </div>
  );
}

// ---------------------------------------------------------------- HR and admin: the approval queue (Prompt 11)
function FlagRow({ flag }: { flag: AnomalyFlag }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState<'resolved' | 'acknowledged' | null>(null);
  const [note, setNote] = useState('');
  const decide = useMutation({
    mutationFn: () => api(`/payroll/anomalies/${flag.id}/decide`, { method: 'POST', body: { decision: asking, note, confirm: true } }),
    onSuccess: () => {
      setAsking(null);
      setNote('');
      void client.invalidateQueries({ queryKey: ['payroll'] });
    },
  });
  return (
    <li className="py-2">
      <p className="font-semibold text-ink">
        {flag.label} <span className="font-normal text-muted">· {flag.status_label}</span>
      </p>
      <p className="text-ink-soft">{flag.message}</p>
      {flag.note && <p className="text-xs text-muted">Note: {flag.note}</p>}
      {flag.status === 'open' && (
        <div className="mt-1 flex gap-2">
          <Button variant="secondary" className="min-h-9 px-3" onClick={() => setAsking('resolved')}>
            Resolved
          </Button>
          <Button variant="ghost" className="min-h-9 px-3" onClick={() => setAsking('acknowledged')}>
            Acknowledge
          </Button>
        </div>
      )}
      {asking && (
        <ConfirmDialog
          title={asking === 'resolved' ? 'Mark this flag resolved?' : 'Acknowledge this flag?'}
          busy={decide.isPending}
          error={decide.isError ? errorText(decide.error) : undefined}
          onCancel={() => setAsking(null)}
          onConfirm={() => decide.mutate()}
        >
          <TextField
            label="What did you check?"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            hint="At least 10 characters; kept with the flag."
          />
        </ConfirmDialog>
      )}
    </li>
  );
}

function QueueRun({ run }: { run: PayrollRun }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState<'approve' | 'return' | null>(null);
  const [note, setNote] = useState('');
  const decide = useMutation({
    mutationFn: () =>
      api(`/payroll/runs/${run.id}/hr-decision`, {
        method: 'POST',
        body: { decision: asking, note, confirm: true },
      }),
    onSuccess: () => {
      setAsking(null);
      void client.invalidateQueries({ queryKey: ['payroll'] });
    },
  });
  const flags = (run.flags ?? []).filter((f) => f.status !== 'cleared');
  const open = flags.filter((f) => f.status === 'open').length;
  return (
    <li className="glass rounded-xl2 p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-display text-lg font-semibold text-ink">
          {run.manager}: {run.month_label}
        </h3>
        <StatusBadge status="applied" label={run.status_label} />
      </div>
      <p className="text-muted">
        {run.lines.length} people · net {rupees(run.totals.net)} · loss-of-pay days {run.totals.lop_days}
      </p>
      {flags.length > 0 ? (
        <ul className="mt-2 divide-y divide-ink/10" aria-label={`Anomaly flags, ${run.manager}, ${run.month_label}`}>
          {flags.map((f) => (
            <FlagRow key={f.id} flag={f} />
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-ink-soft">No anomaly flags.</p>
      )}
      {run.can_hr_decide && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button onClick={() => setAsking('approve')} disabled={open > 0}>
            Approve
            <span className="sr-only">
              {' '}
              {run.manager}, {run.month_label}
            </span>
          </Button>
          <Button variant="ghost" onClick={() => setAsking('return')}>
            Return to the manager
          </Button>
          {open > 0 && <p className="self-center text-ink-soft">Decide every open flag first ({open} open).</p>}
        </div>
      )}
      {asking && (
        <ConfirmDialog
          title={asking === 'approve' ? `Approve ${run.month_label} for ${run.manager}?` : 'Return this payroll to the manager?'}
          busy={decide.isPending}
          error={decide.isError ? errorText(decide.error) : undefined}
          onCancel={() => setAsking(null)}
          onConfirm={() => decide.mutate()}
        >
          {asking === 'approve' ? (
            'Admin then finalises and locks it; payslips appear after that.'
          ) : (
            <TextField label="What should the manager fix?" value={note} onChange={(e) => setNote(e.target.value)} />
          )}
        </ConfirmDialog>
      )}
    </li>
  );
}

function ApprovalQueue() {
  const query = useQuery({
    queryKey: ['payroll', 'queue'],
    queryFn: () => api<{ results: PayrollRun[] }>('/payroll/review-queue'),
  });
  if (query.isPending) return null;
  if (query.isError) return <ErrorNote onRetry={() => void query.refetch()}>We could not load the payroll waiting for approval.</ErrorNote>;
  return (
    <section aria-labelledby="queue-heading" className="mb-8">
      <h2 id="queue-heading" className="mb-3 font-display text-xl font-semibold text-ink">
        Waiting for approval
      </h2>
      {query.data.results.length === 0 ? (
        <EmptyState title="Nothing is waiting for approval" />
      ) : (
        <ul className="flex flex-col gap-3">
          {query.data.results.map((run) => (
            <QueueRun key={run.id} run={run} />
          ))}
        </ul>
      )}
    </section>
  );
}

// ---------------------------------------------------------------- the page
/** Payroll (Prompt 3): calculation only. Employees read their payslips; managers and admin review. */
export function PayrollPage() {
  useDocumentTitle('Payroll');
  const { user } = useAuth();
  const [month, setMonth] = useState(lastMonth());
  const [tab, setTab] = useState<'team' | 'mine' | null>(null);
  const data = useQuery({ queryKey: ['payroll', 'overview', month], queryFn: () => api<PayrollOverview>(`/payroll${qs({ month })}`) });
  if (data.isPending) return <PageLoader />;
  if (data.isError) return <ErrorNote onRetry={() => void data.refetch()}>{errorText(data.error)}</ErrorNote>;
  const d = data.data;
  const current = tab ?? (d.reviewer ? 'team' : 'mine');
  const approver = user?.role === 'hr' || user?.role === 'admin';
  return (
    <>
      <PageHeader
        title="Payroll"
        intro="Calculation only: TalentPath never moves money. Pay is stored encrypted and seen only by the employee, their manager, admin and (while approving) HR."
      />
      {approver && <ApprovalQueue />}
      {d.reviewer && d.has_payslips && (
        <div role="tablist" aria-label="Payroll views" className="mb-4 flex gap-2">
          {(
            [
              ['team', d.scope === 'all' ? 'Everyone' : 'My team'],
              ['mine', 'My payslips'],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={current === key}
              onClick={() => setTab(key)}
              className={`inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold ${current === key ? 'bg-ink text-white' : 'bg-white text-ink-soft hover:text-ink'}`}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {current === 'mine' || !d.reviewer ? (
        <MyPayslips />
      ) : (
        <>
          <Charts />
          <Corrections items={d.corrections} canDecide={d.can_decide_corrections} />
          {d.team.length > 0 && <TeamPay team={d.team} />}
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <TextField label="Month" type="month" value={month} onChange={(e) => e.target.value && setMonth(e.target.value)} />
            <p className="pb-3 text-sm text-ink-soft">
              Drafts follow attendance and leave until you submit them to HR. HR approves, admin finalises and locks.
            </p>
          </div>
          <h2 className="sr-only">Payroll for {d.month_label}</h2>
          {d.runs.length === 0 ? (
            <EmptyState title={`No payroll for ${d.month_label}`} />
          ) : (
            d.runs.map((run) => <RunCard key={run.id} run={run} />)
          )}
        </>
      )}
    </>
  );
}
