"""Demo fast track for HR (D-168, DEMO_FAST_TRACK, needs DEMO_MODE): the HR round, the offer and the
joining documents can be skipped in a demo, so one person can show the whole journey in minutes.

Nothing is faked silently: the real services still run (the stage moves, the offer record and its PDF
letter, onboarding, the hire service with the employee record, checklist, leave and HR contact), each
skipped step is written to the audit log as `hr.fast_track`, and the candidate gets the usual emails.
"""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import Role
from applications.models import ApplicationStatus as S
from core.audit import audit
from core.demo import fast_track

DEMO_NOTE = "Demo fast track: skipped by HR."
DOC_REASON = "Demo fast track: to be submitted after joining."


def _check(actor) -> None:
    if not fast_track():
        raise ValidationError({"detail": "The demo fast track is off (DEMO_FAST_TRACK)."})
    if actor.role != Role.HR:
        raise PermissionDenied("Only HR uses the fast track from Selected onwards.")


def _demo_terms(application, today) -> dict:
    """Offer terms from the job: its title, department, location and hiring manager, a joining date a
    week ahead and the bottom of the job's CTC range (6 LPA when it has none)."""
    job = application.job
    lpa = job.ctc_min_lpa or job.ctc_max_lpa or 6
    manager = job.hiring_manager if job.hiring_manager_id and job.hiring_manager.is_active else None
    return {
        "designation": job.title[:120],
        "department": job.department.name[:120],
        "location": job.location.name[:120],
        "reporting_manager_id": str(manager.id) if manager else "",
        "reporting_manager_name": manager.full_name if manager else "",
        "joining_date": (today + timedelta(days=7)).isoformat(),
        "fixed_pay": int(round(float(lpa) * 100000)),
        "variable_pay": 0,
        "joining_bonus": 0,
        "currency": "INR",
    }


def to_onboarding(application, actor, *, request=None):
    """Selected, HR round or Offer → Onboarding in one go: the HR round outcome is recorded as passed, an
    offer with the job's terms is created, approved, sent (with its letter) and accepted, and the joining
    documents are listed. Returns the application at Onboarding."""
    from applications.services import move_application
    from interviews.timeutil import today_ist
    from offers import services as offers
    from offers.events import offer_accepted
    from offers.models import Offer, OfferStatus

    from .documents import start_onboarding

    _check(actor)
    if application.status not in (S.SELECTED, S.HR_ROUND, S.OFFER):
        raise ValidationError(
            {"status": "The fast track to Onboarding starts at Selected, HR round or Offer."}
        )
    now = timezone.now()
    today = today_ist(now)
    skipped = []
    with transaction.atomic():
        if application.status == S.SELECTED:
            move_application(application, S.HR_ROUND, actor, silent=True, request=request, checks=False)
            skipped.append("HR round interview")
        if application.status == S.HR_ROUND:
            if application.hr_outcome != "passed":
                application.hr_outcome = "passed"
                application.hr_outcome_note = DEMO_NOTE
                application.hr_outcome_by, application.hr_outcome_at = actor, now
                application.save(
                    update_fields=[
                        "hr_outcome",
                        "hr_outcome_note",
                        "hr_outcome_by",
                        "hr_outcome_at",
                        "updated_at",
                    ]
                )
                skipped.append("HR round outcome")
            offer = (
                application.offers.filter(
                    status__in=[
                        OfferStatus.DRAFT,
                        OfferStatus.PENDING_APPROVAL,
                        OfferStatus.APPROVED,
                        OfferStatus.REJECTED,
                    ]
                )
                .order_by("-created_at")
                .first()
            )
            if offer is None:
                offer = Offer(application=application, expires_on=today + timedelta(days=3), created_by=actor)
                offer.data = _demo_terms(application, today)
                skipped.append("offer drafting")
            if offer.expires_on < today:
                offer.expires_on = today + timedelta(days=3)
            offer.status = OfferStatus.APPROVED
            offer.hm_approved_by = offer.hm_approved_by or actor
            offer.hm_approved_at = offer.hm_approved_at or now
            offer.hr_approved_by, offer.hr_approved_at = actor, now
            offer.save()
            skipped.append("offer approvals")
            offers.send(offer, actor, request=request)  # the letter, and HR round → Offer
        if application.status == S.OFFER:
            offer = application.offers.filter(status=OfferStatus.SENT).order_by("-sent_at").first()
            if offer is None:
                raise ValidationError({"offer": "There is no open offer to accept."})
            offer.status, offer.responded_at = OfferStatus.ACCEPTED, now
            offer.accepted_name = application.candidate.full_name[:120]
            offer.save()
            skipped.append("the candidate accepting the offer")
            move_application(application, S.ONBOARDING, actor, request=request, checks=False)
            start_onboarding(application)
            transaction.on_commit(lambda: offer_accepted.send(sender=Offer, offer=offer))
        audit(request, "hr.fast_track", actor=actor, target=application, to="onboarding", skipped=skipped)
    return application


def complete_now(application, actor, *, manager_id=None, request=None):
    """Onboarding → Employee in one button: documents still open are marked "after joining" (each becomes a
    checklist task, due in two weeks), then the real Complete onboarding runs with the manager HR chose. HR
    becomes the new employee's HR contact."""
    from .documents import complete_onboarding, start_onboarding
    from .models import RESOLVED_DOC_STATUSES, DocStatus

    _check(actor)
    if application.status != S.ONBOARDING:
        raise ValidationError({"status": "Complete onboarding is for candidates at the Onboarding stage."})
    due = timezone.localdate() + timedelta(days=14)
    with transaction.atomic():
        start_onboarding(application, silent=True)
        open_docs = [d for d in application.documents.all() if d.status not in RESOLVED_DOC_STATUSES]
        for doc in open_docs:
            doc.status, doc.reason, doc.due_on = DocStatus.EXCUSED, DOC_REASON, due
            doc.reviewed_by, doc.reviewed_at = actor, timezone.now()
            doc.save(update_fields=["status", "reason", "due_on", "reviewed_by", "reviewed_at", "updated_at"])
        employee = complete_onboarding(application, actor, manager_id=manager_id, request=request)
        audit(
            request,
            "hr.fast_track",
            actor=actor,
            target=application,
            to="employee",
            skipped=[f"{len(open_docs)} joining document(s), due after joining"] if open_docs else [],
        )
    return employee
