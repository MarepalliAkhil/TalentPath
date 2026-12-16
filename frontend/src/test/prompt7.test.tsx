import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { page, signedInApi } from './fixtures';
import { axeViolations, mockApi, renderApp, setViewport } from './utils';

/** Prompt 7: white frosted glass layout, empty versus failed data, the email setup summary. */

describe('glass layout', () => {
  beforeEach(() => setViewport(1280));

  it('floats the sidebar and the top bar as glass panels and marks the current page', async () => {
    mockApi(signedInApi);
    const { container } = renderApp('/recruiter', 'recruiter');
    const nav = await screen.findByRole('navigation', { name: 'Main' });
    expect(nav.closest('aside')).toHaveClass('sidebar');
    expect(container.querySelector('header')).toHaveClass('glass-panel');
    const current = within(nav).getByRole('link', { name: 'Dashboard' });
    expect(current).toHaveAttribute('aria-current', 'page');
    expect(current).toHaveClass('nav-item');
    expect(await axeViolations(container)).toEqual([]);
  });
});

describe('overview counts', () => {
  beforeEach(() => setViewport(1280));

  it('shows the HR dashboard numbers with the change versus last week (D-164)', async () => {
    mockApi({
      ...signedInApi,
      '/api/dashboard/home': {
        role: 'hr',
        today: '2026-12-11',
        kpis: [
          { key: 'hr_round', label: 'In HR round', value: 7, previous: null, link: '/hr/pipeline' },
          { key: 'offers_pending', label: 'Offers pending approval', value: 3, previous: 1, link: '/offers' },
        ],
        needs: [],
        charts: [],
        recent: [],
        extra: {},
      },
    });
    renderApp('/hr', 'hr');
    const tile = (await screen.findByText('In HR round')).parentElement as HTMLElement;
    await waitFor(() => expect(tile).toHaveTextContent('7'));
    expect((screen.getByText('Offers pending approval').parentElement as HTMLElement).textContent).toContain('Up 2 on last week');
  });
});

describe('empty is not an error', () => {
  beforeEach(() => setViewport(390));

  it('a candidate with no applications sees the next step', async () => {
    mockApi(signedInApi);
    renderApp('/candidate', 'candidate');
    const empty = (await screen.findByText("You haven't applied yet")).parentElement as HTMLElement;
    expect(within(empty).getByRole('link', { name: 'Browse jobs' })).toHaveAttribute('href', '/jobs');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('a failed load says so and Try again loads it again', async () => {
    let fail = true;
    const routes: Record<string, unknown> = { ...signedInApi };
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.pathname + input.search : input.url;
      const path = url.split('?')[0];
      if (path === '/api/applications' && fail)
        return new Response(JSON.stringify({ detail: 'Server error' }), { status: 500, headers: { 'content-type': 'application/json' } });
      if (!(path in routes)) return new Response('{}', { status: 404, headers: { 'content-type': 'application/json' } });
      return new Response(JSON.stringify(routes[path]), { status: 200, headers: { 'content-type': 'application/json' } });
    });
    vi.stubGlobal('fetch', fetchMock);
    renderApp('/candidate', 'candidate');
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('We could not load your applications.');
    expect(screen.queryByText("You haven't applied yet")).not.toBeInTheDocument();
    fail = false;
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText("You haven't applied yet")).toBeInTheDocument();
  });
});

describe('admin email log', () => {
  beforeEach(() => setViewport(1280));

  it('shows the delivery setup as set or missing, and the warnings', async () => {
    mockApi({
      ...signedInApi,
      '/api/outbox': {
        ...page([]),
        provider: 'smtp',
        counts: { sent: 0 },
        config: {
          env_file_loaded: true,
          provider: 'smtp',
          allowlist_count: 1,
          dev_worker: true,
          host_user: 'set',
          host_password: 'set',
          from_matches_account: true,
          warnings: ['EMAIL_ALLOWLIST is set: only 1 address(es) or domain(s) receive real email.'],
        },
      },
    });
    renderApp('/admin/outbox', 'admin');
    const setup = await screen.findByRole('region', { name: 'Delivery setup' });
    expect(setup).toHaveTextContent('app password set');
    expect(setup).toHaveTextContent('allowlist: 1');
    expect(setup).toHaveTextContent('EMAIL_ALLOWLIST is set');
    expect(screen.getByText('No emails yet')).toBeInTheDocument();
  });
});

describe('candidate email template previews (D-172)', () => {
  beforeEach(() => setViewport(1280));

  it('shows each template in a sandboxed frame with its subject, plain text and .ics attachment', async () => {
    const results = [
      {
        template: 'application_received',
        label: 'Application received',
        subject: 'Application received: Backend Engineer (Ref APP-2026-48213)',
        text: 'Dear Priya,\n\nThank you for applying.',
        html: '<!DOCTYPE html><p>Dear Priya</p>',
        attachment: null,
      },
      {
        template: 'interview',
        label: 'Interview invitation (with .ics)',
        subject: 'Interview invitation: Backend Engineer, Sat 19 Dec 2026, 10:30 (Ref APP-2026-48213)',
        text: 'Dear Priya,',
        html: '<!DOCTYPE html><p>Interview</p>',
        attachment: { name: 'interview.ics', content: 'BEGIN:VCALENDAR' },
      },
    ];
    mockApi({
      ...signedInApi,
      '/api/outbox': { ...page([]), provider: 'console', counts: {} },
      '/api/outbox/previews': { results },
    });
    renderApp('/admin/outbox', 'admin');
    const box = await screen.findByRole('region', { name: 'Candidate email templates' });
    expect(await within(box).findByTestId('preview-subject')).toHaveTextContent(results[0].subject);
    expect(within(box).queryByTitle('Preview: Application received')).not.toBeInTheDocument(); // drawn on request
    expect(await axeViolations()).toEqual([]); // the page with the frame closed, fully scanned
    await userEvent.click(within(box).getByRole('button', { name: 'Show preview' }));
    const frame = within(box).getByTitle('Preview: Application received');
    expect(frame).toHaveAttribute('sandbox', ''); // no scripts, no access to the admin page
    expect(frame).toHaveAttribute('srcdoc', results[0].html);
    await userEvent.selectOptions(within(box).getByLabelText('Template'), 'interview');
    expect(within(box).getByTestId('preview-subject')).toHaveTextContent(results[1].subject);
    expect(within(box).getByText('Attachment: interview.ics')).toBeInTheDocument();
    await userEvent.click(within(box).getByRole('button', { name: 'Phone width' }));
    expect(within(box).getByTitle('Preview: Interview invitation (with .ics)')).toHaveStyle({ width: '390px' });
    expect(await axeViolations(document.body, { iframes: false })).toEqual([]); // the frame itself: Playwright
  });
});
