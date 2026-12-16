import { useEffect, useId, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { Button, EmptyState, ErrorNote, PageLoader, SelectField, SuccessNote, TextAreaField, TextField } from '@/components/ui';
import { api } from '@/lib/api';
import { formatDate } from '@/lib/format';
import {
  STATUS_TONE,
  threadsUrl,
  type MessageDraft,
  type Recipient,
  type ThreadDetail,
  type ThreadList,
  type ThreadMessage,
} from '@/lib/messages';
import { errorText } from '@/lib/pipeline';

function when(iso: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  return `${formatDate(iso)}, ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
}

/** D-175, D-178: templates and "Draft with HIRA" for one conversation (in a thread HIRA drafts a reply from the
 * conversation and the job). The draft only fills the box; nothing is sent until the writer presses Send. */
function DraftTools({ target, onDraft }: { target: { to?: string; thread?: string }; onDraft: (draft: MessageDraft) => void }) {
  const [template, setTemplate] = useState('');
  const query = target.thread ? `thread=${target.thread}` : `to=${encodeURIComponent(target.to ?? '')}`;
  const templates = useQuery({
    queryKey: ['message-templates', query],
    queryFn: () => api<{ results: { key: string; label: string }[] }>(`/messages/templates?${query}`),
    enabled: Boolean(target.thread || target.to),
    retry: false,
  });
  const draft = useMutation({
    mutationFn: () => api<MessageDraft>('/messages/draft', { method: 'POST', body: { ...target, template } }),
    onSuccess: onDraft,
  });
  if (!templates.data) return null;
  return (
    <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
      <div className="sm:w-64">
        <SelectField label="Template" value={template} onChange={(e) => setTemplate(e.target.value)}>
          <option value="">{target.thread ? 'A reply to their last message' : 'Choose a template'}</option>
          {templates.data.results.map((t) => (
            <option key={t.key} value={t.key}>
              {t.label}
            </option>
          ))}
        </SelectField>
      </div>
      <Button variant="secondary" disabled={draft.isPending} onClick={() => draft.mutate()}>
        {draft.isPending ? 'Drafting' : 'Draft with HIRA'}
      </Button>
      {draft.isError && <ErrorNote>{errorText(draft.error)}</ErrorNote>}
    </div>
  );
}

function DraftNote({ draft }: { draft: MessageDraft | null }) {
  if (!draft) return null;
  return (
    <p className="text-xs text-muted" role="status">
      {draft.ai_generated
        ? 'Reworded by HIRA (AI generated, check before you send). Nothing is sent until you press Send.'
        : 'Draft from the template. Edit it as you like; nothing is sent until you press Send.'}
    </p>
  );
}

/** A new conversation: pick who (only people you may contact), write, send. */
export function Compose({
  fixed,
  onSent,
  onCancel,
}: {
  fixed?: { key: string; label: string };
  onSent: (thread: ThreadDetail) => void;
  onCancel?: () => void;
}) {
  const client = useQueryClient();
  const [q, setQ] = useState('');
  const [to, setTo] = useState<{ key: string; label: string } | null>(fixed ?? null);
  const [body, setBody] = useState('');
  const [draft, setDraft] = useState<MessageDraft | null>(null);
  const listId = useId();
  const people = useQuery({
    queryKey: ['message-recipients', q],
    queryFn: () => api<{ results: Recipient[] }>(`/messages/recipients?q=${encodeURIComponent(q)}`),
    enabled: !fixed && !to,
  });
  const send = useMutation({
    mutationFn: () => api<ThreadDetail>('/messages/threads', { method: 'POST', body: { to: to?.key, body } }),
    onSuccess: (thread) => {
      void client.invalidateQueries({ queryKey: ['message-threads'] });
      onSent(thread);
    },
  });
  return (
    <form
      className="flex flex-col gap-3"
      aria-label="New message"
      onSubmit={(e) => {
        e.preventDefault();
        if (to && body.trim()) send.mutate();
      }}
    >
      {to ? (
        <p className="text-sm text-ink">
          <span className="text-muted">To: </span>
          <span className="font-semibold">{to.label}</span>
          {!fixed && (
            <button type="button" className="ml-2 text-sm font-semibold text-primary-strong underline" onClick={() => setTo(null)}>
              Change
            </button>
          )}
        </p>
      ) : (
        <div>
          <TextField
            label="To"
            hint="Only people you may contact are listed."
            value={q}
            onChange={(e) => setQ(e.target.value)}
            aria-controls={listId}
            autoComplete="off"
          />
          <ul id={listId} aria-label="People you can message" className="mt-2 flex max-h-56 flex-col gap-1 overflow-y-auto">
            {(people.data?.results ?? []).map((r) => (
              <li key={r.key}>
                <button
                  type="button"
                  className="w-full rounded-xl px-3 py-2 text-left text-sm hover:bg-primary-soft focus-visible:bg-primary-soft"
                  onClick={() => setTo({ key: r.key, label: r.label })}
                >
                  <span className="font-semibold text-ink">{r.label}</span>
                  <span className="block text-xs text-muted">{r.detail}</span>
                </button>
              </li>
            ))}
            {people.data && people.data.results.length === 0 && <li className="px-3 py-2 text-sm text-muted">Nobody matches.</li>}
          </ul>
        </div>
      )}
      {to && (
        <>
          <DraftTools
            target={{ to: to.key }}
            onDraft={(d) => {
              setDraft(d);
              setBody(d.body);
            }}
          />
          <TextAreaField label="Message" value={body} onChange={(e) => setBody(e.target.value)} maxLength={5000} />
          <DraftNote draft={draft} />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={send.isPending || !body.trim()}>
              Send
            </Button>
            {onCancel && (
              <Button variant="ghost" onClick={onCancel}>
                Cancel
              </Button>
            )}
          </div>
          {send.isError && <ErrorNote>{errorText(send.error)}</ErrorNote>}
        </>
      )}
    </form>
  );
}

function MessageItem({ m }: { m: ThreadMessage }) {
  return (
    <li className={`flex flex-col ${m.mine ? 'items-end' : 'items-start'}`}>
      <div className={`max-w-[42rem] rounded-xl2 px-4 py-3 ${m.mine ? 'bg-primary-soft' : 'glass-strong'}`}>
        <p className="text-xs font-semibold text-ink-soft">
          {m.author}
          <span className="font-normal text-muted"> · {when(m.created_at)}</span>
          {m.channel === 'email' && <span className="font-normal text-muted"> · reply by email</span>}
          {m.direction === 'incoming' && m.channel !== 'email' && !m.mine && <span className="sr-only"> · incoming</span>}
          {m.channel === 'extension' && <span className="font-normal text-muted"> · from the browser extension</span>}
        </p>
        <p className="mt-1 whitespace-pre-wrap break-words text-sm text-ink">{m.body}</p>
        {m.attachments.length > 0 && (
          <ul className="mt-2 flex flex-col gap-1 text-xs" aria-label="Attachments">
            {m.attachments.map((a, i) => (
              <li key={i} className={a.accepted ? 'text-ink-soft' : 'text-muted'}>
                {a.url ? (
                  <a href={a.url} className="font-semibold text-primary-strong underline" download>
                    {a.name}
                  </a>
                ) : (
                  a.name
                )}{' '}
                ({Math.max(1, Math.round(a.size / 1024))} KB){a.accepted ? '' : `: not accepted. ${a.reason}`}
              </li>
            ))}
          </ul>
        )}
        {m.original && (
          <details className="mt-2 text-xs">
            <summary className="cursor-pointer font-semibold text-primary-strong">Show the original email</summary>
            <pre className="mt-1 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-canvas p-2 font-sans text-ink-soft">
              {m.original}
            </pre>
          </details>
        )}
      </div>
      {m.mine && <p className={`mt-1 text-xs ${STATUS_TONE[m.status]}`}>{m.status_label}</p>}
    </li>
  );
}

/** One conversation with its reply box. */
export function ThreadView({ id }: { id: string }) {
  const client = useQueryClient();
  const { user } = useAuth();
  const canDraft = Boolean(user && user.role !== 'candidate');
  const [body, setBody] = useState('');
  const [draft, setDraft] = useState<MessageDraft | null>(null);
  const thread = useQuery({ queryKey: ['message-thread', id], queryFn: () => api<ThreadDetail>(`/messages/threads/${id}`) });
  useEffect(() => {
    if (thread.data) void client.invalidateQueries({ queryKey: ['message-threads'] });
  }, [thread.data, client]);
  const reply = useMutation({
    mutationFn: () => api<ThreadDetail>(`/messages/threads/${id}`, { method: 'POST', body: { body } }),
    onSuccess: (data) => {
      client.setQueryData(['message-thread', id], data);
      void client.invalidateQueries({ queryKey: ['message-threads'] });
      setBody('');
      setDraft(null);
    },
  });
  if (thread.isPending) return <PageLoader />;
  if (!thread.data) return <ErrorNote onRetry={() => void thread.refetch()}>We could not open this conversation.</ErrorNote>;
  const t = thread.data;
  return (
    <section aria-labelledby={`thread-${t.id}`} className="flex flex-col gap-4">
      <header>
        <h2 id={`thread-${t.id}`} className="font-display text-xl font-semibold text-ink">
          {t.subject}
        </h2>
        <p className="text-sm text-muted">
          With {t.with}
          {t.reference && ` · Ref ${t.reference}`}
        </p>
        {t.audit_view && (
          <p className="mt-2 rounded-xl bg-canvas px-3 py-2 text-sm text-ink-soft" role="note">
            Audit view: you can read this conversation but you are not part of it, so you cannot reply.
          </p>
        )}
        {t.email_warning && (
          <p className="mt-2 rounded-xl bg-warning-soft px-3 py-2 text-sm text-ink" role="note">
            {t.email_warning}
          </p>
        )}
      </header>
      <ol aria-label="Messages" className="flex flex-col gap-3">
        {t.messages.map((m) => (
          <MessageItem key={m.id} m={m} />
        ))}
      </ol>
      {t.can_reply && (
        <form
          aria-label="Reply"
          className="glass rounded-xl2 flex flex-col gap-3 p-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (body.trim()) reply.mutate();
          }}
        >
          {canDraft && (
            <DraftTools
              target={{ thread: t.id }}
              onDraft={(d) => {
                setDraft(d);
                setBody(d.body);
              }}
            />
          )}
          <TextAreaField label="Your reply" value={body} onChange={(e) => setBody(e.target.value)} maxLength={5000} />
          <DraftNote draft={draft} />
          <Button type="submit" className="self-start" disabled={reply.isPending || !body.trim()}>
            Send reply
          </Button>
          {reply.isSuccess && <SuccessNote>Sent.</SuccessNote>}
          {reply.isError && <ErrorNote>{errorText(reply.error)}</ErrorNote>}
        </form>
      )}
    </section>
  );
}

/** A list of conversations; with `compact`, used on the candidate card and the employee profile. */
export function ThreadListView({ data, compact = false }: { data: ThreadList; compact?: boolean }) {
  if (data.results.length === 0) {
    return compact ? <p className="text-sm text-muted">No messages yet.</p> : <EmptyState title="No conversations yet" />;
  }
  return (
    <ul className="flex flex-col gap-2" aria-label="Conversations">
      {data.results.map((t) => (
        <li key={t.id}>
          <Link
            to={t.link}
            className="glass block rounded-xl2 px-4 py-3 hover:shadow-lift focus-visible:shadow-lift"
            aria-label={`${t.unread ? 'Unread: ' : ''}${t.subject}, with ${t.with}`}
          >
            <span className="flex items-center gap-2">
              {t.unread && <span aria-hidden="true" className="h-2 w-2 rounded-full bg-primary" />}
              <span className={`text-sm ${t.unread ? 'font-bold' : 'font-semibold'} text-ink`}>{t.with}</span>
              <span className="ml-auto text-xs text-muted">{when(t.last_message_at)}</span>
            </span>
            <span className="mt-0.5 block text-xs text-ink-soft">{t.subject}</span>
            {!compact && t.preview && (
              <span className="mt-1 block truncate text-sm text-muted">
                {t.last_from}: {t.preview}
              </span>
            )}
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** D-175: the same threads on the candidate card and the employee profile, with a way to start one. */
export function ThreadsPanel({
  filter,
  recipient,
}: {
  filter: { application?: string; employee?: string };
  recipient?: { key: string; label: string };
}) {
  const [composing, setComposing] = useState(false);
  const threads = useQuery({ queryKey: ['message-threads', filter], queryFn: () => api<ThreadList>(threadsUrl(filter)) });
  return (
    <section aria-label="Messages" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold text-ink">Messages</h3>
        {recipient && threads.data?.can_start && !composing && (
          <Button variant="secondary" className="min-h-10 px-3" onClick={() => setComposing(true)}>
            New message
          </Button>
        )}
      </div>
      {threads.isPending && <PageLoader />}
      {threads.isError && <ErrorNote onRetry={() => void threads.refetch()}>We could not load the messages.</ErrorNote>}
      {composing && recipient && <Compose fixed={recipient} onSent={() => setComposing(false)} onCancel={() => setComposing(false)} />}
      {threads.data && <ThreadListView data={threads.data} compact />}
    </section>
  );
}
