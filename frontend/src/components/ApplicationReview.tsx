import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';

/**
 * The review step of an application (D-83), shared by the multi-step form and HIRA's chat (D-144) so both
 * show the same summary and the same two declarations. Submitting is always the candidate's own button.
 */
export interface ReviewRow {
  label: string;
  value: ReactNode;
  /** When given, the row shows a "Change" button (the chat's review card). */
  onEdit?: () => void;
}

export function ReviewSummary({ rows }: { rows: ReviewRow[] }) {
  return (
    <dl className="grid gap-3 text-sm md:col-span-2 md:grid-cols-2">
      {rows.map((row) => (
        <div key={row.label}>
          <dt className="text-muted">{row.label}</dt>
          <dd className="flex items-start justify-between gap-2 font-medium text-ink">
            <span>{row.value}</span>
            {row.onEdit && (
              <button type="button" onClick={row.onEdit} className="shrink-0 text-xs font-semibold text-primary-strong underline">
                Change<span className="sr-only"> {row.label}</span>
              </button>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function Declarations({
  infoTrue,
  acceptTerms,
  termsVersion,
  onChange,
  errors = {},
}: {
  infoTrue: boolean;
  acceptTerms: boolean;
  termsVersion: string;
  onChange: (patch: { info_true?: boolean; accept_terms?: boolean }) => void;
  errors?: { info_true?: string; accept_terms?: string };
}) {
  return (
    <div className="flex flex-col gap-3 md:col-span-2">
      <label className="flex items-start gap-2 text-sm text-ink">
        <input type="checkbox" className="mt-1 h-4 w-4" checked={infoTrue} onChange={(e) => onChange({ info_true: e.target.checked })} />I
        confirm the information is true.
      </label>
      {errors.info_true && <p className="text-sm font-medium text-danger">{errors.info_true}</p>}
      <label className="flex items-start gap-2 text-sm text-ink">
        <input
          type="checkbox"
          className="mt-1 h-4 w-4"
          checked={acceptTerms}
          onChange={(e) => onChange({ accept_terms: e.target.checked })}
        />
        <span>
          I accept the{' '}
          <Link to="/terms" target="_blank" className="font-semibold text-primary-strong underline">
            Terms and Conditions
          </Link>{' '}
          and the{' '}
          <Link to="/privacy" target="_blank" className="font-semibold text-primary-strong underline">
            Privacy Policy
          </Link>{' '}
          (version {termsVersion}).
        </span>
      </label>
      {errors.accept_terms && <p className="text-sm font-medium text-danger">{errors.accept_terms}</p>}
    </div>
  );
}
