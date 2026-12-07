import { Link } from 'react-router-dom';
import { buttonClass } from '@/components/ui';
import { useDocumentTitle, useNoIndex } from '@/lib/hooks';
import { HiraAvatar } from '@/components/HiraAvatar';

export function NotFoundPage() {
  useDocumentTitle('Page not found');
  useNoIndex();
  return (
    <section className="mx-auto max-w-xl py-10 text-center">
      <div className="flex items-center justify-center gap-2" aria-hidden="true">
        <HiraAvatar pose="concerned" size={96} float />
        <p className="font-display text-7xl font-semibold text-primary">404</p>
      </div>
      <h1 className="mt-2 font-display text-3xl font-semibold text-ink">Page not found</h1>
      <p className="mt-3 text-muted">
        This path leads nowhere. The job may have closed, or the link may be mistyped.
      </p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        <Link to="/jobs" className={buttonClass('primary')}>
          Browse open jobs
        </Link>
        <Link to="/" className={buttonClass('secondary')}>
          Go home
        </Link>
      </div>
    </section>
  );
}
