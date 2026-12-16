import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useNavigate } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useRouteScroll } from '@/lib/routeScroll';

/** D-172: a new page opens at the top (or its #hash), Back returns to where the page was left. */
function Shell() {
  useRouteScroll();
  const navigate = useNavigate();
  return (
    <>
      <button type="button" onClick={() => navigate('/next')}>
        Go next
      </button>
      <button type="button" onClick={() => navigate('/next#target')}>
        Go to target
      </button>
      <button type="button" onClick={() => navigate('/home#later')}>
        Same page hash
      </button>
      <button type="button" onClick={() => navigate(-1)}>
        Back
      </button>
      <Routes>
        <Route path="/home" element={<p>Home</p>} />
        <Route path="/next" element={<p id="target">Next</p>} />
      </Routes>
    </>
  );
}

function setScroll(y: number) {
  Object.defineProperty(window, 'scrollY', { configurable: true, value: y });
}

// jsdom has no history.scrollRestoration; browsers do.
Object.defineProperty(window.history, 'scrollRestoration', { configurable: true, writable: true, value: 'auto' });

afterEach(() => {
  setScroll(0);
  vi.restoreAllMocks();
});

describe('page changes and the scroll position', () => {
  it('opens a new page at the top even when the link was far down the last page', async () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    render(
      <MemoryRouter initialEntries={['/home']}>
        <Shell />
      </MemoryRouter>,
    );
    expect(window.history.scrollRestoration).toBe('manual'); // no jump from the browser on first load
    setScroll(6800);
    scrollTo.mockClear();
    await userEvent.click(screen.getByRole('button', { name: 'Go next' }));
    expect(screen.getByText('Next')).toBeInTheDocument();
    expect(scrollTo).toHaveBeenCalledWith(0, 0);
  });

  it('lands on the #hash target of the new page', async () => {
    vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    const into = vi.fn();
    Element.prototype.scrollIntoView = into;
    render(
      <MemoryRouter initialEntries={['/home']}>
        <Shell />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole('button', { name: 'Go to target' }));
    expect(into).toHaveBeenCalledWith({ block: 'start' });
  });

  it('Back returns to where the previous page was left; a hash change on the same page does not move it', async () => {
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined);
    vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
      cb(0);
      return 1;
    });
    render(
      <MemoryRouter initialEntries={['/home']}>
        <Shell />
      </MemoryRouter>,
    );
    scrollTo.mockClear();
    await userEvent.click(screen.getByRole('button', { name: 'Same page hash' }));
    expect(scrollTo).not.toHaveBeenCalled();
    setScroll(2400);
    await userEvent.click(screen.getByRole('button', { name: 'Go next' }));
    setScroll(0);
    scrollTo.mockClear();
    await act(async () => {
      await userEvent.click(screen.getByRole('button', { name: 'Back' }));
    });
    expect(screen.getByText('Home')).toBeInTheDocument();
    expect(scrollTo).toHaveBeenCalledWith(0, 2400);
  });
});
