import { useCallback, useEffect, useRef, useState } from 'react';

/** UI Part 3: the For recruiters page's scroll-spy, hash and snapping hooks. */
export interface PageSection {
  id: string;
  label: string;
}

/** Scroll-spy: the section in the reading band is active, and the address bar's #hash follows it. */
export function useActiveSection(sections: readonly PageSection[]): [string, (id: string) => void] {
  const [active, setActive] = useState<string>(sections[0].id);
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      (entries) => {
        // At the very bottom the last sections can never reach the band: the last one is active.
        const page = document.documentElement.scrollHeight;
        if (page > window.innerHeight && window.innerHeight + window.scrollY >= page - 2) {
          setActive(sections[sections.length - 1].id);
          return;
        }
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActive(visible[0].target.id);
      },
      { rootMargin: '-20% 0px -65% 0px' },
    );
    sections.forEach((s) => {
      const el = document.getElementById(s.id);
      if (el) observer.observe(el);
    });
    return () => observer.disconnect();
  }, [sections]);
  // replaceState, not pushState: scrolling must not fill the Back button's history. Only after the person
  // scrolls or picks a section, so opening /for-recruiters#contact is not rewritten before it lands.
  const interacted = useRef(false);
  useEffect(() => {
    const mark = () => {
      interacted.current = true;
    };
    window.addEventListener('wheel', mark, { passive: true });
    window.addEventListener('touchmove', mark, { passive: true });
    window.addEventListener('keydown', mark);
    return () => {
      window.removeEventListener('wheel', mark);
      window.removeEventListener('touchmove', mark);
      window.removeEventListener('keydown', mark);
    };
  }, []);
  useEffect(() => {
    if (!interacted.current || window.location.hash === `#${active}`) return;
    window.history.replaceState(window.history.state, '', `${window.location.pathname}${window.location.search}#${active}`);
  }, [active]);
  const pick = useCallback((id: string) => {
    interacted.current = true;
    setActive(id);
  }, []);
  return [active, pick];
}

/** Opening /for-recruiters#security lands on that section (the router does not scroll to a hash). */
export function useScrollToHash() {
  useEffect(() => {
    const id = decodeURIComponent(window.location.hash.slice(1));
    if (!id) return;
    const timer = window.setTimeout(() => document.getElementById(id)?.scrollIntoView?.({ block: 'start' }), 60);
    return () => window.clearTimeout(timer);
  }, []);
}

/** Gentle scroll snapping while this page is open (off with Reduce motion, in CSS). */
export function useSnapSections() {
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add('snap-sections');
    return () => root.classList.remove('snap-sections');
  }, []);
}
