# People operations: hire to onboard, leave, attendance, HR assistant (week 3B)

Everything here is rule based and deterministic. Rules that HR would change
(quotas, notice, sandwich rule, shift, thresholds, holidays) are **data per
location** that hr_admin edits on **HR settings**; the code only applies them.
There is no payroll and no payment of any kind.

Code: `backend/hr/` (models, `leave.py` engine, `onboarding.py`, `attendance.py`,
`team.py`, `assistant.py`, `defaults.py`), seed data in `backend/seeding/people.py`,
screens in `frontend/src/pages/hr/` and `frontend/src/components/hr.tsx`.

## 1. Complete onboarding (was the one-click hire)

Since Prompt 2 the one-click **Hire** on the offer page is gone. Accepting an
offer moves the application to **Onboarding**: the candidate gets an onboarding
email and the **Onboarding** page with the joining documents (section 1a), and
HR is told to review them. When every document is approved or allowed after
joining, HR chooses **Complete onboarding** on the candidate's page under
**Hiring pipeline** (`POST /api/applications/<id>/onboarding/complete` with
`confirm: true`, action `onboarding.complete`), may choose a reporting manager
(prefilled with the suggestion from the offer or the job, one click to accept;
skipping is allowed and the joiner then reports to that HR person, section 3a)
and confirms with **OK**. The same hire service runs
in **one database transaction**. If any step fails, nothing is saved (tested by
forcing a failure half way).

| Step | What happens |
| --- | --- |
| Application | Onboarding → **Employee** (`hired`), with a status-history row |
| Employee record | Employee ID (`LW1001`, `LW1002`…), designation, department, location, reporting manager (optional) and joining date from the offer; the HR person who completes onboarding becomes the joiner's **HR contact** |
| Login | The same account changes role from candidate to **employee**. The change is audited (`users.role_changed`) and the person's sessions are revoked, so the next sign-in carries the new role. Their applications stay theirs and private |
| Leave | Balances credited from the joining date and prorated (see 3) |
| Checklist | Generated from the template: items for everyone plus the department's own items, each with an owner and a due date in working days from the joining date, plus an upload task for each document allowed after joining, due on the date HR set |
| Buddy | Same department, joined at least 6 months before, fewest current buddies (people still onboarding), never the reporting manager or the joiner; ties go to the most recent joiner, then the employee ID |
| First week | Seven sessions over the first five working days (welcome, meet your manager, team, lunch with the buddy, product, policies, week-one check-in) |
| Other applications | Every other open application by the person is **withdrawn** (reason `hired_elsewhere`), live offers on them are revoked, their recruiters get a polite note |
| Job | Openings go down by one; the job **closes** when openings reach zero |
| Notifications | Welcome message to the joiner, the manager, the buddy and HR (after the transaction commits) |

**Welcome page.** The new employee's first sign-in lands on `/employee`, which
sends them to `/welcome` once: employee ID, first day, manager and buddy cards,
the checklist with progress and the first-week plan. Opening it records
`welcome_seen_at`.

**Checklist tasks** have three kinds: *Mark done*, *Read and acknowledge* and
*Upload a document* (PDF, PNG or JPEG up to 5 MB, checked by content, stored
compressed and encrypted like resumes). Owners: the joiner, the reporting
manager, the buddy, HR or the IT desk (any hr_admin completes HR and IT items).
Only the owner (or hr_admin) can complete a task. When the last task is done
the employee moves from *onboarding* to *active*.

**Who sees progress.** The reporting manager, the buddy and every hr_admin see
the joiner on **Onboarding**. hr_admin also gets a *Needs attention* list:
overdue checklist items, joiners without a buddy and escalated leave.

## 2. Who approves

The **reporting relationship decides, not the role name.** An employee-role team
lead approves their reports; a hiring manager who is not your manager cannot
approve your leave. Nobody approves their own leave or attendance correction,
and peers never see each other's requests.

## 3. Leave engine

### Leave types (per location, defaults)

| Type | Quota | Credited | Notice | Max in one request | Half days | Document | Sandwich | Carry forward |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Casual | 12 / year | monthly (1 a month) | 1 day | 3 days | yes | – | off | 0 |
| Sick | 10 / year | on 1 January | none; up to 7 days back | – | yes | after 2 days | off | 0 |
| Earned | 18 / year | monthly (1.5 a month) | 7 days | 15 days | no | – | **on** | up to 15 |
| Comp-off | 0 | HR adds days (worked on a holiday) | 1 day | 2 days | yes | – | off | 0 |
| Loss of pay | unpaid, no balance | – | 3 days | 30 days | yes | – | **on** | – |

hr_admin can change every field on **HR settings → Leave types**, per location:
yearly quota, monthly or yearly crediting, proration for joiners, carry-forward
cap, minimum notice, backdating window, maximum consecutive days, half days,
document after N days, the sandwich rule and active/inactive. Changes apply to
new requests at once and are audited.

### Counting days

- Weekly offs (default Saturday and Sunday, per location) and the location's
  holidays are **not counted**.
- **Sandwich rule on:** weekly offs and holidays that sit *between* two leave
  days are counted, including when the leave on one side is another request
  (Friday approved, now Monday: the weekend counts). A weekend at the very end
  of a request with nothing after it is not counted.
- A half day counts 0.5 and must start and end on the same date.
- Leave cannot cross 31 December (apply once per year) and is limited to 60
  calendar days per request.
- The preview (`POST /api/leave/preview`) shows the day-by-day breakdown, the
  days counted, every rule that fails and the team warnings **before** submitting.
  It never saves.

### Rules checked on every request

Notice (with the earliest allowed date), backdating window, joining date,
maximum consecutive days, half-day allowed, document required, overlap with
another open request (the other half of the same day is fine), balance
(pending requests are reserved, so two quick requests cannot both pass) and
whether HR also needs to approve.

### Balances, accrual and carry-forward

- Every change is a row in an append-only **ledger** with a unique key, so the
  nightly job can run any number of times without double credit
  (`grant:`, `accrual:<month>`, `carry:`, `lapse:`, `use:<request>`, `reversal:<request>`).
- **Monthly** types credit `quota × m/12` rounded to half days, so twelve
  months add up to exactly the quota. **Yearly** types are granted on 1 January.
- **Joiners** earn from their joining month if they join by the 15th, otherwise
  from the next month; yearly types are prorated the same way.
- **Booking ahead.** A request for a later month this year may use monthly
  accruals still to come before that month (for a future year: this year's
  carry-forward plus that year's accrual). The leave page then shows
  "booked ahead of accrual" instead of a negative balance.
- **Year end** (nightly, idempotent): unused days carry into the new year up to
  the cap; the rest lapses (a negative ledger row in the old year).
- hr_admin can adjust a balance (for example comp-off) with a note; audited.

### 3a. Reporting managers and the approver rule (D-165)

- The reporting manager is **optional**. The admin create and invite forms no
  longer ask for one, and nothing is blocked without one. **Managers never have
  a reporting manager**; recruiters, HR and admins do not need one.
- **Effective approver** (one service, `backend/hr/people.py`, used by leave,
  regularisation, escalation, team calendars, attendance views and payroll):
  the reporting manager if there is one; otherwise the employee's **HR contact**
  (the HR person who completed their onboarding, or the **default HR contact**
  the admin sets on the People page); otherwise any HR. Nobody is ever their
  own approver.
- **Only the admin assigns managers**, on **People** (`/admin/staff`): columns
  role, department, status (Active, Invite pending, Deactivated) and reporting
  manager ("Unassigned, reports to HR: <name>"); filters by role, status,
  department and **Unassigned**; **Assign**, **Change** and **Remove** per row
  and **Assign reporting manager** for several selected people, each after
  "Are you sure?". Only active managers who accepted their invite can be chosen
  (same department first); no self-assignment and no cycles. The admin
  dashboard's **Needs you** shows "N employees have no reporting manager" with
  an inline Assign.
- Every change is audited (`people.manager_assigned`, `people.manager_removed`)
  and the employee, the new manager and the previous manager get an email and a
  notification. Requests already waiting keep their approver; new ones follow
  the new line.
- `POST /api/people/reporting-manager` (`people.assign_manager`, admin only,
  `{users, manager | null, confirm: true}`), `GET/PUT /api/people/settings`
  (`people.settings`, admin), `GET /api/people/picker?role=recruiter|hr|manager|interviewer&department=&q=`
  (`people.picker`, recruiter, HR, admin).
- **Invites.** A staff invite's link works for `STAFF_INVITE_MINUTES` (60 by default). The People page
  shows **Resend invite** on pending rows (`POST /api/people/<id>/resend-invite`, `people.resend_invite`,
  admin, confirmed, audited). `python manage.py people_report` lists real accounts with role, status and
  the dropdowns they can be chosen in (read only, no secrets).
- **People pickers** (one component): only active people who accepted their
  invite can be chosen; pending invites show greyed out as "Invite pending";
  deactivated people are hidden; the list refreshes on focus and every 30 s,
  so a newly accepted invite appears by itself. The job form uses them for
  Recruiter (the creator by default; only HR can hand a job to another
  recruiter), HR contact (HR posting the job by default), Hiring manager and Interview panel (managers and
  tagged interviewers; sets the pool of the technical rounds, sent only when
  changed).
- **Migration** (`hr/0008_reporting_people`, `jobs/0006_reporting_people`):
  existing employees keep their managers, except people with the manager role,
  whose manager is cleared with an audit row; HR contacts are filled in from
  the onboarding audit log. No required-field constraint remains.

### Approvals, delegation, escalation

1. The request goes to the **effective approver** (section 3a): the reporting
   manager, or the HR contact when there is no reporting manager.
2. If it is longer than the location's **HR threshold** (default 5 days), the
   manager's approval moves it to **HR** (any hr_admin) for a second approval.
3. **Delegation:** if the approver is on approved leave that day, the request
   goes to *their* manager, and so on up the line. Pending requests are moved
   by the tick when an approver goes on leave.
4. **Escalation:** pending for more than **48 hours** (configurable per
   location) → it goes one level up, is flagged *escalated* and appears in HR's
   *Needs attention* list; hr_admin can then decide it directly.
5. Nobody left in the reporting line → the HR contact; with no HR contact, any HR.
6. Rejections need a reason (5+ characters), shown to the employee.
7. The employee can **cancel** before the start date; approved days return to
   the balance.

Every step is in the request's timeline (submitted, assigned, delegated,
escalated, approved, rejected, cancelled) and in the audit log.

## 4. Team calendar and clash warnings

- A **team** is the people who share a reporting manager. Managers can switch
  to **My reports**; hr_admin can open any team. People without a manager are
  in HR's view, through their HR contact.
- The calendar shows approved and pending leave, holidays and joiners for a
  month. **Peers see who is off and when; the leave type and reason are shown
  only to the team's manager and hr_admin.**
- **Clash warning:** while applying (and while approving), if the team would
  drop below the location's availability threshold (default 50 %) on a counted
  day, the form says, for example, "2 of 4 people in Vikram Natarajan's team are
  already off on Tue 8 Dec (1 would be available)." Warnings **inform; they never
  block**. Rejected and cancelled leave does not count.

## 5. Attendance

- Web **check-in** (office or remote) and **check-out**. **No location is
  recorded.**
- General shift per location (default 09:30–18:30) with grace minutes (default
  15): later check-in is **late**, earlier check-out is **early**.
- The nightly job flags **missing check-outs** on earlier days and tells the
  person once.
- **Regularisation:** a correction for a past working day in the last 30 days
  (times, mode, reason), approved by the reporting manager (same line as leave;
  HR when there is none). Approval rewrites the day and recomputes the flags.
- Monthly summary for the employee; managers see their direct reports, hr_admin
  sees everyone.

## 6. HR assistant (Ask HIRA for employees)

Ask HIRA uses the same rule-based engine as the candidate assistant (normalise
Hinglish written in English letters → spell-correct → keyword intents → BM25 over
the handbook and the person's own leave rules). Staff with an employee record
get HR answers; everything else falls back to the general assistant.

| Intent | Example | Answer |
| --- | --- | --- |
| Leave balance | "meri kitni chutti baki hai" | Own balances per type, as a table |
| Apply leave | "apply casual leave next Friday" | A **confirmation card** with the engine's day count, errors and team warnings. The employee presses **Confirm**, which calls the normal leave API. **The assistant never submits by itself.** |
| Holidays | "upcoming holidays" | Next holidays at their location (marked as demo data to verify) |
| Buddy / manager | "who is my buddy" | Name and designation |
| Onboarding | "what is left in my onboarding" | Progress and next items |
| Attendance | "my attendance this month" | Present, office/remote, late, missing check-outs |
| Pending for me | "what's pending for me" | The leave and corrections waiting for this person, without reasons |
| Policy | "what is the sandwich rule" | The most relevant handbook or leave-rule passage, with a link to its source on **Policies and holidays** |

**Privacy:** answers only read the signed-in person's records. A question that
names a colleague's leave or attendance is refused ("I can only share your own
leave and attendance"). Reasons are never shown in the pending list.

### Evaluation

`python manage.py evaluate_hr --split tune` and `--split holdout` (add
`--show-misses`). 64 employee questions written before the first measurement,
including typos and Hinglish, split 32 tuning / 32 holdout. The holdout split
was only measured, never used to change the rules.

| Split | Intent accuracy |
| --- | --- |
| Tuning | **32 / 32 (100 %)** |
| Holdout | **25 / 32 (78 %)** (was 27 / 32 before the Prompt 10 handbook) |

Re-measured after Prompt 10 replaced the handbook with structured chapters (section 13). Two holdout
answers changed with the new sections and now count as misses as the questions were written: "is work
from home allowed" picks the home-setup section instead of the hybrid-work one, and "who can i talk to
about harassment" picks the new POSH section instead of the code of conduct. The holdout expectations
were not changed. Holdout misses, kept as they are:

| Question | Expected | Got |
| --- | --- | --- |
| how much earned leave do i have | leave balance | earned-leave policy |
| who approves my leave | my manager | pending for me |
| which documents do i still need to upload | onboarding status | sick-leave documents policy |
| did i miss any check outs | attendance this month | attendance policy |
| mere paas kya pending hai | pending for me | leave cancellation section |
| is work from home allowed | hybrid-work section | home-setup section |
| who can i talk to about harassment | code of conduct section | POSH section |

The pattern: questions that mix a policy word (earned, documents, check-out)
with a personal one lean towards the policy answer. Fixing that belongs to a
future round with fresh holdout questions.

## 7. Demo data (seed)

`python manage.py seed --reset` adds, on top of weeks 1 to 3A:

- **30 employees** across departments in Hyderabad and Bengaluru with managers
  and buddies (the five demo logins are among them; `employee@demo.example` is
  Divya Pillai, an engineer who reports to Vikram Natarajan, `manager@demo.example`).
- **Holiday calendars** for both locations: national holidays plus Telangana
  (Hyderabad) and Karnataka (Bengaluru) state holidays for 2026 and early 2027,
  each marked "Demo data: verify against the official holiday list". Moon-based
  dates can move by a day.
- **Leave** in every state: pending, approved, rejected, cancelled, one
  delegated and one escalated request; comp-off credits.
- **Attendance** for the last 30 days with late and early days, missing
  check-outs and regularisations.
- **Three people mid-onboarding** with partly done checklists.
- **One joiner ready for Complete onboarding:** Ishaan Malhotra
  (`joiner@demo.example`) for "Frontend Engineer (React)" (recruiter Kabir
  Mehta), reporting to Vikram Natarajan, joining about a week from the seed date.
  Three of Vikram's reports are already off six working days after that, so his
  first leave request shows a clash warning.

## 8. Scheduled work

| Hook | Work |
| --- | --- |
| Tick (`POST /api/internal/tick`) | Leave delegation and escalation (plus week 3A's interview work and offer expiry) |
| Nightly (`POST /api/internal/nightly`) | Monthly accrual and yearly grants, year-end carry-forward, missing check-outs (plus token and outbox clean-up) |

All of it is idempotent: running a hook twice changes nothing the second time.

## 9. Known limits

- Leave is counted in whole and half days; hourly leave is out of scope.
- A year-end carry-forward is computed once; leave for last year approved or
  cancelled after the carry-forward does not re-run it (HR can adjust).
- Holidays are demo data; HR must replace them with the official list.
- One general shift per location; rosters and night shifts are out of scope.

## 10. Joining documents (Prompt 2)

Code: `backend/hr/documents.py`, views in `backend/hr/pipeline_views.py`, pages
`frontend/src/pages/candidate/CandidateOnboardingPage.tsx` and
`frontend/src/pages/hr/HrCandidatePage.tsx`. Decisions D-93 and D-94.

| Document | Notes |
| --- | --- |
| Photo ID | Aadhaar, passport, voter ID or driving licence, with its number (format checked) |
| Address proof | |
| PAN card | With the PAN (format checked) |
| 10th and 12th marksheets | |
| Degree or provisional certificate | |
| Previous offer letter and relieving letter | Only when the application form says the candidate has work experience |
| Bank details | A form: account holder, bank, IFSC (format checked) and account number |
| Passport photo | |

- **Files:** PDF, JPG or PNG, checked by their bytes, at most 5 MB, stored
  compressed and encrypted. Opening one is audited and sent with `no-store`.
- **Numbers:** ID, PAN and account numbers are stored encrypted and shown masked
  everywhere (last four characters), to HR as well.
- **Review by HR**, each with **OK**: **Approve**; **Request re-upload** with a
  reason of at least 10 characters (emailed to the candidate; the earlier file's
  details are kept); **Will submit after joining** with a reason and a future due
  date (it becomes a checklist task after Complete onboarding).
- **Internal movers** (employees hired through an internal job) need no documents.
- **Seed:** documents in every review state, at least one allowed after joining,
  and `joiner@demo.example` ready for Complete onboarding.

## 11. Login and work time (Prompt 3)

Code: `backend/hr/worktime.py`, `backend/hr/worktime_views.py`, page `/worktime`. Decisions D-95 and D-96.

- Signing in and out of TalentPath is recorded per session for people with an employee record: start,
  last token refresh and sign-out. Nothing about place, IP address or device.
- Per person per IST day: first login, last logout, check-in, check-out, hours (check-out − check-in, or
  the sign-in span without a check-in), late, early, absent, on leave (half days marked), holiday.
- Scope: your own days and your direct reports'; admin sees everyone. Filters: dates (up to 62 days),
  person, department, status (including late and left early). CSV with the same filters.

## 12. Payroll (Prompt 3, calculation only)

Code: `backend/payroll/` (`rules.py` holds every rule and rate), pages `/payroll` and
`/payroll/payslips/:id`. Decisions D-97 to D-99.

| Step | Who | What happens |
| --- | --- | --- |
| Enter pay | The joiner's manager (HR for people without a manager, or admin) | Monthly in-hand pay; the hourly and daily rates are shown before saving with OK |
| Draft | Automatic | One run per manager per month; recomputed from attendance and leave until finalised |
| Review | Manager (HR prepares the run of people without a manager, D-165) | Adjustment with a reason (audited), approved overtime when the location has it switched on |
| Submit | Manager | After the month has ended and with every pay entered, with OK; the figures freeze (Prompt 11) |
| Approve | HR | After deciding every anomaly flag, with OK, or return to the manager with a reason (Prompt 11) |
| Finalise and lock | Admin | With OK; payslips appear and employees are told (Prompt 11, D-141) |
| Correction | Manager asks, admin approves | Added to the payslip as its own line; the finalised line never changes |
| Payslip | Employee | Read only, with the attendance and leave behind it, and a PDF marked as a demo |

Per location settings (HR or admin, `/api/payroll/policies`): working days per month (default 22),
hours per day (8), overtime on or off (off) and its multiplier (1.0). Amounts are integer paise,
rounded half up once per amount. Pay is encrypted and seen only by the employee, their manager and admin
(and HR while approving a submitted run, D-138). Performance bonus, anomaly flags and the approval order:
docs/PERFORMANCE_AND_PAYROLL.md.

## 13. HIRA for HR, new joiners and employees (Prompt 10)

### Handbook

`hr/handbook.py` holds a fictional handbook as structured sections (chapter, slug, title, keywords, body,
audience): leave policy (overview with each leave type's quota, accrual and carry-forward written from the
same defaults the leave engine uses, applying, cancelling, sandwich rule, carry forward, sick-leave
documents, parental leave), attendance and working hours (shift, grace, regularisation), work from home,
code of conduct (dress code, gifts), anti-harassment (POSH) and grievances, expenses and travel, IT and
data security, holidays, probation and notice period, and payroll basics (pay date, corrections, bank
details). Five "HR procedures" sections are HR-only (POSH inquiry, document verification, leave
escalation, probation confirmation, exit). Migration `hr/0007` and `seed` / `ai_reindex` insert or
update sections by slug and never delete one.

The policies page groups sections by chapter with an anchor per section (`/hr/policies#<slug>`); HR also
sees the HR-only sections, marked "HR only". In knowledge search the HR-only sections carry the `hr`
label, which is filtered before ranking (D-124), so they never reach an employee, a manager, a recruiter
or a candidate, not even as a low-ranked hit.

HIRA's answers name the exact section with its link; if the model's answer leaves the link out, the
server adds "Source: …". A hit must share at least two of the question's topic words (all of them if it
has fewer) or HIRA says the handbook does not cover it and offers to send the question to HR: a card the
person confirms, then a **Question for HR** that HR answers on **Questions for HR** (`/hr/tickets`, with
notifications both ways). For leave questions the answer also includes the person's location's live leave
rules as the leave engine describes them, so the numbers never come from the model.

### HR (rules, not AI)

| What | Where | Rules |
| --- | --- | --- |
| Onboarding tracker ("who is stuck?") | **Compliance** page, HIRA `onboarding_tracker` | Joiners at Onboarding with documents not uploaded, re-upload requested or waiting for review, items allowed after joining with due dates, and new employees with overdue checklist tasks; each with a link |
| Document checker | Candidate page (**Document check**), HIRA `check_joiner_documents` | Missing or overdue documents (joining date from the accepted offer, after-joining due dates), wrong file types (photo must be an image; extension must match the content), documents HR marked as expiring (an optional expiry date when approving; warning 60 days ahead), and a name typed on the form that does not match the profile name (word sets, order and initials ignored) |
| Compliance flags | **Compliance** page, HIRA `compliance_flags` | Overdue documents, probation ending within 30 days (joining date plus 6 months), missing approved bank details for hired employees, pending leave older than the location's escalation limit |
| Offer letter text | Offer page (**Letter text**), HIRA `draft_offer_letter` | See below |

Identity documents never go to an AI provider: the checker reads files and typed names on the server and
HIRA's tools pass on only document labels, statuses, dates and the flag text (no file, ID number, account
number or typed name). A test checks what the fake provider received.

**Offer letters.** The letter is the fixed template filled from the offer record (designation, pay,
joining date, validity and closing). The only free text is a welcome paragraph and a role summary
(500 characters each). **Draft with HIRA** writes them from facts without pay (first name, company,
designation, department, location, manager, joining date, the job's responsibilities); the model may only
reword that draft and anything with pay words is replaced by the rule draft. Nothing is saved by drafting:
HR edits, saves (pay in the free text is refused) and then submits the offer for the hiring manager's and
HR's approval as before. Saving is possible only on a draft or a returned offer.

### New joiners

A candidate with an accepted offer gets the onboarding guide: what is still to upload and how (PDF, JPG or
PNG up to 5 MB, bank details as a form), the joining date and reporting manager from the offer, what
happens next, and handbook answers. Each upload can carry "your name as written on this document"
(optional, not for the photo) for the name check. A new employee in onboarding gets their buddy, manager,
first-week sessions and checklist. Reminders: the nightly job notifies each joiner of pending documents,
after-joining items due within 3 days and their own checklist tasks due by tomorrow, at most once every
3 days, through the normal notification and email service.

### Employees (own data only)

| Ask | What happens |
| --- | --- |
| Leave balance | The leave engine's balances |
| "Apply leave next Friday", "kal chutti chahiye" | Dates read from words (typos and Hinglish too), then a card checked by the leave engine (days counted, clash warning); the request exists only after Confirm and goes to the manager |
| Cancel a future leave | A card; after Confirm the normal cancellation (only before it starts) |
| "I forgot to check out yesterday" | A regularisation card for a past working day (times from the record or the shift); after Confirm it goes to the manager |
| Payslips | The person's finalised payslips with links |
| "Why is my pay lower this month?" | Loss-of-pay days, paid leave, overtime, adjustments and corrections with their reasons and the difference from last month, all from the stored payroll lines; the number checker replaces any answer with a figure not in those results by this breakdown |
| Learning | The next level's missing skills from the skill graph with curated links only |
| Holidays, buddy, manager, handbook | From the location calendar, the employee record and the handbook |

HIRA has no tool that approves anything, reads another employee's leave, attendance or pay, or changes a
payroll figure.
