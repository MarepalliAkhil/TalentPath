import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api';
import type { Signal } from '@/lib/performance';

/** Prompt 11: the person's own workload signals (the same numbers their manager sees). */
export function WorkloadCard() {
  const query = useQuery({ queryKey: ['me', 'workload'], queryFn: () => api<{ results: Signal[] }>('/me/workload') });
  if (!query.data || !query.data.results.length) return null;
  return (
    <section aria-labelledby="workload-heading" className="glass rounded-xl2 p-5">
      <h2 id="workload-heading" className="font-display text-lg font-semibold text-ink">
        My workload signals
      </h2>
      <p className="mb-2 text-sm text-ink-soft">
        The same numbers your manager sees, with their usual range. They are not a judgement and nothing happens because of them.
      </p>
      <ul className="flex flex-col gap-1 text-sm">
        {query.data.results.map((s) => (
          <li key={s.code}>
            <span className="font-semibold text-ink">{s.label}:</span> {s.value} <span className="text-muted">(usual {s.usual_range})</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
