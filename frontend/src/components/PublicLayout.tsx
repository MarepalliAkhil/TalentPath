import { Suspense } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { assistant, brand } from '@/lib/brand';
import { backgroundFor } from '@/lib/images';
import { useOffscreenMotionPause } from '@/lib/offscreenMotion';
import { AskHira } from './AskHira';
import { useBackground } from './Backdrop';
import { BrandMark } from './BrandMark';
import { Icon } from './Icon';
import { Reveal } from './motion';
import { useMobileMenu } from '@/lib/mobileMenu';
import { MenuPanel, MenuToggle, PhoneMenuLinks } from './MobileMenu';
import { ShortlistTray } from './Shortlist';
import { StoryModal } from './StoryModal';
import { VisitorTour } from './VisitorTour';
import { PageTransition } from './motion';
import { buttonClass, PageLoader } from './ui';

export function PublicLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  useOffscreenMotionPause(pathname);
  useBackground(backgroundFor(pathname, 'bg-home'));
  const home = pathname === '/';
  const auth = /^\/(login|register|forgot-password|reset-password)/.test(pathname);
  // The call to action is for job seekers; /for-recruiters ends with its own Contact section.
  const cta = !auth && !pathname.startsWith('/for-recruiters');
  const visitorOrCandidate = !user || user.role === 'candidate';
  const menu = useMobileMenu();
  return (
    <div className="aurora launcher-room flex min-h-dvh flex-col">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <div className="nav-veil" aria-hidden="true" data-testid="nav-veil" />
      {/* Phones (below 768 px): one 56 px line, the logo and a menu toggle. From 768 px: the links as before. */}
      <header className={`site-bar glass-panel sticky top-3 mx-3 mt-3 ${menu.open ? 'z-[41]' : 'z-20'}`} data-testid="site-bar">
        <div className="mx-auto flex w-full max-w-6xl items-center gap-x-3 max-md:h-[var(--nav-h)] max-md:gap-x-2 max-md:px-3 md:flex-wrap md:gap-y-1 md:px-6 md:py-2">
          <Link to="/" className="shrink-0 rounded-lg" aria-label={`${brand.name} home`}>
            <BrandMark />
          </Link>
          <div className="ml-auto flex shrink-0 items-center gap-1 md:hidden">
            {!user && (
              <Link
                to="/login"
                className="flex min-h-11 items-center whitespace-nowrap rounded-xl px-2 text-sm font-semibold text-ink-soft hover:text-ink"
              >
                Sign in
              </Link>
            )}
            <MenuToggle open={menu.open} onToggle={() => menu.setOpen((v) => !v)} toggleRef={menu.toggleRef} />
          </div>
          <nav aria-label="Site" className="ml-auto hidden flex-wrap items-center justify-end gap-1 sm:gap-2 md:flex">
            <NavLink
              to="/jobs"
              data-tour="site-jobs"
              className={({ isActive }) =>
                `rounded-xl px-3 py-2 text-sm font-semibold ${isActive ? 'text-primary-strong' : 'text-ink-soft hover:text-ink'}`
              }
            >
              Jobs
            </NavLink>
            <NavLink
              to="/for-recruiters"
              data-tour="site-for-recruiters"
              className={({ isActive }) =>
                `whitespace-nowrap rounded-xl px-2 py-2 text-sm font-semibold sm:px-3 ${isActive ? 'text-primary-strong' : 'text-ink-soft hover:text-ink'}`
              }
            >
              For recruiters
            </NavLink>
            {user ? (
              <Link to={user.dashboard} className={buttonClass('primary', 'px-3')}>
                Dashboard
              </Link>
            ) : (
              <>
                <Link to="/login" className="rounded-xl px-3 py-2 text-sm font-semibold text-ink-soft hover:text-ink">
                  Sign in
                </Link>
                <Link to="/register" className={buttonClass('primary', 'hidden px-3 min-[400px]:inline-flex')}>
                  Create account
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <MenuPanel open={menu.open} label="Menu" panelRef={menu.panelRef} onClose={menu.close}>
        <PhoneMenuLinks onNavigate={() => menu.close(false)} />
      </MenuPanel>
      {/* The home page draws its own full-bleed hero (under the floating header), so it gets no frame. */}
      <main
        id="main"
        tabIndex={-1}
        className={`on-photo w-full flex-1 focus:outline-none ${home ? '' : 'mx-auto max-w-6xl px-4 py-8 sm:px-6 lg:py-12'}`}
      >
        <PageTransition id={pathname}>
          <Suspense fallback={<PageLoader />}>
            <Outlet />
          </Suspense>
        </PageTransition>
      </main>
      {cta && (
        <Reveal as="section" className="mx-auto mb-6 mt-4 w-full max-w-6xl px-4 sm:px-6">
          <div
            aria-labelledby="footer-cta-heading"
            role="region"
            className="glass-strong relative overflow-hidden rounded-xl2 px-6 py-10 sm:px-10 sm:py-12"
          >
            <span
              aria-hidden="true"
              className="pointer-events-none absolute -right-16 -top-16 h-56 w-56 rounded-full bg-lime/30 blur-3xl"
            />
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-primary-strong">{brand.name} careers</p>
            <h2 id="footer-cta-heading" className="mt-2 max-w-xl font-display text-3xl font-bold tracking-tight text-ink sm:text-4xl">
              Your next step starts here
            </h2>
            <p className="mt-2 max-w-xl text-ink-soft">
              Browse open roles, or let {assistant.name} walk you through an application one question at a time.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link to="/jobs" className={buttonClass('primary', 'min-h-12 px-5 text-base')}>
                Explore jobs <Icon name="arrow" className="h-4 w-4" />
              </Link>
              <Link to="/jobs?with=hira" className={buttonClass('secondary', 'min-h-12 px-5 text-base')}>
                Apply with {assistant.name}
              </Link>
            </div>
          </div>
        </Reveal>
      )}
      <footer className="glass-panel mx-3 mb-3">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-sm text-muted sm:flex-row sm:justify-between sm:px-6">
          <p>
            {brand.name} · {brand.tagline}
          </p>
          <p>Companies and jobs on this site are fictional, for demonstration.</p>
          <nav aria-label="Legal" className="flex flex-wrap gap-x-4 gap-y-1">
            <Link to="/terms" className="font-semibold text-primary-strong underline">
              Terms
            </Link>
            <Link to="/privacy" className="font-semibold text-primary-strong underline">
              Privacy
            </Link>
            <Link to="/for-recruiters" className="font-semibold text-primary-strong underline">
              For recruiters
            </Link>
          </nav>
        </div>
      </footer>
      {visitorOrCandidate && !auth && <ShortlistTray always={pathname.startsWith('/jobs')} />}
      {visitorOrCandidate && <AskHira />}
      <StoryModal />
      {!user && <VisitorTour />}
    </div>
  );
}
