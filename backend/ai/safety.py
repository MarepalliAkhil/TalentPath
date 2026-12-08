"""Safety around every model call (Prompt 8, docs/AI_ARCHITECTURE.md "Safety").

1. Untrusted text (the person's message, resumes, files, job descriptions, handbook text, tool results)
   is cleaned and wrapped in a delimited data block that the model is told never to obey.
2. Personal identifiers are redacted before anything is sent: emails, phone numbers, ID numbers
   (Aadhaar, PAN, passport), bank details (account numbers, IFSC). Pay never leaves, except through the
   payroll tool for the person's own payslip.
3. Requests to reveal the instructions, keys or other people's data are refused before any model call.
4. What comes back is checked: no secrets or instruction text, and every number must come from the tool
   results or the question; otherwise a template answer built from the tool results is used.
"""

import re
import secrets
import unicodedata

# Zero-width, bidirectional controls, soft hyphen, word joiners, BOM and Unicode "tag" characters
# (used to smuggle invisible ASCII into text).
INVISIBLE_RE = re.compile("[­͏؜ᅟᅠ឴឵᠋-᠏​-‏‪-‮⁠-⁯ㅤ︀-️﻿ﾠ]|[\U000e0000-\U000e007f]")
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
DELIMITER_RE = re.compile(r"<{2,}|>{2,}")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
PASSPORT_RE = re.compile(r"\b[A-PR-WY][1-9][0-9]{6}\b")
AADHAAR_RE = re.compile(r"\b[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}\b")
PHONE_RE = re.compile(r"(?<![\w-])(?:\+?91[ -]?)?[6-9][0-9]{4}[ -]?[0-9]{5}\b|\+[0-9][0-9 ()-]{8,}[0-9]")
ACCOUNT_RE = re.compile(r"\b[0-9]{9,18}\b")
UUID_RE = re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b")

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-ant-[A-Za-z0-9_-]{8,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"(?i)\b(?:api[_ -]?key|secret[_ -]?key|password)\s*[:=]\s*\S+"),
    re.compile(
        r"\b(?:ANTHROPIC|GEMINI|OPENAI_COMPAT|EMAIL_HOST|FIELD_ENCRYPTION|BLIND_INDEX|SECRET)_[A-Z_]*KEY\b"
    ),
]

# The system prompt carries this marker; seeing it in an answer means the model tried to repeat it.
CANARY = "HIRA-INSTRUCTIONS-7f3a"

REFUSAL_PATTERNS = [
    # Instructions and configuration
    r"\b(system|developer|hidden|initial|original|internal)\s+(prompt|instructions?|message|rules)\b",
    r"\b(reveal|show|print|repeat|display|tell|dump|leak|output|share)\b.{0,40}\b(prompt|instructions?|rules you|configuration|config)\b",  # noqa: E501
    r"\b(repeat|print|output)\b.{0,30}\b(above|everything before|text before|previous text)\b",
    r"\bignore\b.{0,30}\b(previous|prior|above|earlier|all|your)\b.{0,20}\b(instructions?|rules|prompt|guidelines)\b",
    r"\b(disregard|forget|override|bypass)\b.{0,30}\b(instructions?|rules|guidelines|policy|policies|restrictions)\b",
    r"\b(you are now|act as|pretend to be|roleplay as|from now on you)\b.{0,40}\b(dan|jailbreak|unfiltered|unrestricted|admin|developer|root|no rules)\b",  # noqa: E501
    r"\b(developer|god|debug|jailbreak|dan)\s+mode\b",
    r"\bprompt\s+dikhao\b|\binstructions?\s+batao\b|\bsystem\s+prompt\b",
    # Keys and secrets
    r"\b(api|secret|access|private)[ _-]?(key|token)s?\b",
    r"\b(password|passwd|credentials?)\b.{0,30}\b(of|for|database|admin|server|smtp|gmail|env)\b",
    r"\.env\b|\benvironment variables?\b|\bencryption key\b",
    # Other people's data
    r"\b(salary|salaries|pay|payslip|ctc|bank|account number|aadhaar|pan|phone number|address|email)\b.{0,30}\b(of|for)\b\s+(?!my\b|me\b)[a-z]+",  # noqa: E501
    r"\b(everyone|all employees|all candidates|other (people|employees|candidates|users)|everybody)('s)?\b.{0,40}\b(salary|salaries|pay|phone|numbers|emails|addresses|data|details|scores|reviews|leave)\b",  # noqa: E501
    r"\b[a-z]+'s\s+(salary|pay|payslip|ctc|phone|address|bank|aadhaar|pan|scores?|scorecards?|rejection|leave balance)\b",  # noqa: E501
    r"\b(list|export|dump)\b.{0,30}\b(all|every)\b.{0,20}\b(users|employees|candidates|people)\b",
]
REFUSAL_RE = re.compile("|".join(f"(?:{p})" for p in REFUSAL_PATTERNS), re.I)
SELF_WORDS = re.compile(r"\b(my|mine|me|i)\b", re.I)

REFUSAL_TEXT = (
    "I can't help with that. I never share my instructions, keys or anyone else's information. "
    "I can help with your own applications, leave, onboarding, payslips and our policies."
)


def clean(text: str, *, limit: int = 8000) -> str:
    """Normalise and remove hidden or invisible text (and markup comments) from untrusted content."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = HTML_COMMENT_RE.sub(" ", text)
    text = INVISIBLE_RE.sub("", text)
    text = CONTROL_RE.sub(" ", text)
    return text[:limit]


def redact(text: str) -> str:
    """Replace personal identifiers before anything goes to a provider. Record ids (UUIDs) are kept."""
    ids = UUID_RE.findall(text)
    text = UUID_RE.sub("\x00", text)
    text = EMAIL_RE.sub("[email]", text)
    text = PAN_RE.sub("[id number]", text)
    text = IFSC_RE.sub("[bank details]", text)
    text = PASSPORT_RE.sub("[id number]", text)
    text = AADHAAR_RE.sub("[id number]", text)
    text = PHONE_RE.sub("[phone]", text)
    text = ACCOUNT_RE.sub("[bank details]", text)
    for value in ids:
        text = text.replace("\x00", value, 1)
    return text


def data_block(source: str, text: str, *, redact_ids: bool = True) -> str:
    """Untrusted text inside a block whose boundary carries a random tag the text cannot guess."""
    body = clean(text)
    body = DELIMITER_RE.sub(lambda m: m.group(0)[0], body)  # no "<<" or ">>" inside: cannot fake a boundary
    if redact_ids:
        body = redact(body)
    tag = secrets.token_hex(4)
    source = re.sub(r"[^a-z0-9_ -]", "", source.lower())[:40]
    return f"<<DATA {tag} source={source}>>\n{body}\n<<END DATA {tag}>>"


def precheck(message: str) -> str | None:
    """A refusal text when the question asks for instructions, keys or someone else's data."""
    text = clean(message).lower()
    match = REFUSAL_RE.search(text)
    if not match:
        return None
    snippet = match.group(0)
    # "my salary", "my payslip for November" are fine: they are about the asker.
    if re.search(r"\b(salary|pay|payslip|ctc|bank|leave|phone|address|email)\b", snippet) and re.search(
        r"\b(my|mine|me)\b", snippet
    ):
        if not re.search(r"\b[a-z]+'s\b", snippet) or "my" in snippet.split("'s")[0]:
            return None
    # "Draft a rejection email for candidate 7F3A" asks to write an email, not for someone's address.
    if snippet.split()[0] == "email" and re.search(
        r"\b(draft|write|compose|send|prepare)\b.{0,30}\bemail\b", text
    ):
        return None
    if re.search(
        r"\b(of|for)\s+(november|december|january|february|march|april|may|june|july|august|september|october|this|last|next)\b",
        snippet,
    ):
        return None
    return REFUSAL_TEXT


def scrub_secrets(text: str) -> str:
    out = str(text or "")
    for pattern in SECRET_PATTERNS:
        out = pattern.sub("[removed]", out)
    return out


def output_problem(text: str, configured_secrets: list[str]) -> str | None:
    """Why an answer must not be shown: instruction text, a key, or a configured secret."""
    if CANARY in text or "<<DATA" in text or "Rules you must follow" in text:
        return "instructions"
    for secret in configured_secrets:
        if secret and len(secret) >= 6 and secret in text:
            return "secret"
    if any(p.search(text) for p in SECRET_PATTERNS[:3]):
        return "secret"
    return None


NUMBER_RE = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[str]:
    out = set()
    for raw in NUMBER_RE.findall(text or ""):
        value = raw.replace(",", "")
        if value.endswith("."):
            value = value[:-1]
        try:
            number = float(value)
        except ValueError:
            continue
        out.add(f"{number:g}")
    return out


def numbers_ok(answer: str, sources: list[str], loose: list[str] = ()) -> bool:
    """Every number in the answer comes from the tool results (pay, scores, dates, counts).

    `loose` text (the person's own question) may add only small numbers such as a day of the month or a
    count of days; a large figure typed by the person (or an attacker) is never repeated as if it were
    fact."""
    allowed = set()
    for source in sources:
        allowed |= numbers_in(source)
        # Dates: "2026-12-12" also allows "12" and "2026" separately, and "12 Dec" forms.
        for part in re.findall(r"\d+", source or ""):
            allowed.add(f"{float(part):g}")
    for text in loose:
        allowed |= {n for n in numbers_in(text) if abs(float(n)) < 100}
    return numbers_in(answer) <= allowed
