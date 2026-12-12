import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { StageActions } from '@/components/pipeline';
import type { StaffApplication } from '@/lib/types';
import { renderWith } from './utils';

/** Demo fast track: move on without the assignment or the interview feedback, after "Are you sure?". */

const appAt = (status: string, actions: { status: string; label: string; via: boolean }[]) =>
  ({
    id: 'a1',
    status,
    blind: false,
    candidate: { code: 'C-1', full_name: 'Akhil' },
    job: { id: 'j1', title: 'Thondi' },
    actions,
  }) as unknown as StaffApplication;

const posts: unknown[] = [];

function mock(fastTrack: boolean) {
  posts.length = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input).split('?')[0];
      const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'content-type': 'application/json' } });
      if (url.endsWith('/api/demo/config')) return json({ demo_mode: true, accounts: [], upload_limit_bytes: null, fast_track: fastTrack });
      if (url.endsWith('/api/applications/a1/status')) {
        posts.push(JSON.parse(String(init?.body)));
        return json({});
      }
      return json({});
    }),
  );
}

function show(app: StaffApplication) {
  const onDone = vi.fn();
  renderWith(
    <MemoryRouter>
      <StageActions app={app} onDone={onDone} />
    </MemoryRouter>,
  );
  return onDone;
}

afterEach(() => vi.unstubAllGlobals());

describe('demo fast track', () => {
  it('Selected, send to HR goes through without feedback, after OK', async () => {
    mock(true);
    const onDone = show(
      appAt('technical', [
        { status: 'selected', label: 'Selected, send to HR', via: false },
        { status: 'rejected', label: 'Reject', via: false },
      ]),
    );
    await waitFor(() => expect(screen.getByRole('button', { name: 'Selected, send to HR' })).toBeInTheDocument());
    // Wait for the demo config so the button knows the fast track is on.
    await new Promise((r) => setTimeout(r, 0));
    await userEvent.click(screen.getByRole('button', { name: 'Selected, send to HR' }));
    const sure = await screen.findByRole('dialog', { name: /Selected, send to HR: are you sure\?/ });
    await waitFor(() => expect(sure).toHaveTextContent('Demo fast track: the technical interview feedback is not needed'));
    expect(posts).toHaveLength(0);
    await userEvent.click(within(sure).getByRole('button', { name: /^OK/ }));
    await waitFor(() => expect(posts[0]).toEqual({ status: 'selected', fast_track: true, confirm: true }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
  });

  it('Shortlisted: Skip to Technical interview (demo) beside Send assignment', async () => {
    mock(true);
    show(appAt('shortlisted', [{ status: 'assignment', label: 'Send assignment', via: true }]));
    const skip = await screen.findByRole('button', { name: 'Skip to Technical interview (demo)' });
    expect(screen.getByRole('button', { name: 'Send assignment' })).toBeInTheDocument();
    await userEvent.click(skip);
    const sure = screen.getByRole('dialog', { name: /Skip to Technical interview \(demo\): are you sure\?/ });
    expect(sure).toHaveTextContent('no assignment is sent');
    await userEvent.click(within(sure).getByRole('button', { name: /^OK/ }));
    await waitFor(() => expect(posts[0]).toEqual({ status: 'technical', fast_track: true, confirm: true }));
  });

  it('with the fast track off: no skip button and a normal move', async () => {
    mock(false);
    show(appAt('shortlisted', [{ status: 'assignment', label: 'Send assignment', via: true }]));
    await screen.findByRole('button', { name: 'Send assignment' });
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole('button', { name: /Skip to Technical/ })).not.toBeInTheDocument();
  });
});
