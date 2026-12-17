# TalentPath browser extension (D-175, D-178, D-182, D-184)

A Manifest V3 extension for Chrome and Edge. It puts TalentPath in the toolbar for recruiters, HR,
managers, employees and admins: a badge with the unread count, desktop notifications grouped by type
(with quiet hours and a Morning summary), the role's quick actions, message threads, and for
recruiters and HR a right-click **Save page to TalentPath**. Candidates use the website only.

The extension is plain TypeScript built with Vite (`extension/`). Everything it runs is inside the
package: no remote code, no `eval`, no analytics, and the default Manifest V3 content security policy.

## 1. The stable extension ID (D-182)

The manifest has a `key` field (the public half of a fixed key pair), so the extension has **the same
ID on every computer**, unpacked or zipped:

```
aoolfchmeacbkhbhdhdoloidjamkmhol
```

Put that on Render as `EXTENSION_ID=aoolfchmeacbkhbhdhdoloidjamkmhol`. Only that origin gets CORS answers on
the extension API.

- `extension\manifest-key.txt` holds the **public** key (safe to commit; it is in every copy of the
  manifest anyway). `npm run id` prints the ID it gives.
- `extension\keys\talentpath-extension.pem` holds the **private** key. It is gitignored
  (`keys/`, `*.pem`) and is needed only to sign a `.crx` yourself or to prove the ID to a store; the
  extension never contains it. **Back it up somewhere safe** (a password manager or an encrypted
  drive). If it is lost, the ID stays the same for unpacked and zipped installs (it comes from the
  public key), but you cannot sign a `.crx` with that ID again.
- `npm run keygen` makes a new pair **only if none exists**; it never overwrites. Making a new pair
  changes the ID, so then update `EXTENSION_ID` on Render.

## 2. Build it (Windows, cmd.exe)

```
cd /d C:\Users\akhim\Downloads\talentpath\extension
npm install
npm test
```

**Production** (the live site; this is the one people download):

```
set "SITE_URL=https://talentpath-akhil.vercel.app"
npm run build:prod
```

`extension\dist\` is the unpacked extension and `extension\release\talentpath-extension-<version>.zip`
the same folder zipped. Without `SITE_URL` the production build uses
`https://talentpath-akhil.vercel.app`.

**Local development** (talks to `http://localhost:5173`, no zip):

```
npm run build:dev
```

Load `extension\dist-dev\` unpacked. It has the same ID, so with `DEBUG=true` locally no
`EXTENSION_DEV_ID` is needed.

**Rebuild and replace the download on the website:**

```
set "SITE_URL=https://talentpath-akhil.vercel.app"
npm run package
```

This builds for production and copies the zip to `frontend\public\downloads\talentpath-extension.zip`
with `frontend\public\downloads\talentpath-extension.json` beside it (name, version, ID, site, size
and SHA-256). Commit both files; Vercel serves them at `/downloads/...` and the dashboard card links to
them. Raise `"version"` in `extension\package.json` before packaging a change, so people can tell the
new zip from the old one.

- The version comes from `extension\package.json` (now 1.3.2) and is written into `manifest.json`.
- The site address is the extension's only host permission.
- `release\`, `dist\`, `dist-dev\`, `dist-e2e\` and `keys\` are gitignored; `frontend\public\downloads\`
  is not.
- `npm run build:e2e` builds `extension\dist-e2e\` for the e2e dev server (`http://localhost:5174`);
  the Playwright test does this itself.

## 2a. Install it

**From the website:** recruiters, HR, managers, employees and admins see the glass card
**TalentPath for your browser** on their dashboard (never candidates). **Download extension** gets the
zip, **How to install** shows the four steps below, and **Get pairing code** opens
**Profile > Connected devices**, highlights it and shows a fresh code (5 minutes, single use). When a
browser is already connected the card says "Connected: Chrome on ..., last used ..." with **Manage**.
**Hide** removes the card for that person (saved on the server, `PUT /api/ext/card`).

1. Download the zip and unzip it to a folder you keep (for example `Documents\TalentPath extension`).
2. Open `chrome://extensions` or `edge://extensions` and switch on **Developer mode**.
3. Choose **Load unpacked** and pick the unzipped folder. Pin TalentPath from the puzzle-piece menu.
4. Click the icon, choose **Get pairing code** on the dashboard and type the code.

**Chrome:** Developer mode is top right. **Edge:** it is on the left. After replacing the folder with a
newer zip, press the reload arrow on the extension's card.

## 3. Pair it (recruiter, HR, manager, employee, admin)

1. Sign in to TalentPath and open **Profile**.
2. Under **Connected devices**, choose **Connect browser extension**. A 6-digit code appears; it
   works once and expires after 5 minutes.
3. Click the TalentPath icon in the toolbar. Check the address, give the browser a name (for example
   "Chrome on my laptop") and type the code. Choose **Connect**.
4. The profile now lists the device with its approximate browser ("Edge 131 on Windows"), its
   last-used time and its expiry. You also get the email **"A browser extension was connected to your
   account"** with a link to revoke it.
5. **Revoke** on the profile disconnects it at once (the extension is signed out on its next
   request); **Sign out** in the extension's Settings tab revokes it on the server too.

The token lasts 90 days. In its last 14 days the extension renews it by itself (a new token, another
90 days; the old one stops working at once).

What each role finds in the popup:

| Role | Tabs and quick actions |
| --- | --- |
| Recruiter | **Actions:** new applications on your jobs: **Shortlist**, or **Reject** with a reason (the candidate gets the kind email); upcoming interviews for the next 7 days. **Leads:** your sourcing leads. Right-click any page: **Save page to TalentPath as a sourcing lead**. |
| HR | **Actions:** joining documents to review (**Approve** or **Ask for a re-upload**), onboarding in progress, HR rounds today. **Leads** and the right-click menu, like recruiters. |
| Manager | **Actions:** leave and attendance corrections waiting for you (**Approve** or **Reject** with a note, never your own); who in your team is present today. |
| Employee | **Actions:** **Check in** (office or remote) and **Check out**, each with a confirmation; leave balance; a notice when a payslip is ready. |
| Admin | **Actions:** failed emails (**Retry**); open payroll anomaly flags; invites not accepted yet (listed only: invites are user management, which a token never does). |

Every action shows a confirmation step first, and the server refuses it without `confirm=true`. The
actions call the same services and checks as the website (role, ownership, blind screening). Every
item has **Open in TalentPath**.

**Messages:** the conversations you can see on the website. Staff can start one with someone they may
contact (the recipient search shows only those people), pick a template or **Draft with HIRA** (the
draft goes into the box for you to edit; it is never sent by itself; templates work with the AI off).

## 4. Save page to TalentPath (recruiters and HR)

Right-click any page (or a link) and choose **Save page to TalentPath as a sourcing lead**. A small
window shows the address, the page title (editable), an optional job and a note. Only those are sent.
The extension never reads, scrapes or stores what is on the page, which keeps it within the terms of
sites such as LinkedIn and GitHub. The same address saved again for the same job is recognised
("This page is already saved for ..."); tracking parameters, `www.` and a trailing slash do not
count as differences.

On the website, **Sourcing leads** lists them with filters by status and job. Change a lead's status
(New, Contacted, Applied, Not a fit) or **Invite to apply**: you type the person's email address, confirm,
and they get a company-style invitation with the job link. The address is not stored (the audit log
keeps it masked); an address that bounced or opted out before is refused; one invitation per lead a week.

## 5. Settings in the extension

- **TalentPath address:** set on the Pair screen (default from the build). To change it later, sign out
  and pair again; a different address asks for that one site's permission.
- **Quiet hours** (off until you switch them on; the window is 21:00 to 08:00 by default, D-182),
  **Morning summary** time (08:30), **time zone**
  (Asia/Kolkata by default) and which **desktop notification types** pop up (new applications,
  interviews, messages, approvals, onboarding, payroll, account). These are saved on the server with
  your notification preferences, so the profile shows the same values and the website bell and your
  non-essential emails follow them too.
- **Check notifications** (D-182): **Send a test notification** asks the server for a test item and
  checks at once, so it should pop up within seconds (it counts as essential, so quiet hours do not hold
  it). The diagnostics line shows the last check time, its result ("OK: 1 new, 1 shown", "Could not
  reach TalentPath..."), whether the browser allows notifications and whether quiet hours are active
  now. **Not seeing notifications? Help for Windows** opens `help.html`.
- **Sign out:** asks once more, then revokes this browser on the server and clears its storage.

### When notifications do not appear on Windows

1. Windows **Settings > System > Notifications**: Notifications on, and **Google Chrome** or
   **Microsoft Edge** switched on in the list. **Do not disturb** off (and no Focus session).
2. Chrome: `chrome://settings/content/notifications` must not block notifications in general. Edge:
   `edge://settings/content/notifications`.
3. The browser must be running (Chrome: **Continue running background apps when Chrome is closed**
   helps). The extension checks every minute while a window is in use.
4. In the extension's Settings, quiet hours should show "quiet hours now: no" (or the item is held for
   the Morning summary), and the type must be ticked under desktop notification types.

## 5a. Voice typing (D-184)

The message box in the popup has **Voice typing** with a language picker (English (India), Hindi,
Telugu, English (US)). It uses the browser's own speech recognition; the browser's speech service may
process the audio online. TalentPath never records or stores audio: only the text is put into the box,
at the cursor, and you can edit it before **Send**.

An extension popup cannot show the microphone prompt reliably, so the first time a small page
(`mic.html`) opens and asks for the microphone, then tells you to go back to the popup. If you say no,
it explains how to allow it again (the camera/microphone icon in the address bar, or
`chrome://settings/content/microphone`). Where the browser has no speech recognition the button is
not shown and a note says so.

## 6. Permissions it asks for, and why

| Permission | Why |
| --- | --- |
| `storage` | Keeps the device token, the site address, a copy of your notification settings and which notifications it has already shown, on this computer only. |
| `alarms` | Wakes the background worker to check for new items: every minute while the browser is in use, every 5 minutes when it is idle; it stops when signed out. |
| `notifications` | Shows desktop notifications and the Morning summary. |
| Microphone (asked on `mic.html` only, not a manifest permission) | Voice typing; asked once, the first time you use it. |
| `contextMenus` | The right-click **Save page to TalentPath** for recruiters and HR. |
| Host permission for your site only | Calls your TalentPath API. |
| Optional host permissions | Asked for only if you pair with another address, and then only for that one site. |

No `tabs`, `activeTab`, `scripting`, `idle`, `cookies` or content scripts: the extension never reads
the pages you visit. "In use" is whether a browser window has focus, which needs no permission.

## 7. How it works

- **Polling, not a WebSocket.** Manifest V3 stops the background worker when it is idle, so a socket
  would keep dropping. The worker calls `GET /api/ext/summary` (a few hundred bytes) every 30 seconds
  while a browser window is in use, every minute while you are in another app (D-189: that is when a
  pop-up matters most), every 5 minutes only when the server cannot be reached, and not at all when
  signed out. Chrome before version 120 rounds 30 seconds up to a minute.
- **Message pop-ups** (D-189): each conversation gets its own pop-up ("New message from Asha", the
  first words of the message, "+N more" if they wrote several), shown over any app and kept on screen
  until you click or close it, with a **Reply** button. Clicking either opens that conversation in the
  TalentPath window with the reply box ready. Past four conversations at once, the rest are one
  "N messages" pop-up that opens the list. Windows hides pop-ups while an app is full screen unless
  "When using an app in full-screen mode" is unticked under Do not disturb (the extension's help page
  says where).
- **Badge:** unread notifications plus unread conversations, also during quiet hours; `!` when the
  browser was disconnected.
- **No flood after pairing** (D-182): the first check only records where "new" starts; after that
  each item pops up once (its ID is remembered in `chrome.storage.local`).
- **Notifications** are grouped by type: one new item gets its own notification, several of a type
  become one ("3 new applications").
- **Clicking a pop-up opens the extension** (D-186), not a website tab: TalentPath's own small window
  (the popup page in a window of its own, 440 x 680) at that conversation for a message, otherwise at
  the Notifications list. You read and reply there while any website stays open beside it; the window
  refreshes the open conversation every 20 seconds (never while you are typing) and the next click
  reuses the same window. **Open on site** inside it still opens the full page in a normal browser
  window.
- **Pop out** (top right of the popup) opens the same window from the toolbar popup, so a
  conversation stays open while you browse. **Alt+Shift+K** opens the popup on any page (change it at
  `chrome://extensions/shortcuts` or `edge://extensions/shortcuts`).
- **Quiet hours:** no desktop notifications, except essential ones (an interview within 24 hours, an
  offer deadline). At the Morning summary time one notification lists the counts per type ("While you
  were away: 3 new applications, 1 message"). The server makes the same summary for the bell, and the
  extension shows only one of them.

## 8. Security

- The pairing code is 6 digits, valid for 5 minutes, single use, stored only as a keyed hash; a new
  code cancels the old one. At most 5 codes an hour per person; at most 5 wrong codes per network
  address in 5 minutes (then that address waits), exchanges limited per address (`THROTTLE_EXT_PAIR`),
  and a pause for everyone after 30 wrong codes. Candidates cannot pair.
- The device token is 32 random bytes, shown to the extension once and stored only as a keyed hash.
  It is named, scoped (notifications, actions, messages, and leads for recruiters and HR), expires
  after 90 days, is renewable and revocable, and shows its last use and approximate browser.
- A token works only on the extension's endpoints (`/api/ext/...` and the message endpoints). Each goes
  through the same `shared/policy.json` action as the website (deny by default) and the same scoped
  services. A deny list (`extension/auth.py`) makes sure no token can ever manage users or roles,
  change pay, finalise or approve payroll, change permissions, the organisation or AI settings.
  A test checks every token-enabled view against it.
- The extension never sees your password and the extension API uses no cookies, so it needs no CSRF
  token; CORS answers only the origins in `EXTENSION_ID` (plus `EXTENSION_DEV_ID` with `DEBUG=true`),
  never with credentials.
- Audit log: `ext.pair_code`, `ext.paired`, `ext.token_used` (at most once an hour per device),
  `ext.renewed`, `ext.action` (with `via=extension`), `leads.saved`, `leads.updated`, `leads.invited`,
  `ext.revoked`, `profile.quiet_hours`.

## 9. Privacy

- **Stored on your computer:** the device token, the site address, a copy of your notification
  settings, and the IDs of notifications already shown (to avoid showing them twice). Sign out
  removes them.
- **Stored on the server:** the token's hash, its name, scopes, approximate browser, created, last-used
  and expiry times; your notification settings; leads you save (address, title, note, job, status).
- **Never collected:** your password, cookies, browsing history, page contents, other tabs, or any
  analytics. The extension talks to your TalentPath site only.

## 10. Publishing to Edge Add-ons and the Chrome Web Store (later, not done)

Both stores take the zip from `npm run package` (`extension\release\talentpath-extension-<version>.zip`).

1. **Remove the `key` field for the store upload?** The Chrome Web Store keeps an item's ID from its
   own key; it accepts a zip with `key` only when the key matches the item, so for the first upload the
   simplest route is to upload the zip as built and, if the dashboard rejects the key, build once with
   the key removed. The store then gives the item its own ID: add that to `EXTENSION_ID` (comma
   separated with `aoolfchmeacbkhbhdhdoloidjamkmhol`, which keeps working for the zip from the website).
2. **Chrome Web Store:** a developer account (one-time registration fee), a privacy policy URL (the
   site's `/privacy` page, with a section on the extension), the 128 px icon, at least one 1280x800
   screenshot, a description and category. Justify each permission (the table above), declare "no
   remote code" and the data use (authentication information: the device token). Then submit for
   review.
3. **Edge Add-ons:** the Partner Center (free account), the same zip, listing, privacy URL and
   permission notes. Edge gives its own ID; add it to `EXTENSION_ID` too.
4. For each update: raise the version in `extension\package.json`, `npm run package`, upload the new
   zip in each store and commit the new `frontend\public\downloads` files.

Until then people install the zip from the website (Developer mode, Load unpacked).

## 11. Tests

- `extension/tests/logic.test.ts`: badge counts, quiet hours in a time zone (overnight and same-day
  windows), essential items in quiet hours, grouping by type, the Morning summary (at the digest time,
  once a day, never twice with the server's), switched-off types, polling every 1 or 5 minutes.
- `extension/tests/background.test.ts` (D-182): the worker with a fake `chrome`: no flood on the first
  check, each new item once, absolute icon URLs, alarms every 1 or 5 minutes, stopping when signed
  out, quiet hours in the person's time zone with the essential test item, backing off when offline.
- `extension/tests/voice.test.ts` (D-182, D-184): the diagnostics line and test button, voice typing
  hidden when unsupported, the microphone page first, interim and final text at the cursor, Stop, and
  the microphone page granted or denied (the stream is stopped at once, nothing recorded).
- `extension/tests/open.test.ts` and `extension/tests/window.test.ts` (D-186): where a pop-up click
  opens (a conversation or a list; unexpected values ignored), the TalentPath window at the
  conversation, refreshing when a reply arrives and never while typing, Pop out, and site links
  opening in a normal window. `background.test.ts` checks the click opens and then reuses the window.
- `extension/tests/popup.test.ts`: the popup per role (recruiter, HR, manager, employee, admin), the
  Leads tab for recruiters and HR only, the confirmation step and required reasons, errors from the
  server, tabs with the keyboard, drafts that never send by themselves, text never turned into markup,
  the quiet-hours note, read-only conversations, pairing and the Settings form.
- `frontend/e2e/extension.spec.ts`: checks the service worker's ID equals the one from
  `manifest-key.txt` and that `/downloads/talentpath-extension.zip` and its `.json` are served, builds the extension, loads it into Chromium, pairs a recruiter
  from the profile, shortlists an application from the popup, then signs out and checks the device
  is revoked. Needs `cd extension && npm install` once; it uses the full Chromium build because the
  default headless shell cannot load extensions.
- `backend/tests/test_extension.py` and `backend/tests/test_d178.py`: pairing (expiry, single use,
  attempt and rate limits, candidates refused), token hashing, scopes, expiry, renewal and revoke, the
  deny list, CORS, the connected-device email, quick actions allowed and denied, quiet hours and the
  Morning summary, leads, and the audit entries.

## 12. Limits

- Only Chromium browsers (Chrome, Edge, and others that load Chrome extensions). No Firefox build.
- Notifications follow the poll, so they can be up to a minute (5 when idle) late.
- The popup is a summary: anything longer (the board, documents, payroll) opens the website.
