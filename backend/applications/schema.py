"""The application form's field schema (D-144), shared with the frontend: shared/application_schema.json.

One list of fields drives the multi-step form (labels, choices, the required-field checks) and HIRA's
chat (which question to ask next, chips, per-field validation). Values are kept in the form's own draft
shape (strings, "yes"/"no"), so a draft saved by one opens in the other. Final validation and submission
are the form's: applications.form.validate_form and applications.submit.submit_application.
"""

import copy
import json
from decimal import Decimal, InvalidOperation
from functools import lru_cache

from django.conf import settings
from rest_framework import serializers


@lru_cache(maxsize=1)
def load() -> dict:
    path = settings.SHARED_DIR / "application_schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def fields() -> list[dict]:
    return load()["fields"]


def field(key: str) -> dict:
    if key.startswith("answers."):
        return next(f for f in fields() if f["key"] == "answers.*")
    found = next((f for f in fields() if f["key"] == key), None)
    if found is None:
        raise KeyError(key)
    return found


def choices(f: dict) -> list[str]:
    source = f.get("choices_from")
    if source == "qualifications":
        return list(load()["qualifications"])
    if source == "notice_periods":
        return [n["value"] for n in load()["notice_periods"]]
    return list(f.get("choices") or [])


def choice_label(f: dict, value: str) -> str:
    if f.get("choices_from") == "notice_periods":
        return next((n["label"] for n in load()["notice_periods"] if n["value"] == value), value)
    return value


# ---------------------------------------------------------------- the draft (the form's FormState shape)
def empty_draft() -> dict:
    return {
        "personal": {"phone": "", "current_city": "", "willing_to_relocate": "", "date_of_birth": ""},
        "education": {
            "highest_qualification": "",
            "college": "",
            "branch": "",
            "graduation_year": "",
            "score_type": "cgpa",
            "score": "",
            "tenth_percentage": "",
            "twelfth_percentage": "",
        },
        "experience": {"status": "", "roles": [], "total_years": ""},
        "compensation": {
            "current_ctc_lpa": "",
            "expected_ctc_lpa": "",
            "notice_period": "",
            "earliest_joining": "",
        },
        "links": {"linkedin_url": "", "github_url": "", "portfolio_url": ""},
        "answers": {},
        "use_profile_resume": False,
        "cover_letter": "",
        "declarations": {"info_true": False, "accept_terms": False},
    }


def merge_draft(base: dict, data: dict | None) -> dict:
    """The form's own merge (lib/applyForm.ts initialState): sections merge; declarations never carry over."""
    out = copy.deepcopy(base)
    for key, value in (data or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key].update(value)
        elif key in out:
            out[key] = value
    out["declarations"] = {"info_true": False, "accept_terms": False}
    return out


def get(draft: dict, key: str):
    head, _, tail = key.partition(".")
    if not tail:
        return draft.get(head)
    return (draft.get(head) or {}).get(tail)


def put(draft: dict, key: str, value) -> None:
    head, _, tail = key.partition(".")
    if not tail:
        draft[head] = value
    else:
        draft.setdefault(head, {})[tail] = value


def is_blank(value) -> bool:
    return value in (None, "", [], {}) or (isinstance(value, str) and not value.strip())


def applicable(f: dict, draft: dict, *, dob_locked: bool) -> bool:
    if f.get("chat") is False:
        return False
    if f.get("skip_if_locked") and dob_locked:
        return False
    for key, want in (f.get("only_if") or {}).items():
        if get(draft, key) != want:
            return False
    return True


# ---------------------------------------------------------------- one field's value
def _serializer_field(key: str):
    """The form serializer's own field, so a value the chat accepts is one the form accepts."""
    from .form import ApplicationFormSerializer

    head, _, tail = key.partition(".")
    root = ApplicationFormSerializer().fields[head]
    return root.fields[tail] if tail else root


def check(key: str, value, *, job=None):
    """Validate one value in its draft shape. Returns the cleaned draft value or raises ValidationError
    with a plain message."""
    f = field(key)
    kind = f["kind"]
    if key.startswith("answers."):
        from .form import check_answers

        qid = key.split(".", 1)[1]
        question = next((q for q in (job.screening_questions if job else []) if q["id"] == qid), None)
        if question is None:
            raise serializers.ValidationError("Unknown question.")
        cleaned = check_answers([question], {qid: value})
        return cleaned.get(qid, "")
    if kind == "roles":
        from .form import RoleRow

        rows = value if isinstance(value, list) else [value]
        out = []
        for row in rows:
            data = RoleRow(data=row)
            if not data.is_valid():
                first = next(iter(data.errors.values()))
                raise serializers.ValidationError(str(first[0] if isinstance(first, list) else first))
            out.append(dict(data.validated_data))
        if not out:
            raise serializers.ValidationError(f["error"])
        return out
    if kind == "yes_no":
        if str(value).lower() not in ("yes", "no"):
            raise serializers.ValidationError("Answer yes or no.")
        return str(value).lower()
    if kind in ("choice",):
        if str(value) not in choices(f):
            raise serializers.ValidationError(f["error"])
        return str(value)
    if kind == "url":
        if is_blank(value):
            return ""
        from accounts.serializers import _https_url

        return _https_url(str(value))
    if kind == "consent":
        raise serializers.ValidationError("Consent is given only on the review card.")
    if kind == "resume":
        return bool(value)
    serializer_field = _serializer_field(key)
    try:
        cleaned = serializer_field.run_validation(value)
        section = serializer_field.parent
        hook = getattr(section, f"validate_{key.partition('.')[2]}", None) if section is not None else None
        if hook is not None:  # the section's own rule, e.g. earliest joining is today or later
            cleaned = hook(cleaned)
    except serializers.ValidationError as exc:
        detail = exc.detail[0] if isinstance(exc.detail, list) else exc.detail
        raise serializers.ValidationError(str(detail)) from exc
    if kind == "date" and f.get("past"):
        from django.utils import timezone

        if cleaned >= timezone.localdate():
            raise serializers.ValidationError("Pick a date in the past.")
    if isinstance(cleaned, Decimal):
        return f"{cleaned.normalize():f}" if cleaned == cleaned.to_integral() else str(cleaned)
    return cleaned.isoformat() if hasattr(cleaned, "isoformat") else str(cleaned)


def score_check(score: str, score_type: str) -> None:
    """The education section's own rule: a CGPA is at most 10, a percentage at most 100."""
    try:
        value = Decimal(str(score))
    except InvalidOperation as exc:
        raise serializers.ValidationError("Enter a number.") from exc
    limit = Decimal("10") if score_type == "cgpa" else Decimal("100")
    if value > limit or value < 0:
        raise serializers.ValidationError(f"A {score_type.upper()} is at most {limit}.")


def display(key: str, value) -> str:
    f = field(key)
    if f["kind"] == "yes_no":
        return "Yes" if value == "yes" else "No"
    if f["kind"] == "lpa":
        return f"{Decimal(str(value)):.1f} LPA"
    if f["kind"] == "choice":
        return choice_label(f, value)
    if f["kind"] == "roles":
        return "; ".join(f"{r['title']} at {r['company']} ({r['start']} to {r['end']})" for r in value or [])
    if is_blank(value):
        return "skipped"
    return str(value)
