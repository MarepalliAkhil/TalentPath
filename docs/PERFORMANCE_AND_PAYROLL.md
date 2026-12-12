# Performance reviews and performance-based payroll (Prompt 11)

This covers goals and quarterly reviews, manager insights, the performance bonus, the payroll approval
order, anomaly flags and the admin audit agent. Decisions D-136 to D-143 in docs/DECISIONS.md.

The short version: **people rate, approve and lock; fixed rules calculate pay; HIRA drafts and explains.**
No AI calculates, changes or approves a rating, a payroll figure or an approval.

## 1. Goals and reviews

Code: `backend/performance/` (`models.py`, `services.py`, `views.py`), pages `/performance` and
`/performance/reviews/:id`.

| Step | Who | What happens |
| --- | --- | --- |
| Open a cycle | HR | A quarter by default (any start date picks its quarter); self-review due 7 days after it ends, the manager's 14 days after; all dates can be set. Every active employee with a manager gets a review |
| Goals | The direct manager (or HR) | Title, how it is measured, target, weight (1 to 100 %; the weights of one cycle may not pass 100 %) and due date. **Suggest SMART goals with HIRA** fills drafts from the role, the next level's missing skills and an optional focus; nothing is saved until the manager saves a goal |
| Progress | The employee | Progress per goal (0 to 100 %) until the review is submitted |
| Self-review | The employee | At least 20 characters; the manager is told |
| Manager review | The direct manager | A rating 1 to 5 for each goal, an overall rating and a comment (weights must add up to 100 %). Private notes are visible to the manager and HR only. **Draft the comment with HIRA** writes from goal progress, the attendance summary and the private notes; the draft never contains a rating and is refused if the model adds one |
| Calibrate and approve | HR | Keep the rating or set a calibrated final rating (a note is then required), approve, or return to the manager with a reason. HR cannot approve their own review |
| Read | The employee | Ratings and comments appear only after HR's approval; before that the employee sees the status only |

The rating that counts is HR's calibrated rating if set, otherwise the manager's overall rating. Review
text, notes and comments are encrypted at rest.

## 2. Manager insights

Code: `backend/performance/insights.py`, page `/team/insights`, HIRA's performance agent.

Approved reports (a fixed list with validated parameters; there is no free-form query anywhere), always
over the asking person's **own direct reports**:

| Report | Parameters |
| --- | --- |
| Team attendance for a month | month |
| Leave taken | months back (1 to 12) |
| Overtime trend | months (1 to 6) |
| Leave not taken | none |
| Late logouts (after 21:00 IST) | days back (7 to 90) |
| Goal progress this cycle | none |
| Team members | none |

**Workload signals** (per person): overtime per month for the last 3 months (time beyond the location's
shift length), the longest run of 10-hour days in the last 30 days, months since the last leave, and
days with a logout after 21:00 in the last 30 days. Each comes with its usual range and an "above the
usual range" marker. They never label a person ("burnout", "attrition risk" and the like are never
used), nothing happens automatically, and each employee sees their own signals on their profile.

**Pending approvals**: leave requests, attendance corrections, payroll runs to submit and reviews to
write, each with a link.

## 3. Performance bonus (deterministic)

Code: `backend/payroll/bonus.py`, `payroll/rules.py` (`bonus_percent`, `bonus_amount`), settings
`/api/payroll/rules` (HR or admin, audited).

| Rule | Default |
| --- | --- |
| Paid in | The payroll month after the month in which HR approved the review |
| Percent of the monthly in-hand pay, by final rating | 5 = 15 %, 4 = 10 %, 3 = 5 %, 2 = 0 %, 1 = 0 % |
| Attendance condition | Loss-of-pay days inside the review cycle at most 2 (unpaid leave plus unexplained absences on working days, after joining) |
| Cap | INR 50,000 per bonus |
| Rounding | Half up to the paisa, once, before the cap |

Every payroll line now stores `items`: each line item (monthly pay, loss of pay, overtime, adjustment,
bonus) with its amount, the rule in words and its inputs. The bonus inputs include the review, cycle,
rating, percent, loss-of-pay days in the cycle, the limit, the cap and whether it was capped or not
eligible. The net pay includes the bonus. HIRA's pay explanation reads these stored figures and passes
the number checker.

## 4. Payroll approval order and locking

Supersedes D-97's and D-99's "the manager finalises".

| Step | Who | What happens |
| --- | --- | --- |
| Prepare | The manager; HR for people without a manager (D-165; never their own pay) | The draft follows attendance and leave; adjustments need a reason |
| Submit | The manager, with OK | After the month has ended and with every pay entered. The figures freeze and the anomaly checks run |
| Approve or return | HR, with OK | Every open anomaly flag must be resolved or acknowledged (with a note) first. Returning needs a reason and sends the run back to draft. HR cannot approve a run that holds their own pay or that they prepared themselves (another HR person approves it) |
| Finalise and lock | Admin, with OK | Payslips appear and employees are told |
| Correct | The manager asks, admin approves | Added to the payslip as its own entry; the locked line never changes |

HR sees the pay figures of a run only once it is submitted (to approve it); otherwise D-98 stands.

## 5. Anomaly flags

Code: `backend/payroll/anomalies.py`. Statistics and rules, no AI. Thresholds in `/api/payroll/rules`.

| Flag | Rule |
| --- | --- |
| Pay changed a lot | Net pay differs from the person's own average over their last 6 finalised months by more than 25 % (and, with 3 or more months that vary, by more than 3 standard deviations) |
| Hours far above the team | Overtime more than 2 standard deviations above the rest of the team (at least 3 people) and at least 10 hours |
| Same bank account on two employees | Compared by a keyed hash of the approved bank details; account numbers are never shown |
| Payroll for someone who has exited | The person's lifecycle is Exited |
| Bonus without an approved review | A bonus whose review is missing or not approved |
| Adjustment without a reason | An adjustment with a reason under 10 characters |

Flags keep their decision when a run is checked again; a flag whose condition is gone is marked "no
longer applies". The queue is on **Payroll** for HR and admin (`/api/payroll/review-queue`).

## 6. Admin audit agent

Code: `backend/accounts/admin_reports.py`, page `/admin/reports`, HIRA's admin agent. Admin only; every
run is audited.

| Template | What it lists |
| --- | --- |
| Who changed roles | Role changes in the last N days (from the audit log), who changed them and the reason |
| Failed sign-ins | Failed and locked sign-ins per day and email domain |
| Users with no sign-in | Active staff whose last sign-in (audit log or login session) is older than N days, 60 by default |
| AI usage and cost this month | HIRA turns and estimated cost per agent |
| Emails that failed | Failed emails with kind and recipient domain (never the text) |
| Accounts by role, deactivated accounts | The access review |
| Payroll runs and anomaly flags | Runs, who approved and locked them, open flags |

HIRA can prepare a **deactivation card** for one account (never an admin account, never the admin's
own); the admin confirms it, then the normal account change runs (signed out everywhere, audited).

## 7. Who sees what

| Data | Employee | Direct manager | HR | Admin |
| --- | --- | --- | --- | --- |
| Goals | own | team | all | no |
| Review ratings and comments | own, after HR approval | team | all | no |
| Private manager notes | no | team | all | no |
| Workload signals | own | team | own team | no |
| Pay figures | own payslips | team | runs waiting for HR, own team | all |
| Anomaly flags | no | no | yes | yes |
| Admin audit reports | no | no | no | yes |

## 8. Known limits

- The demo has one HR person. The payroll run that holds HR's own pay (people without a manager) can
  therefore not be approved by HR in the app, by design; the seed records that HR step itself (no
  approver name) for the months it locks. With a second HR account the normal flow applies.
- Workload signals use sign-in and attendance times; someone who forgets to check out shows shorter days.
- The bonus attendance condition counts loss-of-pay days with today's attendance and leave records for
  the cycle, so a later regularisation can change whether a bonus is due until the month is submitted.
- Anomaly thresholds are defaults chosen for the demo data, not tuned on real payroll.
