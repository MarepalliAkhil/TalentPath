import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { useAuth } from '@/auth/AuthContext';
import { api } from '@/lib/api';
import { assistant } from '@/lib/brand';
import { readSetting, writeSetting } from '@/lib/interviews';
import type { HiraBriefing as Briefing } from '@/lib/types';
import {
  availableVoices,
  englishVoices,
  pauseSpeech,
  pickVoice,
  readVoice,
  resumeSpeech,
  saveVoice,
  speakText,
  stopSpeech,
} from '@/lib/voice';
import { Dialog } from './Dialog';
import { HiraAvatar } from './HiraAvatar';
import { Icon } from './Icon';
import { Button, buttonClass } from './ui';

const MUTE_KEY = 'hira-voice-muted';

function sessionKey(userId: string) {
  return `hira-briefing-shown:${userId}`;
}

function alreadyShown(userId: string): boolean {
  try {
    return window.sessionStorage.getItem(sessionKey(userId)) === '1';
  } catch {
    return false;
  }
}

function markShown(userId: string) {
  try {
    window.sessionStorage.setItem(sessionKey(userId), '1');
  } catch {
    /* ignore */
  }
}

const COUNT_LABELS: Record<string, string> = {
  interview_scheduled: 'Interviews scheduled',
  reschedule_handled: 'Reschedules handled',
  interviewer_replaced: 'Interviewers replaced',
  scorecard_chased: 'Scorecards chased',
  reminder_sent: 'Reminders sent',
};

const ELIGIBLE = ['recruiter', 'hr', 'manager'];

/** HIRA's voice controls: Play, Pause, Mute and a voice picker (female voices first, saved per user). */
function VoiceControls({ text, userId }: { text: string; userId: string }) {
  const [muted, setMuted] = useState(() => readSetting(MUTE_KEY) === '1');
  const [state, setState] = useState<'idle' | 'speaking' | 'paused'>('idle');
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>(() => availableVoices());
  const [chosen, setChosen] = useState<string | null>(() => readVoice(userId));

  useEffect(() => {
    const synth = typeof window !== 'undefined' && 'speechSynthesis' in window ? window.speechSynthesis : null;
    if (!synth || typeof synth.addEventListener !== 'function') return;
    const update = () => setVoices(availableVoices());
    synth.addEventListener('voiceschanged', update);
    return () => synth.removeEventListener('voiceschanged', update);
  }, []);
  useEffect(() => () => stopSpeech(), []);

  const english = englishVoices(voices);
  const { voice } = pickVoice(voices, chosen);

  const play = () => {
    if (state === 'paused') {
      resumeSpeech();
      setState('speaking');
      return;
    }
    if (speakText(text, voice, () => setState('idle'))) setState('speaking');
  };
  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    writeSetting(MUTE_KEY, next ? '1' : '0');
    if (next) {
      stopSpeech();
      setState('idle');
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        variant="secondary"
        onClick={play}
        disabled={muted || state === 'speaking'}
        aria-label={state === 'paused' ? 'Resume spoken briefing' : 'Play spoken briefing'}
      >
        <Icon name="play" className="h-4 w-4" /> {state === 'paused' ? 'Resume' : 'Play'}
      </Button>
      <Button
        variant="ghost"
        onClick={() => {
          pauseSpeech();
          setState('paused');
        }}
        disabled={muted || state !== 'speaking'}
      >
        Pause
      </Button>
      <Button variant="ghost" onClick={toggleMute} aria-pressed={muted}>
        <Icon name={muted ? 'volumeOff' : 'volume'} className="h-4 w-4" /> {muted ? 'Voice muted' : 'Mute voice'}
      </Button>
      {english.length > 1 && (
        <label className="flex items-center gap-2 text-sm text-ink-soft">
          <span>Her voice</span>
          <select
            className="min-h-11 rounded-lg border border-ink/15 bg-white px-2 text-sm"
            value={voice?.name ?? ''}
            onChange={(e) => {
              setChosen(e.target.value);
              saveVoice(userId, e.target.value);
            }}
          >
            {english.map((v) => (
              <option key={`${v.name}-${v.lang}`} value={v.name}>
                {v.name} ({v.lang})
              </option>
            ))}
          </select>
        </label>
      )}
    </div>
  );
}

/** HIRA's briefing at login for recruiters, HR and managers: once per browser session (Prompt 3). */
export function HiraBriefing() {
  const { user } = useAuth();
  const eligible = !!user && ELIGIBLE.includes(user.role);
  const [open, setOpen] = useState(() => eligible && !!user && !alreadyShown(user.id));
  const briefing = useQuery({
    queryKey: ['hira-briefing'],
    queryFn: () => api<Briefing>('/hira/briefing'),
    enabled: open,
    staleTime: Infinity,
  });
  const seen = useMutation({ mutationFn: () => api('/hira/briefing', { method: 'POST' }) });

  useEffect(() => {
    if (open && user) markShown(user.id);
  }, [open, user]);

  if (!eligible || !open || !briefing.data || !user) return null;
  const data = briefing.data;

  const close = () => {
    setOpen(false);
    seen.mutate();
    stopSpeech();
  };
  const counts = Object.entries(COUNT_LABELS).filter(([key]) => (data.counts[key] ?? 0) > 0);
  const report = data.report;

  return (
    <Dialog title={`${assistant.name} briefing`} description={assistant.display} onClose={close}>
      <div className="flex items-start gap-4">
        <HiraAvatar pose={data.needs_you_count ? 'attention' : 'report'} size={72} float priority />
        <p className="text-ink" data-testid="hira-message">
          {data.message}
        </p>
      </div>
      {report && (
        <section className="mt-4" aria-labelledby="hira-report-heading">
          <h3 id="hira-report-heading" className="text-sm font-semibold text-ink">
            {report.title}
          </h3>
          <dl className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
            {report.items.map((item) => (
              <div key={item.key} className="rounded-xl bg-canvas p-3">
                <dt className="text-xs text-muted">{item.label}</dt>
                <dd className="font-display text-xl font-semibold text-ink">
                  {item.link && item.count > 0 ? (
                    <Link to={item.link} onClick={close} className="underline decoration-ink/20 underline-offset-4">
                      {item.count}
                      <span className="sr-only"> {item.label.toLowerCase()}: open</span>
                    </Link>
                  ) : (
                    item.count
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {counts.length > 0 && (
        <dl className="mt-4 grid grid-cols-2 gap-2" aria-label="What HIRA did while you were away">
          {counts.map(([key, label]) => (
            <div key={key} className="rounded-xl bg-canvas p-3">
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="font-display text-xl font-semibold text-ink">{data.counts[key]}</dd>
            </div>
          ))}
        </dl>
      )}
      {data.needs_you.length > 0 && (
        <section className="mt-4" aria-labelledby="needs-you-heading">
          <h3 id="needs-you-heading" className="text-sm font-semibold uppercase tracking-wide text-accent">
            Needs you
          </h3>
          <ul className="mt-2 space-y-2">
            {data.needs_you.map((item) => (
              <li key={item.id} className="rounded-xl border border-accent/30 bg-accent-soft/60 p-3 text-sm">
                <p className="font-semibold text-ink">{item.label}</p>
                {item.round && <p className="text-ink-soft">{item.round}</p>}
                {item.link && (
                  <Link to={item.link} onClick={close} className="font-semibold text-primary-strong underline">
                    Open
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="mt-5 flex flex-col gap-3">
        <div className="flex flex-wrap gap-2">
          {user.role === 'manager' ? (
            <>
              <Link to="/worktime" onClick={close} className={buttonClass('primary')}>
                Open team work time
              </Link>
              <Link to="/payroll" onClick={close} className={buttonClass('secondary')}>
                Open payroll
              </Link>
            </>
          ) : (
            <Link to="/hira" onClick={close} className={buttonClass('primary')}>
              Open HIRA activity
            </Link>
          )}
        </div>
        <VoiceControls text={data.spoken} userId={user.id} />
        <p className="text-xs text-muted">She reads counts only, never names. The full text is above.</p>
      </div>
    </Dialog>
  );
}
