import { act, fireEvent, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { publicApi, signedInApi } from './fixtures';
import { axeViolations, mockApi, renderApp, setViewport } from './utils';

/** D-171: the phone menu (public and signed-in) and the For recruiters section list. */

function toggle() {
  return screen.getByTestId('menu-toggle');
}

beforeEach(() => setViewport(390));
afterEach(() => {
  document.documentElement.style.overflow = '';
  vi.unstubAllGlobals();
});

describe('phone menu on public pages', () => {
  it('opens a glass panel with every link, moves focus into it and locks the page', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    const button = toggle();
    expect(button).toHaveAccessibleName('Open menu');
    expect(button).toHaveAttribute('aria-expanded', 'false');
    expect(button).not.toHaveAttribute('aria-controls');
    await userEvent.click(button);
    const panel = screen.getByRole('dialog', { name: 'Menu' });
    expect(button).toHaveAccessibleName('Close menu');
    expect(button).toHaveAttribute('aria-expanded', 'true');
    expect(button).toHaveAttribute('aria-controls', panel.id);
    for (const name of ['Jobs', 'For recruiters', 'Sign in', 'Create account']) {
      expect(within(panel).getByRole('link', { name })).toBeInTheDocument();
    }
    expect(within(panel).getByRole('link', { name: 'Jobs' })).toHaveFocus();
    expect(document.documentElement.style.overflow).toBe('hidden');
    expect(await axeViolations()).toEqual([]);
  });

  it('closes on Escape and gives focus back to the toggle', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    await userEvent.click(toggle());
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument();
    expect(toggle()).toHaveFocus();
    expect(document.documentElement.style.overflow).toBe('');
  });

  it('closes on a tap outside and on the X', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    await userEvent.click(toggle());
    fireEvent.mouseDown(document.querySelector('main')!);
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument();
    expect(toggle()).toHaveFocus();
    await userEvent.click(toggle());
    await userEvent.click(toggle()); // the X
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument();
  });

  it('closes when a link is tapped and the page changes', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    await userEvent.click(toggle());
    await userEvent.click(within(screen.getByRole('dialog', { name: 'Menu' })).getByRole('link', { name: 'Jobs' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Open roles' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument();
  });

  it('desktop keeps the inline links and has no toggle', async () => {
    setViewport(1280);
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    // jsdom applies no CSS: the phone toggle is in the markup but hidden from 768 px by md:hidden.
    expect(toggle().parentElement).toHaveClass('md:hidden');
    expect(screen.getByRole('navigation', { name: 'Site' })).toHaveClass('md:flex');
  });
});

describe('phone menu when signed in', () => {
  it('lists the role pages, Profile and Log out', async () => {
    mockApi(signedInApi);
    renderApp('/candidate', 'candidate');
    await screen.findByRole('heading', { level: 1, name: 'My dashboard' });
    await userEvent.click(toggle());
    const panel = screen.getByRole('dialog', { name: 'Main menu' });
    expect(within(panel).getByRole('link', { name: /Browse jobs/ })).toBeInTheDocument();
    expect(within(panel).getByRole('link', { name: /Profile/ })).toBeInTheDocument();
    expect(within(panel).getByRole('button', { name: /Log out/ })).toBeInTheDocument();
    await userEvent.keyboard('{Escape}');
    expect(toggle()).toHaveFocus();
  });
});

describe('For recruiters section list on phones', () => {
  it('opens from the pill, jumps to a section and closes; Escape and focus return', async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    const bar = screen.getByTestId('section-bar');
    expect(within(bar).getByRole('button', { name: 'Previous section' })).toBeDisabled();
    expect(within(bar).getByRole('button', { name: 'Next section' })).toBeEnabled();
    const pill = within(bar).getByTestId('section-toggle');
    expect(pill).toHaveTextContent('1 of 12');
    expect(pill).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(pill);
    const list = within(bar).getByRole('navigation', { name: 'Sections' });
    expect(within(list).getAllByRole('link')).toHaveLength(12);
    expect(pill).toHaveAttribute('aria-expanded', 'true');
    expect(within(list).getAllByRole('link')[0]).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(within(bar).queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();
    expect(pill).toHaveFocus();

    await userEvent.click(pill);
    await userEvent.click(within(bar).getByRole('link', { name: /Architecture/ }));
    expect(within(bar).queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();
    expect(pill).toHaveTextContent('6 of 12');
    expect(scroll).toHaveBeenCalled();
  });

  it('closes on a tap outside', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    await userEvent.click(screen.getByTestId('section-toggle'));
    fireEvent.mouseDown(screen.getByRole('heading', { level: 1 }));
    expect(screen.queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();
  });

  it('only one overlay at a time: the menu closes the section list and the other way round', async () => {
    mockApi({ ...publicApi });
    renderApp('/for-recruiters');
    await userEvent.click(screen.getByTestId('section-toggle'));
    expect(screen.getByRole('navigation', { name: 'Sections' })).toBeInTheDocument();
    await userEvent.click(toggle());
    expect(screen.queryByRole('navigation', { name: 'Sections' })).not.toBeInTheDocument();
    expect(screen.getByRole('dialog', { name: 'Menu' })).toBeInTheDocument();
    await act(async () => {
      fireEvent.click(screen.getByTestId('section-toggle'));
    });
    expect(screen.getByRole('navigation', { name: 'Sections' })).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument();
  });
});
