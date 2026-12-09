import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { DemoDataBox, type DemoDataStatus } from '@/components/DemoDataBox';
import { axeViolations, mockApi, renderWith } from './utils';

/** Demo data prompt: the admin dashboard's Demo data box and its guarded reset. */

function status(overrides: Partial<DemoDataStatus> = {}): DemoDataStatus {
  return {
    rows: [
      { key: 'companies', label: 'Companies', count: 5, minimum: 5, ok: true },
      { key: 'payroll_flags', label: 'Payroll flags', count: 0, minimum: 1, ok: false },
    ],
    complete: false,
    missing_stages: [],
    applications: 250,
    demo_mode: true,
    can_reset: true,
    blocked_reason: '',
    reset: { state: 'idle', started_at: null, finished_at: null, message: '' },
    ...overrides,
  };
}

describe('Demo data box', () => {
  it('lists each area and says what is missing', async () => {
    mockApi({ '/api/admin/demo-data': status() });
    renderWith(<DemoDataBox />);
    expect(await screen.findByText(/1 area needs demo data/)).toBeInTheDocument();
    expect(screen.getByText(/needs at least 1/)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('cannot reset when the server says so, and shows why', async () => {
    mockApi({
      '/api/admin/demo-data': status({ can_reset: false, blocked_reason: 'The shared demo admin cannot reset the demo data.' }),
    });
    renderWith(<DemoDataBox />);
    expect(await screen.findByText('The shared demo admin cannot reset the demo data.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reset demo data' })).toBeDisabled();
  });

  it('asks for RESET before it starts a reset', async () => {
    const fetchMock = mockApi({ '/api/admin/demo-data': status() });
    renderWith(<DemoDataBox />);
    await userEvent.click(await screen.findByRole('button', { name: 'Reset demo data' }));
    await screen.findByRole('dialog', { name: 'Reset the demo data?' });
    const calls = () => fetchMock.mock.calls as unknown as [unknown, RequestInit | undefined][];
    const posts = () => calls().filter(([, init]) => init?.method === 'POST');
    await userEvent.click(screen.getAllByRole('button', { name: 'Reset demo data' }).at(-1)!);
    expect(await screen.findByText('Type RESET in capital letters to confirm.')).toBeInTheDocument();
    expect(posts()).toHaveLength(0);
    await userEvent.type(screen.getByLabelText('Type RESET to confirm'), 'RESET');
    await userEvent.click(screen.getAllByRole('button', { name: 'Reset demo data' }).at(-1)!);
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(JSON.parse(String(posts()[0][1]?.body))).toEqual({ confirm: 'RESET' });
  });
});
