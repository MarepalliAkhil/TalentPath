import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SendAssignmentDialog } from '@/components/pipeline';
import type { StaffApplication } from '@/lib/types';
import { axeViolations, renderWith } from './utils';

/** Send assignment: pick the template in the same window (dropdown), then the window and "Are you sure?". */

const app = {
  id: 'a1',
  blind: true,
  candidate: { code: 'Candidate #6082', full_name: '' },
  job: { id: 'j1', title: 'Thondi' },
} as unknown as StaffApplication;

const template = (id: string, name: string, minutes = 30) => ({
  id,
  slug: id,
  name,
  kind: 'mcq',
  kind_label: 'Multiple choice',
  description: `${name} basics.`,
  instructions: '',
  duration_minutes: minutes,
  question_count: 10,
  total_marks: 20,
  sections: ['A'],
  questions: [],
});

const sent: unknown[] = [];

function mock({ config, canEdit }: { config: ReturnType<typeof template> | null; canEdit: boolean }) {
  sent.length = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input).split('?')[0];
      const json = (body: unknown, status = 200) =>
        new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
      if (url.endsWith('/api/jobs/j1/assignment'))
        return json({
          job: { id: 'j1', title: 'Thondi' },
          config: config && { template: config, duration_minutes: config.duration_minutes, pass_percent: 60, updated_at: '' },
          can_edit: canEdit,
          results: [],
        });
      if (url.endsWith('/api/assignment-templates'))
        return json({ results: [template('t1', 'Java basics'), template('t2', 'SQL test', 45)] });
      if (url.endsWith('/api/applications/a1/assignment/send') && init?.method === 'POST') {
        sent.push(JSON.parse(String(init.body)));
        return json({ status: 'assignment', window_label: '12 Dec, 10:00 to 18:00 IST' }, 201);
      }
      return json({ detail: 'Not found' }, 404);
    }),
  );
}

function open() {
  const onSent = vi.fn();
  renderWith(
    <MemoryRouter>
      <SendAssignmentDialog app={app} onClose={vi.fn()} onSent={onSent} />
    </MemoryRouter>,
  );
  return onSent;
}

afterEach(() => vi.unstubAllGlobals());

describe('Send assignment', () => {
  it('a job without a template: pick one from the dropdown and send, in one go', async () => {
    mock({ config: null, canEdit: true });
    const onSent = open();
    const select = await screen.findByLabelText(/^Assignment template/);
    await waitFor(() => expect(within(select).getByRole('option', { name: /SQL test · 10 questions · 45 min/ })).toBeInTheDocument());
    expect(screen.getByText(/the one you pick becomes the job’s template/)).toBeInTheDocument();
    await userEvent.selectOptions(select, 't2');
    expect(screen.getByRole('link', { name: 'See the questions and pass mark' })).toHaveAttribute('href', '/recruiter/jobs/j1/assignment');
    await userEvent.click(screen.getByRole('button', { name: 'Send assignment' }));
    const sure = screen.getByRole('dialog', { name: 'Send the assignment to Candidate #6082?' });
    expect(sure).toHaveTextContent('Assignment: SQL test (10 questions, 45 minutes)');
    expect(sent).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: 'OK, send it' }));
    await waitFor(() => expect(onSent).toHaveBeenCalledWith('12 Dec, 10:00 to 18:00 IST'));
    expect(sent[0]).toMatchObject({ template_id: 't2', confirm: true });
  });

  it('a job with a template: preselected, and sent without changing it', async () => {
    mock({ config: template('t1', 'Java basics'), canEdit: true });
    open();
    const select = await screen.findByLabelText(/^Assignment template/);
    await waitFor(() => expect(select).toHaveValue('t1'));
    expect(await axeViolations()).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Send assignment' }));
    await userEvent.click(within(screen.getByRole('dialog', { name: /Send the assignment/ })).getByRole('button', { name: 'OK, send it' }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).not.toHaveProperty('template_id');
  });

  it('someone who cannot change the template sees it locked', async () => {
    mock({ config: template('t1', 'Java basics'), canEdit: false });
    open();
    const select = await screen.findByLabelText(/^Assignment template/);
    await waitFor(() => expect(select).toHaveValue('t1'));
    expect(select).toBeDisabled();
    expect(screen.getByText('Set by the job’s recruiter or HR.')).toBeInTheDocument();
  });
});
