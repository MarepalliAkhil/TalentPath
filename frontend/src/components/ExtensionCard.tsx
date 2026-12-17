import { useState, type ComponentProps } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { buttonClass } from './ui';
import { Dialog } from './Dialog';
import { LogoTile } from './BrandMark';
import { Icon } from './Icon';

type IconName = ComponentProps<typeof Icon>['name'];

/** D-182: the roles that get the browser extension (never candidates). */
const EXTENSION_ROLES = ['recruiter', 'hr', 'manager', 'employee', 'admin'] as const;
type ExtensionRole = (typeof EXTENSION_ROLES)[number];

const BENEFITS: Record<ExtensionRole, string[]> = {
  recruiter: [
    'New applications pop up on your desktop as they arrive.',
    'Shortlist or reject from the toolbar, with a confirmation step.',
    'Right-click any profile page to save it as a sourcing lead.',
  ],
  hr: [
    'Documents to review and today’s HR rounds, one click away.',
    'Approve joining documents from the toolbar.',
    'Save candidate pages as sourcing leads with a right-click.',
  ],
  manager: [
    'Leave and attendance requests the moment they arrive.',
    'Approve or reject with a note, without opening the site.',
    'See who in your team is present today.',
  ],
  employee: [
    'Check in and check out from the toolbar.',
    'Know as soon as your payslip is ready.',
    'Messages from your manager and HR as they arrive.',
  ],
  admin: ['Failed emails and anomaly flags as they happen.', 'Retry a failed email from the toolbar.', 'Pending invites at a glance.'],
};

const STEPS: { icon: IconName; title: string; text: string }[] = [
  {
    icon: 'download',
    title: 'Download and unzip',
    text: 'Download the extension, then right-click the zip and choose Extract all. Keep the folder somewhere permanent.',
  },
  {
    icon: 'code',
    title: 'Turn on Developer mode',
    text: 'Open chrome://extensions in Chrome (or edge://extensions in Edge) and switch on Developer mode.',
  },
  {
    icon: 'plus',
    title: 'Load unpacked',
    text: 'Choose Load unpacked, pick the unzipped folder, then pin TalentPath from the puzzle-piece menu.',
  },
  {
    icon: 'lock',
    title: 'Pair it',
    text: 'Press Get pairing code here and type the 6-digit code into the extension. It works once, for 5 minutes.',
  },
];

interface Card {
  dismissed: boolean;
  devices: { name: string; browser: string; last_used_at: string | null }[];
}

interface Download {
  version: string;
  file: string;
  bytes: number;
}

function HowToInstall({ onClose }: { onClose: () => void }) {
  return (
    <Dialog title="Install the TalentPath extension" description="Chrome or Edge on a computer, about two minutes." onClose={onClose}>
      <ol className="flex flex-col gap-3" aria-label="Install steps">
        {STEPS.map((s, i) => (
          <li key={s.title} className="flex gap-3">
            <span
              aria-hidden="true"
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-primary-soft text-primary-strong"
            >
              <Icon name={s.icon} />
            </span>
            <div>
              <p className="font-semibold text-ink">
                {i + 1}. {s.title}
              </p>
              <p className="text-sm text-ink-soft">{s.text}</p>
            </div>
          </li>
        ))}
      </ol>
      {/* D-186 */}
      <p className="mt-4 rounded-xl bg-primary-soft/60 p-3 text-sm text-ink-soft">
        Once connected, click a desktop pop-up to open that conversation in TalentPath’s own small window and reply from there, whatever
        website you are on. Press <kbd className="font-semibold">Alt+Shift+K</kbd> to open TalentPath on any page.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        <Link to="/profile?pair=1#connected-devices" className={buttonClass('primary')} onClick={onClose}>
          Get pairing code
        </Link>
        <button type="button" className={buttonClass('ghost')} onClick={onClose}>
          Close
        </button>
      </div>
    </Dialog>
  );
}

/**
 * D-182: "TalentPath for your browser" on the dashboards of recruiters, HR, managers, employees and admins.
 * Download, how to install, and a pairing code; once a browser is connected it says so with Manage.
 * Dismissing it is remembered on the server.
 */
export function ExtensionCard() {
  const { user } = useAuth();
  const client = useQueryClient();
  const [howTo, setHowTo] = useState(false);
  const role = user?.role as ExtensionRole | undefined;
  const allowed = Boolean(role && (EXTENSION_ROLES as readonly string[]).includes(role));
  const card = useQuery({ queryKey: ['ext-card'], queryFn: () => api<Card>('/ext/card'), enabled: allowed, retry: false });
  const download = useQuery({
    queryKey: ['ext-download'],
    queryFn: async () => {
      const response = await fetch('/downloads/talentpath-extension.json', { cache: 'no-cache' });
      if (!response.ok) throw new Error('missing');
      return (await response.json()) as Download;
    },
    enabled: allowed,
    retry: false,
    staleTime: 60 * 60_000,
  });
  const dismiss = useMutation({
    mutationFn: (dismissed: boolean) => api<Card>('/ext/card', { method: 'PUT', body: { dismissed } }),
    onSuccess: (data) => client.setQueryData(['ext-card'], data),
  });
  if (!allowed || !role || !card.data || card.data.dismissed) return null;
  const device = card.data.devices[0];
  return (
    <section className="glass mt-6 rounded-xl2 p-5" aria-labelledby="ext-card-title" data-testid="extension-card">
      <div className="flex items-start gap-3 sm:gap-4">
        {/* D-188: the app's own mark (the old file was a PNG named .svg, which browsers refuse to show). */}
        <LogoTile className="h-10 w-10 shrink-0 sm:h-12 sm:w-12" />
        <div className="min-w-0 flex-1">
          <h2 id="ext-card-title" className="font-display text-lg font-semibold text-ink">
            TalentPath for your browser
          </h2>
          {device ? (
            <>
              <p className="mt-1 break-words text-sm text-ink-soft" data-testid="extension-connected">
                Connected: {device.name}
                {device.browser ? ` (${device.browser})` : ''}, last used{' '}
                {device.last_used_at ? formatDate(device.last_used_at) : 'not yet'}.
              </p>
              <p className="mt-1 text-xs text-muted">
                Click the TalentPath icon in the toolbar or press <kbd className="font-semibold">Alt+Shift+K</kbd> on any tab; click a
                pop-up to reply in its own window.
              </p>
            </>
          ) : (
            <ul className="mt-2 flex flex-col gap-1 text-sm text-ink-soft">
              {BENEFITS[role].map((line) => (
                <li key={line} className="flex gap-2">
                  <span aria-hidden="true" className="text-primary-strong">
                    <Icon name="check" className="h-4 w-4" />
                  </span>
                  {line}
                </li>
              ))}
            </ul>
          )}
        </div>
        <button
          type="button"
          className="icon-btn h-9 w-9 shrink-0"
          aria-label="Dismiss the browser extension card"
          onClick={() => dismiss.mutate(true)}
        >
          <Icon name="close" />
        </button>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {device ? (
          <>
            <Link to="/profile#connected-devices" className={buttonClass('secondary')}>
              Manage
            </Link>
            {download.data && (
              <a href={download.data.file} download className={buttonClass('ghost')}>
                <Icon name="download" className="h-4 w-4" /> Latest version ({download.data.version})<span className="sr-only">, zip</span>
              </a>
            )}
          </>
        ) : (
          <>
            {download.data ? (
              <a href={download.data.file} download className={buttonClass('primary')}>
                <Icon name="download" className="h-4 w-4" /> Download extension
                <span className="sr-only"> (version {download.data.version}, zip)</span>
              </a>
            ) : (
              <span className="text-sm text-muted">
                {download.isPending ? 'Checking the download…' : 'The download is not available yet.'}
              </span>
            )}
            <button type="button" className={buttonClass('secondary')} onClick={() => setHowTo(true)}>
              How to install
            </button>
            <Link to="/profile?pair=1#connected-devices" className={buttonClass('ghost')}>
              Get pairing code
            </Link>
          </>
        )}
      </div>
      {download.data && !device && (
        <p className="mt-2 text-xs text-muted">
          Version {download.data.version} · {Math.max(1, Math.round(download.data.bytes / 1024))} KB · Chrome and Edge
        </p>
      )}
      {howTo && <HowToInstall onClose={() => setHowTo(false)} />}
    </section>
  );
}
