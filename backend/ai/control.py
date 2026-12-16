"""Switches, caps, budget and the circuit breaker (Prompt 8).

`gate(user, agent)` answers one question before any model call: may this person use the model now? Any
"no" sends the turn to HIRA's rule-based engine, silently (the person just gets the basic answer).
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone

from .models import AGENTS, AICall, AIConsent, AISettings, Outcome

BREAKER_FAILS = "ai:breaker:failures"
BREAKER_OPEN = "ai:breaker:open_until"
NOT_COUNTED = (Outcome.OFF, Outcome.AGENT_OFF, Outcome.CONSENT, Outcome.NO_AGENT, Outcome.BREAKER)

EDITABLE = {
    "enabled": bool,
    "agents": dict,
    "embeddings_enabled": bool,
    "per_user_daily_requests": (int, 0, 10_000),
    "global_daily_requests": (int, 0, 1_000_000),
    "monthly_budget_inr": (Decimal, Decimal("0"), Decimal("10000000")),
    "timeout_seconds": (int, 2, 120),
    "retries": (int, 0, 3),
    "breaker_failures": (int, 1, 50),
    "breaker_cooldown_seconds": (int, 10, 86_400),
    "max_tool_calls": (int, 1, 8),
    "max_output_tokens": (int, 64, 4000),
    "memory_turns": (int, 0, 20),
}


def get_settings() -> AISettings:
    obj, _ = AISettings.objects.get_or_create(pk=1)
    return obj


def settings_dict(s: AISettings) -> dict:
    return {
        "enabled": s.enabled,
        "agents": {a: bool(s.agents.get(a)) for a in AGENTS},
        "embeddings_enabled": s.embeddings_enabled,
        "per_user_daily_requests": s.per_user_daily_requests,
        "global_daily_requests": s.global_daily_requests,
        "monthly_budget_inr": str(s.monthly_budget_inr),
        "timeout_seconds": s.timeout_seconds,
        "retries": s.retries,
        "breaker_failures": s.breaker_failures,
        "breaker_cooldown_seconds": s.breaker_cooldown_seconds,
        "max_tool_calls": s.max_tool_calls,
        "max_output_tokens": s.max_output_tokens,
        "memory_turns": s.memory_turns,
        "provider": settings.AI_PROVIDER,
        "chat_model": settings.AI_CHAT_MODEL or ("fake-chat" if settings.AI_PROVIDER == "fake" else ""),
        "embed_provider": settings.AI_EMBED_PROVIDER,
        "provider_key": "set" if provider_configured() else "missing",
        "budget_shutoff_month": s.budget_shutoff_month,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }


def update_settings(data: dict, actor, request=None) -> AISettings:
    from rest_framework.exceptions import ValidationError

    from core.audit import audit

    s = get_settings()
    errors, changed = {}, []
    for key, value in data.items():
        rule = EDITABLE.get(key)
        if rule is None:
            continue
        if rule is bool:
            if not isinstance(value, bool):
                errors[key] = "Use true or false."
                continue
            new = value
        elif rule is dict:
            if not isinstance(value, dict) or any(
                k not in AGENTS or not isinstance(v, bool) for k, v in value.items()
            ):
                errors[key] = f"Give true or false for each of: {', '.join(AGENTS)}."
                continue
            new = {**s.agents, **value}
        else:
            kind, low, high = rule
            try:
                new = kind(str(value))
            except (ValueError, ArithmeticError):
                errors[key] = "Use a number."
                continue
            if not low <= new <= high:
                errors[key] = f"Use a value from {low} to {high}."
                continue
        if getattr(s, key) != new:
            setattr(s, key, new)
            changed.append(key)
    if errors:
        raise ValidationError(errors)
    if "monthly_budget_inr" in changed:
        s.budget_shutoff_month = ""  # a new cap lifts this month's automatic shut-off
    if changed:
        s.updated_by = actor
        s.save()
        audit(request, "ai.settings_changed", actor=actor, target=None, changed=sorted(changed))
    return s


def provider_configured() -> bool:
    name = settings.AI_PROVIDER
    if name == "fake":
        return True
    if name == "anthropic":
        return bool(settings.ANTHROPIC_API_KEY and settings.AI_CHAT_MODEL)
    if name == "gemini":
        return bool(settings.GEMINI_API_KEY and settings.AI_CHAT_MODEL)
    return bool(settings.OPENAI_COMPAT_API_KEY and settings.OPENAI_COMPAT_BASE_URL and settings.AI_CHAT_MODEL)


def configured_secrets() -> list[str]:
    return [
        v
        for v in (
            settings.ANTHROPIC_API_KEY,
            settings.GEMINI_API_KEY,
            settings.OPENAI_COMPAT_API_KEY,
            getattr(settings, "EMAIL_HOST_PASSWORD", ""),
            getattr(settings, "EMAIL_API_KEY", ""),
            getattr(settings, "INBOUND_WEBHOOK_SECRET", ""),
            getattr(settings, "EMAIL_EVENTS_SECRET", ""),
            getattr(settings, "THREAD_TOKEN_SECRET", ""),
            settings.SECRET_KEY,
        )
        if v
    ]


# ---------------------------------------------------------------- consent
def consent_state(user) -> dict:
    row = AIConsent.objects.filter(user=user).first() if user and user.is_authenticated else None
    accepted = bool(row and row.withdrawn_at is None and row.version == settings.AI_CONSENT_VERSION)
    return {
        "accepted": accepted,
        "version": settings.AI_CONSENT_VERSION,
        "accepted_at": row.accepted_at.isoformat() if accepted else None,
        "notice": "HIRA uses an AI service. Don't share sensitive personal details.",
    }


def give_consent(user, request=None) -> AIConsent:
    from core.audit import audit

    row = AIConsent.objects.create(user=user, version=settings.AI_CONSENT_VERSION)
    audit(request, "ai.consent_given", actor=user, target=user, version=row.version)
    return row


def withdraw_consent(user, request=None) -> int:
    from core.audit import audit

    n = AIConsent.objects.filter(user=user, withdrawn_at__isnull=True).update(withdrawn_at=timezone.now())
    audit(request, "ai.consent_withdrawn", actor=user, target=user)
    return n


# ---------------------------------------------------------------- caps and budget
def _counted(qs):
    return qs.exclude(outcome__in=NOT_COUNTED)


def month_spend(now=None) -> Decimal:
    now = now or timezone.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    total = AICall.objects.filter(created_at__gte=start).aggregate(s=Sum("cost_inr"))["s"]
    return Decimal(total or 0)


def estimate_cost(input_tokens: int, output_tokens: int) -> Decimal:
    price_in = Decimal(str(settings.AI_PRICE_INPUT_INR_PER_MTOK or "0"))
    price_out = Decimal(str(settings.AI_PRICE_OUTPUT_INR_PER_MTOK or "0"))
    cost = (Decimal(input_tokens) * price_in + Decimal(output_tokens) * price_out) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.0001"))


def gate(user, agent: str | None, s: AISettings | None = None, now=None) -> str | None:
    """None when the model may be used; otherwise the Outcome that sends this turn to basic mode."""
    s = s or get_settings()
    now = now or timezone.now()
    if not s.enabled or not provider_configured():
        return Outcome.OFF
    if agent is None:
        return Outcome.NO_AGENT
    if not s.agents.get(agent):
        return Outcome.AGENT_OFF
    if not consent_state(user)["accepted"]:
        return Outcome.CONSENT
    if breaker_open(now):
        return Outcome.BREAKER
    month = now.strftime("%Y-%m")
    if s.budget_shutoff_month == month:
        return Outcome.BUDGET
    if month_spend(now) >= s.monthly_budget_inr:
        shut_off(s, month)
        return Outcome.BUDGET
    day_start = now - timedelta(hours=24)
    if (
        _counted(AICall.objects.filter(user=user, created_at__gte=day_start)).count()
        >= s.per_user_daily_requests
    ):
        return Outcome.USER_CAP
    if _counted(AICall.objects.filter(created_at__gte=day_start)).count() >= s.global_daily_requests:
        return Outcome.GLOBAL_CAP
    return None


def shut_off(s: AISettings, month: str) -> None:
    """The monthly cap was reached: stop using the model until next month (or a new cap), audited once."""
    from core.audit import audit

    if s.budget_shutoff_month != month:
        AISettings.objects.filter(pk=s.pk).update(budget_shutoff_month=month)
        s.budget_shutoff_month = month
        audit(None, "ai.budget_shutoff", actor=None, target=None, month=month)


# ---------------------------------------------------------------- circuit breaker
def breaker_open(now=None) -> bool:
    until = cache.get(BREAKER_OPEN)
    return bool(until and until > (now or timezone.now()).timestamp())


def record_failure(s: AISettings, now=None) -> None:
    now = now or timezone.now()
    fails = (cache.get(BREAKER_FAILS) or 0) + 1
    cache.set(BREAKER_FAILS, fails, 3600)
    if fails >= s.breaker_failures:
        cache.set(BREAKER_OPEN, now.timestamp() + s.breaker_cooldown_seconds, s.breaker_cooldown_seconds + 60)
        cache.delete(BREAKER_FAILS)


def record_success() -> None:
    cache.delete(BREAKER_FAILS)


def reset_breaker() -> None:
    cache.delete(BREAKER_FAILS)
    cache.delete(BREAKER_OPEN)
