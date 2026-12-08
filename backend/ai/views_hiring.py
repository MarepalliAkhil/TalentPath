"""Prompt 9 endpoints: the candidate's career coach and the recruiter's copilot.

Everything works with AI switched off: the rules build every result, and the model (when on, consented
and within limits) only rewords drafts. Ownership is in the queries: candidates reach only their own data
and jobs they can see; recruiters only their own jobs' applications (HR: all).
"""

import json

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from core.audit import audit
from core.views import PolicyAPIView

from . import coach, copilot, tools
from .models import InterviewKit, MockInterview


def _text(data, key: str, limit: int) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        raise ValidationError({key: "Must be text."})
    value = value.strip()
    if len(value) > limit:
        raise ValidationError({key: f"Keep it under {limit} characters."})
    return value


# ---------------------------------------------------------------- candidate: career coach
class CoachJobsView(PolicyAPIView):
    """Jobs that fit the candidate's resume (the deterministic scorer)."""

    policy_action = "ai.coach"

    def get(self, request):
        return Response(coach.jobs_for_me(request.user, limit=8))


class ResumeFeedbackView(PolicyAPIView):
    policy_action = "ai.coach"

    def post(self, request):
        job = _visible_job(request, request.data.get("job_id"))
        return Response(coach.resume_feedback(request.user, job))


def _visible_job(request, job_id):
    import uuid

    try:
        return coach.visible_job(request.user, uuid.UUID(str(job_id)))
    except (ValueError, TypeError):
        raise ValidationError({"job_id": "Choose a job."}) from None
    except NotFound:
        raise NotFound("That job is not available to you.") from None


class InterviewPrepView(PolicyAPIView):
    policy_action = "ai.coach"

    def get(self, request):
        return Response(coach.interview_prep(request.user))


def practice_jobs(user) -> list[dict]:
    """Jobs to practise for: the person's applications first, then open public jobs."""
    from applications.models import Application
    from growth.services import visible_jobs_for

    seen, out = set(), []
    for app in Application.objects.filter(candidate=user).select_related("job").order_by("-created_at")[:20]:
        if app.job_id not in seen:
            seen.add(app.job_id)
            out.append({"id": str(app.job_id), "title": app.job.title, "applied": True})
    for job in visible_jobs_for(user).order_by("title")[:60]:
        if job.id not in seen:
            seen.add(job.id)
            out.append({"id": str(job.id), "title": job.title, "applied": False})
    return out


class PracticeListView(PolicyAPIView):
    """The candidate's own practice interviews; POST starts one."""

    policy_action = "ai.coach"

    def get(self, request):
        mocks = MockInterview.objects.filter(user=request.user)[:20]
        return Response(
            {
                "results": [
                    {
                        "id": str(m.id),
                        "job_title": m.job_title,
                        "round_type": m.round_type,
                        "status": m.status,
                        "created_at": m.created_at.isoformat(),
                    }
                    for m in mocks
                ],
                "jobs": practice_jobs(request.user),
                "round_types": list(coach.ROUND_TYPES),
            }
        )

    def post(self, request):
        job = _visible_job(request, request.data.get("job_id"))
        mock = coach.start_practice(request.user, job, str(request.data.get("round_type") or ""))
        return Response(coach.practice_dict(mock), status=201)


def _my_mock(request, pk):
    return get_object_or_404(MockInterview, pk=pk, user=request.user)


class PracticeDetailView(PolicyAPIView):
    policy_action = "ai.coach"

    def get(self, request, pk):
        return Response(coach.practice_dict(_my_mock(request, pk)))


class PracticeAnswerView(PolicyAPIView):
    policy_action = "ai.coach"

    def post(self, request, pk):
        mock = _my_mock(request, pk)
        return Response(coach.answer_practice(request.user, mock, _text(request.data, "answer", 4000)))


# ---------------------------------------------------------------- recruiter: copilot
def _staff_application(request, pk):
    from applications.services import staff_visible_applications

    return get_object_or_404(staff_visible_applications(request.user), pk=pk)


class JobDescriptionDraftView(PolicyAPIView):
    """A full draft in the long format. Nothing is saved: the recruiter puts it in the form and publishes."""

    policy_action = "ai.copilot"

    def post(self, request):
        from org.models import Company, Department, JobLevel, Skill

        data = request.data
        title = _text(data, "title", 120)
        if not title:
            raise ValidationError({"title": "Give the job title."})
        level = JobLevel.objects.filter(pk=data.get("level")).first() if _uuid(data.get("level")) else None
        dept = (
            Department.objects.filter(pk=data.get("department")).first()
            if _uuid(data.get("department"))
            else None
        )
        company = (
            Company.objects.filter(pk=data.get("company")).first() if _uuid(data.get("company")) else None
        )
        skills = data.get("skills") or []
        if not isinstance(skills, list) or len(skills) > 20:
            raise ValidationError({"skills": "Up to 20 skills."})
        ids = [s for s in skills if _uuid(s)]
        rows = list(
            Skill.objects.filter(Q(pk__in=ids) | Q(slug__in=[s for s in skills if isinstance(s, str)]))
        )
        order = {str(s): i for i, s in enumerate(skills)}
        rows.sort(key=lambda s: order.get(str(s.id), order.get(s.slug, 99)))
        draft = copilot.draft_job_description(
            title=title,
            level=level,
            department=dept.name if dept else _text(data, "department_name", 80) or "Engineering",
            skills=rows,
            company=company,
            user=request.user,
        )
        return Response(draft)


def _uuid(value) -> bool:
    import uuid

    try:
        uuid.UUID(str(value))
        return True
    except (ValueError, TypeError):
        return False


class BiasCheckView(PolicyAPIView):
    """Flags gendered, age-related and exclusionary wording, field by field. Deterministic."""

    policy_action = "ai.copilot"

    def post(self, request):
        fields = request.data.get("fields")
        if fields is None:
            fields = {"text": request.data.get("text", "")}
        if not isinstance(fields, dict) or len(fields) > 12:
            raise ValidationError({"fields": "Send the job's text fields."})
        clean = {}
        for key, value in fields.items():
            if isinstance(value, list):
                value = "\n".join(str(v) for v in value)
            if not isinstance(value, str) or len(value) > 20000:
                raise ValidationError({"fields": f"{key} must be text under 20,000 characters."})
            clean[str(key)[:40]] = value
        flags = copilot.bias_check_fields(clean)
        return Response({"flags": flags, "count": len(flags)})


class CandidateSummaryView(PolicyAPIView):
    policy_action = "ai.copilot"

    def get(self, request, pk):
        app = _staff_application(request, pk)
        return Response(copilot.candidate_summary(app, request.user))


class MessageDraftView(PolicyAPIView):
    policy_action = "ai.copilot"

    def post(self, request, pk):
        app = _staff_application(request, pk)
        kind = str(request.data.get("kind") or "")
        if kind not in copilot.MESSAGE_KINDS:
            raise ValidationError({"kind": "Choose shortlist, assignment, interview or rejection."})
        return Response(copilot.draft_message(app, kind, request.user))


class MessageSendView(PolicyAPIView):
    """Prepares sending the (edited) message as a proposal card. Nothing is sent until Confirm."""

    policy_action = "ai.copilot"

    def post(self, request, pk):
        app = _staff_application(request, pk)
        subject = _text(request.data, "subject", 200)
        body = _text(request.data, "body", 4000)
        if not subject or not body:
            raise ValidationError({"body": "Write a subject and a message."})
        problem = copilot.message_problem(f"{subject} {body}", copilot._known(app))
        if problem:
            raise ValidationError({"body": problem})
        kind = str(request.data.get("kind") or "message")[:20]
        proposal = tools.create_proposal(
            request.user,
            "propose_candidate_message",
            {"application_id": str(app.id), "subject": subject, "body": body, "kind": kind},
            f'Send "{subject}" to {app.candidate_code}?',
        )
        return Response(tools.proposal_dict(proposal), status=201)


def _round(request, pk, *, editable: bool):
    from interviews.models import InterviewRound
    from jobs.services import visible_jobs

    round_ = get_object_or_404(InterviewRound.objects.select_related("plan__job", "plan__job__level"), pk=pk)
    if not visible_jobs(request.user, with_counts=False).filter(pk=round_.plan.job_id).exists():
        raise NotFound()
    return round_


def kit_dict(round_) -> dict:
    kit = InterviewKit.objects.filter(round=round_).first()
    return {
        "round_id": str(round_.id),
        "round": round_.name,
        "exists": kit is not None,
        "questions": kit.questions if kit else [],
        "rubric": kit.rubric if kit else [],
        "source": kit.source if kit else "",
        "status": kit.status if kit else "",
        "updated_at": kit.updated_at.isoformat() if kit else None,
    }


class KitDraftView(PolicyAPIView):
    """HIRA drafts questions and a rubric; saving it is a proposal card."""

    policy_action = "ai.copilot"

    def post(self, request, pk):
        round_ = _round(request, pk, editable=True)
        kit = copilot.interview_kit(round_.plan.job, round_)
        proposal = tools.create_proposal(
            request.user,
            "propose_interview_kit",
            {"round_id": str(round_.id), "questions": kit["questions"], "rubric": kit["rubric"]},
            f"Save this draft interview kit for {round_.name}: {len(kit['questions'])} questions?",
        )
        return Response({"kit": kit, "proposal": tools.proposal_dict(proposal)}, status=201)


class KitView(PolicyAPIView):
    """Read the round's kit (interviewers need it); edit it by hand (recruiters and HR, audited)."""

    policy_actions = {"GET": "interviews.plan_read", "PUT": "interviews.plan_update"}

    def get(self, request, pk):
        return Response(kit_dict(_round(request, pk, editable=False)))

    def put(self, request, pk):
        round_ = _round(request, pk, editable=True)
        questions = request.data.get("questions")
        rubric = request.data.get("rubric", [])
        if not isinstance(questions, list) or not 1 <= len(questions) <= 15:
            raise ValidationError({"questions": "Between 1 and 15 questions."})
        clean_q = []
        for q in questions:
            text = q.get("text") if isinstance(q, dict) else q
            if not isinstance(text, str) or not text.strip() or len(text) > 400:
                raise ValidationError({"questions": "Each question is text under 400 characters."})
            clean_q.append(
                {
                    "text": text.strip(),
                    "skill": str((q or {}).get("skill", ""))[:60] if isinstance(q, dict) else "",
                    "look_for": [
                        str(x)[:120] for x in (q.get("look_for", []) if isinstance(q, dict) else [])
                    ][:6],
                }
            )
        if not isinstance(rubric, list) or len(rubric) > 10 or len(json.dumps(rubric)) > 8000:
            raise ValidationError({"rubric": "Up to 10 rubric rows."})
        kit, _ = InterviewKit.objects.update_or_create(
            round=round_,
            defaults={"questions": clean_q, "rubric": rubric, "source": "edited", "updated_by": request.user},
        )
        audit(request, "interviews.kit_edited", target=kit, questions=len(clean_q))
        return Response(kit_dict(round_))
