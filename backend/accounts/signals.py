"""Keep the person lifecycle in step with hiring and onboarding (Prompt 8). The seed suspends these and
recomputes everyone once at the end (`lifecycle.backfill`)."""

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from . import lifecycle
from .models import User


@receiver(pre_save, sender=User)
def new_account_status(sender, instance, raw=False, **kwargs):
    if raw or not instance._state.adding:
        return
    if instance.lifecycle_status == lifecycle.L.APPLIED:
        instance.lifecycle_status = lifecycle.initial_status(instance)


def application_saved(sender, instance, raw=False, **kwargs):
    if raw or lifecycle.is_suspended():
        return
    lifecycle.sync(User.objects.filter(pk=instance.candidate_id).first())


def document_saved(sender, instance, raw=False, **kwargs):
    if raw or lifecycle.is_suspended() or instance.status == "pending":
        return
    user = User.objects.filter(pk=instance.application.candidate_id).first()
    if user is not None:
        lifecycle.mark_onboarding(user)


def employee_saved(sender, instance, created=False, raw=False, **kwargs):
    if raw or not created or lifecycle.is_suspended():
        return
    user = User.objects.filter(pk=instance.user_id).first()
    if user is not None:
        lifecycle.mark_active(user)


def connect() -> None:
    from applications.models import Application
    from hr.models import Employee, OnboardingDocument

    post_save.connect(application_saved, sender=Application, dispatch_uid="lifecycle_application")
    post_save.connect(document_saved, sender=OnboardingDocument, dispatch_uid="lifecycle_document")
    post_save.connect(employee_saved, sender=Employee, dispatch_uid="lifecycle_employee")
