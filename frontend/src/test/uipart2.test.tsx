import { useState } from 'react';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { FlipBook, type BookPage } from '@/components/FlipBook';
import { FeaturedRole } from '@/components/HomeMotion';
import { CompareSlider } from '@/components/RoleSections';
import type { ShortlistItem } from '@/lib/shortlist';
import type { PublicJob } from '@/lib/types';
import { job, page, publicApi } from './fixtures';
import { axeViolations, fakeUser, mockApi, renderApp, renderWith, setViewport } from './utils';

/** UI Part 2: the shortlist tray, the featured role switcher, the flip-book and the compare slider. */

const realMatchMedia = window.matchMedia;
/** The test browser prefers reduced motion; some checks need the animated version. */
function allowMotion() {
  document.documentElement.classList.remove('still');
  window.matchMedia = ((query: string) => {
    const list = realMatchMedia(query);
    if (/prefers-reduced-motion/.test(query)) return { ...list, matches: false } as MediaQueryList;
    return list;
  }) as typeof window.matchMedia;
}

const jobs: PublicJob[] = ['Backend Engineer', 'Data Analyst', 'Product Designer', 'Sales Associate'].map((title, i) => ({
  ...job,
  slug: `job-${i + 1}`,
  title,
}));

const stats = { open_roles: 4, companies_hiring: 1, new_this_week: 2, median_days_to_hire: 18, hires_counted: 3, departments: [] };

beforeEach(() => {
  setViewport(1280);
  window.localStorage.clear();
});
afterEach(() => {
  window.matchMedia = realMatchMedia;
  window.localStorage.clear();
});

// ---------------------------------------------------------------- shortlist tray
describe('shortlist tray', () => {
  const api = { ...publicApi, '/api/public/jobs': page(jobs.slice(0, 2)), '/api/public/stats': stats };

  it('adds and removes a job, and keeps it in this browser', async () => {
    mockApi(api);
    const first = renderApp('/jobs');
    const add = await screen.findAllByRole('button', { name: 'Add Backend Engineer to your shortlist' });
    await userEvent.click(add[0]);
    const tray = screen.getByRole('button', { name: /^Shortlist/ });
    await waitFor(() => expect(tray).toHaveTextContent('1'));
    expect(JSON.parse(window.localStorage.getItem('tp-shortlist') ?? '[]')).toHaveLength(1);
    expect(screen.getAllByRole('button', { name: 'Remove Backend Engineer from your shortlist' })[0]).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    first.unmount();

    renderApp('/jobs');
    const again = await screen.findByRole('button', { name: /^Shortlist/ });
    await waitFor(() => expect(again).toHaveTextContent('1'));
    await userEvent.click(again);
    const panel = screen.getByRole('region', { name: 'Your shortlist' });
    await userEvent.click(within(panel).getByRole('button', { name: 'Remove Backend Engineer from your shortlist' }));
    await waitFor(() => expect(screen.getByRole('button', { name: /^Shortlist/ })).toHaveTextContent('0'));
    expect(JSON.parse(window.localStorage.getItem('tp-shortlist') ?? '[]')).toHaveLength(0);
    expect(await axeViolations()).toEqual([]);
  });

  it('keeps a separate list for each signed-in person', async () => {
    mockApi({ ...api, '/api/notifications': { ...page([]), unread_count: 0 }, '/api/applications': page([]) });
    renderApp('/jobs', 'candidate');
    await userEvent.click((await screen.findAllByRole('button', { name: 'Add Data Analyst to your shortlist' }))[0]);
    await waitFor(() => expect(window.localStorage.getItem(`tp-shortlist:${fakeUser('candidate').id}`)).toContain('Data Analyst'));
    expect(window.localStorage.getItem('tp-shortlist')).toBeNull();
  });

  it('compares at most three jobs side by side', async () => {
    const items: ShortlistItem[] = jobs.map((j) => ({
      slug: j.slug,
      title: j.title,
      company: 'Lumina Works',
      department: 'Engineering',
      location: 'Hyderabad',
      work_mode_label: 'Hybrid',
      ctc: '₹20–30 LPA',
      skills: ['Python', 'Django'],
    }));
    window.localStorage.setItem('tp-shortlist', JSON.stringify(items));
    mockApi(api);
    renderApp('/jobs');
    await userEvent.click(await screen.findByRole('button', { name: /^Shortlist/ }));
    const panel = screen.getByRole('region', { name: 'Your shortlist' });
    for (const title of ['Backend Engineer', 'Data Analyst', 'Product Designer']) {
      await userEvent.click(within(panel).getByRole('checkbox', { name: `Compare ${title}` }));
    }
    expect(within(panel).getByRole('checkbox', { name: 'Compare Sales Associate' })).toBeDisabled();
    await userEvent.click(within(panel).getByRole('button', { name: 'Compare (3)' }));
    const dialog = await screen.findByRole('dialog', { name: 'Compare jobs' });
    expect(within(dialog).getAllByRole('columnheader')).toHaveLength(3);
    expect(within(dialog).getAllByRole('link', { name: /^Apply with HIRA to/ })).toHaveLength(3);
    expect(within(dialog).getByRole('link', { name: 'Apply to Data Analyst' })).toHaveAttribute('href', '/jobs/job-2/apply');
    expect(await axeViolations()).toEqual([]);
  });
});

// ---------------------------------------------------------------- featured role switcher
function Switcher({ interval }: { interval: number }) {
  const [index, setIndex] = useState(0);
  return (
    <MemoryRouter>
      <FeaturedRole jobs={jobs.slice(0, 3)} index={index} onChange={setIndex} interval={interval} />
    </MemoryRouter>
  );
}
const shown = () => within(screen.getByRole('group', { name: /of 3$/ })).getByRole('link').textContent;

describe('featured role switcher', () => {
  it('advances on its own and stops when paused', async () => {
    allowMotion();
    renderWith(<Switcher interval={400} />);
    expect(shown()).toBe('Backend Engineer');
    await waitFor(() => expect(shown()).toBe('Data Analyst'), { timeout: 3000 });
    await userEvent.click(screen.getByRole('button', { name: 'Pause the featured roles' }));
    // A slide that was already on its way (0.25 s fade) may still land; after that nothing moves.
    await new Promise((r) => setTimeout(r, 500));
    const now = shown();
    await new Promise((r) => setTimeout(r, 1200));
    expect(shown()).toBe(now);
    expect(screen.getByRole('button', { name: 'Play the featured roles' })).toBeInTheDocument();
  });

  it('is moved with the keyboard and announces the new role', async () => {
    renderWith(<Switcher interval={150} />);
    // With "Reduce motion" there is no auto-advance and no pause button.
    expect(screen.queryByRole('button', { name: /featured roles$/ })).not.toBeInTheDocument();
    screen.getByRole('button', { name: 'Next featured role' }).focus();
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(shown()).toBe('Data Analyst'));
    expect(screen.getByRole('group', { name: '2 of 3' }).parentElement).toHaveAttribute('aria-live', 'polite');
    await userEvent.click(screen.getByRole('button', { name: 'Show role 3: Product Designer' }));
    await waitFor(() => expect(shown()).toBe('Product Designer'));
    expect(screen.getByRole('button', { name: 'Show role 3: Product Designer' })).toHaveAttribute('aria-current', 'true');
    expect(await axeViolations()).toEqual([]);
  });
});

// ---------------------------------------------------------------- flip-book
const pages: BookPage[] = ['Register', 'Apply', 'Offer'].map((name, i) => ({
  key: name,
  kicker: `Chapter ${i + 1}`,
  heading: name,
  sections: [{ id: `section-${i}`, title: 'What happens', body: `${name} text.` }],
}));

describe('flip-book', () => {
  it('is a plain paginated reader with "Reduce motion", turned by keys and buttons', async () => {
    const { container } = renderWith(
      <main>
        <FlipBook label="Guide" pages={pages} />
      </main>,
    );
    expect(screen.getByRole('heading', { level: 3, name: 'Register' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { level: 3, name: 'Apply' })).not.toBeInTheDocument();
    // Every page stays in the document, so #anchors on later pages exist.
    expect(container.querySelector('#section-2')).toHaveTextContent('Offer text.');
    const book = screen.getByRole('group', { name: 'Guide' });
    within(book).getByText('Page 1 of 3');
    (book.querySelector('[tabindex="0"]') as HTMLElement).focus();
    await userEvent.keyboard('{ArrowRight}');
    expect(await screen.findByRole('heading', { level: 3, name: 'Apply' })).toBeInTheDocument();
    expect(screen.getByText('Page 2 of 3')).toBeInTheDocument();
    expect(container.querySelector('.book-leaf')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }));
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled();
    await userEvent.click(screen.getByRole('button', { name: 'Register' }));
    expect(screen.getByRole('heading', { level: 3, name: 'Register' })).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it('turns pages with a leaf when motion is allowed, and falls back on very small screens', async () => {
    allowMotion();
    const wide = renderWith(<FlipBook label="Guide" pages={pages} />);
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }));
    expect(wide.container.querySelector('.book-leaf')).not.toBeNull();
    wide.unmount();

    setViewport(320);
    const small = renderWith(<FlipBook label="Guide" pages={pages} />);
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }));
    expect(small.container.querySelector('.book-leaf')).toBeNull();
    expect(screen.getByRole('heading', { level: 3, name: 'Apply' })).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------- compare slider
describe('resume compare slider', () => {
  it('moves with the arrow keys, Home and End', async () => {
    renderWith(
      <main>
        <CompareSlider before={['Responsible for backend things']} after={['Built the payments API used by 3 teams']} />
      </main>,
    );
    const slider = screen.getByRole('slider', { name: 'Before and after: slide to compare' });
    const value = () => (slider as HTMLInputElement).value;
    expect(value()).toBe('50');
    slider.focus();
    await userEvent.keyboard('{ArrowRight}{ArrowRight}');
    expect(value()).toBe('60');
    expect(slider).toHaveAttribute('aria-valuetext', "60% your resume, 40% HIRA's rewrite");
    await userEvent.keyboard('{Home}');
    expect(value()).toBe('0');
    await userEvent.keyboard('{End}');
    expect(value()).toBe('100');
    expect(screen.getByText('Built the payments API used by 3 teams', { selector: '.sr-only li' })).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });
});
