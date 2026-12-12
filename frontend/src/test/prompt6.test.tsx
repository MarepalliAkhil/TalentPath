import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { bootData } from '../../build/bootData';
import { Backdrop } from '@/components/Backdrop';
import { HiraAvatar } from '@/components/HiraAvatar';
import { StatTile } from '@/components/ui';
import routes from '@/lib/background-routes.json';
import { backgroundFor, backgroundSources, HIRA_POSES, hiraSources, PORTRAIT_QUERY } from '@/lib/images';
import manifest from '@/generated/images.json';
import { signedInApi } from './fixtures';
import { axeViolations, fakeUser, mockApi, renderApp, setViewport } from './utils';

/* Prompt 6: the glass redesign. Look only: these check the switches, fallbacks and image wiring. */

const PROFILE = {
  id: 'u1',
  email: 'employee@demo.example',
  full_name: 'Divya Pillai',
  role: 'employee',
  role_label: 'Employee',
  dashboard: '/employee',
  is_active: true,
  headline: '',
  location_text: '',
  phone: '',
  address: '',
  linkedin_url: '',
  github_url: '',
  portfolio_url: '',
  skills: [],
  education: [],
  experience: [],
  date_of_birth: '1992-03-09',
  has_photo: false,
  employee: {
    id: 'e1',
    code: 'LW1009',
    designation: 'Engineering Lead',
    department: 'Engineering',
    location: 'Hyderabad',
    joined_on: '2023-01-15',
    manager: { id: 'e0', name: 'Vikram Natarajan' },
    company: { id: 'c1', name: 'Lumina Works Pvt. Ltd.' },
  },
  locked: { email: true, full_name: true, role: true, date_of_birth: true, employee_code: true, joined_on: true },
  notification_prefs: { applications: true, leave: false },
  notification_categories: [
    { key: 'applications', label: 'Applications and stage changes' },
    { key: 'leave', label: 'Leave and attendance' },
  ],
  resume_versions: [],
};

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.className = '';
});

describe('appearance (Prompt 6)', () => {
  it('Profile sets the theme, Reduce transparency and Reduce motion, saved for that person and applied to the page', async () => {
    setViewport(1280);
    mockApi({
      ...signedInApi,
      '/api/profile': PROFILE,
      '/api/career/profile': { has_resume: false, filename: '', updated_at: null, source: 'none', skills: [], experience_years: null },
    });
    renderApp('/profile', 'employee');
    const heading = await screen.findByRole('heading', { name: 'Appearance' });
    const card = heading.closest('section') as HTMLElement;
    expect(within(card).getByRole('radio', { name: 'Same as my device' })).toBeChecked();
    expect(document.documentElement).not.toHaveClass('dark');

    await userEvent.click(within(card).getByRole('radio', { name: 'Dark' }));
    expect(document.documentElement).toHaveClass('dark');
    await userEvent.click(within(card).getByRole('switch', { name: 'Reduce transparency' }));
    expect(document.documentElement).toHaveClass('solid');
    await userEvent.click(within(card).getByRole('switch', { name: 'Reduce motion' }));
    expect(within(card).getByRole('switch', { name: 'Reduce motion' })).toHaveAttribute('aria-checked', 'true');

    const saved = { theme: 'dark', reduceTransparency: true, reduceMotion: true };
    expect(JSON.parse(window.localStorage.getItem(`tp-appearance:${fakeUser('employee').id}`) ?? '{}')).toEqual(saved);
    // The device copy lets the sign-in pages and boot.js use the same choice before anyone signs in.
    expect(JSON.parse(window.localStorage.getItem('tp-appearance') ?? '{}')).toEqual(saved);
    expect(await axeViolations()).toEqual([]);
  });

  it('the sidebar collapses to icons, keeps every link named and remembers the choice', async () => {
    setViewport(1280);
    mockApi({ ...signedInApi });
    renderApp('/employee', 'employee');
    const toggle = await screen.findByRole('button', { name: 'Collapse menu' });
    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-pressed', 'true');
    expect(window.localStorage.getItem('tp-sidebar-collapsed')).toBe('1');
    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(within(nav).getByRole('link', { name: 'Dashboard' })).toBeInTheDocument();
  });
});

describe('backgrounds (Prompt 6)', () => {
  it('each page group has its photo', () => {
    expect(backgroundFor('/')).toBe('bg-home');
    expect(backgroundFor('/jobs')).toBe('bg-home');
    expect(backgroundFor('/jobs/react-dev/apply')).toBe('bg-home');
    for (const path of ['/login', '/register', '/forgot-password', '/reset-password']) expect(backgroundFor(path)).toBe('bg-auth');
    expect(backgroundFor('/for-recruiters')).toBe('bg-recruiters');
    for (const path of ['/candidate/onboarding', '/welcome', '/onboarding', '/onboarding/42'])
      expect(backgroundFor(path)).toBe('bg-onboarding');
    for (const path of ['/candidate', '/recruiter', '/payroll', '/admin/staff']) expect(backgroundFor(path)).toBe('bg-dashboard');
  });

  it('uses sized copies, the portrait photo on phones, and never upscales', () => {
    const { container } = render(<Backdrop name="bg-auth" />);
    const source = container.querySelector('source');
    expect(source).toHaveAttribute('media', PORTRAIT_QUERY);
    expect(source?.getAttribute('srcset')).toMatch(/bg-auth-mobile-\d+\.webp \d+w/);
    const img = screen.getByTestId('backdrop-bg-auth');
    expect(img.getAttribute('srcset')).toMatch(/bg-auth-640\.webp 640w/);
    expect(img).toHaveAttribute('alt', '');
    const entry = (manifest as { backgrounds: Record<string, { width: number; variants: { w: number }[] }> }).backgrounds['bg-auth'];
    for (const v of entry.variants) expect(v.w).toBeLessThanOrEqual(entry.width);
  });

  it('a missing photo leaves the gradient, never a broken image', () => {
    const { container } = render(<Backdrop name="bg-home" />);
    fireEvent.error(screen.getByTestId('backdrop-bg-home'));
    expect(screen.queryByTestId('backdrop-bg-home')).not.toBeInTheDocument();
    expect(container.querySelector('.backdrop')).toBeInTheDocument();
  });

  it('boot.js preloads the same file the page shows, before the app starts', () => {
    // Vitest runs from frontend/.
    const code = readFileSync(resolve(process.cwd(), 'public/boot.js'), 'utf8');
    window.history.pushState({}, '', '/login');
    const data = document.createElement('script');
    data.id = 'tp-boot';
    data.type = 'application/json';
    data.textContent = JSON.stringify(bootData(routes, manifest));
    document.head.appendChild(data);
    window.localStorage.setItem('tp-appearance', JSON.stringify({ theme: 'dark', reduceTransparency: false, reduceMotion: false }));
    new Function(code)();
    const link = document.head.querySelector('link[rel="preload"]');
    const shown = backgroundSources('bg-auth').wide;
    expect(link).toHaveAttribute('href', shown.src);
    expect(link).toHaveAttribute('imagesrcset', shown.srcSet ?? '');
    expect(document.documentElement).toHaveClass('dark');
    link?.remove();
    data.remove();
    window.history.pushState({}, '', '/');
  });
});

describe('HIRA poses (Prompt 6)', () => {
  it('every pose has sized copies, and HIRA uses them at the size shown', () => {
    for (const pose of HIRA_POSES) expect(hiraSources(pose)[0].srcSet, pose).toMatch(new RegExp(`hira-${pose}-64\\.webp 64w`));
    render(<HiraAvatar pose="report" size={72} />);
    const img = screen.getByTestId('hira-image');
    expect(img).toHaveAttribute('sizes', '72px');
    expect(img.getAttribute('srcset')).toMatch(/hira-report-256\.webp 256w/);
    expect(img).toHaveAttribute('aria-hidden', 'true');
  });
});

describe('motion (Prompt 6)', () => {
  it('with reduced motion a KPI shows its final number at once', () => {
    render(<StatTile label="Open jobs" value={42} />);
    expect(screen.getByText('42')).toBeInTheDocument();
  });
});
