"""Knowledge retrieval (Prompt 8): chunks with access labels, pgvector ranking, BM25 fallback.

The one rule that matters: `search()` filters the chunks to the caller's allowed access labels FIRST, in
the database query, and only then ranks what is left. A chunk above someone's label is never scored,
never returned and never sent to a model.

Labels per person:
| Person | Labels |
| --- | --- |
| Visitor | public |
| Candidate (before an accepted offer) | public, candidate |
| Candidate who accepted an offer (Hired, Onboarding) | public, candidate, employee |
| Employee | public, employee |
| Recruiter, manager, admin | public, employee, staff |
| HR | public, candidate, employee, staff, hr |
"""

import hashlib
import math
import re
from collections import Counter
from decimal import Decimal

from django.conf import settings
from django.db import connection, transaction

from .models import AccessLabel as A
from .models import KnowledgeChunk, SourceType

CHUNK_CHARS = 900
RELATED = "\n\nRelated words: "  # handbook keywords help ranking; never quoted in answers
WORD_RE = re.compile(r"[a-z0-9]+")
STOP = set(
    "a an the and or of to in on for at by with is are was be it this that as from your you our we can do "
    "does how what when where who which i my me".split()
)


def allowed_labels(user) -> list[str]:
    if user is None or not getattr(user, "is_authenticated", False):
        return [A.PUBLIC]
    role = user.role
    if role == "hr":
        return [A.PUBLIC, A.CANDIDATE, A.EMPLOYEE, A.STAFF, A.HR]
    if role in ("recruiter", "manager", "admin"):
        return [A.PUBLIC, A.EMPLOYEE, A.STAFF]
    if role == "employee":
        return [A.PUBLIC, A.EMPLOYEE]
    if user.lifecycle_status in ("hired", "onboarding"):
        return [A.PUBLIC, A.CANDIDATE, A.EMPLOYEE]
    return [A.PUBLIC, A.CANDIDATE]


# ---------------------------------------------------------------- sources
def _chunks(text: str) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n(?=- )", text) if p.strip()]
    out, current = [], ""
    for para in paragraphs:
        if current and len(current) + len(para) + 2 > CHUNK_CHARS:
            out.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
        while len(current) > CHUNK_CHARS * 1.5:
            out.append(current[:CHUNK_CHARS])
            current = current[CHUNK_CHARS:]
    if current:
        out.append(current)
    return out or [text[:CHUNK_CHARS]]


def _documents():
    """(source_type, source_id, title, text, link, label) for everything searchable."""
    from hira.models import KnowledgeEntry
    from hr.models import HandbookSection, LeaveType, WorkPolicy
    from jobs.models import Job

    for job in Job.objects.public().select_related("department", "location"):
        parts = [
            job.title,
            f"{job.department.name}, {job.location.name}, {job.get_work_mode_display()}.",
            job.description,
            "Responsibilities: " + "; ".join(job.responsibilities or []),
            "Qualifications: " + "; ".join(job.required_qualifications or []),
        ]
        yield (
            SourceType.JOB,
            str(job.id),
            job.title,
            "\n\n".join(p for p in parts if p),
            f"/jobs/{job.slug}",
            A.PUBLIC,
        )
    from org.models import Company

    for company in Company.objects.filter(jobs__status="open").distinct():
        steps = "; ".join(f"{p.get('step', '')}: {p.get('detail', '')}" for p in company.hiring_process or [])
        parts = [
            company.name + (f": {company.tagline}" if company.tagline else ""),
            company.about,
            f"Culture: {company.culture}" if company.culture else "",
            "Benefits: " + "; ".join(company.benefits or []) if company.benefits else "",
            f"Hiring process: {steps}" if steps else "",
        ]
        yield (
            SourceType.COMPANY,
            str(company.id),
            f"About {company.name}",
            "\n\n".join(p for p in parts if p),
            "/jobs",
            A.PUBLIC,
        )
    for entry in KnowledgeEntry.objects.filter(active=True):
        yield (
            SourceType.FAQ,
            entry.key,
            entry.question,
            f"{entry.question}\n\n{entry.answer}",
            entry.link,
            A.PUBLIC,
        )
    for section in HandbookSection.objects.all():
        yield (
            SourceType.HANDBOOK,
            section.slug,
            f"{section.chapter} › {section.title}" if section.chapter else section.title,
            section.body + (f"{RELATED}{section.keywords}" if section.keywords else ""),
            f"/hr/policies#{section.slug}",
            A.HR if section.audience == "hr" else A.EMPLOYEE,
        )
    for lt in LeaveType.objects.filter(active=True).select_related("location"):
        lines = [
            f"{lt.name} at {lt.location.name}: {lt.yearly_quota} days a year"
            + (", credited monthly" if lt.monthly_accrual else ", credited yearly")
            + ("" if not lt.unpaid else ", unpaid")
            + ".",
            f"Minimum notice: {lt.min_notice_days} days. Backdating: up to {lt.backdate_days} days.",
            f"Half days {'allowed' if lt.half_day_allowed else 'not allowed'}. "
            f"Sandwich rule {'on' if lt.sandwich_rule else 'off'}. Carry forward up "
            f"to {lt.carry_forward_cap} days.",
        ]
        if lt.max_consecutive_days:
            lines.append(f"At most {lt.max_consecutive_days} days in one request.")
        if lt.document_after_days:
            lines.append(f"A document is needed after {lt.document_after_days} days.")
        yield (
            SourceType.POLICY,
            f"leave-{lt.id}",
            f"{lt.name} ({lt.location.name})",
            " ".join(lines),
            "/hr/policies",
            A.EMPLOYEE,
        )
    for wp in WorkPolicy.objects.select_related("location"):
        yield (
            SourceType.POLICY,
            f"shift-{wp.location_id}",
            f"Working hours ({wp.location.name})",
            f"General shift at {wp.location.name}: {wp.shift_start:%H:%M} to {wp.shift_end:%H:%M}, "
            f"{wp.late_grace_minutes} minutes grace for late check-in.",
            "/hr/policies",
            A.EMPLOYEE,
        )
        yield (
            SourceType.POLICY,
            f"approvals-{wp.location_id}",
            f"Leave approvals and escalation ({wp.location.name})",
            f"Leave longer than {wp.hr_approval_over_days} days also needs HR approval at "
            f"{wp.location.name}. Requests waiting more than {wp.escalate_after_hours} hours escalate "
            f"one level up. Clash warnings start when fewer than {wp.min_team_available_pct} percent of a "
            "team would be available.",
            "/hr/settings",
            A.HR,
        )
    from payroll.models import PayPolicy

    for pp in PayPolicy.objects.select_related("location"):
        yield (
            SourceType.POLICY,
            f"payroll-{pp.location_id}",
            f"Payroll rules ({pp.location.name})",
            f"Payroll at {pp.location.name} uses {pp.working_days_per_month} working days a month and "
            f"{pp.hours_per_day} hours a day. Overtime is {'on' if pp.overtime_enabled else 'off'}.",
            "/payroll",
            A.STAFF,
        )
    from growth.graph import learning_links

    for slug, link in learning_links().items():
        yield (
            SourceType.LEARNING,
            slug,
            link.get("title", slug),
            f"Learning resource for {slug.replace('-', ' ')}: {link.get('title', '')}.",
            link.get("url", ""),
            A.PUBLIC,
        )


def reindex(*, source: str | None = None, embed: bool = True) -> dict:
    """Insert or update every chunk; drop chunks whose source is gone. Embeddings only for changed chunks,
    and only when embeddings are switched on (else keyword search uses the text alone)."""
    from .control import get_settings

    seen, created, updated = set(), 0, 0
    with transaction.atomic():
        for source_type, source_id, title, text, link, label in _documents():
            if source and source_type != source:
                continue
            for index, chunk in enumerate(_chunks(text)):
                key = (source_type, source_id, index)
                seen.add(key)
                checksum = hashlib.sha256(f"{label}|{title}|{chunk}".encode()).hexdigest()
                row = KnowledgeChunk.objects.filter(
                    source_type=source_type, source_id=source_id, chunk_index=index
                ).first()
                if row is None:
                    KnowledgeChunk.objects.create(
                        source_type=source_type,
                        source_id=source_id,
                        chunk_index=index,
                        title=title[:200],
                        text=chunk,
                        link=link[:200],
                        access_label=label,
                        checksum=checksum,
                    )
                    created += 1
                elif row.checksum != checksum:
                    row.title, row.text, row.link, row.access_label = title[:200], chunk, link[:200], label
                    row.checksum, row.version = checksum, row.version + 1
                    row.embedding, row.embedding_model = None, ""
                    row.save()
                    updated += 1
        stale = (
            KnowledgeChunk.objects.all() if not source else KnowledgeChunk.objects.filter(source_type=source)
        )
        removed = 0
        for row in stale.only("id", "source_type", "source_id", "chunk_index"):
            if (row.source_type, row.source_id, row.chunk_index) not in seen:
                row.delete()
                removed += 1
    embedded = 0
    if embed and get_settings().embeddings_enabled:
        embedded = embed_missing()
    return {"created": created, "updated": updated, "removed": removed, "embedded": embedded}


def embed_missing(batch: int = 32) -> int:
    from .providers import embed_model, embed_provider

    model = embed_model()
    provider = embed_provider()
    rows = list(KnowledgeChunk.objects.exclude(embedding_model=model).order_by("source_type", "source_id"))
    done = 0
    for start in range(0, len(rows), batch):
        part = rows[start : start + batch]
        vectors = provider.embed([f"{r.title}\n{r.text}" for r in part], model=model, timeout=60)
        for row, vector in zip(part, vectors, strict=True):
            row.embedding, row.embedding_model = vector, model
            row.save(update_fields=["embedding", "embedding_model"])
            done += 1
    return done


# ---------------------------------------------------------------- search
def _tokens(text: str) -> list[str]:
    return [w for w in WORD_RE.findall(text.lower()) if w not in STOP]


def bm25(
    query: str, rows: list[KnowledgeChunk], k1: float = 1.4, b: float = 0.75
) -> list[tuple[float, KnowledgeChunk]]:
    q = _tokens(query)
    if not q or not rows:
        return []
    docs = [_tokens(f"{r.title} {r.title} {r.text}") for r in rows]
    avg = sum(len(d) for d in docs) / len(docs) or 1
    df = Counter(w for d in docs for w in set(d))
    n = len(docs)
    scored = []
    for row, doc in zip(rows, docs, strict=True):
        tf = Counter(doc)
        score = 0.0
        for w in q:
            if not tf[w]:
                continue
            idf = math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5))
            score += idf * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(doc) / avg))
        if score > 0:
            scored.append((score, row))
    return sorted(scored, key=lambda pair: (-pair[0], pair[1].title))


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _vector_rank(query: str, labels: list[str], limit: int) -> list[tuple[float, KnowledgeChunk]] | None:
    from .control import get_settings
    from .fields import to_text
    from .providers import embed_model, embed_provider

    if not get_settings().embeddings_enabled:
        return None
    model = embed_model()
    base = KnowledgeChunk.objects.filter(access_label__in=labels, embedding_model=model)
    if not base.exists():
        return None
    vector = embed_provider().embed([query], model=model, timeout=15)[0]
    if connection.vendor == "postgresql":
        ids = list(
            base.extra(  # noqa: S610 - the only parameter is our own vector text
                select={"distance": "embedding <=> %s::vector"},
                select_params=[to_text(vector)],
                order_by=["distance"],
            ).values_list("id", "distance")[:limit]
        )
        rows = {r.id: r for r in KnowledgeChunk.objects.filter(id__in=[i for i, _ in ids])}
        return [(1 - float(d), rows[i]) for i, d in ids if i in rows]
    scored = [(_cosine(vector, r.embedding or []), r) for r in base]
    return sorted(scored, key=lambda pair: -pair[0])[:limit]


def search(user, query: str, *, limit: int = 4) -> list[dict]:
    """Chunks the caller may read, best first. Labels are filtered before ranking (see module doc)."""
    labels = allowed_labels(user)
    ranked = None
    try:
        ranked = _vector_rank(query, labels, limit)
    except Exception:  # noqa: BLE001 - embeddings unavailable: keyword search below
        ranked = None
    mode = "vector"
    if not ranked:
        mode = "keyword"
        rows = list(KnowledgeChunk.objects.filter(access_label__in=labels))
        ranked = bm25(query, rows)[:limit]
    return [
        {
            "title": row.title,
            "text": row.text[:600],
            "source_type": row.source_type,
            "link": row.link,
            "access_label": row.access_label,
            "score": round(float(score), 3) if isinstance(score, float | int | Decimal) else 0.0,
            "mode": mode,
        }
        for score, row in ranked
    ]


# Words that say nothing about the topic: a question made only of these is not "covered" by a hit.
GENERIC = set(
    "policy policies rule rules handbook company office please tell about explain know want need any there "
    "kya hai hain ka ki ke batao bataiye mujhe hamara our rule process get allowed allow can could would "
    "should much many long often also say says said mean means describe details detail info information "
    "regarding related".split()
)


def _stem(word: str) -> str:
    """A tiny stemmer: confirming, confirmed, confirms -> confirm; grievances -> grievanc(e)."""
    for suffix in ("ing", "ed", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            word = word[: -len(suffix)]
            break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    if len(word) > 4 and word.endswith("i"):
        word = word[:-1] + "y"
    return word


def expand_query(query: str) -> str:
    """The question plus its normalised form (typos and Hinglish mapped by the HR assistant's vocabulary)."""
    from hr.assistant import normalise

    text, _ = normalise(query or "")
    return query if text == (query or "").lower() else f"{query} {text}"


def _topic_words(text: str) -> set[str]:
    words = {w for w in WORD_RE.findall((text or "").lower()) if w not in STOP and w not in GENERIC}
    return {_stem(w) for w in words if len(w) > 2}


def covers(query: str, hit: dict) -> bool:
    """Prompt 10: does this hit really answer the question? At least two of the question's topic words
    (or all of them, if it has fewer) must appear in the hit, in the question as typed or in its normalised
    form (typos, Hinglish). Otherwise HIRA says the handbook does not cover it, instead of quoting the
    nearest paragraph."""
    from hr.assistant import normalise

    have = _topic_words(hit["title"] + " " + hit["text"])
    for words in (_topic_words(query), _topic_words(normalise(query or "")[0])):
        if not words or len(words & have) >= min(2, len(words)):
            return True
    return False


def ensure_label_allowed(user, chunk: KnowledgeChunk) -> bool:
    return chunk.access_label in allowed_labels(user)


def settings_snapshot() -> dict:
    return {"embed_provider": settings.AI_EMBED_PROVIDER}
