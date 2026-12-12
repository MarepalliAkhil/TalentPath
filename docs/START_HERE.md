# Start here

Everything below is for **Windows cmd.exe**. Run the commands from the repository root (the `talentpath` folder) unless a step says otherwise.

## 1. Prerequisites

- Python 3.12 or newer (`python --version`)
- Node.js 22 LTS (`node --version`)
- Docker Desktop, running (`docker --version`)
- Git

## 2. Database (PostgreSQL in Docker)

Since Prompt 8 the database image includes pgvector. Build it once (your data volume is kept):

```bat
docker compose build db
```

```bat
docker compose up -d db
docker compose ps
```

Wait until the `db` service shows `healthy`.

## 3. Backend

```bat
cd backend
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python ..\scripts\generate_env.py
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

- `seed_demo` fills the development database (`talentpath`) with complete, fictional demo data for every screen. It is safe to run again, never touches a real account (your own admin included) and `seed_demo --status` shows what is there. See `docs/DEMO_GUIDE.md`. (`python manage.py seed` still works; `seed_demo` runs it and fills the last gaps.)

- `generate_env.py` creates `backend\.env` with fresh random keys. It never overwrites an existing `.env`. The file is ignored by git.
- `makemigrations --check` should print `No changes detected`. The migrations were written by hand (see DECISIONS.md, D-14). If it reports changes, run `python manage.py makemigrations` once and commit the result.
- The server refuses to start if a required variable is missing. That is intentional.
- Health check: http://localhost:8000/api/ping returns `{"status": "ok"}`.

Run the backend tests (with the database container running):

```bat
cd backend
.venv\Scripts\activate
ruff check .
pytest
```

## 4. Frontend

Open a second terminal:

```bat
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api`, `/sitemap.xml`, `/robots.txt` and the live-update socket `/ws` to the backend on port 8000, so cookies stay first-party.

When `package.json` gains a dependency (week 2 added `@dnd-kit/core` for the pipeline board, week 3A added `recharts` for the HIRA activity chart), run `npm install` once and commit the updated `package-lock.json`. After that, `npm ci` installs exactly what the lockfile pins (CI uses `npm ci`).

Frontend checks:

```bat
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
```

CI runs `npm ci`, so `package-lock.json` must be committed and in sync with `package.json`.

## 5. End-to-end tests (Playwright)

The suite builds its own database (`talentpath_e2e`), seeds it, and starts its own backend (:8001) and
frontend (:5174) on every run, so it always starts from fresh data and never resets your development
database. You only need Docker running. Details and settings: [E2E.md](E2E.md).

```bat
cd C:\Users\akhim\Downloads\talentpath
docker compose up -d db
cd frontend
npx playwright install chromium
npm run e2e
```

Tests run twice: desktop (1440 px) and mobile (390 px), with axe checks and a horizontal-overflow check on every page.

## 6. Demo logins

All demo accounts share one password: **`Demo@Pass2026`** (set `DEMO_PASSWORD` before seeding to change it). Everything is fictional; the `.example` domain is reserved and never receives mail.

| Role | Email | Lands on |
| --- | --- | --- |
| Candidate | `candidate@demo.example` | `/candidate` (My applications) |
| Recruiter | `recruiter@demo.example` | `/recruiter` |
| Manager | `manager@demo.example` | `/manager` |
| Employee | `employee@demo.example` | `/employee` |
| HR | `hr@demo.example` | `/hr` (HR overview) |
| Admin | `admin@demo.example` | `/admin` (Organisation overview) |

Since Prompt 1 there are six roles. **HR** (Anita Fernandes) does everything the old "HR admin" did for hiring and people: offers, hires, leave, analytics, fairness check, HR settings. **Admin** (Kavya Rao) manages accounts, departments, locations, companies, the audit log and the email log, and cannot open applications, resumes, offers or interviews. Older notes below that say "HR admin" mean `hr@demo.example`, unless they are about staff, the audit log or emails.

Extra demo staff exist too (for example `kabir.mehta@demo.example`, a recruiter, and the week 3B employees such as `rahul.verma@demo.example`). The 60 synthetic candidates use `@candidates.example` addresses with the same password. Week 3B adds `joiner@demo.example` (Ishaan Malhotra), a candidate with an accepted offer; since Prompt 2 he is at Onboarding with his documents reviewed, ready for **Complete onboarding**.

After week 2's seed every open job has 5 to 15 applications across all stages. Most jobs screen blind (identity revealed at Technical interview); every fifth job does not, and a few reveal only at Offer. For the richest demo (resumes with projects and a fictional college), run `python manage.py seed --reset` once.

## 7. Things to try

> Since Prompt 2 the stages are Applied, Shortlisted, Assignment, Technical interview, Selected (sent to HR), HR round, Offer, Onboarding and Employee, and every move asks "Are you sure?" with **OK** and **Cancel**. In the older walkthroughs below read Screening as Shortlisted and Interview as Technical interview; offers are now drafted and sent by HR, and the one-click **Hire** is replaced by **Complete onboarding**. The Prompt 2 walkthrough goes from registration to employee.

1. Browse http://localhost:5173/jobs, filter by department, location, work mode or skill. Try the skill `JS` or `k8s`.
2. Sign in as the candidate, open a job, apply with any PDF or DOCX under 5 MB. Try a renamed image to see the content check.
3. Sign in as the recruiter: open **My jobs**, then **Candidates**, open an application to read the extracted resume and move it to screening. The candidate gets a bell notification and a simulated email.
4. Sign in as `admin@demo.example`: **People** → invite a staff member, look at **Audit log** and **Email log**.
5. Forgot password: use `candidate@demo.example`, then open the demo inbox link (shown when `VITE_DEMO_MODE=true` and the backend has `DEMO_MODE=true`).

### Week 2 walkthrough

1. **Ranked list with explanations.** Sign in as `recruiter@demo.example` → **My jobs** → **Candidates** on "Senior Backend Engineer (Python)". Candidates are ranked by fit score with reason chips. Filter by band (Strong, Good…), skill (try `JS` or `Postgres`) or stage. Choose **Explain** to open the drawer: score breakdown, "What would raise this score", skill evidence, the resume and notes.
2. **Blind candidate.** Rows showing a lock and `Candidate #7F3A`-style codes are blind: the drawer says so, the resume shows `[hidden]` for name, contacts, address and college, and there is no download link.
3. **Move to Interview to reveal.** Choose **Board**. Drag a card by its handle, or use **Move to** on the card (keyboard friendly). Move a blind candidate from Screening to Interview: the card now shows the real name, and the reveal is in **Audit log** (as `admin@demo.example`). Choosing **Not selected** asks for a reason; the candidate gets a short, kind message with matching open jobs, never the reason or score. Tick several Applied cards for bulk actions. Open the same board in a second browser window to see live updates.
4. **Hiring-manager note.** Sign in as `manager@demo.example` → **Board** on an assigned job → **Details and notes** on a Screening card → write a note and choose **Thumbs up**. Managers cannot move cards.
5. **Candidate asks Ask HIRA.** Sign in as `candidate@demo.example`, open **Ask HIRA** (bottom right) and choose "What is my application status?". Try "jobs that match my skills", "hyd mein python naukri", "is the screening fair" and "Talk to a recruiter" (the recruiter sees the message as a note). Logged out, Ask HIRA on the career site does job search and FAQs only.
6. **Fairness check.** Sign in as `hr@demo.example` → **Fairness check** → **Run the check**: "120 variants tested, 0 score changes." See `docs/MATCHING.md` for what this does and does not prove.

### Week 3A walkthrough (HIRA, interviews, scorecards, offers)

Run `python manage.py seed --reset` first. The demo candidate is **Sneha Iyer** (`candidate@demo.example`). Times are shown in IST.

1. **HIRA briefing.** Sign in as `recruiter@demo.example`. HIRA's popup says what it did while you were away (counts from its activity log) and lists what needs you. Choose **Play** to hear it (counts only, never names) or **Mute voice**. Close it: it shows once per browser session. Open **HIRA activity** for KPI tiles, actions by day (switch **Chart / Table**), the Needs you list and the filterable log.
2. **Move a candidate to Interview.** **My jobs** → **Board** on "Java Backend Engineer". Sneha Iyer's card is in Applied (HR revealed her early in the demo seed, so you can find her). Use **Move to** → Screening, then **Move to** → Interview. HIRA offers 3 to 5 slots straight away (open her card: the **Interviews** section says how many). The job's **Interview plan** tab shows the rounds, pools and the **Let HIRA schedule** switch.
3. **Candidate picks a slot.** Sign in as `candidate@demo.example`. Under **Your interviews**, choose a time: it is held for 30 minutes ("Held for you until …"). Choose **Confirm this time**. You get a bell notification and a simulated email with an `.ics` invite (**Add to calendar**). The meeting link is marked simulated. You can **Reschedule** twice, until 12 hours before. The same email has a single-use link (`/schedule/…`, see **Email log** as `admin@demo.example`) that works without signing in.
4. **Interviewer submits a scorecard.** Sign in as `employee@demo.example` → **My interviews** → **Needs your feedback** → **Fill in scorecard**. Rate each area 1 to 5 (1, 2 and 5 need a comment), choose a recommendation and submit. Only now can you read the other interviewers' scorecards. **My availability** sets working hours and blocked time.
5. **Draft and approve an offer.** As the recruiter: **My jobs** → **Candidates** on "Senior Backend Engineer (Python)" → **Explain** on Sneha Iyer (Interview stage). The **Interviews** section shows every round passed with averages and recommendations. Choose **Draft offer**, fill in the pay (₹ per year) and dates, **Save draft**, then **Send for approval**. Sign in as `manager@demo.example` → **Offers** → **Awaiting my approval** → **Approve**. Sign in as `hr@demo.example` → **Offers** → **Approve**. Back as the recruiter → **Offers** → **All offers** → open it → **Send to candidate** (a branded demo PDF letter is generated).
6. **Candidate accepts.** As `candidate@demo.example` → **Your offers** → **View and respond** → open the letter, type `Sneha Iyer` and choose **Accept offer**. This records an acknowledgement (time and a hash of the IP), not a legal e-signature. The application stays at Offer until someone chooses **Hire** (week 3B below).
7. **Cron work.** Reminders, expired holds, overdue scorecards and offer expiry run on the tick (see the command below). Run it a few times; it never sends the same reminder twice.

See `docs/HIRA.md` for every rule and number.

### Week 3B walkthrough (hire to onboard, leave, attendance, HR assistant)

Run `python manage.py seed --reset` first (it takes a little longer now). Times and dates are IST.

1. **Hire the accepted candidate.** Sign in as `hr@demo.example` (or `kabir.mehta@demo.example`, the job's recruiter) → **Offers** → open **Ishaan Malhotra**'s accepted offer for "Frontend Engineer (React)" → **Hire**. The dialog lists what will happen; choose **Hire now**. The offer page shows the new employee ID; **See onboarding progress** opens the checklist. The job's openings go down by one (it closes at zero), and his other open applications, if any, are withdrawn.
2. **Sign in as the new employee.** Sign out, then sign in as `joiner@demo.example` (same password). The same login is now an employee: you land on **Welcome** with the employee ID, first day, manager (Vikram Natarajan), buddy, checklist and first-week plan. Tick **I have read and accept** on "Read and acknowledge the code of conduct": the progress bar moves.
3. **Apply for leave with a clash warning.** **Leave** → leave type **Casual leave** → **From**: the working day six working days after his first day (open **Team calendar** and move to that month: it is the day on which three of Vikram's reports are already off). Before you apply, the form shows **Days counted: 1 day** and "3 of 5 people in Vikram Natarajan's team are already off on …". It is a warning, not a block: choose **Apply for 1 day**. (New joiners can book against the casual leave they will have accrued by then.)
4. **The manager approves.** Sign in as `manager@demo.example` → **Approvals**. The request shows the reason and the same team warning. Choose **Approve** → **Approve**. Try **Do not approve** on another request: it needs a reason.
5. **Ask HIRA for the balance.** Sign in as `joiner@demo.example` again → **Ask HIRA** (bottom right) → "how many leaves do i have left" (or "meri kitni chutti baki hai"). Try "apply casual leave next friday": HIRA shows a confirmation card with the engine's check (before his first day it explains which rule is not met) and sends nothing until you press **Confirm**; the card's Confirm calls the same leave API as the form. Also try "who is my buddy", "upcoming holidays", "what is the sandwich rule".
6. **More to see.** **Attendance**: check in (office or remote; no location is recorded), and request a correction for a missed check-out. **Team calendar**: peers see who is off but not why; `manager@demo.example` sees reasons under **My reports**. **Approvals** as `hr@demo.example` shows escalated requests under Needs attention. **Onboarding** (manager, buddy or HR) shows every joiner's progress. **HR settings** (HR) edits leave rules, the work policy and holidays per location. **Policies and holidays** lists the rules and the holiday calendar (demo data: verify the dates).

See `docs/HR.md` for every rule and number, and the assistant's measured accuracy.

### Week 4A walkthrough (career map, internal mobility, analytics, For recruiters, demo mode)

Run `python manage.py seed --reset` first.

1. **Candidate sees the skill-gap map.** Sign in as `candidate@demo.example` → **Career map**. "Jobs you're closest to" lists jobs with the same score a recruiter sees. Open one: **Skills you have** (with evidence from the resume), **Required skills missing**, **Nice to have, missing** and a **learning path** in prerequisite order (for example Docker and Linux before Kubernetes). Links go only to official documentation from `shared/learning_links.json`; skills without a curated link show text only. To try another resume, upload it on the same page (PDF or DOCX; you can delete it).
2. **Employee applies internally.** Sign in as `employee@demo.example` → **Internal jobs**. Each job shows your match. Read the rule ("Your reporting manager is told only if your application reaches the Interview stage"), choose **Apply** → **Send application**. It goes through the same pipeline and blind screening. On **Career map**, **Your next role** shows higher levels in your department and the skills between you and them.
3. **The manager hears at Interview, not before.** As the job's recruiter (open the job's board as `hr@demo.example`), move the internal application to Screening, then Interview: only now does the employee's manager get a notification. HR can change the stage on **HR settings → Work policy** (Interview or Offer).
4. **HR analytics.** Sign in as `hr@demo.example` → **Analytics**. **Hiring**: time to hire, time in stage, funnel, sources, offers, interviewer load, HIRA automation and score versus outcome (labelled synthetic). **People**: leave utilisation, absenteeism and late trends, onboarding and mobility. Each section has a one-line summary, **Chart / Table** and a **CSV** download; try the date and department filters. Recruiters and hiring managers see only their own jobs; employees do not see Analytics.
5. **For recruiters and demo mode.** Open `http://localhost:5173/for-recruiters` (also linked in the career site header and footer). With `DEMO_MODE=true` in `backend/.env`, this page (and only this page) shows **Try as Candidate / Recruiter / Manager / Employee / HR / Admin**. Choose **Try as HR**: you are signed in straight away, even if you were signed in as someone else (you are signed out first). The buttons need `DEMO_LOGIN_ENABLED=true` too (it follows `DEMO_MODE` when not set) and the demo accounts from `python manage.py seed_demo`. Since Prompt 1 there is no demo banner and the login page has no demo buttons. Demo accounts cannot change their password, invite staff or move applications in bulk.

Metric definitions: `docs/ANALYTICS.md`.

#### Demo mode

`DEMO_MODE` is **off by default** in `config/settings.py`; the local `backend/.env.example` turns it on for development. Restart the backend after changing it. When it is on, the nightly hook (`POST /api/internal/nightly`) also rebuilds the demo data (`seed --reset`), which removes only `*.example` accounts, their jobs and records attached to them, then reseeds. Keep it off for any real data.

### Prompt 2 walkthrough (registration to employee)

Run `python manage.py seed --reset` first. Emails are printed by the console provider and listed in **Email log** (`admin@demo.example`); each one also arrives as a bell notification.

1. **Register and apply.** Open http://localhost:5173/register, create a candidate with any PDF or DOCX resume, then apply to "Java Backend Engineer" (the job of `recruiter@demo.example`).
2. **Shortlist.** Sign in as `recruiter@demo.example` → **My jobs** → **Pipeline board** on "Java Backend Engineer". On the new card use **Move to** → Shortlisted → **Move**, then **OK** (Cancel changes nothing). Recruiters control the stages up to "Selected, send to HR"; HR controls the rest.
3. **Set up and send the assignment.** Open the job's **Assignment** tab, choose a template (for example Coding concepts), set the duration and the pass mark, **Save**. Back on the board open the card (**Details and notes**) → **Send assignment** → pick the date, start and end (IST) → **OK**. You can also pick or change the template in the Send assignment window itself (HR or the job's recruiter): the one you pick becomes the job's template, with its default length and the job's pass mark (60 % if none was set). The candidate gets "Your assignment will be available on … from … to …" with a single-use link.
4. **Take it.** As the new candidate, **My applications** says when the assignment opens; inside the window choose **Open the assignment** → **Start the assignment** → **OK, start**. Answer (autosaves; the timer is the server's), then **Submit the assignment** → **OK, submit**, or let the timer run out to see the automatic submit. A second browser or a second start is refused. Opening `/assignment/not-a-real-token` shows the kind refusal. (Short of time? `candidate@demo.example` has an assignment for "Full Stack Engineer" whose window is open now.)
5. **Analyse.** As the recruiter, the job's **Assignment** tab lists every attempt with score, percentage, rank and the pass mark highlighted. Open one: total, section bars, time per question, rank and percentile, keywords found and missing, integrity signals (labelled signals, not proof) and the resume fit. Give your own mark to a short answer → **Save my marks**, then **Move to Technical interview** → **OK**.
6. **Technical interview.** HIRA offers slots from the job's hiring manager and the skill-tagged pool; the candidate picks one on **My applications** and gets the date, time and a meeting link (a marked placeholder until the recruiter pastes a Meet or Teams link on the card's **Interviews** section). After the interview time the interviewers fill in their scorecards (**My interviews** → **Needs your feedback**). With the rounds passed, the recruiter chooses **Selected, send to HR** → **OK** (or **Reject** with a reason). The seeded boards already have candidates at every stage if you do not want to wait for an interview time.
7. **HR round.** Sign in as `hr@demo.example` → **Hiring pipeline** → **Sent to HR** → open a candidate → **Move to HR round** → **OK**. HIRA schedules it from the HR pool with the same emails. After it has taken place, **Record the outcome** → Passed → **OK**.
8. **Offer.** On the same page choose **Draft offer** in **Interviews**, fill in the terms, **Save draft**, open the offer → **Send for approval**. `manager@demo.example` approves, then HR approves, then HR chooses **Send offer** → **OK**. The candidate opens **Your offers** → **View and respond** → **Accept offer** → **OK** and gets the onboarding email.
9. **Documents.** The candidate opens **Onboarding** and uploads each document (PDF, JPG or PNG up to 5 MB; ID, PAN and account numbers are shown masked) and fills in the bank details. HR, on the candidate's page under **Joining documents**: **Open the file**, then **Approve**, **Request re-upload** (with a reason, emailed) or **Will submit after joining** (reason and due date), each with **OK**.
10. **Employee.** When every document is approved or excused, HR picks the reporting manager (the offer's manager by default) → **Complete onboarding** → **OK, complete**. The page shows the employee ID; **See the onboarding checklist** shows the checklist (an excused document is a task with its due date). The candidate signs in again as an employee and lands on **Welcome**. Quick path: `joiner@demo.example` is already at Onboarding with his documents reviewed (one allowed after joining) under **Hiring pipeline** → **Onboarding**.

### Prompt 3 walkthrough (work time, payroll, HIRA briefings)

Run `python manage.py seed --reset` first. Pay figures are fictional and nothing is ever paid.

1. **Manager sees login times.** Sign in as `manager@demo.example` (Vikram Natarajan). HIRA's team briefing opens: team present, late and on leave today, leave requests waiting, payroll to finalise. Press **Play** to hear it (a female voice when your device has one; pick another under **Her voice**), **Pause**, **Resume** or **Mute**. Then **Work time**: first login, last logout, check-in, check-out and hours for you and your four reports. Filter by status **Late** or by person, and **Download CSV**.
2. **Enter pay for a new joiner.** Complete Ishaan Malhotra's onboarding first (Prompt 2 walkthrough, step 10: he reports to Vikram), then as Vikram open **Payroll** → **Monthly pay** → **Enter pay** next to his name → type the monthly in-hand pay → **Show the rates** (hourly and daily rate with the formula) → **Save** → **OK**. Without that step, `employee@demo.example` has a new joiner too: Aditya Kulkarni.
3. **Review and finalise.** On **Payroll**, last month's draft for Vikram's team shows paid days, loss-of-pay days, hours, the deduction and net pay. **Edit** a line, add an adjustment with a reason, **Save**. **Finalise** → **OK, finalise**: the month is locked and the employees are told. The charts above (team cost, paid versus loss-of-pay days, hours) have a **Table** view.
4. **Employee opens the payslip.** Sign in as `employee@demo.example` → **Payroll** → **My payslips** → **Open**: the breakdown, the attendance and leave behind it, and **Download the PDF (demo)**. Nothing on the page can be edited.
5. **Corrections.** As Vikram, a finalised month offers **Correction** on each line; as `admin@demo.example` → **Payroll** → **Corrections waiting for admin** → **Approve** → **OK** (one is already waiting from the seed). The payslip then shows the correction as its own line.
6. **HIRA briefs each role.** Sign in as `recruiter@demo.example` (applications, shortlists, assignments, interviews) and `hr@demo.example` (HR rounds, offers, documents, onboardings): counts only, never a name.

### Prompt 4 walkthrough (For recruiters, HIRA's tour, the new look)

1. **For recruiters.** Open http://localhost:5173/for-recruiters. The menu on the left (a scrolling strip on phones) follows you down the page: About the project (the flow from job post to payroll), each role, About HIRA, Try it, How it is built, Honest limits, About me, Contact. No real company is named.
2. **Contact form.** Fill in name, email and a message of at least 20 characters and choose **Send message**. It goes through the email service to the address in `shared/brand.json` (`author.email`). With the default console provider it is only printed in the backend window and listed in **Email log**; set up Gmail or Brevo in `backend/.env` (`docs/EMAIL.md`) to deliver it. Six messages in an hour get "Too many attempts".
3. **HIRA's tour.** Sign in as any demo account for the first time after `seed --reset` (or register a new candidate): after any briefing closes, HIRA offers **Start the tour**. **Next** and **Back** move between 5 to 8 steps with the item highlighted; **Skip tour** or Esc ends it and the choice is saved on the server. **Take the tour again** is in the profile menu (top right). On a phone the card is a bottom sheet.
4. **Logo.** Drop `logo.svg` (or `logo.png`) into `frontend/public/brand/` and restart `npm run dev`: it replaces the text logo in the headers and the favicon; `logo.png` also appears in emails.
5. **Sizes.** Resize the window between 320 and 1920 px: nothing should scroll sideways (wide tables scroll inside their own box).

### Prompt 5 walkthrough (real email, forgot password)

1. Put your Gmail App Password in `backend\.env` (see `docs/EMAIL.md`): `EMAIL_PROVIDER=smtp`,
   `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, and while testing `EMAIL_ALLOWLIST=<your address>`.
2. `python manage.py send_test_email --to <your address>` prints `Sent through smtp`, and the email arrives.
3. Register at http://localhost:5173/register with your real address: the welcome email arrives within
   a minute. Demo accounts (`@demo.example`) never get real email; their emails stay in the Email log.
4. Sign out, choose **Forgot your password?**, type your address: the same message appears for any
   address. Open the link in the email, choose a new password (watch the strength meter), sign in.
   Opening the same link again shows "already been used" with **Send a new link**.
5. As `admin@demo.example`, add a staff member under **People** with a real address of yours: the invite
   arrives; set the password from it, then try **Forgot your password?** as that staff member.
6. As admin, **Email log** shows every email: sent, queued (with the reason it waits), held or failed.

### Prompt 6 walkthrough (glass design)

First time only, install the new packages (this updates `package.json` and `package-lock.json`; commit both):

```bat
cd frontend
npm install --save-exact framer-motion@12 @fontsource-variable/inter@5 @fontsource-variable/plus-jakarta-sans@5
npm install --save-dev --save-exact sharp@0.34
npm run images
```

`npm run images` remakes the sized copies in `public/*/generated/` (run it again whenever you replace a photo
or a HIRA pose). Then:

1. Open http://localhost:5173 and scroll the home page: the photo crossfades slowly; the job search sits on a
   glass card. Job cards lift on hover.
2. Sign in: a centred glass card over the sign-in photo. Inside, the sidebar is navy glass; **Collapse menu**
   at its foot shrinks it to icons (remembered). The top bar has **Go to a page**, the bell and your menu.
3. **Profile > Appearance:** choose **Dark**, then **Reduce transparency** (solid panels) and **Reduce motion**
   (no animation). The choice is kept for you in this browser.
4. As HR, **Complete onboarding** for the joiner: a short confetti burst and HIRA celebrating.
5. Review pictures: `set SCREENSHOTS=1 && npm run screenshots` saves phone and desktop screenshots, light and
   dark, of every role's main pages to `frontend\screenshots\` (not committed).

See `docs/DESIGN.md` for the tokens, glass levels, fallbacks, animation rules and image slots.

### Prompt 8 walkthrough (AI foundation, person lifecycle)

Everything works without an AI key. First time only:

```bat
docker compose build db
docker compose up -d db
cd backend
.venv\Scripts\activate
python manage.py migrate
python manage.py ai_reindex
python manage.py run_ai_evals
```

1. Sign in as admin, open **HIRA AI**: everything is off. Switch on the AI service and, say, the Employee
   self-service agent, and save (the change is in the Audit log). The provider is `fake` until you add a key.
2. Sign in as the employee and open **Ask HIRA**: accept the notice, ask "How many leaves do I have left?".
   The answer streams and is marked "AI generated". Ask to apply casual leave: a card asks you to
   **Confirm**; only then is the request sent to your manager. Tick **Use basic mode** to go back to the
   rule-based HIRA.
3. **Profile > HIRA and AI**: see when you accepted, withdraw consent, or clear HIRA's memory.
4. As HR, open a person's hiring record (`/api/people/<id>/hiring-record`), grant a manager access to the
   recruiter-only notes for a few days, and see the grant and every read in the Audit log.

A real provider: see docs/AI_ARCHITECTURE.md ("Real provider"). Keys go only in `backend\.env`.

### Prompt 9 walkthrough (career coach and recruiter copilot)

Run `python manage.py migrate` once (adds practice interviews and interview kits). Everything below works
with AI switched off; with AI on, HIRA also rewords drafts and explains in chat.

1. As the candidate, open **Practice interview**: pick a job and a round, answer by typing (or **Answer by
   voice** in Chrome or Edge) and read the feedback after each answer. Recruiters never see it.
2. Open **Career map**, choose a job and press **Get resume feedback**: weaker bullet points come with a
   rewrite you can copy. Ask HIRA "which jobs fit me?" or "how do I prepare for my interview?".
3. As the recruiter, **Post a job**: type a title, pick skills, press **Draft with HIRA** (fills empty fields
   only) and watch the **Wording check** flag words like "rockstar" or "young and energetic".
4. Open an application: **Summarise with HIRA** (skills and gaps only, no identity) and **Email the
   candidate** (draft, edit, **Review and send**, then **Confirm**).
5. On a job's **Interview plan**, press **Draft a kit with HIRA** for a round and confirm the card.
6. In HIRA's chat: "Schedule the technical round for candidate 7F3A next week" (use a real code from
   the board): a card shows the slot; nothing is booked until you confirm.

### Prompt 10 walkthrough (HIRA for HR, new joiners and employees)

Run `python manage.py migrate` once (adds the structured handbook, questions for HR and the document
fields) and then `python manage.py ai_reindex`. As admin, switch on the new **HR** agent on **HIRA AI**
if AI is on. The pages below work with AI off.

1. As HR, open **Compliance**: who is stuck in onboarding and the flags, each with a link. Open a joiner
   from **Hiring pipeline** to see the **Document check** panel; approving a document can record an
   expiry date.
2. On a draft offer, press **Draft with HIRA** under **Letter text**, edit, **Save letter text**, then send
   the offer for approval as usual.
3. As the employee, ask HIRA "apply leave next Friday", "I forgot to check out yesterday", "why is my pay
   lower this month?" or "can I carry forward earned leave?" (the answer links the handbook section).
4. Ask something the handbook does not cover ("Is there a policy on pets?"), then "raise it with HR" and
   confirm the card; HR answers it on **Questions for HR**.
5. As the joiner (`joiner@demo.example`), ask "what documents do I need?" and type your name on an
   upload.

### Prompt 11 walkthrough (performance, payroll approvals, admin audit)

Run `python manage.py migrate` once (adds goals and reviews, the payroll approval steps, the bonus rules
and anomaly flags). A fresh `python manage.py seed --reset` also creates two review cycles with goals and
one approved review, so last month's draft payroll shows a performance bonus.

1. As HR, open **Performance**: open a cycle, then calibrate and approve the review waiting for HR.
2. As the manager, open **Performance**, add a goal (try **Suggest SMART goals with HIRA**), open a review
   and press **Draft the comment with HIRA**; choose the ratings yourself and submit.
3. As the manager, open **Team insights**: run a report and read the workload numbers. Then open
   **Payroll** and **Submit to HR** last month's draft.
4. As HR, open **Payroll**: decide each anomaly flag and **Approve**. As admin, **Finalise and lock**.
5. As the employee, open the payslip: the bonus line shows its rule. Ask HIRA "why is my pay higher?"
6. As admin, open **Admin reports** or ask HIRA "who has not logged in for 60 days?".

### Prompt 12 walkthrough (Apply with HIRA)

Run `python manage.py migrate` once (adds the chat, the sign-up codes and the apply analytics). Emails
appear in the outbox or the demo inbox, as usual.

1. Signed out, open any job and press **Apply with HIRA**. Give a new email, take the 6-digit code from
   the email, then your name and a password in the secure field.
2. Upload a resume, check the extracted list (**Confirm all**, or correct one), and answer one question
   at a time. Try "around 6 lakhs", "join in a month", "go back", "change my CTC", Hindi or Telugu, or
   the microphone. On the review card, tick both boxes and press **Submit application**.
3. As the recruiter, open the application: it says "Applied via HIRA chat", shows the knock-out rules
   (add one under the job's screening questions) and has no transcript. **Analytics** shows the new
   "Apply with HIRA vs the form" section.
4. As `candidate@demo.example`, open another job's **Apply with HIRA**, answer a few questions, press
   **Switch to the form**: the answers are there. Fill one more step, **Save as draft**, and return to the
   chat with **Continue with HIRA**.

## 8. Useful commands

| Task | Command (in `backend` with the venv active) |
| --- | --- |
| Wipe and re-seed demo data | `python manage.py seed --reset` |
| Create the real admin, or make an existing account the admin | `python manage.py bootstrap_admin --email you@gmail.com` (asks for the name if new, confirms an upgrade, and asks for the password twice with a hidden prompt; there is no password option) |
| Check email setup and send one test email | `python manage.py send_test_email --to you@gmail.com` (docs/EMAIL.md) |
| Call the cron hooks locally | `curl -X POST -H "X-Tick-Secret: <INTERNAL_TICK_SECRET>" http://localhost:8000/api/internal/tick` |
| Nightly hook (leave accrual, carry-forward, missing check-outs) | same command with `/api/internal/nightly` |
| Measure the HR assistant | `python manage.py evaluate_hr --split tune` and `--split holdout` (add `--show-misses`) |
| Reset the demo by hand (same as the nightly job in demo mode) | `python manage.py seed --reset` |
| Rebuild HIRA's knowledge index (and embeddings when switched on) | `python manage.py ai_reindex` (`--keyword-only` to skip embeddings) |
| Measure HIRA's AI (routing, tools, red team; writes docs/AI_EVALS.md) | `python manage.py run_ai_evals` (`--provider anthropic` with a key costs money) |
| Stop the database | `docker compose down` (add `-v` to delete its data) |
| Re-parse resumes after an extractor change | `python manage.py reparse_profiles` (`--all` for everything) |
| Re-score after changing `matching/weights.py` | `python manage.py rescore` |
| Measure matching against the labelled pairs | `python manage.py evaluate_matching --verbose` |
| Measure Ask HIRA intent accuracy | `python manage.py evaluate_hira --verbose` |
| Run HIRA's cron work now (reminders, holds, scorecards, offer expiry) | `curl -X POST -H "X-Tick-Secret: <INTERNAL_TICK_SECRET>" http://localhost:8000/api/internal/tick` |

## Troubleshooting

- **`Missing required environment variables`**: run `python ..\scripts\generate_env.py` inside `backend`.
- **`connection refused` on port 55432**: Docker Desktop is not running, or the `db` container is stopped (`docker compose up -d db`).
- **`password authentication failed for user "talentpath"`**: you are reaching a different Postgres, usually one installed on Windows. The Docker database listens on **55432** for this reason; check `DATABASE_URL` in `backend\.env` ends in `127.0.0.1:55432/talentpath`. `netstat -ano | findstr :543` shows what is listening.
- **Typing commands into the `npm run dev` window does nothing**: that window is busy running Vite. Use a new terminal for tests.
- **403 `CSRF failed` in the browser**: open the app through http://localhost:5173 (not port 8000), so the CSRF cookie and the API share an origin.
