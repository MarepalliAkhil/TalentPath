/**
 * D-186: clicking a desktop notification opens TalentPath's own window (the popup in a small window that
 * stays open while you use any website), at the conversation for a message, otherwise at the list.
 */
export type OpenTab = 'notifications' | 'actions' | 'messages';

export interface OpenTarget {
  thread?: string;
  tab?: OpenTab;
}

const THREAD = /^\/messages\/([A-Za-z0-9-]{1,64})\/?(?:[?#].*)?$/;

/** Where a notification's site link should open in the extension. */
export function targetFor(link: string | null | undefined): OpenTarget {
  const path = (link ?? '').trim();
  const thread = THREAD.exec(path);
  if (thread) return { thread: thread[1] };
  if (/^\/messages\/?(?:[?#].*)?$/.test(path)) return { tab: 'messages' };
  return { tab: 'notifications' };
}

/** The address of the extension window for a target. */
export function windowUrl(popupUrl: string, target: OpenTarget): string {
  const url = new URL(popupUrl);
  url.searchParams.set('window', '1');
  if (target.thread) url.searchParams.set('thread', target.thread);
  else if (target.tab) url.searchParams.set('tab', target.tab);
  return url.toString();
}

/** What the popup page was opened for (the toolbar popup has no query, so it is not "windowed"). */
export function readTarget(search: string): OpenTarget & { windowed: boolean } {
  const params = new URLSearchParams(search);
  const thread = params.get('thread') ?? '';
  const tab = params.get('tab');
  return {
    windowed: params.get('window') === '1',
    ...(THREAD.test(`/messages/${thread}`) && thread ? { thread } : {}),
    ...(tab === 'notifications' || tab === 'actions' || tab === 'messages' ? { tab } : {}),
  };
}

export const WINDOW_SIZE = { width: 440, height: 680 };

/** Opens (or reuses and focuses) the TalentPath window. Returns its id. */
export async function openWindow(target: OpenTarget, existing: number | null): Promise<number | null> {
  const url = windowUrl(chrome.runtime.getURL('popup.html'), target);
  if (existing != null) {
    try {
      const win = await chrome.windows.get(existing, { populate: true });
      const tabId = win.tabs?.[0]?.id;
      if (tabId != null) {
        await chrome.tabs.update(tabId, { url });
        await chrome.windows.update(existing, {
          focused: true,
          drawAttention: true,
        });
        return existing;
      }
    } catch {
      // It was closed; make a new one.
    }
  }
  const win = await chrome.windows.create({
    url,
    type: 'popup',
    focused: true,
    ...WINDOW_SIZE,
  });
  return win?.id ?? null;
}

/** Opens a site page in a normal browser window, even from the TalentPath window (a popup-type window). */
export async function openTab(url: string): Promise<void> {
  try {
    const normal = await chrome.windows.getLastFocused({
      windowTypes: ['normal'],
    });
    if (normal?.id != null) {
      await chrome.tabs.create({ url, windowId: normal.id });
      await chrome.windows.update(normal.id, { focused: true });
      return;
    }
  } catch {
    // No normal window open.
  }
  await chrome.windows.create({ url, type: 'normal', focused: true });
}
