# TalentPath

[![CI](https://github.com/MarepalliAkhil/TalentPath/actions/workflows/ci.yml/badge.svg)](https://github.com/MarepalliAkhil/TalentPath/actions/workflows/ci.yml)

**One platform from job post to an employee's first payslip.** A candidate finds a job, applies with a resume, is shortlisted with an explainable score, takes a timed assignment, is interviewed on a slot the assistant HIRA booked, passes an HR round, accepts an offer, uploads joining documents and becomes an employee with one confirmed action, then checks in, applies for leave and gets a payslip like any employee. Built alone as a portfolio project by Akhil Marepalli. Every person, company and job in it is fictional.

**Live demo:** [talentpath-akhil.vercel.app](https://talentpath-akhil.vercel.app) · **Try any role in one click:** [For recruiters](https://talentpath-akhil.vercel.app/for-recruiters) · **Video walkthrough:** [YouTube](https://youtu.be/NDoIyr249Pk) · **Browser extension:** [download the zip](https://talentpath-akhil.vercel.app/downloads/talentpath-extension.zip) ([how to install](docs/EXTENSION.md))

[![Watch the TalentPath demo on YouTube](https://img.youtube.com/vi/NDoIyr249Pk/maxresdefault.jpg)](https://youtu.be/NDoIyr249Pk)

*Click the image to watch the full walkthrough: one candidate's journey from job search to first payslip, through all six roles.*

> The first request after a quiet spell can take up to a minute: the backend runs on a free plan that sleeps. The app shows "Waking up the server" and retries by itself.

## Try it

Use the **Try as** cards on the [For recruiters](https://talentpath-akhil.vercel.app/for-recruiters) page or the [sign-in page](https://talentpath-akhil.vercel.app/login) (when demo mode is on), or sign in with any of these (password `Demo@Pass2026` for all). On a first sign-in HIRA offers a short tour of the screens for that role; **Take the tour again** is in the profile menu.

| Role | Email | Start here |
| --- | --- | --- |
| Candidate | `candidate@demo.example` | My applications (an assignment is open), onboarding documents, career map, Ask HIRA |
| Recruiter | `recruiter@demo.example` | Ranked candidates with explanations, pipeline board, assignments, interviews, HIRA's briefing |
| Manager | `manager@demo.example` | Team work time, payroll review and finalise, leave approvals, offer approvals, HIRA's team briefing |
| Employee | `employee@demo.example` | Attendance, leave, payslips, internal jobs, onboarding |
| HR | `hr@demo.example` | Hiring pipeline (HR round, offers, documents, Complete onboarding), analytics, fairness check, HR settings |
| Admin | `admin@demo.example` | Accounts, departments, locations, companies, audit log, email log, everyone's work time and payroll, payroll corrections (no access to candidates' documents) |

Demo data resets every night. Demo accounts cannot change passwords, invite staff or make bulk moves.

## How it fits together

```mermaid
flowchart LR
  B[Browser] -->|"/, /api/* (same origin, cookies)"| V[Vercel: React SPA]
  V -->|"rewrite /api/*"| R[Render: Django + Channels on Daphne]
  B -.->|"WebSocket with single-use ticket"| R
  R --> N[(Neon PostgreSQL)]
  C[cron-job.org] -->|"ping, tick, nightly + X-Tick-Secret"| R
  P[shared/policy.json] -.->|"same file guards API and UI"| R
  P -.-> V
```

- **One permission file, deny by default.** `shared/policy.json` lists every action and route with the roles allowed. The backend refuses anything not listed; the frontend reads the same file for menus and route guards. A test calls every endpoint as every role.
- **No language model.** Matching, HIRA and the HR assistant are deterministic and rule based, so every answer can be explained and tested.
- **Sensitive data encrypted at rest**: resume text and files, phone numbers, offer terms and leave reasons, with a separate blind index for lookups.

## What it does, by product area

The [For recruiters](frontend/src/pages/public/ForRecruitersPage.tsx) page explains the whole flow, each role, HIRA, how it is built and its limits, with a contact form. It names no real company.

**Talent experience (career site, mobility)**
- Career site with search, clean job pages, JobPosting structured data, sitemap and robots
- Skill-gap career map: "Jobs you're closest to" and a learning path that respects prerequisites
- Internal mobility with a stated manager-notice rule (told at Technical interview, never at application)
- Ask HIRA: a rule-based assistant that understands typos and Hinglish and answers only from the asker's own data

**Screening and recruiting automation**
- Explainable 0-100 fit score with reason chips and "what would raise this score"
- Blind screening that hides identity until the Technical interview, and a counterfactual fairness test
- Pipeline board (drag and drop plus keyboard "Move to"), server-enforced stage rules, live updates
- HIRA scheduling: slots from interviewers' working hours, 30-minute holds, a database constraint against double booking, reminders, reschedules and replacements
- Timed assignment round: signed single-use link inside a window, server timer, autosave, rule scoring with keyword review, rank, percentile and integrity signals labelled as signals
- Scorecards and offers with two-step approval, a PDF letter and typed-name acceptance

**Employee lifecycle (hire to onboard)**
- Complete onboarding in one transaction once every joining document is approved or excused: employee record and ID, same login, reporting manager, checklist, buddy, first-week plan
- HR assistant for leave balance, holidays, onboarding and "apply leave" with a confirmation card
- Hiring and people analytics (time to hire, funnel, offers, interviewer load, leave and attendance) with table views and CSV export

**Leave and attendance**
- Leave policies as data per location: accrual, proration, carry-forward, sandwich rule, half days
- Approvals by reporting line with delegation and escalation after 48 hours
- Team calendar with clash warnings that inform but never block
- Web check-in and check-out, late and early flags, regularisation; no location tracking
- Sign-in and sign-out times per day with hours, late, early, absent and on leave: your own, your team's, or everyone's for admin, with CSV

**Payroll (calculation only, nothing is paid)**
- Manager enters a joiner's monthly pay and sees the hourly and daily rate first; rules and rounding in one module
- Monthly drafts from attendance and leave: paid days, loss of pay, holidays, hours, optional overtime
- Review with reasoned adjustments, Finalise with OK, locked months with admin-approved corrections
- Read-only payslips with a demo PDF; pay encrypted and visible only to the employee, their manager and admin

**HIRA**
- Role briefings at sign-in for recruiters, HR and managers (counts only, never names), read aloud in a female voice when the device has one
- A guided tour of each role's screens on the first sign-in

## Stack

| Layer | Choice |
| --- | --- |
| Frontend | React 18, Vite, TypeScript, Tailwind CSS, TanStack Query, Zod, dnd-kit, Recharts |
| Backend | Django 5.2, Django REST Framework, SimpleJWT in HttpOnly cookies with CSRF, Channels |
| Data | PostgreSQL (Docker locally, Neon in production); files compressed and encrypted in the database |
| Quality | pytest, Vitest, Playwright with axe, ruff, ESLint, Prettier, GitHub Actions |
| Hosting | Vercel, Render free web service (Docker), Neon free, cron-job.org |

## Run it locally (Windows cmd.exe)

Needs Python 3.12, Node 20+ and Docker Desktop. Full walkthrough: **[docs/START_HERE.md](docs/START_HERE.md)**.

```bat
docker compose up -d db
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python ..\scripts\generate_env.py
python manage.py migrate
python manage.py seed
python manage.py runserver
```

In a second window:

```bat
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

## Tests

```bat
cd backend
.venv\Scripts\activate
pytest
ruff check .

cd ..\frontend
npm run lint
npm run typecheck
npm run format:check
npm test
npm run build
npx playwright install chromium
npm run e2e
```

Playwright needs the backend running with fresh demo data (`python manage.py seed --reset`). `e2e/routes.spec.ts` visits every route for every role and fails on any console error or failed request.

Measured results (from the docs, not estimates):

| Check | Result |
| --- | --- |
| Matching, held-out resumes | 16 / 20 ([MATCHING.md](docs/MATCHING.md)) |
| Ask HIRA, held-out questions | 35 / 44 ([ASK_HIRA.md](docs/ASK_HIRA.md)) |
| HR assistant, held-out questions | 27 / 32 ([HR.md](docs/HR.md)) |
| Fairness check | 120 variants, 0 score changes |

## Dependency audits

```bat
cd backend
.venv\Scripts\activate
pip install pip-audit
pip-audit -r requirements.txt

cd ..\frontend
npm audit --omit=dev
npm audit
```

Fix with patch or minor upgrades only (`npm audit fix`, never `--force`); a major upgrade is its own task.

## Deploy for free

Step by step, with every environment variable: **[docs/DEPLOY.md](docs/DEPLOY.md)**.

## Honest limits

- All data is synthetic. Emails and meeting links are simulated; nothing reaches a real inbox or calendar.
- Payroll is calculation only: no money is moved. No real calendar integration.
- The assistants are rule based: predictable and testable, but narrower than a chatbot.
- One free backend instance: the in-memory channel layer and cache would need Redis for more instances.
- Free hosting sleeps; the first request after 15 quiet minutes waits for the server to wake.

## Documentation

[START_HERE](docs/START_HERE.md) · [ARCHITECTURE](docs/ARCHITECTURE.md) · [DECISIONS](docs/DECISIONS.md) · [PROGRESS](docs/PROGRESS.md) · [DEPLOY](docs/DEPLOY.md) · [MATCHING](docs/MATCHING.md) · [ASK_HIRA](docs/ASK_HIRA.md) · [HIRA](docs/HIRA.md) · [HR](docs/HR.md) · [ANALYTICS](docs/ANALYTICS.md) · [EXTENSION](docs/EXTENSION.md) · [DEMO_GUIDE](docs/DEMO_GUIDE.md) · [AI_EVALS](docs/AI_EVALS.md)

## Author

Akhil Marepalli, B.Tech Computer Science, KL University · [GitHub](https://github.com/MarepalliAkhil) · [LinkedIn](https://www.linkedin.com/in/akhil-marepalli-56694532b) · [Portfolio](https://port-folio-r894.vercel.app) · [Demo video](https://youtu.be/NDoIyr249Pk) · akhimarepalli666@gmail.com
