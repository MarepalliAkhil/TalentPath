import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import { HiraAvatar } from '@/components/HiraAvatar';
import { payslipExplanation } from '@/lib/roleData';
import { useStill } from '@/lib/appearance';
import { assistant } from '@/lib/brand';
import { Link, useParams } from 'react-router-dom';
import { ErrorNote, PageHeader, PageLoader, StatTile } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import type { PayrollLine } from '@/lib/payroll';
import { rupees } from '@/lib/payroll';
import { errorText } from '@/lib/pipeline';

/** One payslip, read only, with the attendance and leave behind it (Prompt 3). */
export function PayslipPage() {
  const { id = '' } = useParams();
  const data = useQuery({ queryKey: ['payslip', id], queryFn: () => api<PayrollLine>(`/payroll/payslips/${id}`) });
  useDocumentTitle('Payslip');
  const still = useStill();
  if (data.isPending) return <PageLoader />;
  if (data.isError) return <ErrorNote onRetry={() => void data.refetch()}>{errorText(data.error)}</ErrorNote>;
  const s = data.data;
  const rows: [string, string][] = [
    ['Monthly in-hand pay', rupees(s.monthly)],
    [`Daily rate (monthly pay / ${s.policy.working_days_per_month} days)`, rupees(s.daily_rate)],
    [`Hourly rate (daily rate / ${s.policy.hours_per_day} hours)`, rupees(s.hourly_rate)],
    [`Loss-of-pay deduction (${s.lop_days} days x daily rate)`, rupees(s.lop === null ? null : -s.lop)],
  ];
  if (s.policy.overtime_enabled) rows.push(['Approved overtime', rupees(s.overtime)]);
  if (s.adjustment) rows.push([`Adjustment: ${s.adjustment_reason}`, rupees(s.adjustment)]);
  if (s.bonus) {
    const r = s.bonus_rule;
    rows.push([
      r
        ? `Performance bonus: rating ${r.rating} in ${r.cycle}, ${r.percent} % of monthly pay${r.capped ? ' (capped)' : ''}`
        : 'Performance bonus',
      rupees(s.bonus),
    ]);
  }
  rows.push(['Net pay', rupees(s.net)]);
  for (const c of s.corrections.filter((x) => x.status === 'approved')) rows.push([`Correction: ${c.reason}`, c.amount_text]);
  if (s.corrections_total) rows.push(['Net pay after corrections', rupees(s.net_after_corrections)]);
  const days: [string, string][] = [
    ['Days worked', s.worked_days],
    ['Paid leave', s.paid_leave_days],
    ['Holidays', s.holidays_days],
    ['Unpaid leave', s.unpaid_leave_days],
    ['Unexplained absences', s.absent_days],
    ['Before joining', s.before_joining_days],
  ];
  return (
    <>
      <PageHeader
        title={`Payslip: ${s.month_label}`}
        intro={`${s.employee.name} (${s.employee.code}), ${s.employee.designation}. A demo document: fictional company, fictional pay, no payment made.`}
        actions={
          <div className="flex flex-wrap gap-3 text-sm">
            <a href={`/api/payroll/payslips/${s.id}/pdf`} className="font-semibold text-primary-strong underline" download>
              Download the PDF (demo)
            </a>
            <Link to="/payroll" className="font-semibold text-primary-strong underline">
              Back to payroll
            </Link>
          </div>
        }
      />
      {!s.finalised && (
        <p className="mb-4 rounded-xl bg-warning-soft px-4 py-3 text-sm text-warning">
          Draft: the figures can still change until the month is finalised.
        </p>
      )}
      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="Paid days" value={s.paid_days} />
        <StatTile label="Loss-of-pay days" value={s.lop_days} />
        <StatTile label="Hours worked" value={s.hours_worked} />
        <StatTile label="Net pay" value={rupees(s.corrections_total ? s.net_after_corrections : s.net)} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <section aria-labelledby="pay-breakdown">
          {/* The receipt unrolls from the top and prints line by line (UI Part 2); still with "Reduce motion". */}
          <motion.div
            className="receipt overflow-hidden"
            initial={still ? false : { opacity: 0, y: -16 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, ease: 'easeOut' }}
          >
            <h2 id="pay-breakdown" className="mb-1 font-display text-xl font-semibold text-ink">
              Pay
            </h2>
            <p className="mb-3 border-b border-dashed border-ink/25 pb-2 text-xs uppercase tracking-[0.14em] text-muted">
              {s.month_label} · {s.employer ?? s.employee.code}
            </p>
            <table className="w-full text-sm">
              <caption className="sr-only">Pay breakdown in INR</caption>
              <tbody>
                {rows.map(([label, value], i) => (
                  <motion.tr
                    key={label}
                    className={`border-b border-dashed border-ink/15 ${label.startsWith('Net pay') ? 'border-t-2 border-solid border-t-ink/40' : ''}`}
                    initial={still ? false : { opacity: 0, y: -6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.25 + i * 0.09, duration: 0.25 }}
                  >
                    <th
                      scope="row"
                      className={`py-2 pr-3 text-left ${label.startsWith('Net pay') ? 'font-semibold text-ink' : 'font-normal text-ink-soft'}`}
                    >
                      {label}
                    </th>
                    <td
                      className={`whitespace-nowrap py-2 pl-2 text-right tabular-nums ${label.startsWith('Net pay') ? 'font-semibold' : ''}`}
                    >
                      {value}
                    </td>
                  </motion.tr>
                ))}
              </tbody>
            </table>
            <p className="mt-3 text-xs text-muted">Amounts are rounded half up to the nearest paisa, once per amount.</p>
          </motion.div>
          <motion.div
            className="glass mt-4 rounded-xl2 p-4"
            initial={still ? false : { opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.3 + rows.length * 0.09, duration: 0.3 }}
          >
            <div className="flex items-center gap-2">
              <HiraAvatar size={36} />
              <h3 className="font-display font-semibold text-ink">{assistant.name} explains this payslip</h3>
            </div>
            <ul className="mt-2 space-y-1.5 text-sm text-ink">
              {payslipExplanation(s).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-muted">Worked out from the figures on this payslip; no AI is used for this note.</p>
          </motion.div>
        </section>
        <section className="glass rounded-xl2 p-5" aria-labelledby="pay-days">
          <h2 id="pay-days" className="mb-3 font-display text-xl font-semibold text-ink">
            Attendance and leave
          </h2>
          <dl className="mb-4 grid grid-cols-2 gap-2 text-sm">
            {days.map(([label, value]) => (
              <div key={label} className="rounded-xl bg-canvas p-2">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="font-semibold tabular-nums text-ink">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="max-h-80 overflow-auto" role="region" aria-label="Day by day" tabIndex={0}>
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Day by day</caption>
              <thead className="sticky top-0 bg-white">
                <tr className="border-b border-ink/10 text-muted">
                  <th scope="col" className="py-1 pr-2 font-semibold">
                    Date
                  </th>
                  <th scope="col" className="py-1 pr-2 font-semibold">
                    Day
                  </th>
                  <th scope="col" className="py-1 font-semibold">
                    Hours
                  </th>
                </tr>
              </thead>
              <tbody>
                {(s.days ?? []).map((d) => (
                  <tr key={d.date} className="border-b border-ink/5">
                    <td className="py-1 pr-2">{formatDate(d.date)}</td>
                    <td className="py-1 pr-2">
                      {d.status_label}
                      {d.leave_type ? ` (${d.leave_type}${d.unpaid ? ', unpaid' : ''})` : ''}
                    </td>
                    <td className="py-1 tabular-nums">{d.hours || '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </>
  );
}
