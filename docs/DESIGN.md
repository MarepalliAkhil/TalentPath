# Design system (Prompt 13: midnight teal, pearl glass, neon lime)

TalentPath uses floating pearl-white frosted glass over real background photos, a climbing hero on the home
page and short, tasteful motion. It is a look only: behaviour, APIs, permissions, data, emails and AI logic did
not change (DECISIONS D-108 to D-112, D-151 to D-154). Prompt 13 supersedes every earlier design instruction.

## Brand palette and contrast rules

| Name | Hex | Used for |
| --- | --- | --- |
| Deep Midnight Teal | `#0B3048` | headings and text (`ink`, `primary-strong`, `midnight`), dark surfaces, the text on lime |
| Soft Pearl | `#F2F0E9` | light backgrounds (`canvas`, the page base, the photo scrim) and the tint of the glass |
| Neon Lime | `#B9F12F` | primary buttons, the active menu bar, progress fills, reached milestones, highlights (`lime`) |

Supporting shades (all in `shared/brand.json`): link teal `primary` `#0E5270`, `ink-soft` `#1F4560`, `muted`
`#45596A`, `primary-soft` (a lime tint, `#E8F7C4`, with midnight text), and the status colours.

- **Lime is never text on pearl or white.** Lime buttons and chips always carry midnight-teal text (10.2:1).
  Words are "highlighted" with a lime band behind midnight text (`.lime-mark`), never coloured lime.
- In dark mode the link colour (`primary`) becomes lime on teal glass (8:1 or more), which is allowed.
- Thin lime fills (progress bars, the active menu bar) get a faint midnight ring, so they stay visible on
  white glass; the information is always in text as well.
- Every text colour keeps 4.5:1 even over a black (light mode) or white (dark mode) photo pixel, measured
  through the scrim and the glass (numbers below). Busy photos get a soft scrim behind text (the hero has its
  own, on the text side).
- The emails, offer letter and payslip PDFs read the same `brand.json` (white text on `primary`), so they
  follow the palette with no code change.

## Where the tokens live

| What | File |
| --- | --- |
| Colours, fonts, radii, shadows, keyframes | `frontend/tailwind.config.ts` (brand colours from `shared/brand.json`) |
| Dark-mode values, photo text colours, glass levels, fallbacks, scrim | `frontend/src/index.css` |
| Theme, "Reduce transparency", "Reduce motion" | `frontend/src/lib/appearance.ts` (Profile > Appearance) |
| Background per page, image sizes | `frontend/src/lib/background-routes.json`, `frontend/src/lib/images.ts`, `frontend/src/generated/images.json` |
| All animation | `frontend/src/components/motion.tsx` (framer-motion) and the CSS classes below |

### Colours

Every colour is a CSS variable, so one class works in light mode, dark mode and on a photo:

- `--t-<name>` is the theme value: `shared/brand.json` in light mode, the `.dark` block in `index.css` in dark mode.
- `--c-<name>` is what the utilities (`text-ink`, `bg-primary`, …) read. It equals the theme value, except
  inside `.on-photo` (the main area), where text colours switch to light ones (`--p-*`). Anything with its own
  surface (glass, inputs, buttons, tables, badges, dialogs, menus, `.field`) switches back to the theme.
- `.on-photo` and every surface also set the text `color` itself, so text without a colour class follows its
  context too. A table placed straight on a photo gets its own strong-glass surface.
- `white` is the surface colour (white, or deep teal in dark mode); `snow` is always white; `night` (`#061824`)
  dims the page behind dialogs; `midnight`, `pearl` and `lime` never change between modes.
- Orange `accent` still marks "needs you"; success, danger and warning keep soft backgrounds. Status badges
  always carry text, never colour alone.

### Typography and spacing

- Inter (body) and Plus Jakarta Sans (headings), the Google Fonts self-hosted through `@fontsource-variable`
  (no request to Google, the CSP stays `font-src 'self'`).
- Body 15 px on phones, 16 px from 640 px; headings 20 to 48 px; the 8 px spacing grid of Tailwind.
- Corners: 20 px for cards and panels (`rounded-xl2`), 12 px for buttons and inputs.

## Glass levels (pearl-white frosted glass, Prompt 13)

| Level | Class | Light | Dark | Used for |
| --- | --- | --- | --- | --- |
| Subtle | `glass-subtle` | pearl-white 55 % | teal 50 % | small pills on photos, the hero step list |
| Standard | `glass` | pearl-white 62 % | teal 60 % | cards, KPI tiles, columns, job cards |
| Strong | `glass-strong` (also any `.glass` holding a table or a form, and dialogs) | pearl-white 72 % | teal 74 % | forms, tables, dialogs, menus, the tour card, the HIRA chat, Apply with HIRA, the hero search and feature bar |
| Panel | `glass-panel`, `sidebar` | as standard, 20 px corners | as standard | the floating sidebar and top bar (inset 12 px from the viewport), the public header and footer |
| Bright | `glass-pill`, `icon-btn`, `field-glass`, `.nav-item[aria-current]`, `.hira-launcher` | white 85 % | slate 20 % | secondary buttons, round icon buttons, inputs, the active menu item (with a lime accent bar), the round HIRA button |

Pearl-white is `rgb(251 250 246)`; dark glass is teal `rgb(8 36 53)`. All levels: `backdrop-filter: blur(20px)
saturate(180%)` (14 px on phones), a 1 px white rim at 60 % (slate 22 % in dark mode), a large soft shadow and
20 px corners. Glass inside glass is not blurred again; it gets its own tint (`--g-nested`).

Buttons: **primary** is lime with midnight text and a soft lime glow on hover (`shadow-glow-lime`);
**secondary** is white glass with a rim; **icon buttons** are round white glass; the **active sidebar item** is
a brighter glass pill with a lime bar. The sidebar collapses to icons on desktop and is a glass drawer on phones.

**Contrast.** Light mode puts a pearl scrim (74 %) over the photo, so text straight on the photo is midnight
teal (`--p-*` tokens), and the page base behind the photo is pearl. Dark mode keeps a teal scrim (70 %) with
light text. Worst case (a black photo pixel in light mode, white in dark mode), measured through scrim and glass:
on the photo, ink 6.4:1, ink-soft 5.6:1, links 5.2:1, accent 4.6:1; on subtle glass, muted 5.2:1, links 6.1:1,
accent 4.6:1, success 4.6:1, danger 4.7:1; in dark mode on subtle glass, muted 5.7:1, lime 8.1:1, danger
4.8:1. axe measures glass against the pearl page base (`e2e/allPages.spec.ts`, `e2e/design.spec.ts`).

### Fallbacks

- No `backdrop-filter` support: every glass level, panel, pill and field becomes a solid surface (`@supports not (...)`).
- "Reduce transparency" in Profile, or the OS setting `prefers-reduced-transparency`: the `solid` class on
  `<html>` makes every surface solid, same layout.
- A missing photo: the teal gradient of `.backdrop` shows instead; a missing hero layer falls back to
  `hero-full.webp`, then to the hero's teal gradient; a missing HIRA file falls back to `hira.webp`, then to
  the "HI" initials avatar; a missing department photo leaves a teal card. Never a broken image.

## Animation rules

- framer-motion (pinned exact version) for: page transitions (fade and 8 px slide, the page is not remounted)
  at the same moment as the background crossfade, cards and sections revealed as they enter the viewport
  (staggered 50 ms), KPI numbers counting up the first time they are seen, charts mounted (so they draw in) the
  first time they are seen, modals scaling in over a dimmed backdrop, the hero climber and its parallax, and a
  short lime confetti burst when someone becomes an employee (HR's Complete onboarding, the employee's first
  welcome page).
- CSS for: hover lift and glow on cards and buttons, button press feedback, skeleton shimmer, toast slide-in,
  the sidebar sliding when it collapses, the mountain's slow bob, the pulse on reached milestones, the summit
  sparkle, and HIRA floating gently in her popups.
- Transform and opacity only, 150 to 400 ms (the climb, the bob, the float and the shimmer are slow loops or
  one-offs). Nothing large and blurred moves continuously (the clouds are static gradients). Space is reserved
  for content that appears later, so nothing shifts.
- Reduced motion (Profile → Reduce motion or the OS setting, the `still` class on `<html>`): everything renders
  in its final state at once, with simple fades only where a fade is the state change. Tests run this way;
  `npm run screenshots` turns motion on.

## Motion catalogue (UI Part 2)

One standout motion per section. Every row has a still version for "Reduce motion" (Profile or the OS
setting), works with the keyboard and a screen reader, and moves only `transform` and `opacity` (the
profile ring and the document ticks draw an SVG stroke, like the charts already did). Nothing moves inside
a form while someone types. Moving text that runs longer than 5 seconds can be paused (WCAG 2.2.2).

| Section | Where | Motion | With "Reduce motion" |
| --- | --- | --- | --- |
| Logo intro | Home, once per browser session (`sessionStorage` `tp-intro-seen`) | Midnight curtain; the logo tile scales in, its path draws, the name slides in, HIRA's lime sparkle pops, the curtain lifts. 2.3 s at most; click or Esc skips; hidden from screen readers; the page loads behind it. `public/brand/logo.svg` or `.png` replaces the drawn tile when present. | Not shown. Unit tests skip it; the screenshot run sets the flag. |
| Skill chips | Home hero, around the mountain | The featured role's required (tag "Required") and nice-to-have ("Bonus") skills as glass pills with a dashed pointer line; they fly out from the mountain when the role changes and bob (CSS float). Four smaller chips without tags on phones. Decorative (the role card lists the job). | In place, no bob. |
| Featured role switcher | Home hero, under the mountain | The six newest real jobs (title, company, location, CTC): slides fade and slide sideways every 6 s; dots, previous, next and a pause button. Pauses on hover, focus, a hidden tab or the pause button. Announced politely only after a person moves it (WAI carousel pattern). | No auto-advance; fade swap. |
| Live ticker | Home, under the hero | `GET /api/public/stats`: open roles, companies hiring, typical (median) days to hire over the last 12 months, new jobs this week, scrolling slowly (32 s loop). Hover or focus pauses it; "Pause moving text" stops it and the marquee dividers. Screen readers get one plain list. | A still row. |
| Marquee dividers | Home, between sections | "APPLY · ASSESS · INTERVIEW · OFFER · ONBOARD · GROW" in large outlined letters drifting (70 s loop, the second one reversed). Decorative, `aria-hidden`. | Still. |
| Flip-book | Home ("Your hiring journey", `src/data/hiring-journey.json`, one chapter per step) and the employee handbook (`/hr/policies`, one chapter per page) | A CSS 3D page turn: a leaf with the old page's text rotates around the spine over the new page (0.6 s). Swipe, arrow keys (book focused), previous and next, chapter buttons; "Page N of M" is announced. Every page stays in the DOM, so handbook links (`#section`) open the right page. Loaded lazily on the home page. | A plain paginated reader (also below 360 px). |
| Shortlist tray | Job cards (+), floating tray bottom left on the jobs pages | + turns into a lime tick; the tray's count badge springs; the panel slides up. Compare puts up to three side by side (CTC, location, work mode, required skills with ✓ for the signed-in person's profile skills, hiring steps, Apply and Apply with HIRA). | Appear without movement. |
| Find your path | Jobs page | Snap-scrolling category cards with previous and next. Freshers (Intern and Associate levels), Internships (employment type), Remote and Hybrid (work mode), Night shift and Quick joiners (search the job text: there is no shift or notice field). | Instant scroll. |
| Top roles this week | Jobs page | The six newest roles as a fanned, tilted stack numbered 01 to 06; drag or swipe the top card, arrow buttons, Left and Right keys. Only the top card is interactive (`inert` behind). | No tilt animation; cards swap. |
| Find your team | Jobs page and home | Tall photo strips (`public/departments/`); the hovered, focused or tapped one widens (framer-motion layout animation, transform based) to show open roles from `/api/public/stats`. Stacked list on phones; teal gradient when a photo is missing. | No widening animation. |
| Footer call to action | Every public page except sign-in pages | A large glass card, "Your next step starts here", with Explore jobs and Apply with HIRA (opens the jobs page with a hint). Revealed as it scrolls in. | Shown at once. |
| Profile hero | Profile, every role | Avatar, completeness ring drawing to the real percentage (photo, headline, location, phone, a link, three skills, date of birth; education and resume for candidates and employees), floating skill chips, and the career map preview (candidates: three closest jobs; employees: the next levels). | Ring at its value, chips still. |
| Today on TalentPath | Candidate dashboard | One card: an open assignment, joining documents to upload, or the best match from the career map. Fades in. | Shown at once. |
| Interview slot picker | Candidate dashboard, email link page | A booking card: date pills narrow the times (All days by default); each time is a chip around its radio button that turns lime and lifts. The flow is unchanged: choosing a time holds it, "Confirm this time" books it (the button keeps its name; it books rather than requests). | No lift. |
| Resume before and after | Career job page, resume feedback (only when the coach returns weak bullets) | A slider (range input, 5 % steps with arrows, Home and End) reveals HIRA's rewrites over the original bullets with a transform. Screen readers get both lists. | Same (no animation in it). |
| Pipeline score flip | Recruiter pipeline board | "Why this score" turns the card over (rotateY 0.5 s) to the reasons and breakdown; "Back to the card" turns it back; focus follows. | The faces swap without turning. |
| Top candidates | Recruiter's ranked list (page 1) | The five best fit scores in view as a fanned stack; blind codes while blind screening applies. | As above. |
| Joining documents path | HR pipeline (onboarding tab) and Onboarding | A mini stepped path: approved or excused documents (or done tasks) turn lime and their ticks draw in; submitted ones show a ring. More than ten fall back to a bar. | Ticks drawn. |
| Team today and heatmap | Manager dashboard, Attendance (managers and HR) | Team cards with a presence dot and a text label (checked in, remote, on leave, day off, not checked in), from `GET /api/attendance/team/days`; the month heatmap's squares scale in column by column when first seen, each with a letter and a hidden label. | Still. |
| Payslip receipt | Payslip | The receipt drops in and prints line by line (90 ms apart), then HIRA's explanation, worked out from the payslip's own figures (no AI call). | Shown at once. |
| System health and anomalies | Admin home | Five tiles count up (accounts, emails sent and failed, payroll runs waiting, open payroll flags); anomalies (payroll flags from the review queue, failed and held emails) slide in with a severity word and shape (High ▲, Medium ◆, Low ●). | Numbers at their value, list in place. |

## Background photos per page

Files in `frontend/public/backgrounds/` (landscape, plus a `-mobile` portrait version used on portrait phones
through a `<picture>` media query, never user-agent sniffing). The map is `src/lib/background-routes.json`.

| File | Pages |
| --- | --- |
| `bg-home.webp` | career site: home (below its own hero), job search, job pages, the application form, Apply with HIRA, terms, privacy, the 404 page |
| `bg-auth.webp` | sign in, register, forgot password, reset password (email verification happens inside Apply with HIRA, on its job page) |
| `bg-dashboard.webp` | every signed-in dashboard and work page |
| `bg-onboarding.webp` | candidate onboarding and document upload, the employee welcome page, HR onboarding |
| `bg-recruiters.webp` | `/for-recruiters` |

**One persistent layer.** `BackgroundProvider` (`src/components/Backdrop.tsx`) lives outside the routed pages, so
it survives moving between the public site and the signed-in app. Each layout says which photo it wants
(`useBackground`). When the photo changes, the new one is loaded, then fades in over the old one in 600 ms
while the page content transitions; the old layer is then dropped. When the photo stays the same nothing
reloads or flickers.

**Performance.** `npm run images` writes sized WebP copies (640, 1080, 1600, 2400 px, never wider than the
original) to `public/<folder>/generated/` and lists them in `src/generated/images.json`, for the backgrounds,
the hero layers, HIRA's poses and the department photos. `public/boot.js` preloads the current page's photo
before the first paint (and the hero sky on the home page); once a page is idle the photo people usually see
next is fetched quietly (home and for-recruiters → sign-in, sign-in and onboarding → dashboard; never with
"Save data"); every other image is lazy. In development the console says when a photo is shown larger than
its file (upscaled, so blurry).

**Current files:** the landscape photos are 1376 × 768 and the portrait ones 768 × 1376, so the 1600 and 2400 px
copies are skipped and a 1920 px screen stretches the photo about 1.4×. Wider originals (2400 px or more) would
remove that; run `npm run images` after replacing them.

## Home hero: "Climb to your career peak"

Files in `frontend/public/hero/`: `hero-sky.webp` (and `hero-sky-mobile.webp` for portrait phones),
`hero-mountain.webp`, `climber-walk.webp`, `climber-reach.webp`, `climber-summit.webp`, and `hero-full.webp` as
the single-image fallback. The mountain and climber files were exported on white; `npm run images` cuts the
white out (including white pockets between the climber's legs) and marks them `alpha: true`. Without those
copies the hero shows `hero-full.webp`; without that, its teal gradient.

Layers, back to front (`src/components/HeroClimb.tsx`): the sky (full bleed, under the floating header), a soft
cloud layer (CSS gradients), the floating mountain on the right half (slow 7 s bob), a front cloud over the
island's base, the eight milestone markers and the climber. Scrolling moves the layers at different speeds
(transform only). The left side has the headline (with "career peak" on a lime band), the subtitle, **Explore
jobs** (lime), **See how it works** (glass, to the timeline below) and the job search on a glass card. A glass
feature bar at the bottom links to the matching, fair screening, HIRA and hire-to-payroll parts of
`/for-recruiters`.

**Adjusting the milestones.** Open `frontend/src/data/hero-milestones.json`. Each step has `x` and `y` as
percentages of the mountain image (0,0 is its top-left corner, 100,100 its bottom-right), in the order Register,
Apply, Assignment, Technical interview, HR round, Offer, Onboarding, Employee. Change a number and save: the
marker moves and the climber's path follows, because she walks a smooth (Catmull-Rom) curve through the same
points and then to `summit` beside the flag. `climberWidth` sets her size (percent of the mountain) and
`durationSeconds` the length of the climb. The labels are HTML (accessible buttons with a glass tooltip on hover,
focus or tap), never part of an image.

**The climb.** The first time the mountain is on screen, the climber walks from Register to the flag in about 6
seconds, switching between the walk and reach poses on every stretch (facing the way she goes), lighting each
marker lime as she passes it, and ends with the summit pose and a small lime sparkle. With reduced motion she
is already at the summit and every marker is lit.

**Phones (below 768 px):** headline and buttons first, the mountain full width below with the climb, smaller
numbered markers and a horizontal step list underneath (it scrolls inside itself; nothing overflows at 320 px).
"How it works" below the hero shows the same eight steps as a glass timeline: horizontal on desktop, vertical on
phones, revealed one after another as it scrolls into view.

## The story film (UI Part 3, complete scenes)

A 60 second film made in code from eight complete still pictures: `components/StoryFilm.tsx`, scene data in `lib/story.ts`.
Each picture (`public/story/scene-N-name.webp`, 16:9, 1344 x 756) already holds the character, and HIRA where the scene needs
her (scenes 2 and 6). The player stacks nothing on top of a picture: no person layer, no HIRA layer.

| | |
| --- | --- |
| Scenes | 8, 7.5 s each: `scene-1-discover`, `scene-2-apply`, `scene-3-assignment`, `scene-4-interview`, `scene-5-offer`, `scene-6-onboarding`, `scene-7-first-day`, `scene-8-peak`. The step bar uses the hero's milestone names (Register, Apply, Assignment, Technical interview, Offer, Onboarding, Employee) and ends at Career peak. |
| One data file | `lib/story.ts` holds, per scene: `image`, `alt`, `caption`, `card`, `cardAt` (card spot for wide screens and for phones), `captionAt`, `focus` (picture anchor for wide screens and for phones) and `pan`. Nothing about a picture lives in the component. |
| Card spot | `cardAt.desktop` / `cardAt.mobile` = side + `top` (or `bottom`, above the caption) in percent. Wide screens: the upper right, where every scene is empty (a window or a wall), except scenes 4 and 5 (upper left; the screen and the manager are at the right) and scene 8 (upper left; the climber is at the upper right). Phones: the upper right for scenes 4, 5, 7 and 8 (upper left), and low over the desk for scenes 1, 2, 3 and 6, where the face fills the upper half. The card never covers a face. |
| Caption | Second person, one sentence, on a dark blurred band (always white on dark, both themes). On wide screens `captionAt: 'right'` moves it to the right half in scenes 1 to 4, 6 and 7 so it stays off the seated or walking character. Announced politely only while paused. |
| Phone crop | The frame is tall, so only about 40 % of the 16:9 picture shows. `focus.mobile` (object-position) keeps the character in that slice; `focus.desktop` is the zoom origin. Both reach CSS as variables (`--focus-d`, `--focus-m`, `--d-top`, `--m-bottom` ...) and `index.css` picks the set with a media query, so there is no layout shift. |
| Motion | A slow linear pan and zoom per scene (`pan.from` to `pan.to`, never below 1.04 so no edge shows), the glass card rises 1.1 s in, scenes cross-fade. Transform and opacity only. |
| Controls | Play/Pause, Previous, Next, Replay, Skip, the clickable step bar; keyboard Space or K, the arrow keys and Home. |
| Full screen | `StoryModal` (opened by `openStory()`): "Watch the story (60 s)" in the home hero, "Watch full screen" on For recruiters, the visitor tour's last step. A modal dialog: focus to Close, Tab kept inside, Escape closes, focus returns. Loaded only when opened. |
| Inline | The top of `/for-recruiters`: muted (there is no sound), plays while at least half of it is on screen and the tab is visible, pauses otherwise, loops. Once the person presses Pause it never resumes by itself. |
| Reduce motion | A static slideshow: no pan, zoom, slide-ins or crossfade, and it never starts by itself; Play or the arrows move on. |
| Loading | The current and next scenes are preloaded; the rest load when they come up. `sizes` knows a phone shows a 3 x wide slice, so phones fetch the 1344 px copy. A missing picture shows a teal gradient with the coded card and caption, never a broken image. |
| Old files | `public/story/person-*.webp` and `climber-walk.webp` are no longer used or sized (`npm run images` only sizes `scene-N-*`). They are still in the folder (the project never deletes your files): delete them yourself if you do not need them. |

## For recruiters layout (UI Part 3)

The left-menu layout of the author's earlier Alankar recruiter page, in TalentPath's palette (`pages/public/ForRecruitersPage.tsx`,
`components/RecruiterSections.tsx`, `lib/sectionSpy.ts`):

- One H1, then the inline film, then twelve sections, each with one H2: Overview, The journey, HIRA for every role, Hiring
  features, HR onboarding and payroll, Architecture, Quality evidence, Security and privacy, Honest limits, Try it, About me,
  Contact.
- Wide screens: a sticky glass menu on the left with a lime marker on the section in view (scroll-spy with
  IntersectionObserver). Phones and tablets (D-171): a sticky bar right under the floating header (`top: var(--nav-offset)`), with
  Previous and Next as icon buttons and a pill ("3 of 12 · Section name", chevron) that opens a glass list of all 12 sections;
  every section and anchor has `scroll-margin-top: var(--section-anchor)`, so a jump lands below both bars.
- The address bar's `#hash` follows the section with `history.replaceState` (never filling Back), only after the person
  scrolls or picks a section, so a link to `#security` is not rewritten before it lands.
- Scroll snapping `y proximity` while the page is open (off with Reduce motion).
- Sections alternate text and picture sides on wide screens. Pictures are product screenshots from
  `public/for-recruiters/*.jpg` (`npm run shots:recruiters`, desktop light, 1280 x 800, e2e demo data); until they exist a
  drawn window with the description stands in. The architecture diagram is HTML (layers as nested lists), not a picture.
- No real company is named anywhere: the blocklist test covers the page, its meta tags, the film's captions and the tours.

## Tours end at For recruiters (UI Part 3)

Every role's tour ends with a "For recruiters" step ("Open it now" or "Finish tour"). Visitors get a short tour from "Take a
quick tour with HIRA" on the home page (nothing stored on the server): Jobs, Search, Ask me, For recruiters, then "Watch the
story", which opens the film.

## Image audit (story, hero, pages, HIRA, departments)

Measured in a real browser (Chromium, light theme, `npm run build` output) at 390 px (device pixel ratio 2), 1280 px and
1920 px (ratio 1). "Scale" is how much the file is enlarged on screen: the covered or contained size in device pixels divided
by the file's real pixels. Above about 1.25 a picture starts to look soft; below 1 the file is larger than needed (fine, only
bytes). Alt text: every picture that carries meaning has it; pictures that only decorate have `alt=""` (and the hero and
HIRA layers `aria-hidden`).

| Where | File (real size) | Shown at 390 / 1280 / 1920 | Scale 390 / 1280 / 1920 | Finding and fix |
| --- | --- | --- | --- | --- |
| Page backgrounds (`Backdrop`) | `bg-*-1376.webp` (1376 x 768), `bg-*-mobile-768.webp` (768 x 1376) | 390x844 / 1280x860 / 1920x1080, cover, centre | 1.23 / 1.12 / 1.41 | Soft at 1920: the files are only 1376 px wide, so nothing larger can be made. Under the 74 % pearl scrim it stays acceptable. To fix it, replace the originals with 2400 px wide pictures and run `npm run images`. Crop: centre, fine (pictures have no single subject). |
| Home hero sky, wide (`HeroClimb`) | `hero-sky-1376.webp` (1376 x 768) | 1280x1090 / 1920x1090, cover | n/a / 1.42 / 1.42 | The sky is drawn 16 % taller than the hero for the parallax, so it is enlarged 1.4 x. Same remedy as the backgrounds (a 2400 px sky). Soft sky only, no detail to lose. |
| Home hero sky, phone | `hero-sky-mobile-768.webp` (768 x 1376) | was 390x1969, now 390x698 | was 2.86, now 1.02 | **Fixed.** The hero is about four screens tall on a phone, and the sky was stretched over all of it (2.9 x, blurry and cropped to a 35 % slice). It now keeps its own proportions (`.hero-sky-photo`, `height: 179vw`) and fades into the sky gradient. |
| Hero mountain | `hero-mountain-768/1024.webp` (cut-out) | 358 / 544 / 544 px square, contain | 0.93 / 0.71 / 0.53 | Sharp. |
| Hero climber | `climber-*-256.webp` (cut-out) | 54 / 82 / 82 px | 0.42 / 0.32 / 0.32 | Sharp (a larger file is fetched than needed; harmless). |
| HIRA avatar and poses | `hira-*-64/128/256/512.webp` | 40 to 160 px, `object-contain` or round | 0.6 to 0.9 | Sharp; sized by `sizes={size}px`. No stretching (width and height are set). `alt=""` with `aria-hidden` (decorative; the name is in the text beside it). |
| Department photos (home and Jobs) | `dept-*-640/832.webp` (832 x 1248 portrait) | 356x110 / 129 to 390 x 350 | 0.86 / 0.36 to 0.61 / 0.28 to 0.47 | Sharp (a tall photo is shown in a wide or narrow slot, so only a slice is visible). Crop `object-[50%_62%]` keeps the people (checked on the four photos visible in the review screenshots). The collapsed columns download the 640 px copy; harmless. `alt=""` (the department name is the link text). |
| Story scenes (modal) | `scene-N-*-1344.webp` (1344 x 756) | 429x704 (phone) / 1232x678 / 1232x920 | 1.86 / 0.92 / 1.22 (about 1.35 with the 1.1 zoom) | Soft on large and high-density screens. The pictures are 1344 px wide; a 2688 px version would be sharp at every size. Phone crop: `focus.mobile` per scene (checked on all eight). `alt` describes each scene. |
| Story scenes (For recruiters, inline) | same | 353x441 (phone) / 1107x623 | 1.45 / 0.87 / 0.58 | As above; `sizes` fixed so a phone no longer picks the 1080 px copy. |
| For recruiters product screenshots | `for-recruiters/*.jpg` (made by `npm run shots:recruiters`, 1280 x 800) | up to 560 x 350 | 0.4 to 0.5 once made | Not made yet in this review (needs Docker). Until then a drawn window with the description shows, so there is no broken image. `alt` set; `width` and `height` set (no layout shift). |
| Profile photo | `/api/profile/photo` (upload) | 96 px round, `object-cover` | n/a | Square crop of the upload. `alt=""` in the hero (the name is beside it), "Your profile photo" in the upload card. |
| Brand logo and favicon | `brand/logo.*`, `favicon.svg` | 28 px high | vector or small | Fine. |

Wrong overlaps: none left. The floating HIRA button sits over the lower right corner of whatever is under it, by design. The story's card and caption no longer cover a face (see above), and the
glass strip below stops page text showing above the navbar.

## Find your team strips (D-163)

- Every strip is a real link to `/jobs?department=<slug>`; its accessible name is the full department name and the open role count.
- Which photo, icon and gradient a department gets is decided in one file, `src/lib/departments.ts`: engineering, data, design, hr (people), sales, support (customer success), finance, marketing, platform, product. No photo means a distinct gradient plus the icon.
- Collapsed strips show the icon and the whole name written bottom to top (no truncation); the open strip and the phone list write it horizontally.
- After `npm run images`, the four newest photos (finance, marketing, platform, product) get sized copies; until then the original file is used.
- Screenshots: `SCREENSHOTS=1 npx playwright test screenshots.spec.ts -g "department strips"` writes `screenshots/departments/`.

## Phone navigation (D-171)

Below 768 px every layout (public and signed-in) shows one floating glass bar of `--nav-h` (56 px): the logo and "TalentPath" on the
left, a 44 x 44 menu toggle on the right (`Open menu`, `aria-expanded`, `aria-controls`; it turns into an X labelled `Close menu`).
Public pages keep a small "Sign in" beside it; signed-in pages keep the bell, and the avatar from 360 px. The toggle opens a glass
panel under the bar (`.menu-panel`, `top: var(--nav-offset)`) with every link: Jobs, For recruiters, Sign in and Create account
(lime), or the role's pages, Profile and Log out. It closes on a link, the X, a tap outside, Escape, a route change and the
768 px breakpoint; focus moves into it and back to the toggle; the page behind cannot scroll; reduced motion skips the slide.
Only one overlay is open at a time (`lib/overlay.ts`): the menu and the For recruiters section list close each other. From
768 px the header is unchanged. Shared sizes live in `index.css`: `--nav-top`, `--nav-h`, `--nav-offset`, `--section-anchor` and
`--launcher-space` (public pages end with room for the round HIRA button and the safe area). The floating bars and the section
bar keep their backdrop blur, because page text scrolls under them (D-170 removed it from cards only).

## Floating navbar strip

`.nav-veil` (`index.css`, rendered by `PublicLayout` and `AppShell`): a full-width, decorative, `pointer-events: none` strip,
2 rem high, fixed to the top. It is pearl glass (`--g-bg`, so it turns dark in dark mode) at 94 % at the very top, fading out
with a gradient, a mask and a 12 px blur. The navbar (`z-20`) and the sidebar (`z-30`) sit above it, the page content below
it, so text that scrolls up fades out under the 12 px gap above the navbar instead of showing in it. The navbar itself still
floats and is unchanged. Checked at 390, 1280 and 1920 px, light and dark; axe finds nothing.

## HIRA image slots

HIRA is a retro cartoon diamond mascot, female ("she" everywhere). Files in `frontend/public/hira/`, all
`.webp`: `hira.webp` (fallback) and `hira-<pose>.webp` for each pose below. `npm run images` writes 64, 128, 256
and 512 px squares to `public/hira/generated/` with the white background made transparent (only the white
connected to the image edge; her black outline stops it, so her gloves and eyes stay white).

| Pose | Where |
| --- | --- |
| `welcome` | tour start |
| `explain`, `point-right` | tour steps (pointing when a part of the screen is highlighted) |
| `report` | login briefing, HIRA activity page |
| `attention` | the briefing when something needs you |
| `concerned` | expired or broken links, page not found |
| `celebrate`, `thumbs-up` | a new employee (Complete onboarding, the welcome page) |
| `thinking` | loading, Ask HIRA while she answers |
| `calendar` | scheduling links |
| `documents` | candidate onboarding |
| `handover` | the end of the tour |
| `avatar` | the round HIRA button, the chat header and her messages (Ask HIRA, Apply with HIRA), small spots |

Typing dots show while she "speaks" (tour, Ask HIRA). The poses are images only (`aria-hidden`); what she says is
always text. Apply with HIRA uses the same glass panel (a full-screen sheet on phones) with a four-phase progress
bar (resume, details, screening questions, review), the extracted-data checklist, the fit preview card and the
final review card with the Terms box and a lime Submit.

## Role dashboards (D-164)

Every role's home uses the same parts, top to bottom, on the existing glass levels:

- Greeting with the first name and the date (IST), then the page's one h1 and its main action.
- HIRA's briefing card (strong glass): counts only, `attention` pose when something needs you, otherwise `report`;
  Play uses the saved HIRA voice; "Dismiss for today" is remembered per person and day in this browser.
- KPI tiles (standard glass, count-up numbers, change versus last week in words with ▲ ▼ =, never colour alone).
- Needs you: one glass row per item with its buttons (lime for the main action, ghost for reject) and Open. A click
  opens the "Are you sure?" dialog; reasons and dates are asked inside it and OK stays disabled until they are
  valid. OK removes the row at once; an error puts it back with the server's reason in a polite live region.
- Role sections (today's interviews, upcoming joiners, team presence, this week with clashes in warning colour,
  the employee's check-in card on midnight teal), then "Trends": chart cards with a Chart / Table switch.
- Quick actions grid (only pages the role may open), recent activity, the floating HIRA button.
- Loading shows the skeleton; a failed load shows Try again; empty lists say what will appear there.
- Checked with axe in Chromium at 320, 390, 768, 1280 and 1920 px, light and dark, reduced motion: clean, no
  sideways scroll. `SCREENSHOTS=1` adds `screenshots/dashboards/` (every role, phone and desktop, light and dark).

## Layout

- One left sidebar for every role, a floating pearl glass panel with a lime bar on the current page,
  collapsible to icons on desktop (remembered in the browser), a glass drawer on phones.
- A glass top bar: the page title (desktop), "Go to a page" (searches your own menu, no server call), the bell
  (icon only) and the profile menu (Profile, Take the tour again, Log out).
- Dashboards: glass KPI tiles with count-up numbers, glass chart cards with a table view, tables on strong glass
  with sticky headers, zebra rows and a row hover.
- Forms: strong glass cards, labels on the input's top edge (labels longer than 34 characters stay above the
  field so they never cover what you type), inline errors with a "!" badge. Sign-in, registration and password
  pages: a centred glass card over `bg-auth` with the logo slot.
- Dialogs, the HIRA briefing and the tour card: glass with a dimmed backdrop. Pipeline board: glass columns,
  draggable glass cards. Job cards: glass with company initials, skill tags and a hover lift.

## Checking

- `npm run e2e` includes `e2e/design.spec.ts`: every main page of every role at 320, 390, 768, 1280 and 1920 px,
  light and dark: no sideways scroll, one h1, axe clean.
- `set SCREENSHOTS=1 && npm run screenshots` saves phone and desktop pictures, light and dark, of every role's
  main pages, plus the hero at 320, 390, 1280 and 1920 px, the HIRA chat and Apply with HIRA, to
  `frontend/screenshots/` (git ignores it) for review.

**Reduced motion** (the OS setting or Profile → Reduce motion) turns transitions off entirely, not just shortens
them, so nobody (and no checker) sees a colour halfway between two states.
