import { render } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useOffscreenMotionPause } from '@/lib/offscreenMotion';

/** Looping animations pause off-screen and resume on screen; nothing else is touched. */

class FakeCSSAnimation {
  constructor(public effect: { target: Element; getTiming: () => { iterations: number } }) {}
}

afterEach(() => {
  vi.unstubAllGlobals();
  delete (document as { getAnimations?: unknown }).getAnimations;
});

function Demo() {
  useOffscreenMotionPause('/');
  return (
    <div>
      <span data-testid="loop" />
      <span data-testid="once" />
    </div>
  );
}

describe('useOffscreenMotionPause', () => {
  it('pauses an infinite animation when it leaves the screen and resumes it when it returns', () => {
    let callback: (entries: { target: Element; isIntersecting: boolean }[]) => void = () => undefined;
    const observed: Element[] = [];
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        constructor(cb: typeof callback) {
          callback = cb;
        }
        observe(el: Element) {
          observed.push(el);
        }
        disconnect() {}
      },
    );
    vi.stubGlobal('CSSAnimation', FakeCSSAnimation);
    const holder: { loop?: Element; once?: Element } = {};
    (document as { getAnimations?: () => unknown[] }).getAnimations = () => [
      new FakeCSSAnimation({ target: holder.loop!, getTiming: () => ({ iterations: Infinity }) }),
      new FakeCSSAnimation({ target: holder.once!, getTiming: () => ({ iterations: 1 }) }),
    ];
    const { getByTestId, rerender } = render(<div />);
    holder.loop = getByTestId === undefined ? undefined : document.createElement('span');
    holder.once = document.createElement('span');
    document.body.append(holder.loop!, holder.once);
    rerender(<Demo />);
    expect(observed).toEqual([holder.loop]);
    callback([{ target: holder.loop!, isIntersecting: false }]);
    expect((holder.loop as HTMLElement).style.animationPlayState).toBe('paused');
    callback([{ target: holder.loop!, isIntersecting: true }]);
    expect((holder.loop as HTMLElement).style.animationPlayState).toBe('');
  });

  it('does nothing where the browser lacks the APIs (tests, old browsers)', () => {
    expect(() => render(<Demo />)).not.toThrow();
  });
});
