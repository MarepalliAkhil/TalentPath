/** D-175: the toolbar badge: unread notifications plus unread conversations. */

export interface Counts {
  unread: number;
  actions: number;
  messages: number;
}

export function badgeCount(counts: Partial<Counts>): number {
  return Math.max(0, (counts.unread ?? 0) + (counts.messages ?? 0));
}

export function badgeText(count: number): string {
  if (!Number.isFinite(count) || count <= 0) return '';
  return count > 99 ? '99+' : String(Math.floor(count));
}

export function badgeLabel(counts: Partial<Counts>): string {
  const parts = [`${counts.unread ?? 0} unread notifications`, `${counts.messages ?? 0} unread conversations`];
  if (counts.actions) parts.push(`${counts.actions} quick actions waiting`);
  return `TalentPath: ${parts.join(', ')}`;
}
