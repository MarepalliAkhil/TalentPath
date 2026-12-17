/**
 * D-175, D-178: what the extension keeps in chrome.storage.local. The device token is the only
 * secret (never a password, never a cookie). Quiet hours, the summary time and the notification
 * types live on the server (the person's notification preferences); a copy is kept here so the
 * worker can decide offline.
 */
import { DEFAULT_SITE } from './config';
import { emptyPending, normalisePending, type Pending } from './digest';
import { DEFAULT_PREFS, type Prefs } from './prefs';

export interface Settings {
  siteUrl: string;
  deviceName: string;
}

export interface State {
  token: string | null;
  user: { name: string; role: string; role_label: string } | null;
  scopes: string[];
  prefs: Prefs;
  seen: string[];
  /** Failed polls in a row (offline, or the server waking up). */
  failures: number;
  pending: Pending;
  digestDay: string | null;
  links: Record<string, string>;
  pendingLead: { url: string; title: string } | null;
  lastError: string;
  /** D-182: items older than this (the pairing time) are never shown as new. */
  since: string | null;
  /** D-182: diagnostics for the Settings tab. */
  lastCheck: string | null;
  lastResult: string;
  /** D-186: the TalentPath window opened from a notification, reused for the next one. */
  convWindow: number | null;
}

export const DEFAULT_SETTINGS: Settings = {
  siteUrl: DEFAULT_SITE,
  deviceName: '',
};

export const DEFAULT_STATE: State = {
  token: null,
  user: null,
  scopes: [],
  prefs: DEFAULT_PREFS,
  seen: [],
  failures: 0,
  pending: emptyPending(),
  digestDay: null,
  links: {},
  pendingLead: null,
  lastError: '',
  since: null,
  lastCheck: null,
  lastResult: '',
  convWindow: null,
};

export async function getSettings(): Promise<Settings> {
  const stored = (await chrome.storage.local.get('settings')).settings as Partial<Settings> | undefined;
  return { siteUrl: stored?.siteUrl || DEFAULT_SETTINGS.siteUrl, deviceName: stored?.deviceName ?? '' };
}

export async function saveSettings(patch: Partial<Settings>): Promise<Settings> {
  const next = { ...(await getSettings()), ...patch };
  await chrome.storage.local.set({ settings: next });
  return next;
}

export async function getState(): Promise<State> {
  const stored = (await chrome.storage.local.get('state')).state as Partial<State> | undefined;
  const state = { ...DEFAULT_STATE, ...(stored ?? {}) };
  return { ...state, prefs: { ...DEFAULT_PREFS, ...(state.prefs ?? {}) }, pending: normalisePending(state.pending) };
}

export async function saveState(patch: Partial<State>): Promise<State> {
  const next = { ...(await getState()), ...patch };
  await chrome.storage.local.set({ state: next });
  return next;
}

export async function signOutLocally(): Promise<void> {
  await saveState({ ...DEFAULT_STATE });
}
