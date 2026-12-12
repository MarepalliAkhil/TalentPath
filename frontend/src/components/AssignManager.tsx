import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api';
import { DASHBOARD_KEY } from '@/lib/dashboard';
import { errorText } from '@/lib/pipeline';
import { ConfirmDialog } from './ConfirmDialog';
import { PeoplePicker } from './PeoplePicker';
import { ErrorNote } from './ui';

/** Someone whose reporting manager an admin is setting (D-165). */
export interface AssignTarget {
  id: string; // user id
  name: string;
  department_id?: string;
  manager?: { id: string; name: string } | null; // the manager's user id, when they have one
}

function useAssign(onDone: (text: string) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: { users: string[]; manager: string | null }) =>
      api<{ changed: number }>('/people/reporting-manager', { method: 'POST', body: { ...body, confirm: true } }),
    onSuccess: (result, body) => {
      void client.invalidateQueries({ queryKey: ['users'] });
      void client.invalidateQueries({ queryKey: DASHBOARD_KEY });
      void client.invalidateQueries({ queryKey: ['people-settings'] });
      const n = result.changed;
      onDone(
        body.manager
          ? `Reporting manager saved for ${n} ${n === 1 ? 'person' : 'people'}. They and the managers were emailed.`
          : `Reporting manager removed for ${n} ${n === 1 ? 'person' : 'people'}. Their requests now go to HR.`,
      );
    },
  });
}

/**
 * Assign (or change) the reporting manager of one or many people: a searchable list of active managers,
 * same department first, then the usual "Are you sure?" with OK. The server refuses managers, cycles and
 * anyone reporting to themselves.
 */
export function AssignManagerDialog({
  people,
  onClose,
  onDone,
}: {
  people: AssignTarget[];
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const [manager, setManager] = useState('');
  const assign = useAssign((text) => {
    onDone(text);
    onClose();
  });
  const one = people.length === 1 ? people[0] : null;
  const changing = one?.manager;
  const title = one
    ? `${changing ? 'Change' : 'Assign'} the reporting manager for ${one.name}?`
    : `Assign a reporting manager to ${people.length} people?`;
  return (
    <ConfirmDialog
      title={title}
      okLabel={changing ? 'OK, change' : 'OK, assign'}
      busy={assign.isPending}
      okDisabled={!manager}
      onCancel={onClose}
      onConfirm={() => assign.mutate({ users: people.map((p) => p.id), manager })}
    >
      <div className="flex flex-col gap-3">
        {changing && <p>Now reports to {changing.name}.</p>}
        {!one && (
          <ul className="max-h-32 overflow-y-auto text-sm text-ink-soft">
            {people.map((p) => (
              <li key={p.id}>{p.name}</li>
            ))}
          </ul>
        )}
        <PeoplePicker
          label="Reporting manager"
          kind="manager"
          value={manager}
          onChange={setManager}
          department={one?.department_id ?? people[0]?.department_id}
          excludeIds={[...people.map((p) => p.id), ...(changing ? [changing.id] : [])]}
          hint="Active managers only, same department first. Each person and the manager get an email."
        />
        {assign.isError && <ErrorNote>{errorText(assign.error)}</ErrorNote>}
      </div>
    </ConfirmDialog>
  );
}

/** Remove a reporting manager: the person then goes to their HR contact. */
export function RemoveManagerDialog({
  person,
  onClose,
  onDone,
}: {
  person: AssignTarget;
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const assign = useAssign((text) => {
    onDone(text);
    onClose();
  });
  return (
    <ConfirmDialog
      title={`Remove ${person.name}'s reporting manager?`}
      okLabel="OK, remove"
      danger
      busy={assign.isPending}
      onCancel={onClose}
      onConfirm={() => assign.mutate({ users: [person.id], manager: null })}
    >
      <p>
        {person.manager ? `${person.name} stops reporting to ${person.manager.name}. ` : ''}Their leave and attendance requests go to their
        HR contact until someone is assigned. Everyone concerned gets an email.
      </p>
      {assign.isError && <ErrorNote>{errorText(assign.error)}</ErrorNote>}
    </ConfirmDialog>
  );
}

/** A fresh set-password link for a staff invite nobody has accepted yet (the link expires). */
export function ResendInviteDialog({
  person,
  onClose,
  onDone,
}: {
  person: { id: string; name: string; email: string };
  onClose: () => void;
  onDone: (text: string) => void;
}) {
  const resend = useMutation({
    mutationFn: () => api<{ detail: string }>(`/people/${person.id}/resend-invite`, { method: 'POST', body: { confirm: true } }),
    onSuccess: (result) => {
      onDone(result.detail);
      onClose();
    },
  });
  return (
    <ConfirmDialog
      title={`Send ${person.name} a new invite?`}
      okLabel="OK, send"
      busy={resend.isPending}
      onCancel={onClose}
      onConfirm={() => resend.mutate()}
    >
      <p>A new set-password link goes to {person.email}. Once they set a password they can be chosen in the people dropdowns.</p>
      {resend.isError && <ErrorNote>{errorText(resend.error)}</ErrorNote>}
    </ConfirmDialog>
  );
}
