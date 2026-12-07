import { useId, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { DEFAULT_REASONS, errorText, STAGE_LABELS, useMoveMutation } from '@/lib/pipeline';
import type { StaffApplication, StageAction } from '@/lib/types';
import { ConfirmDialog } from './ConfirmDialog';
import { Dialog } from './Dialog';
import { Button, ErrorNote, SelectField, TextAreaField, TextField } from './ui';

/** Reason is required; the note stays internal and is never shown to the candidate. */
export function RejectDialog({
  count,
  reasons = DEFAULT_REASONS,
  onConfirm,
  onClose,
  busy,
  error,
}: {
  count: number;
  reasons?: { value: string; label: string }[];
  onConfirm: (reason: string, note: string) => void;
  onClose: () => void;
  busy?: boolean;
  error?: string;
}) {
  const [reason, setReason] = useState('');
  const [note, setNote] = useState('');
  const [problem, setProblem] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!reason) {
      setProblem('Choose a reason.');
      return;
    }
    onConfirm(reason, note);
  };
  return (
    <Dialog
      title={count === 1 ? 'Reject this candidate?' : `Reject ${count} candidates?`}
      description="The candidate gets a short, kind message with other matching jobs. They never see the reason or your note."
      onClose={onClose}
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        {error && <ErrorNote>{error}</ErrorNote>}
        <SelectField label="Reason" value={reason} error={problem} onChange={(e) => setReason(e.target.value)} required>
          <option value="">Choose a reason…</option>
          {reasons.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </SelectField>
        <TextAreaField label="Internal note (optional)" rows={3} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
        <div className="flex gap-2">
          <Button type="submit" variant="danger" disabled={busy}>
            {busy ? 'Saving…' : 'Confirm'}
          </Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Keyboard-friendly alternative to drag and drop. */
export function MoveTo({ app, onMove, disabled }: { app: StaffApplication; onMove: (status: string) => void; disabled?: boolean }) {
  const id = useId();
  const [target, setTarget] = useState('');
  if (!app.allowed_transitions.length) return null;
  const who = app.blind || !app.candidate.full_name ? app.candidate.code : app.candidate.full_name;
  return (
    <div className="flex items-center gap-1.5">
      <label htmlFor={id} className="sr-only">
        Move {who} to
      </label>
      <select
        id={id}
        value={target}
        onChange={(e) => setTarget(e.target.value)}
        className="min-h-9 flex-1 rounded-lg border border-ink/15 bg-white px-2 text-sm"
      >
        <option value="">Move to…</option>
        {app.allowed_transitions.map((s) => (
          <option key={s} value={s}>
            {STAGE_LABELS[s] ?? s}
          </option>
        ))}
      </select>
      <Button
        variant="secondary"
        className="min-h-9 px-3"
        disabled={!target || disabled}
        onClick={() => {
          onMove(target);
          setTarget('');
        }}
      >
        Move<span className="sr-only"> {who}</span>
      </Button>
    </div>
  );
}

function who(app: StaffApplication) {
  return app.blind || !app.candidate.full_name ? app.candidate.code : app.candidate.full_name;
}

function tomorrowIso() {
  const d = new Date(Date.now() + 24 * 3600 * 1000);
  return d.toISOString().slice(0, 10);
}

/** Send assignment: the window (IST), then "Are you sure?" (Prompt 2). */
export function SendAssignmentDialog({
  app,
  onClose,
  onSent,
}: {
  app: StaffApplication;
  onClose: () => void;
  onSent: (label: string) => void;
}) {
  const client = useQueryClient();
  const [date, setDate] = useState(tomorrowIso());
  const [start, setStart] = useState('10:00');
  const [end, setEnd] = useState('18:00');
  const [sure, setSure] = useState(false);
  const send = useMutation({
    mutationFn: () =>
      api<{ status: string; window_label: string }>(`/applications/${app.id}/assignment/send`, {
        method: 'POST',
        body: { date, start, end, confirm: true },
      }),
    onSuccess: (data) => {
      void client.invalidateQueries({ queryKey: ['board', app.job.id] });
      void client.invalidateQueries({ queryKey: ['job-applications', app.job.id] });
      void client.invalidateQueries({ queryKey: ['application', app.id] });
      void client.invalidateQueries({ queryKey: ['job-assignment', app.job.id] });
      onSent(data.window_label);
    },
    onError: () => setSure(false),
  });
  if (sure) {
    return (
      <ConfirmDialog
        title={`Send the assignment to ${who(app)}?`}
        okLabel="OK, send it"
        busy={send.isPending}
        onCancel={() => setSure(false)}
        onConfirm={() => send.mutate()}
      >
        They get an email: “Your assignment will be available on {date} from {start} to {end} (IST)” with a single-use link. The candidate
        moves to Assignment. One attempt only.
      </ConfirmDialog>
    );
  }
  return (
    <Dialog
      title="Send assignment"
      description="The link opens only inside this window (IST). The timer starts when they press Start."
      onClose={onClose}
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          setSure(true);
        }}
      >
        {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
        <TextField label="Date" type="date" value={date} onChange={(e) => setDate(e.target.value)} required />
        <div className="grid grid-cols-2 gap-3">
          <TextField label="From (IST)" type="time" value={start} onChange={(e) => setStart(e.target.value)} required />
          <TextField label="To (IST)" type="time" value={end} onChange={(e) => setEnd(e.target.value)} required />
        </div>
        <div className="flex gap-2">
          <Button type="submit">Send assignment</Button>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** One button per allowed action, each followed by "Are you sure?" with OK and Cancel. */
export function StageActions({
  app,
  reasons,
  onDone,
  hideVia = false,
}: {
  app: StaffApplication;
  reasons?: { value: string; label: string }[];
  onDone?: (message: string) => void;
  /** On the HR page the offer and Complete onboarding have their own sections. */
  hideVia?: boolean;
}) {
  const move = useMoveMutation(app.job.id);
  const [asking, setAsking] = useState<StageAction | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [sending, setSending] = useState(false);
  if (!app.actions || app.actions.length === 0) return null;
  const done = (message: string) => onDone?.(message);
  return (
    <div className="flex flex-wrap items-center gap-2">
      {app.actions.map((action) => {
        if (action.status === 'rejected') {
          return (
            <Button key={action.status} variant="danger" onClick={() => setRejecting(true)}>
              Reject
            </Button>
          );
        }
        if (action.status === 'assignment') {
          return (
            <Button key={action.status} onClick={() => setSending(true)}>
              Send assignment
            </Button>
          );
        }
        if (action.via) {
          if (hideVia) return null;
          return (
            <Link key={action.status} to={`/hr/pipeline/${app.id}`} className="text-sm font-semibold text-primary-strong underline">
              {action.label} on the HR page
            </Link>
          );
        }
        return (
          <Button key={action.status} variant={action.status === 'selected' ? 'primary' : 'secondary'} onClick={() => setAsking(action)}>
            {action.label}
          </Button>
        );
      })}
      {move.isError && <ErrorNote>{errorText(move.error)}</ErrorNote>}
      {asking && (
        <ConfirmDialog
          title={`${asking.label}: are you sure?`}
          busy={move.isPending}
          onCancel={() => setAsking(null)}
          onConfirm={() =>
            move.mutate(
              { id: app.id, status: asking.status },
              {
                onSuccess: () => {
                  setAsking(null);
                  done(`${who(app)} moved to ${STAGE_LABELS[asking.status] ?? asking.status}.`);
                },
              },
            )
          }
        >
          {who(app)} moves from {STAGE_LABELS[app.status]} to {STAGE_LABELS[asking.status]}. The candidate gets an email and a notification,
          and the move is recorded in the audit log.
        </ConfirmDialog>
      )}
      {rejecting && (
        <RejectDialog
          count={1}
          reasons={reasons}
          busy={move.isPending}
          error={move.isError ? errorText(move.error) : undefined}
          onClose={() => setRejecting(false)}
          onConfirm={(reason, note) =>
            move.mutate(
              { id: app.id, status: 'rejected', reason, note },
              {
                onSuccess: () => {
                  setRejecting(false);
                  done(`${who(app)} rejected.`);
                },
              },
            )
          }
        />
      )}
      {sending && (
        <SendAssignmentDialog
          app={app}
          onClose={() => setSending(false)}
          onSent={(label) => {
            setSending(false);
            done(`Assignment sent to ${who(app)}: ${label}.`);
          }}
        />
      )}
    </div>
  );
}
