# Progress

Legend: ✅ DONE (built and tested) · 🟡 PARTIAL · ⬜ NOT STARTED

> **Evidence, 2026-11-23 (your machine, PostgreSQL, after Week 4A):** backend `pytest` 1,374 passed and 1 error (a transactional test flushed migration data; fixed with `serialized_rollback=True`, D-69); Vitest 88 passed; Playwright 86 tests, 65 passed and the rest skipped on purpose (desktop-only or changing shared data); `npm run lint`, `typecheck` and `build` clean. Every item below that waited for that run (🧪) is now ✅.
> **Week 4B (2026-11-24, your machine):** `pytest` 1,393 passed; ruff, ESLint, TypeScript and Prettier clean; Vitest 94 passed; `npm run build` passes (warns only about the vercel.json placeholder and a 992 kB bundle); `pip-audit` clean; Playwright 72 passed, 28 skipped on purpose (desktop-only or already-changed demo data), 0 failed.
> **Week 4B (2026-11-24, build sandbox, SQLite):** backend suite passed in batches (PostgreSQL-only tests and `check --deploy` skipped there: no psycopg); ruff, TypeScript and ESLint clean. Not run in the sandbox: Prettier (npm registry blocked), Vitest, the Vite build and Playwright (Windows-only native binaries). Run them with the commands in `docs/DEPLOY.md` and the README.

> Backend verified on 2026-11-21: migrations apply cleanly, `seed` creates 25 open jobs, 60 candidates and 103 applications, and `pytest` passes 465 of 465. Items stay 🧪 until the frontend checks (`npm run lint`, `typecheck`, `vitest`, `build`, Playwright) also pass.

## Week 1: foundation, accounts, jobs, career site, applications

| # | Item | Status |
| --- | --- | --- |
| 1 | Repo structure, `shared/policy.json`, `shared/brand.json`, CI, `.gitignore`, `.env.example` files, docker-compose, README | ✅ |
| 2 | Candidate registration, staff accounts by hr_admin (invite email), login, logout, password reset via simulated outbox, profile, role redirects, shared sidebar layout, profile menu (Profile, Log out) | ✅ |
| 3 | Departments, locations, job levels, skills taxonomy (214 skills with synonyms, seeded by migration) | ✅ |
| 4 | Jobs: create, edit, publish, close, reopen, delete drafts; hiring manager per job; role scoping | ✅ |
| 5 | Public career site: home, search with filters, job detail with clean slugs, unique titles, meta descriptions, JobPosting JSON-LD, sitemap.xml, robots.txt, real 404 | ✅ |
| 6 | Applications: PDF/DOCX upload (5 MB, checked by content), server-side text extraction, encrypted text, compressed and encrypted original in PostgreSQL, duplicates blocked, My applications, recruiter list | ✅ |
| 7 | Notifications: bell, simulated emails for application received and status changes | ✅ |
| 8 | Seed: 10 departments, 6 locations, 6 levels, 12 staff across all roles, 25 open jobs (+1 draft, +1 closed), 60 synthetic candidates with generated resumes, applications in every status | ✅ |
| 9 | Docs: START_HERE, ARCHITECTURE, DECISIONS, PROGRESS | ✅ |
| T | Tests: policy matrix for every endpoint × every role + anonymous; auth, rate limits, CSRF, reset; jobs; career site and SEO; resume limits and encryption; isolation; frontend pages, forms, sidebar per role, axe, 390 px; Playwright smoke | ✅ |

Deployment groundwork already in place: `/api/ping` with zero queries, `POST /api/internal/tick` and `/nightly` behind a secret header, single-use WebSocket tickets, in-memory channel layer without `REDIS_URL`, files compressed in PostgreSQL, settings that refuse to start without required variables, Dockerfile for Render.

## Week 2: explainable matching, blind screening, fairness, pipeline, Ask HIRA

> Built 2026-11-21. In the build sandbox (SQLite, Python 3.10) the backend suite passed 609 tests (2 Postgres-only tests skipped there), ruff, TypeScript and ESLint were clean. Vitest, the Vite build and Playwright could not run in the sandbox (Windows-only native binaries), so those items stay 🧪 until they pass on your machine.

| Item | Status |
| --- | --- |
| A. Profile extraction: sections, taxonomy n-gram skills with synonyms, evidence per skill (encrypted snippets), experience years with internships separate and "unknown" never guessed, versioned ParsedProfile, `reparse_profiles` | ✅ |
| B. Fit score 0-100 with bands, documented weights in one module, reason chips, "what would raise this score", stored with version and time, recompute on arrival / job skill change / version change, `rescore` | ✅ |
| B. Recruiter ranked list with band, skill and stage filters and an explanation drawer | ✅ |
| C. Blind screening per job (default on), candidate codes, server-side redacted resume, original file withheld, automatic reveal at Interview or Offer, early reveal by hr_admin with reason, audited | ✅ |
| D. Counterfactual fairness tests and structural test in CI; hr_admin Fairness check page | ✅ |
| E. Pipeline board: dnd-kit drag plus keyboard "Move to", server-enforced transitions, reasons for rejection, candidate-only withdraw, hiring-manager notes and thumbs at Screening/Interview, bulk moves with confirmation, audit, live updates, kind rejection messages with matching jobs | ✅ |
| F. Ask HIRA: rule-based engine (Hinglish, spell-correct, intents, BM25), own-data-only answers, logged-out limits, message to recruiter, accessible widget with mobile bottom sheet | ✅ |
| G. Evaluation: matching 18/20 tune, 16/20 holdout; Ask HIRA 44/44 tune, 35/44 holdout (see MATCHING.md and ASK_HIRA.md) | ✅ measured |
| H. Seed: every open job 5-15 applications across all stages, varied fit, blind and revealed jobs, rejection reasons, hiring-manager notes, knowledge entries | ✅ |
| I. Week 1 follow-ups: CI uses `npm ci`; hr_admin can create jobs (policy + tests) | ✅ (commit the updated package-lock.json first) |

## Week 3A: HIRA the recruiting coordinator, interviews, scorecards, offers

> Built 2026-11-22. In the build sandbox (SQLite, Python 3.10) the backend suite passed (the PostgreSQL-only exclusion-constraint and thread-concurrency tests are skipped there and run on your machine), ruff, TypeScript and ESLint were clean. Vitest, the Vite build and Playwright could not run in the sandbox, and `recharts` could not be installed there, so frontend items stay 🧪 until they pass on your machine.

| Item | Status |
| --- | --- |
| A. Interview plans per job (ordered rounds, duration, mode, pool, 1 or a panel), default plan, plan editor; interviewer skills, weekly working hours and blocked time (IST) | ✅ |
| B. HIRA scheduling: 3-5 slots, panel common time, 24 hours ahead, working hours, weekly load balancing; 30-minute holds; exclusion constraint + locked transactions; signed single-use email links; `.ics` invites and simulated links; 24 h / 1 h reminders via tick; reschedules (2, until 12 h before); decline with replacement; no-show; manual scheduling when HIRA is off; append-only activity log mirrored to the audit log | ✅ |
| C. Login briefing once per session (counts from the log, Needs you list, optional spoken version), HIRA activity page (KPIs, Recharts chart with table view, filters), HIRA image slots with initials fallback | ✅ |
| D. Scorecards from the job (skills + communication + problem solving), comments required for 1/2/5, independent until you submit, due 24 h after, chased, Needs you after 48 h, per-round summary in the candidate drawer | ✅ |
| E. Offers: draft, hiring manager then hr_admin approval (with reject reasons), branded demo PDF letter, send, accept by typed name (not an e-signature), decline, expiry, revoke; encrypted details; `offer_accepted` event for week 3B | ✅ |
| F. Seed: plans for every job, 15 interviewers with skills and hours, past and future interviews, submitted and overdue scorecards, offers in every state, 14 days of HIRA history | ✅ |
| Tests: slot rules, holds, constraint and concurrency (PostgreSQL), links, reminders, reschedules, declines, no-shows, scorecards, offers, briefing, allowed and denied for every new endpoint; Vitest and Playwright specs for the new screens | ✅ |

## Week 3B: one-click hire to onboard, leave, attendance, team calendar, HR assistant

> Built 2026-11-22. In the build sandbox (SQLite, Python 3.10) the backend suite passed (run in batches; the two PostgreSQL-only tests are skipped there), ruff, TypeScript and ESLint were clean. Vitest, the Vite build and Playwright could not run in the sandbox, so frontend items stay 🧪 until they pass on your machine. See `docs/HR.md`.

| Item | Status |
| --- | --- |
| A. One-click hire from an accepted offer in one transaction: Hired, employee record and ID, same login becomes employee (audited, sessions revoked), prorated leave, department checklist with owners and due dates, buddy rules, first-week plan, other applications withdrawn, openings down and job closed when filled; Welcome page; onboarding progress for manager, buddy and HR | ✅ |
| B. Leave policy engine as data per location (5 types, quota, monthly or yearly credit, proration, carry-forward cap, notice, backdating, max days, half days, documents, sandwich rule), holiday calendars, preview with day count, cancellation; manager then HR above a threshold; delegation; escalation after 48 hours with a Needs attention list; idempotent accrual and carry-forward | ✅ |
| C. Team calendar (team level, reasons only for the manager and HR) and clash warnings while applying and approving (inform, never block) | ✅ |
| D. Attendance: web check-in/out with office or remote, shift with late/early flags, missing check-out detection, regularisation approved by the reporting manager, monthly summaries for employee, manager and HR; no location tracking | ✅ |
| E. HR assistant in Ask HIRA: balance, apply leave with a confirmation card (never submits by itself), holidays, buddy/manager, onboarding, attendance, pending for me, policy answers with a source link; own data only | ✅ |
| E. Evaluation: 64 questions (typos, Hinglish), tuning 32/32, holdout 27/32 (84 %) | ✅ measured |
| F. Seed: 30 employees with managers and buddies, two locations with holiday calendars (demo data to verify), leave in every state incl. delegated and escalated, 30 days of attendance, three people mid-onboarding, one accepted offer ready to hire | ✅ |
| Tests: hire atomicity and rules, every leave rule, approvals, delegation, escalation, privacy, clash thresholds, attendance, assistant intents and confirmation card, HR settings, allowed and denied for every new endpoint; Vitest and Playwright specs for the new screens | ✅ |

## Week 4A: skill-gap career map, internal mobility, analytics, For recruiters page, demo mode

> Built 2026-11-23. In the build sandbox (SQLite, Python 3.10) the backend suite passed in batches (the two PostgreSQL-only tests are skipped there), ruff, TypeScript and ESLint were clean. Vitest, the Vite build and Playwright could not run in the sandbox, so frontend items stay 🧪 until they pass on your machine. See `docs/ANALYTICS.md`.

| Item | Status |
| --- | --- |
| A. Skill graph as data (`shared/skill_graph.json`: 126 skills with prerequisites, related skills and an effort label); "Jobs you're closest to" from the same week 2 scorer; per-job map (have with evidence, required missing, nice-to-have missing) and a learning path that respects prerequisites; links only from `shared/learning_links.json` (61 official documentation homepages), text only otherwise; "Your next role" for employees; profile resume upload (parsed, encrypted, replaceable, deletable) | ✅ |
| B. Internal mobility: jobs marked internal, external or both; internal jobs with the employee's match and one-click apply from the profile resume; the manager is told at Interview (configurable per location: Interview or Offer, never at application) and the rule is shown before applying; same pipeline, blind screening, HIRA and scorecards; internal hire updates department, designation, level and manager on the same record (audited, no new account) | ✅ |
| C. Analytics: time to hire and time in stage (median, 80th percentile), funnel conversion, source effectiveness (new application source field, seeded), offers and decline reasons, interviewer load and scorecard timeliness, HIRA automation, match band versus outcome (labelled synthetic); people: leave utilisation, absenteeism and late trends, onboarding completion, mobility; summary + table + chart, date and department filters, CSV export; role scoping | ✅ |
| D. Public `/for-recruiters` page: intro, Try it in 60 seconds, one plain-text section per company (no logos, no brand colours), How it is built with numbers read from the repository at build time, Honest limits, About me; linked in the career site header and footer | ✅ |
| E. Demo mode (off by default): Try-as buttons, "Demo data, resets nightly" banner, demo accounts cannot change password or email, invite or edit staff, move or delete in bulk; upload limits; nightly reset of demo data only, audited | ✅ |
| Tests: learning path and curated links, same score as the recruiter view, profile resume limits and deletion, internal visibility, manager notice at Interview, internal hire without a new account, analytics on known fixtures (medians, percentiles, conversion, offers, timeliness, HIRA, utilisation, absenteeism, late), scoping, CSV, demo mode; allowed and denied for every new endpoint; Vitest and Playwright specs | ✅ |

## Week 4B: free deployment, final audit, interview material

| Item | Status | Evidence |
| --- | --- | --- |
| `render.yaml`: free plan, Singapore, Dockerfile, migrate then one Daphne on `$PORT`, health check `/api/ping` | ✅ | `render.yaml`, `backend/Dockerfile` |
| Production settings: DEBUG refused, hosts and origins from `RENDER_EXTERNAL_HOSTNAME` + `FRONTEND_DOMAIN`, Secure HttpOnly Lax cookies, proxy SSL header, HSTS, `sslmode=require`, `CONN_MAX_AGE=0`, refuses to start without required variables | ✅ | `tests/test_ops.py` (subprocess with production env); `check --deploy` test runs where psycopg is installed |
| Health check with zero queries, also for the unknown `Host` Render's checker may send | ✅ | `core/middleware.py`, `test_health_check_works_whatever_host_the_platform_sends` |
| Tick and nightly behind `X-Tick-Secret` (constant-time); tick cheap when nothing is due; nightly answers at once and resets the demo in the background, never twice at once | ✅ | `test_ops.py`, `test_demo_mode.py` |
| Correctness without cron: holds, finished interviews, accrual, delegation, escalation and missing check-outs are caught up on read | ✅ | `tests/test_lazy_jobs.py`; list in `docs/DEPLOY.md` |
| `first_run_free`: btree_gist with a clear error, migrate, seed only an empty database, never reset real data | ✅ | `tests/test_first_run_free.py` |
| `vercel.json`: Render URL in one place, build fails on the placeholder on Vercel, SPA fallback with real 404, CSP allowing the Render WebSocket, security headers, immutable hashed assets | ✅ | `frontend/src/test/deploy.test.tsx` (run on your machine) |
| Wake-up notice with retries on 502/503 (and 504 for reads) | ✅ | `deploy.test.tsx` |
| `docs/DEPLOY.md`: every variable, secret commands, Neon, Render, Vercel, cron-job.org, updating, `pg_dump`, free-tier limits | ✅ | |
| Security sweep: no secrets tracked, `.env` and test output ignored, source maps off, every endpoint in the policy matrix | ✅ | `git ls-files` grep; `.gitignore`; `vite.config.ts`; `test_every_route_is_a_policy_view_with_known_actions` |
| Dependency audits (`pip-audit`, `npm audit`) | 🟡 | 2026-11-24 on your machine: `pip-audit` no known vulnerabilities. `npm audit` 6 (3 moderate, 1 high, 2 critical), every fix a major upgrade, so not forced (D-79): vitest/tinypool are dev-only and never shipped; react-router's open redirect is closed in our code (`src/lib/redirect.ts`); its SSR issue does not apply (no SSR); zod's issue needs oversized input to client-side forms. Planned: one upgrade task for vitest 5, react-router 7 and zod 4, about 1 day. |
| Prettier in CI | ✅ | 2026-11-24: `npm run format` then `format:check` clean on your machine |
| All-routes Playwright test: every route for every role, fails on console errors, failed requests, missing alt text, duplicate titles; public titles and descriptions unique, JobPosting JSON-LD, sitemap and robots | ✅ | `frontend/e2e/routes.spec.ts`; 2026-11-24 on your machine: Playwright 72 passed, 28 skipped on purpose, 0 failed |
| robots.txt disallows every signed-in area, read from `shared/policy.json` | ✅ | `test_robots_txt` |
| README for recruiters, `docs/career/` (resume bullets, 30 interview Q&A, demo script, LinkedIn post) | ✅ | |

## Prompt 1: six roles, profiles, resume-first registration, application form, companies, email

| Item | Status | Evidence |
| --- | --- | --- |
| Six roles; data migration hr_admin → hr (admin@demo.example → admin), hiring_manager → manager, reversible, no rows lost | ✅ | `accounts/migrations/0002_six_roles.py`, `tests/test_roles_admin.py` |
| Admin: user CRUD without hard delete, deactivate, assign staff roles, assign managers, companies, departments, locations; cannot see candidates' documents | ✅ | `test_roles_admin.py`, policy matrix (allowed and denied for every endpoint) |
| Profile for all six roles: details, password, photo, notification preferences; locked fields changed only by admin with an audited reason; candidate resume history | ✅ | `tests/test_profiles.py`, `frontend/src/test/prompt1.test.tsx` |
| Registration needs a resume (PDF/DOCX, same checks) and pre-fills the profile | ✅ | `test_auth.py`, `test_profiles.py` |
| Multi-step application form with progress, drafts, screening questions, Terms and Privacy pages; scorer never sees CTC, DOB, college or personal fields | ✅ | `tests/test_application_form.py`, `tests/test_fairness.py` |
| Five fictional companies, 25 seeded jobs with full job pages, footer note | ✅ | `tests/test_companies.py`, `test_seed.py` |
| Demo banner and login demo buttons removed; Try-as only on For recruiters | ✅ | `test_demo_mode.py`, `week4a.test.tsx` |
| Email: console, Gmail SMTP, Brevo/Resend API; templates; outbox and bell; limits, retries, allowlist, send log | ✅ | `tests/test_email.py` (SMTP and API mocked) |
| Backend suite on SQLite in the work sandbox | ✅ | 2026-11-25: 1726 passed, 3 skipped, 0 failed (2 PostgreSQL-only tests not run there) |
| Vitest, Playwright, Prettier, ESLint, typecheck and build on your machine | 🟡 | 2026-11-25: Prettier, ESLint, typecheck and build clean; Playwright 75 passed, 29 skipped on purpose, 0 failed; Vitest 107 of 108, the one failure (`vercel.json` did not serve `/terms` and `/privacy`) fixed afterwards, re-run pending |
| A real Gmail or Brevo send | ⏳ | Needs your App Password or API key (`docs/EMAIL.md`) |

## Prompt 2: hiring pipeline (shortlist, assignment, technical interview, HR round, offer, onboarding)

| Item | Status | Evidence |
| --- | --- | --- |
| Nine stages enforced in order on the server; recruiter up to "Send to HR", HR after; reject needs a reason; withdraw is the candidate's; `confirm: true` on every stage change; audit, HIRA log, email, bell and live board on every move (D-88) | ✅ | `applications/pipeline.py`, `tests/test_pipeline.py` (incl. the full API journey Applied → Employee) |
| Data migration of old stages (screening → shortlisted, interview → technical, accepted offers → onboarding), reversible, no rows lost | ✅ | `applications/migrations/0006_pipeline_stages.py`, `test_pipeline.py` |
| Blind screening reveals identity at Technical interview; fairness tests unchanged | ✅ | `test_blind.py`, `test_fairness.py` |
| Assignment round: 5 seeded templates, per-job template and pass mark, Send assignment email with the window, signed single-use link, window, server timer, autosave, auto-submit, one attempt, rule scoring, keyword marking and review override, analysis with sections, time per question, rank, percentile, signals and fit (D-89 to D-91) | ✅ | `assessments/`, `tests/test_assignments.py`, `frontend/src/test/prompt2.test.tsx` |
| Technical interview and HR round scheduled by HIRA (slot finder, holds, reminders, no overlaps), meeting link field with a marked placeholder (D-92) | ✅ | `interviews/coordinator.py`, `tests/test_hr_round.py`, `test_interview_api.py`, `test_scheduling.py` |
| HR "Hiring pipeline" queue and candidate page: HR round outcome, offer by HR (manager then HR approval), candidate accepts or declines with OK | ✅ | `hr/pipeline_views.py`, `test_hr_round.py`, `test_offers.py` |
| Joining documents: list by experience, PDF/JPG/PNG by bytes ≤ 5 MB, encrypted, masked numbers, approve / re-upload with reason / will submit after joining with due date (D-93) | ✅ | `hr/documents.py`, `tests/test_onboarding_documents.py` |
| Complete onboarding only when every document is resolved; employee ID, reporting manager, welcome email, leave balances and checklist in one transaction (D-94) | ✅ | `test_hire.py`, `test_onboarding_documents.py` |
| HIRA activity log and briefings include the new events | ✅ | `hira/activity.py`, `test_hira.py` |
| Seed: candidates at every stage, attempts in every state with signals, HR rounds, documents in every review state, one "will submit after joining", joiner@demo.example ready for Complete onboarding | ✅ | `seeding/pipeline.py`, `test_seed.py` |
| Policy matrix: allowed and denied for every new endpoint | ✅ | `test_policy.py`, `test_roles_admin.py` |
| Backend suite on SQLite in the work sandbox | ✅ | 2026-11-26: 1922 passed, 3 skipped, 0 failed; `check` clean, no missing migrations, ruff clean |
| Prettier, ESLint and TypeScript in the work sandbox | ✅ | 2026-11-26: all clean |
| Backend on your machine (PostgreSQL) | ✅ | 2026-11-26: `pytest` 1927 passed, 0 failed; ruff clean; `seed --reset` reports every stage, attempt state and document state |
| Vitest, Playwright and the Vite build on your machine | 🟡 | 2026-11-26, first run: Vitest 121 of 122, Playwright 70 passed and 2 failed (the note after Complete onboarding vanished on reload; the internal jobs test looked for the old wording); fixed. Second run after `seed --reset`: Playwright 76 passed, 32 skipped on purpose, 0 failed, including Complete onboarding → welcome → leave → approval → Ask HIRA. Vitest and the build after the fix: result pending |

## Prompt 3: login and work time, payroll, HIRA reports with a female voice

| Item | Status | Evidence |
| --- | --- | --- |
| Sign-in and sign-out recorded per session (no IP, device or location); daily first login, last logout, check-in, check-out, hours, late, early, absent, on leave (D-95, D-96) | ✅ | `hr/worktime.py`, `tests/test_worktime.py` |
| Work time page: own days, direct reports, admin everyone; filters and CSV | ✅ | `/worktime`, `test_worktime.py`, `frontend/src/test/prompt3.test.tsx` |
| Monthly pay entered by the manager with the hourly and daily rates shown before saving | ✅ | `payroll/services.py`, `test_payroll.py`, `prompt3.test.tsx` |
| Monthly payroll: paid days, LOP days, holidays, hours, overtime switch (off by default), rounding half up to the paisa, all rules in `payroll/rules.py` (D-97) | ✅ | `test_payroll.py` |
| Review, adjustments with audited reasons, Finalise with OK, lock, admin-approved corrections (D-99) | ✅ | `test_payroll.py` |
| Payslips read only for employees, demo PDF, encryption at rest, visible to the employee, their manager and admin only (D-98) | ✅ | `test_payroll.py` |
| Payroll charts (team cost, paid versus LOP days, hours) with a table view | ✅ | `/payroll`, `prompt3.test.tsx` |
| HIRA role briefings for recruiter, HR and manager with counts only; female voice with fallbacks, saved per user; Play, Pause, Mute; HIRA is "she" (D-100) | ✅ | `hira/reports.py`, `tests/test_hira_reports.py`, `lib/voice.ts`, `prompt3.test.tsx` |
| Seed: three months of attendance and sign-ins, pay for everyone but new joiners, two finalised months, last month a draft, one correction waiting | ✅ | `seeding/payroll.py`, `test_seed.py` |
| Backend suite on SQLite in the work sandbox | ✅ | 2026-11-26: every test file passed (run in batches); ruff clean; no missing migrations |
| Vitest, Playwright and the Vite build on your machine | 🧪 | Not runnable in the sandbox; Prettier, ESLint and TypeScript clean there |

## Prompt 4: For recruiters page, HIRA tour guide, corporate design

| Item | Status | Evidence |
| --- | --- | --- |
| For recruiters page generic for any company: no real company names (blocklist test), eight sections in order with a menu and active highlight, one h1 (D-101) | ✅ | `ForRecruitersPage.tsx`, `src/test/prompt4.test.tsx`, `e2e/week4a.spec.ts` |
| Demo buttons only on that page (when demo mode is on) | ✅ | `prompt4.test.tsx`, `week4a.test.tsx` |
| Contact form to the email in `shared/brand.json` through the email service, rate limited, honeypot and minimum time (D-102) | ✅ | `core/contact.py`, `tests/test_prompt4.py` |
| HIRA tour: one per role (5 to 8 steps), first sign-in, skip and resume, server-stored, keyboard and focus, reduced motion, bottom sheet on phones, "Take the tour again" (D-103) | ✅ | `TourGuide.tsx`, `lib/tours.ts`, `accounts/tour.py`, `test_prompt4.py`, `prompt4.test.tsx`, `e2e/design.spec.ts` |
| Corporate design pass (look only), logo slot for header, emails and favicon (D-104) | ✅ | `index.css`, `tailwind.config.ts`, `ui.tsx`, `BrandMark.tsx`, `test_prompt4.py` |
| Every main page at 320, 390, 768, 1280 and 1920 px with no element wider than the screen, axe clean | 🧪 | `e2e/design.spec.ts` (Playwright, run on your machine) |
| Backend suite, ruff, Prettier, ESLint, TypeScript in the work sandbox | ✅ | 2026-11-26: all clean |
| Vitest, Playwright and the Vite build on your machine | 🟡 | 2026-11-26: Prettier, ESLint, typecheck and build clean; Vitest 140 of 140; Playwright 57 passed, 39 skipped, 28 failed. Causes fixed afterwards: the text logo's letter made the home link's visible text differ from its name (axe), the plain background let axe measure two low-contrast spots the old gradient had hidden (404 number, faded board columns), the payroll charts widened the page at 320 px, the For recruiters meta description was too long and its menu did not mark a clicked section, and three tests still expected old wording. Second run: 81 passed, 40 skipped, 3 failed. Causes fixed afterwards: at 320 px /payroll was 955 px wide because the payroll table's screen-reader-only labels are positioned and escaped their scroll box (scroll boxes are now positioned so they clip them), and the staff and audit tables and the outbox email body scroll sideways but could not be reached by keyboard (now focusable named regions). Third run: Vitest 139 of 140, the contact-form test timed out typing key by key under load (it now pastes the text and allows 15 s; no app change), Playwright not reached. Fourth run: Vitest passed; Playwright 83 passed, 40 skipped, 1 failed: admin /payroll took over 15 s because every read recomputed each draft person by person (1,268 queries and 108 writes for the history chart). Drafts are now recomputed a month at a time and saved only when a figure changes (86 queries, no writes); the responses are identical. Fifth run: 83 passed, 40 skipped, 1 failed: the tour test asked the server before the skip had been saved (the test now waits for that request; no app change). Re-run pending |

## Prompt 5: real email delivery, forgot password for every role

| Item | Status | Evidence |
| --- | --- | --- |
| Gmail SMTP (`smtp.gmail.com`, 587, TLS) from `backend\.env` only; `api` and `console` kept; From "TalentPath <address>" with Reply-To | ✅ | `notifications/delivery.py`, `config/settings.py`, `.env.example`, `tests/test_prompt5.py` |
| Every operation that notifies someone also emails them, after the commit, in the background (D-105); list in `docs/EMAIL.md` | ✅ | `test_prompt5.py` (wiring and no opt-outs), `test_email.py` |
| Fake and reserved domains stay in the outbox; allowlist; limits and daily cap keep extras queued; retries; no secrets in logs or errors (D-106) | ✅ | `test_prompt5.py`, `test_email.py` |
| Email log for admin only (sent, queued, held, failed, reason) | ✅ | `OutboxPage.tsx`, `test_prompt5.py` |
| `python manage.py send_test_email --to <address>` | ✅ | `notifications/management/commands/send_test_email.py`, `test_prompt5.py` |
| Forgot password for all six roles and admin-created staff: same answer for every email, per-IP and per-email limits, single-use 30-minute hashed links, friendly page for expired, used or changed links, strength meter, sessions signed out, "password changed" email, audit; deactivated and demo accounts refused (D-107) | ✅ | `accounts/tokens.py`, `accounts/views.py`, `ResetPasswordPage.tsx`, `test_prompt5.py`, `src/test/prompt5.test.tsx` |
| Change password from Profile (current password, same email) | ✅ | existing, `test_profiles.py`, `test_prompt5.py` |
| A real email through Gmail | 🧪 | needs your App Password in `backend\.env`: run `send_test_email` on your machine |
| Vitest and Playwright on your machine | 🟡 | not run in the work sandbox (the Windows `node_modules` cannot start Vite there) |

## Prompt 6: glassmorphism redesign with animation (look only)

| Item | Status | Evidence |
| --- | --- | --- |
| Tokens in one place: colours as variables (light, dark, on a photo), three glass levels, scrim, fonts (Inter, Plus Jakarta Sans, self-hosted), 8 px grid (D-108, D-109) | ✅ | `tailwind.config.ts`, `src/index.css`, `docs/DESIGN.md` |
| Fallbacks: no backdrop-filter, OS "reduce transparency" and a Profile toggle give solid surfaces; dark mode follows the system by default with a Profile choice; "Reduce motion" toggle (D-110) | ✅ | `src/lib/appearance.ts`, `AppearanceCard.tsx`, `public/boot.js`, `prompt6.test.tsx` |
| Backgrounds per page group with portrait copies, sized WebP copies (never upscaled), preload of the current page's photo, gradient when missing, home crossfade while scrolling (D-111) | ✅ | `scripts/optimise-images.mjs`, `public/backgrounds/generated/`, `Backdrop.tsx`, `build/bootData.ts`, `prompt6.test.tsx` |
| Layout: collapsible glass sidebar and mobile drawer, glass top bar (title, page search, bell, profile menu), glass KPI, chart and table cards, forms with labels on the border, centred auth card, glass dialogs, pipeline columns and job cards | ✅ | `AppShell.tsx`, `PublicLayout.tsx`, `ui.tsx`, `Dialog.tsx`, `AuthCard.tsx`, `JobCard.tsx`, `PipelineBoardPage.tsx` |
| Motion (framer-motion, pinned): page transitions, reveals, count-ups, charts drawing in, modal scale-in, toasts, confetti for a new employee, HIRA floating; transform and opacity only; nothing with reduced motion (D-112) | ✅ | `components/motion.tsx`, `src/index.css` |
| HIRA poses mapped (welcome, explain, point-right, report, attention, concerned, celebrate, thinking, calendar, documents, handover, avatar) with sized transparent copies and the fallback chain | ✅ | `HiraAvatar.tsx`, `lib/images.ts`, `docs/DESIGN.md` |
| Every page of every role at 320 to 1920 px, light and dark: no overflow, one h1, axe clean | 🧪 | `e2e/design.spec.ts` now runs both modes; run on your machine |
| Review screenshots per role (phone and desktop, light and dark) in a git-ignored folder | 🧪 | `e2e/screenshots.spec.ts`, `npm run screenshots` |
| framer-motion, the two fonts and sharp in `package.json` | 🟡 | npm is blocked in the work sandbox: you run the `npm install` line in START_HERE |
| Vitest, Playwright and the Vite build on your machine | 🟡 | 2026-11-27 first run: build OK; Vitest 140 of 158 (all 18 from one cause: framer-motion's in-view hook needs IntersectionObserver, which the test browser lacks; replaced by a guarded hook), Playwright 9 failed (text without a colour class stayed dark on the photo, a table and a pill on too-thin glass, and the onboarding test not skipping when the demo joiner had moved on). Fixed; axe clean afterwards on the pages checked in the sandbox in light and dark. Re-run pending |

## Playwright suite: green and self-contained

| Item | Status | Evidence |
| --- | --- | --- |
| Own database per run: global setup drops and re-creates `talentpath_e2e` (refuses names not ending in `_e2e`), migrates, seeds with `--reset`, starts Django on :8001; Vite on :5174 proxies there; emails stay in the outbox (D-113) | ✅ | `e2e/global-setup.ts`, `backend/e2e_database.py`, `playwright.config.ts`, `docs/E2E.md` |
| Order-safe: one worker in file order; data-changing tests stay serial and desktop-only | ✅ | `playwright.config.ts` |
| Contrast on glass: light glass 92/93/96 %, nested 92 %; ghost buttons straight on a photo use the photo colours (D-114) | ✅ | `src/index.css`, `docs/DESIGN.md`; sandbox axe over every role's main pages at 320/390/1280 px, light and dark: 0 violations |
| HIRA briefing assertion matches the stable start of the sentence | ✅ | `e2e/week3.spec.ts` |
| Two consecutive full runs on your machine | 🟡 | Not runnable in the work sandbox (no Postgres, Vite cannot start there); run `npm run e2e` twice |

## Prompt 7: white frosted glass, data loading, email delivery, admin account

| Item | Status | Evidence |
| --- | --- | --- |
| White frosted glass: floating glass sidebar and top bar inset from the edges, white 60/68/74 % glass with a white rim, light scrim and dark text on photos, glass secondary and icon buttons, glass fields, brighter active menu pill with an accent bar; dark mode with navy glass; reduce transparency and reduce motion still solid/still (D-117) | ✅ | `src/index.css`, `AppShell.tsx`, `PublicLayout.tsx`, `ui.tsx`, `docs/DESIGN.md` |
| Every page of every role at 390 and 1280 px, light and dark: one h1, no overflow, axe clean; main pages at 320 to 1920 px | ✅ | `e2e/allPages.spec.ts`, `e2e/design.spec.ts` (run in the sandbox against a seeded backend, see below) |
| Data: every page of every role swept for failing API calls on fresh data (none besides the two intended signed-out checks); "In interviews" on the staff overview read a pipeline status that no longer exists (always 0), now technical plus HR round; every query failure shows a retry message, empty lists an empty state ("You haven't applied yet. Browse jobs"); a new registration shows the parsed resume in the profile at once (checked in a browser); a stray "(" after a company name in parsed experience removed (D-118) | ✅ | `StaffOverview.tsx`, `ui.tsx` (ErrorNote retry), `accounts/prefill.py`, `src/test/prompt7.test.tsx` |
| Playwright check that fails on any 4xx or 5xx API response on every page, except the signed-out checks | ✅ | `e2e/apiErrors.ts`, `e2e/allPages.spec.ts` (and `routes.spec.ts`) |
| Email cause found: `EMAIL_ALLOWLIST` in `backend\.env` held every email not addressed to one other inbox; the line is commented out. Setup reported as set/missing by `send_test_email` and the Email log; local queue worker with `runserver`; BOM-safe `.env`; App Password spaces ignored (D-115) | ✅ | `notifications/delivery.py`, `notifications/apps.py`, `config/settings.py`, `docs/EMAIL.md`, `tests/test_prompt7.py` |
| `send_test_email` to a real Gmail inbox | 🟡 | The work sandbox cannot reach smtp.gmail.com; run it on your machine (START_HERE) |
| `bootstrap_admin`: hidden prompt typed twice, password rules, create or confirmed upgrade, sessions signed out, audited; no password argument or variable (D-116) | ✅ | `seeding/management/commands/bootstrap_admin.py`, `tests/test_prompt7.py` |
| Admin pages admin-only (policy and API) | ✅ | `tests/test_prompt7.py` |
| Full Playwright suite, twice in a row from fresh data (sandbox: SQLite backend seeded with `seed --reset`, frontend bundled from source, Chrome) | ✅ | 2026-12-07: run 1 and run 2 each 91 passed, 0 failed, 61 skipped. The skips are the phone copies of desktop-only tests, the opt-in screenshots, and 10 data-dependent desktop tests whose state the current seed no longer produces for the demo accounts (for example the demo candidate's technical interview is already completed); not fixed here |
| Reduced motion turns transitions off completely (not 0.01 ms): a button caught mid-colour-change failed axe 1 time in 14 | ✅ | `src/index.css`; the same test then passed 25 of 25 |
| Vitest (unit tests, including `src/test/prompt7.test.tsx`) and the Playwright suite on your machine against Postgres | 🟡 | Vite and Vitest cannot run in the work sandbox; run `npm test` and `npm run e2e` |

## Prompt 8: AI foundation (provider adapter, pgvector, orchestrator, safety, evaluation) and person lifecycle

| Item | Status | Evidence |
| --- | --- | --- |
| Person lifecycle Applied to Exited with safe back-fill; offer accepted makes Hired, first joining document Onboarding, Complete onboarding Active employee, HR-only exit with date and reason (D-119) | ✅ | `accounts/lifecycle.py`, `accounts/signals.py`, `accounts/migrations/0006_lifecycle.py`, `tests/test_lifecycle.py` |
| Hiring record carried into the employee profile; recruiter-only data hidden unless HR grants access, reads audited (D-120) | ✅ | `accounts/hiring_record.py`, `accounts/people_views.py`, `tests/test_lifecycle.py` |
| Provider adapter: fake (default, tests), Anthropic, Gemini, OpenAI-compatible; chat with tools and streaming, embeddings; one network choke point blocked in tests (D-121) | ✅ / 🟡 | `ai/providers/`, `tests/test_ai.py`. The real providers were not called (no key, no network) |
| Admin AI settings: switches, caps, monthly budget with auto shut-off, timeout, retries, circuit breaker, silent fallback, audited; `/admin/ai` page | ✅ | `ai/control.py`, `AiAdminPage.tsx`, `tests/test_ai.py`, `src/test/prompt8.test.tsx` |
| pgvector migration with a clear error, labelled knowledge chunks, labels filtered before ranking, BM25 fallback, `ai_reindex` (D-124) | ✅ / 🟡 | `ai/migrations/0001_initial.py`, `ai/retrieval.py`, `tests/test_ai.py`. Run on SQLite here; the pgvector test runs only on PostgreSQL; the Docker image was not built here |
| Orchestrator with six specialist agents, role-scoped tools, server validation, ownership re-checks, proposal cards with Confirm, limits, encrypted clearable memory (D-122) | ✅ | `ai/orchestrator.py`, `ai/agents.py`, `ai/tools.py`, `tests/test_ai.py` |
| One chat for every role: streaming, proposal cards, "AI generated" label, "Use basic mode", consent notice; unchanged when AI is off | ✅ | `AskHira.tsx`, `HiraAi.tsx`, `lib/ai.ts`, `src/test/prompt8.test.tsx` |
| Safety: data blocks, hidden text removed, refusals, redaction, salary only through the own-payslip tool, output and number checks, consent with version and withdrawal, audit without prompts (D-123) | ✅ | `ai/safety.py`, `tests/test_ai.py` |
| 33 red-team attacks (including instructions hidden in a resume and invisible Unicode) pass against an obedient fake model | ✅ | `ai/evals/redteam.json`, `tests/test_ai.py::test_red_team_set_passes`, `docs/AI_EVALS.md` |
| `run_ai_evals`: routing, tool calls, answer facts, red team, latency, cost; fake in CI, real provider by hand | ✅ / 🟡 | `ai/evals/`, `docs/AI_EVALS.md` (fake provider only; no real-provider numbers exist yet) |
| `docs/AI_ARCHITECTURE.md` with the diagram | ✅ | |

## Prompt 9: HIRA as career coach (candidates) and copilot (recruiters)

| Item | Status | Evidence |
| --- | --- | --- |
| Which jobs fit me, from the deterministic scorer and skill-gap map; company profiles added to public knowledge search | ✅ | `ai/coach.py`, `ai/tools_hiring.py`, `ai/retrieval.py`, `tests/test_ai_hiring.py` |
| Resume feedback on the candidate's own resume: matched/missing skills, weak bullets with copyable rewrites, formatting tips; nothing edited | ✅ | `ai/coach.py`, `ResumeFeedbackPanel` on the career skill map |
| Practice interview: 5 to 8 questions from the job's skills and level, one at a time, text or browser voice input, rubric feedback, summary; private to the candidate (D-127) | ✅ | `ai/questionbank.py`, `MockInterview`, `/practice`, `src/test/prompt9.test.tsx` |
| Interview prep for own rounds, without assignment questions or scorecards; application status with next steps; withdraw only through a card | ✅ | `ai/coach.py`, `tests/test_ai_hiring.py` |
| Job description writer (long format, drafts into empty fields only), inline wording check before publishing | ✅ | `ai/copilot.py`, `JobFormPage.tsx` |
| Bias word list with the listed examples and alternatives | ✅ | `ai/copilot.py` (`BIAS_TERMS`), `tests/test_ai_hiring.py` |
| Candidate summary from parsed skills, experience and the score's explanation; blind-safe; counterfactual test (D-126) | ✅ | `ai/copilot.py`, `ApplicationDrawer.tsx`, `tests/test_ai_hiring.py`, `docs/AI_EVALS.md` |
| Message drafts (shortlist, assignment, interview, kind rejection), sent through the email service after Confirm | ✅ | `ai/copilot.py`, `MessageDraftPanel` |
| Interview kit per round, saved after Confirm, then editable (D-129) | ✅ | `InterviewKit`, `InterviewPlanPage.tsx` |
| Natural-language scheduling ("technical round for candidate 7F3A next week") as a card using the scheduler's clash checks | ✅ | `ai/copilot.py`, `ai/tools_hiring.py` |
| Eval sets: 40 coach, 40 copilot, 12 new injection attacks (44 red-team cases in all); measured results in docs/AI_EVALS.md | ✅ / 🟡 | Fake provider only. First run: coach tools 35/40, copilot tools 38/40, facts 5/7, red team 43/44; after two bug fixes, one case fix and wider tool descriptions every case passes (coverage, not a held-out number) |
| Real-provider evaluation and counterfactual rewording check | 🟡 | Needs a key: `python manage.py run_ai_evals --provider anthropic` |

## Prompt 10: HIRA for HR, new joiners and employees

| Item | Status | Evidence |
| --- | --- | --- |
| Structured fictional handbook (10 chapters plus HR-only procedures) with access labels; answers cite the section and link; "not covered" offers a Question for HR after Confirm (D-130, D-131) | ✅ | `hr/handbook.py`, `hr/tickets.py`, `ai/tools.py`, `tests/test_ai_people.py` |
| HR assistant: onboarding tracker, rule-based document checker (types, due dates, expiry, typed name vs profile), compliance flags, open questions (D-132) | ✅ | `hr/compliance.py`, `ai/tools_people.py`, **Compliance** page, **Document check** panel |
| Offer letter: HIRA drafts only the welcome paragraph and role summary; template, pay and approvals unchanged (D-133) | ✅ | `offers/drafting.py`, `offers/services.py`, `offers/letter.py`, offer page **Letter text** |
| Onboarding guide for joiners and new employees; nightly reminders through the notification and email service | ✅ | `ai/tools_people.py`, `hr/compliance.py` (`send_onboarding_reminders`), `core/tasks.py` |
| Employee self-service: leave in words, cancel, forgot check-out, payslips, why pay changed, learning, holidays, buddy and manager (D-134) | ✅ | `ai/tools_people.py`, `tests/test_ai_people.py` |
| Evals: 40 HR, 40 employee (typos, Hinglish), 20 onboarding including attacks; measured in docs/AI_EVALS.md | ✅ / 🟡 | Fake provider only; first run failed a number of cases (runner bug, routing words, typos, a stemming bug, a copilot regression), all fixed on the same cases: coverage, not a held-out number |
| Rule-based HR assistant holdout re-measured with the new handbook | 🟡 | 25 / 32 (was 27 / 32), docs/HR.md section 6 |
| Real-provider evaluation | 🟡 | Needs a key: `python manage.py run_ai_evals --provider anthropic` |

## Prompt 11: manager insights, performance-based payroll, admin audit agent

| Item | Status | Evidence |
| --- | --- | --- |
| Goals and quarterly reviews: self-review, manager ratings and comment, HR calibration and approval; employee sees the final review only (D-136) | ✅ | `performance/`, `/performance`, `tests/test_performance_payroll.py` |
| HIRA drafts SMART goals and the manager's comment, never a rating (D-137) | ✅ | `performance/services.py`, `ai/tools_insights.py` |
| Manager insights: approved reports over the own team, workload signals with ranges, pending approvals (D-139) | ✅ | `performance/insights.py`, `/team/insights`, profile **My workload signals** |
| Performance bonus: rating table, attendance condition, cap, traceable line items (D-140) | ✅ | `payroll/bonus.py`, `payroll/rules.py`, payslip page |
| Payroll order manager → HR → admin, locking, admin-approved corrections (D-141) | ✅ | `payroll/services.py`, `/payroll` |
| Anomaly flags and the HR/admin queue; every flag decided before HR approves (D-142) | ✅ | `payroll/anomalies.py` |
| Admin audit agent: report templates, access review, payroll monitoring, deactivation card (D-143) | ✅ | `accounts/admin_reports.py`, `/admin/reports` |
| For recruiters "About HIRA" and docs/PERFORMANCE_AND_PAYROLL.md | ✅ | `ForRecruitersPage.tsx` |
| Evals: 40 manager and 30 admin cases with attacks, measured in docs/AI_EVALS.md | ✅ / 🟡 | Fake provider only; first run: manager tools 25/30, facts 20/25, admin tools 18/19, one Prompt 8 case broken; fixed by tool descriptions on the same cases (coverage, not held-out) |
| Real-provider evaluation | 🟡 | Needs a key |

## Prompt 12: Apply with HIRA (conversational job application)

| Item | Status | Evidence |
| --- | --- | --- |
| "Apply with HIRA" beside Apply on every open job; full-screen chat sheet on phones | ✅ | `JobDetailPage.tsx`, `ApplyChatPage.tsx` |
| One field schema for form and chat; same draft, same validation and submission service (D-144) | ✅ | `shared/application_schema.json`, `applications/schema.py`, `applications/submit.py`, `lib/applySchema.ts` |
| Sign-up by email code inside the chat; password only in a secure field (D-147) | ✅ | `applications/apply_chat_views.py` |
| Resume first, extracted checklist, one question at a time, read-back, go back, change my CTC (D-149) | ✅ | `applications/hira_apply.py` |
| Model on: structured output validated against the schema; model off: rules with chips; both pass the same conversations | ✅ | `model_understand`, `rule_value`; AI_EVALS.md |
| English, Hindi and Telugu (script or English letters); microphone with editable text | ✅ / 🟡 | Rules understand common words only; a real model would need its own measurement |
| Fit preview, review card (same layout as the form), Submit only by the candidate's button, similar jobs | ✅ | `ApplicationReview.tsx` |
| Save and continue later: drafts kept 14 days, signed resume-later link | ✅ | `LaterView`, nightly purge |
| Fairness and privacy: no forbidden questions, knock-out rules by the recruiter, transcript encrypted, candidate-only, 90 days (D-145, D-146, D-148) | ✅ | `tests/test_prompt12.py` |
| Recruiter analytics per job: channel, completion, median time, stopping point | ✅ | `analytics/metrics.py` `apply_channels` |
| 81 scripted conversations in both modes | ✅ / 🟡 | Fake provider for "model on" |
| Two PostgreSQL-only bugs from earlier prompts, found by running the full suite on PostgreSQL: HR payroll approval locked a nullable join (now `FOR UPDATE OF` the run only), and a proposal card longer than 300 characters (the text is now unlimited, migration `ai/0003`) | ✅ | `payroll/services.py`, `ai/models.py` |

## Prompt 13: complete UI (palette, floating glass, page backgrounds, climbing hero, HIRA)

| Item | Status | Evidence |
| --- | --- | --- |
| Midnight teal, pearl and lime palette in one place; lime never text on pearl; contrast recomputed (D-151) | ✅ | `shared/brand.json`, `src/index.css`, `tailwind.config.ts`, docs/DESIGN.md |
| Pearl-white floating glass (three levels), teal dark glass, solid fallbacks | ✅ | `src/index.css` |
| Lime primary buttons, glass secondary and icon buttons, lime active menu bar, lime progress | ✅ | `ui.tsx`, `AppShell.tsx` |
| One persistent background with a 600 ms crossfade, portrait photos, prefetch of the likely next photo (D-152) | ✅ | `Backdrop.tsx` |
| "Climb to your career peak" hero: parallax layers, tunable milestones, climber, feature bar, How it works (D-153) | ✅ | `HeroClimb.tsx`, `src/data/hero-milestones.json`, `HomePage.tsx` |
| Image script for hero cut-outs and department photos | ✅ | `scripts/optimise-images.mjs` |
| HIRA: round floating button, avatar on her messages, Apply with HIRA phases | ✅ | `AskHira.tsx`, `ApplyChatPage.tsx` |
| Lime confetti for a new employee | ✅ | `motion.tsx`, `WelcomePage.tsx` |
| Every page at 320 to 1920 px, light and dark, axe clean | 🟡 | Checked in a sandbox build with mocked data (see the Prompt 13 report); the Playwright design and screenshot runs need your machine |
| Lighthouse on the mobile home page | ❌ | Not run here |
| Tailwind class scanner bug from Prompt 12 fixed: `!field.required` in `applyForm.ts` was read as an `!important` class and overrode theme text colours (D-155) | ✅ | `src/lib/applyForm.ts`, `blocklist` in `tailwind.config.ts` |
| Existing unit tests | 🟡 | A stand-in runner here passed shell, pages, prompt2, prompt3, prompt6, prompt8, prompt12, week2 and forms. week3b had 1 axe failure (`heading-order` on /hr/policies) that failed the same way on the last commit; the handbook flip-book (UI Part 2) gives every chapter an h3, and week3b now passes. Suites that use `vi.mock` (prompt1 and others) and the For recruiters tests need the real `npm test` |

## UI Part 2: signature motion and interactive sections

| Item | Status | Evidence |
| --- | --- | --- |
| Logo intro (once per session, skippable, 2.3 s, session flag for screenshots) | ✅ | `components/HomeMotion.tsx` |
| Hero: skill chips around the mountain, featured role switcher (real jobs, pause, keyboard), live ticker from the API | ✅ | `HomeMotion.tsx`, `HeroClimb.tsx`, `GET /api/public/stats` |
| Jobs: shortlist tray and compare (up to 3), Find your path, Top roles this week, department strips | ✅ | `Shortlist.tsx`, `JobsSections.tsx`, `lib/shortlist.ts` |
| Shortlist saved on the server for signed-in people | ❌ | Saved per person in this browser instead (D-157): it needs a write endpoint, which this task did not allow |
| Marquee dividers, flip-book (hiring journey and handbook), footer call to action | ✅ | `FlipBook.tsx`, `data/hiring-journey.json`, `PublicLayout.tsx`, `PoliciesPage.tsx` |
| Profile hero (completeness ring, chips, career map preview), Today on TalentPath, slot booking card, resume before and after slider | ✅ | `RoleSections.tsx`, `SlotPicker.tsx`, `HiraCopilot.tsx` |
| Recruiter flip cards and Top candidates stack; HR document paths; manager team presence and heatmap; payslip receipt with HIRA's note; admin health tiles and anomalies | ✅ | `RoleSections.tsx`, `GET /api/attendance/team/days` |
| Read-only endpoints and filters with policy tests (D-156) | ✅ | `backend/tests/test_ui_part2.py` (10 tests) and the policy matrix: run here on SQLite |
| New unit tests: shortlist (add, remove, persist, per person, compare limit 3), switcher (auto-advance, pause, keyboard), flip-book fallback, compare slider keys | ✅ | `src/test/uipart2.test.tsx`, 8 tests passed with a stand-in runner |
| Motion catalogue in docs/DESIGN.md | ✅ | |
| `frontend/vercel.json` served no app for `/practice`, `/performance` and `/team/...` (pages from Prompts 9 and 11), so a refresh there would 404 on Vercel; the three sections are added | ✅ | `src/test/deploy.test.tsx` |
| Playwright run (your PC): 96 passed, 4 failed. Fixed: the "Apply with HIRA" link's hidden label did not match its visible words (axe `label-content-name-mismatch`, from Prompt 12); "Today on TalentPath" faded in under Reduce motion, so axe could measure half-transparent text; `e2e/design.spec.ts` now ignores decorative layers clipped by a parent that fits the screen (hero clouds and climber, marquees), while the page-width check stays | 🟡 | Re-run `npx playwright test` to confirm |
| axe at 320 to 1920 px light and dark, Lighthouse, Playwright screenshots | 🟡 | Checked in a sandbox build with mocked data where possible; the real runs need your machine |

## Demo data for every operation (seed_demo)

| Item | Status | Evidence |
| --- | --- | --- |
| Cause found first: dev (`talentpath`) and e2e (`talentpath_e2e`) are separate and e2e cannot reset dev; `migrate` adds no demo data; `first_run_free` never seeds once a real account exists; old `seed --reset` deleted real people's applications to demo jobs; the payroll seed could write your real admin into demo runs | ✅ | `docs/DEMO_GUIDE.md` (first table); reproduced here on Postgres before the fix |
| `python manage.py seed_demo` (idempotent), `--reset`, `--status` | ✅ | `seeding/management/commands/seed_demo.py`, `seeding/complete.py`, `seeding/demo_status.py` |
| Reset touches demo rows only; transaction plus before/after fingerprint of every real account and what it owns; real-linked demo jobs and accounts kept | ✅ | `seeding/demo_safety.py`; `tests/test_seed_demo.py` uses `akhimarepalli666@gmail.com` as the real admin and a forced bug to prove the rollback |
| Data plan met: 5 companies; 1 admin, 2 HR, 3 recruiters, 5 managers, 32 employees, 61 candidates; 25 open + closed, draft and internal jobs; all 11 stages; 129 days of attendance; leave in 4 states; goals and reviews; 3 finalised payroll months, a draft, a run with an open flag; HIRA and assistant history; notifications and outbox | ✅ | `seed_demo --status` on a fresh Postgres database here (all "ok") |
| Admin dashboard "Demo data" box with Reset (admin only, type RESET, needs DEMO_MODE and a real admin) | ✅ | `components/DemoDataBox.tsx`, `GET/POST /api/admin/demo-data` (D-160), policy matrix entries |
| Tests | ✅ | Backend: `tests/test_seed_demo.py` (6), `test_policy.py`, `test_demo_mode.py`, `test_seed.py`, `test_companies.py`, `test_lifecycle.py`, `test_first_run_free.py` on Postgres here. Frontend: `src/test/demodata.test.tsx` (3) passed with the real vitest on the device VM |
| Full backend suite and the Playwright suite after this change | 🟡 | Not run end to end here; please run `pytest` and `npm run e2e` |

## UI Part 3: the TalentPath story, For recruiters redesign, tour endings

| Item | Status | Evidence |
| --- | --- | --- |
| UI Prompts 1 and 2 built before starting | ✅ | Sections above |
| 60 s story film: 8 scenes, pan and zoom, cut-out people, HIRA (welcome, documents, celebrate), glass cards, second-person captions, step bar with the hero's milestone names | ✅ | `components/StoryFilm.tsx`, `lib/story.ts` |
| Player: Play/Pause, Previous, Next, Replay, Skip, clickable steps, keyboard; full-screen modal from the home hero and For recruiters; inline muted autoplay that pauses off screen or in a hidden tab | ✅ | `StoryModal.tsx`, `src/test/uipart3.test.tsx` |
| Reduce motion slideshow, portrait phone frame with focal points, gradient fallback, 2 scenes preloaded and the rest lazy | ✅ | same |
| Story pictures sized and cut out (`npm run images` now covers `public/story/`) | ✅ | `scripts/optimise-images.mjs`, `public/story/generated/` (made here with the same algorithm; originals untouched) |
| For recruiters: sticky glass section menu with scroll-spy, phone "3 of 12" bar, replaceState hash, scroll-snap proximity, one H1 and an H2 per section, alternating rows, 12 sections in the asked order | ✅ | `ForRecruitersPage.tsx`, `RecruiterSections.tsx`, `lib/sectionSpy.ts` |
| Architecture diagram in code; quality numbers counted from the repository | ✅ | `ArchitectureDiagram`, `virtual:repo-facts` |
| Product screenshots in `public/for-recruiters/` | 🟡 | The script exists (`npm run shots:recruiters`, needs Docker and the e2e database) but was not run here: the page shows drawn placeholder windows until you run it |
| Tours: every role ends at For recruiters ("Open it now" / "Finish tour"); new visitor tour ending with "Watch the story" | ✅ | `lib/tours.ts`, `TourGuide.tsx`, `VisitorTour.tsx` |
| Company-name blocklist test kept and widened (page, meta, story captions, tours) | ✅ | `prompt4`, `week4a` and `uipart3` tests |
| Unit tests | ✅ | Real vitest on the device VM: uipart3 (8), prompt4 (9), week4a (14), pages (10), uipart2 (8), prompt6 (8), prompt8 (9), prompt1 (6), shell (12), demodata (3) all passed. Not the whole suite |
| axe | ✅ | Sandbox build with mocked data: /for-recruiters at 320, 390, 1280 and 1920 px, light and dark, the story modal (desktop and phone) and the visitor tour: clean. Fixed on the way: the home marquee's outline words failed contrast at 390 px (stroke now 60 %) |
| Lighthouse, Playwright suite | ❌ | Not run here: please run `npm run e2e` (week4a's For recruiters test now checks the phone bar on the mobile project) |

### Story with complete scenes, image audit, navbar strip (front end only)

| Item | Status | Notes |
| --- | --- | --- |
| Story player uses the eight complete scene pictures only | ✅ | No person or HIRA layer. Card spot, caption side, phone crop and pan per scene in `lib/story.ts`; missing picture gives a teal gradient with the coded card |
| WebP sizes regenerated | ✅ | 640, 1080 and 1344 px per scene (the originals are 1344 px). `npm run images` now sizes only `scene-N-*` |
| Image audit | ✅ | Table in docs/DESIGN.md. Fixed: the phone hero sky (was stretched 2.9 x), the story `sizes`, alt text on scenes. Not fixable without bigger files: backgrounds and hero sky at 1920 px (1.4 x), story pictures on large or phone screens |
| Floating navbar strip | ✅ | `.nav-veil`, public layout and app shell, light and dark |
| Tests | ✅ | `uipart3` (13 tests, 5 new); screenshots spec has the story scenes on desktop and phone. Playwright, Lighthouse and the full suite not run here |

### Try-it demo buttons and About me

| Item | Status | Notes |
| --- | --- | --- |
| Cause of "Your role is not allowed" on Try as | ✅ | `auth.demo_login` allowed only anonymous visitors; anyone signed in was refused (D-161) |
| Demo sign-in for visitors and signed-in people | ✅ | Signs out first, six demo accounts only, `DEMO_LOGIN_ENABLED`, 30/hour per IP, audited, tour offered again |
| Missing demo accounts | ✅ | Friendly "being set up" note on the buttons; admin Demo data box says "Run seed_demo" |
| About me from `shared/about-me.json` | ✅ | Profile card (photo slot with initials), rows, skills, projects, certifications, "What I'm looking for" |
| Tests | ✅ | Backend `test_demo_login.py` (19), `test_demo_mode`, `test_policy`, `test_auth`, `test_seed_demo` passed on PostgreSQL; full Vitest suite 246 passed; axe clean on /for-recruiters at 390, 1280, 1920 px light and dark. Not run: full pytest, Playwright, Lighthouse |

### Department cards, strip images, About me projects, footer brand

| Item | Status | Notes |
| --- | --- | --- |
| Strips open filtered jobs | ✅ | `/jobs?department=<slug>` filters the list, scrolls to the results, shows a clearable "Department: X" chip, friendly empty state; Back and Forward work (D-163). The API already had the `department` filter |
| Apply buttons on job cards | ✅ | Apply and Apply with HIRA on each card of the jobs page |
| Strip images and labels | ✅ | Ten departments, ten photos in `src/lib/departments.ts`; gradient and icon when there is no photo; collapsed strips show the full name bottom to top. Run `npm run images` to size the four new photos |
| About me projects | ✅ | TalentPath and Alankar only, Visit site and View code buttons, whole card clickable, empty site link hides the button |
| Footer brand | ✅ | "TalentPath careers" |
| Tests | ✅ | `departments.test.tsx` (11); full Vitest suite 257 passed; tsc and eslint clean. Not run: Playwright, Lighthouse, backend tests (no backend change) |

### Role dashboards as each role's home (D-164)

| Item | Status | Notes |
| --- | --- | --- |
| Landing | ✅ | Every role lands on its dashboard after sign-in, registration, demo sign-in and session restore; `/dashboard`; safe `next` (allowed pages only, no open redirect) |
| `GET /api/dashboard/home` | ✅ | Read only, scoped like the full pages; 18 backend tests plus the policy matrix (allowed and denied for every role) |
| Shared layout | ✅ | Briefing card, KPI tiles with change versus last week, Needs you with confirmation and rollback, charts with tables, quick actions, recent activity, live refresh |
| Candidate, recruiter, HR, manager, employee, admin | ✅ | See DEMO_GUIDE "Each role starts from its dashboard" |
| Fixes after your Playwright run | ✅ | Leave approve or reject by a delegated approver saved the decision, then answered 500 (pre-existing; the dashboard showed it as failed): fixed, with `test_leave_delegated_decision.py`. Department strip links no longer use an `aria-label` that differed from their visible words (axe `label-content-name-mismatch` on `/` and `/jobs`). The e2e action test follows each item by its id, since one person can have two items |
| Not available as inline actions | ⚠️ | Admin acknowledging payroll flags (HR decides them), retrying failed emails (no endpoint), deactivation requests (no such queue): shown as links or not at all |
| Tests | ✅ | Vitest 289 passed (new `dashboards.test.tsx`, `redirect.test.ts`); tsc and eslint clean; axe clean in Chromium at 5 widths, light and dark, for all six dashboards (mocked API). Not run: Playwright (`dashboards.spec.ts`, screenshots), Lighthouse, full pytest, seed_demo on your database |

### Optional reporting manager, role-based people pickers (D-165)

| Item | Status | Notes |
| --- | --- | --- |
| Manager optional | ✅ | Removed from the admin create and invite forms; managers never have one; Complete onboarding may skip it (suggestion prefilled) |
| Effective approver | ✅ | Manager, else HR contact, else any HR: leave, regularisation, escalation, team calendars, attendance, payroll (HR prepares the no-manager run, cannot approve their own) |
| Admin assigns | ✅ | People page columns, status, filters including Unassigned, Assign / Change / Remove, bulk assign, default HR contact; dashboard "Needs you" item with inline Assign; audit, emails and notifications to all three people |
| People pickers | ✅ | One component for recruiters, HR, managers and interviewers; pending invites greyed out, deactivated hidden, refreshes on focus and every 30 s. Job form: Recruiter, HR contact, Hiring manager, Interview panel |
| Migration | ✅ | `hr/0008_reporting_people`, `jobs/0006_reporting_people`; existing managers kept (except on manager-role people, cleared and audited); HR contacts from the onboarding audit log |
| Demo data | ✅ | Sameer Khan, Anjali Desai and Varun Mehra have no manager (HR contact `hr@`) |
| Your own accounts | ✅ | Resend invite on pending rows; HR posting a job is its HR contact by default; pickers say why someone is greyed out; `people_report` command; DEMO_GUIDE "Test every role with your own accounts" |
| Tests | ✅ | Backend `test_reporting_managers.py` (38) plus updated `test_roles_admin.py` and the policy matrix; Vitest 298 passed (new `reporting.test.tsx`, Complete onboarding skip test). Not run: Playwright, migrate and seed_demo on your database, axe in a real browser for the new screens |

### Fixes from your manual run

| Item | Status | Notes |
| --- | --- | --- |
| HIRA apply: "Date of birth: wrong format" on Submit | ✅ | A locked date of birth comes from the profile; an empty one is "not given". `tests/test_apply_dob_locked.py` |
| Send assignment: template dropdown | ✅ | Pick or change the job's template in the same window (HR or the job's recruiter), with a link to its questions; `tests/test_assignments.py`, `sendAssignment.test.tsx` |
| Dialogs too transparent | ✅ | Every dialog is now 96 % opaque (95 % dark) and blurred, also when opened over another panel |
| Demo fast track | ✅ | `DEMO_FAST_TRACK` (defaults to `DEMO_MODE`): skip the assignment and the technical feedback, confirmed and audited; `tests/test_fast_track.py`, `fastTrack.test.tsx` |
| HR fast track, interviewer lists, dialogs on top | ✅ | Move to Onboarding (demo), Complete onboarding now (demo) (D-168); real HR and managers in Schedule by hand and HR round pools (D-167); dialogs rendered above every card. `tests/test_fast_track_hr.py`, `tests/test_pools_follow_staff.py`, `prompt2.test.tsx` |
| Upload limits | ✅ | No count limit for anyone; 1 MB cap only on the shared demo accounts in demo mode (D-169). `tests/test_demo_mode.py` |
| Session ended on the server | ✅ | After Complete onboarding (role change signs the person out everywhere), deactivation or an expired refresh token, the app signs out and the sign-in page says why, instead of every page showing "Authentication credentials were not provided". `sessionExpired.test.tsx` |
| Logo opens the home page | ✅ | In every role's portal the TalentPath logo goes to the home page (hero); its header has a Dashboard button back. `prompt4.test.tsx` |
| Performance (D-170) | ✅ | Pages load on demand (first load 459 → 193 KB compressed), blur only on the sidebar and dialogs, looping animations pause off-screen. Measured: backend endpoints with the full demo data take 1 to 125 ms. Animations, hero images and image motion unchanged. `offscreenMotion.test.tsx` |
| Phone navigation (D-171) | ✅ | One-line floating bar with a menu toggle below 768 px on every page; For recruiters section bar under it with a section list; HIRA button never covers content. Checked at 320, 360, 390, 430 and 768 px, light and dark, axe clean. `mobileMenu.test.tsx`, `e2e/mobileNav.spec.ts` |
| Official candidate emails (D-172) | ✅ | Application received, shortlisted with the assignment, interview and HR round invitations (with .ics), offer, onboarding welcome, kind rejection and stage updates in one company-style layout (job's fictional company name and colour, 600 px tables, dark mode, escaped values, no internal data). Reference `APP-YYYY-NNNNN` on every application. Previews on the admin email log. `tests/test_candidate_emails.py`, `e2e/emails.spec.ts` |
| Manager board links, page scroll (D-173, D-174) | ✅ | Hiring managers' dashboard lists their assigned jobs with Board links (fixes `week2.spec.ts:137` on every width). New pages open at the top; For recruiters reports section 1 on first load and the #hash section with one (fixes `week4a.spec.ts:88` on phones). Both e2e tests passed 10 times in a row on mobile-390. `routeScroll.test.tsx`, `uipart3.test.tsx`, `dashboards.test.tsx` |
| Browser extension (D-175) | ✅ | Manifest V3 extension for Chrome and Edge (`extension/`): pairing with a 6-digit code, hashed scoped device tokens (90 days, revocable, audited), badge, grouped notifications, quiet hours and morning digest, quick actions per role with confirmation, messages with Draft with HIRA, recruiter sourcing leads. `tests/test_extension.py`, `extension/tests/*.test.ts`, `e2e/extension.spec.ts`. See `docs/EXTENSION.md` |
| Messages and email replies (D-176, D-177) | ✅ | Threads per candidate and job or between two employees, who-may-contact-whom rules, signed reply addresses, `/api/email/inbound` and `/api/email/events` with a shared secret, quoted-text stripping, attachment checks, Reply in TalentPath fallback, essential interview and offer emails, admin email retry. `tests/test_messaging.py`, `src/test/messaging.test.tsx` |
| Extension, messaging, replies and email activity (D-178 to D-181) | ✅ | Pairing v2 (attempt limits per address, renewal, approximate browser, connected-device email with revoke link, leads scope), quiet hours and Morning summary on the server for the bell, emails and the extension, grouped desktop notifications, Leads tab and Save to TalentPath for recruiters and HR with jobs, statuses, duplicate detection and Invite to apply, new contact rules and the admin audit view, opaque signed `reply+` addresses, inbound adapter with stored attachments, email activity timelines with "Opened (approximate)", bounce and unsubscribe handling. `tests/test_d178.py`, `src/test/d178.test.tsx`, `extension/tests/*.test.ts`. See `docs/EXTENSION.md`, `docs/EMAIL.md` |
| Extension deployment, dashboard card, working notifications, drafts, voice and translation (D-182 to D-185) | ✅ | Stable extension ID from a manifest key (private key gitignored), production and dev builds, the zip served from `/downloads/`, the dashboard card for staff roles, live toasts over the WebSocket, notifications pushed after commit and quiet hours opt-in, test notifications on the profile and in the extension with diagnostics, ten distinct templates and context-aware HIRA drafts with intent detection, placeholders and quick rewrites, voice typing on the website and in the extension, translation between English, Hindi and Telugu. `tests/test_d182.py`, `tests/test_d183.py`, `tests/test_d185.py`, `src/test/d182.test.tsx`, `extension/tests/background.test.ts`, `extension/tests/voice.test.ts` |
| Pop-ups open the extension, demo role cards (D-186) | ✅ | A click on a desktop notification opens TalentPath’s own window at that conversation (reply from any website; refreshes, reused), Pop out and Alt+Shift+K; Try-as role cards on For recruiters and on the sign-in page. `extension/tests/open.test.ts`, `extension/tests/window.test.ts`, `extension/tests/background.test.ts`, `src/test/week4a.test.tsx` |
| Apply with HIRA reads the uploaded resume (D-191) | ✅ | The checklist uses the resume just given (profile only fills gaps), a second upload replaces the first, and the reader handles common Indian resume layouts: institution vs qualification, branch, graduation year, CGPA or percentage, 10th and 12th marks, city, more date formats. `tests/test_d191.py` |

### Not started (estimates, not begun on purpose)

| Item | Estimate |
| --- | --- |
| Wider background photos (2400 px) so large screens are not stretched; real transparent HIRA exports | 0.5 day (new image files) |
| Major dependency upgrades: vitest 5, react-router 7, zod 4 (clears the remaining `npm audit` findings) | 1 day |
| Several Render instances: Redis channel layer and cache, a real job queue instead of cron | 1-2 days |
| Object storage for files once PostgreSQL storage outgrows Neon's 1 GB | 1 day |
| SSO (Google Workspace / Microsoft) for staff | 1-2 days |
| Error monitoring (Sentry free tier) and uptime alerts | 0.5 day |
