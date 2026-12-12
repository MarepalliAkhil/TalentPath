import { useEffect } from 'react';

/**
 * Pauses looping CSS animations (the hero's bob, floating chips, pulsing milestone rings, marquees) while
 * they are off-screen, and resumes them 200 px before they scroll back in. What you can see moves exactly
 * as before; the browser just stops repainting what you cannot see, which is most of the cost on long
 * pages with glass panels over photos. Only `animation-play-state` is touched (an inline value that is
 * removed again on screen), so hover-to-pause and "Reduce motion" keep working through the stylesheet.
 */
export function useOffscreenMotionPause(key: unknown): void {
  useEffect(() => {
    if (
      typeof window === 'undefined' ||
      typeof IntersectionObserver === 'undefined' ||
      typeof MutationObserver === 'undefined' ||
      typeof document.getAnimations !== 'function' ||
      typeof CSSAnimation === 'undefined'
    )
      return;
    const watched = new WeakSet<Element>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          (entry.target as HTMLElement).style.animationPlayState = entry.isIntersecting ? '' : 'paused';
        }
      },
      { rootMargin: '200px 0px' },
    );
    const scan = () => {
      for (const animation of document.getAnimations()) {
        if (!(animation instanceof CSSAnimation)) continue;
        const effect = animation.effect as KeyframeEffect | null;
        const target = effect?.target;
        if (!(target instanceof HTMLElement) || watched.has(target)) continue;
        if (effect?.getTiming().iterations !== Infinity) continue;
        watched.add(target);
        io.observe(target);
      }
    };
    scan();
    let timer = 0;
    // New looping animations appear as React renders sections and loads data: look again shortly after.
    const mo = new MutationObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(scan, 300);
    });
    mo.observe(document.body, { childList: true, subtree: true });
    return () => {
      window.clearTimeout(timer);
      mo.disconnect();
      io.disconnect();
    };
  }, [key]);
}
