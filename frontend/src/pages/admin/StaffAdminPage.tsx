import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { AssignManagerDialog, RemoveManagerDialog, ResendInviteDialog, type AssignTarget } from '@/components/AssignManager';
import { PeoplePicker } from '@/components/PeoplePicker';
import {
  Button,
  Card,
  ErrorNote,
  PageHeader,
  PageLoader,
  Pager,
  SelectField,
  SuccessNote,
  TextAreaField,
  TextField,
} from '@/components/ui';
import { api, ApiError, qs } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { errorText } from '@/lib/pipeline';
import { staffSchema, validate, type Errors } from '@/lib/schemas';
import type { AdminUser, CompanyBrief, Department, Location, Paginated } from '@/lib/types';

const ROLE_OPTIONS = [
  { value: 'recruiter', label: 'Recruiter' },
  { value: 'manager', label: 'Manager' },
  { value: 'employee', label: 'Employee' },
  { value: 'hr', label: 'HR' },
];

function useLists() {
  const departments = useQuery({ queryKey: ['departments'], queryFn: () => api<Department[]>('/departments') });
  const locations = useQuery({ queryKey: ['locations'], queryFn: () => api<Location[]>('/locations') });
  const companies = useQuery({ queryKey: ['companies'], queryFn: () => api<CompanyBrief[]>('/companies') });
  return {
    departments: departments.data ?? [],
    locations: locations.data ?? [],
    companies: companies.data ?? [],
  };
}

function InviteCard() {
  const client = useQueryClient();
  const lists = useLists();
  const [values, setValues] = useState({ full_name: '', email: '', role: 'recruiter' });
  const [withRecord, setWithRecord] = useState(true);
  const [emp, setEmp] = useState({ department: '', location: '', designation: '', joined_on: '', company: '' });
  const [errors, setErrors] = useState<Errors>({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const onCreate = async (event: FormEvent) => {
    event.preventDefault();
    setMessage('');
    setError('');
    const { data, errors: found } = validate(staffSchema, values);
    setErrors(found);
    if (!data) return;
    const employee = withRecord ? { ...emp, company: emp.company || null } : null;
    try {
      const created = await api<AdminUser>('/users', { method: 'POST', body: { ...data, employee } });
      setMessage(
        `${created.full_name} was invited by email (also in the email log). The link expires after an hour: use Resend invite if they miss it. They appear in the people dropdowns once they set a password.`,
      );
      setValues({ full_name: '', email: '', role: 'recruiter' });
      void client.invalidateQueries({ queryKey: ['users'] });
    } catch (e) {
      if (e instanceof ApiError) {
        setErrors(e.fieldErrors);
        setError(e.message);
      } else {
        setError('Could not create the account.');
      }
    }
  };

  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg font-semibold">Add a staff member</h2>
      <p className="mt-1 text-sm text-muted">They get an email to set their password. Candidates register themselves.</p>
      <form onSubmit={onCreate} noValidate className="mt-4 grid gap-4 md:grid-cols-3 md:items-end">
        <TextField
          label="Full legal name"
          value={values.full_name}
          error={errors.full_name}
          onChange={(e) => setValues({ ...values, full_name: e.target.value })}
          required
        />
        <TextField
          label="Work email"
          type="email"
          value={values.email}
          error={errors.email}
          onChange={(e) => setValues({ ...values, email: e.target.value })}
          required
        />
        <SelectField label="Role" value={values.role} error={errors.role} onChange={(e) => setValues({ ...values, role: e.target.value })}>
          {ROLE_OPTIONS.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
        </SelectField>
        <label className="flex items-center gap-2 text-sm text-ink md:col-span-3">
          <input type="checkbox" className="h-4 w-4" checked={withRecord} onChange={(e) => setWithRecord(e.target.checked)} />
          Also create their employee record (ID, department). Reporting managers are assigned later, in the list below.
        </label>
        {withRecord && (
          <>
            <SelectField
              label="Department"
              value={emp.department}
              error={errors.employee}
              onChange={(e) => setEmp({ ...emp, department: e.target.value })}
            >
              <option value="">Choose…</option>
              {lists.departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </SelectField>
            <SelectField label="Location" value={emp.location} onChange={(e) => setEmp({ ...emp, location: e.target.value })}>
              <option value="">Choose…</option>
              {lists.locations.map((l) => (
                <option key={l.id} value={l.id}>
                  {l.name}
                </option>
              ))}
            </SelectField>
            <TextField label="Designation" value={emp.designation} onChange={(e) => setEmp({ ...emp, designation: e.target.value })} />
            <TextField
              label="Joining date"
              type="date"
              value={emp.joined_on}
              onChange={(e) => setEmp({ ...emp, joined_on: e.target.value })}
            />
            <SelectField label="Company" value={emp.company} onChange={(e) => setEmp({ ...emp, company: e.target.value })}>
              <option value="">Not set</option>
              {lists.companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </SelectField>
          </>
        )}
        <Button type="submit" className="md:col-span-3 md:justify-self-start">
          Send invite
        </Button>
      </form>
      <div className="mt-3">
        {message && <SuccessNote>{message}</SuccessNote>}
        {error && <ErrorNote>{error}</ErrorNote>}
      </div>
    </Card>
  );
}

/** Change one person (D-80, D-81). Locked fields and roles need a reason; every change is audited. */
function EditPerson({ person, onClose }: { person: AdminUser; onClose: () => void }) {
  const client = useQueryClient();
  const { user: me } = useAuth();
  const lists = useLists();
  const detail = useQuery({ queryKey: ['users', person.id], queryFn: () => api<AdminUser>(`/users/${person.id}`) });
  const [role, setRole] = useState(person.role);
  const [company, setCompany] = useState(person.employee?.company?.id ?? '');
  const [locked, setLocked] = useState({ full_name: '', email: '', date_of_birth: '', employee_code: '', joined_on: '' });
  const [reason, setReason] = useState('');
  const [done, setDone] = useState('');
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api<AdminUser>(`/users/${person.id}`, { method: 'PATCH', body }),
    onSuccess: () => {
      setDone('Saved. The change is in the audit log and the person was told.');
      void client.invalidateQueries({ queryKey: ['users'] });
    },
  });
  const isStaff = person.role !== 'candidate' && person.role !== 'admin';

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setDone('');
    const body: Record<string, unknown> = {};
    if (isStaff && role !== person.role) body.role = role;
    if (person.employee) {
      if (company !== (person.employee.company?.id ?? '')) body.company = company || null;
    }
    for (const [key, value] of Object.entries(locked)) if (value.trim()) body[key] = value.trim();
    if (reason.trim()) body.reason = reason.trim();
    save.mutate(body);
  };

  return (
    <Card className="mt-6">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold">Edit {person.full_name}</h2>
          <p className="text-sm text-muted">
            {person.email} · {person.role_label}
            {person.employee ? ` · ${person.employee.code}` : ''}
            {detail.data?.date_of_birth ? ` · born ${detail.data.date_of_birth}` : ''}
          </p>
        </div>
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
      <form onSubmit={submit} className="mt-4 grid gap-4 md:grid-cols-2">
        {isStaff && (
          <SelectField
            label="Role"
            value={role}
            onChange={(e) => setRole(e.target.value as AdminUser['role'])}
            hint="Changing a role needs a reason."
          >
            {ROLE_OPTIONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </SelectField>
        )}
        {person.employee && (
          <>
            <SelectField label="Company" value={company} onChange={(e) => setCompany(e.target.value)}>
              <option value="">Not set</option>
              {lists.companies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </SelectField>
          </>
        )}
        <fieldset className="grid gap-4 rounded-xl border border-ink/10 p-3 md:col-span-2 md:grid-cols-2">
          <legend className="px-1 text-sm font-semibold text-ink">Correct locked fields (leave empty to keep)</legend>
          <TextField
            label="New full legal name"
            value={locked.full_name}
            onChange={(e) => setLocked({ ...locked, full_name: e.target.value })}
          />
          <TextField
            label="New email"
            type="email"
            value={locked.email}
            onChange={(e) => setLocked({ ...locked, email: e.target.value })}
          />
          {person.role !== 'candidate' && (
            <TextField
              label="New date of birth"
              type="date"
              value={locked.date_of_birth}
              onChange={(e) => setLocked({ ...locked, date_of_birth: e.target.value })}
            />
          )}
          {person.employee && (
            <>
              <TextField
                label="New employee ID"
                value={locked.employee_code}
                placeholder="LW1234"
                onChange={(e) => setLocked({ ...locked, employee_code: e.target.value })}
              />
              <TextField
                label="New joining date"
                type="date"
                value={locked.joined_on}
                onChange={(e) => setLocked({ ...locked, joined_on: e.target.value })}
              />
            </>
          )}
        </fieldset>
        <div className="md:col-span-2">
          <TextAreaField
            label="Reason"
            rows={2}
            hint="Required for role and locked-field changes (at least 10 characters). It goes into the audit log."
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-2 md:col-span-2">
          <Button type="submit" disabled={save.isPending}>
            Save changes
          </Button>
          {person.id !== me?.id && (
            <Button variant={person.is_active ? 'danger' : 'secondary'} onClick={() => save.mutate({ is_active: !person.is_active })}>
              {person.is_active ? 'Deactivate account' : 'Reactivate account'}
            </Button>
          )}
        </div>
        <div className="md:col-span-2">
          {done && <SuccessNote>{done}</SuccessNote>}
          {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
        </div>
      </form>
      <p className="mt-3 text-xs text-muted">People are never deleted: deactivated accounts keep their history and cannot sign in.</p>
    </Card>
  );
}

function DefaultHrContact() {
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ['people-settings'],
    queryFn: () => api<{ default_hr_contact: { id: string; name: string } | null; unassigned_employees: number }>('/people/settings'),
  });
  const [value, setValue] = useState<string | null>(null);
  const current = settings.data?.default_hr_contact ?? null;
  const chosen = value ?? current?.id ?? '';
  const save = useMutation({
    mutationFn: () => api('/people/settings', { method: 'PUT', body: { default_hr_contact: chosen || null } }),
    onSuccess: () => {
      setValue(null);
      void client.invalidateQueries({ queryKey: ['people-settings'] });
      void client.invalidateQueries({ queryKey: ['users'] });
    },
  });
  return (
    <Card className="mb-6">
      <h2 className="font-display text-lg font-semibold">Default HR contact</h2>
      <p className="mt-1 text-sm text-muted">
        People without a reporting manager go to the HR person who completed their onboarding, else to this person, else to any HR person.
        Managers never have a reporting manager; recruiters, HR and admins do not need one.
      </p>
      <div className="mt-3 grid max-w-xl gap-3 sm:grid-cols-[1fr_auto] sm:items-end">
        <PeoplePicker label="Default HR contact" kind="hr" value={chosen} onChange={setValue} noneLabel="Any HR person" current={current} />
        <Button onClick={() => save.mutate()} disabled={save.isPending || chosen === (current?.id ?? '')}>
          Save
        </Button>
      </div>
      {save.isSuccess && <SuccessNote>Saved. The change is in the audit log.</SuccessNote>}
      {save.isError && <ErrorNote>{errorText(save.error)}</ErrorNote>}
    </Card>
  );
}

const STATUS_STYLE: Record<string, string> = {
  active: 'bg-success-soft text-success',
  invite_pending: 'bg-warning-soft text-warning',
  deactivated: 'bg-ink/10 text-muted',
};

function target(u: AdminUser): AssignTarget {
  const m = u.reporting?.manager;
  return { id: u.id, name: u.full_name, department_id: u.employee?.department_id, manager: m ? { id: m.user_id, name: m.name } : null };
}

export function StaffAdminPage() {
  const client = useQueryClient();
  useDocumentTitle('People');
  const [params] = useSearchParams();
  const lists = useLists();
  const [role, setRole] = useState('');
  const [status, setStatus] = useState('');
  const [department, setDepartment] = useState('');
  const [reporting, setReporting] = useState(params.get('unassigned') === '1' ? 'unassigned' : '');
  const [q, setQ] = useState('');
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [selected, setSelected] = useState<Record<string, AdminUser>>({});
  const [assigning, setAssigning] = useState<AssignTarget[] | null>(null);
  const [removing, setRemoving] = useState<AssignTarget | null>(null);
  const [resending, setResending] = useState<AdminUser | null>(null);
  const [done, setDone] = useState('');

  const users = useQuery({
    queryKey: ['users', role, status, department, reporting, q, page],
    queryFn: () =>
      api<Paginated<AdminUser>>(
        `/users${qs({ role, status, department, unassigned: reporting === 'unassigned' ? 1 : undefined, q, page })}`,
      ),
  });
  const rows = users.data?.results ?? [];
  const selectable = rows.filter((u) => u.can_have_manager);
  const picked = Object.values(selected);
  const reset = () => setPage(1);
  const toggle = (u: AdminUser, on: boolean) =>
    setSelected((prev) => {
      const next = { ...prev };
      if (on) next[u.id] = u;
      else delete next[u.id];
      return next;
    });

  return (
    <>
      <PageHeader title="People" intro="Create staff accounts, assign roles and reporting managers, and correct locked details." />
      <InviteCard />
      <DefaultHrContact />
      <div className="mb-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <SelectField
          label="Role"
          value={role}
          onChange={(e) => {
            setRole(e.target.value);
            reset();
          }}
        >
          <option value="">Everyone</option>
          <option value="candidate">Candidates</option>
          {ROLE_OPTIONS.map((r) => (
            <option key={r.value} value={r.value}>
              {r.label}
            </option>
          ))}
          <option value="admin">Admins</option>
        </SelectField>
        <SelectField
          label="Status"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value);
            reset();
          }}
        >
          <option value="">Any status</option>
          <option value="active">Active</option>
          <option value="invite_pending">Invite pending</option>
          <option value="deactivated">Deactivated</option>
        </SelectField>
        <SelectField
          label="Department"
          value={department}
          onChange={(e) => {
            setDepartment(e.target.value);
            reset();
          }}
        >
          <option value="">All departments</option>
          {lists.departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </SelectField>
        <SelectField
          label="Reporting manager"
          value={reporting}
          onChange={(e) => {
            setReporting(e.target.value);
            reset();
          }}
        >
          <option value="">Anyone</option>
          <option value="unassigned">Unassigned (employees reporting to HR)</option>
        </SelectField>
        <TextField
          label="Search"
          type="search"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            reset();
          }}
        />
      </div>
      <div className="mb-3 flex min-h-11 flex-wrap items-center gap-3" aria-live="polite">
        {picked.length > 0 && (
          <>
            <span className="text-sm font-medium text-ink">{picked.length} selected</span>
            <Button onClick={() => setAssigning(picked.map(target))}>Assign reporting manager</Button>
            <Button variant="ghost" onClick={() => setSelected({})}>
              Clear selection
            </Button>
          </>
        )}
        {done && <SuccessNote>{done}</SuccessNote>}
      </div>
      {users.isPending && <PageLoader />}
      <div className="glass overflow-x-auto rounded-xl2" role="region" aria-label="People (scrolls sideways)" tabIndex={0}>
        <table className="w-full min-w-[60rem] text-left text-sm">
          <caption className="sr-only">Accounts</caption>
          <thead className="text-muted">
            <tr>
              <th scope="col" className="px-3 py-3 font-medium">
                <input
                  type="checkbox"
                  className="h-4 w-4"
                  aria-label="Select everyone on this page who can have a reporting manager"
                  checked={selectable.length > 0 && selectable.every((u) => selected[u.id])}
                  disabled={selectable.length === 0}
                  onChange={(e) => selectable.forEach((u) => toggle(u, e.target.checked))}
                />
              </th>
              <th scope="col" className="px-4 py-3 font-medium">
                Name
              </th>
              <th scope="col" className="px-4 py-3 font-medium">
                Role
              </th>
              <th scope="col" className="px-4 py-3 font-medium">
                Department
              </th>
              <th scope="col" className="px-4 py-3 font-medium">
                Status
              </th>
              <th scope="col" className="px-4 py-3 font-medium">
                Reporting manager
              </th>
              <th scope="col" className="px-4 py-3 font-medium">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((u) => {
              const line = u.reporting;
              return (
                <tr key={u.id} className="border-t border-ink/10" data-person={u.email}>
                  <td className="px-3 py-3">
                    {u.can_have_manager && (
                      <input
                        type="checkbox"
                        className="h-4 w-4"
                        aria-label={`Select ${u.full_name}`}
                        checked={Boolean(selected[u.id])}
                        onChange={(e) => toggle(u, e.target.checked)}
                      />
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <span className="font-medium text-ink">{u.full_name}</span>
                    <span className="block text-xs text-muted">{u.email}</span>
                  </td>
                  <td className="px-4 py-3">{u.role_label}</td>
                  <td className="px-4 py-3 text-ink-soft">{u.employee?.department ?? '—'}</td>
                  <td className="px-4 py-3">
                    <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${STATUS_STYLE[u.status ?? 'active']}`}>
                      {u.status_label ?? (u.is_active ? 'Active' : 'Deactivated')}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-ink-soft">
                    {u.role === 'manager' ? 'Managers report to nobody' : line ? line.label : '—'}
                  </td>
                  <td className="px-4 py-3">
                    <span className="flex flex-wrap justify-end gap-1">
                      {u.can_have_manager && (
                        <Button variant="secondary" className="min-h-9 px-2" onClick={() => setAssigning([target(u)])}>
                          {line?.manager ? 'Change' : 'Assign'}
                          <span className="sr-only"> reporting manager for {u.full_name}</span>
                        </Button>
                      )}
                      {u.can_have_manager && line?.manager && (
                        <Button variant="ghost" className="min-h-9 px-2" onClick={() => setRemoving(target(u))}>
                          Remove<span className="sr-only"> reporting manager for {u.full_name}</span>
                        </Button>
                      )}
                      {u.status === 'invite_pending' && u.role !== 'candidate' && (
                        <Button variant="secondary" className="min-h-9 px-2" onClick={() => setResending(u)}>
                          Resend invite<span className="sr-only"> to {u.full_name}</span>
                        </Button>
                      )}
                      <Button variant="ghost" className="min-h-9 px-2" onClick={() => setEditing(u)}>
                        Edit<span className="sr-only"> {u.full_name}</span>
                      </Button>
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <Pager page={page} hasNext={Boolean(users.data?.next)} hasPrevious={Boolean(users.data?.previous)} onChange={setPage} />
      {editing && <EditPerson key={editing.id} person={editing} onClose={() => setEditing(null)} />}
      {assigning && (
        <AssignManagerDialog
          people={assigning}
          onClose={() => setAssigning(null)}
          onDone={(text) => {
            setDone(text);
            setSelected({});
          }}
        />
      )}
      {removing && <RemoveManagerDialog person={removing} onClose={() => setRemoving(null)} onDone={setDone} />}
      {resending && (
        <ResendInviteDialog
          person={{ id: resending.id, name: resending.full_name, email: resending.email }}
          onClose={() => setResending(null)}
          onDone={(text) => {
            setDone(text);
            void client.invalidateQueries({ queryKey: ['users'] });
          }}
        />
      )}
    </>
  );
}
