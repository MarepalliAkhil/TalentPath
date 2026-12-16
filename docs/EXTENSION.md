# TalentPath browser extension (D-175, D-178)

A Manifest V3 extension for Chrome and Edge. It puts TalentPath in the toolbar for recruiters, HR,
managers, employees and admins: a badge with the unread count, desktop notifications grouped by type
(with quiet hours and a Morning summary), the role's quick actions, message threads, and for
recruiters and HR a right-click **Save page to TalentPath**. Candidates use the website only.

The extension is plain TypeScript built with Vite (`extension/`). Everything it runs is inside the
package: no remote code, no `eval`, no analytics, and the default Manifest V3 content security policy.

## 1. Build it (Windows, cmd.exe)

```
cd /d C:\Users\akhim\Downloads\talentpath\extension
npm install
npm test
npm run build -- --site https://<your-site>.vercel.app
```

- `extension\dist\` is the unpacked extension. `extension\release\talentpath-extension-<version>.zip`
  is the same folder zipped, for Edge Add-ons or the Chrome Web Store. `release\`, `dist\` and
  `dist-e2e\` are gitignored.
- The version comes from `extension\package.json` (now 1.1.0) and is written into `manifest.json`.
- `--site` is the TalentPath address the extension talks to (the Vercel domain: `/api` there is
  proxied to Render). Without it, `VITE_SITE_URL` is used, else `http://localhost:5173`. That address
  is the extension's only host permission.
- Icons (16, 32, 48 and 128 px) are made from the new TalentPath logo and live in
  `extension\public\icons`.
- `npm run build:e2e` builds `extension\dist-e2e\` for the e2e dev server (`http://localhost:5174`);
  the Playwright test does this itself.

## 2. Load it unpacked

**Chrome:** open `chrome://extensions`, switch on **Developer mode** (top right), choose **Load unpacked**
and pick `C:\Users\akhim\Downloads\talentpath\extension\dist`. Pin it from the puzzle-piece menu.

**Edge:** open `edge://extensions`, switch on **Developer mode** (left), choose **Load unpacked** and pick
the same folder.

After a rebuild, press the reload arrow on the extension's card.

Each browser shows the extension's **ID** on its card. Put it on Render as `EXTENSION_ID`
(comma-separated if you use both browsers). Only those origins get CORS answers on the extension API.
For local development with `DEBUG=true`, `EXTENSION_DEV_ID` adds your unpacked build's ID too; it is
ignored in production.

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
- **Quiet hours** (on by default, 21:00 to 08:00), **Morning summary** time (08:30), **time zone**
  (Asia/Kolkata by default) and which **desktop notification types** pop up (new applications,
  interviews, messages, approvals, onboarding, payroll, account). These are saved on the server with
  your notification preferences, so the profile shows the same values and the website bell and your
  non-essential emails follow them too.
- **Sign out:** asks once more, then revokes this browser on the server and clears its storage.

## 6. Permissions it asks for, and why

| Permission | Why |
| --- | --- |
| `storage` | Keeps the device token, the site address, a copy of your notification settings and which notifications it has already shown, on this computer only. |
| `alarms` | Wakes the background worker to check for new items: every minute while the browser is in use, every 5 minutes when it is idle; it stops when signed out. |
| `notifications` | Shows desktop notifications and the Morning summary. |
| `contextMenus` | The right-click **Save page to TalentPath** for recruiters and HR. |
| Host permission for your site only | Calls your TalentPath API. |
| Optional host permissions | Asked for only if you pair with another address, and then only for that one site. |

No `tabs`, `activeTab`, `scripting`, `idle`, `cookies` or content scripts: the extension never reads
the pages you visit. "In use" is whether a browser window has focus, which needs no permission.

## 7. How it works

- **Polling, not a WebSocket.** Manifest V3 stops the background worker when it is idle, so a socket
  would keep dropping. The worker calls `GET /api/ext/summary` (a few hundred bytes) every minute
  while the browser is in use, every 5 minutes when it is idle or the server cannot be reached, and
  not at all when signed out. Focusing a browser window brings it back to every minute.
- **Badge:** unread notifications plus unread conversations, also during quiet hours; `!` when the
  browser was disconnected.
- **Notifications** are grouped by type: one new item gets its own notification, several of a type
  become one ("3 new applications"). Clicking opens the right page in TalentPath.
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

## 10. Publishing to the Chrome Web Store (not done)

1. A Chrome Web Store developer account (one-time registration fee) and a privacy policy URL (the
   site's `/privacy` page, with a section on the extension added).
2. Build with the production `--site`, upload `extension\release\talentpath-extension-<version>.zip`.
3. Store listing: description, the 128 px icon, at least one 1280x800 screenshot, category.
4. Justify each permission (the table above), declare "no remote code" and the data-use disclosures
   (authentication information: the device token).
5. Review by the store. Afterwards it assigns a permanent ID: put it in `EXTENSION_ID`. Edge Add-ons
   is the same process with its own ID.

For the demo the extension is loaded unpacked from the repository; the For recruiters page says so.

## 11. Tests

- `extension/tests/logic.test.ts`: badge counts, quiet hours in a time zone (overnight and same-day
  windows), essential items in quiet hours, grouping by type, the Morning summary (at the digest time,
  once a day, never twice with the server's), switched-off types, polling every 1 or 5 minutes.
- `extension/tests/popup.test.ts`: the popup per role (recruiter, HR, manager, employee, admin), the
  Leads tab for recruiters and HR only, the confirmation step and required reasons, errors from the
  server, tabs with the keyboard, drafts that never send by themselves, text never turned into markup,
  the quiet-hours note, read-only conversations, pairing and the Settings form.
- `frontend/e2e/extension.spec.ts`: builds the extension, loads it into Chromium, pairs a recruiter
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
