import { afterEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_PREFS } from '../src/lib/prefs';
import { DEFAULT_SETTINGS } from '../src/lib/storage';
import {
  renderActions,
  renderLeads,
  renderNotifications,
  renderPair,
  renderSettings,
  renderTabs,
  renderThread,
  tabsFor,
  type ActionItem,
  type Section,
} from '../src/popup/views';

afterEach(() => document.body.replaceChildren());

function mount(el: HTMLElement) {
  document.body.append(el);
  return el;
}
const flush = () => new Promise((r) => setTimeout(r, 0));
const byText = (root: Element, text: string) =>
  Array.from(root.querySelectorAll('button')).find((b) => b.textContent?.trim() === text) as HTMLButtonElement;

const reasons = [
  { value: 'skills_gap', label: 'Required skills not shown' },
  { value: 'other', label: 'Other' },
];

const ROLES: Record<string, Section[]> = {
  recruiter: [
    {
      key: 'new_applications',
      label: 'New applications',
      items: [
        {
          kind: 'application',
          id: 'a1',
          title: 'Candidate 7F3A',
          subtitle: 'Backend Engineer · APP-2026-48213',
          open_url: '/recruiter/jobs/j1/applications',
          actions: [
            { key: 'shortlist', label: 'Shortlist', danger: false },
            { key: 'reject', label: 'Reject', danger: true, reason_required: true, reason_label: 'Why not this time', reasons },
          ],
        },
      ],
    },
    {
      key: 'upcoming_interviews',
      label: 'Upcoming interviews (7 days)',
      items: [{ kind: 'interview', id: 'i1', title: 'Candidate 7F3A', subtitle: 'Technical interview · Thu 17 Dec, 11:00 IST', open_url: '/interviews', actions: [] }],
    },
  ],
  hr: [
    {
      key: 'documents',
      label: 'Documents to review',
      items: [
        {
          kind: 'document',
          id: 'd1',
          title: 'PAN card: Asha Verma',
          subtitle: 'Backend Engineer',
          open_url: '/hr/pipeline/a1',
          actions: [
            { key: 'approve', label: 'Approve', danger: false },
            { key: 'reupload', label: 'Ask for a re-upload', danger: true, reason_required: true, reason_label: 'What needs fixing', reasons: [] },
          ],
        },
      ],
    },
    { key: 'onboarding', label: 'Onboarding in progress', items: [{ kind: 'joiner', id: 'e1', title: 'Ravi Kumar', subtitle: 'Engineering · 3 onboarding tasks open', open_url: '/onboarding/e1', actions: [] }] },
    { key: 'hr_rounds_today', label: 'HR rounds today', items: [{ kind: 'interview', id: 'i2', title: 'Candidate 9B21', subtitle: 'Data Analyst · Wed 16 Dec, 15:00 IST', open_url: '/hr/pipeline/a2', actions: [] }] },
  ],
  manager: [
    { key: 'leave', label: 'Leave to approve', items: [{ kind: 'leave', id: 'l1', title: 'Divya Pillai', subtitle: 'Casual leave: 21 Dec to 22 Dec (2 days)', open_url: '/leave/approvals', actions: [{ key: 'approve', label: 'Approve', danger: false }, { key: 'reject', label: 'Reject', danger: true, reason_required: true, reason_label: 'Note for them', reasons: [] }] }] },
    { key: 'regularisations', label: 'Attendance corrections', items: [] },
    { key: 'team_today', label: 'Team today', items: [{ kind: 'teammate', id: 'e2', title: 'Arjun Rao', subtitle: 'Checked in (office)', open_url: '/attendance', actions: [] }] },
  ],
  employee: [
    { key: 'attendance', label: 'Today', items: [{ kind: 'attendance', id: 'e3', title: 'Not checked in yet', subtitle: 'Hyderabad', open_url: '/attendance', actions: [{ key: 'check_in_office', label: 'Check in (office)', danger: false }, { key: 'check_in_remote', label: 'Check in (remote)', danger: false }] }] },
    { key: 'leave_balance', label: 'Leave balance', items: [{ kind: 'balance', id: 'casual', title: 'Casual leave', subtitle: '6 days available', open_url: '/leave', actions: [] }] },
    { key: 'payslip', label: 'Payslip', items: [{ kind: 'payslip', id: 'p1', title: 'Payslip for November 2026 is ready', subtitle: 'Open it in TalentPath to see the figures.', open_url: '/payroll/payslips/p1', actions: [] }] },
  ],
  admin: [
    { key: 'failed_emails', label: 'Failed emails', items: [{ kind: 'email', id: 'm1', title: 'Welcome', subtitle: 'welcome · SMTP timeout', open_url: '/admin/outbox', actions: [{ key: 'retry', label: 'Retry', danger: false }] }] },
    { key: 'anomalies', label: 'Payroll anomaly flags', items: [{ kind: 'anomaly', id: 'f1', title: 'Pay changed by 40%', subtitle: 'Run 2026-11-01', open_url: '/payroll', actions: [] }] },
    { key: 'invites', label: 'Invites not accepted yet', items: [{ kind: 'invite', id: 'u1', title: 'New Recruiter', subtitle: 'Recruiter', open_url: '/admin/staff', actions: [] }] },
  ],
};

describe('popup per role', () => {
  it.each([
    ['recruiter', ['New applications', 'Upcoming interviews (7 days)'], ['Shortlist', 'Reject']],
    ['hr', ['Documents to review', 'Onboarding in progress', 'HR rounds today'], ['Approve', 'Ask for a re-upload']],
    ['manager', ['Leave to approve', 'Team today'], ['Approve', 'Reject']],
    ['employee', ['Today', 'Leave balance', 'Payslip'], ['Check in (office)', 'Check in (remote)']],
    ['admin', ['Failed emails', 'Payroll anomaly flags', 'Invites not accepted yet'], ['Retry']],
  ])('renders the %s quick actions, each with Open in TalentPath', (role, headings, actions) => {
    const root = mount(renderActions(ROLES[role], { onAct: vi.fn(), onOpen: vi.fn() }));
    expect(Array.from(root.querySelectorAll('h2')).map((x) => x.textContent)).toEqual(headings);
    for (const label of actions) expect(byText(root, label)).toBeTruthy();
    const items = root.querySelectorAll('li.card');
    expect(items.length).toBeGreaterThan(0);
    items.forEach((li) => expect(byText(li, 'Open in TalentPath')).toBeTruthy());
    // Empty sections are left out (the manager has no corrections waiting).
    expect(root.textContent).not.toContain('Attendance corrections');
  });

  it('asks before acting, needs a reason to reject, and sends confirm only after Yes', async () => {
    const onAct = vi.fn(async (_item: ActionItem, action) => `${action.label} done.`);
    const root = mount(renderActions(ROLES.recruiter, { onAct, onOpen: vi.fn() }));
    byText(root, 'Reject').click();
    expect(onAct).not.toHaveBeenCalled();
    const group = root.querySelector('[role="group"]')!;
    expect(group.getAttribute('aria-label')).toBe('Confirm Reject');
    byText(group, 'Yes, reject').click();
    await flush();
    expect(onAct).not.toHaveBeenCalled();
    expect(group.querySelector('[role="alert"]')!.textContent).toMatch(/reason/);
    const select = group.querySelector('select')!;
    select.value = 'skills_gap';
    byText(group, 'Yes, reject').click();
    await flush();
    expect(onAct).toHaveBeenCalledWith(expect.objectContaining({ id: 'a1' }), expect.objectContaining({ key: 'reject' }), 'skills_gap');
    expect(root.textContent).toContain('Reject done.');
  });

  it('Cancel puts the buttons back without acting', () => {
    const onAct = vi.fn();
    const root = mount(renderActions(ROLES.employee, { onAct, onOpen: vi.fn() }));
    byText(root, 'Check in (office)').click();
    byText(root, 'Cancel').click();
    expect(byText(root, 'Check in (office)')).toBeTruthy();
    expect(onAct).not.toHaveBeenCalled();
  });

  it('shows the error when the server refuses', async () => {
    const onAct = vi.fn(async () => {
      throw new Error('Your role is not allowed to perform this action.');
    });
    const root = mount(renderActions(ROLES.admin, { onAct, onOpen: vi.fn() }));
    byText(root, 'Retry').click();
    byText(root, 'Yes, retry').click();
    await flush();
    expect(root.querySelector('[role="alert"]')!.textContent).toBe('Your role is not allowed to perform this action.');
  });
});

describe('notifications, tabs, messages and settings', () => {
  it('lists notifications with unread markers and marks all read', () => {
    const onMarkAll = vi.fn();
    const onOpen = vi.fn();
    const root = mount(
      renderNotifications(
        [
          { id: 'n1', title: 'New message from Meera', body: 'Could you share…', link: '/messages/t1', read: false, created_at: '2026-12-16T09:00:00Z' },
          { id: 'n2', title: 'Leave approved', body: '', link: '/leave', read: true, created_at: '2026-12-15T09:00:00Z' },
        ],
        { onOpen, onMarkAll },
      ),
    );
    expect(root.textContent).toContain('1 unread');
    expect(root.querySelector('.sr-only')!.textContent).toBe('Unread: ');
    byText(root, 'Mark all read').click();
    expect(onMarkAll).toHaveBeenCalled();
    byText(root, 'Open in TalentPath').click();
    expect(onOpen).toHaveBeenCalledWith('/messages/t1', 'n1');
  });

  it('says when quiet hours hold notifications back', () => {
    const root = mount(renderNotifications([], { onOpen: vi.fn(), onMarkAll: vi.fn() }, { ...DEFAULT_PREFS, in_quiet_hours: true }));
    expect(root.textContent).toContain('Quiet hours until 08:00');
    expect(root.textContent).toContain('Morning summary comes at 08:30');
  });

  it('shows the Leads tab only for recruiters and HR, and lists their leads', () => {
    expect(tabsFor(['notifications', 'actions', 'messages', 'leads']).map((t) => t.key)).toEqual([
      'notifications',
      'actions',
      'messages',
      'leads',
      'settings',
    ]);
    expect(tabsFor(['notifications', 'actions', 'messages']).map((t) => t.key)).not.toContain('leads');
    const onOpen = vi.fn();
    const root = mount(
      renderLeads(
        [
          {
            id: 'l1',
            url: 'https://example.com/in/asha',
            title: 'Asha R.',
            note: 'Strong Django work',
            status_label: 'New',
            job: { id: 'j1', title: 'Backend Engineer' },
            created_at: '2026-12-16T09:00:00Z',
          },
        ],
        onOpen,
      ),
    );
    expect(root.querySelector('[aria-label="Sourcing leads"]')!.textContent).toContain('New · Backend Engineer');
    byText(root, 'Open all leads in TalentPath').click();
    expect(onOpen).toHaveBeenCalledWith('/recruiter/leads');
  });

  it('hides the reply box in a conversation the person may only read', () => {
    const root = mount(
      renderThread(
        { id: 't1', subject: 'S', with: 'X', preview: '', last_from: '', unread: false, last_message_at: null, link: '/m', messages: [], can_reply: false, email_warning: 'Their email address bounced.' },
        { templates: [], onDraft: vi.fn(), onReply: vi.fn(), onBack: vi.fn(), onOpen: vi.fn() },
      ),
    );
    expect(root.querySelector('textarea')).toBeNull();
    expect(root.textContent).toContain('Their email address bounced.');
  });

  it('builds a keyboard tab list with counts', () => {
    const onChange = vi.fn();
    // A manager (no Leads tab): Notifications, Actions, Messages, Settings.
    const root = mount(renderTabs('actions', { notifications: 3, actions: 0, messages: 120 }, onChange, tabsFor(['notifications'])));
    const tabs = root.querySelectorAll('[role="tab"]');
    expect(tabs).toHaveLength(4);
    expect(tabs[1].getAttribute('aria-selected')).toBe('true');
    expect(tabs[1].getAttribute('tabindex')).toBe('0');
    expect(tabs[0].getAttribute('tabindex')).toBe('-1');
    expect(tabs[2].textContent).toContain('99+');
    tabs[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    expect(onChange).toHaveBeenCalledWith('messages');
    tabs[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }));
    expect(onChange).toHaveBeenCalledWith('notifications');
  });

  it('drafts into the reply box and never sends by itself', async () => {
    const onReply = vi.fn(async () => undefined);
    const onDraft = vi.fn(async () => 'Hi Asha,\n\nThanks!');
    const root = mount(
      renderThread(
        { id: 't1', subject: 'Your application', with: 'Candidate 7F3A', preview: '', last_from: '', unread: false, last_message_at: null, link: '/messages/t1', messages: [{ id: 'm1', author: 'You', mine: true, body: 'Hello', status_label: 'Opened', created_at: '2026-12-16T09:00:00Z' }] },
        { templates: [{ key: 'thanks', label: 'Thank you' }], onDraft, onReply, onBack: vi.fn(), onOpen: vi.fn() },
      ),
    );
    expect(root.textContent).toContain('Opened');
    byText(root, 'Draft with HIRA').click();
    await flush();
    expect((root.querySelector('textarea') as HTMLTextAreaElement).value).toBe('Hi Asha,\n\nThanks!');
    expect(onReply).not.toHaveBeenCalled();
    byText(root, 'Send').click();
    await flush();
    expect(onReply).toHaveBeenCalledWith('Hi Asha,\n\nThanks!');
  });

  it('never puts message text into markup', () => {
    const root = mount(
      renderThread(
        { id: 't1', subject: '<img src=x onerror=alert(1)>', with: 'X', preview: '', last_from: '', unread: false, last_message_at: null, link: '/m', messages: [{ id: 'm1', author: '<b>a</b>', mine: false, body: '<script>alert(1)</script>', status_label: '', created_at: '2026-12-16T09:00:00Z' }] },
        { templates: [], onDraft: vi.fn(), onReply: vi.fn(), onBack: vi.fn(), onOpen: vi.fn() },
      ),
    );
    expect(root.querySelector('img, script, b')).toBeNull();
    expect(root.textContent).toContain('<script>alert(1)</script>');
  });

  it('pairs with a labelled form and checks the code', async () => {
    const onPair = vi.fn(async () => {
      throw new Error('That code is wrong, used or expired.');
    });
    const root = mount(renderPair(DEFAULT_SETTINGS, '', onPair));
    for (const id of ['site', 'device', 'code']) expect(root.querySelector(`label[for="${id}"]`)).toBeTruthy();
    (root.querySelector('#code') as HTMLInputElement).value = '123456';
    root.dispatchEvent(new Event('submit', { cancelable: true }));
    await flush();
    expect(onPair).toHaveBeenCalledWith('http://localhost:5173', expect.any(String), '123456');
    expect(root.querySelector('[role="alert"]')!.textContent).toBe('That code is wrong, used or expired.');
  });

  it('saves quiet hours, the summary time, the time zone and notification types, and asks before signing out', async () => {
    const onSave = vi.fn(async () => undefined);
    const onSignOut = vi.fn(async () => undefined);
    const root = mount(renderSettings(DEFAULT_SETTINGS, DEFAULT_PREFS, { name: 'Meera', role_label: 'Recruiter' }, { onSave, onSignOut }));
    for (const id of ['quiet-on', 'quiet-start', 'quiet-end', 'digest-time', 'time-zone', 'type-payroll'])
      expect(root.querySelector(`label[for="${id}"]`)).toBeTruthy();
    expect((root.querySelector('#quiet-start') as HTMLInputElement).value).toBe('21:00');
    expect((root.querySelector('#digest-time') as HTMLInputElement).value).toBe('08:30');
    expect((root.querySelector('#time-zone') as HTMLSelectElement).value).toBe('Asia/Kolkata');
    expect(root.textContent).toContain('localhost:5173');
    (root.querySelector('#quiet-end') as HTMLInputElement).value = '07:30';
    (root.querySelector('#time-zone') as HTMLSelectElement).value = 'Europe/London';
    (root.querySelector('#type-payroll') as HTMLInputElement).checked = false;
    root.dispatchEvent(new Event('submit', { cancelable: true }));
    await flush();
    expect(onSave).toHaveBeenCalledWith({
      quiet_enabled: false, // D-182: off until switched on
      quiet_start: '21:00',
      quiet_end: '07:30',
      digest_time: '08:30',
      time_zone: 'Europe/London',
      desktop_types: { ...DEFAULT_PREFS.desktop_types, payroll: false },
    });
    expect(root.querySelector('[role="status"]')!.textContent).toContain('Saved');
    byText(root, 'Sign out').click();
    expect(onSignOut).not.toHaveBeenCalled();
    byText(root, 'Yes, sign out and disconnect').click();
    await flush();
    expect(onSignOut).toHaveBeenCalled();
  });
});
