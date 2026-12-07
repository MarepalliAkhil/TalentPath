"""Payroll records (Prompt 3, D-97 to D-99). Calculation only: nothing here moves money.

Every amount and every payroll figure is stored encrypted (AES-GCM, `EncryptedTextField`) and is
visible only to the employee, their manager and admin. Amounts are integer paise.
"""

import json
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from core.fields import EncryptedTextField

User = settings.AUTH_USER_MODEL


class PayPolicy(models.Model):
    """Per location: the month used for rates and the overtime switch (defaults in `payroll.rules`)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    location = models.OneToOneField("org.Location", on_delete=models.CASCADE, related_name="pay_policy")
    working_days_per_month = models.PositiveSmallIntegerField(default=22)
    hours_per_day = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal("8"))
    overtime_enabled = models.BooleanField(default=False)
    overtime_multiplier = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("1.00"))
    updated_at = models.DateTimeField(auto_now=True)


class PayProfile(models.Model):
    """The monthly in-hand pay the manager entered for one employee."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    employee = models.OneToOneField("hr.Employee", on_delete=models.CASCADE, related_name="pay_profile")
    monthly_in_hand = EncryptedTextField()  # integer paise, as text
    set_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    set_at = models.DateTimeField(auto_now=True)

    @property
    def paise(self) -> int:
        return int(self.monthly_in_hand)


class RunStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    FINALISED = "finalised", "Finalised"


class PayrollRun(models.Model):
    """One month of payroll for one manager's direct reports (manager empty: people without a manager,
    handled by admin)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    month = models.DateField()  # first day of the month
    manager = models.ForeignKey(
        "hr.Employee", null=True, blank=True, on_delete=models.CASCADE, related_name="payroll_runs"
    )
    status = models.CharField(max_length=10, choices=RunStatus.choices, default=RunStatus.DRAFT)
    finalised_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    finalised_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-month"]
        constraints = [models.UniqueConstraint(fields=["month", "manager"], name="uniq_payroll_run")]


class PayrollLine(models.Model):
    """One employee in one run. While the run is a draft the figures are recomputed on every read;
    finalising freezes them."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="lines")
    employee = models.ForeignKey("hr.Employee", on_delete=models.CASCADE, related_name="payroll_lines")
    figures = EncryptedTextField(default="{}")  # JSON: days, hours, rates and amounts (paise)
    adjustment = EncryptedTextField(default="0")  # paise, may be negative
    adjustment_reason = EncryptedTextField(blank=True, default="")
    approved_overtime_minutes = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["employee__user__full_name"]
        constraints = [models.UniqueConstraint(fields=["run", "employee"], name="uniq_payroll_line")]

    @property
    def data(self) -> dict:
        return json.loads(self.figures or "{}")

    @data.setter
    def data(self, value: dict) -> None:
        self.figures = json.dumps(value, sort_keys=True)

    @property
    def adjustment_paise(self) -> int:
        return int(self.adjustment or 0)


class CorrectionStatus(models.TextChoices):
    PENDING = "pending", "Waiting for admin"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class PayrollCorrection(models.Model):
    """A change to a finalised line. The line itself never changes; approved corrections are added
    to the payslip as separate entries."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    line = models.ForeignKey(PayrollLine, on_delete=models.CASCADE, related_name="corrections")
    amount = EncryptedTextField()  # paise, may be negative
    reason = EncryptedTextField()
    status = models.CharField(
        max_length=10, choices=CorrectionStatus.choices, default=CorrectionStatus.PENDING
    )
    requested_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = EncryptedTextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    @property
    def amount_paise(self) -> int:
        return int(self.amount)
