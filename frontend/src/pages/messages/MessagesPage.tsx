import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate, useParams } from 'react-router-dom';
import { Compose, ThreadListView, ThreadView } from '@/components/messages/Messages';
import { Button, Card, ErrorNote, PageHeader, PageLoader } from '@/components/ui';
import { api } from '@/lib/api';
import { useDocumentTitle } from '@/lib/hooks';
import { threadsUrl, type ThreadList } from '@/lib/messages';

/** D-175, D-178: all my conversations. Candidates see only their own and reply; staff and admin may start one; admin
 * can also read every conversation in the audit view. */
export function MessagesPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [composing, setComposing] = useState(false);
  const [audit, setAudit] = useState(false);
  useDocumentTitle('Messages');
  const threads = useQuery({
    queryKey: ['message-threads', { audit }],
    queryFn: () => api<ThreadList>(threadsUrl({ audit })),
  });
  return (
    <>
      <PageHeader
        title="Messages"
        intro="Conversations with candidates, your team and HR. Replies by email land here too. Internal notes are never shown in a conversation."
        actions={threads.data?.can_start && !composing ? <Button onClick={() => setComposing(true)}>New message</Button> : undefined}
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
        <div className={id ? 'hidden lg:block' : ''}>
          {threads.data?.audit && (
            <label className="mb-3 flex items-center gap-2 text-sm text-ink">
              <input type="checkbox" className="h-4 w-4" checked={audit} onChange={(e) => setAudit(e.target.checked)} />
              Audit view: every conversation (read only)
            </label>
          )}
          {threads.isPending && <PageLoader />}
          {threads.isError && <ErrorNote onRetry={() => void threads.refetch()}>We could not load your messages.</ErrorNote>}
          {threads.data && <ThreadListView data={threads.data} />}
        </div>
        <div>
          {composing && (
            <Card className="mb-6">
              <h2 className="mb-3 font-display text-lg font-semibold text-ink">New message</h2>
              <Compose
                onSent={(t) => {
                  setComposing(false);
                  navigate(`/messages/${t.id}`);
                }}
                onCancel={() => setComposing(false)}
              />
            </Card>
          )}
          {id ? (
            <ThreadView key={id} id={id} />
          ) : (
            !composing && <p className="hidden text-sm text-muted lg:block">Choose a conversation to read it.</p>
          )}
        </div>
      </div>
    </>
  );
}
