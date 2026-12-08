import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { AiConsent, AiProposal } from '@/lib/ai';
import { errorText } from '@/lib/pipeline';
import { Button } from './ui';

/** Shown once per person (and again when the notice changes) before HIRA uses the AI service. */
export function AiConsentNotice({
  consent,
  onAccepted,
  onBasic,
}: {
  consent: AiConsent | null | undefined;
  onAccepted: (consent: AiConsent) => void;
  onBasic: () => void;
}) {
  const accept = useMutation({
    mutationFn: () => api<AiConsent>('/ai/consent', { method: 'POST' }),
    onSuccess: onAccepted,
  });
  return (
    <div role="region" aria-label="AI notice" className="rounded-xl bg-white p-3 text-sm text-ink">
      <p className="font-semibold">Before you start</p>
      <p className="mt-1">{consent?.notice || "HIRA uses an AI service. Don't share sensitive personal details."}</p>
      <p className="mt-1 text-xs text-muted">You can withdraw this any time in your Profile.</p>
      {accept.isError && <p className="mt-1 text-xs text-danger">{errorText(accept.error)}</p>}
      <div className="mt-2 flex flex-wrap gap-2">
        <Button type="button" className="min-h-9 px-3" disabled={accept.isPending} onClick={() => accept.mutate()}>
          I understand
        </Button>
        <Button type="button" variant="secondary" className="min-h-9 px-3" onClick={onBasic}>
          Use basic mode
        </Button>
      </div>
    </div>
  );
}

const DONE_TEXT: Record<AiProposal['status'], string> = {
  pending: '',
  done: 'Done.',
  cancelled: 'Cancelled. Nothing was changed.',
  expired: 'This card expired. Ask again.',
  failed: 'That did not go through.',
};

/** A change HIRA prepared. Nothing happens until the person presses Confirm. */
export function ProposalCard({ proposal, onDone }: { proposal: AiProposal; onDone?: (text: string) => void }) {
  const [state, setState] = useState(proposal);
  const decide = useMutation({
    mutationFn: (action: 'confirm' | 'cancel') => api<AiProposal>(`/ai/proposals/${state.id}/${action}`, { method: 'POST' }),
    onSuccess: (next) => {
      setState(next);
      onDone?.(next.result?.summary || DONE_TEXT[next.status]);
    },
  });
  return (
    <div className="mt-2 rounded-xl border border-primary/30 bg-white p-3" role="group" aria-label="Needs your confirmation">
      <p className="text-xs font-semibold uppercase tracking-wide text-primary-strong">Needs your confirmation</p>
      <p className="mt-1 text-sm text-ink">{state.summary}</p>
      {state.approval && <p className="mt-1 text-xs text-muted">{state.approval}</p>}
      {decide.isError && <p className="mt-1 text-xs text-danger">{errorText(decide.error)}</p>}
      {state.status === 'pending' ? (
        <div className="mt-2 flex gap-2">
          <Button type="button" className="min-h-9 px-3" disabled={decide.isPending} onClick={() => decide.mutate('confirm')}>
            Confirm
          </Button>
          <Button
            type="button"
            variant="secondary"
            className="min-h-9 px-3"
            disabled={decide.isPending}
            onClick={() => decide.mutate('cancel')}
          >
            Cancel
          </Button>
        </div>
      ) : (
        <p className="mt-2 text-xs font-semibold text-ink-soft">{state.result?.summary || DONE_TEXT[state.status]}</p>
      )}
    </div>
  );
}

export function AiLabel() {
  return <span className="mt-1 block text-[11px] font-medium uppercase tracking-wide text-muted">AI generated · check before you act</span>;
}
