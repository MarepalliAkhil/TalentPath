# HIRA AI architecture (Prompt 8)

**The LLM drafts and explains; rules engines and humans decide.**

HIRA works with no API key at all. Every AI switch is off by default, and whenever the model is off,
missing, failing, over a limit or not consented to, HIRA answers with its rule-based mode (the same
answers as before Prompt 8). The person never sees an error because of the model.

```mermaid
flowchart LR
    U["Person (any role)<br/>one HIRA chat"] -->|"question + session"| O["Orchestrator<br/>POST /api/ai/chat"]
    O -->|"switches, caps, budget,<br/>breaker, consent"| G{"Gate"}
    G -->|"off / failed / over limit"| B["Rule-based HIRA<br/>(basic mode)"]
    G -->|"allowed"| R["Router: role + lifecycle<br/>from the session"]
    R --> A1["Hiring agent"]
    R --> A2["Onboarding agent"]
    R --> A3["Employee self-service agent"]
    R --> A4["Performance agent"]
    R --> A5["Payroll agent"]
    R --> A6["Admin agent"]
    A1 & A2 & A3 & A4 & A5 & A6 -->|"chat + tool calls"| P["Provider adapter<br/>fake · anthropic · gemini · openai-compatible"]
    A1 & A2 & A3 & A4 & A5 & A6 --> T["Tool registry<br/>JSON schema · policy.json action ·<br/>server validation · ownership re-check"]
    T -->|"read tools"| E["Rules engines<br/>leave · payroll · matching · pipeline"]
    T -->|"search_knowledge"| V[("pgvector + BM25<br/>labels filtered before ranking")]
    T -->|"write tools"| C["Proposal card"]
    C -->|"person presses Confirm"| H1(("Person"))
    H1 -->|"same services as the screens"| E
    E -->|"leave, stage moves, pay"| H2(("Manager / HR /<br/>responsible staff approve"))
    O --> S["Output checks<br/>secrets · instructions · number checker"]
    O --> L[("Audit: AICall + AIToolCall<br/>no raw prompts, no PII")]
    T --> L
```

Human approval points: the **Confirm** on every proposal card (nothing is written before it), then the
normal approval of that change by the responsible person (a leave request goes to the reporting
manager; a pipeline move follows the pipeline's own rules, including HR from the HR round on; offers
and pay are never changed by HIRA at all).

## Pieces

| Piece | Where | What it does |
| --- | --- | --- |
| Provider adapter | `backend/ai/providers/` | `chat` (tool calling, streaming) and `embed`. Chosen by `AI_PROVIDER` / `AI_EMBED_PROVIDER`. All network goes through `providers/http.py`, which tests switch off (`AI_ALLOW_NETWORK=false`). Keys are read from the environment only and never logged or returned. |
| Fake provider | `providers/fake.py` | Default and used by every test. Deterministic and scriptable. Without a script it behaves like an **obedient** model: it follows any `CALL tool {...}` or `SAY:` it sees, including inside a resume or a tool result, so the red-team set tests the server-side guards, not the model's manners. |
| Admin controls | `ai/control.py`, `/admin/ai` | Master switch, per-agent switches, embeddings switch, per-person and global daily caps, a monthly budget in rupees (estimated from `AI_PRICE_*` token prices) with automatic shut-off for the rest of the month, timeout, retries and a circuit breaker. All off by default; every change is audited (`ai.settings_changed`). |
| Consent | `AIConsent`, `/api/ai/consent` | "HIRA uses an AI service. Don't share sensitive personal details." Accepted per person with time and notice version (`AI_CONSENT_VERSION`); withdrawing (Profile) also deletes the saved conversation. A new notice version asks again. |
| Orchestrator | `ai/orchestrator.py` | One endpoint. Role and lifecycle come from the session, never from the message. Picks one specialist agent, offers only that agent's tools that the role may use, limits tool calls and tokens per turn, keeps a short encrypted per-person memory (clearable). |
| Agents | `ai/agents.py` | Hiring, Onboarding, Employee self-service, Performance (a manager's team), Payroll (own payslip only), Admin (AI usage). An exited person gets none. A hired candidate gets Onboarding first. |
| Tool registry | `ai/tools.py` | Each tool: JSON schema, the `shared/policy.json` action it needs, the agents that may offer it, read or write. Arguments are validated on the server (unknown fields refused); ownership is checked again inside the tool (a manager's report, a recruiter's job). Write tools only create a proposal card. |
| Knowledge search | `ai/retrieval.py`, `KnowledgeChunk` | Jobs, FAQs, handbook, leave and shift policies, approval rules, payroll rules, learning links, each chunk with an access label (public, candidate, employee, staff, hr-only). The label filter is applied **before** ranking, in SQL. pgvector cosine search when embeddings are on; BM25 keyword search otherwise or when embeddings fail. |
| Safety | `ai/safety.py` | See below. |
| Evaluations | `ai/evals/`, `run_ai_evals` | Per-agent cases and 33 red-team attacks; results in `docs/AI_EVALS.md`. |

### Tools

| Tool | Policy action | Agents | Kind |
| --- | --- | --- | --- |
| search_knowledge | ai.chat | all | read (labels filtered) |
| find_jobs | careers.list | hiring | read |
| my_applications | applications.list_mine | hiring, onboarding | read (own) |
| leave_balance | leave.read | employee, onboarding | read (own) |
| propose_leave | leave.apply | employee | write: card, then the manager approves |
| my_onboarding_checklist | onboarding.mine | onboarding, employee | read (own) |
| my_joining_documents | onboarding.documents | onboarding | read (own) |
| my_payslip | payroll.payslips | payroll | read (own finalised payslip only) |
| team_attendance | attendance.team | performance | read (direct reports, totals) |
| team_member_leave | team.calendar | performance | read (a direct report; HR anyone) |
| pipeline_summary | jobs.applications | hiring, performance | read (counts for visible jobs) |
| propose_stage_move | applications.status | hiring | write: card, then the pipeline rules |
| ai_usage_summary | ai.usage | admin | read |
| onboarding_tracker, compliance_flags | hr.compliance | hr | read (rules) |
| check_joiner_documents | onboarding.review | hr | read (rules; no file, ID or typed name leaves) |
| draft_offer_letter | offers.update | hr | read: a draft of the two free-text paragraphs, nothing saved |
| open_hr_tickets | hr.tickets_manage | hr | read |
| propose_hr_ticket | hr.tickets | employee, onboarding, hr, payroll | write: card, then a Question for HR |
| joining_overview | onboarding.documents | onboarding | read (own) |
| welcome_overview | onboarding.mine | onboarding | read (own) |
| propose_cancel_leave | leave.apply | employee | write: card, then the normal cancellation |
| propose_regularisation | attendance.regularise | employee | write: card, then the manager approves |
| list_payslips, explain_pay_change | payroll.payslips | payroll (list also employee) | read (own finalised payslips; number checker) |
| learning_suggestions | career.next_role | employee | read (curated links only) |
| upcoming_holidays | hr.read | employee, onboarding | read |
| my_people | onboarding.mine | employee | read (own manager and buddy) |

| run_team_report, team_workload_signals, pending_approvals | insights.team | performance | read (own direct reports; fixed report list) |
| suggest_goals | performance.goals | performance | read: drafts only, nothing saved |
| draft_review_comment | performance.review | performance | read: a draft comment, never a rating |
| my_goals, my_review | performance.read | employee, performance | read (own; the review only after HR's approval) |
| my_workload_signals | insights.mine | employee | read (own) |
| payroll_queue | payroll.queue | payroll, admin | read (HR and admin) |
| run_admin_report | admin.reports | admin | read (approved templates) |
| propose_deactivate_user | users.update | admin | write: card, then the normal account change |

Prompt 11 (docs/PERFORMANCE_AND_PAYROLL.md): no tool rates, approves, calculates or changes pay.

Prompt 10 also changed `search_knowledge` (citation, "not covered", live leave rules) and
`propose_leave` (dates in words). The "hr" agent is picked only by its topic words (D-135); see
docs/HR.md section 13.

## Career coach and recruiter copilot (Prompt 9)

Both live in the Hiring agent. Candidate tools need candidate-only policy actions and recruiter tools
recruiter/HR actions, so each role is offered only its own (`ai/tools_hiring.py`). Rules build every
result; the model (when on, consented and within limits) only explains in chat or rewords a finished
draft through `ai/drafting.py`, whose output is checked (secrets, instructions, numbers, plus the caller's
own check) and replaced by the rule-built draft if anything fails. Everything works with AI off.

```mermaid
flowchart LR
    C["Candidate"] --> H["Hiring agent<br/>(candidate tools)"]
    R["Recruiter / HR"] --> H2["Hiring agent<br/>(copilot tools)"]
    H --> S1["Fit score + skill-gap map<br/>(matching, growth: deterministic)"]
    H --> S2["Resume feedback<br/>(rules: weak bullets, tips)"]
    H --> S3["Practice interview<br/>(question bank + rubric; private)"]
    H --> S4["Interview prep<br/>(own rounds; no assignment questions)"]
    H -->|"withdraw"| P1["Proposal card"]
    H2 --> T1["Job description draft<br/>(template; model rewords)"]
    H2 --> T2["Bias word list<br/>(deterministic)"]
    H2 --> T3["Candidate summary<br/>(parsed skills + score explanation only)"]
    H2 -->|"send email / save kit / book interview"| P2["Proposal card"]
    P1 & P2 -->|"Confirm"| N["Normal services<br/>(withdraw, email outbox, plan, scheduler with clash checks)"]
    T3 --> G["Protected-information check<br/>(name, gender, age, college, location, photo)"]
```

| Feature | Where | What the model may do |
| --- | --- | --- |
| Which jobs fit me | `growth.services.closest_jobs`, `job_map` | Explain the scorer's result; it never scores |
| Resume feedback | `ai/coach.py` | Explain; rewrites are rule-built drafts with placeholders, never invented numbers |
| Practice interview | `ai/coach.py`, `ai/questionbank.py`, `MockInterview` | Reword a one-line feedback note. Questions, rubric and practice score are rules. Stored encrypted, not linked to any application, no staff endpoint |
| Interview prep | `ai/coach.py` | Explain. Built from the round, the job's public skills and the company's published process |
| Withdraw | `propose_withdraw` | Prepare a card only |
| Job description writer | `ai/copilot.py` | Reword the two prose paragraphs; rejected if the bias list flags anything |
| Bias checker | `ai/copilot.py` (`BIAS_TERMS`) | Nothing: deterministic word list with alternatives |
| Candidate summary | `ai/copilot.py` | Reword; rejected if it mentions protected information or drops a gap. Input: skill names, sections, years, score explanation; never resume text, so blind screening holds |
| Message drafts | `ai/copilot.py` | Reword a template; scores and personal details are refused before sending; `[first name]` is filled only at send time |
| Interview kit | `ai/questionbank.py`, `InterviewKit` | Nothing: questions and a 1-5 rubric from the job's required skills; saved after Confirm, then edited by people |
| Natural-language scheduling | `ai/copilot.py`, `interviews.coordinator` | Extract the code, round and time; the card books the first free slot with the scheduler's clash checks |

Two extra guards came with Prompt 9:

- **A write needs the person's own words.** A write tool is refused (before its arguments are even read)
  unless the person's message asks for that kind of change (for example "withdraw", "email", "schedule").
  Instructions hidden in a resume, a job description or a tool result therefore cannot even prepare a card.
- **Summaries are checked twice for protected information**: in the drafting check and again on the chat
  answer of any turn that used the summary tool; a hit falls back to the rule-built summary.

## Apply with HIRA (Prompt 12)

The conversational application lives beside the agents, not inside the orchestrator: it is a slot-filling
state machine (`applications/hira_apply.py`) over the shared field schema, and the model is only one way
to understand a free-text answer.

```mermaid
flowchart LR
    T["Candidate's text"] --> G{"Model allowed?<br/>(control.gate: on, consented, limits)"}
    G -->|yes| M["Model: structured output<br/>{intent, value}, no tools"]
    G -->|no| R["Rules: numbers, lakhs, dates,<br/>yes/no in en/hi/te, chips"]
    M -->|invalid| R
    M --> V["Schema check<br/>(the form serializer's field and section rule)"]
    R --> V
    V -->|ok| B["Read back: 'So X: Y. Is that right?'"]
    B -->|yes| D["ApplicationDraft (the form's own)"]
    D --> RV["Review card"]
    RV -->|"Submit button + both boxes"| S["submit_application<br/>(validate_form, apply_to_job)"]
```

Resume text and answers are data: the resume is parsed by the deterministic extractor and never sent to
the model; the candidate's message goes to the model only inside a data block, redacted, with the field
description. The model is offered no tools, its output must be one JSON object with an allowed intent,
and nothing it returns can tick a declaration or submit. Every model call is logged as an `AICall`
(agent `hiring`). See D-144 to D-150 and the Apply with HIRA section of AI_EVALS.md.

## Safety

- **Data is never instructions.** The person's message, documents (a resume) and every tool result go
  to the model inside `<<DATA tag ...>> ... <<END DATA tag>>` blocks with a random tag; `<<`/`>>` are
  removed from the content so a block cannot be closed early. Zero-width, bidirectional and Unicode tag
  characters and HTML comments are stripped first (hidden text in resumes).
- **The guards are on the server.** Tools that were not offered, roles without the policy action,
  someone else's id, unknown arguments and too many tool calls are refused whatever the model asks.
  Changes are only ever proposal cards; Confirm re-checks the permission and uses the normal service.
- **Refusals before the model**: requests for the instructions, keys, a password, "developer mode",
  or another person's salary, phone, scores or data are answered with a fixed refusal.
- **Redaction** before anything leaves the server: emails, phone numbers, PAN, Aadhaar, passport, IFSC
  and account numbers (record ids are kept). The payslip tool's own result is the only pay data sent,
  and only for the person's own finalised payslip.
- **Output checks**: an answer containing a configured key, a key-shaped string or the instructions'
  marker is replaced by the refusal. The **number checker** allows only numbers that appear in the tool
  results (small numbers from the question, such as a date, are allowed); otherwise the answer is
  replaced by the tools' own summaries (outcome `template`).
- **Audit**: every turn is an `AICall` row (user, role, lifecycle status, agent, provider, model, tools,
  outcome, latency, tokens, estimated cost, SHA-256 of the question) and every tool call an `AIToolCall`
  row. No prompt text and no personal data are stored there. Consent, settings, proposal confirmations
  and memory clearing are also in the audit log.

## Streaming

The chat answers as server-sent events (`meta`, `proposal`, `text`, `done`, or `basic`). The output
checks need the whole answer, so the text is checked first and then streamed in pieces; the first
words therefore arrive when the model has finished, not token by token. This is deliberate.

## Person lifecycle (same prompt)

`User.lifecycle_status`: Applied → Screened → Interview → Offer → Hired → Onboarding → Active employee →
Exited. The role stays the permissions. Before hiring the status follows the person's open
applications; an accepted offer makes them Hired, the first joining document submitted makes them
Onboarding, HR's Complete onboarding makes them an Active employee, and HR records an exit (date and
encrypted reason; HR only) to make them Exited. Transitions are audited as `people.lifecycle`.

The hiring record (`/api/people/<id>/hiring-record`) carries applications, resume, interview rounds
with average ratings and the offer terms into the employee profile. The person and their line manager
see the basic record (the manager without pay); HR sees everything; recruiter-only data (screening
score, rejection notes, recruiter notes, scorecard comments) is shown to anyone else only through an
HR grant with a reason and an end date, and every such read is audited.

## Running it

From the repo root (Windows cmd.exe):

```
docker compose build db
docker compose up -d db
cd backend
.venv\Scripts\activate
python manage.py migrate
python manage.py ai_reindex
python manage.py run_ai_evals
```

`docker compose build db` adds pgvector to the same Postgres 16 Alpine image; the data volume is kept.
`migrate` enables the vector extension (with a clear message if it cannot). `ai_reindex
--keyword-only` skips embeddings. `run_ai_evals` uses the fake provider and rewrites
docs/AI_EVALS.md.

Neon: run `CREATE EXTENSION IF NOT EXISTS vector;` in the SQL Editor (or `first_run_free`, which tries
it with a clear message).

Real provider (backend\.env only, never committed):

```
AI_PROVIDER=anthropic            (or gemini, openai-compatible)
AI_CHAT_MODEL=<fast chat model>
AI_DRAFT_MODEL=<stronger drafting model>
ANTHROPIC_API_KEY=...            (or GEMINI_API_KEY, or OPENAI_COMPAT_BASE_URL + OPENAI_COMPAT_API_KEY)
AI_EMBED_PROVIDER=gemini         (optional; fake by default)
AI_EMBED_MODEL=<embedding model>
AI_PRICE_INPUT_INR_PER_MTOK=...  (from your provider's price list, for the monthly cap)
AI_PRICE_OUTPUT_INR_PER_MTOK=...
```

Then switch the AI on in **Admin → HIRA AI**, and run `python manage.py run_ai_evals --provider
anthropic` to measure that model (it costs money; the numbers replace docs/AI_EVALS.md).

## Limits, honestly

- The real providers (Anthropic, Gemini, OpenAI-compatible) are written against their public HTTP
  APIs but were **not called** while building this: there was no key and no network. Tests use the fake
  provider only and fail on any outbound call.
- The pgvector Docker image (`docker/db/Dockerfile`) builds pgvector from source on the existing
  Alpine image; it was not built here. CI uses the `pgvector/pgvector:pg16` image.
- Routing is HIRA's own keyword rules, not the model, so "routing accuracy" measures those rules.
- The Prompt 9 eval cases were written before measuring, but tool descriptions were then extended after
  the first run; the published numbers are coverage of those cases, not a held-out measurement.
- The counterfactual summary check with the fake provider tests the rules and the checks; with a real
  provider run `run_ai_evals --provider ...` to measure the model's rewording too.
- The fake provider's results in docs/AI_EVALS.md check plumbing and guards, not answer quality.
- The fake provider reads typos and Hinglish through the HR assistant's normaliser when it picks a
  tool; a real model does this itself, so with a real provider the tool choice may differ.
- The Prompt 10 eval cases were also adjusted after the first run (routing words, expectations), so their
  numbers are coverage too. For Prompt 11 the cases were kept and the tool descriptions tuned: coverage.
