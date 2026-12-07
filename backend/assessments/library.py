"""Seeded assignment templates (D-89). Loaded by a data migration so every environment, tests
included, has them. Marks: multiple choice 2, multiple select 3, short answer 4, code 6.

Every answer was worked out by hand; the numbers in the questions are small on purpose.
"""

MCQ, MSQ, SHORT, CODE = "mcq", "msq", "short", "code"


def q(n, kind, section, prompt, *, options=None, answer=None, keywords=None, language="", marks=None):
    default = {MCQ: 2, MSQ: 3, SHORT: 4, CODE: 6}[kind]
    row = {"id": f"q{n}", "kind": kind, "section": section, "prompt": prompt, "marks": marks or default}
    if kind in (MCQ, MSQ):
        row["options"] = options
        row["answer"] = answer
    else:
        row["keywords"] = keywords
        if language:
            row["language"] = language
    return row


TEMPLATES = [
    {
        "slug": "aptitude-basics",
        "name": "Aptitude and reasoning",
        "kind": "aptitude",
        "duration_minutes": 25,
        "description": "Numbers, logic and words: eight questions for any role.",
        "instructions": "Answer every question. Use a notepad for rough work; a calculator is not needed.",
        "questions": [
            q(
                1,
                MCQ,
                "Quantitative",
                "A laptop costs ₹48,000 after a 20% discount. What was the price before the discount?",
                options=["₹57,600", "₹60,000", "₹58,000", "₹52,000"],
                answer=[1],
            ),
            q(
                2,
                MCQ,
                "Quantitative",
                "A train 300 m long passes a pole in 15 seconds. What is its speed?",
                options=["72 km/h", "60 km/h", "80 km/h", "90 km/h"],
                answer=[0],
            ),
            q(
                3,
                MCQ,
                "Quantitative",
                "6 people finish a task in 10 days. How many days do 4 people take at the same rate?",
                options=["12", "18", "15", "20"],
                answer=[2],
            ),
            q(
                4,
                MCQ,
                "Logical",
                "What comes next: 2, 6, 12, 20, 30, …?",
                options=["36", "40", "42", "44"],
                answer=[2],
            ),
            q(
                5,
                MCQ,
                "Logical",
                "All analysts are graduates. Some graduates are engineers. Which statement must be true?",
                options=[
                    "All analysts are engineers",
                    "Some analysts are engineers",
                    "No analyst is an engineer",
                    "None of these must be true",
                ],
                answer=[3],
            ),
            q(
                6,
                MSQ,
                "Verbal",
                "Which words mean the same as 'meticulous'? Choose all that apply.",
                options=["Careful", "Thorough", "Careless", "Precise", "Hasty"],
                answer=[0, 1, 3],
            ),
            q(
                7,
                MCQ,
                "Quantitative",
                "What is the simple interest on ₹20,000 at 8% a year for 3 years?",
                options=["₹6,000", "₹5,200", "₹4,000", "₹4,800"],
                answer=[3],
            ),
            q(
                8,
                SHORT,
                "Logical",
                "In two or three sentences: how would you check a sheet of 500 expense "
                "rows for duplicate entries?",
                keywords=["sort", "duplicate", "filter", "count"],
            ),
        ],
    },
    {
        "slug": "coding-concepts",
        "name": "Coding concepts",
        "kind": "coding",
        "duration_minutes": 30,
        "description": "Complexity, data structures, Python basics, HTTP and Git, plus one small function.",
        "instructions": "Write code in the text box; it is read by a person, not run. Plain Python is fine.",
        "questions": [
            q(
                1,
                MCQ,
                "Algorithms",
                "What is the time complexity of binary search on a sorted list of n items?",
                options=["O(n)", "O(log n)", "O(n log n)", "O(1)"],
                answer=[1],
            ),
            q(
                2,
                MCQ,
                "Python",
                "What does len({1, 2, 2, 3}) return in Python?",
                options=["4", "3", "2", "It raises an error"],
                answer=[1],
            ),
            q(
                3,
                MCQ,
                "Data structures",
                "Which data structure gives first-in, first-out order?",
                options=["Stack", "Heap", "Queue", "Binary tree"],
                answer=[2],
            ),
            q(
                4,
                MSQ,
                "Python",
                "Which of these are immutable in Python? Choose all that apply.",
                options=["tuple", "list", "str", "dict", "frozenset"],
                answer=[0, 2, 4],
            ),
            q(
                5,
                MCQ,
                "Web",
                "Which HTTP status code means 'Not Found'?",
                options=["200", "301", "404", "500"],
                answer=[2],
            ),
            q(
                6,
                MCQ,
                "Tools",
                "Which Git command creates a new branch and switches to it?",
                options=[
                    "git branch -d feature",
                    "git checkout -b feature",
                    "git merge feature",
                    "git push -u feature",
                ],
                answer=[1],
            ),
            q(
                7,
                SHORT,
                "Systems",
                "In two or three sentences: what is the difference between a process and a thread?",
                keywords=["memory", "share", "independent", "lightweight"],
            ),
            q(
                8,
                CODE,
                "Python",
                "Write a Python function is_palindrome(s) that returns True when a string "
                "reads the same forwards and backwards, ignoring upper and lower case.",
                keywords=["def is_palindrome", "lower()", "[::-1]", "return"],
                language="python",
            ),
        ],
    },
    {
        "slug": "sql-data",
        "name": "SQL and data",
        "kind": "sql",
        "duration_minutes": 30,
        "description": "Joins, grouping, NULLs and keys, plus one query to write.",
        "instructions": "Tables: employees(id, name, department_id, salary, joined_on) and "
        "departments(id, name). Write SQL in the text box; it is read by a person, not run.",
        "questions": [
            q(
                1,
                MCQ,
                "Querying",
                "Which clause filters groups after GROUP BY?",
                options=["WHERE", "HAVING", "ORDER BY", "LIMIT"],
                answer=[1],
            ),
            q(
                2,
                MCQ,
                "Joins",
                "Which join returns every row of the left table, even without a match?",
                options=["INNER JOIN", "CROSS JOIN", "LEFT JOIN", "SELF JOIN"],
                answer=[2],
            ),
            q(
                3,
                MSQ,
                "Querying",
                "Which of these are aggregate functions? Choose all that apply.",
                options=["COUNT", "UPPER", "SUM", "AVG", "ROUND"],
                answer=[0, 2, 3],
            ),
            q(
                4,
                MCQ,
                "Querying",
                "What does SELECT COUNT(*) FROM employees WHERE salary IS NULL count?",
                options=[
                    "All rows",
                    "Rows where salary is 0",
                    "Rows with no salary recorded",
                    "Nothing: it is an error",
                ],
                answer=[2],
            ),
            q(
                5,
                MCQ,
                "Design",
                "What does a PRIMARY KEY guarantee?",
                options=[
                    "Values are stored sorted",
                    "Unique, non-null values",
                    "A link to another table",
                    "Faster inserts",
                ],
                answer=[1],
            ),
            q(
                6,
                SHORT,
                "Design",
                "In two or three sentences: what is an index, and what does adding one cost?",
                keywords=["faster", "read", "write", "storage"],
            ),
            q(
                7,
                CODE,
                "Joins",
                "Write a query that lists each department's name with its number of "
                "employees, largest first.",
                keywords=["select", "join", "group by", "count", "order by", "desc"],
                language="sql",
            ),
        ],
    },
    {
        "slug": "frontend-web",
        "name": "Frontend and the web",
        "kind": "domain",
        "duration_minutes": 30,
        "description": "React, HTML, CSS and accessibility, plus one small component.",
        "instructions": "Write code in the text box; it is read by a person, not run.",
        "questions": [
            q(
                1,
                MCQ,
                "React",
                "Which React hook keeps state in a function component?",
                options=["useEffect", "useState", "useMemo", "useLayoutEffect"],
                answer=[1],
            ),
            q(
                2,
                MCQ,
                "HTML",
                "Which element should a clickable action that does not navigate use?",
                options=["<a>", "<div onClick>", "<button>", "<span>"],
                answer=[2],
            ),
            q(
                3,
                MSQ,
                "Accessibility",
                "Which of these help screen-reader users? Choose all that apply.",
                options=[
                    "Alt text on images",
                    "Labels on form fields",
                    "Colour alone to show an error",
                    "A skip link",
                ],
                answer=[0, 1, 3],
            ),
            q(
                4,
                MCQ,
                "CSS",
                "Which CSS property lets a flex container wrap its items onto new lines?",
                options=["flex-grow", "align-items", "flex-wrap", "gap"],
                answer=[2],
            ),
            q(
                5,
                MCQ,
                "React",
                "What does useEffect(fn, []) do?",
                options=[
                    "Runs fn after every render",
                    "Runs fn once, after the first render",
                    "Never runs fn",
                    "Runs fn before the first render",
                ],
                answer=[1],
            ),
            q(
                6,
                SHORT,
                "React",
                "In two or three sentences: why do keys matter when rendering a list in React?",
                keywords=["unique", "stable", "identify", "re-render"],
            ),
            q(
                7,
                CODE,
                "React",
                "Write a React component Counter that shows a number and a button that adds 1.",
                keywords=["usestate", "onclick", "<button", "+1"],
                language="tsx",
            ),
        ],
    },
    {
        "slug": "sales-customer",
        "name": "Sales and customer success",
        "kind": "domain",
        "duration_minutes": 25,
        "description": "Objections, discovery, churn and a short follow-up email.",
        "instructions": "There are no trick questions. Answer as you would with a real customer.",
        "questions": [
            q(
                1,
                MCQ,
                "Selling",
                "A lead says the price is too high. What is the best first step?",
                options=[
                    "Offer the biggest discount at once",
                    "Ask what they are comparing the value with",
                    "End the call politely",
                    "Send the price list again",
                ],
                answer=[1],
            ),
            q(
                2,
                MCQ,
                "Tools",
                "What does CRM stand for?",
                options=[
                    "Customer Revenue Model",
                    "Customer Relationship Management",
                    "Client Record Matrix",
                    "Central Reporting Module",
                ],
                answer=[1],
            ),
            q(
                3,
                MSQ,
                "Selling",
                "Which are good discovery questions? Choose all that apply.",
                options=[
                    "What made you look for a solution now?",
                    "Can you sign today?",
                    "How do you handle this today?",
                    "Who else is involved in the decision?",
                ],
                answer=[0, 2, 3],
            ),
            q(
                4,
                MCQ,
                "Metrics",
                "You start the month with 200 customers and 10 leave during the month. "
                "What is the monthly churn?",
                options=["2%", "5%", "10%", "20%"],
                answer=[1],
            ),
            q(
                5,
                MCQ,
                "Customer success",
                "A customer renews in 30 days and their usage has dropped. What do you do first?",
                options=[
                    "Wait for the renewal date",
                    "Offer a discount straight away",
                    "Reach out to understand why usage dropped",
                    "Escalate to the legal team",
                ],
                answer=[2],
            ),
            q(
                6,
                SHORT,
                "Writing",
                "Write a short follow-up email (3 or 4 sentences) after a demo where the "
                "client asked about pricing.",
                keywords=["thank", "pricing", "next", "demo"],
            ),
        ],
    },
]


def load_templates(apps=None) -> int:
    """Create or update the seeded templates (idempotent). Usable from a migration."""
    if apps is None:
        from .models import AssignmentTemplate
    else:
        AssignmentTemplate = apps.get_model("assessments", "AssignmentTemplate")  # noqa: N806
    for row in TEMPLATES:
        AssignmentTemplate.objects.update_or_create(
            slug=row["slug"], defaults={k: v for k, v in row.items() if k != "slug"}
        )
    return len(TEMPLATES)
