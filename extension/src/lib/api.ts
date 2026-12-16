/** D-175: calls to the TalentPath API with the device token (no cookies are ever sent). */
import { getSettings, getState, saveState } from './storage';

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public data: unknown = null,
  ) {
    super(message);
  }
}

export function origin(siteUrl: string): string {
  return new URL(siteUrl).origin;
}

/** The first readable message in a DRF error body. */
export function messageOf(data: unknown, fallback: string): string {
  if (!data || typeof data !== 'object') return fallback;
  const record = data as Record<string, unknown>;
  for (const value of [record.detail, ...Object.values(record)]) {
    if (typeof value === 'string' && value) return value;
    if (Array.isArray(value) && typeof value[0] === 'string') return value[0];
  }
  return fallback;
}

export async function call<T>(path: string, init: { method?: string; body?: unknown; token?: string | null } = {}): Promise<T> {
  const settings = await getSettings();
  const token = init.token === undefined ? (await getState()).token : init.token;
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (init.body !== undefined) headers['Content-Type'] = 'application/json';
  let response: Response;
  try {
    response = await fetch(`${origin(settings.siteUrl)}/api${path}`, {
      method: init.method ?? 'GET',
      headers,
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      credentials: 'omit',
      cache: 'no-store',
    });
  } catch {
    throw new ApiError(0, `Could not reach ${origin(settings.siteUrl)}. Check the address and your connection.`);
  }
  const data = response.status === 204 ? null : await response.json().catch(() => null);
  if (response.status === 401 && token) {
    await saveState({ token: null, user: null, lastError: 'This browser was disconnected. Pair it again.' });
  }
  if (!response.ok) throw new ApiError(response.status, messageOf(data, `TalentPath answered ${response.status}.`), data);
  return data as T;
}
