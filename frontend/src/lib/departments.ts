import type { AnyIcon } from '@/components/Icon';

/**
 * One place that decides how a department looks on the "Find your team" strips: which photo in
 * public/departments/, which icon, and the gradient used when there is no photo (or it fails to load).
 * Each photo belongs to exactly one department; a department with no entry here gets its own gradient
 * from `FALLBACK_GRADIENTS`, picked from its slug, never a repeated photo.
 */
export interface DepartmentLook {
  /** Matched against the department slug, for example `data-ai` or `people-hr`. */
  match: RegExp;
  /** File stem in public/departments/ (dept-<image>.webp). */
  image: string;
  icon: AnyIcon;
  /** CSS gradient behind the photo and the fallback when the photo is missing. */
  gradient: string;
}

export const DEPARTMENT_LOOKS: DepartmentLook[] = [
  { match: /^engineering/, image: 'engineering', icon: 'code', gradient: 'linear-gradient(135deg,#0B3048,#0E5270)' },
  { match: /^data/, image: 'data', icon: 'chart', gradient: 'linear-gradient(135deg,#102A5C,#2563A6)' },
  { match: /^design/, image: 'design', icon: 'sparkle', gradient: 'linear-gradient(135deg,#4A1D5C,#A8438F)' },
  { match: /^(people|hr|human)/, image: 'hr', icon: 'users', gradient: 'linear-gradient(135deg,#5A2A18,#C26A3C)' },
  { match: /^sales/, image: 'sales', icon: 'briefcase', gradient: 'linear-gradient(135deg,#6A2A0E,#D9822B)' },
  { match: /^(customer|support)/, image: 'support', icon: 'chat', gradient: 'linear-gradient(135deg,#0E4A3F,#2E9C80)' },
  { match: /^finance/, image: 'finance', icon: 'scale', gradient: 'linear-gradient(135deg,#1F3A2B,#4C8F5E)' },
  { match: /^marketing/, image: 'marketing', icon: 'send', gradient: 'linear-gradient(135deg,#7A1F3D,#D8567A)' },
  { match: /^platform/, image: 'platform', icon: 'shield', gradient: 'linear-gradient(135deg,#1B2A4A,#4B5FA8)' },
  { match: /^product/, image: 'product', icon: 'compass', gradient: 'linear-gradient(135deg,#5C3D0A,#C9972E)' },
];

/** Distinct gradients for departments that have no photo, chosen from the slug so each one differs. */
export const FALLBACK_GRADIENTS = [
  'linear-gradient(135deg,#3B1F5E,#7B5BC4)',
  'linear-gradient(135deg,#0B4F5C,#2BA3B5)',
  'linear-gradient(135deg,#5E1F2B,#C45B6E)',
  'linear-gradient(135deg,#3F4A0E,#9BB02E)',
  'linear-gradient(135deg,#1E3D5E,#5B93C4)',
  'linear-gradient(135deg,#5E3F1F,#C4935B)',
];

export interface DepartmentVisual {
  /** File stem of the photo, or null when this department has none. */
  image: string | null;
  icon: AnyIcon;
  gradient: string;
}

export function departmentVisual(slug: string): DepartmentVisual {
  const look = DEPARTMENT_LOOKS.find((l) => l.match.test(slug));
  if (look) return { image: look.image, icon: look.icon, gradient: look.gradient };
  let hash = 0;
  for (const ch of slug) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return { image: null, icon: 'building', gradient: FALLBACK_GRADIENTS[hash % FALLBACK_GRADIENTS.length] };
}
