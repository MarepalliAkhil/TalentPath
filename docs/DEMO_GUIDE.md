# Demo data guide

Everything here is fictional. Demo accounts use the reserved `.example` domains, which can never be real
mailboxes, and every demo record belongs to one of those accounts.

## Why the app looked empty (cause, checked before any change)

| Question | Answer |
| --- | --- |
| Which database does the app on :8000 use? | `DATABASE_URL` in `backend\.env`: the database **`talentpath`** on the Docker Postgres (port 55432). |
| Which database do the Playwright tests use? | **`talentpath_e2e`**, set by `E2E_DATABASE_URL` and started on its own backend (:8001). `backend\e2e_database.py` refuses any name that does not end in `_e2e`, so `npm run e2e` cannot drop or reset `talentpath`. The two never share data. |
| Does `migrate` add data? | No. Migrations create the tables (plus the one default company). Demo data comes only from a seed command. |
| Was the seed run on `talentpath`? | It can only be run by hand (`python manage.py seed`); nothing runs it for you except `first_run_free`, and that one **skips seeding as soon as any non-demo account exists**. Once your own admin exists (for example from `bootstrap_admin`), it never seeds. Run `python manage.py seed_demo --status` to see what your database has. |
| Anything else found | (1) The old `seed --reset` deleted **every application to a demo job, including a real person's**. (2) The payroll seed picked "the first admin" and "the first HR person", which can be your real account, so your account got written into demo payroll runs. (3) Some seed steps changed real rows (they attached a company to every employee without one). (4) After a reset, goals and reviews were not rebuilt (the seed skipped when any review cycle existed). (5) Only two payroll months were finalised, there was one HR account, no application at the Employee stage, no payroll flag and no assistant history. All five are fixed. |

## Commands

Run from `backend` with the virtual environment active and Docker running.

| Command | What it does |
| --- | --- |
| `python manage.py seed_demo --status` | Read-only. Prints each area, its count and whether it meets the plan below. |
| `python manage.py seed_demo` | Adds whatever demo data is missing. Safe to run again: nothing is duplicated. |
| `python manage.py seed_demo --reset` | Removes the demo data and builds it again (about a minute). |
| `python manage.py seed` / `seed --reset` | The original seed, still used by the e2e suite. `--reset` now uses the same safety net. |

On the admin dashboard (`/admin`), the **Demo data** box shows the same counts and has **Reset demo data**
(asks you to type `RESET`). It works only when `DEMO_MODE=true` and only for a real admin account: the shared
demo admin (`admin@demo.example`) cannot reset the data for every other visitor. The reset runs in the
background; the box updates by itself and shows "The last reset stopped and changed nothing" with the reason
if the safety net stopped it.

## Safety: real accounts are never touched

- **Demo tag.** An account is demo data when its address ends in `.example`. Every other demo row hangs off
  one of those accounts (jobs they created, applications they made, their employee record, attendance,
  leave, payroll lines, goals and so on). Shared reference data (skills, departments, locations, levels,
  the five fictional companies, the handbook) is only ever added, never deleted.
- **What a reset removes.** Demo accounts and what they own. Applications are removed only when a demo
  candidate made them.
- **What a reset keeps.** If a real row points at demo data (for example you applied to a demo job with your
  own account and a demo recruiter moved your card, or a real employee reports to a demo manager), that demo
  job and that demo account are kept, so nothing real is deleted and no link on a real row is emptied. The
  command says how many it kept.
- **The safety net.** `seed_demo` (and `seed --reset`) runs in one database transaction. Before and after,
  it fingerprints every real account and every row a real account owns, one or two links away (your
  applications, a real employee's attendance and payslips). If one of those rows would be deleted or
  changed, the whole run is rolled back and the command stops with "nothing was changed" and the reason.
  `tests/test_seed_demo.py` proves this with `akhimarepalli666@gmail.com` as the real admin.

## What the demo data contains

| Area | Plan | Notes |
| --- | --- | --- |
| Companies | 5 | Lumina Works, Nimbus Analytics, Deccan CloudWorks, Kaveri FinServe Technologies, Saptagiri HealthTech (all fictional) |
| Accounts | 1 admin, 2 HR, 3 recruiters, 4+ managers, 25+ employees, 40+ candidates | The seed makes 1, 2, 3, 5, 32 and 61 |
| Jobs | 25 open on the career site, plus closed, draft and internal-only | 25 open, 1 closed, 1 draft, 3 internal |
| Applications | Every stage: Applied, Shortlisted, Assignment, Technical, Selected, HR round, Offer, Onboarding, Employee, Rejected, Withdrawn | About 250, 5 to 15 per open job |
| Walkthrough people | Sneha Iyer (`candidate@demo.example`), Ishaan Malhotra (`joiner@demo.example`, ready for Complete onboarding), Tara Bhatt (`tara.bhatt@demo.example`, hired) | |
| Attendance | At least 60 days | Back to the start of the oldest finalised payroll month, check-ins today, missed check-outs |
| Leave | Pending, approved, rejected, cancelled; a delegated and an escalated request | |
| Performance | Two cycles, goals, reviews (self done, manager done, approved) | |
| Payroll | 3 finalised months, last month in draft, one run waiting for HR with an open flag, one correction waiting for admin | |
| HIRA and AI | HIRA activity log, interview scheduling history, basic-mode assistant turns (hash only) | |
| Notifications and email | Bell notifications and simulated emails in the outbox (never sent: `.example`) | |
| Analytics | Computed from all of the above | |
| Employees without a reporting manager | 2+ | Sameer Khan, Anjali Desai and Varun Mehra (`sameer.khan@`, `anjali.desai@`, `varun.mehra@`) report to HR: their HR contact is `hr@` (D-165). An admin's later choice is never undone by a re-seed |

## Each role starts from its dashboard (D-164)

Sign in (or use a Try as card, on the sign-in page or For recruiters) and you land on your dashboard; `/dashboard` and **Dashboard** in the menu take you back, and the TalentPath logo opens the home page (which shows a Dashboard button while you are signed in). Each one
shows HIRA's briefing card (Play reads it aloud, Dismiss hides it for today), key numbers with the change versus
last week, **Needs you** with one-click actions (each asks "Are you sure?"), charts with a Table view, quick
actions and recent activity. Things to try with the seeded data:

| Account | Dashboard | Try |
| --- | --- | --- |
| `candidate@` | My dashboard | The "Your next step" card (assignment, interview slot, HR round, offer or documents), the stage timeline on each application, profile completeness, jobs you're closest to |
| `recruiter@` | Hiring overview | Shortlist or Reject (with a reason) a new applicant; Let HIRA offer slots for a technical interview; Send to HR; today's interviews; My jobs with Board, Candidates and the JD writer |
| `manager@` | Team overview | Approve or reject leave (clash warnings shown) and attendance corrections; team presence with first login times; this week's calendar with clashes; workload signals |
| `employee@` | My workday | Check in or out with the big button; leave balance and Apply leave; holidays; latest payslip and "Why this amount?"; onboarding checklist (`joiner@` after Complete onboarding) |
| `hr@` | HR overview | Let HIRA offer HR round slots; approve an offer; approve, ask to re-upload or allow a document after joining; Complete onboarding for `joiner@`'s application; escalated leave; upcoming joiners |
| `admin@` | Organisation overview | Finalise and lock an HR-approved payroll run; AI spending against the cap; users by role; Reset demo data (type RESET); "N employees have no reporting manager" with an inline Assign |

### Reporting managers (D-165)

1. As `admin@`, open **People** (`/admin/staff`). The Reporting manager column shows "Unassigned, reports to HR: <name>" for
   Sameer Khan, Anjali Desai and Varun Mehra; managers show "Managers report to nobody". Choose **Unassigned** in the
   Reporting manager filter (or follow the dashboard link) to see only them.
2. Choose **Assign** on a row (or tick several rows and choose **Assign reporting manager**), pick a manager (same department
   first; pending invites are greyed out "Invite pending") and confirm with **OK**. The employee, the new manager and the
   previous manager get an email (simulated, in the email log) and a notification.
3. **Change** and **Remove** work the same way. Removing sends the person's next leave and corrections to their HR contact.
4. **Default HR contact** (top of the People page) is used for anyone without a manager whose own HR contact is missing.
5. Sign in as `sameer.khan@` (the shared demo password) and apply leave: it waits for `hr@`, not a manager.
6. As `hr@`, Complete onboarding for `joiner@`: the suggested manager is already chosen; pick "No reporting manager" to skip.

## Test every role with your own accounts

Use real addresses you can read (Gmail `you+hr@gmail.com`, `you+recruiter@gmail.com` and so on all arrive in
one inbox). Use a separate browser profile or private window per role, because one browser keeps one sign-in.

1. **Admin.** Create your own admin once: `python manage.py bootstrap_admin --email <your address>` (it asks for the password, hidden).
2. **Staff.** As admin, open **People** and use **Add a staff member** for an HR, a recruiter and a manager
   address (tick "Also create their employee record" and choose a department for the manager). Do not register
   these addresses as candidates first: a candidate account never turns into a staff account.
3. **Accept the invites within an hour.** Open each email and set a password. The link expires after
   `STAFF_INVITE_MINUTES` (60 by default); if it has, choose **Resend invite** on that row. Until a password
   is set the person shows greyed out "Invite pending" in every dropdown.
4. **Check.** `python manage.py people_report` lists each real account with its role, status and the
   dropdowns it can be chosen in (no passwords or links are printed).
5. **Job.** As HR, **Post a job**: you are the HR contact by default; choose your recruiter, your manager as
   hiring manager and in the interview panel. Save the draft and publish it from the job list.
6. **Candidate.** Register on the career site with another address of yours and apply.
7. **Pipeline.** As the recruiter: shortlist, send the assignment, schedule the technical round (your manager
   interviews), send to HR. As HR: HR round, offer (approved by the hiring manager, then HR). As the candidate: accept,
   upload the joining documents. As HR: approve them and **Complete onboarding**, choosing your manager.
8. **Employee.** Sign in with the candidate address again: it now opens the employee dashboard (leave,
   attendance, payslips). Leave goes to your manager; remove the manager on People and it goes to HR.

There is no limit on how many files anyone uploads (D-169). With `DEMO_MODE=true` only the six shared demo
accounts keep a 1 MB size cap per file; your own accounts have the normal limits (5 MB for documents).

## Logins

All demo accounts share the password in `docs/START_HERE.md` (section 6). Main ones: `candidate@`,
`recruiter@`, `manager@`, `employee@`, `hr@`, `admin@` on `demo.example`; also `rohini.shetty@demo.example`
(second HR), `joiner@demo.example`, `tara.bhatt@demo.example`, and the candidates at `@candidates.example`.

## Messages, email activity and the browser extension (D-175, D-178)

`seed_demo` adds conversations for every role: the recruiter with two candidates (one answered in
TalentPath, one by email, with the original email kept), HR with a candidate in the HR round, the
demo manager with a report, and the admin with the recruiter. Their emails carry provider events, so
the timelines are not empty; the recruiter and HR have sourcing leads.

- **Messages:** sign in as `recruiter@demo.example` and open **Messages**, or a candidate card on a
  job's board (**Messages with the candidate** and **Email activity**: Sent, Delivered, Opened
  (approximate), Clicked). **New message**, pick a template or **Draft with HIRA**, edit, **Send**.
  Sign in as that candidate to see it under **Messages**. As `admin@demo.example`, **Messages → Audit
  view** lists every conversation, read only. Demo addresses never leave the outbox, so the emails are
  in the admin **Email log**, with the same timelines.
- **Quiet hours:** **Profile → Quiet hours** (21:00 to 08:00 by default). Notifications that arrive then
  wait under the bell (**Show now** releases them) and a **Morning summary** comes at 08:30.
- **Sourcing leads:** as the recruiter or HR, **Sourcing leads** in the sidebar: change a status, or
  **Invite to apply** with any `@example.com` address (it stays in the outbox).
- **Browser extension:** on any staff dashboard the card **TalentPath for your browser** has
  **Download extension** (the zip from `/downloads/`), **How to install** and **Get pairing code**, which
  opens **Profile → Connected devices** with a fresh code to type into the extension (D-182).
  **Profile → Quiet hours → Send me a test notification** shows a toast on the site and, with the
  extension connected, a desktop notification; the extension's Settings has the same test and a
  diagnostics line. Clicking a desktop pop-up opens the conversation in the extension's own window, so
  you can reply from any website (D-186).
- **Demo sign-in:** the sign-in page and **For recruiters → Try it** show a card per demo role; one
  click signs in with fictional data (only when demo sign-in is on).
- **Drafts, voice and translation (D-183 to D-185):** in **Messages**, pick a template (each has its
  own subject and facts) or leave "HIRA picks..." and press **Draft with HIRA**: it answers the last
  message (a reschedule request, a salary or document question...) and marks missing facts like
  `[confirm interview time]`. **Shorter**, **More formal** and **Friendlier** rewrite it. The microphone
  button types by voice; **Translate** (needs the AI provider on) shows Hindi or Telugu side by side.
  The recruiter's Actions tab lists new applications and upcoming interviews; HR's lists documents and
  HR rounds today; the manager's lists leave waiting for them; the employee can check in. Right-click a
  page as the recruiter or HR to save a sourcing lead.

## Try it buttons (one-click demo sign-in)

The six "Try as" role cards on `/for-recruiters` and `/login` sign in to `candidate@`, `recruiter@`, `manager@`, `employee@`, `hr@` and
`admin@demo.example`. They work signed out and signed in: if you are signed in (even as your own admin), you are
signed out first and land on the demo role's dashboard, where HIRA's first-login tour starts.

| Setting | Effect |
| --- | --- |
| `DEMO_MODE=true` | Demo restrictions on (no password change, no staff invites or edits, no bulk moves or deletes, uploads limited, emails to demo addresses never leave the outbox). Needed for the buttons. |
| `DEMO_LOGIN_ENABLED=true` | Shows the buttons (defaults to `DEMO_MODE`). `false` hides them and the endpoint answers 404. |
| `DEMO_FAST_TRACK=true` | Demo fast track (defaults to `DEMO_MODE`): the job's recruiter can **Skip to Technical interview (demo)** from Shortlisted (no assignment sent) and use **Move to Technical interview** and **Selected, send to HR** without a finished assignment or interview feedback. Still one step at a time, the right person, "Are you sure?", and each skip in the audit log (`applications.fast_track`). For HR (D-168): **Move to Onboarding (demo)** on the candidate's HR page (from Selected, HR round or Offer: the HR round is recorded as passed, an offer with the job's terms is created, approved, sent with its letter and accepted, and the joining documents are listed) and **Complete onboarding now (demo)** (documents not approved yet become due after joining; the employee record, the manager you choose and you as HR contact are set by the real Complete onboarding). Every skipped step is in the audit log (`hr.fast_track`). `false` restores the full checks. |
| `THROTTLE_DEMO_LOGIN` | Sign-ins per visitor IP per hour (default 30). |

- Only those six addresses can be reached; a real account, yours included, can never be signed in to this way.
- Every use is audited (`auth.demo_login`, and `auth.logout` with reason `demo_switch` when someone was signed in).
- If the demo accounts are missing, the buttons show "being set up" and the admin dashboard's Demo data box says
  which are missing: run `python manage.py seed_demo`.

## Development and e2e databases

| | Development | e2e suite |
| --- | --- | --- |
| Database | `talentpath` | `talentpath_e2e` |
| Seeded by | you: `python manage.py seed_demo` | the suite: `seed --reset` on a freshly created database |
| Reset by | you: `seed_demo --reset` or the admin box | every `npm run e2e` (drop and create) |

See `docs/E2E.md` for the e2e settings.
