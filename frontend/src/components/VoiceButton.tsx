import { useEffect, useId, useRef, useState, type RefObject } from 'react';
import { insertAt, recogniserClass, VOICE_LANGUAGES, VOICE_NOTE, VOICE_UNSUPPORTED, voiceError, type Recogniser } from '@/lib/speech';
import { Icon } from './Icon';

/**
 * D-184: tap to start, tap to stop. Interim words appear at the cursor as they are heard and stay
 * editable; only text is kept (never audio). Where the browser has no speech recognition the button is
 * not shown: a small note with a tooltip says why.
 */
export function VoiceButton({
  target,
  value,
  onChange,
  compact = false,
}: {
  target: RefObject<HTMLTextAreaElement | HTMLInputElement | null>;
  value: string;
  onChange: (next: string) => void;
  compact?: boolean;
}) {
  const Recognition = recogniserClass();
  const [listening, setListening] = useState(false);
  const [lang, setLang] = useState<string>(() => {
    try {
      return window.localStorage.getItem('tp-voice-lang') || 'en-IN';
    } catch {
      return 'en-IN';
    }
  });
  const [error, setError] = useState('');
  const recogniser = useRef<Recogniser | null>(null);
  const parts = useRef({ before: '', after: '', committed: '' });
  const latest = useRef(value);
  latest.current = value;
  const id = useId();
  useEffect(() => () => recogniser.current?.stop(), []);

  if (!Recognition) {
    return (
      <span className="inline-flex items-center gap-1 text-xs text-muted" title={VOICE_UNSUPPORTED} data-testid="voice-unsupported">
        <Icon name="mic" className="h-4 w-4 opacity-40" />
        <span className="sr-only">{VOICE_UNSUPPORTED}</span>
      </span>
    );
  }

  const stop = () => recogniser.current?.stop();
  const start = () => {
    setError('');
    const el = target.current;
    const current = latest.current;
    const at = el && typeof el.selectionStart === 'number' ? el.selectionStart : current.length;
    parts.current = { before: current.slice(0, at), after: current.slice(at), committed: '' };
    const r = new Recognition();
    r.lang = lang;
    r.interimResults = true;
    r.continuous = true;
    r.onresult = (event) => {
      let interim = '';
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        const said = result[0]?.transcript ?? '';
        if (result.isFinal) parts.current.committed = `${parts.current.committed} ${said}`.trim();
        else interim += said;
      }
      const { before, after, committed } = parts.current;
      onChange(insertAt(before, `${committed} ${interim}`, after));
    };
    r.onerror = (event) => setError(voiceError(event.error));
    r.onend = () => {
      setListening(false);
      const { before, after, committed } = parts.current;
      if (committed) onChange(insertAt(before, committed, after));
      target.current?.focus();
    };
    recogniser.current = r;
    setListening(true);
    r.start();
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <button
        type="button"
        aria-pressed={listening}
        aria-describedby={`${id}-note`}
        onClick={listening ? stop : start}
        className={`inline-flex min-h-10 items-center gap-1.5 rounded-xl border px-3 text-sm font-semibold ${
          listening ? 'border-danger bg-danger-soft text-danger' : 'border-ink/15 bg-white/70 text-ink hover:bg-primary-soft'
        }`}
      >
        <Icon name="mic" className="h-4 w-4" />
        {listening ? 'Stop' : compact ? <span className="sr-only">Voice typing</span> : 'Voice'}
        <span className="sr-only">{listening ? ' voice typing' : ''}</span>
      </button>
      {!compact && (
        <label className="sr-only" htmlFor={`${id}-lang`}>
          Voice typing language
        </label>
      )}
      {!compact && (
        <select
          id={`${id}-lang`}
          value={lang}
          disabled={listening}
          onChange={(e) => {
            setLang(e.target.value);
            try {
              window.localStorage.setItem('tp-voice-lang', e.target.value);
            } catch {
              // not remembered; still used now
            }
          }}
          className="min-h-10 rounded-xl border border-ink/15 bg-white/70 px-2 text-sm"
        >
          {VOICE_LANGUAGES.map((l) => (
            <option key={l.code} value={l.code}>
              {l.label}
            </option>
          ))}
        </select>
      )}
      {listening && (
        <span role="status" className="inline-flex items-center gap-1.5 text-sm font-semibold text-danger">
          <span aria-hidden="true" className="h-2 w-2 rounded-full bg-danger motion-safe:animate-pulse" />
          Listening...
        </span>
      )}
      <span id={`${id}-note`} className={listening ? 'w-full text-xs text-muted' : 'sr-only'}>
        {VOICE_NOTE}
      </span>
      {error && (
        <span role="alert" className="w-full text-xs text-danger">
          {error}
        </span>
      )}
    </div>
  );
}
