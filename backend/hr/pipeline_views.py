"""HR pipeline screens and onboarding documents (Prompt 2)."""

from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import Role, User
from applications.models import Application
from applications.models import ApplicationStatus as S
from applications.pipeline import actions_for
from core.audit import audit
from core.confirm import require_confirm
from core.utils import IgnoreClientContentNegotiation
from core.views import PolicyAPIView
from files.storage import read_file

from . import documents, hr_round
from .models import DocKind, OnboardingDocument
from .views import onboarding_dict, read_document


def _who(application) -> str:
    from applications.blind import is_blind

    return application.candidate_code if is_blind(application) else application.candidate.full_name


def _offer_brief(application):
    from offers.views import offer_brief

    offer = application.offers.order_by("-created_at").first()
    return offer_brief(offer) if offer else None


def queue_row(application) -> dict:
    interview = hr_round.hr_round_interview(application)
    last = application.events.order_by("-created_at").first()
    return {
        "id": str(application.id),
        "candidate": _who(application),
        "job": {"id": str(application.job_id), "title": application.job.title},
        "company": application.job.company.name if application.job.company_id else "",
        "stage": application.status,
        "stage_label": application.get_status_display(),
        "since": (last.created_at if last else application.updated_at).isoformat(),
        "hr_round": {
            "status": interview.status,
            "starts_at": interview.starts_at.isoformat() if interview.starts_at else None,
        }
        if interview
        else None,
        "hr_outcome": application.hr_outcome,
        "offer": _offer_brief(application),
        "documents": documents.summary(application) if application.status == S.ONBOARDING else None,
    }


class HrPipelineView(PolicyAPIView):
    """Sent to HR, HR round, Offer and Onboarding, with counts."""

    policy_action = "hr.pipeline"

    def get(self, request):
        qs = Application.objects.filter(status__in=hr_round.HR_STAGES).select_related(
            "job", "job__company", "candidate"
        )
        counts = {row["status"]: row["n"] for row in qs.values("status").annotate(n=Count("pk"))}
        stage = request.query_params.get("stage") or S.SELECTED
        if stage not in hr_round.HR_STAGES:
            raise ValidationError({"stage": "Choose selected, hr_round, offer or onboarding."})
        rows = [queue_row(a) for a in qs.filter(status=stage).order_by("updated_at")]
        return Response(
            {
                "stage": stage,
                "counts": {str(s): counts.get(s, 0) for s in hr_round.HR_STAGES},
                "labels": {str(s): S(s).label for s in hr_round.HR_STAGES},
                "results": rows,
            }
        )


def _managers() -> list[dict]:
    people = User.objects.filter(
        is_active=True, role__in=[Role.MANAGER, Role.HR, Role.RECRUITER, Role.EMPLOYEE]
    )
    return [
        {"id": str(u.id), "name": u.full_name, "role": u.role} for u in people.order_by("full_name")[:300]
    ]


class HrCandidateView(PolicyAPIView):
    """Everything HR needs for one candidate from Selected to Employee."""

    policy_action = "hr.pipeline"

    def get(self, request, pk):
        from applications.views import staff_application_dict
        from assessments.models import AssignmentAttempt
        from interviews import coordinator
        from interviews.views import interview_dict, round_dict

        application = get_object_or_404(
            Application.objects.select_related("job", "job__company", "job__level", "candidate", "fit_score"),
            pk=pk,
        )
        if application.status not in (*hr_round.HR_STAGES, S.HIRED, S.REJECTED, S.WITHDRAWN):
            raise ValidationError({"status": "This candidate has not been sent to HR."})
        rounds = []
        for row in coordinator.round_status(application):
            interview = row["interview"]
            rounds.append(
                {
                    "round": round_dict(row["round"], with_pool=False),
                    "interview": interview_dict(interview, request.user) if interview else None,
                    "outcome": row["outcome"],
                }
            )
        attempt = AssignmentAttempt.objects.filter(application=application).first()
        if application.status == S.ONBOARDING:
            documents.start_onboarding(application, silent=True)
        interview = hr_round.hr_round_interview(application)
        now_ok = interview is not None and (
            interview.status == "completed"
            or (interview.starts_at is not None and interview.starts_at <= timezone.now())
        )
        docs = [
            documents.document_dict(d, for_hr=True)
            for d in application.documents.select_related("reviewed_by")
        ]
        summary = documents.summary(application)
        default = documents.default_manager(application) if application.status == S.ONBOARDING else None
        audit(request, "hr.candidate_viewed", target=application)
        return Response(
            {
                "application": staff_application_dict(application, request.user),
                "company": application.job.company.name if application.job.company_id else "",
                "rounds": rounds,
                "assignment": {
                    "percent": float(attempt.percent),
                    "passed": attempt.percent >= attempt.pass_percent,
                }
                if attempt and attempt.percent is not None
                else None,
                "hr_outcome": {
                    "outcome": application.hr_outcome,
                    "note": application.hr_outcome_note,
                    "by": application.hr_outcome_by.full_name if application.hr_outcome_by else None,
                    "at": application.hr_outcome_at.isoformat() if application.hr_outcome_at else None,
                },
                "offer": _offer_brief(application),
                "documents": docs,
                "documents_summary": summary,
                "default_manager": {"id": str(default.id), "name": default.full_name} if default else None,
                "managers": _managers() if application.status == S.ONBOARDING else [],
                "actions": actions_for(request.user, application),
                "can_record_outcome": application.status == S.HR_ROUND and now_ok,
                "can_create_offer": application.status in (S.HR_ROUND, S.OFFER)
                and application.hr_outcome == "passed"
                and not application.offers.filter(
                    status__in=["draft", "pending_approval", "approved", "sent", "accepted"]
                ).exists(),
                "can_complete": application.status == S.ONBOARDING and summary["ready"],
            }
        )


class HrOutcomeView(PolicyAPIView):
    policy_action = "applications.hr_outcome"

    def post(self, request, pk):
        application = get_object_or_404(Application.objects.select_related("job"), pk=pk)
        require_confirm(request)
        hr_round.record_outcome(
            application,
            request.user,
            outcome=str(request.data.get("outcome") or ""),
            note=str(request.data.get("note") or ""),
            request=request,
        )
        return Response({"hr_outcome": application.hr_outcome})


class CompleteOnboardingView(PolicyAPIView):
    """Complete onboarding: one button, confirmed; runs the hire service in one transaction."""

    policy_action = "onboarding.complete"

    def post(self, request, pk):
        from .models import Employee

        application = get_object_or_404(Application.objects.select_related("job", "candidate"), pk=pk)
        require_confirm(request)
        employee = documents.complete_onboarding(
            application, request.user, manager_id=_manager_choice(request.data), request=request
        )
        employee = Employee.objects.select_related(
            "user", "department", "location", "manager__user", "buddy__user"
        ).get(pk=employee.pk)
        return Response(onboarding_dict(employee, request.user), status=201)


class FastTrackOnboardingView(PolicyAPIView):
    """Demo fast track (D-168): Selected, HR round or Offer → Onboarding with one button, confirmed."""

    policy_action = "hr.fast_track"

    def post(self, request, pk):
        from . import fast_track

        application = get_object_or_404(Application.objects.select_related("job", "candidate"), pk=pk)
        require_confirm(request)
        fast_track.to_onboarding(application, request.user, request=request)
        return Response({"status": application.status})


class FastTrackCompleteView(PolicyAPIView):
    """Demo fast track (D-168): Onboarding → Employee with one button, open documents due after joining."""

    policy_action = "hr.fast_track"

    def post(self, request, pk):
        from . import fast_track
        from .models import Employee

        application = get_object_or_404(Application.objects.select_related("job", "candidate"), pk=pk)
        require_confirm(request)
        employee = fast_track.complete_now(
            application, request.user, manager_id=_manager_choice(request.data), request=request
        )
        employee = Employee.objects.select_related(
            "user", "department", "location", "manager__user", "buddy__user"
        ).get(pk=employee.pk)
        return Response(onboarding_dict(employee, request.user), status=201)


class MyDocumentsView(PolicyAPIView):
    """The candidate's joining documents for every application at Onboarding."""

    policy_action = "onboarding.documents"

    def get(self, request):
        apps = list(
            Application.objects.filter(candidate=request.user, status=S.ONBOARDING).select_related(
                "job", "job__company"
            )
        )
        for application in apps:
            documents.start_onboarding(application, silent=True)
        return Response(
            {
                "results": [
                    {
                        "application": str(a.id),
                        "job": a.job.title,
                        "company": a.job.company.name if a.job.company_id else "",
                        "documents": [documents.document_dict(d, for_hr=False) for d in a.documents.all()],
                        "summary": documents.summary(a),
                    }
                    for a in apps
                ],
                "id_types": [{"value": k, "label": v[0]} for k, v in documents.ID_TYPES.items()],
                "formats": "PDF, JPG or PNG, up to 5 MB",
            }
        )


class DocumentUploadView(PolicyAPIView):
    policy_action = "onboarding.documents"

    def post(self, request, pk):
        doc = get_object_or_404(
            OnboardingDocument.objects.select_related("application"),
            pk=pk,
            application__candidate=request.user,
        )
        file = None if doc.kind == DocKind.BANK_DETAILS else read_document(request, field="file")
        payload = {
            k: request.data.get(k)
            for k in ("id_type", "id_number", "holder", "bank", "ifsc", "account", "name_on_document")
        }
        documents.submit_document(doc, request.user, file=file, payload=payload, request=request)
        return Response(documents.document_dict(doc, for_hr=False))


class DocumentReviewView(PolicyAPIView):
    policy_action = "onboarding.review"

    def post(self, request, pk):
        doc = get_object_or_404(OnboardingDocument.objects.select_related("application"), pk=pk)
        require_confirm(request)
        documents.review(
            doc,
            request.user,
            decision=str(request.data.get("decision") or ""),
            reason=str(request.data.get("reason") or ""),
            due_on=str(request.data.get("due_on") or ""),
            expires_on=str(request.data.get("expires_on") or ""),
            request=request,
        )
        return Response(documents.document_dict(doc, for_hr=True))


class DocumentCheckView(PolicyAPIView):
    """Prompt 10: the document checker for one joiner (rules, not AI)."""

    policy_action = "onboarding.review"

    def get(self, request, pk):
        from interviews.timeutil import today_ist

        from .compliance import check_documents

        application = get_object_or_404(Application.objects.select_related("candidate"), pk=pk)
        flags = check_documents(application, today_ist(timezone.now()))
        return Response({"flags": flags, "count": len(flags)})


class DocumentFileView(PolicyAPIView):
    """The candidate's own upload, or any upload for HR; never cached, always audited."""

    policy_action = "onboarding.document_file"
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request, pk):
        qs = OnboardingDocument.objects.select_related("file", "application")
        if request.user.role != Role.HR:
            qs = qs.filter(application__candidate=request.user)
        doc = get_object_or_404(qs, pk=pk)
        if doc.file is None:
            return Response({"file": "Nothing uploaded yet."}, status=404)
        audit(request, "onboarding.document_viewed", target=doc, kind=doc.kind)
        response = HttpResponse(read_file(doc.file), content_type=doc.file.content_type)
        response["Content-Disposition"] = f'inline; filename="{doc.kind}-{doc.uploads}"'
        response["Cache-Control"] = "no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


def _manager_choice(data) -> str | None:
    """Complete onboarding's reporting manager (D-165): a user id, "none" (or null) to skip, or absent for
    the suggestion from the offer or the job."""
    if not isinstance(data, dict) or "manager_id" not in data:
        return None
    value = data.get("manager_id")
    return "none" if value in (None, "", "none") else str(value)
