import { forwardRef, useId, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Button, ErrorNote, SelectField } from '@/components/ui';
import { api } from '@/lib/api';
import { FILL_RE, gaps, type MessageDraft } from '@/lib/messages';
import { useTranslation } from '@/lib/translation';
import { errorText } from '@/lib/pipeline';
import { VoiceButton } from '../VoiceButton';

export type DraftTarget = { to?: string; thread?: string };

/** The parts of a text, with each "[confirm ...]" gap marked (for the highlight behind the box). */
function marked(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(new RegExp(FILL_RE.source, 'g'))) {
    const at = match.index ?? 0;
    out.push(text.slice(last, at));
    out.push(
      <mark key={at} className="rounded bg-warning-soft text-transparent ring-1 ring-warning">
        {match[0]}
      </mark>,
    );
    last = at + match[0].length;
  }
  out.push(text.slice(last));
  // A trailing newline needs a character after it, or the highlight drifts by a line.
  out.push('\u200b');
  return out;
}

/**
 * D-183: a message box whose "[confirm ...]" gaps are highlighted behind the text (the box itself stays an
 * ordinary, accessible textarea). The gaps are also listed under the box.
 */
export const PlaceholderTextarea = forwardRef<
  HTMLTextAreaElement,
  { label: string; value: string; onChange: (value: string) => void; maxLength?: number }
>(function PlaceholderTextarea({ label, value, onChange, maxLength = 5000 }, ref) {
  const id = useId();
  const backdrop = useRef<HTMLDivElement>(null);
  const missing = gaps(value);
  const shared = 'whitespace-pre-wrap break-words px-3 py-2 text-sm leading-6';
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-semibold text-ink">
        {label}
      </label>
      <div className="relative">
        <div
          ref={backdrop}
          aria-hidden="true"
          className={`${shared} pointer-events-none absolute inset-0 overflow-hidden text-transparent`}
        >
          {marked(value)}
        </div>
        <textarea
          ref={ref}
          id={id}
          value={value}
          maxLength={maxLength}
          aria-describedby={missing.length ? `${id}-gaps` : undefined}
          onChange={(e) => onChange(e.target.value)}
          onScroll={(e) => {
            if (backdrop.current) backdrop.current.scrollTop = e.currentTarget.scrollTop;
          }}
          className={`${shared} relative min-h-36 w-full rounded-xl border border-ink/15 bg-transparent text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30`}
        />
      </div>
      {missing.length > 0 && (
        <p id={`${id}-gaps`} className="text-xs text-ink" data-testid="draft-gaps">
          <span className="font-semibold">Fill these in before you send: </span>
          {missing.map((g) => (
            <mark key={g} className="mr-1 rounded bg-warning-soft px-1 text-ink ring-1 ring-warning">
              {g}
            </mark>
          ))}
        </p>
      )}
    </div>
  );
});

/** D-175, D-183: templates and "Draft with HIRA" for one conversation. The draft only fills the box. */
function DraftTools({ target, onDraft }: { target: DraftTarget; onDraft: (draft: MessageDraft) => void }) {
  const [template, setTemplate] = useState('');
  const query = target.thread ? `thread=${target.thread}` : `to=${encodeURIComponent(target.to ?? '')}`;
  const templates = useQuery({
    queryKey: ['message-templates', query],
    queryFn: () => api<{ results: { key: string; label: string; purpose?: string }[] }>(`/messages/templates?${query}`),
    enabled: Boolean(target.thread || target.to),
    retry: false,
  });
  const draft = useMutation({
    mutationFn: () => api<MessageDraft>('/messages/draft', { method: 'POST', body: { ...target, template } }),
    onSuccess: onDraft,
  });
  if (!templates.data) return null;
  const chosen = templates.data.results.find((t) => t.key === template);
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div className="sm:w-72">
          <SelectField label="Template" value={template} onChange={(e) => setTemplate(e.target.value)}>
            <option value="">{target.thread ? 'HIRA picks: reply to their last message' : 'HIRA picks for this stage'}</option>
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
      </div>
      {chosen?.purpose && <p className="text-xs text-muted">{chosen.purpose}</p>}
      {draft.isError && <ErrorNote>{errorText(draft.error)}</ErrorNote>}
    </div>
  );
}

const STYLES = [
  { key: 'shorter', label: 'Shorter' },
  { key: 'formal', label: 'More formal' },
  { key: 'friendly', label: 'Friendlier' },
] as const;

/** D-183: quick rewrites of the box's text. The writer still edits and presses Send. */
function RewriteTools({ target, text, onRewrite }: { target: DraftTarget; text: string; onRewrite: (draft: MessageDraft) => void }) {
  const rewrite = useMutation({
    mutationFn: (style: string) => api<MessageDraft>('/messages/rewrite', { method: 'POST', body: { ...target, text, style } }),
    onSuccess: onRewrite,
  });
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Quick rewrites">
      {STYLES.map((s) => (
        <button
          key={s.key}
          type="button"
          disabled={!text.trim() || rewrite.isPending}
          onClick={() => rewrite.mutate(s.key)}
          className="min-h-10 rounded-xl border border-ink/15 bg-white/70 px-3 text-sm font-semibold text-ink hover:bg-primary-soft disabled:opacity-50"
        >
          {s.label}
        </button>
      ))}
      {rewrite.isError && <ErrorNote>{errorText(rewrite.error)}</ErrorNote>}
    </div>
  );
}

/**
 * D-185: translate the draft (English, Hindi, Telugu), side by side, then choose what to send: the original,
 * the translation, or both (original first). Hidden with a tooltip when the AI provider is off.
 */
function TranslateTools({ target, text, onUse }: { target: DraftTarget; text: string; onUse: (next: string) => void }) {
  const info = useTranslation();
  const [lang, setLang] = useState<'en' | 'hi' | 'te'>('hi');
  const [result, setResult] = useState<{ original: string; text: string; language: string } | null>(null);
  const translate = useMutation({
    mutationFn: () =>
      api<{ text: string; language: string }>('/messages/translate', { method: 'POST', body: { ...target, text, target: lang } }),
    onSuccess: (data) => setResult({ original: text, text: data.text, language: data.language }),
  });
  if (!info.data) return null;
  if (!info.data.available) {
    return (
      <span className="text-xs text-muted" title={info.data.reason} data-testid="translate-unavailable">
        <span aria-hidden="true">Translate</span>
        <span className="sr-only">{info.data.reason}</span>
      </span>
    );
  }
  return (
    <div className="flex w-full flex-col gap-2">
      <div className="flex flex-wrap items-end gap-2">
        <label className="sr-only" htmlFor="translate-to">
          Translate to
        </label>
        <select
          id="translate-to"
          value={lang}
          onChange={(e) => setLang(e.target.value as 'en' | 'hi' | 'te')}
          className="min-h-10 rounded-xl border border-ink/15 bg-white/70 px-2 text-sm"
        >
          {info.data.languages.map((l) => (
            <option key={l.code} value={l.code}>
              {l.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={!text.trim() || translate.isPending}
          onClick={() => translate.mutate()}
          className="min-h-10 rounded-xl border border-ink/15 bg-white/70 px-3 text-sm font-semibold text-ink hover:bg-primary-soft disabled:opacity-50"
        >
          {translate.isPending ? 'Translating' : 'Translate'}
        </button>
      </div>
      {translate.isError && <ErrorNote>{errorText(translate.error)}</ErrorNote>}
      {result && (
        <div className="glass-strong rounded-xl2 p-3" data-testid="translation">
          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <p className="text-xs font-semibold text-muted">Original</p>
              <p className="mt-1 whitespace-pre-wrap break-words text-sm text-ink">{result.original}</p>
            </div>
            <div>
              <p className="text-xs font-semibold text-muted">{result.language} (AI translation, check it)</p>
              <p className="mt-1 whitespace-pre-wrap break-words text-sm text-ink" lang={lang}>
                {result.text}
              </p>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="secondary" onClick={() => (onUse(result.text), setResult(null))}>
              Send the translation
            </Button>
            <Button variant="secondary" onClick={() => (onUse(`${result.original}\n\n${result.text}`), setResult(null))}>
              Send both (original first)
            </Button>
            <Button variant="ghost" onClick={() => setResult(null)}>
              Keep the original
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}

function DraftNote({ draft }: { draft: MessageDraft | null }) {
  if (!draft) return null;
  return (
    <p className="text-xs text-muted" role="status">
      {draft.ai_generated
        ? 'Written by HIRA from this conversation (AI generated, check before you send). Nothing is sent until you press Send.'
        : 'Draft from the template and this conversation. Edit it as you like; nothing is sent until you press Send.'}
    </p>
  );
}

/**
 * D-183 to D-185: the message box used everywhere (new message and replies): HIRA drafts and templates, quick
 * rewrites, voice typing and translation for staff; voice typing for everyone. Nothing is ever sent by itself.
 */
export function Composer({
  label,
  value,
  onChange,
  target,
  staff,
  onSubject,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  target: DraftTarget;
  staff: boolean;
  onSubject?: (subject: string) => void;
}) {
  const box = useRef<HTMLTextAreaElement>(null);
  const [draft, setDraft] = useState<MessageDraft | null>(null);
  const use = (d: MessageDraft) => {
    setDraft(d);
    onChange(d.body);
    if (d.subject) onSubject?.(d.subject);
    box.current?.focus();
  };
  return (
    <div className="flex flex-col gap-3">
      {staff && <DraftTools target={target} onDraft={use} />}
      <PlaceholderTextarea ref={box} label={label} value={value} onChange={onChange} />
      <DraftNote draft={draft} />
      <div className="flex flex-wrap items-center gap-2">
        <VoiceButton target={box} value={value} onChange={onChange} />
        {staff && <RewriteTools target={target} text={value} onRewrite={use} />}
      </div>
      {staff && <TranslateTools target={target} text={value} onUse={onChange} />}
    </div>
  );
}
