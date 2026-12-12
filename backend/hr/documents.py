"""Pre-joining documents and Complete onboarding (Prompt 2, D-93 and D-94).

After a candidate accepts the offer, the application is at Onboarding and the candidate uploads the
documents below. HR approves each one, asks for a re-upload with a reason, or allows it after
joining with a reason and a due date. When every document is approved or excused, HR completes
onboarding: week 3B's hire service runs in one transaction (employee record and ID, role, leave,
checklist, buddy, first week, welcome email).

Files are checked by their bytes (PDF, PNG or JPEG, up to 5 MB) and stored compressed and
encrypted. ID and bank account numbers are encrypted and only ever returned masked.
"""

import json
import re
from datetime import date

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Role, User
from applications.models import ApplicationForm
from applications.models import ApplicationStatus as S
from core.audit import audit
from files.storage import save_file
from notifications.services import notify

from .models import RESOLVED_DOC_STATUSES, DocKind, DocStatus, Employee, OnboardingDocument

BASE_DOCUMENTS = [
    DocKind.PHOTO_ID,
    DocKind.ADDRESS_PROOF,
    DocKind.PAN,
    DocKind.MARKSHEET_10,
    DocKind.MARKSHEET_12,
    DocKind.DEGREE,
    DocKind.BANK_DETAILS,
    DocKind.PASSPORT_PHOTO,
]
EXPERIENCED_DOCUMENTS = [DocKind.PREVIOUS_OFFER, DocKind.RELIEVING_LETTER]

INSTRUCTIONS = {
    DocKind.PHOTO_ID: "Aadhaar, passport, voter ID or driving licence: the side with your photo and name. "
    "Enter the ID number too; it is stored encrypted and only the last four characters are ever shown.",
    DocKind.ADDRESS_PROOF: "A utility bill, rent agreement, bank statement or Aadhaar showing your current "
    "address, from the last three months.",
    DocKind.PAN: "Your PAN card, and the PAN itself (for example ABCDE1234F). Only the last four characters "
    "are ever shown.",
    DocKind.MARKSHEET_10: "Your Class 10 marksheet.",
    DocKind.MARKSHEET_12: "Your Class 12 (or diploma) marksheet.",
    DocKind.DEGREE: "Your degree certificate, or the provisional certificate if the degree is not issued "
    "yet.",
    DocKind.PREVIOUS_OFFER: "The offer letter from your most recent employer.",
    DocKind.RELIEVING_LETTER: "The relieving or experience letter from your most recent employer. Still "
    "serving notice? Upload what you have and HR can allow it after joining.",
    DocKind.BANK_DETAILS: "The account your salary goes to: account holder name, bank, IFSC and account "
    "number. The account number is stored encrypted and only the last four digits are ever shown.",
    DocKind.PASSPORT_PHOTO: "A recent passport-size photo with a plain background.",
}

ID_TYPES = {
    "aadhaar": ("Aadhaar", r"^\d{12}$", "Aadhaar has 12 digits."),
    "passport": ("Passport", r"^[A-Z]\d{7}$", "A passport number is one letter and 7 digits."),
    "voter": ("Voter ID", r"^[A-Z]{3}\d{7}$", "A voter ID is 3 letters and 7 digits."),
    "driving": (
        "Driving licence",
        r"^[A-Z0-9]{10,16}$",
        "Use the 10 to 16 letters and digits on the licence.",
    ),
}
PAN_RE = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")
IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
ACCOUNT_RE = re.compile(r"^\d{9,18}$")


# ------------------------------------------------------------------ helpers
def mask(value: str, keep: int = 4) -> str:
    """Never the full number: only the last `keep` characters."""
    value = (value or "").strip()
    if not value:
        return ""
    return "•" * max(4, len(value) - keep) + value[-keep:]


def _normalise_id(value: str) -> str:
    return re.sub(r"[\s-]", "", (value or "")).upper()


def is_experienced(application) -> bool:
    form = ApplicationForm.objects.filter(application=application).first()
    if form is None or not form.data:
        return False
    try:
        data = json.loads(form.data)
    except ValueError:
        return False
    return (data.get("experience") or {}).get("status") == "experienced"


def required_kinds(application) -> list[str]:
    """Existing employees moving internally submit nothing; experienced joiners add two letters."""
    if Employee.objects.filter(user=application.candidate).exists():
        return []
    kinds = list(BASE_DOCUMENTS)
    if is_experienced(application):
        kinds[6:6] = EXPERIENCED_DOCUMENTS  # before the bank details
    return [str(k) for k in kinds]


def start_onboarding(application, *, silent: bool = False) -> int:
    """Create the document list (idempotent) and ask the candidate for them."""
    created = 0
    for kind in required_kinds(application):
        _, made = OnboardingDocument.objects.get_or_create(application=application, kind=kind)
        created += int(made)
    if not silent:
        company = application.job.company.name if application.job.company_id else "us"
        notify(
            application.candidate,
            kind="onboarding_request",
            title=f"Welcome aboard: documents for joining {company}",
            body=(
                "Thank you for accepting the offer. Please upload your joining documents: photo ID, address "
                "proof, PAN, marksheets, degree certificate, bank details and a passport-size photo "
                "(PDF, JPG or PNG, up to 5 MB each). HR reviews each one."
                if created
                else "Thank you for accepting the offer. HR will complete your move and let you know."
            ),
            link="/candidate/onboarding",
        )
    return created


def document_dict(doc: OnboardingDocument, *, for_hr: bool) -> dict:
    data = {
        "id": str(doc.id),
        "kind": doc.kind,
        "label": DocKind(doc.kind).label,
        "instructions": INSTRUCTIONS.get(doc.kind, ""),
        "status": doc.status,
        "status_label": DocStatus(doc.status).label,
        "filename": doc.filename,
        "has_file": bool(doc.file_id),
        "uploads": doc.uploads,
        "uploaded_at": doc.uploaded_at.isoformat() if doc.uploaded_at else None,
        "reason": doc.reason,
        "due_on": doc.due_on.isoformat() if doc.due_on else None,
        "is_form": doc.kind == DocKind.BANK_DETAILS,
        "needs_id_number": doc.kind in (DocKind.PHOTO_ID, DocKind.PAN),
        "id_type": doc.id_type,
        "id_type_label": ID_TYPES.get(doc.id_type, ("",))[0],
        "id_number_masked": mask(doc.id_number),
        "can_upload": doc.status in (DocStatus.PENDING, DocStatus.REUPLOAD, DocStatus.SUBMITTED),
    }
    if doc.kind == DocKind.BANK_DETAILS and doc.form_data:
        form = json.loads(doc.form_data)
        data["bank"] = {
            "holder": form.get("holder", ""),
            "bank": form.get("bank", ""),
            "ifsc": form.get("ifsc", ""),
            "account_masked": mask(form.get("account", "")),
        }
    data["name_on_document"] = doc.name_on_document
    data["expires_on"] = doc.expires_on.isoformat() if doc.expires_on else None
    if for_hr:
        data["reviewed_by"] = doc.reviewed_by.full_name if doc.reviewed_by else None
        data["reviewed_at"] = doc.reviewed_at.isoformat() if doc.reviewed_at else None
    return data


def summary(application) -> dict:
    docs = list(application.documents.all())
    counts = {s: sum(1 for d in docs if d.status == s) for s in DocStatus.values}
    return {
        "total": len(docs),
        "counts": counts,
        "resolved": sum(1 for d in docs if d.status in RESOLVED_DOC_STATUSES),
        "ready": all(d.status in RESOLVED_DOC_STATUSES for d in docs),
    }


# ------------------------------------------------------------------ candidate upload
def _check_id(kind: str, id_type: str, number: str) -> tuple[str, str]:
    number = _normalise_id(number)
    if kind == DocKind.PAN:
        if not PAN_RE.match(number):
            raise ValidationError(
                {"id_number": "A PAN is 5 letters, 4 digits and a letter, like ABCDE1234F."}
            )
        return "pan", number
    if id_type not in ID_TYPES:
        raise ValidationError({"id_type": "Choose Aadhaar, passport, voter ID or driving licence."})
    label, pattern, hint = ID_TYPES[id_type]
    if not re.match(pattern, number):
        raise ValidationError({"id_number": hint})
    return id_type, number


def _check_bank(payload: dict) -> dict:
    errors = {}
    holder = str(payload.get("holder") or "").strip()[:120]
    bank = str(payload.get("bank") or "").strip()[:120]
    ifsc = _normalise_id(str(payload.get("ifsc") or ""))
    account = re.sub(r"\s", "", str(payload.get("account") or ""))
    if len(holder) < 3:
        errors["holder"] = "Enter the account holder's name as the bank has it."
    if len(bank) < 3:
        errors["bank"] = "Enter the bank's name."
    if not IFSC_RE.match(ifsc):
        errors["ifsc"] = "An IFSC is 11 characters: 4 letters, a zero, then 6 letters or digits."
    if not ACCOUNT_RE.match(account):
        errors["account"] = "Enter the account number: 9 to 18 digits."
    if errors:
        raise ValidationError(errors)
    return {"holder": holder, "bank": bank, "ifsc": ifsc, "account": account}


def submit_document(doc: OnboardingDocument, candidate, *, file=None, payload=None, request=None):
    """Upload (or re-upload) one document. `file` is (name, content_type, bytes) already checked by
    hr.views.read_document; `payload` carries the ID number or the bank details form."""
    payload = payload or {}
    application = doc.application
    if application.candidate_id != candidate.id or application.status != S.ONBOARDING:
        raise ValidationError({"document": "Documents are collected while you are at Onboarding."})
    if doc.status not in (DocStatus.PENDING, DocStatus.REUPLOAD, DocStatus.SUBMITTED):
        raise ValidationError({"document": "This document is already reviewed."})
    if doc.kind == DocKind.BANK_DETAILS:
        doc.form_data = json.dumps(_check_bank(payload))
    else:
        if file is None:
            raise ValidationError({"file": "Choose a PDF, JPG or PNG file (up to 5 MB)."})
        if doc.kind in (DocKind.PHOTO_ID, DocKind.PAN):
            doc.id_type, doc.id_number = _check_id(
                doc.kind, str(payload.get("id_type") or ""), payload.get("id_number") or ""
            )
        name, content_type, raw = file
        with transaction.atomic():
            if doc.file_id:
                doc.previous_files = [*doc.previous_files, str(doc.file_id)]
            doc.file = save_file(owner=candidate, original_name=name, content_type=content_type, raw=raw)
            doc.filename = name
    typed = str(payload.get("name_on_document") or "").strip()[:120]
    if typed:
        doc.name_on_document = typed  # the document checker compares it with the profile name
    doc.status = DocStatus.SUBMITTED
    doc.uploads += 1
    doc.uploaded_at = timezone.now()
    doc.reason = ""
    doc.save()
    audit(request, "onboarding.document_submitted", actor=candidate, target=doc, kind=doc.kind)
    from hira import activity
    from hira.models import HiraAction

    activity.log(HiraAction.DOCUMENT_SUBMITTED, application=application, reason_code=doc.kind)
    return doc


# ------------------------------------------------------------------ HR review
def review(
    doc: OnboardingDocument,
    actor,
    *,
    decision: str,
    reason: str = "",
    due_on: str = "",
    expires_on: str = "",
    request=None,
):
    """Approve, ask for a re-upload (reason, emailed) or allow after joining (reason and due date)."""
    application = doc.application
    if application.status != S.ONBOARDING:
        raise ValidationError({"document": "Documents are reviewed while the candidate is at Onboarding."})
    reason = (reason or "").strip()
    if decision == "approve":
        if doc.status != DocStatus.SUBMITTED:
            raise ValidationError(
                {"decision": "Only an uploaded document waiting for review can be approved."}
            )
        doc.status, doc.reason, doc.due_on = DocStatus.APPROVED, "", None
    elif decision == "reupload":
        if doc.status != DocStatus.SUBMITTED:
            raise ValidationError({"decision": "Ask for a re-upload on a document waiting for review."})
        if len(reason) < 10:
            raise ValidationError({"reason": "Tell the candidate what to fix (at least 10 characters)."})
        doc.status, doc.reason, doc.due_on = DocStatus.REUPLOAD, reason[:300], None
    elif decision == "excuse":
        if doc.status == DocStatus.APPROVED:
            raise ValidationError({"decision": "This document is already approved."})
        if len(reason) < 10:
            raise ValidationError(
                {"reason": "Give the reason it comes after joining (at least 10 characters)."}
            )
        try:
            due = date.fromisoformat(due_on or "")
        except ValueError as exc:
            raise ValidationError({"due_on": "Choose the date it is due."}) from exc
        if due <= timezone.localdate():
            raise ValidationError({"due_on": "Choose a date in the future."})
        doc.status, doc.reason, doc.due_on = DocStatus.EXCUSED, reason[:300], due
    else:
        raise ValidationError({"decision": "Choose approve, reupload or excuse."})
    if expires_on:
        try:
            doc.expires_on = date.fromisoformat(expires_on)
        except ValueError as exc:
            raise ValidationError({"expires_on": "Give the expiry date as YYYY-MM-DD."}) from exc
    doc.reviewed_by, doc.reviewed_at = actor, timezone.now()
    doc.save()
    audit(request, "onboarding.document_reviewed", actor=actor, target=doc, kind=doc.kind, decision=decision)
    label = DocKind(doc.kind).label
    if decision == "reupload":
        notify(
            application.candidate,
            kind="document_review",
            title=f"Please upload your {label.lower()} again",
            body=f"HR reviewed your {label.lower()} and needs a new copy: {doc.reason}",
            link="/candidate/onboarding",
        )
    elif decision == "excuse":
        notify(
            application.candidate,
            kind="document_review",
            title=f"Your {label.lower()} can come after joining",
            body=f"HR agreed you can submit your {label.lower()} by {doc.due_on:%d %b %Y}. It stays on your "
            "joining checklist.",
            link="/candidate/onboarding",
        )
    else:
        notify(
            application.candidate,
            kind="document_review",
            title=f"Approved: your {label.lower()}",
            body=f"HR approved your {label.lower()}.",
            link="/candidate/onboarding",
        )
    return doc


# ------------------------------------------------------------------ complete onboarding
def default_manager(application):
    """The reporting manager from the offer, else the job's manager."""
    offer = accepted_offer(application)
    if offer is not None:
        manager_id = offer.data.get("reporting_manager_id")
        person = User.objects.filter(pk=manager_id or None, is_active=True).first()
        if person is not None:
            return person
    return application.job.hiring_manager


def accepted_offer(application):
    from offers.models import OfferStatus

    return application.offers.filter(status=OfferStatus.ACCEPTED).order_by("-responded_at").first()


def complete_onboarding(application, actor, *, manager_id=None, request=None, now=None):
    """Every document approved or excused, then the week 3B hire service (one transaction)."""
    from hira import activity
    from hira.models import HiraAction

    from .onboarding import hire

    if application.status != S.ONBOARDING:
        raise ValidationError({"status": "Complete onboarding is for candidates at the Onboarding stage."})
    start_onboarding(application, silent=True)  # rows moved by the migration get their list too
    docs = list(application.documents.all())
    open_docs = [DocKind(d.kind).label for d in docs if d.status not in RESOLVED_DOC_STATUSES]
    if open_docs:
        raise ValidationError(
            {"documents": "Approve or excuse every document first. Still open: " + ", ".join(open_docs) + "."}
        )
    offer = accepted_offer(application)
    if offer is None:
        raise ValidationError({"offer": "There is no accepted offer for this application."})
    from .onboarding import NO_MANAGER

    if manager_id == "none":
        # HR skipped the reporting manager: the joiner goes to their HR contact (D-165).
        manager = NO_MANAGER
    elif manager_id:
        manager = (
            User.objects.filter(pk=manager_id, is_active=True)
            .exclude(role__in=[Role.CANDIDATE, Role.ADMIN])
            .exclude(pk=application.candidate_id)
            .first()
        )
        if manager is None:
            raise ValidationError(
                {"manager_id": "Choose an active member of staff as the reporting manager."}
            )
    else:
        # Not given at all (older clients): the suggestion from the offer or the job, else none.
        manager = default_manager(application) or NO_MANAGER
    excused = [d for d in docs if d.status == DocStatus.EXCUSED]
    employee = hire(offer, actor, request=request, now=now, manager_user=manager, excused=excused)
    activity.log(
        HiraAction.ONBOARDING_COMPLETED,
        application=application,
        reason_code="hr_completed",
        after={"employee": employee.code},
    )
    return employee
