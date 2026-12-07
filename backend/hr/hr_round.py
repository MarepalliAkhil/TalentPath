"""HR's side of the pipeline (Prompt 2): the Sent to HR queue and the HR round outcome."""

from django.utils import timezone
from rest_framework.exceptions import ValidationError

from applications.models import Application, HrOutcome
from applications.models import ApplicationStatus as S
from core.audit import audit

HR_STAGES = (S.SELECTED, S.HR_ROUND, S.OFFER, S.ONBOARDING)


def hr_round_interview(application):
    from interviews.models import RoundStage

    return (
        application.interviews.filter(round__stage=RoundStage.HR)
        .exclude(status="cancelled")
        .select_related("round")
        .order_by("-created_at")
        .first()
    )


def record_outcome(application, actor, *, outcome: str, note: str = "", request=None) -> Application:
    """Passed or not passed, once the HR round has taken place. The stage does not change here: HR
    then creates the offer, or rejects."""
    if application.status != S.HR_ROUND:
        raise ValidationError({"status": "Record the outcome while the candidate is at the HR round."})
    if outcome not in (HrOutcome.PASSED, HrOutcome.NOT_PASSED):
        raise ValidationError({"outcome": "Choose passed or not passed."})
    interview = hr_round_interview(application)
    now = timezone.now()
    held = interview is not None and (
        interview.status == "completed" or (interview.starts_at is not None and interview.starts_at <= now)
    )
    if not held:
        raise ValidationError({"outcome": "Record the outcome after the HR round has taken place."})
    application.hr_outcome = outcome
    application.hr_outcome_note = (note or "").strip()[:2000]
    application.hr_outcome_by, application.hr_outcome_at = actor, now
    application.save(
        update_fields=["hr_outcome", "hr_outcome_note", "hr_outcome_by", "hr_outcome_at", "updated_at"]
    )
    audit(request, "applications.hr_outcome", actor=actor, target=application, outcome=outcome)
    return application
