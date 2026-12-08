"""Interview questions and rubrics from a job's required skills and level (Prompt 9).

Deterministic: the same job and round give the same questions. Used by the recruiter's interview kit and
the candidate's practice interview. Practice questions come from here, never from a job's real assignment
or its interviewers' scorecards.
"""

import hashlib

# Key ideas a good answer usually touches, per skill slug. Used as the rubric's "look for" points and to
# give feedback on practice answers. Skills not listed get the generic points.
CONCEPTS = {
    "python": [
        "data structures (list, dict, set)",
        "generators",
        "exceptions",
        "virtual environments",
        "testing",
    ],
    "django": [
        "models and migrations",
        "ORM queries (N+1)",
        "views and URLs",
        "middleware",
        "security (CSRF)",
    ],
    "django-rest-framework": ["serializers", "viewsets", "permissions", "pagination", "throttling"],
    "flask": ["routing", "blueprints", "request context", "extensions", "testing"],
    "fastapi": ["type hints and validation", "async endpoints", "dependency injection", "OpenAPI"],
    "javascript": ["closures", "promises and async/await", "event loop", "scope", "DOM events"],
    "typescript": ["types and interfaces", "generics", "union types", "strict mode", "type narrowing"],
    "react": [
        "components and props",
        "state and hooks",
        "effects and cleanup",
        "keys in lists",
        "rendering performance",
    ],
    "nodejs": ["event loop", "streams", "async error handling", "modules", "npm scripts"],
    "java": ["OOP principles", "collections", "exceptions", "concurrency", "JVM memory"],
    "spring-boot": ["dependency injection", "REST controllers", "JPA", "configuration profiles", "testing"],
    "sql": ["joins", "indexes", "aggregation (GROUP BY)", "transactions", "query plans"],
    "postgresql": ["indexes", "transactions and isolation", "EXPLAIN", "constraints", "JSONB"],
    "mysql": ["indexes", "transactions", "replication", "query optimisation"],
    "mongodb": ["documents and schema design", "indexes", "aggregation pipeline", "consistency"],
    "redis": ["data types", "expiry and caching", "persistence", "pub/sub"],
    "docker": [
        "images and layers",
        "containers vs VMs",
        "Dockerfile best practices",
        "volumes",
        "networking",
    ],
    "kubernetes": ["pods and deployments", "services", "config maps and secrets", "scaling", "health probes"],
    "aws": ["compute (EC2, Lambda)", "storage (S3)", "IAM", "networking (VPC)", "cost awareness"],
    "git": ["branching", "merge vs rebase", "resolving conflicts", "pull requests"],
    "linux": ["file permissions", "processes", "shell scripting", "logs", "networking commands"],
    "cicd": ["pipeline stages", "automated tests", "deployment strategies", "rollbacks"],
    "machine-learning": [
        "train/validation/test split",
        "overfitting",
        "evaluation metrics",
        "feature engineering",
    ],
    "deep-learning": ["neural network layers", "backpropagation", "regularisation", "training on GPUs"],
    "pandas": ["DataFrames", "groupby", "merging", "missing values"],
    "data-analysis": ["cleaning data", "exploratory analysis", "visualisation", "stating assumptions"],
    "statistics": ["distributions", "hypothesis testing", "confidence intervals", "correlation vs causation"],
    "rest-api-design": ["resources and verbs", "status codes", "versioning", "pagination", "idempotency"],
    "system-design": ["requirements", "scaling", "caching", "data storage choices", "trade-offs"],
    "microservices": ["service boundaries", "communication", "data ownership", "observability"],
    "test-automation": ["test pyramid", "flaky tests", "page objects", "CI integration"],
    "manual-testing": ["test cases", "boundary values", "bug reports", "regression"],
    "html": ["semantic elements", "forms", "accessibility"],
    "css": ["box model", "flexbox and grid", "responsive design", "specificity"],
    "web-accessibility": ["semantic HTML", "keyboard navigation", "ARIA", "colour contrast"],
    "communication": ["audience", "clarity", "listening", "follow-up"],
    "stakeholder-management": ["mapping stakeholders", "expectations", "updates", "handling disagreement"],
    "product-management": ["problem discovery", "prioritisation", "metrics", "roadmaps"],
    "talent-acquisition": ["sourcing channels", "structured interviews", "candidate experience", "metrics"],
    "b2b-sales": ["qualification", "discovery", "objection handling", "closing"],
    "digital-marketing": ["channels", "targeting", "measurement", "budget"],
    "financial-analysis": ["financial statements", "ratios", "forecasting", "assumptions"],
}
GENERIC = ["core concepts", "a real example", "trade-offs", "how you would test or check it"]

SENIOR_RANK = 40  # Senior and above get design and leadership angles.

TECH_TEMPLATES = [
    "Explain {skill} to a new teammate: what is it for, and what are its key ideas?",
    "Describe a problem you solved with {skill}. What did you do, and what would you do differently?",
    "What are common mistakes people make with {skill}, and how do you avoid them?",
]
SENIOR_TECH_TEMPLATES = [
    "How would you design a feature that relies heavily on {skill} so it scales and stays maintainable?",
    "How would you review a teammate's {skill} work, and what would you look for first?",
]
HR_QUESTIONS = [
    (
        "Tell me about yourself and why this role interests you.",
        ["relevant experience", "motivation for this role", "concise structure"],
    ),
    (
        "What do you know about the team or company, and why do you want to join?",
        ["research", "specific reasons", "fit with your goals"],
    ),
    (
        "How do you like to receive feedback, and how do you act on it?",
        ["openness", "an example", "what changed"],
    ),
    (
        "Where do you want to grow in the next two years?",
        ["clear goals", "link to the role", "learning plan"],
    ),
    ("How do you balance several deadlines at once?", ["prioritisation", "communication", "an example"]),
    ("What questions do you have for us?", ["thoughtful questions", "interest in the work"]),
]
BEHAVIOURAL_QUESTIONS = [
    (
        "Tell me about a time you disagreed with a teammate. What happened?",
        ["situation", "your action", "result", "what you learned"],
    ),
    (
        "Describe a time you missed a deadline or made a mistake. How did you handle it?",
        ["ownership", "your action", "result", "learning"],
    ),
    (
        "Tell me about a time you learned something new quickly to get a task done.",
        ["situation", "how you learned", "result"],
    ),
    ("Describe a situation where you helped someone else succeed.", ["situation", "your action", "impact"]),
    (
        "Tell me about your proudest piece of work and why.",
        ["what you built", "your role", "result", "why it matters"],
    ),
    (
        "Describe a time you had to work with unclear requirements.",
        ["clarifying questions", "assumptions", "result"],
    ),
    ("Tell me about a time you received critical feedback.", ["situation", "your response", "what changed"]),
    (
        "Describe a time you had to persuade others to change an approach.",
        ["evidence", "listening", "outcome"],
    ),
]


def concepts(slug: str) -> list[str]:
    return CONCEPTS.get(slug, GENERIC)


def _pick(items: list, seed: str, count: int) -> list:
    """A stable selection: the same seed always picks the same items in the same order."""
    ranked = sorted(items, key=lambda item: hashlib.sha256(f"{seed}:{item}".encode()).hexdigest())
    return ranked[:count]


def technical_questions(skills: list[tuple[str, str]], level_rank: int, seed: str, count: int) -> list[dict]:
    """skills: [(slug, name)] in priority order (required first)."""
    templates = TECH_TEMPLATES + (SENIOR_TECH_TEMPLATES if level_rank >= SENIOR_RANK else [])
    out = []
    pool = skills or [("", "your main technical skill")]
    i = 0
    while len(out) < count and i < count * 4:
        slug, name = pool[i % len(pool)]
        template = _pick(templates, f"{seed}:{slug}:{i // len(pool)}", len(templates))[0]
        text = template.format(skill=name)
        if text not in {q["text"] for q in out}:
            out.append({"text": text, "skill": name, "look_for": concepts(slug)})
        i += 1
    return out


def questions_for(round_type: str, skills: list[tuple[str, str]], level_rank: int, seed: str) -> list[dict]:
    """5 to 8 questions. round_type: technical | hr | behavioural."""
    count = max(5, min(8, len(skills) + 3))
    if round_type == "technical":
        return technical_questions(skills, level_rank, seed, count)
    bank = HR_QUESTIONS if round_type == "hr" else BEHAVIOURAL_QUESTIONS
    count = min(count, len(bank))
    picked = _pick(bank, seed, count)
    return [{"text": text, "skill": "", "look_for": points} for text, points in picked]


def rubric_for(round_type: str, skills: list[tuple[str, str]]) -> list[dict]:
    """Scoring rubric (1 to 5) tied to the job's required skills."""
    if round_type == "technical":
        rows = [
            {
                "criterion": f"{name}: depth",
                "look_for": concepts(slug)[:4],
                "levels": {
                    "1": f"Cannot explain the basics of {name}.",
                    "3": f"Explains the main ideas of {name} with a simple example.",
                    "5": f"Explains {name} clearly, with trade-offs and a real example of their own.",
                },
            }
            for slug, name in skills[:5]
        ]
        rows.append(
            {
                "criterion": "Problem solving",
                "look_for": ["asks clarifying questions", "breaks the problem down", "checks the result"],
                "levels": {
                    "1": "Jumps to an answer.",
                    "3": "Reaches a working approach.",
                    "5": "Compares approaches and tests the result.",
                },
            }
        )
        return rows
    return [
        {
            "criterion": "Structure (situation, action, result)",
            "look_for": ["situation", "own action", "result"],
            "levels": {
                "1": "No clear example.",
                "3": "An example with some structure.",
                "5": "A specific example with a clear result.",
            },
        },
        {
            "criterion": "Communication",
            "look_for": ["clear", "concise", "answers the question"],
            "levels": {"1": "Hard to follow.", "3": "Clear enough.", "5": "Clear, concise and on point."},
        },
        {
            "criterion": "Ownership and learning",
            "look_for": ["takes responsibility", "reflects", "what changed"],
            "levels": {
                "1": "Blames others.",
                "3": "Some reflection.",
                "5": "Owns it and shows what they learned.",
            },
        },
    ]
