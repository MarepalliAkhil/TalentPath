import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { brand } from '@/lib/brand';
import { backgroundFor } from '@/lib/images';
import { AskHira } from './AskHira';
import { Backdrop } from './Backdrop';
import { BrandMark } from './BrandMark';
import { PageTransition } from './motion';
import { buttonClass } from './ui';

export function PublicLayout() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const background = backgroundFor(pathname, 'bg-home');
  return (
    <div className="aurora flex min-h-dvh flex-col">
      {/* The home page crossfades slowly to two more photos as it scrolls. */}
      <Backdrop name={background} crossfade={pathname === '/' ? ['bg-recruiters', 'bg-onboarding'] : []} />
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className="glass-panel sticky top-3 z-20 mx-3 mt-3">
        <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2 sm:px-6">
          <Link to="/" className="rounded-lg" aria-label={`${brand.name} home`}>
            <BrandMark />
          </Link>
          <nav aria-label="Site" className="ml-auto flex flex-wrap items-center justify-end gap-1 sm:gap-2">
            <NavLink
              to="/jobs"
              className={({ isActive }) =>
                `rounded-xl px-3 py-2 text-sm font-semibold ${isActive ? 'text-primary-strong' : 'text-ink-soft hover:text-ink'}`
              }
            >
              Jobs
            </NavLink>
            <NavLink
              to="/for-recruiters"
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
      <main id="main" tabIndex={-1} className="on-photo mx-auto w-full max-w-6xl flex-1 px-4 py-8 focus:outline-none sm:px-6 lg:py-12">
        <PageTransition id={pathname}>
          <Outlet />
        </PageTransition>
      </main>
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
      {(!user || user.role === 'candidate') && <AskHira />}
    </div>
  );
}
