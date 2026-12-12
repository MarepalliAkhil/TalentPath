"""The hiring pipeline (Prompt 2, D-88): stage order, who controls which move, and what must be true
before a move. The server enforces all of it; the UI only offers what this module allows.

Applied → Shortlisted → Assignment → Technical interview → Selected (sent to HR)   [recruiter]
Selected → HR round → Offer → Onboarding → Employee                                 [HR]
Rejected (with a reason) from any active stage, by whoever controls that stage.
Withdrawn: the candidate only, before they become an employee.
"""

from rest_framework.exceptions import APIException, ValidationError

from accounts.models import Role

from .models import ApplicationStatus as S


class NotYourStage(APIException):
    """403 for a role the policy allows, on an application whose current stage someone else runs
    (kept apart from the policy's own permission_denied code)."""

    status_code = 403
    default_detail = "Someone else runs this stage."
    default_code = "not_your_stage"


ORDER = [
    S.APPLIED,
    S.SHORTLISTED,
    S.ASSIGNMENT,
    S.TECHNICAL,
    S.SELECTED,
    S.HR_ROUND,
    S.OFFER,
    S.ONBOARDING,
    S.HIRED,
]
STAGE_INDEX = {stage: i for i, stage in enumerate(ORDER)}
ACTIVE = frozenset(ORDER[:-1])
WITHDRAWABLE = ACTIVE
FINAL = frozenset({S.HIRED, S.REJECTED, S.WITHDRAWN})

RECRUITER_MOVES = {
    S.APPLIED: (S.SHORTLISTED, S.REJECTED),
    S.SHORTLISTED: (S.ASSIGNMENT, S.REJECTED),
    S.ASSIGNMENT: (S.TECHNICAL, S.REJECTED),
    S.TECHNICAL: (S.SELECTED, S.REJECTED),
}
HR_MOVES = {
    S.SELECTED: (S.HR_ROUND, S.REJECTED),
    S.HR_ROUND: (S.OFFER, S.REJECTED),
    S.OFFER: (S.ONBOARDING, S.REJECTED),
    S.ONBOARDING: (S.HIRED, S.REJECTED),
}
TRANSITIONS = {**RECRUITER_MOVES, **HR_MOVES}

# Stages entered only through their own one-button action, never through the generic move.
VIA_ACTION = {
    S.ASSIGNMENT: "Send assignment",
    S.OFFER: "Send offer",
    S.ONBOARDING: "the candidate accepting the offer",
    S.HIRED: "Complete onboarding",
}

# The button each move is offered under (the board and the drawer use these words).
ACTION_LABELS = {
    S.SHORTLISTED: "Shortlist",
    S.ASSIGNMENT: "Send assignment",
    S.TECHNICAL: "Move to Technical interview",
    S.SELECTED: "Selected, send to HR",
    S.HR_ROUND: "Move to HR round",
    S.OFFER: "Send offer",
    S.ONBOARDING: "Accept offer",
    S.HIRED: "Complete onboarding",
    S.REJECTED: "Reject",
}

BULK_TARGETS = (S.SHORTLISTED, S.REJECTED)
NOTE_STAGES = (S.SHORTLISTED, S.ASSIGNMENT, S.TECHNICAL)  # managers add notes and thumbs here


def controller(status: str) -> str | None:
    """'recruiter' or 'hr': who moves an application out of this stage."""
    if status in RECRUITER_MOVES:
        return "recruiter"
    if status in HR_MOVES:
        return "hr"
    return None


def controls(user, application) -> bool:
    """Recruiter stages belong to the job's owner (the recruiter who created it, or HR for a job HR
    created); HR stages belong to HR."""
    side = controller(application.status)
    if side == "recruiter":
        return user.role in (Role.RECRUITER, Role.HR) and application.job.created_by_id == user.id
    if side == "hr":
        return user.role == Role.HR
    return False


def allowed_moves(user, application) -> list[str]:
    """Moves this person may start from the generic Move menu (the board)."""
    if not controls(user, application):
        return []
    return [str(t) for t in TRANSITIONS.get(application.status, ()) if t not in VIA_ACTION]


def actions_for(user, application) -> list[dict]:
    """Every one-button action this person can take now, including the ones with their own form."""
    if not controls(user, application):
        return []
    rows = []
    for target in TRANSITIONS.get(application.status, ()):
        if target in (S.ONBOARDING,):  # only the candidate accepts an offer
            continue
        rows.append({"status": str(target), "label": ACTION_LABELS[target], "via": target in VIA_ACTION})
    return rows


def check_order(application, new: str) -> None:
    old = application.status
    if new not in TRANSITIONS.get(old, ()):
        old_label = S(old).label if old in S.values else old
        new_label = S(new).label if new in S.values else new
        raise ValidationError({"status": f"Cannot move an application from {old_label} to {new_label}."})


def authorize(user, application, new: str) -> None:
    """Raise 403 when this person does not control the stage the application is in."""
    side = controller(application.status)
    if side == "hr" and user.role != Role.HR:
        raise NotYourStage("From Selected onwards, HR moves the candidate.")
    if side == "recruiter" and not controls(user, application):
        raise NotYourStage("Until Selected, the job's recruiter moves the candidate.")
    if side is None:
        raise ValidationError({"status": "This application is closed."})


# Demo fast track (DEMO_FAST_TRACK): moves whose formalities the recruiter may skip in the demo.
FAST_TRACK_TARGETS = (S.TECHNICAL, S.SELECTED)


def unmet_precondition(application, new: str) -> str:
    """What a move would normally still wait for ("" when nothing): for the fast track's audit row."""
    try:
        check_preconditions(application, new)
    except ValidationError as exc:
        detail = exc.detail.get("status", "") if isinstance(exc.detail, dict) else exc.detail
        if isinstance(detail, list):
            detail = detail[0] if detail else ""
        return str(detail) or "a precondition"
    return ""


def check_preconditions(application, new: str) -> None:
    """What must already be true before a move (people still make every decision)."""
    if new == S.TECHNICAL:
        from assessments.services import attempt_finished

        if not attempt_finished(application):
            raise ValidationError(
                {
                    "status": "The assignment is not finished yet: wait for the submission or the window "
                    "to close."
                }
            )
    elif new == S.SELECTED:
        from interviews.coordinator import stage_passed

        if not stage_passed(application, "technical"):
            raise ValidationError(
                {"status": "The technical interview feedback is not complete and positive yet."}
            )
    elif new == S.OFFER:
        if application.hr_outcome != "passed":
            raise ValidationError({"status": "Record the HR round outcome as passed first."})
