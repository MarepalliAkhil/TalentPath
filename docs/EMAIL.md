# Email delivery

Every email the app writes goes through one service (`backend/notifications/services.py` → `notifications/delivery.py`). It is always saved in the outbox first, so admins can read it under **Email log** and the person gets a bell notification, whether or not a real email leaves the server.

## Providers

| `EMAIL_PROVIDER` | What happens | When to use |
| --- | --- | --- |
| `console` (default) | Nothing is sent. One log line per email (recipient masked). Status **sent** with provider `console`. | Development, tests, any demo |
| `smtp` | Sent through an SMTP server (Gmail by default) with `EMAIL_HOST_USER` and `EMAIL_HOST_PASSWORD`. | Your own PC |
| `api` | Sent over HTTPS to Brevo or Resend with `EMAIL_API_PROVIDER` and `EMAIL_API_KEY`. | Render's free plan, which blocks outbound SMTP ports 25, 465 and 587 (since September 2025) |

The server refuses to start with `smtp` and no user or password, or with `api` and no provider or key. Tests always use `console` and drop every credential (`config/test_settings.py`).

## From and Reply-To (Prompt 5)

The From line reads `TalentPath <sending address>` (`EMAIL_FROM_NAME` and `EMAIL_FROM`, which defaults
to `EMAIL_HOST_USER`). Replies go to `EMAIL_REPLY_TO`, or to the author email in `shared/brand.json`
when that is empty.

## Send a test email

```
cd backend
.venv\Scripts\activate
python manage.py send_test_email --to you@gmail.com
```

It sends one branded email straight away and prints `Sent through smtp`, or the exact reason it was not
sent (for example `535 5.7.8 Username and Password not accepted`), never the password. With
`EMAIL_PROVIDER=console` it says that nothing left the machine.

## Gmail with an App Password (local)

1. Your Google account needs **2-Step Verification** on (Google Account → Security).
2. Open https://myaccount.google.com/apppasswords, type a name such as `TalentPath local` and choose **Create**.
3. Google shows a 16-character password once. Copy it. It is not your Gmail password; you can revoke it on the same page at any time.
4. In `backend\.env` (never in `.env.example`, never in git):

   ```
   EMAIL_PROVIDER=smtp
   EMAIL_HOST_USER=yourname@gmail.com
   EMAIL_HOST_PASSWORD=abcdefghijklmnop
   EMAIL_FROM_NAME=TalentPath
   ```

   The App Password may be typed with or without the spaces Google shows. Leave `EMAIL_FROM` empty: Gmail only
   sends as the account itself. Optional while testing: `EMAIL_ALLOWLIST=yourname@gmail.com` limits real sends
   to your own inbox, **but then nobody else receives anything** (their emails are *held*). Remove the line when
   you want every real user (any role) to get email.
5. Restart the backend. Trigger an email (for example register a new candidate with your Gmail address) and open **Email log** as `admin@demo.example`: the row shows `sent` with provider `smtp`.

If you pasted an App Password anywhere public (a chat, a screenshot, a commit), revoke it and make a new one.

## Why emails did not arrive (2026-11-27) and how to check

What was found on the development machine, in order of the checks (values never printed, only "set" or "missing"):

| Check | Result |
| --- | --- |
| `backend\.env` loaded | yes; `EMAIL_PROVIDER=smtp`, `EMAIL_HOST_USER` set, `EMAIL_HOST_PASSWORD` set (16 characters) |
| Sender | `EMAIL_FROM` empty, so the From address is the Gmail account itself (correct); TLS on port 587 |
| Fake-domain filter | only the seeded `*.example` and reserved test domains; real addresses pass |
| **`EMAIL_ALLOWLIST`** | **set to a single address that was neither the sending account nor any user's: every other email was *held* ("Not on EMAIL_ALLOWLIST"). This was the cause.** The line is now commented out in `backend\.env` (the old value is kept on the commented line). |
| Queue | emails go straight after the transaction commits (a background thread). Retries and rate-limit waits were only picked up by the production tick, which nothing calls on a laptop; `runserver` now starts a small worker for them (below). |

Also by design: the seeded demo accounts (`*@demo.example`, `*@candidates.example`) are fictional and never
receive mail. To see real email for a role, use a real address: register as a candidate, invite staff from
**People**, or make your own account the admin with `bootstrap_admin` (docs/START_HERE.md).

To check the setup at any time:

```bat
cd C:\Users\akhim\Downloads\talentpath\backend
python manage.py send_test_email --to akhimarepalli666@gmail.com
```

It prints `backend\.env: loaded`, the provider, `set`/`missing` for the account and App Password, whether the
sender is the account, the allowlist size and any warning, then sends one email and says what happened. The
admin **Email log** (`/admin/outbox`) shows the same setup summary at the top, and every email with its status
(sent, queued, held, failed) and the exact error text with secrets removed.

### Local queue worker

`python manage.py runserver` (only the process that serves requests, not the auto-reloader, migrate or tests)
starts a background worker that sends queued emails every 30 seconds: retries after a failure, emails waiting
for a rate-limit window, and any left behind when the server restarted mid-send. It is on when `DEBUG=true`
and not in production; turn it off with `EMAIL_DEV_WORKER=false`, change the interval with
`EMAIL_WORKER_SECONDS`. In production the tick (cron) does this.

## Brevo or Resend (production)

Set `EMAIL_PROVIDER=api`, `EMAIL_API_PROVIDER=brevo` (or `resend`) and `EMAIL_API_KEY` in Render's dashboard, plus `EMAIL_FROM` set to a sender address the provider has verified. Both providers have free tiers with daily limits; check their pricing pages, because limits change. Resend needs a domain you own to send to anyone other than yourself.

## Safety rails

| Rail | Default | Variable |
| --- | --- | --- |
| Reserved and fake domains are never sent (`example.com`, `example.net`, `example.org`, `example`, `test`, `invalid`, `localhost`, anything ending `.example`, `.test`, `.invalid` or `.localhost`, and the seeded `demo.example`): status **held**, kept in the outbox | always | |
| Allowlist: when set, only these addresses or `@domains` receive real mail; others are **held** | empty (no allowlist) | `EMAIL_ALLOWLIST` (comma separated) |
| Per recipient per hour | 10 | `EMAIL_MAX_PER_RECIPIENT_PER_HOUR` |
| Per hour (all recipients) | 60 | `EMAIL_MAX_PER_HOUR` |
| Per day | 250 | `EMAIL_DAILY_CAP` |
| Attempts before **failed** | 5, retried after 1, 5, 15 and 60 minutes | `EMAIL_MAX_ATTEMPTS` |

Limits count only real sends (not `console`). An email over a limit stays **queued** with the reason
("Waiting: Daily email cap reached") and is sent by the tick (`/api/internal/tick`, production) or the local
worker (`runserver`) when the window frees up; it is never dropped or held for good. Gmail lets a personal account send a limited number of emails a
day (about 500), so the default cap of 250 leaves room. Credentials are read from the environment only. Error messages saved in the log have the password, the API key and anything shaped like a key removed.

## Templates and preferences

`backend/notifications/templates.py` maps every operation email (registration, interview links, offers, onboarding, leave, payslips…) to a category and a button. Each email has a plain-text part and a branded HTML part built from `shared/brand.json`; the last link in the text becomes the button. On **Profile → Notifications** people switch categories off (applications, interviews, offers, onboarding, leave, payroll, team). Account emails (registration, password, account changes) cannot be switched off.

## Candidate emails (D-172)

The emails a candidate gets about an application are written in a large-company style by
`backend/notifications/candidate_emails.py`, in the job's **fictional** company name and colour
(never a real company):

| Template | Sent as kind | Subject |
| --- | --- | --- |
| Application received | `application_received` | `Application received: {Job title} (Ref APP-YYYY-NNNNN)` |
| Shortlisted: online assignment (opens, deadline, time allowed) | `assignment_link` | `You are shortlisted: online assignment for {Job title} (Ref …)` |
| Interview invitation (date, time, time zone, mode, .ics attached) | `interview_scheduled` | `Interview invitation: {Job title}, {date and time} (Ref …)`; `rescheduled` / `link added` variants |
| HR round invitation (.ics attached) | `interview_scheduled` | `HR round invitation: {Job title}, {date and time} (Ref …)` |
| Offer | `offer_sent` | `Offer of employment: {Job title} (Ref …)`; the salary stays in the letter |
| Onboarding welcome | `welcome` | `Welcome to {Company}: your first day is {date}` |
| Not selected (kind, with similar jobs) | `application_status` | `Your application for {Job title} (Ref …)` |
| Other stage updates | `application_status` | `Update on your application: {Job title} (Ref …)` |

Each has a plain-text part and an HTML part: tables with inline styles, 600 px wide, a dark-mode
block, the greeting by first name, a summary table, "What happens next", one button with the link
written out, the Talent Acquisition Team signature, a privacy line linking to `/privacy`, an
equal-opportunity statement, "This is an automated message; to reply, use the link above." and
"{Company} · fictional company for demonstration". Every value is escaped and only http(s) links
are used. The builders read only what a candidate may see, so notes, scores, fit bands, rejection
reasons and other candidates never reach an email.

**Reference numbers.** Every application has a reference such as `APP-2026-48213` (random digits,
unique). It appears in the emails, on the candidate's dashboard and in the staff application drawer.
It is only a label: opening an application still needs sign-in and the usual checks.

**Previews.** **Admin → Email log → Candidate email templates** shows every template with sample,
fictional data (`GET /api/outbox/previews`, admin only), at email width or phone width, with the
plain text and the .ics attachment.

## Message threads and replies (D-175, D-178)

Staff can write to a candidate (about one job) or an employee from **Messages**, the candidate card,
the employee's onboarding page or the browser extension. Who may contact whom: recruiters their jobs'
candidates; HR candidates in the HR stages (selected, HR round, offer, onboarding) and employees;
managers their team; employees their manager and HR contact; admin any user (admin can also read
every thread in the audit view, read only). Candidates reply in their own threads. Internal notes are
a different thing and never appear in a thread.

Each message is emailed (category `messages`, which people can switch off on their profile; the bell
always shows it) in the company layout above, with a **Reply in TalentPath** button. Each message
records its direction (outgoing or incoming) and its delivery status.

### Mode 1: replies by email (inbound parsing)

Set all three on Render (and `INBOUND_PROVIDER=brevo`, the default):

| Variable | Value |
| --- | --- |
| `INBOUND_DOMAIN` | A subdomain that only receives replies, for example `reply.yourdomain.com`. |
| `INBOUND_WEBHOOK_SECRET` | 32 or more random characters. Brevo sends it with every inbound webhook. Secret. |
| `THREAD_TOKEN_SECRET` | 32 or more random characters. Signs the reply addresses. Secret; changing it makes old reply addresses stop working. |

Make each value with `python -c "import secrets;print(secrets.token_urlsafe(32))"`.

Every thread email then gets a Reply-To like `reply+<token>@reply.yourdomain.com`. The token is a
random key kept on that thread member followed by an HMAC-SHA256 signature (`THREAD_TOKEN_SECRET`).
It names no thread, person or ID, cannot be guessed, and an edited one fails the signature. A reply is
accepted only from the member's own address. `POST /api/email/inbound`:

- checks the secret (`X-Webhook-Secret` header, `Authorization: Bearer <secret>`, HTTP Basic
  password, `?key=<secret>` in the URL, or an `X-TalentPath-Signature: sha256=<HMAC of the body>`);
- reads the provider's format through an adapter (`messaging/inbound.py`: Brevo built in; another
  provider is one more class);
- strips quoted history ("On ... wrote:", "Original Message", "From:" blocks, lines starting with
  ">") and signatures ("-- ", "Sent from my ..."), and keeps the original text for reference (staff see
  **Show the original email**);
- accepts at most 3 attachments of PDF, PNG, JPEG, text or Word under 5 MB each, fetches them from
  Brevo with `EMAIL_API_KEY` and stores them like every other upload (encrypted in the database);
  others are listed with the reason they were not accepted;
- adds the reply to the thread and tells the right staff: the bell, the extension and an email
  (held until their quiet hours end, like any non-essential email);
- drops unknown or tampered addresses and wrong senders, and logs only which rule dropped them.

**Brevo setup:** **Settings → Inbound parsing** (or Transactional → Inbound): add the subdomain, then
at your DNS host add the MX record Brevo shows for it (for example `reply.yourdomain.com MX 10
inbound1.sendinblue.com` and the second one it lists). Webhook URL:
`https://<your-site>.vercel.app/api/email/inbound` (Vercel passes `/api` to Render) or the Render URL
directly, with the secret as a header, Basic auth (`https://brevo:<INBOUND_WEBHOOK_SECRET>@...`) or
`?key=<INBOUND_WEBHOOK_SECRET>`.

### Mode 2: the fallback (no inbound parsing)

With `INBOUND_DOMAIN` (or either secret) empty, thread emails come from the no-reply sender, say
"Please do not reply to this email", and carry the **Reply in TalentPath** button: it opens the thread
in the candidate's or employee's own account, and the website shows the same thread. `/api/email/inbound`
answers 404. Nothing else changes.

## Email activity (D-178)

`POST /api/email/events` takes Brevo's transactional events webhook: sent (`request`), delivered,
opened (`opened`, `unique_opened`, `proxy_open`), clicked, soft bounce, hard bounce, blocked, spam
complaint and unsubscribed. It needs `EMAIL_EVENTS_SECRET` (same ways of sending it as above), is
idempotent (each event is stored once, by the provider's event ID when it sends one, else by message,
event, time and link), and matches the email by the provider's message ID that the send recorded.

- The **candidate card** and the **employee's onboarding page** show an Email activity timeline per
  email: Sent, Delivered, Opened (approximate), Clicked, Bounced, with times. Only the email's type is
  shown (never its text), so blind screening holds. The admin **Email log** shows the same timeline.
- **"Opened (approximate)":** some mail apps open every email automatically (privacy proxies) and
  others block tracking, so an open does not mean the person read it. The label has a tooltip that
  says so, and TalentPath never decides anything from opens.
- **Hard bounce:** the address is marked undeliverable; every later email to it is held ("Address
  bounced: undeliverable"), the person who wrote the message gets a bell warning, and the thread and
  card show it.
- **Spam complaint or unsubscribe:** non-essential emails to that person stop; interview invitations,
  offers and account emails still go.
- **Without the webhook** (`EMAIL_EVENTS_SECRET` empty) the endpoint answers 404 and emails stay at
  Sent or Failed. Nothing breaks.

**Brevo setup:** **Transactional → Settings → Webhooks → Add a webhook**: URL
`https://<your-site>.vercel.app/api/email/events`, authentication "Token" or Basic with
`EMAIL_EVENTS_SECRET` (or `?key=<EMAIL_EVENTS_SECRET>` in the URL), events: Sent, Delivered, Opened,
Clicked, Soft bounce, Hard bounce, Blocked, Spam, Unsubscribed.

## Quiet hours (D-178)

Quiet hours are **off until the person switches them on** (D-182). When on, the window (default
21:00 to 08:00, Asia/Kolkata, editable on the profile and in the extension) holds non-essential bell notifications and emails until they end; the outbox shows such an
email as waiting. Interview invitations and reminders (an interview within 24 hours), offers, offer
deadlines and account emails are never held. At the Morning summary time (default 08:30) the tick
adds one **Morning summary** to the bell with the counts per type. `QUIET_HOURS_ENABLED=false` turns
holding off for everyone (the automated tests use it).

**Essential emails always go.** Interview invitations (slots, confirmations, links, moves, reminders),
the HR round and offers (sent, revoked, expired) are sent whatever the preferences say
(`notifications.services.ESSENTIAL_KINDS`); every other candidate email has a "Choose which emails
you get" link to the profile's email preferences.

**Retry.** A failed email has a **Retry** button on the admin Email log (and in the extension), which
sends it again after a confirmation (`POST /api/outbox/<id>/retry`, audited).

## Contact form (Prompt 4)

The contact form on `/for-recruiters` sends through this same service to `author.email` in
`shared/brand.json` (kind `contact_message`). The sender's address goes in the message text so you can
reply. Rate limit: `THROTTLE_CONTACT` (default 5 an hour per address). Apply with HIRA's one-time codes (`apply_code`), "please sign in" notes (`apply_sign_in`) and resume-later links (`apply_later`) use the same service; limits `THROTTLE_APPLY_CODE` (default 10 an hour per address) and three codes per email an hour. With the console provider nothing
leaves the server; with Gmail SMTP or an API provider configured in `backend/.env`, the message is
delivered from the sending account set there.

## Which operations email whom (Prompt 5)

Every operation that puts a notification under someone's bell also emails that person, in the
background after the database commit (D-105). People can switch categories off on **Profile →
Notifications**; account emails always go.

| Operation | Kind | Who gets it |
| --- | --- | --- |
| Registration welcome | `registration` | The new candidate |
| Application received (official layout, D-172) | `application_received` / `new_application` | The candidate / the recruiter |
| Shortlisted and every other stage change | `application_status` | The candidate |
| Assignment link | `assignment_link` | The candidate |
| Assignment submitted or not taken | `assignment_received` / `assignment_submitted` | The candidate / the recruiter |
| Technical interview or HR round scheduled | `interview_slots`, `interview_scheduled` | The candidate and the interviewers |
| Interview rescheduled | `interview_moved` | The candidate and the interviewers |
| Interview reminders | `interview_reminder` | The candidate and the interviewers |
| Selected and sent to HR | `sent_to_hr` | HR |
| Offer sent | `offer_sent` | The candidate |
| Offer accepted or declined | `offer_accepted`, `ready_to_hire` / `offer_declined` | The recruiter, hiring manager and HR |
| Onboarding document requests | `onboarding_request` | The candidate |
| Re-upload requests and document decisions | `document_review` | The candidate |
| Onboarding completed | `welcome`, `new_joiner`, `buddy_assigned`, `pay_needed` | The new employee, their manager, buddy and HR |
| Staff invite | `staff_invite` | The new staff member |
| Leave applied | `leave_approval` | The approver |
| Leave approved or rejected, or cancelled | `leave_decided` / `leave_cancelled` | The employee / the approver |
| Attendance (missing check-out, corrections) | `attendance_missing`, `regularisation` | The employee or the manager |
| Payslip ready | `payslip_ready` | The employee |
| Payroll correction waiting | `payroll_correction` | Admin |
| Password reset | `password_reset` | The person who asked |
| Password changed (reset or Profile) | `password_changed` | The account owner |

`tests/test_prompt5.py` checks that each of these has a template and is sent by the code, and that no
notification turns its email off.

## Forgot password (Prompt 5)

- **Forgot your password?** on the sign-in page works for every role, including staff that admin created.
- The answer is always "If an account exists, we've emailed a reset link", so nobody can find out which
  addresses have accounts. Limits: `THROTTLE_PASSWORD_RESET` per IP (default 5 an hour) and
  `PASSWORD_RESET_PER_EMAIL_PER_HOUR` per address (default 3, quietly: the answer stays the same).
- The link works once, for `PASSWORD_RESET_MINUTES` (default 30). Only the SHA-256 of the token is
  stored (`accounts.PasswordToken`); a newer link replaces the older one.
- The reset page checks the link first. Expired, used or changed links show a friendly page with
  **Send a new link**. The new password follows the rules (10 characters, not only numbers, not common,
  not close to your name or email) with a strength meter.
- After a reset every other session and refresh token is signed out, a "Your password was changed"
  email goes out and `auth.password_reset_completed` is audited.
- Deactivated people get no link and old links stop working. Demo accounts cannot reset while
  `DEMO_MODE` is on.
- Signed in, **Profile → Change password** needs the current password and sends the same email.
- Staff invites use the same single-use links, valid for `STAFF_INVITE_MINUTES` (default 60).
