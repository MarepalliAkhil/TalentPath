# Design system (Prompt 6: glass over photos)

TalentPath uses translucent glass panels over real background photos, with short, tasteful motion. It is a
look only: behaviour, APIs, permissions and data did not change (DECISIONS D-108 to D-112).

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
- `white` is the surface colour (white, or deep navy in dark mode); `snow` is always white; `night` is the page
  base; `indigo` is the second chrome colour. The one bright accent is the brand primary (teal).
- Palette: deep navy (`ink`, `night`, sidebar) and indigo for chrome, teal primary as the accent, orange
  `accent` for "needs you", plus success, danger and warning with soft backgrounds. Status badges always
  carry text, never colour alone.

### Typography and spacing

- Inter (body) and Plus Jakarta Sans (headings), the Google Fonts self-hosted through `@fontsource-variable`
  (no request to Google, the CSP stays `font-src 'self'`).
- Body 15 px on phones, 16 px from 640 px; headings 20 to 48 px; the 8 px spacing grid of Tailwind.
- Corners: 18 px for cards and panels (`rounded-xl2`), 12 px for buttons and inputs.

## Glass levels (white frosted glass, Prompt 7)

| Level | Class | Light | Dark | Used for |
| --- | --- | --- | --- | --- |
| Subtle | `glass-subtle` | white 60 % | navy 50 % | small pills on photos |
| Standard | `glass` | white 68 % | navy 58 % | cards, KPI tiles, columns |
| Strong | `glass-strong` (also any `.glass` holding a table or a form, and dialogs) | white 74 % | navy 72 % | forms, tables, dialogs, menus, the tour card, Ask HIRA |
| Panel | `glass-panel`, `sidebar` | as standard, 20 px corners | as standard | the floating sidebar and top bar (inset 12 px from the viewport), the public header and footer |
| Bright | `glass-pill`, `icon-btn`, `field-glass`, `.nav-item[aria-current]` | white 85 % | slate 22 % | secondary buttons, round icon buttons, inputs, the active menu item (with a teal accent bar) |

All levels: `backdrop-filter: blur(20px) saturate(180%)` (14 px on phones), a 1 px white rim at 60 % (slate 22 %
in dark mode), a large soft shadow and 20 px corners (`rounded-xl2`). Glass inside glass is not blurred again;
it gets its own tint (`--g-nested`). Primary buttons are solid teal with white text and a soft glow on hover;
secondary buttons are white glass with a rim.

**Contrast.** Light mode puts a light scrim over the photo (white 75 %), so text straight on the photo is deep
navy (`--p-*` tokens), and the page base behind the photo is light (`--page-base`, #E6ECF2). Dark mode keeps a
navy scrim (66 %) with light text. The values were chosen so every text colour stays at 4.5:1 or more even over
a black photo pixel (the worst case): on the photo, ink 8.9:1, ink-soft 6.1:1, teal links 4.7:1; on standard
glass, muted 5.7:1, teal 4.9:1, the orange accent 4.6:1. axe measures glass against the light page base and is
clean on every page of every role at 390 and 1280 px in both modes (`e2e/allPages.spec.ts`) and on the main
pages at 320 to 1920 px (`e2e/design.spec.ts`). Prompt 6's 92 to 96 % white (D-114) is superseded: it was
needed only because the page base behind the glass was dark.

**Ghost buttons** have no surface: straight on a photo they use the photo colours (`.on-photo .btn-ghost`),
inside glass, dialogs, fields and tables the theme colours.

### Fallbacks

- No `backdrop-filter` support: every glass level, panel, pill and field becomes a solid surface (`@supports not (...)`).
- "Reduce transparency" in Profile, or the OS setting `prefers-reduced-transparency`: the `solid` class on
  `<html>` makes every surface solid, same layout.
- A missing photo: the gradient of `.backdrop` (navy, indigo, teal) shows instead; a missing HIRA file falls
  back to `hira.webp`, then to the "HI" initials avatar. Never a broken image.

## Animation rules

- framer-motion (pinned exact version) for: page transitions (fade and 8 px slide, the page is not remounted),
  cards and sections revealed as they enter the viewport (staggered 50 ms), KPI numbers counting up the first
  time they are seen, charts mounted (so they draw in) the first time they are seen, modals scaling in over a
  dimmed backdrop, and a short confetti burst when HR completes onboarding.
- CSS for: hover lift and glow on cards and buttons, button press feedback, skeleton shimmer, toast slide-in,
  the sidebar sliding when it collapses, and HIRA floating gently in her popup and tour card.
- Transform and opacity only, 150 to 400 ms (the float and shimmer loop slowly). Nothing large and blurred moves
  continuously. Space is reserved for content that appears later, so nothing shifts.
- Reduced motion (Profile toggle or the OS setting, the `still` class on `<html>`): everything renders in its
  final state at once. Tests run this way; `npm run screenshots` turns motion on.

## Background image slots

Files in `frontend/public/backgrounds/` (landscape, plus a `-mobile` portrait version used on portrait phones
through a `<picture>` media query, never user-agent sniffing):

| File | Pages |
| --- | --- |
| `bg-home.webp` | career site: home (crossfades slowly to `bg-recruiters` and `bg-onboarding` while scrolling), jobs, job pages, apply, terms, privacy, 404 |
| `bg-auth.webp` | sign in, register, forgot password, reset password |
| `bg-dashboard.webp` | every signed-in page except onboarding |
| `bg-onboarding.webp` | candidate onboarding, the employee welcome page, HR onboarding |
| `bg-recruiters.webp` | `/for-recruiters` |

`npm run images` writes sized WebP copies (640, 1080, 1600, 2400 px, never wider than the original) to
`public/backgrounds/generated/` and lists them in `src/generated/images.json`. The page's first photo loads
eagerly with high priority and is preloaded by `public/boot.js`; the crossfade photos load only once the visitor
scrolls. In development the console says when a photo is shown larger than its file (upscaled, so blurry).

**Current files:** the landscape photos are 1376 × 768 and the portrait ones 768 × 1376, so the 1600 and 2400 px
copies are skipped and a 1920 px screen stretches the photo about 1.4×. Wider originals (2400 px or more) would
remove that; run `npm run images` after replacing them.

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
| `avatar` | the Ask HIRA button and chat header, small spots |

Typing dots show while she "speaks" (tour, Ask HIRA). The poses are images only (`aria-hidden`); what she says is
always text.

## Layout

- One left sidebar for every role, in navy glass, collapsible to icons on desktop (remembered in the browser),
  a drawer on phones.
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
  main pages to `frontend/screenshots/` (git ignores it) for review.

**Reduced motion** (the OS setting or Profile → Reduce motion) turns transitions off entirely, not just shortens
them, so nobody (and no checker) sees a colour halfway between two states.
