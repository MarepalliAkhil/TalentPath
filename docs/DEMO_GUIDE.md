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

## Logins

All demo accounts share the password in `docs/START_HERE.md` (section 6). Main ones: `candidate@`,
`recruiter@`, `manager@`, `employee@`, `hr@`, `admin@` on `demo.example`; also `rohini.shetty@demo.example`
(second HR), `joiner@demo.example`, `tara.bhatt@demo.example`, and the candidates at `@candidates.example`.

## Try it buttons (one-click demo sign-in)

The six "Try as" buttons on `/for-recruiters` sign in to `candidate@`, `recruiter@`, `manager@`, `employee@`, `hr@` and
`admin@demo.example`. They work signed out and signed in: if you are signed in (even as your own admin), you are
signed out first and land on the demo role's dashboard, where HIRA's first-login tour starts.

| Setting | Effect |
| --- | --- |
| `DEMO_MODE=true` | Demo restrictions on (no password change, no staff invites or edits, no bulk moves or deletes, uploads limited, emails to demo addresses never leave the outbox). Needed for the buttons. |
| `DEMO_LOGIN_ENABLED=true` | Shows the buttons (defaults to `DEMO_MODE`). `false` hides them and the endpoint answers 404. |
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
