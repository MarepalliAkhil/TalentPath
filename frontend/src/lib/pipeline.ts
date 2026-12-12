import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api, ApiError } from './api';
import type { StaffApplication } from './types';

/** The hiring pipeline (Prompt 2): the server enforces the order and who moves which stage. */
export const STAGE_LABELS: Record<string, string> = {
  applied: 'Applied',
  shortlisted: 'Shortlisted',
  assignment: 'Assignment',
  technical: 'Technical interview',
  selected: 'Selected (sent to HR)',
  hr_round: 'HR round',
  offer: 'Offer',
  onboarding: 'Onboarding',
  hired: 'Employee',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
};

export const PIPELINE = ['applied', 'shortlisted', 'assignment', 'technical', 'selected', 'hr_round', 'offer', 'onboarding', 'hired'];

/** The button each move is offered under. */
export const ACTION_LABELS: Record<string, string> = {
  shortlisted: 'Shortlist',
  assignment: 'Send assignment',
  technical: 'Move to Technical interview',
  selected: 'Selected, send to HR',
  hr_round: 'Move to HR round',
  offer: 'Send offer',
  hired: 'Complete onboarding',
  rejected: 'Reject',
};

export const DEFAULT_REASONS = [
  { value: 'skills_gap', label: 'Required skills not shown' },
  { value: 'experience_gap', label: 'Experience below what the role needs' },
  { value: 'stronger_fit', label: 'Other candidates were a closer fit' },
  { value: 'role_filled', label: 'Role filled or closed' },
  { value: 'interview_outcome', label: 'Interview outcome' },
  { value: 'no_response', label: 'Candidate did not respond' },
  { value: 'other', label: 'Other' },
];

export function useMoveMutation(jobId: string) {
  const client = useQueryClient();
  return useMutation({
    // Every move is one button and an "Are you sure?" first; the API needs the same explicit yes.
    mutationFn: ({ id, status, reason, note, fast }: { id: string; status: string; reason?: string; note?: string; fast?: boolean }) =>
      api<StaffApplication>(`/applications/${id}/status`, {
        method: 'POST',
        // fast_track: the demo fast track skips the assignment and interview feedback (audited on the server).
        body: { status, reason, note, ...(fast ? { fast_track: true } : {}), confirm: true },
      }),
    onSuccess: (_data, vars) => {
      void client.invalidateQueries({ queryKey: ['board', jobId] });
      void client.invalidateQueries({ queryKey: ['job-applications', jobId] });
      void client.invalidateQueries({ queryKey: ['application', vars.id] });
      void client.invalidateQueries({ queryKey: ['hr-pipeline'] });
    },
  });
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return Object.values(error.fieldErrors)[0] ?? error.message;
  return 'Something went wrong. Please try again.';
}
