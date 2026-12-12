"""Payroll API (Prompt 3). Every view checks the person on top of the policy: the employee, their
manager or admin (D-98)."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.response import Response

from core.audit import audit
from core.brand import get_brand
from core.confirm import require_confirm
from core.utils import IgnoreClientContentNegotiation
from core.views import PolicyAPIView
from hr.models import Employee
from interviews.timeutil import today_ist
from org.models import Location

from . import rules, services
from .models import PayrollCorrection
from .payslip import build_payslip_pdf


def _today():
    return today_ist(timezone.now())


def _employee(request, pk) -> Employee:
    employee = get_object_or_404(Employee.objects.select_related("manager__user", "location", "user"), pk=pk)
    if not services.can_manage(request.user, employee):
        raise services.NotYourPayroll()
    return employee


class PayrollOverviewView(PolicyAPIView):
    """GET /api/payroll?month=2026-10: the runs I review, my team's pay and pending corrections."""

    policy_action = "payroll.read"

    def get(self, request):
        today = _today()
        month = services.parse_month(request.query_params.get("month"), today)
        runs = services.runs_for(request.user, month, today)
        reviewer = (
            services.is_admin(request.user)
            or Employee.objects.filter(manager__user=request.user).exists()
            # D-165: HR prepares pay for people without a reporting manager.
            or (services.prepares_unmanaged(request.user) and services.team_of(None).exists())
        )
        return Response(
            {
                "month": month.strftime("%Y-%m"),
                "month_label": services.month_label(month),
                "reviewer": reviewer,
                "scope": "all" if services.is_admin(request.user) else ("team" if reviewer else "own"),
                "runs": [services.run_dict(run, request.user, today) for run in runs],
                "team": services.team_pay(request.user) if reviewer else [],
                "corrections": [
                    {
                        **services.correction_dict(c),
                        "employee": c.line.employee.name,
                        "month_label": services.month_label(c.line.run.month),
                        "line": str(c.line_id),
                    }
                    for c in services.pending_corrections(request.user)
                ]
                if reviewer
                else [],
                "can_decide_corrections": services.is_admin(request.user),
                "has_payslips": Employee.objects.filter(user=request.user).exists(),
            }
        )


class PayrollHistoryView(PolicyAPIView):
    """GET /api/payroll/history?months=6: team cost, paid versus LOP days and hours per month."""

    policy_action = "payroll.read"

    def get(self, request):
        try:
            months = max(1, min(12, int(request.query_params.get("months", 6))))
        except ValueError:
            months = 6
        return Response({"months": services.history(request.user, months=months, today=_today())})


class PayPreviewView(PolicyAPIView):
    """POST /api/payroll/pay/<employee>/preview: the hourly and daily rates before saving."""

    policy_action = "payroll.pay"

    def post(self, request, pk):
        employee = _employee(request, pk)
        paise = services.parse_amount(request.data.get("monthly_in_hand"))
        return Response(services.rate_preview(employee, paise))


class PaySetView(PolicyAPIView):
    """GET or PUT /api/payroll/pay/<employee>: the monthly in-hand pay (PUT needs confirm)."""

    policy_action = "payroll.pay"

    def get(self, request, pk):
        employee = _employee(request, pk)
        return Response({"employee": employee.name, **services.pay_status(employee)})

    def put(self, request, pk):
        employee = _employee(request, pk)
        require_confirm(request)
        services.set_pay(employee, request.user, request.data.get("monthly_in_hand"), request=request)
        paise = services.pay_status(employee)["monthly_in_hand"]
        return Response({**services.pay_status(employee), **services.rate_preview(employee, paise)})


class LineView(PolicyAPIView):
    """PATCH /api/payroll/lines/<id>: adjustment (with a reason) and approved overtime on a draft."""

    policy_action = "payroll.review"

    def patch(self, request, pk):
        line = services.get_line(request.user, pk)
        line = services.adjust(
            line,
            request.user,
            adjustment=request.data.get("adjustment"),
            reason=str(request.data.get("reason") or ""),
            overtime_hours=request.data.get("overtime_hours"),
            request=request,
        )
        return Response(services.line_dict(line))


class SubmitView(PolicyAPIView):
    """Step 1 of 3 (Prompt 11): the manager submits the prepared run to HR."""

    policy_action = "payroll.review"

    def post(self, request, pk):
        run = services.get_run(request.user, pk)
        require_confirm(request)
        run = services.submit(run, request.user, today=_today(), request=request)
        return Response(services.run_dict(run, request.user, _today()))


def _queued_run(request, pk):
    from .models import PayrollRun

    run = get_object_or_404(PayrollRun.objects.select_related("manager__user"), pk=pk)
    if not services.can_view_run(request.user, run):
        raise services.NotYourPayroll()
    return run


class HrDecisionView(PolicyAPIView):
    """Step 2 of 3: HR approves (after deciding every anomaly flag) or returns the run with a reason."""

    policy_action = "payroll.approve"

    def post(self, request, pk):
        from rest_framework.exceptions import ValidationError

        run = _queued_run(request, pk)
        require_confirm(request)
        decision = request.data.get("decision")
        if decision not in ("approve", "return"):
            raise ValidationError({"decision": "Choose approve or return."})
        run = services.hr_decide(
            run,
            request.user,
            approve=decision == "approve",
            note=str(request.data.get("note") or ""),
            request=request,
        )
        return Response(services.run_dict(run, request.user, _today()))


class FinaliseView(PolicyAPIView):
    """Step 3 of 3: admin finalises and locks an HR-approved run."""

    policy_action = "payroll.finalise"

    def post(self, request, pk):
        run = _queued_run(request, pk)
        require_confirm(request)
        run = services.finalise(run, request.user, today=_today(), request=request)
        return Response(services.run_dict(run, request.user, _today()))


class ReviewQueueView(PolicyAPIView):
    """GET /api/payroll/review-queue: runs waiting for HR (and, for admin, waiting to be locked), each
    with its anomaly flags."""

    policy_action = "payroll.queue"

    def get(self, request):
        from . import anomalies

        today = _today()
        out = []
        for run in services.review_queue(request.user)[:24]:
            if run.status == "submitted":
                anomalies.refresh(run)
            data = services.run_dict(run, request.user, today)
            data["flags"] = [anomalies.flag_dict(f) for f in run.flags.exclude(status="cleared")]
            out.append(data)
        audit(request, "payroll.queue_read", actor=request.user, runs=len(out))
        return Response({"results": out, "labels": anomalies.LABELS})


class AnomalyDecideView(PolicyAPIView):
    """POST /api/payroll/anomalies/<id>/decide: HR resolves or acknowledges a flag with a note."""

    policy_action = "payroll.approve"

    def post(self, request, pk):
        from . import anomalies
        from .models import AnomalyFlag

        flag = get_object_or_404(AnomalyFlag.objects.select_related("run"), pk=pk)
        require_confirm(request)
        anomalies.decide(
            flag,
            request.user,
            decision=str(request.data.get("decision") or ""),
            note=str(request.data.get("note") or ""),
            request=request,
        )
        return Response(anomalies.flag_dict(flag))


class PayRulesView(PolicyAPIView):
    """GET/PUT /api/payroll/rules: the bonus table, the attendance condition, the cap and the anomaly
    thresholds (HR or admin, audited)."""

    policy_action = "payroll.config"

    def get(self, request):
        from .bonus import pay_rules

        return Response(pay_rules_dict(pay_rules()))

    def put(self, request):
        from decimal import Decimal, InvalidOperation

        from rest_framework.exceptions import ValidationError

        from .bonus import pay_rules

        config = pay_rules()
        data = request.data
        errors = {}
        table = data.get("bonus_percent_by_rating", config.bonus_percent_by_rating)
        try:
            table = {str(k): int(v) for k, v in dict(table).items()}
            if set(table) != {"1", "2", "3", "4", "5"} or any(not 0 <= v <= 50 for v in table.values()):
                raise ValueError
        except (TypeError, ValueError):
            errors["bonus_percent_by_rating"] = "A percent from 0 to 50 for each rating 1 to 5."
        try:
            max_lop = Decimal(str(data.get("bonus_max_lop_days", config.bonus_max_lop_days)))
            if not Decimal("0") <= max_lop <= Decimal("31"):
                raise ValueError
        except (InvalidOperation, ValueError):
            errors["bonus_max_lop_days"] = "Days from 0 to 31."
        try:
            cap = rules.to_paise(data.get("bonus_cap", config.bonus_cap_paise / 100))
            if cap < 0 or cap > rules.MAX_ADJUSTMENT_PAISE:
                raise ValueError
        except (ValueError, InvalidOperation):
            errors["bonus_cap"] = "An amount from 0 to INR 10 lakh."
        try:
            pct = int(data.get("anomaly_pay_change_percent", config.anomaly_pay_change_percent))
            z = Decimal(str(data.get("anomaly_overtime_z", config.anomaly_overtime_z)))
            if not 5 <= pct <= 200 or not Decimal("1") <= z <= Decimal("5"):
                raise ValueError
        except (InvalidOperation, ValueError, TypeError):
            errors["anomaly"] = "Pay change 5 to 200 %, overtime z-score 1 to 5."
        if errors:
            raise ValidationError(errors)
        require_confirm(request)
        config.bonus_enabled = bool(data.get("bonus_enabled", config.bonus_enabled))
        config.bonus_percent_by_rating, config.bonus_max_lop_days, config.bonus_cap_paise = (
            table,
            max_lop,
            cap,
        )
        config.anomaly_pay_change_percent, config.anomaly_overtime_z = pct, z
        config.updated_by = request.user
        config.save()
        audit(request, "payroll.rules_updated", actor=request.user, target=config)
        return Response(pay_rules_dict(config))


def pay_rules_dict(config) -> dict:
    return {
        "bonus_enabled": config.bonus_enabled,
        "bonus_percent_by_rating": config.bonus_percent_by_rating,
        "bonus_max_lop_days": str(config.bonus_max_lop_days),
        "bonus_cap": config.bonus_cap_paise / 100,
        "bonus_cap_text": rules.rupees_text(config.bonus_cap_paise),
        "anomaly_pay_change_percent": config.anomaly_pay_change_percent,
        "anomaly_overtime_z": str(config.anomaly_overtime_z),
        "anomaly_min_overtime_minutes": config.anomaly_min_overtime_minutes,
        "updated_at": config.updated_at.isoformat() if config.updated_at else None,
    }


class CorrectionCreateView(PolicyAPIView):
    """POST /api/payroll/lines/<id>/corrections: ask admin to change a finalised line."""

    policy_action = "payroll.review"

    def post(self, request, pk):
        line = services.get_line(request.user, pk)
        correction = services.request_correction(
            line,
            request.user,
            amount=request.data.get("amount"),
            reason=str(request.data.get("reason") or ""),
            request=request,
        )
        return Response(services.correction_dict(correction), status=201)


class CorrectionDecideView(PolicyAPIView):
    policy_action = "payroll.corrections"

    def post(self, request, pk):
        correction = get_object_or_404(
            PayrollCorrection.objects.select_related("line__run", "line__employee__user"), pk=pk
        )
        require_confirm(request)
        approve = request.data.get("decision") == "approve"
        if request.data.get("decision") not in ("approve", "reject"):
            from rest_framework.exceptions import ValidationError

            raise ValidationError({"decision": "Choose approve or reject."})
        services.decide_correction(
            correction,
            request.user,
            approve=approve,
            note=str(request.data.get("note") or ""),
            request=request,
        )
        return Response(services.correction_dict(correction))


class PayslipListView(PolicyAPIView):
    """GET /api/payroll/payslips: my finalised payslips (read only)."""

    policy_action = "payroll.payslips"

    def get(self, request):
        return Response(
            {
                "results": [
                    {**services.line_dict(line), "month_label": services.month_label(line.run.month)}
                    for line in services.my_payslips(request.user)
                ]
            }
        )


def _slip(request, pk) -> dict:
    line = services.payslip_line(request.user, pk)
    slip = services.line_dict(line, with_days=True)
    slip["month_label"] = services.month_label(line.run.month)
    slip["employer"] = (
        line.employee.company.name
        if getattr(line.employee, "company_id", None)
        else get_brand()["employerName"]
    )
    slip["finalised"] = line.run.status == "finalised"
    return slip


class PayslipDetailView(PolicyAPIView):
    policy_action = "payroll.payslip"

    def get(self, request, pk):
        return Response(_slip(request, pk))


class PayslipPdfView(PolicyAPIView):
    policy_action = "payroll.payslip"
    content_negotiation_class = IgnoreClientContentNegotiation

    def get(self, request, pk):
        slip = _slip(request, pk)
        audit(request, "payroll.payslip_downloaded", line=slip["id"])
        response = HttpResponse(build_payslip_pdf(slip), content_type="application/pdf")
        name = slip["month_label"].lower().replace(" ", "-")
        response["Content-Disposition"] = f'attachment; filename="payslip-{name}-demo.pdf"'
        response["Cache-Control"] = "no-store"
        return response


class PayPolicyView(PolicyAPIView):
    """GET /api/payroll/policies and PUT /api/payroll/policies/<location>: days, hours and overtime."""

    policy_action = "payroll.config"

    def get(self, request, pk=None):
        return Response(
            {
                "results": [
                    {
                        "location": {"id": str(loc.id), "name": loc.name},
                        **services.policy_dict(services.policy_for(loc)),
                    }
                    for loc in Location.objects.order_by("name")
                ]
            }
        )

    def put(self, request, pk=None):
        from decimal import Decimal, InvalidOperation

        from rest_framework.exceptions import ValidationError

        location = get_object_or_404(Location, pk=pk)
        policy = services.policy_for(location)
        data = request.data
        try:
            days = int(data.get("working_days_per_month", policy.working_days_per_month))
            hours = Decimal(str(data.get("hours_per_day", policy.hours_per_day)))
            multiplier = Decimal(str(data.get("overtime_multiplier", policy.overtime_multiplier)))
        except (ValueError, InvalidOperation):
            raise ValidationError({"detail": "Use whole days and hours like 8 or 7.5."}) from None
        if not 15 <= days <= 26:
            raise ValidationError({"working_days_per_month": "Use 15 to 26 days."})
        if not Decimal("4") <= hours <= Decimal("12"):
            raise ValidationError({"hours_per_day": "Use 4 to 12 hours."})
        if not Decimal("1") <= multiplier <= Decimal("3"):
            raise ValidationError({"overtime_multiplier": "Use 1 to 3."})
        policy.working_days_per_month, policy.hours_per_day = days, hours
        policy.overtime_enabled = data.get("overtime_enabled", policy.overtime_enabled) in (
            True,
            "true",
            "1",
            1,
        )
        policy.overtime_multiplier = multiplier
        policy.save()
        audit(request, "payroll.policy_changed", target=policy)
        return Response(
            {"location": {"id": str(location.id), "name": location.name}, **services.policy_dict(policy)}
        )


__all__ = ["rules"]
