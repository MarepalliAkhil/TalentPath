import { act, screen, waitFor, within } from '@testing-library/react';
import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import userEvent from '@testing-library/user-event';
import { Suspense } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StoryFilm } from '@/components/StoryFilm';
import { brand } from '@/lib/brand';
import { SCENES } from '@/lib/story';
import { TOURS, TOUR_START_EVENT, VISITOR_TOUR, VISITOR_TOUR_EVENT } from '@/lib/tours';
import { publicApi, signedInApi } from './fixtures';
import { axeViolations, mockApi, renderApp, renderWith, setViewport } from './utils';

/** UI Part 3: the story film and its controls, the For recruiters page and the tour's last steps. */

const realMatchMedia = window.matchMedia;
/** The test browser prefers reduced motion; the inline autoplay needs the animated version. */
function allowMotion() {
  document.documentElement.classList.remove('still');
  window.matchMedia = ((query: string) => {
    const list = realMatchMedia(query);
    if (/prefers-reduced-motion/.test(query)) return { ...list, matches: false } as MediaQueryList;
    return list;
  }) as typeof window.matchMedia;
}

/** A controllable IntersectionObserver: `show(id or element, visible)` fires the callback. */
function fakeObserver() {
  const observers: { cb: IntersectionObserverCallback; els: Element[] }[] = [];
  class FakeIO {
    constructor(cb: IntersectionObserverCallback) {
      observers.push({ cb, els: [] });
      this.index = observers.length - 1;
    }
    index: number;
    observe(el: Element) {
      observers[this.index].els.push(el);
    }
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  }
  vi.stubGlobal('IntersectionObserver', FakeIO);
  return (match: (el: Element) => boolean, visible: boolean) => {
    for (const o of observers) {
      const els = o.els.filter(match);
      if (!els.length) continue;
      act(() =>
        o.cb(
          els.map(
            (target) =>
              ({
                target,
                isIntersecting: visible,
                intersectionRatio: visible ? 1 : 0,
                boundingClientRect: { top: 0 } as DOMRect,
              }) as IntersectionObserverEntry,
          ),
          {} as IntersectionObserver,
        ),
      );
    }
  };
}

/**
 * Puts the window at a scroll position where section `id` sits just under the sticky bars and
 * fires a scroll event, as a reader scrolling there would (D-172: the scroll-spy reads real
 * positions). Earlier sections are above the reading line, later ones below the fold.
 */
function scrollToSection(id: string) {
  const order = Array.from(document.querySelectorAll('section[id]')).map((el) => el.id);
  const at = order.indexOf(id);
  expect(at).toBeGreaterThan(0);
  Object.defineProperty(window, 'scrollY', { configurable: true, value: 1200 + at * 600 });
  order.forEach((sid, i) => {
    const el = document.getElementById(sid)!;
    const top = i < at ? -400 - (at - i) * 600 : i === at ? 40 : 900 + (i - at) * 600;
    el.getBoundingClientRect = () => ({ top, bottom: top + 560, left: 0, right: 800, width: 800, height: 560, x: 0, y: top }) as DOMRect;
  });
  act(() => {
    window.dispatchEvent(new Event('scroll'));
  });
}

const STORY = `The ${brand.name} story`;

beforeEach(() => setViewport(1280));
afterEach(() => {
  window.matchMedia = realMatchMedia;
  vi.unstubAllGlobals();
  Object.defineProperty(window, 'scrollY', { configurable: true, value: 0 });
});

// ---------------------------------------------------------------- the film
describe('story film', () => {
  it('opens full screen from the home hero, steps with the controls and the keyboard, and closes with Escape', async () => {
    mockApi({ ...publicApi });
    renderApp('/');
    const open = await screen.findByRole('button', { name: /Watch the story \(60 s\)/ });
    await userEvent.click(open);
    const dialog = await screen.findByRole('dialog', { name: STORY });
    expect(await within(dialog).findByRole('region', { name: /8 scenes, 60 seconds/ })).toBeInTheDocument();
    const steps = within(dialog).getByRole('list', { name: 'Story steps' });
    const current = () => within(steps).getByRole('button', { current: 'step' });
    expect(current()).toHaveTextContent(SCENES[0].step);
    // Reduced motion (the test browser): a slideshow that waits for the person.
    expect(within(dialog).getByRole('button', { name: 'Play' })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Next scene' }));
    expect(current()).toHaveTextContent(SCENES[1].step);
    await userEvent.click(within(steps).getByRole('button', { name: `Go to step 5: ${SCENES[4].step}` }));
    expect(current()).toHaveTextContent(SCENES[4].step);
    await userEvent.keyboard('{ArrowRight}');
    expect(current()).toHaveTextContent(SCENES[5].step);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Previous scene' }));
    expect(current()).toHaveTextContent(SCENES[4].step);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Play' }));
    expect(within(dialog).getByRole('button', { name: 'Pause' })).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Pause' }));
    await userEvent.click(within(dialog).getByRole('button', { name: /Replay/ }));
    expect(current()).toHaveTextContent(SCENES[0].step);
    expect(await axeViolations()).toEqual([]);
    await userEvent.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog', { name: STORY })).not.toBeInTheDocument());
    expect(document.activeElement).toBe(open); // focus returns to the button that opened it
  });

  it('plays the scenes on its own and Skip closes it', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      allowMotion();
      const onClose = vi.fn();
      renderWith(<StoryFilm mode="modal" onClose={onClose} />);
      expect(screen.getByRole('button', { name: 'Pause' })).toBeInTheDocument(); // starts playing
      await act(async () => {
        await vi.advanceTimersByTimeAsync(7600);
      });
      expect(screen.getByRole('button', { current: 'step' })).toHaveTextContent(SCENES[1].step);
      await userEvent.click(screen.getByRole('button', { name: 'Skip the story' }));
      expect(onClose).toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it('inline: plays only while on screen and the tab is visible, and stays paused once paused', async () => {
    allowMotion();
    const show = fakeObserver();
    renderWith(
      <Suspense>
        <StoryFilm mode="inline" />
      </Suspense>,
    );
    const film = screen.getByRole('region', { name: /story/ });
    const isFrame = (el: Element) => film.contains(el);
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument(); // not visible yet
    show(isFrame, true);
    expect(await screen.findByRole('button', { name: 'Pause' })).toBeInTheDocument();
    show(isFrame, false);
    expect(await screen.findByRole('button', { name: 'Play' })).toBeInTheDocument();
    show(isFrame, true);
    await screen.findByRole('button', { name: 'Pause' });
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    expect(await screen.findByRole('button', { name: 'Play' })).toBeInTheDocument();
    Object.defineProperty(document, 'hidden', { configurable: true, value: false });
    act(() => document.dispatchEvent(new Event('visibilitychange')));
    await userEvent.click(await screen.findByRole('button', { name: 'Pause' }));
    show(isFrame, false);
    show(isFrame, true);
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument(); // a person's pause wins
  });

  it('shows the gradient when a picture is missing, and never autoplays with reduced motion', async () => {
    const show = fakeObserver();
    renderWith(<StoryFilm mode="inline" />);
    const scene = screen.getByTestId(`story-scene-${SCENES[0].id}`);
    const img = scene.querySelector('img');
    expect(img).not.toBeNull();
    act(() => {
      img!.dispatchEvent(new Event('error'));
    });
    await waitFor(() => expect(scene.querySelector(`img[src*="${SCENES[0].image}"]`)).toBeNull());
    expect(scene).toHaveTextContent(SCENES[0].card.title); // the scene still shows, over its gradient
    show((el) => scene.closest('[role="region"]')!.contains(el), true);
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument();
    expect(screen.getByText(/Reduced motion: a slideshow/)).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------- For recruiters
describe('For recruiters page', () => {
  it('highlights the section in view in the menu and the phone bar, and moves with the bar', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    const menu = screen.getByRole('navigation', { name: 'On this page' });
    expect(within(menu).getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'location');
    scrollToSection('security');
    await waitFor(() =>
      expect(within(menu).getByRole('link', { name: 'Security and privacy' })).toHaveAttribute('aria-current', 'location'),
    );
    const bar = screen.getByTestId('section-bar');
    expect(bar).toHaveTextContent('8 of 12');
    await userEvent.click(within(bar).getByRole('button', { name: 'Next section' }));
    expect(bar).toHaveTextContent('9 of 12');
    expect(within(menu).getByRole('link', { name: 'Honest limits' })).toHaveAttribute('aria-current', 'location');
    expect(window.location.hash).toBe('#limits'); // replaceState keeps the address in step
  });

  it('opens at section 1 without a hash and at the named section with one (D-172)', async () => {
    mockApi({ ...publicApi });
    const first = renderApp('/for-recruiters');
    expect(screen.getByTestId('section-bar')).toHaveTextContent('1 of 12');
    first.unmount();
    renderApp('/for-recruiters#security');
    expect(screen.getByTestId('section-bar')).toHaveTextContent('8 of 12');
  });

  it('names no real company anywhere, including the story and the tours', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    await screen.findAllByRole('heading', { level: 2 });
    const story = SCENES.map((s) => `${s.caption} ${s.card.title} ${s.card.detail ?? ''}`).join(' ');
    const tours = [...Object.values(TOURS).flat(), ...VISITOR_TOUR].map((t) => `${t.title} ${t.text}`).join(' ');
    const text = `${document.body.textContent} ${document.head.innerHTML} ${document.title} ${story} ${tours}`;
    for (const name of ['Phenom', 'TurboHire', 'Darwinbox', 'Keka', 'Workday', 'Naukri', 'Greenhouse', 'Zenoti']) {
      expect(text).not.toContain(name);
    }
  });
});

// ---------------------------------------------------------------- tours
describe('tour endings', () => {
  it('the role tour ends at For recruiters with Open it now and Finish tour', async () => {
    mockApi({
      ...signedInApi,
      '/api/auth/csrf': {},
      '/api/tour': { role: 'admin', status: 'completed', step: 0, offer: false },
    });
    renderApp('/admin', 'admin');
    await screen.findByRole('heading', { level: 1 });
    act(() => window.dispatchEvent(new Event(TOUR_START_EVENT)));
    const steps = TOURS.admin;
    for (let i = 0; i < steps.length - 1; i += 1) {
      const card = await screen.findByRole('dialog', { name: steps[i].title });
      await userEvent.click(within(card).getByRole('button', { name: 'Next' }));
    }
    const last = await screen.findByRole('dialog', { name: 'For recruiters' });
    expect(within(last).getByRole('button', { name: 'Finish tour' })).toBeInTheDocument();
    await userEvent.click(within(last).getByRole('button', { name: 'Open it now' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'For recruiters' })).toBeInTheDocument();
  });

  it('the visitor tour ends with For recruiters, then Watch the story opens the film', async () => {
    mockApi({ ...publicApi });
    renderApp('/');
    await screen.findByRole('heading', { level: 1 });
    await userEvent.click(screen.getByRole('button', { name: /Take a quick tour/ }));
    for (let i = 0; i < VISITOR_TOUR.length - 1; i += 1) {
      const card = await screen.findByRole('dialog', { name: VISITOR_TOUR[i].title });
      if (VISITOR_TOUR[i].title === 'For recruiters') expect(within(card).getByRole('button', { name: 'Open it now' })).toBeInTheDocument();
      await userEvent.click(within(card).getByRole('button', { name: 'Next' }));
    }
    const last = await screen.findByRole('dialog', { name: 'Watch the story' });
    expect(within(last).getByRole('button', { name: 'Finish tour' })).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
    await userEvent.click(within(last).getByRole('button', { name: 'Watch the story' }));
    expect(await screen.findByRole('dialog', { name: STORY })).toBeInTheDocument();
    expect(VISITOR_TOUR_EVENT).toBe('tp-visitor-tour:start');
  });
});

// ---------------------------------------------------------------- complete scenes and the navbar strip
describe('story scenes are complete pictures', () => {
  it('has eight scenes whose files exist and whose card and crop are configured', () => {
    expect(SCENES).toHaveLength(8);
    for (const scene of SCENES) {
      expect(existsSync(resolve(__dirname, `../../public/story/${scene.image}.webp`)), scene.image).toBe(true);
      expect(scene.image).toMatch(/^scene-\d-/);
      expect(scene.alt.length).toBeGreaterThan(20);
      for (const spot of [scene.cardAt.desktop, scene.cardAt.mobile]) {
        expect(['left', 'right']).toContain(spot.side);
        expect(spot.top === undefined).not.toBe(spot.bottom === undefined); // exactly one of the two
      }
      for (const [x, y] of [scene.focus.desktop, scene.focus.mobile]) {
        expect(x).toBeGreaterThanOrEqual(0);
        expect(x).toBeLessThanOrEqual(100);
        expect(y).toBeGreaterThanOrEqual(0);
        expect(y).toBeLessThanOrEqual(100);
      }
      expect(Math.min(scene.pan.from[0], scene.pan.to[0])).toBeGreaterThanOrEqual(1.04); // no edge ever shows
    }
    // The upper right is empty in most scenes and the upper left in scene 8.
    expect(SCENES[7].cardAt.desktop.side).toBe('left');
    expect(SCENES.filter((s) => s.cardAt.desktop.side === 'right').length).toBeGreaterThanOrEqual(5);
  });

  it('stacks nothing on the picture: one image per scene, no person or HIRA layer', () => {
    renderWith(<StoryFilm mode="inline" />);
    for (const scene of SCENES.slice(0, 1)) {
      const frame = screen.getByTestId(`story-scene-${scene.id}`);
      const images = frame.querySelectorAll('img');
      expect(images).toHaveLength(1);
      expect(images[0]).toHaveAttribute('alt', scene.alt);
      expect(images[0].getAttribute('src')).toContain(scene.image);
      expect(frame.querySelector('[data-testid="hira-image"], .story-person')).toBeNull();
      expect(frame).toHaveTextContent(scene.card.title);
    }
  });

  it('gives each scene its own card spot and phone crop as CSS variables', () => {
    renderWith(<StoryFilm mode="inline" />);
    const frame = screen.getByTestId(`story-scene-${SCENES[0].id}`);
    expect(frame.style.getPropertyValue('--focus-m')).toBe(`${SCENES[0].focus.mobile[0]}% ${SCENES[0].focus.mobile[1]}%`);
    expect(frame.style.getPropertyValue('--m-bottom')).toBe(`${SCENES[0].cardAt.mobile.bottom}%`);
    expect(frame.style.getPropertyValue('--d-top')).toBe(`${SCENES[0].cardAt.desktop.top}%`);
  });
});

describe('floating navbar strip', () => {
  it('draws a decorative glass strip behind the public navbar', async () => {
    mockApi({ ...publicApi });
    renderApp('/jobs');
    const veil = await screen.findByTestId('nav-veil');
    expect(veil).toHaveAttribute('aria-hidden', 'true');
    expect(veil).toHaveClass('nav-veil');
    expect(veil.textContent).toBe('');
  });

  it('and behind the app shell bar of a signed-in page', async () => {
    mockApi(signedInApi);
    renderApp('/employee', 'employee');
    const veil = await screen.findByTestId('nav-veil');
    expect(veil).toHaveAttribute('aria-hidden', 'true');
  });
});
