"""Every pipeline action is one button followed by "Are you sure?" (Prompt 2). The API asks for the
same explicit yes: requests that change a stage must carry `"confirm": true`."""

from rest_framework.exceptions import ValidationError

TRUE_VALUES = (True, "true", "True", "1", 1, "yes")


def require_confirm(request) -> None:
    if request.data.get("confirm") not in TRUE_VALUES:
        raise ValidationError(
            {"confirm": "Confirm this action: send confirm=true after the person chose OK."},
            code="confirm_required",
        )
