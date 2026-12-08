"""A person's hiring record, carried into their employee profile (Prompt 8, D-120).

What was collected while hiring (the resume, interview scores, offer terms) is shown again on the
employee side without anyone typing it in. Who sees what:

| Viewer | Basic record | Recruiter-only part |
| --- | --- | --- |
| The person themself | yes | no |
| Their reporting manager | yes | only with an HR grant |
| HR | yes | yes |
| Anyone else (admin included, D-80) | no (404) | no |

The recruiter-only part is the screening fit score, rejection reasons and notes, scorecard comments and
recruiter notes. HR can grant a named person access for a limited time; the grant and every read of the
recruiter-only part by a grantee are audited.
"""

import json
from datetime import timedelta

from django.http import Http404
from django.utils import timezone

from core.audit import audit

from .models import HiringRecordGrant, Role, User

MAX_GRANT_DAYS = 30


def manager_of(viewer, person) -> bool:
    from hr.models import Employee

    employee = Employee.objects.select_related("manager").filter(user=person).first()
    return bool(employee and employee.manager and employee.manager.user_id == viewer.id)


def active_grant(viewer, person):
    return (
        HiringRecordGrant.objects.filter(
            person=person, grantee=viewer, revoked_at__isnull=True, expires_at__gt=timezone.now()
        )
        .order_by("-expires_at")
        .first()
    )


def scope_for(viewer, person) -> tuple[str, object]:
    """('full' | 'basic', grant or None). Raises Http404 for anyone without a reason to look."""
    if viewer.role == Role.HR:
        return "full", None
    grant = active_grant(viewer, person) if viewer.id != person.id else None
    if grant is not None:
        return "full", grant
    if viewer.id == person.id or manager_of(viewer, person):
        return "basic", None
    raise Http404


def _offer_terms(person, show_pay: bool = True) -> dict | None:
    from hr.models import Employee
    from offers.models import Offer

    employee = Employee.objects.select_related("hired_from").filter(user=person).first()
    offer = employee.hired_from if employee and employee.hired_from_id else None
    if offer is None:
        offer = (
            Offer.objects.filter(application__candidate=person, status="accepted")
            .order_by("-created_at")
            .first()
        )
    if offer is None:
        return None
    data = offer.data or {}
    keep = ("designation", "department", "location", "joining_date", *(PAY_KEYS if show_pay else ()))
    return {"offer_id": str(offer.id), "status": offer.status, **{k: data.get(k) for k in keep if k in data}}


def _rounds(application, full: bool) -> list[dict]:
    from interviews.models import Scorecard

    rows = []
    for interview in application.interviews.select_related("round").order_by("starts_at"):
        cards = list(Scorecard.objects.filter(interview=interview))
        ratings = [v for card in cards for v in (card.ratings or {}).values() if isinstance(v, int | float)]
        row = {
            "round": interview.round.name,
            "status": interview.status,
            "date": interview.starts_at.date().isoformat() if interview.starts_at else None,
            "average_rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
            "scorecards": len(cards),
            "recommendations": sorted(card.recommendation for card in cards),
        }
        if full:
            comments = []
            for card in cards:
                try:
                    per = json.loads(card.comments or "{}")
                except ValueError:
                    per = {}
                comments += [str(text) for text in per.values() if text]
                if card.summary:
                    comments.append(card.summary)
            row["scorecard_comments"] = comments
        rows.append(row)
    return rows


PAY_KEYS = ("fixed_pay", "variable_pay", "joining_bonus")


def build(person, scope: str, *, show_pay: bool = True) -> dict:
    from applications.models import Application
    from growth.models import CareerProfile
    from matching.models import FitScore

    full = scope == "full"
    career = CareerProfile.objects.filter(user=person).first()
    apps = (
        Application.objects.filter(candidate=person)
        .select_related("job")
        .prefetch_related("events")
        .order_by("created_at")
    )
    applications = []
    for app in apps:
        entry = {
            "id": str(app.id),
            "job": app.job.title,
            "status": app.status,
            "applied_on": app.created_at.date().isoformat(),
            "resume_filename": app.resume_filename,
            "stages": [
                {"to": e.to_status, "on": e.created_at.date().isoformat()}
                for e in app.events.order_by("created_at")
            ],
            "interviews": _rounds(app, full),
        }
        if full:
            fit = FitScore.objects.filter(application=app).first()
            entry["restricted"] = {
                "screening_score": fit.score if fit else None,
                "screening_band": fit.band if fit else None,
                "rejection_reason": app.rejection_reason,
                "rejection_note": app.rejection_note,
                "recruiter_notes": [n.body for n in app.notes.all() if n.body],
            }
        applications.append(entry)
    return {
        "person": {
            "id": str(person.id),
            "name": person.full_name,
            "lifecycle_status": person.lifecycle_status,
        },
        "scope": scope,
        "resume": {"filename": career.resume_filename} if career and career.resume_file_id else None,
        "applications": applications,
        "offer": _offer_terms(person, show_pay),
        "restricted_hidden": not full,
    }


def read(viewer, person, request=None) -> dict:
    scope, grant = scope_for(viewer, person)
    if grant is not None:
        audit(request, "hiring_record.restricted_read", actor=viewer, target=person, grant=str(grant.id))
    # Offer pay is for the person and HR (D-98); a line manager or a grantee sees the other terms.
    return build(person, scope, show_pay=viewer.id == person.id or viewer.role == Role.HR)


def grant(person, grantee, *, actor, reason: str, days: int, request=None) -> HiringRecordGrant:
    from rest_framework.exceptions import ValidationError

    reason = (reason or "").strip()
    errors = {}
    if len(reason) < 10:
        errors["reason"] = "Say why, in at least 10 characters."
    if not 1 <= days <= MAX_GRANT_DAYS:
        errors["days"] = f"Choose 1 to {MAX_GRANT_DAYS} days."
    if grantee.id == person.id:
        errors["grantee"] = "The person already sees their own record."
    if not grantee.is_active or grantee.role == Role.CANDIDATE:
        errors["grantee"] = "Choose an active staff member."
    if errors:
        raise ValidationError(errors)
    record = HiringRecordGrant.objects.create(
        person=person,
        grantee=grantee,
        reason=reason[:300],
        granted_by=actor,
        expires_at=timezone.now() + timedelta(days=days),
    )
    audit(request, "hiring_record.grant", actor=actor, target=person, grantee=str(grantee.id), days=days)
    return record


def revoke(record: HiringRecordGrant, *, actor, request=None) -> None:
    if record.revoked_at is None:
        record.revoked_at = timezone.now()
        record.save(update_fields=["revoked_at"])
        audit(request, "hiring_record.revoke", actor=actor, target=record.person, grant=str(record.id))


def grant_dict(g: HiringRecordGrant) -> dict:
    return {
        "id": str(g.id),
        "grantee": {"id": str(g.grantee_id), "name": g.grantee.full_name},
        "reason": g.reason,
        "expires_at": g.expires_at.isoformat(),
        "revoked": g.revoked_at is not None,
        "active": g.revoked_at is None and g.expires_at > timezone.now(),
    }


def person_or_404(pk) -> User:
    user = User.objects.filter(pk=pk).first()
    if user is None:
        raise Http404
    return user
