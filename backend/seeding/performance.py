"""Demo goals and reviews (Prompt 11). Fictional; runs once (skipped when the demo team has goals).

The last finished quarter: goals for every direct report of manager@demo.example; one review approved by
HR in the month before last month (so last month's draft payroll shows a performance bonus), one waiting
for HR, the rest with the self-review done. The current quarter: goals only.
"""

from datetime import datetime, time, timedelta

from django.utils import timezone

from accounts.models import User
from hr.models import Employee
from interviews.timeutil import IST, today_ist
from performance import services
from performance.models import Goal, GoalRating, Review, ReviewCycle, ReviewStatus

from . import demo_data as D

GOALS = [
    ("Ship the agreed quarter roadmap items", "Roadmap items released and accepted", "5 items", 50),
    ("Cut reopened tickets after release", "Tickets reopened within 14 days of release", "At most 3", 30),
    ("Run knowledge-sharing sessions", "Sessions held for the team", "2 sessions", 20),
]


def seed_prompt4(now=None) -> dict:
    now = now or timezone.now()
    today = today_ist(now)
    hr = User.objects.filter(email=f"hr@{D.DEMO_DOMAIN}", is_active=True).first()
    manager = User.objects.filter(email=f"manager@{D.DEMO_DOMAIN}").first()
    if hr is None or manager is None:
        return {"skipped": True}
    team = list(Employee.objects.filter(manager__user=manager, user__is_active=True).order_by("code"))
    # Skip only when the demo team already has goals: after `seed --reset` the cycles survive (they are
    # shared) but the demo employees and their goals are new, so they are seeded again.
    if not team or Goal.objects.filter(employee__in=team).exists():
        return {"skipped": True}
    q_start, _ = services.quarter_of(today)
    prev_end = q_start - timedelta(days=1)
    prev_start, _ = services.quarter_of(prev_end)

    def cycle_for(start):
        existing = ReviewCycle.objects.filter(starts_on=start).order_by("created_at").first()
        return existing or services.create_cycle(hr, {"starts_on": start.isoformat()})

    last = cycle_for(prev_start)
    current = cycle_for(q_start)
    goals = 0
    for cycle, progress in ((last, (100, 80, 50)), (current, (30, 10, 0))):
        for emp in team:
            for (title, measure, target, weight), done in zip(GOALS, progress, strict=True):
                Goal.objects.create(
                    employee=emp,
                    cycle=cycle,
                    title=title,
                    measure=measure,
                    target=target,
                    weight=weight,
                    due_on=cycle.ends_on,
                    progress=done,
                    created_by=manager,
                )
                goals += 1
    # Reviews for the last quarter.
    month_before_last = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    month_before_last = (month_before_last - timedelta(days=1)).replace(day=1)
    approved_at = datetime.combine(month_before_last + timedelta(days=9), time(11, 0), tzinfo=IST)
    states = {}
    for i, emp in enumerate(team):
        review = services.review_for(emp, last)
        review.self_review = "I delivered the roadmap items, mentored a new joiner and ran one session."
        review.self_submitted_at = approved_at - timedelta(days=5)
        review.status = ReviewStatus.SELF_DONE
        if i < 2:
            rating = 4 if i == 0 else 3
            for goal in Goal.objects.filter(employee=emp, cycle=last):
                GoalRating.objects.create(review=review, goal=goal, rating=rating, comment="")
            review.overall_rating = rating
            review.manager_comment = "Steady delivery this quarter; the release work landed on time."
            review.manager_by, review.manager_submitted_at = manager, approved_at - timedelta(days=2)
            review.status = ReviewStatus.MANAGER_DONE
            if i == 0:
                review.status = ReviewStatus.APPROVED
                review.approved_by, review.approved_at = hr, approved_at
        review.save()
        states[review.status] = states.get(review.status, 0) + 1
    Review.objects.filter(cycle=current, employee__in=team).update(status=ReviewStatus.NOT_STARTED)
    return {"cycles": 2, "goals": goals, "reviews": states}
