import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api, qs } from './api';

/** D-165: the people picker's data (GET /api/people/picker). */
export type PeopleKind = 'recruiter' | 'hr' | 'manager' | 'interviewer';

export interface PickerPerson {
  id: string;
  name: string;
  email: string;
  role: string;
  role_label: string;
  department: { id: string; name: string } | null;
  status: 'active' | 'invite_pending';
  selectable: boolean;
}

export function usePeople(kind: PeopleKind, department?: string, q = '') {
  return useQuery({
    queryKey: ['people-picker', kind, department ?? '', q],
    queryFn: () =>
      api<{ results: PickerPerson[] }>(`/people/picker${qs({ role: kind, department: department || undefined, q: q || undefined })}`),
    staleTime: 0,
    refetchOnWindowFocus: true,
    refetchInterval: 30_000,
    placeholderData: keepPreviousData,
  });
}
