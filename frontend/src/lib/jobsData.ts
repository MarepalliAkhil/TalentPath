import { useQuery } from '@tanstack/react-query';
import type { AnyIcon } from '@/components/Icon';
import { api } from './api';
import type { Paginated, PublicJob, PublicStats } from './types';

/* Data helpers for the jobs and home sections (UI Part 2). */

/** Live counts (GET /api/public/stats), shared by the home ticker and the department strips. */
export function usePublicStats() {
  return useQuery({ queryKey: ['public-stats'], queryFn: () => api<PublicStats>('/public/stats'), staleTime: 120_000 });
}

/** The newest open roles (the same request as the home page's "Latest roles"). */
export function useLatestJobs() {
  return useQuery({ queryKey: ['public-jobs', 'latest'], queryFn: () => api<Paginated<PublicJob>>('/public/jobs?page_size=6') });
}

export interface PathCategory {
  key: string;
  label: string;
  text: string;
  icon: AnyIcon;
  /** The job filters this category applies (the same query parameters as the filter form). */
  params: Record<string, string>;
}

/**
 * "Find your path". Freshers and Internships use the level and employment type filters; Remote and Hybrid
 * the work mode. There is no shift or notice-period field on a job, so Night shift and Quick joiners
 * search the job text for those words (D-157).
 */
export const PATH_CATEGORIES: PathCategory[] = [
  { key: 'freshers', label: 'Freshers', text: 'Intern and associate roles', icon: 'sparkle', params: { level: 'Intern,Associate' } },
  { key: 'internships', label: 'Internships', text: 'Learn on real work', icon: 'compass', params: { employment_type: 'internship' } },
  { key: 'remote', label: 'Remote', text: 'Work from anywhere in India', icon: 'home', params: { work_mode: 'remote' } },
  { key: 'hybrid', label: 'Hybrid', text: 'Office some days a week', icon: 'building', params: { work_mode: 'hybrid' } },
  { key: 'night', label: 'Night shift', text: 'Jobs that mention night shifts', icon: 'moon', params: { q: 'night shift' } },
  { key: 'quick', label: 'Quick joiners', text: 'Jobs that ask for immediate joiners', icon: 'clock', params: { q: 'immediate' } },
];

export function categoryFor(params: URLSearchParams): PathCategory | undefined {
  return PATH_CATEGORIES.find((c) => Object.entries(c.params).every(([k, v]) => params.get(k) === v));
}
