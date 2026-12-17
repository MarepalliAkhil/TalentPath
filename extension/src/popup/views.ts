/**
 * D-175, D-178: the popup's views. Each takes data and handlers and returns an element, so the tests can
 * render every role's popup without a browser.
 */
import type { Item } from '../lib/digest';
import { TIME_ZONES, type Prefs } from '../lib/prefs';
import { insertAt, recogniserClass, VOICE_LANGUAGES, VOICE_NOTE, type Recogniser } from '../lib/voice';
import type { Settings } from '../lib/storage';
import { clear, h, when } from './dom';

// ---------------------------------------------------------------- types from the API
export interface ActionDef {
  key: string;
  label: string;
  danger: boolean;
  reason_required?: boolean;
  reason_label?: string;
  reasons?: { value: string; label: string }[];
}

export interface ActionItem {
  kind: string;
  id: string;
  title: string;
  subtitle: string;
  open_url: string;
  actions: ActionDef[];
}

export interface Section {
  key: string;
  label: string;
  items: ActionItem[];
}

export interface ThreadSummary {
  id: string;
  subject: string;
  with: string;
  preview: string;
  last_from: string;
  unread: boolean;
  last_message_at: string | null;
  link: string;
}

export interface ThreadMessage {
  id: string;
  author: string;
  mine: boolean;
  body: string;
  status_label: string;
  created_at: string;
}

export interface ThreadDetail extends ThreadSummary {
  messages: ThreadMessage[];
  can_reply?: boolean;
  email_warning?: string;
}

export interface Lead {
  id: string;
  url: string;
  title: string;
  note: string;
  status_label: string;
  job: { id: string; title: string } | null;
  created_at: string;
}

export interface Recipient {
  key: string;
  label: string;
  detail: string;
}

export type TabKey = 'notifications' | 'actions' | 'messages' | 'leads' | 'settings';
export const TABS: { key: TabKey; label: string }[] = [
  { key: 'notifications', label: 'Notifications' },
  { key: 'actions', label: 'Actions' },
  { key: 'messages', label: 'Messages' },
  { key: 'leads', label: 'Leads' },
  { key: 'settings', label: 'Settings' },
];

/** Leads only for recruiters and HR (their token has the "leads" scope). */
export function tabsFor(scopes: string[]): { key: TabKey; label: string }[] {
  return TABS.filter((t) => t.key !== 'leads' || scopes.includes('leads'));
}

function openLink(path: string, onOpen: (path: string) => void, label = 'Open in TalentPath') {
  return h('button', { type: 'button', className: 'link', onClick: () => onOpen(path) }, label);
}

function status(text: string, tone: 'ok' | 'error' | 'info' = 'info') {
  return h('p', { className: `note ${tone}`, role: tone === 'error' ? 'alert' : 'status' }, text);
}

// ---------------------------------------------------------------- tabs
/** A keyboard-friendly tab list (arrow keys, Home and End move between tabs). */
export function renderTabs(
  active: TabKey,
  counts: Partial<Record<TabKey, number>>,
  onChange: (tab: TabKey) => void,
  tabs: { key: TabKey; label: string }[] = TABS,
): HTMLElement {
  const list = h('div', { role: 'tablist', 'aria-label': 'TalentPath', className: 'tabs' });
  tabs.forEach((tab, i) => {
    const count = counts[tab.key] ?? 0;
    const button = h(
      'button',
      {
        type: 'button',
        role: 'tab',
        id: `tab-${tab.key}`,
        'aria-selected': String(tab.key === active),
        'aria-controls': 'panel',
        tabindex: tab.key === active ? 0 : -1,
        className: 'tab',
        onClick: () => onChange(tab.key),
        onKeydown: (event: Event) => {
          const key = (event as KeyboardEvent).key;
          const order = tabs.map((t) => t.key);
          let next = -1;
          if (key === 'ArrowRight') next = (i + 1) % order.length;
          if (key === 'ArrowLeft') next = (i - 1 + order.length) % order.length;
          if (key === 'Home') next = 0;
          if (key === 'End') next = order.length - 1;
          if (next >= 0) {
            event.preventDefault();
            onChange(order[next]);
          }
        },
      },
      tab.label,
      count > 0 ? h('span', { className: 'count', 'aria-label': `${count} new` }, count > 99 ? '99+' : String(count)) : null,
    );
    list.append(button);
  });
  return list;
}

// ---------------------------------------------------------------- notifications
export function renderNotifications(
  items: Item[],
  handlers: { onOpen: (path: string, id: string) => void; onMarkAll: () => void },
  prefs?: Prefs,
): HTMLElement {
  const unread = items.filter((n) => !n.read).length;
  const quiet = prefs?.in_quiet_hours
    ? h(
        'p',
        { className: 'note info', role: 'status' },
        `Quiet hours until ${prefs.quiet_end}: no pop-ups except interviews within 24 hours and offer deadlines. Your Morning summary comes at ${prefs.digest_time}.`,
      )
    : null;
  if (items.length === 0) return h('div', { className: 'empty' }, quiet, h('p', {}, 'Nothing new. You are all caught up.'));
  return h(
    'div',
    {},
    quiet,
    h(
      'div',
      { className: 'row between' },
      h('p', { className: 'muted' }, unread ? `${unread} unread` : 'All read'),
      unread ? h('button', { type: 'button', className: 'link', onClick: handlers.onMarkAll }, 'Mark all read') : null,
    ),
    h(
      'ul',
      { className: 'list', 'aria-label': 'Notifications' },
      ...items.map((n) =>
        h(
          'li',
          { className: `card${n.read ? '' : ' unread'}` },
          h('p', { className: 'title' }, n.read ? '' : h('span', { className: 'dot', 'aria-hidden': 'true' }), n.read ? '' : h('span', { className: 'sr-only' }, 'Unread: '), n.title),
          n.body ? h('p', { className: 'body' }, n.body) : null,
          h('p', { className: 'meta' }, when(n.created_at), ' · ', openLink(n.link || '/notifications', (p) => handlers.onOpen(p, n.id))),
        ),
      ),
    ),
  );
}

// ---------------------------------------------------------------- quick actions
/**
 * Each action asks first: a confirmation panel (with the reason when one is required) replaces the
 * buttons until the person confirms or cancels.
 */
export function renderActions(
  sections: Section[],
  handlers: {
    onAct: (item: ActionItem, action: ActionDef, reason: string) => Promise<string>;
    onOpen: (path: string) => void;
  },
): HTMLElement {
  const root = h('div', {});
  const shown = sections.filter((s) => s.items.length > 0);
  if (shown.length === 0) {
    root.append(h('div', { className: 'empty' }, h('p', {}, 'Nothing needs you right now.')));
    return root;
  }
  for (const section of shown) {
    const headingId = `section-${section.key}`;
    root.append(
      h(
        'section',
        { 'aria-labelledby': headingId, className: 'section' },
        h('h2', { id: headingId }, section.label),
        h('ul', { className: 'list' }, ...section.items.map((item) => actionItem(item, handlers))),
      ),
    );
  }
  return root;
}

function actionItem(
  item: ActionItem,
  handlers: { onAct: (item: ActionItem, action: ActionDef, reason: string) => Promise<string>; onOpen: (path: string) => void },
): HTMLElement {
  const footer = h('div', { className: 'row wrap' });
  const li = h(
    'li',
    { className: 'card', 'data-kind': item.kind },
    h('p', { className: 'title' }, item.title),
    item.subtitle ? h('p', { className: 'body' }, item.subtitle) : null,
    footer,
  );
  const showButtons = (note?: HTMLElement) => {
    clear(
      footer,
      ...item.actions.map((action) =>
        h(
          'button',
          {
            type: 'button',
            className: action.danger ? 'btn danger' : 'btn',
            'aria-label': `${action.label}: ${item.title}`,
            onClick: () => confirm(action),
          },
          action.label,
        ),
      ),
      openLink(item.open_url, handlers.onOpen),
    );
    if (note) footer.append(note);
  };
  const confirm = (action: ActionDef) => {
    const panel = h('div', { className: 'confirm', role: 'group', 'aria-label': `Confirm ${action.label}` });
    let reasonValue = () => '';
    panel.append(h('p', { className: 'title' }, `${action.label}: ${item.title}?`));
    if (action.reason_required && action.reasons && action.reasons.length) {
      const select = h(
        'select',
        { 'aria-label': action.reason_label ?? 'Reason', required: true },
        h('option', { value: '' }, 'Choose a reason'),
        ...action.reasons.map((r) => h('option', { value: r.value }, r.label)),
      );
      reasonValue = () => select.value;
      panel.append(h('label', { className: 'field' }, h('span', {}, action.reason_label ?? 'Reason'), select));
    } else if (action.reason_required) {
      const area = h('textarea', { 'aria-label': action.reason_label ?? 'Reason', rows: 2, maxlength: 300, required: true });
      reasonValue = () => area.value.trim();
      panel.append(h('label', { className: 'field' }, h('span', {}, action.reason_label ?? 'Reason'), area));
    }
    const error = h('p', { className: 'note error', role: 'alert', hidden: true });
    const yes = h(
      'button',
      {
        type: 'button',
        className: action.danger ? 'btn danger' : 'btn',
        onClick: async () => {
          const reason = reasonValue();
          if (action.reason_required && !reason) {
            error.hidden = false;
            error.textContent = 'Choose or write a reason first.';
            return;
          }
          yes.setAttribute('disabled', '');
          try {
            const done = await handlers.onAct(item, action, reason);
            clear(footer, status(done, 'ok'), openLink(item.open_url, handlers.onOpen));
          } catch (e) {
            yes.removeAttribute('disabled');
            error.hidden = false;
            error.textContent = e instanceof Error ? e.message : 'That did not work.';
          }
        },
      },
      `Yes, ${action.label.toLowerCase()}`,
    );
    const no = h('button', { type: 'button', className: 'btn ghost', onClick: () => showButtons() }, 'Cancel');
    panel.append(h('div', { className: 'row' }, yes, no), error);
    clear(footer, panel);
    (panel.querySelector('select, textarea') as HTMLElement | null)?.focus() ?? yes.focus();
  };
  showButtons();
  return li;
}

// ---------------------------------------------------------------- messages
export function renderThreads(
  threads: ThreadSummary[],
  handlers: { onOpen: (id: string) => void; onNew: () => void; canStart: boolean },
): HTMLElement {
  return h(
    'div',
    {},
    h(
      'div',
      { className: 'row between' },
      h('p', { className: 'muted' }, threads.length ? `${threads.filter((t) => t.unread).length} unread` : 'No conversations yet.'),
      handlers.canStart ? h('button', { type: 'button', className: 'btn', onClick: handlers.onNew }, 'New message') : null,
    ),
    h(
      'ul',
      { className: 'list', 'aria-label': 'Conversations' },
      ...threads.map((t) =>
        h(
          'li',
          {},
          h(
            'button',
            { type: 'button', className: `card thread${t.unread ? ' unread' : ''}`, onClick: () => handlers.onOpen(t.id) },
            h('span', { className: 'title' }, t.unread ? h('span', { className: 'sr-only' }, 'Unread: ') : '', t.with),
            h('span', { className: 'body' }, t.subject),
            t.preview ? h('span', { className: 'meta' }, `${t.last_from}: ${t.preview}`) : null,
          ),
        ),
      ),
    ),
  );
}

/**
 * D-184: a microphone button for a message box. Tap to start, tap to stop; interim words appear at the
 * cursor and stay editable. The first time, `ensureMic` opens the permission page (popups cannot ask).
 */
export function voiceTools(area: HTMLTextAreaElement, ensureMic: () => Promise<boolean>): HTMLElement {
  const Recognition = recogniserClass();
  if (!Recognition) {
    return h('p', { className: 'muted', title: 'Voice typing is not available in this browser.' }, 'Voice typing is not available here.');
  }
  const lang = h('select', { 'aria-label': 'Voice typing language' }, ...VOICE_LANGUAGES.map((l) => h('option', { value: l.code }, l.label)));
  const status = h('p', { className: 'note', role: 'status' });
  const button = h('button', { type: 'button', className: 'btn ghost', 'aria-pressed': 'false' }, 'Voice typing');
  let current: Recogniser | null = null;
  let before = '';
  let after = '';
  let committed = '';
  button.addEventListener('click', async () => {
    if (current) {
      current.stop();
      return;
    }
    if (!(await ensureMic())) {
      status.textContent = 'Allow the microphone in the page that opened, then tap Voice typing again.';
      return;
    }
    const at = area.selectionStart ?? area.value.length;
    before = area.value.slice(0, at);
    after = area.value.slice(at);
    committed = '';
    const r = new Recognition();
    r.lang = lang.value;
    r.interimResults = true;
    r.continuous = true;
    r.onresult = (event) => {
      let interim = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) committed = `${committed} ${result[0]?.transcript ?? ''}`.trim();
        else interim += result[0]?.transcript ?? '';
      }
      area.value = insertAt(before, `${committed} ${interim}`, after);
    };
    r.onerror = (event) => {
      status.textContent =
        event.error === 'not-allowed' ? 'The microphone is blocked. Open Settings, then Voice typing help.' : 'Voice typing stopped.';
    };
    r.onend = () => {
      current = null;
      if (committed) area.value = insertAt(before, committed, after);
      button.textContent = 'Voice typing';
      button.setAttribute('aria-pressed', 'false');
      if (status.textContent === `Listening... ${VOICE_NOTE}`) status.textContent = '';
      area.focus();
    };
    current = r;
    button.textContent = 'Stop';
    button.setAttribute('aria-pressed', 'true');
    status.textContent = `Listening... ${VOICE_NOTE}`;
    r.start();
  });
  return h('div', { className: 'stack' }, h('div', { className: 'row' }, button, lang), status);
}

function draftTools(templates: { key: string; label: string }[], onDraft: (template: string) => Promise<string>, area: HTMLTextAreaElement) {
  const select = h(
    'select',
    { 'aria-label': 'Template' },
    h('option', { value: '' }, 'Choose a template'),
    ...templates.map((t) => h('option', { value: t.key }, t.label)),
  );
  const note = h('p', { className: 'note info', role: 'status' });
  const button = h(
    'button',
    {
      type: 'button',
      className: 'btn ghost',
      onClick: async () => {
        button.setAttribute('disabled', '');
        try {
          area.value = await onDraft(select.value);
          note.textContent = 'Draft only: edit it, then press Send. Nothing is sent by itself.';
          area.focus();
        } catch (e) {
          note.textContent = e instanceof Error ? e.message : 'Could not draft.';
        } finally {
          button.removeAttribute('disabled');
        }
      },
    },
    'Draft with HIRA',
  );
  return h('div', { className: 'stack' }, h('div', { className: 'row' }, select, button), note);
}

export function renderThread(
  thread: ThreadDetail,
  handlers: {
    templates: { key: string; label: string }[];
    onDraft: (template: string) => Promise<string>;
    onReply: (body: string) => Promise<void>;
    onBack: () => void;
    onOpen: (path: string) => void;
    ensureMic?: () => Promise<boolean>;
  },
): HTMLElement {
  const area = h('textarea', { 'aria-label': 'Your reply', rows: 3, maxlength: 5000 });
  const note = h('p', { className: 'note', role: 'status' });
  return h(
    'div',
    { className: 'stack' },
    h('button', { type: 'button', className: 'link', onClick: handlers.onBack }, '← All conversations'),
    h('h2', {}, thread.subject),
    h('p', { className: 'muted' }, `With ${thread.with} · `, openLink(thread.link, handlers.onOpen)),
    thread.email_warning ? h('p', { className: 'note error', role: 'note' }, thread.email_warning) : null,
    h(
      'ol',
      { className: 'list', 'aria-label': 'Messages' },
      ...thread.messages.map((m) =>
        h(
          'li',
          { className: `bubble${m.mine ? ' mine' : ''}` },
          h('p', { className: 'meta' }, `${m.author} · ${when(m.created_at)}${m.mine ? ` · ${m.status_label}` : ''}`),
          h('p', { className: 'body pre' }, m.body),
        ),
      ),
    ),
    ...(thread.can_reply === false
      ? [h('p', { className: 'muted' }, 'You can read this conversation but not reply to it.')]
      : [
          handlers.templates.length ? draftTools(handlers.templates, handlers.onDraft, area) : null,
          area,
          handlers.ensureMic ? voiceTools(area, handlers.ensureMic) : null,
          h(
            'button',
            {
              type: 'button',
              className: 'btn',
              onClick: async () => {
                if (!area.value.trim()) return;
                try {
                  await handlers.onReply(area.value);
                  area.value = '';
                  note.textContent = 'Sent.';
                } catch (e) {
                  note.textContent = e instanceof Error ? e.message : 'Not sent.';
                }
              },
            },
            'Send',
          ),
          note,
        ]),
  );
}

// ---------------------------------------------------------------- sourcing leads (recruiters and HR)
export function renderLeads(leads: Lead[], onOpen: (path: string) => void): HTMLElement {
  return h(
    'div',
    {},
    h(
      'p',
      { className: 'muted' },
      'Right-click any page and choose Save page to TalentPath. Only the address, the title and your note are kept.',
    ),
    leads.length === 0
      ? h('div', { className: 'empty' }, h('p', {}, 'No leads yet.'))
      : h(
          'ul',
          { className: 'list', 'aria-label': 'Sourcing leads' },
          ...leads.slice(0, 20).map((l) =>
            h(
              'li',
              { className: 'card' },
              h('p', { className: 'title' }, l.title || l.url),
              h('p', { className: 'body' }, `${l.status_label}${l.job ? ` · ${l.job.title}` : ''}`),
              l.note ? h('p', { className: 'meta' }, l.note) : null,
            ),
          ),
        ),
    openLink('/recruiter/leads', onOpen, 'Open all leads in TalentPath'),
  );
}

export function renderCompose(handlers: {
  search: (q: string) => Promise<Recipient[]>;
  templates: (to: string) => Promise<{ key: string; label: string }[]>;
  draft: (to: string, template: string) => Promise<string>;
  send: (to: string, body: string) => Promise<void>;
  onBack: () => void;
  ensureMic?: () => Promise<boolean>;
}): HTMLElement {
  const root = h('div', { className: 'stack' });
  const results = h('ul', { className: 'list', 'aria-label': 'People you can message' });
  const input = h('input', { type: 'search', 'aria-label': 'Search people you can message', placeholder: 'Search by name' });
  const body = h('div', { className: 'stack' });
  const pick = async (r: Recipient) => {
    const area = h('textarea', { 'aria-label': 'Message', rows: 5, maxlength: 5000 });
    const note = h('p', { className: 'note', role: 'status' });
    const templates = await handlers.templates(r.key).catch(() => []);
    clear(
      body,
      h('p', {}, h('span', { className: 'muted' }, 'To: '), h('strong', {}, r.label)),
      templates.length ? draftTools(templates, (t) => handlers.draft(r.key, t), area) : h('span', {}),
      area,
      handlers.ensureMic ? voiceTools(area, handlers.ensureMic) : h('span', {}),
      h(
        'button',
        {
          type: 'button',
          className: 'btn',
          onClick: async () => {
            if (!area.value.trim()) return;
            try {
              await handlers.send(r.key, area.value);
            } catch (e) {
              note.textContent = e instanceof Error ? e.message : 'Not sent.';
            }
          },
        },
        'Send',
      ),
      note,
    );
    clear(results);
    area.focus();
  };
  const refresh = async () => {
    const found = await handlers.search(input.value).catch(() => []);
    clear(
      results,
      ...(found.length
        ? found.map((r) =>
            h('li', {}, h('button', { type: 'button', className: 'card thread', onClick: () => void pick(r) }, h('span', { className: 'title' }, r.label), h('span', { className: 'body' }, r.detail))),
          )
        : [h('li', { className: 'muted' }, 'Nobody matches.')]),
    );
  };
  input.addEventListener('input', () => void refresh());
  root.append(
    h('button', { type: 'button', className: 'link', onClick: handlers.onBack }, '← All conversations'),
    h('h2', {}, 'New message'),
    input,
    results,
    body,
  );
  void refresh();
  return root;
}

// ---------------------------------------------------------------- pairing and settings
export function renderPair(
  settings: Settings,
  error: string,
  onPair: (site: string, name: string, code: string) => Promise<void>,
): HTMLElement {
  const site = h('input', { type: 'url', id: 'site', value: settings.siteUrl, required: true, autocomplete: 'url' });
  const name = h('input', { type: 'text', id: 'device', value: settings.deviceName || defaultDeviceName(), maxlength: 80 });
  const code = h('input', { type: 'text', id: 'code', inputmode: 'numeric', pattern: '[0-9]{6}', maxlength: 6, autocomplete: 'one-time-code', required: true });
  const note = h('p', { className: error ? 'note error' : 'note', role: 'alert' }, error);
  const form = h(
    'form',
    {
      className: 'stack',
      'aria-label': 'Connect this browser',
      onSubmit: async (event: Event) => {
        event.preventDefault();
        note.className = 'note';
        note.textContent = 'Connecting…';
        try {
          await onPair(site.value.trim(), name.value.trim(), code.value.trim());
        } catch (e) {
          note.className = 'note error';
          note.textContent = e instanceof Error ? e.message : 'Could not connect.';
        }
      },
    },
    h('h2', {}, 'Connect this browser'),
    h(
      'ol',
      { className: 'steps' },
      h('li', {}, 'Sign in to TalentPath and open your Profile.'),
      h('li', {}, 'Under Connected devices, choose Connect browser extension.'),
      h('li', {}, 'Type the 6-digit code here within 5 minutes.'),
    ),
    h('label', { className: 'field', for: 'site' }, h('span', {}, 'TalentPath address'), site),
    h('label', { className: 'field', for: 'device' }, h('span', {}, 'Name for this browser'), name),
    h('label', { className: 'field', for: 'code' }, h('span', {}, 'Pairing code'), code),
    h('button', { type: 'submit', className: 'btn' }, 'Connect'),
    note,
  );
  return form;
}

export function defaultDeviceName(): string {
  const ua = typeof navigator === 'undefined' ? '' : navigator.userAgent;
  const browser = /Edg\//.test(ua) ? 'Edge' : 'Chrome';
  const os = /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'Mac' : /Linux/.test(ua) ? 'Linux' : 'this computer';
  return `${browser} on ${os}`;
}

export interface Diagnostics {
  lastCheck: string | null;
  lastResult: string;
  /** chrome.notifications.getPermissionLevel(): 'granted' or 'denied'. */
  permission: string;
  quietNow: boolean;
}

/** D-182: one line that says why notifications may not appear. */
export function diagnosticsText(d: Diagnostics, now = new Date()): string {
  const when = d.lastCheck
    ? `${Math.max(0, Math.round((now.getTime() - Date.parse(d.lastCheck)) / 60_000))} min ago`
    : 'not yet';
  return [
    `Last check: ${when}`,
    `result: ${d.lastResult || 'none yet'}`,
    `browser notifications: ${d.permission === 'granted' ? 'allowed' : d.permission === 'denied' ? 'blocked' : 'unknown'}`,
    `quiet hours now: ${d.quietNow ? 'yes' : 'no'}`,
  ].join(' · ');
}

export function renderSettings(
  settings: Settings,
  prefs: Prefs,
  user: { name: string; role_label: string } | null,
  handlers: {
    onSave: (patch: Partial<Prefs>) => Promise<void>;
    onSignOut: () => Promise<void>;
    onTest?: () => Promise<void>;
    onHelp?: () => void;
  },
  diagnostics?: Diagnostics,
): HTMLElement {
  const enabled = h('input', { type: 'checkbox', id: 'quiet-on', checked: prefs.quiet_enabled });
  const start = h('input', { type: 'time', id: 'quiet-start', value: prefs.quiet_start });
  const end = h('input', { type: 'time', id: 'quiet-end', value: prefs.quiet_end });
  const digest = h('input', { type: 'time', id: 'digest-time', value: prefs.digest_time });
  const zones = TIME_ZONES.includes(prefs.time_zone) ? TIME_ZONES : [prefs.time_zone, ...TIME_ZONES];
  const zone = h('select', { id: 'time-zone' }, ...zones.map((z) => h('option', { value: z, selected: z === prefs.time_zone }, z.replace('_', ' '))));
  const types = Object.entries(prefs.type_labels).map(([key, label]) => ({
    key,
    box: h('input', { type: 'checkbox', id: `type-${key}`, checked: prefs.desktop_types[key] !== false }),
    label,
  }));
  const note = h('p', { className: 'note', role: 'status' });
  const testNote = h('p', { className: 'note', role: 'status' });
  const check = h(
    'fieldset',
    {},
    h('legend', {}, 'Check notifications'),
    diagnostics ? h('p', { className: 'muted', id: 'diagnostics' }, diagnosticsText(diagnostics)) : null,
    diagnostics?.permission === 'denied'
      ? h('p', { className: 'note error' }, 'This browser blocks notifications from TalentPath. See the help for how to allow them.')
      : null,
    h(
      'div',
      { className: 'row' },
      handlers.onTest
        ? h(
            'button',
            {
              type: 'button',
              className: 'btn ghost',
              onClick: async () => {
                testNote.className = 'note';
                testNote.textContent = 'Sending...';
                try {
                  await handlers.onTest!();
                  testNote.textContent = 'Sent. It should pop up within a few seconds and is also under the bell.';
                } catch (e) {
                  testNote.className = 'note error';
                  testNote.textContent = e instanceof Error ? e.message : 'Not sent.';
                }
              },
            },
            'Send a test notification',
          )
        : null,
      handlers.onHelp
        ? h('button', { type: 'button', className: 'link', onClick: () => handlers.onHelp!() }, 'Not seeing notifications? Help for Windows')
        : null,
    ),
    testNote,
  );
  let asking = false;
  const signOut = h('button', { type: 'button', className: 'btn danger' }, 'Sign out');
  signOut.addEventListener('click', async () => {
    if (!asking) {
      asking = true;
      signOut.textContent = 'Yes, sign out and disconnect';
      note.textContent = 'This revokes this browser on the server; you can pair it again any time.';
      return;
    }
    await handlers.onSignOut();
  });
  return h(
    'form',
    {
      className: 'stack',
      'aria-label': 'Settings',
      onSubmit: async (event: Event) => {
        event.preventDefault();
        note.className = 'note';
        try {
          await handlers.onSave({
            quiet_enabled: enabled.checked,
            quiet_start: start.value,
            quiet_end: end.value,
            digest_time: digest.value,
            time_zone: zone.value,
            desktop_types: Object.fromEntries(types.map((t) => [t.key, t.box.checked])),
          });
          note.textContent = 'Saved. Your profile uses the same settings.';
        } catch (e) {
          note.className = 'note error';
          note.textContent = e instanceof Error ? e.message : 'Not saved.';
        }
      },
    },
    h('h2', {}, 'Settings'),
    user ? h('p', { className: 'muted' }, `Signed in as ${user.name} (${user.role_label})`) : null,
    h('p', { className: 'muted' }, `TalentPath address: ${new URL(settings.siteUrl).host}. To use another address, sign out and pair again.`),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Quiet hours'),
      h('label', { className: 'check', for: 'quiet-on' }, enabled, h('span', {}, 'Use quiet hours (off unless you switch it on; the badge still updates)')),
      h(
        'div',
        { className: 'row' },
        h('label', { className: 'field', for: 'quiet-start' }, h('span', {}, 'From'), start),
        h('label', { className: 'field', for: 'quiet-end' }, h('span', {}, 'To'), end),
      ),
      h('label', { className: 'field', for: 'digest-time' }, h('span', {}, 'Morning summary at'), digest),
      h('label', { className: 'field', for: 'time-zone' }, h('span', {}, 'Time zone'), zone),
      h('p', { className: 'muted' }, 'Interviews within 24 hours and offer deadlines always pop up.'),
    ),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Desktop notifications'),
      ...types.map((t) => h('label', { className: 'check', for: `type-${t.key}` }, t.box, h('span', {}, t.label))),
    ),
    h('div', { className: 'row' }, h('button', { type: 'submit', className: 'btn' }, 'Save'), signOut),
    note,
    check,
  );
}
