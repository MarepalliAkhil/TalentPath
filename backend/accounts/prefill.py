"""Pre-fill a new candidate's profile from the resume they registered with (D-81).

Deterministic and standard library only: the same extractor as applications finds skills;
simple patterns find a phone number and profile links; the education and experience
sections become editable rows. Nothing here is guessed silently: the candidate reviews
every field on their profile before it is used anywhere.
"""

import json
import re

from matching.extract import split_sections

PHONE_RE = re.compile(r"(?:\+91[\s-]?)?(?:\(?0?\)?[\s-]?)?[6-9]\d{4}[\s-]?\d{5}")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?([a-z0-9.-]+\.[a-z]{2,})(/[^\s,;)]*)?", re.IGNORECASE)
DATE_RANGE_RE = re.compile(
    r"((?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}/\d{4}|\d{4}-\d{2}(?!\d)|\d{4})"
    r"\s*(?:-|–|—|to)\s*"
    r"(present|current|now|till date"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{4}|\d{1,2}/\d{4}"
    r"|\d{4}-\d{2}(?!\d)|\d{4})",
    re.IGNORECASE,
)
SCORE_RE = re.compile(
    r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*10|cgpa|gpa)|(\d{2}(?:\.\d{1,2})?)\s*%", re.IGNORECASE
)
YEAR_RE = re.compile(r"\b(19[89]\d|20[0-4]\d)\b")
INTERN_RE = re.compile(r"\b(intern|internship|trainee|apprentice)\b", re.IGNORECASE)
DEGREE_WORDS = (
    "b.tech",
    "btech",
    "b.e",
    "m.tech",
    "mtech",
    "bsc",
    "b.sc",
    "msc",
    "m.sc",
    "mba",
    "bca",
    "mca",
    "b.com",
    "bcom",
    "bachelor",
    "master",
    "diploma",
    "phd",
    "class xii",
    "class x",
    "12th",
    "10th",
)


def _clean_url(match: re.Match) -> str:
    host, path = match.group(1).lower(), (match.group(2) or "").rstrip(".")
    return f"https://{host}{path}"


def find_links(text: str) -> dict:
    links = {"linkedin_url": "", "github_url": "", "portfolio_url": ""}
    for match in URL_RE.finditer(text or ""):
        url = _clean_url(match)
        host = match.group(1).lower()
        if "@" in text[max(0, match.start() - 1) : match.start()]:
            continue  # part of an email address
        if host.endswith("linkedin.com") and "/in/" in url and not links["linkedin_url"]:
            links["linkedin_url"] = url
        elif host.endswith("github.com") and match.group(2) and not links["github_url"]:
            links["github_url"] = url
        elif (
            not links["portfolio_url"]
            and match.group(2) is not None
            and not host.endswith(("linkedin.com", "github.com"))
            and "." in host
        ):
            links["portfolio_url"] = url
    return links


def find_phone(text: str) -> str:
    match = PHONE_RE.search(text or "")
    if not match:
        return ""
    digits = re.sub(r"\D", "", match.group(0))[-10:]
    return f"+91 {digits[:5]} {digits[5:]}" if len(digits) == 10 else ""


INSTITUTION_RE = re.compile(
    r"\b(universit\w*|college|institute|institution|school|academy|vidyala\w*|polytechnic|iit|nit|iiit|bits|campus)\b",
    re.IGNORECASE,
)
TENTH_RE = re.compile(
    r"\b(10th|x(?:th)?\s*(?:class|std|standard)|class\s*(?:x|10)\b|ssc|s\.s\.c|matric\w*"
    r"|secondary school certificate|cbse\s*(?:x|10)\b|icse|sslc)",
    re.IGNORECASE,
)
TWELFTH_RE = re.compile(
    r"\b(12th|xii(?:th)?|class\s*(?:xii|12)\b|intermediate|hsc|h\.s\.c|puc|pre[-\s]?university"
    r"|senior secondary|higher secondary|junior college|cbse\s*(?:xii|12)\b|isc)\b",
    re.IGNORECASE,
)
DEGREE_RE = re.compile(
    r"\b(b\.?\s?tech|m\.?\s?tech|b\.?\s?e\b|m\.?\s?e\b|b\.?\s?sc|m\.?\s?sc|bca|mca|mba|bba|b\.?\s?com|m\.?\s?com|b\.?\s?a\b|"
    r"m\.?\s?a\b|ph\.?\s?d|bachelor\w*|master\w*|diploma|degree|integrated)",
    re.IGNORECASE,
)
# "CGPA: 8.71", "CGPA 8.7/10", "8.71 CGPA", "8.7/10", "GPA - 3.6"
CGPA_RE = re.compile(
    r"(?:c?gpa|sgpa|cpi)\s*[:\-–]?\s*(\d{1,2}(?:\.\d{1,2})?)(?:\s*/\s*10)?"
    r"|(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*10\b|c?gpa|sgpa|cpi)",
    re.IGNORECASE,
)
PERCENT_RE = re.compile(
    r"(\d{2,3}(?:\.\d{1,2})?)\s*%|(?:percentage|marks|score)\s*[:\-–]?\s*(\d{2}(?:\.\d{1,2})?)", re.IGNORECASE
)
RANGE_RE = re.compile(
    r"\(?\s*(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?(?:19|20)\d{2}\s*"
    r"(?:(?:-|–|—|to)\s*(?:present|current|now|expected|(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+)?"
    r"(?:19|20)\d{2}))?\s*\)?",
    re.IGNORECASE,
)
BRANCHES = [
    (r"\bcse\b|computer science\s*(?:and|&)\s*engineering", "Computer Science and Engineering"),
    (
        r"\bai\s*(?:&|and)?\s*ml\b|\baiml\b|artificial intelligence\s*(?:and|&)\s*machine learning",
        "Artificial Intelligence and Machine Learning",
    ),
    (
        r"artificial intelligence\s*(?:and|&)\s*data science|\bai\s*(?:&|and)\s*ds\b",
        "Artificial Intelligence and Data Science",
    ),
    (r"data science", "Data Science"),
    (r"computer science", "Computer Science"),
    (r"\bece\b|electronics\s*(?:and|&)\s*communication", "Electronics and Communication Engineering"),
    (r"\beee\b|electrical\s*(?:and|&)\s*electronics", "Electrical and Electronics Engineering"),
    (r"information technology|\bb\.?\s?tech\s*\(?it\)?\b|\(it\)", "Information Technology"),
    (r"mechanical", "Mechanical Engineering"),
    (r"\bcivil\b", "Civil Engineering"),
    (r"electronics", "Electronics"),
    (r"electrical", "Electrical Engineering"),
    (r"chemical", "Chemical Engineering"),
    (r"biotech\w*", "Biotechnology"),
    (r"\bmpc\b", "MPC"),
    (r"\bbipc\b", "BiPC"),
    (r"commerce", "Commerce"),
]
CITIES = (
    "Hyderabad",
    "Secunderabad",
    "Vijayawada",
    "Visakhapatnam",
    "Vizag",
    "Guntur",
    "Tirupati",
    "Nellore",
    "Kakinada",
    "Rajahmundry",
    "Kurnool",
    "Anantapur",
    "Eluru",
    "Ongole",
    "Amaravati",
    "Warangal",
    "Karimnagar",
    "Khammam",
    "Nizamabad",
    "Bengaluru",
    "Bangalore",
    "Mysuru",
    "Mysore",
    "Mangaluru",
    "Mangalore",
    "Hubli",
    "Chennai",
    "Coimbatore",
    "Madurai",
    "Trichy",
    "Tiruchirappalli",
    "Salem",
    "Vellore",
    "Kochi",
    "Cochin",
    "Thiruvananthapuram",
    "Trivandrum",
    "Kozhikode",
    "Mumbai",
    "Navi Mumbai",
    "Thane",
    "Pune",
    "Nagpur",
    "Nashik",
    "Aurangabad",
    "Delhi",
    "New Delhi",
    "Noida",
    "Greater Noida",
    "Gurugram",
    "Gurgaon",
    "Faridabad",
    "Ghaziabad",
    "Kolkata",
    "Ahmedabad",
    "Surat",
    "Vadodara",
    "Rajkot",
    "Jaipur",
    "Udaipur",
    "Lucknow",
    "Kanpur",
    "Varanasi",
    "Prayagraj",
    "Agra",
    "Indore",
    "Bhopal",
    "Chandigarh",
    "Mohali",
    "Dehradun",
    "Bhubaneswar",
    "Patna",
    "Ranchi",
    "Raipur",
    "Guwahati",
    "Goa",
    "Panaji",
    "Remote",
)
CITY_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c in sorted(CITIES, key=len, reverse=True)) + r")\b", re.IGNORECASE
)
LOCATION_RE = re.compile(
    r"\b(?:location|address|city|based in|lives in)\s*[:\-–]?\s*([A-Za-z .]{3,40})", re.IGNORECASE
)


def _score(text: str) -> tuple[str, str]:
    """(kind, value): ("cgpa", "8.71") or ("percentage", "94.4") or ("", "")."""
    found = CGPA_RE.search(text)
    if found:
        value = found.group(1) or found.group(2)
        try:
            if float(value) <= 10:
                return "cgpa", value
        except ValueError:
            pass
    found = PERCENT_RE.search(text)
    if found:
        value = found.group(1) or found.group(2)
        try:
            if 30 <= float(value) <= 100:
                return "percentage", value
        except ValueError:
            pass
    return "", ""


def _strip(text: str) -> str:
    """A name or degree without its dates, scores and stray punctuation."""
    text = CGPA_RE.sub(" ", text)
    text = PERCENT_RE.sub(" ", text)
    text = re.sub(r"\b(?:cgpa|gpa|sgpa|percentage|marks|score)\b\s*[:\-–]?", " ", text, flags=re.IGNORECASE)
    text = RANGE_RE.sub(" ", text)
    text = re.sub(r"\b(?:expected|pursuing|present|current)\b", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text)
    text = text.strip(" ,;:|–—-[]?").strip()
    text = re.sub(r"\s+(?:with|from|at|in|of|and)$", "", text, flags=re.IGNORECASE).strip()
    while text.startswith("(") and ")" not in text:
        text = text[1:].strip()
    while text.endswith("(") or (text.count("(") < text.count(")") and text.endswith(")")):
        text = text[:-1].strip()
    if text.count("(") > text.count(")"):
        text += ")"
    return text


def _pieces(line: str) -> list[str]:
    return [
        p.strip()
        for p in re.split(r"\s*[,|•·]\s*|\s+[–—-]\s+|\t|\s{3,}|\s+(?:from|at)\s+(?=[A-Z])", line)
        if p.strip()
    ]


def _branch(text: str) -> str:
    low = text.lower()
    for pattern, label in BRANCHES:
        if re.search(pattern, low):
            return label
    found = re.search(r"\b(?:in|of)\s+([A-Za-z&.\s]{4,60}?)(?:\s*[,(|–—-]|\s+\d|$)", text)
    if found:
        name = found.group(1).strip()
        if name.lower() not in (
            "technology",
            "engineering",
            "science",
            "arts",
            "commerce",
            "computer applications",
        ):
            return name.title() if name.islower() else name
    return ""


def _level(text: str) -> str:
    if TENTH_RE.search(text):
        return "tenth"
    if TWELFTH_RE.search(text):
        return "twelfth"
    return "degree"


def education_entries(lines: list[str]) -> list[dict]:
    """Group the education section into entries (institution, degree, years, score), whatever the layout:
    one line per entry ("B.Tech CSE, KL University, 2023-2027, CGPA 8.7") or several lines per entry
    ("KL University, Vijayawada   2023 - 2027" / "B.Tech in Computer Science   CGPA: 8.71")."""
    entries: list[dict] = []
    current: dict | None = None

    def start() -> dict:
        entry = {"institution": "", "degree": "", "years": [], "score_type": "", "score": "", "text": ""}
        entries.append(entry)
        return entry

    for line in lines:
        clean = line.lstrip("-•*· ").strip()
        if not clean:
            continue
        pieces = _pieces(clean)
        inst_pieces = [p for p in pieces if INSTITUTION_RE.search(p)]
        # "Sri Chaitanya Junior College" is a place, not a qualification: a piece naming an institution
        # counts as a degree only for real degree words ("B.Tech from KL University"), never school words.
        degree_pieces = [
            p
            for p in pieces
            if DEGREE_RE.search(p)
            or ((TENTH_RE.search(p) or TWELFTH_RE.search(p)) and not INSTITUTION_RE.search(p))
        ]
        has_inst, has_degree = bool(inst_pieces), bool(degree_pieces)
        if current is None or (has_inst and current["institution"]) or (has_degree and current["degree"]):
            if current is None or has_inst or has_degree:
                current = start()
        if has_inst and not current["institution"]:
            current["institution"] = _strip(inst_pieces[0])[:120]
        if has_degree and not current["degree"]:
            current["degree"] = _strip(degree_pieces[0])[:120]
        current["years"] += YEAR_RE.findall(clean)
        if not current["score"]:
            kind, value = _score(clean)
            if value:
                current["score_type"], current["score"] = kind, value
        current["text"] += " " + clean
    for entry in entries:
        entry["level"] = _level(entry["degree"] + " " + entry["institution"] + " " + entry["text"])
        entry["branch"] = _branch(entry["degree"] or entry["text"]) if entry["level"] == "degree" else ""
    return [e for e in entries if e["institution"] or e["degree"]]


def education_rows(lines: list[str]) -> list[dict]:
    """Editable profile rows, degrees first (the most relevant for an application), then school."""
    entries = education_entries(lines)
    order = {"degree": 0, "twelfth": 1, "tenth": 2}
    rows = []
    for e in sorted(entries, key=lambda e: order.get(e["level"], 3)):
        rows.append(
            {
                "qualification": e["degree"][:120],
                "college": e["institution"][:120],
                "branch": e["branch"][:120],
                "year": max(e["years"]) if e["years"] else "",
                "score": e["score"],
                "score_type": e["score_type"],
                "level": e["level"],
            }
        )
    return rows[:6]


def school_scores(lines: list[str]) -> dict:
    """10th and 12th class percentages, when the resume gives them as percentages."""
    out = {"tenth_percentage": "", "twelfth_percentage": ""}
    for e in education_entries(lines):
        if e["level"] in ("tenth", "twelfth") and e["score_type"] == "percentage":
            out.setdefault(f"{e['level']}_percentage", "")
            if not out[f"{e['level']}_percentage"]:
                out[f"{e['level']}_percentage"] = e["score"]
    return out


def find_city(text: str) -> str:
    """The city from the resume's header (the lines before the first section), where people put it."""
    header = [line for section, line in split_sections(text or "") if section == "other"][:10]
    for line in header:
        labelled = LOCATION_RE.search(line)
        if labelled:
            found = CITY_RE.search(labelled.group(1))
            if found:
                return _city_name(found.group(1))
    for line in header:
        found = CITY_RE.search(line)
        if found:
            return _city_name(found.group(1))
    return ""


def _city_name(name: str) -> str:
    canonical = {c.lower(): c for c in CITIES}
    return canonical.get(name.lower(), name.title())


def experience_rows(lines: list[str]) -> list[dict]:
    rows: list[dict] = []
    for line in lines:
        dates = DATE_RANGE_RE.search(line)
        if dates:
            # "Engineer, Acme (2022 - present)": drop the bracket left before the dates too.
            head = line[: dates.start()].strip(" ,|–—-([")
            parts = [p.strip() for p in re.split(r",| at | \| ", head) if p.strip()]
            rows.append(
                {
                    "title": parts[0][:120] if parts else head[:120],
                    "company": parts[1][:120] if len(parts) > 1 else "",
                    "start": dates.group(1),
                    "end": dates.group(2),
                    "responsibilities": "",
                }
            )
        elif rows and len(rows[-1]["responsibilities"]) < 600:
            bullet = line.lstrip("-•*· ").strip()
            rows[-1]["responsibilities"] = (rows[-1]["responsibilities"] + "\n" + bullet).strip()
    return rows[:8]


def prefill_from_resume(text: str, skills: list[dict]) -> dict:
    """Profile fields to pre-fill. `skills` are the extractor's [{slug, name, section}]."""
    sections = split_sections(text or "")
    edu = [line for section, line in sections if section == "education"]
    exp = [line for section, line in sections if section == "experience"]
    return {
        "phone": find_phone(text),
        "city": find_city(text),
        **find_links(text),
        "skills": sorted({s["name"] for s in skills})[:60],
        "education": education_rows(edu),
        **school_scores(edu),
        "experience": experience_rows(exp),
    }


def dumps(rows) -> str:
    return json.dumps(rows or [], ensure_ascii=False)


def loads(raw: str) -> list:
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []
