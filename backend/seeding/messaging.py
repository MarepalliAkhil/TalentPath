"""D-178: demo message threads, email activity and sourcing leads (`seed_demo`), demo accounts only.

- The demo recruiter writes to two candidates on their jobs; one answers in TalentPath and one
  answers by email (an incoming reply with the original email kept, as inbound parsing would add it).
- HR writes to a candidate in the HR round; the demo manager and their report talk about leave.
- The admin sends one direct message, so the admin's own Messages page is not empty.
- Email activity: the message emails get provider events (delivered, opened, clicked, a temporary
  bounce), so the candidate card and the admin email log show a timeline. No hard bounces: a demo
  address must keep working.
- Sourcing leads for the recruiter (one linked to a job, invited) and for HR, all on example.com.

Idempotent: nothing is added when the demo recruiter already has a thread.
"""

from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from accounts.models import User

from . import demo_data as D


def _demo(local: str) -> User | None:
    return User.objects.filter(email=f"{local}@{D.DEMO_DOMAIN}", is_active=True).first()


def _sent(email, now) -> None:
    """Demo emails are simulated: mark them sent with a provider id so events can attach."""
    from notifications.models import EmailOutbox

    if email is None:
        return
    EmailOutbox.objects.filter(pk=email.pk).update(
        status="sent",
        provider="simulated",
        sent_at=now,
        provider_message_id=f"<demo-{email.pk}@talentpath.example>",
    )
    email.provider_message_id = f"<demo-{email.pk}@talentpath.example>"


def _events(email, events, start) -> None:
    from notifications.activity import apply_event

    if email is None:
        return
    for i, event in enumerate(events):
        at = start + timedelta(minutes=5 + i * 37)
        apply_event(
            {"event": event, "message-id": email.provider_message_id, "ts_event": int(at.timestamp())}
        )


def seed_messages(now=None) -> dict:
    from applications.models import Application
    from applications.models import ApplicationStatus as S
    from messaging import services
    from messaging.models import Channel, Direction, Message, Thread
    from notifications.models import EmailOutbox
    from seeding.demo_safety import demo_users

    demo = demo_users()  # never a real person: only demo accounts are written to
    now = now or timezone.now()
    recruiter, hr, manager, admin = _demo("recruiter"), _demo("hr"), _demo("manager"), _demo("admin")
    if recruiter is None or hr is None:
        return {"skipped": True}
    if Thread.objects.filter(created_by=recruiter).exists():
        return {"skipped": True}
    made = {"threads": 0, "messages": 0, "events": 0}

    def latest_email(person):
        return EmailOutbox.objects.filter(user=person, kind="thread_message").order_by("-created_at").first()

    # 1. Recruiter and two candidates on their jobs (blind ones get [first name] like any draft).
    apps = list(
        Application.objects.filter(
            job__created_by=recruiter, candidate__in=demo, status__in=(S.APPLIED, S.SHORTLISTED, S.ASSIGNMENT)
        )
        .select_related("candidate", "job")
        .order_by("created_at")[:2]
    )
    for n, app in enumerate(apps):
        thread = services.get_or_start(recruiter, f"application:{app.id}")
        services.send(
            thread,
            recruiter,
            "Hi [first name],\n\nThank you for applying for the "
            f"{app.job.title} role. Could you share two or three times that suit you next week for a short "
            "call?\n\nBest regards,\nMeera",
        )
        email = latest_email(app.candidate)
        _sent(email, now - timedelta(hours=26))
        made["threads"] += 1
        made["messages"] += 1
        if n == 0:
            _events(email, ["delivered", "unique_opened", "click"], now - timedelta(hours=26))
            made["events"] += 3
            services.send(
                thread, app.candidate, "Tuesday or Wednesday after 3 pm works well for me. Thank you!"
            )
            made["messages"] += 1
        else:
            _events(email, ["delivered", "unique_opened"], now - timedelta(hours=26))
            made["events"] += 2
            # An answer by email, as inbound parsing adds it (the original kept for reference).
            body = "Thanks, Thursday at 11:00 works for me."
            original = (
                f"{body}\n\nRegards\n\nOn {timezone.localtime(now - timedelta(hours=26)):%a, %d %b %Y}, "
                "Meera Iyer <no-reply@talentpath.example> wrote:\n> Could you share two or three times "
                "that suit you next week?"
            )
            Message.objects.create(
                thread=thread,
                author=app.candidate,
                body=body,
                channel=Channel.EMAIL,
                direction=Direction.INCOMING,
                raw_text=original,
            )
            Thread.objects.filter(pk=thread.pk).update(
                last_message_at=now - timedelta(hours=2), last_author=app.candidate
            )
            made["messages"] += 1

    # 2. HR and a candidate in the HR round.
    hr_app = (
        Application.objects.filter(status=S.HR_ROUND, candidate__in=demo)
        .select_related("candidate", "job")
        .first()
    )
    if hr_app is not None:
        thread = services.get_or_start(hr, f"application:{hr_app.id}")
        services.send(
            thread,
            hr,
            "Hi [first name],\n\nWe look forward to your HR round. Please keep a government ID handy for the "
            "call.\n\nBest regards,\nAnita",
        )
        email = latest_email(hr_app.candidate)
        _sent(email, now - timedelta(hours=5))
        _events(email, ["delivered", "soft_bounce", "delivered"], now - timedelta(hours=5))
        made["threads"] += 1
        made["messages"] += 1
        made["events"] += 3

    # 3. The demo manager and one report.
    from hr.models import Employee

    me = Employee.objects.filter(user=manager).first() if manager else None
    report = (
        Employee.objects.filter(manager=me, user__is_active=True, user__in=demo)
        .select_related("user")
        .first()
        if me
        else None
    )
    if report is not None:
        thread = services.get_or_start(manager, f"employee:{report.id}")
        services.send(
            thread,
            manager,
            f"Hi {report.user.full_name.split()[0]}, could you add next week's leave in TalentPath "
            "before Friday?",
        )
        services.send(thread, report.user, "Done, thanks! It is in for Thursday and Friday.")
        made["threads"] += 1
        made["messages"] += 2

    # 4. The admin's own conversation.
    if admin is not None:
        thread = services.get_or_start(admin, f"user:{recruiter.id}")
        services.send(thread, admin, "Hi Meera, the browser extension is ready to pair from your profile.")
        made["threads"] += 1
        made["messages"] += 1
    return made


LEADS = [
    (
        "https://example.com/in/rahul-backend-dev",
        "Rahul S. | Backend developer (fictional profile)",
        "Django and Postgres side projects.",
        "new",
    ),
    (
        "https://example.com/people/ishita-data",
        "Ishita K. | Data analyst (fictional profile)",
        "Strong SQL, talks at local meetups.",
        "contacted",
    ),
    (
        "https://example.org/portfolio/aarav",
        "Aarav P. portfolio (fictional)",
        "Good API design write-ups.",
        "not_a_fit",
    ),
]


def seed_leads(now=None) -> dict:
    from extension import leads as L
    from extension.models import SourcingLead

    now = now or timezone.now()
    recruiter, hr = _demo("recruiter"), _demo("hr")
    if recruiter is None or SourcingLead.objects.filter(created_by=recruiter).exists():
        return {"skipped": True}
    job = L.jobs_for(recruiter).first()
    made = 0
    for i, (url, title, note, status) in enumerate(LEADS):
        SourcingLead.objects.create(
            created_by=recruiter,
            job=job if i == 1 else None,
            url=url,
            url_key=L.url_key(url),
            title=title,
            note=note,
            status=status,
            invited_at=now - timedelta(days=1) if status == "contacted" else None,
        )
        made += 1
    if hr is not None:
        url = "https://example.com/in/kavitha-hrbp"
        SourcingLead.objects.create(
            created_by=hr,
            url=url,
            url_key=L.url_key(url),
            title="Kavitha N. | HR business partner (fictional)",
        )
        made += 1
    return {"leads": made}
