import { useEffect, useRef, useState, type FormEvent } from 'react';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { JobCard } from '@/components/JobCard';
import { DepartmentStrips, PathCarousel, TopRoles } from '@/components/JobsSections';
import { categoryFor } from '@/lib/jobsData';
import { Icon } from '@/components/Icon';
import { useStill } from '@/lib/appearance';
import { Button, EmptyState, ErrorNote, Pager, SelectField, TextField } from '@/components/ui';
import { api, qs } from '@/lib/api';
import { assistant, brand } from '@/lib/brand';
import { useSeo } from '@/lib/hooks';
import type { Department, Location, Paginated, PublicJob, Skill } from '@/lib/types';

const FILTERS = ['q', 'department', 'location', 'work_mode', 'skill', 'employment_type', 'level'] as const;
const SEO = {
  title: `Open jobs | ${brand.name}`,
  description: `Browse open roles on ${brand.name} by department, location, work mode and skill.`,
};

export function JobsPage() {
  useSeo(SEO);
  const [params, setParams] = useSearchParams();
  const page = Number(params.get('page') ?? '1') || 1;
  const current = Object.fromEntries(FILTERS.map((f) => [f, params.get(f) ?? ''])) as Record<(typeof FILTERS)[number], string>;
  const [draft, setDraft] = useState(current);
  const paramsKey = params.toString();
  useEffect(() => {
    setDraft(Object.fromEntries(FILTERS.map((f) => [f, params.get(f) ?? ''])) as typeof current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [paramsKey]);

  const departments = useQuery({ queryKey: ['departments'], queryFn: () => api<Department[]>('/departments') });
  const locations = useQuery({ queryKey: ['locations'], queryFn: () => api<Location[]>('/locations') });
  const skills = useQuery({ queryKey: ['skills'], queryFn: () => api<Skill[]>('/skills'), staleTime: 300_000 });
  const jobs = useQuery({
    queryKey: ['public-jobs', paramsKey],
    queryFn: () => api<Paginated<PublicJob>>(`/public/jobs${qs({ ...current, page })}`),
    placeholderData: keepPreviousData,
  });

  const departmentName = current.department
    ? (departments.data?.find((d) => d.slug === current.department)?.name ?? current.department.replace(/-/g, ' '))
    : '';

  // A department link (from the "Find your team" strips, the home page or a shared URL) brings the person
  // to the matching roles: scroll to the results heading when the department in the address changes.
  const still = useStill();
  const resultsHeading = useRef<HTMLHeadingElement>(null);
  const scrolledFor = useRef('');
  useEffect(() => {
    if (!current.department || scrolledFor.current === current.department) {
      if (!current.department) scrolledFor.current = '';
      return;
    }
    scrolledFor.current = current.department;
    const el = resultsHeading.current;
    el?.scrollIntoView?.({ behavior: still ? 'auto' : 'smooth', block: 'start' });
    el?.focus({ preventScroll: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current.department]);

  const apply = (next: Record<string, string>, nextPage = 1) => {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(next)) if (value) search.set(key, value);
    if (nextPage > 1) search.set('page', String(nextPage));
    setParams(search);
  };

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    apply(draft);
  };

  const count = jobs.data?.count ?? 0;
  const category = categoryFor(params);
  return (
    <>
      <h1 className="font-display text-3xl font-semibold tracking-tight text-ink">Open roles</h1>
      <p className="mt-1 text-muted">Filter by what matters to you. Skill search understands common short forms like “JS” or “k8s”.</p>
      {params.get('with') === 'hira' && (
        <p className="glass-subtle mt-4 rounded-xl px-4 py-3 text-sm text-ink">
          Pick a role, then press <strong>Apply with {assistant.name}</strong> on its page: {assistant.name} asks one question at a time.
        </p>
      )}

      <form onSubmit={onSubmit} className="glass mt-6 grid gap-4 rounded-xl2 p-4 sm:grid-cols-2 lg:grid-cols-6" aria-label="Job filters">
        <div className="lg:col-span-2">
          <TextField label="Keyword" name="q" value={draft.q} onChange={(e) => setDraft({ ...draft, q: e.target.value })} placeholder="Title or keyword" />
        </div>
        <SelectField label="Department" value={draft.department} onChange={(e) => setDraft({ ...draft, department: e.target.value })}>
          <option value="">All departments</option>
          {departments.data?.map((d) => (
            <option key={d.slug} value={d.slug}>
              {d.name}
            </option>
          ))}
        </SelectField>
        <SelectField label="Location" value={draft.location} onChange={(e) => setDraft({ ...draft, location: e.target.value })}>
          <option value="">All locations</option>
          {locations.data?.map((l) => (
            <option key={l.slug} value={l.slug}>
              {l.name}
            </option>
          ))}
        </SelectField>
        <SelectField label="Work mode" value={draft.work_mode} onChange={(e) => setDraft({ ...draft, work_mode: e.target.value })}>
          <option value="">Any</option>
          <option value="onsite">On-site</option>
          <option value="hybrid">Hybrid</option>
          <option value="remote">Remote</option>
        </SelectField>
        <div>
          <TextField label="Skill" list="skill-options" value={draft.skill} onChange={(e) => setDraft({ ...draft, skill: e.target.value })} placeholder="e.g. Python" />
          <datalist id="skill-options">
            {skills.data?.map((s) => (
              <option key={s.slug} value={s.name} />
            ))}
          </datalist>
        </div>
        <div className="flex gap-2 sm:col-span-2 lg:col-span-6">
          <Button type="submit">Show jobs</Button>
          <Button variant="ghost" onClick={() => apply({})}>
            Clear filters
          </Button>
        </div>
      </form>

      <PathCarousel active={category?.key} onPick={(c) => apply(category?.key === c.key ? {} : c.params)} />

      <section aria-labelledby="results-heading" data-testid="job-results">
      <h2 id="results-heading" ref={resultsHeading} tabIndex={-1} className="mt-8 scroll-mt-28 font-display text-xl font-semibold text-ink outline-none">
        {departmentName ? `Roles in ${departmentName}` : 'Results'}
      </h2>
      {departmentName && (
        <p className="mt-2">
          <button
            type="button"
            onClick={() => apply({ ...current, department: '' })}
            aria-label={`Clear filter: Department ${departmentName}`}
            className="inline-flex items-center gap-2 rounded-full border border-primary bg-primary-soft px-3 py-1.5 text-sm font-semibold text-primary-strong transition hover:brightness-95 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            Department: {departmentName}
            <Icon name="close" className="h-4 w-4" />
          </button>
        </p>
      )}
      <p className="mt-3 text-sm font-medium text-ink-soft" role="status" aria-live="polite">
        {jobs.isPending ? 'Searching…' : `${count} ${count === 1 ? 'role' : 'roles'} found${category ? ` in ${category.label}` : ''}`}
      </p>
      {jobs.isError && <ErrorNote onRetry={() => void jobs.refetch()}>We could not load jobs. Please try again.</ErrorNote>}
      {jobs.data && jobs.data.results.length === 0 && (
        <EmptyState title={departmentName ? `No open roles in ${departmentName} right now` : 'No roles match these filters'}>
          {departmentName ? (
            <>
              Check back soon, or{' '}
              <Link to="/jobs" className="font-semibold text-primary-strong underline underline-offset-2">
                see all open jobs
              </Link>
              .
            </>
          ) : (
            'Try removing a filter or searching for a related skill.'
          )}
        </EmptyState>
      )}
      {jobs.data && jobs.data.results.length > 0 && (
        <div className="mt-4 grid gap-4 md:grid-cols-2">
          {jobs.data.results.map((job) => (
            <JobCard key={job.slug} job={job} actions />
          ))}
        </div>
      )}
      <Pager
        page={page}
        hasNext={Boolean(jobs.data?.next)}
        hasPrevious={Boolean(jobs.data?.previous)}
        onChange={(p) => apply(current, p)}
      />
      </section>
      <TopRoles />
      <DepartmentStrips />
    </>
  );
}
