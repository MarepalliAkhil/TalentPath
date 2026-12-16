/**
 * D-175, D-178: "Save page to TalentPath as a sourcing lead" (recruiters and HR). Only the page
 * address, its title, the person's note and an optional job are sent; nothing on the page itself is
 * read, scraped or stored. A page already saved for the same job is recognised.
 */
import '../popup/popup.css';
import { call } from '../lib/api';
import { getState, saveState } from '../lib/storage';
import { h } from '../popup/dom';

const app = document.getElementById('app')!;

interface Saved {
  duplicate?: boolean;
  detail?: string;
}

async function main() {
  const state = await getState();
  const lead = state.pendingLead;
  if (!state.token || !lead) {
    app.append(h('p', { className: 'note error', role: 'alert' }, 'Nothing to save. Right-click a page and choose Save page to TalentPath.'));
    return;
  }
  const jobs = await call<{ jobs: { id: string; title: string }[] }>('/ext/leads')
    .then((d) => d.jobs)
    .catch(() => []);
  const title = h('input', { type: 'text', id: 'title', value: lead.title, maxlength: 200 });
  const note = h('textarea', { id: 'note', rows: 4, maxlength: 500 });
  const job = h(
    'select',
    { id: 'job' },
    h('option', { value: '' }, 'No job'),
    ...jobs.map((j) => h('option', { value: j.id }, j.title)),
  );
  const status = h('p', { className: 'note', role: 'status' });
  const form = h(
    'form',
    {
      className: 'stack',
      'aria-label': 'Save as a sourcing lead',
      onSubmit: async (event: Event) => {
        event.preventDefault();
        try {
          const saved = await call<Saved>('/ext/leads', {
            method: 'POST',
            body: { url: lead.url, title: title.value, note: note.value, job: job.value || null },
          });
          await saveState({ pendingLead: null });
          status.className = 'note ok';
          status.textContent = saved.duplicate
            ? `${saved.detail ?? 'This page is already saved.'} Nothing new was added.`
            : 'Saved to your sourcing leads. You can close this window.';
          if (!saved.duplicate) setTimeout(() => window.close(), 1500);
        } catch (e) {
          status.className = 'note error';
          status.textContent = e instanceof Error ? e.message : 'Not saved.';
        }
      },
    },
    h('header', { className: 'header' }, h('img', { src: 'logo.png', alt: '', className: 'logo' }), h('h1', {}, 'Save as a sourcing lead')),
    h('p', { className: 'muted' }, 'Only the address, the title, your note and the job are saved. The page itself is not read.'),
    h('p', { className: 'body pre' }, lead.url),
    h('label', { className: 'field', for: 'title' }, h('span', {}, 'Page title'), title),
    h('label', { className: 'field', for: 'job' }, h('span', {}, 'For job (optional)'), job),
    h('label', { className: 'field', for: 'note' }, h('span', {}, 'Note'), note),
    h(
      'div',
      { className: 'row' },
      h('button', { type: 'submit', className: 'btn' }, 'Save lead'),
      h('button', { type: 'button', className: 'btn ghost', onClick: () => window.close() }, 'Cancel'),
    ),
    status,
  );
  app.append(form);
  note.focus();
}

void main();
