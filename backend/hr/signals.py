"""Listens to `offers.events.offer_accepted`: tells HR the joining documents are on their way (Prompt 2)."""

from django.dispatch import receiver

from offers.events import offer_accepted


@receiver(offer_accepted, dispatch_uid="hr-offer-accepted")
def ready_to_hire(sender, offer, **kwargs):
    from accounts.models import Role, User
    from notifications.services import notify

    job = offer.application.job
    for admin in User.objects.filter(role=Role.HR, is_active=True):
        notify(
            admin,
            kind="ready_to_hire",
            title=f"Offer accepted: {offer.application.candidate.full_name} for {job.title}",
            body="The candidate is at Onboarding. Review the joining documents, then choose Complete "
            "onboarding.",
            link=f"/hr/pipeline/{offer.application_id}",
        )
