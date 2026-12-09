import manifest from '@/generated/images.json';

/**
 * The TalentPath story, a 60 second film made in code from eight complete still scenes (docs/DESIGN.md).
 * Each picture already holds the character (and HIRA where the scene needs her), so the player stacks
 * nothing on top of it: a slow pan and zoom, a glass card that pops in, a caption and a crossfade.
 * Everything that depends on a picture lives here: the card spot and the phone crop of each scene.
 * Pictures live in public/story/scene-N-name.webp (16:9, 1344 x 756); `npm run images` sizes them.
 */
export const SCENE_MS = 7500;

export interface StoryCard {
  /** A small label on top of the card, then its main line and an optional detail. */
  kicker: string;
  title: string;
  detail?: string;
  /** A short progress bar (0 to 1) drawn under the title. */
  meter?: number;
}

/**
 * Where the glass card sits: the side it hugs and its distance from the top or, with `bottom`, from the
 * bottom of the frame (above the caption), in percent. Give one of the two.
 */
export interface CardSpot {
  side: 'left' | 'right';
  top?: number;
  bottom?: number;
}

/** A point in a picture, in percent from its left and top edge. */
export type Focus = [number, number];

export interface StoryScene {
  id: string;
  /** The step bar label: the hero's milestone names where a scene matches one. */
  step: string;
  /** File name in public/story (without .webp). */
  image: string;
  /** Describes the picture for people who cannot see it. */
  alt: string;
  caption: string;
  card: StoryCard;
  /**
   * Where the card sits on a wide screen and on a phone. It goes where the picture is empty (the upper
   * right in most scenes, the upper left in scene 8), never over the character or HIRA.
   */
  cardAt: { desktop: CardSpot; mobile: CardSpot };
  /**
   * Where the caption sits on a wide screen: 'right' keeps it clear of a character at the left or centre
   * (scenes 1 to 4, 6, 7). On a phone it always spans the bottom.
   */
  captionAt: 'center' | 'right';
  /**
   * Where the picture is anchored when the frame crops it (object-position, percent). On a phone the frame
   * is tall, so only a slice of the 16:9 picture shows; `mobile` keeps the character in that slice.
   * The zoom grows from the `desktop` point.
   */
  focus: { desktop: Focus; mobile: Focus };
  /** Slow camera move: start and end scale (never below 1.04, so no edge shows) and drift (percent). */
  pan: { from: [number, number, number]; to: [number, number, number] };
}

/** Shown when a picture is missing: a teal gradient (the cards and captions still play over it). */
export const FALLBACK_GRADIENT = 'linear-gradient(135deg, #0f3d4a 0%, #14707a 55%, #2fa3a0 100%)';

export const SCENES: StoryScene[] = [
  {
    id: 'discover',
    step: 'Register',
    image: 'scene-1-discover',
    alt: 'A young candidate at a desk in a cosy evening room, browsing job matches on a laptop.',
    caption: 'You find a role that fits you and create your account once, with your resume.',
    card: { kicker: 'Jobs that fit you', title: 'Backend Engineer, Hyderabad', detail: 'Python, Django, PostgreSQL' },
    // On a phone the face fills the upper half, so the card sits low, over the desk, above the caption.
    captionAt: 'right',
    cardAt: { desktop: { side: 'right', top: 4 }, mobile: { side: 'right', bottom: 24 } },
    focus: { desktop: [45, 40], mobile: [33, 50] },
    pan: { from: [1.05, 0, 0], to: [1.1, -1, 0.5] },
  },
  {
    id: 'apply',
    step: 'Apply',
    image: 'scene-2-apply',
    alt: 'The candidate applies on the laptop while HIRA, a small glowing gem, floats beside the window.',
    caption: 'You apply in about three minutes, with the form or by chatting with HIRA.',
    card: { kicker: 'Your fit', title: '86, Strong', detail: 'Every score comes with its reasons', meter: 0.86 },
    // HIRA floats at about 85% across, 30% down: the card stays above her.
    captionAt: 'right',
    cardAt: { desktop: { side: 'right', top: 2 }, mobile: { side: 'right', bottom: 24 } },
    focus: { desktop: [45, 40], mobile: [33, 50] },
    pan: { from: [1.1, 1, 0], to: [1.05, -0.5, 0.5] },
  },
  {
    id: 'assignment',
    step: 'Assignment',
    image: 'scene-3-assignment',
    alt: 'The candidate rests a hand on their chin, thinking through a timed assignment shown on the laptop.',
    caption: 'You take a timed assignment from a single-use link. Clear rules score it, not a mood.',
    card: { kicker: 'Assignment', title: '38:12 left', detail: '12 of 20 answered', meter: 0.6 },
    captionAt: 'right',
    cardAt: { desktop: { side: 'right', top: 4 }, mobile: { side: 'right', bottom: 24 } },
    focus: { desktop: [45, 40], mobile: [33, 50] },
    pan: { from: [1.05, 0, 0], to: [1.1, 0.5, -0.5] },
  },
  {
    id: 'interview',
    step: 'Technical interview',
    image: 'scene-4-interview',
    alt: 'The candidate talks with a panel on a wall screen in a bright meeting room.',
    caption: 'You pick a time that suits you. HIRA books the panel, and they score with one rubric.',
    card: { kicker: 'Interview booked', title: 'Tuesday, 11:00 IST', detail: 'Calendar invite sent' },
    // The wall screen is at the upper right and the candidate at the centre: the empty wall is on the left.
    captionAt: 'right',
    cardAt: { desktop: { side: 'left', top: 4 }, mobile: { side: 'right', top: 3 } },
    focus: { desktop: [50, 45], mobile: [42, 50] },
    pan: { from: [1.1, -1, 0], to: [1.05, 0.5, 0] },
  },
  {
    id: 'offer',
    step: 'Offer',
    image: 'scene-5-offer',
    alt: 'The candidate shakes hands with an HR manager in a sunlit office as the offer is made.',
    caption: 'After the HR round you read your offer online, ask questions, then accept it.',
    card: { kicker: 'Offer', title: 'Accepted', detail: 'Approved by the manager and HR' },
    // The manager's head is at the upper right of the centre: the card goes over the left corner.
    captionAt: 'center',
    cardAt: { desktop: { side: 'left', top: 4 }, mobile: { side: 'right', top: 3 } },
    focus: { desktop: [50, 40], mobile: [40, 50] },
    pan: { from: [1.05, 0, 0], to: [1.1, -0.5, 0.5] },
  },
  {
    id: 'onboarding',
    step: 'Onboarding',
    image: 'scene-6-onboarding',
    alt: 'The candidate uploads joining documents on a laptop while HIRA sits on the desk beside a stack of folders.',
    caption: 'You upload your joining documents. They are encrypted, and only HR reviews them.',
    card: { kicker: 'Joining documents', title: '5 of 6 approved', detail: 'One to upload after you join', meter: 5 / 6 },
    captionAt: 'right',
    cardAt: { desktop: { side: 'right', top: 4 }, mobile: { side: 'right', bottom: 24 } },
    focus: { desktop: [45, 45], mobile: [33, 50] },
    pan: { from: [1.1, 0.5, -0.5], to: [1.05, -0.5, 0] },
  },
  {
    id: 'first-day',
    step: 'Employee',
    image: 'scene-7-first-day',
    alt: 'On the first day the new employee walks through a bright office lobby wearing an ID badge.',
    caption: 'Day one: your employee ID, a buddy, your first week planned, then attendance and payslips.',
    card: { kicker: 'Welcome', title: 'Employee ID LW1042', detail: 'Buddy: Ananya, first week ready' },
    captionAt: 'right',
    cardAt: { desktop: { side: 'right', top: 4 }, mobile: { side: 'right', top: 3 } },
    focus: { desktop: [40, 50], mobile: [47, 50] },
    pan: { from: [1.05, 0, 0], to: [1.1, -1, 0] },
  },
  {
    id: 'peak',
    step: 'Career peak',
    image: 'scene-8-peak',
    alt: 'The candidate stands on a floating mountain peak above the clouds, raising an arm beside a green flag.',
    caption: 'From your first application to your first payslip, every step was clear, fair and yours.',
    card: { kicker: 'First payslip', title: 'Ready to read', detail: 'With the days behind every rupee' },
    // The climber is at the upper right: the sky at the upper left is empty.
    captionAt: 'center',
    cardAt: { desktop: { side: 'left', top: 5 }, mobile: { side: 'left', top: 3 } },
    focus: { desktop: [65, 35], mobile: [67, 40] },
    pan: { from: [1.1, 0, 0.5], to: [1.04, 0, 0] },
  },
];

export const STORY_SECONDS = Math.round((SCENES.length * SCENE_MS) / 1000);

interface Entry {
  src: string;
  width: number;
  height: number;
  variants: { w: number; src: string }[];
}
const story = (manifest as unknown as { story?: Record<string, Entry> }).story ?? {};

export interface StorySources {
  src: string;
  srcSet?: string;
}

function sources(entry: Entry | undefined, original: string): StorySources {
  if (!entry || !entry.variants.length) return { src: original };
  const sorted = [...entry.variants].sort((a, b) => a.w - b.w);
  return { src: sorted[sorted.length - 1].src, srcSet: sorted.map((v) => `${v.src} ${v.w}w`).join(', ') };
}

/** A scene photo's sized copies, or the original file. */
export function sceneSources(name: string): StorySources {
  return sources(story[name], `/story/${name}.webp`);
}

/** Browsers fetch these ahead of time: the current and the next scene (the rest load when needed). */
export function preloadScene(index: number) {
  const scene = SCENES[index];
  if (!scene || typeof Image === 'undefined') return;
  const s = sceneSources(scene.image);
  const img = new Image();
  if (s.srcSet) img.srcset = s.srcSet;
  img.src = s.src;
}

/** Open the full-screen story from anywhere (home hero, For recruiters, the visitor tour). */
export const STORY_OPEN_EVENT = 'tp-story:open';
export function openStory() {
  window.dispatchEvent(new Event(STORY_OPEN_EVENT));
}
