import { afterEach, describe, expect, it, vi } from 'vitest';
import { openTab, readTarget, targetFor, windowUrl } from '../src/lib/open';

/** D-186: where a notification click opens the extension, and site links from the TalentPath window. */
afterEach(() => vi.unstubAllGlobals());

describe('notification targets', () => {
  it('opens a message notification at its conversation, everything else at a list', () => {
    expect(targetFor('/messages/0b9e2c1a-1111-4c3d-9a2b-123456789abc')).toEqual({ thread: '0b9e2c1a-1111-4c3d-9a2b-123456789abc' });
    expect(targetFor('/messages/42?from=mail')).toEqual({ thread: '42' });
    expect(targetFor('/messages')).toEqual({ tab: 'messages' });
    expect(targetFor('/recruiter/applications/9')).toEqual({ tab: 'notifications' });
    expect(targetFor(undefined)).toEqual({ tab: 'notifications' });
    expect(targetFor('/messages/../admin')).toEqual({ tab: 'notifications' });
  });

  it('round-trips through the window address and ignores anything unexpected', () => {
    const url = windowUrl('chrome-extension://abc/popup.html', { thread: 't-1' });
    expect(readTarget(new URL(url).search)).toEqual({ windowed: true, thread: 't-1' });
    expect(readTarget('?window=1&tab=actions')).toEqual({ windowed: true, tab: 'actions' });
    expect(readTarget('')).toEqual({ windowed: false });
    expect(readTarget('?window=1&thread=a/b&tab=settings')).toEqual({ windowed: true });
  });
});

describe('site links from the TalentPath window', () => {
  it('open in the last normal browser window, or a new one', async () => {
    const chromeFake = {
      windows: {
        getLastFocused: vi.fn(async () => ({ id: 5 })),
        update: vi.fn(async () => undefined),
        create: vi.fn(async () => ({ id: 9 })),
      },
      tabs: { create: vi.fn(async () => ({ id: 1 })) },
    };
    vi.stubGlobal('chrome', chromeFake);
    await openTab('https://talentpath-akhil.vercel.app/messages/1');
    expect(chromeFake.windows.getLastFocused).toHaveBeenCalledWith({ windowTypes: ['normal'] });
    expect(chromeFake.tabs.create).toHaveBeenCalledWith({ url: 'https://talentpath-akhil.vercel.app/messages/1', windowId: 5 });
    chromeFake.windows.getLastFocused.mockRejectedValueOnce(new Error('No window'));
    await openTab('https://talentpath-akhil.vercel.app/');
    expect(chromeFake.windows.create).toHaveBeenCalledWith({ url: 'https://talentpath-akhil.vercel.app/', type: 'normal', focused: true });
  });
});
