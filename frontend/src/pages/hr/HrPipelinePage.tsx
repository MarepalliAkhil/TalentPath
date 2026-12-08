import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { OfferBadge } from '@/components/OfferBadge';
import { StepPath } from '@/components/RoleSections';
import { EmptyState, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { ist } from '@/lib/interviews';
import type { HrQueue } from '@/lib/types';

const TABS = [
  { stage: 'selected', label: 'Sent to HR' },
  { stage: 'hr_round', label: 'HR round' },
  { stage: 'offer', label: 'Offer' },
  { stage: 'onboarding', label: 'Onboarding' },
];

/** HR's side of the pipeline: Sent to HR, HR round, Offer and Onboarding (Prompt 2). */
export function HrPipelinePage() {
  useDocumentTitle('Hiring pipeline');
  const [stage, setStage] = useState('selected');
  const queue = useQuery({ queryKey: ['hr-pipeline', stage], queryFn: () => api<HrQueue>(`/hr/pipeline?stage=${stage}`) });
  const counts = queue.data?.counts ?? {};
  return (
    <>
      <PageHeader
        title="Hiring pipeline"
        intro="Candidates the recruiters selected after the technical interview. From here HR schedules the HR round, sends the offer, reviews the joining documents and completes onboarding."
      />
      <div role="tablist" aria-label="Pipeline stage" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((t) => (
          <button
            key={t.stage}
            type="button"
            role="tab"
            aria-selected={stage === t.stage}
            onClick={() => setStage(t.stage)}
            className={`inline-flex min-h-10 items-center gap-2 rounded-full px-4 text-sm font-semibold ${
              stage === t.stage ? 'bg-ink text-white' : 'bg-white text-ink-soft hover:text-ink'
            }`}
          >
            {t.label}
            <span className="rounded-full bg-white/20 px-2 text-xs tabular-nums">{counts[t.stage] ?? 0}</span>
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-label={TABS.find((t) => t.stage === stage)?.label}>
        {queue.isPending && <PageLoader />}
        {queue.isError && <ErrorNote onRetry={() => void queue.refetch()}>We could not load the queue.</ErrorNote>}
        {queue.data && queue.data.results.length === 0 && <EmptyState title="Nobody here right now" />}
        {queue.data && queue.data.results.length > 0 && (
          <ul className="flex flex-col gap-3">
            {queue.data.results.map((row) => (
              <li key={row.id} className="glass flex flex-col gap-2 rounded-xl2 p-4 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <Link to={`/hr/pipeline/${row.id}`} className="font-display text-lg font-semibold text-ink hover:text-primary-strong">
                    {row.candidate}
                  </Link>
                  <p className="text-sm text-muted">
                    {row.job.title}
                    {row.company ? ` · ${row.company}` : ''} · since {formatDate(row.since)}
                  </p>
                  {row.documents && row.documents.total > 0 && (
                    <div className="mt-2 max-w-sm">
                      <StepPath
                        total={row.documents.total}
                        done={row.documents.resolved}
                        review={row.documents.counts.submitted ?? 0}
                        label="Joining documents"
                      />
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  {row.hr_round?.starts_at && <span className="text-ink-soft">HR round {ist(row.hr_round.starts_at)}</span>}
                  {row.hr_round && !row.hr_round.starts_at && <span className="text-ink-soft">Picking an HR round slot</span>}
                  {row.hr_outcome && (
                    <span className="font-semibold text-ink">
                      {row.hr_outcome === 'passed' ? 'HR round passed' : 'HR round not passed'}
                    </span>
                  )}
                  {row.offer && <OfferBadge offer={row.offer} />}
                  {row.documents && (
                    <span className={`font-semibold ${row.documents.ready ? 'text-success' : 'text-ink-soft'}`}>
                      Documents {row.documents.resolved}/{row.documents.total}
                      {row.documents.counts.submitted ? ` · ${row.documents.counts.submitted} to review` : ''}
                    </span>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
