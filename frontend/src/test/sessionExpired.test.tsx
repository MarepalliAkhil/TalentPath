import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '@/App';
import { AuthProvider } from '@/auth/AuthContext';
import { fakeUser } from './utils';

/** A session the server ended (role changed at Complete onboarding): sign the UI out, say why. */

afterEach(() => vi.unstubAllGlobals());

describe('session ended on the server', () => {
  it('goes to sign in with a message instead of failing on every page', async () => {
    const employee = { ...fakeUser('employee'), dashboard: '/employee' };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const path = String(input).split('?')[0];
        const json = (body: unknown, status = 200) =>
          new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
        if (path === '/api/auth/me') return json({ user: employee });
        if (path === '/api/auth/csrf') return json({});
        if (path === '/api/auth/refresh') return json({ detail: 'Token is blacklisted' }, 401);
        return json({ detail: 'Authentication credentials were not provided.' }, 401);
      }),
    );
    document.cookie = 'csrftoken=x';
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/worktime']} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
          <AuthProvider>
            <AppRoutes />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByText(/Your session ended, so please sign in again/, {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText('Authentication credentials were not provided.')).not.toBeInTheDocument());
  });
});
