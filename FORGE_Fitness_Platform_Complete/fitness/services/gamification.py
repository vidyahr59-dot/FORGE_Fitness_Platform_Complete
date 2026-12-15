import datetime
from django.db.models import Count
from django.utils import timezone
from ..models import (Achievement, UserAchievement, WorkoutSession, DailyLog, MealLog, PersonalRecord, WeeklyAssessment,
                      UserChallenge, Challenge, SetLog, Profile)

XP = {"workout": 100, "meal": 10, "water": 25, "steps": 25, "assessment": 150, "pr": 75, "weigh_in": 15, "sleep": 15}


def streak(user, today=None):
    today = today or timezone.localdate()
    days = set(WorkoutSession.objects.filter(user=user, status="done").values_list("date", flat=True))
    d = today if today in days else today - datetime.timedelta(days=1)
    n = 0
    while d in days:
        n += 1
        d -= datetime.timedelta(days=1)
    return n


def longest_streak(user):
    days = sorted(set(WorkoutSession.objects.filter(user=user, status="done").values_list("date", flat=True)))
    best = cur = 0
    prev = None
    for d in days:
        cur = cur + 1 if prev and (d - prev).days == 1 else 1
        best = max(best, cur)
        prev = d
    return best


def award_xp(user, key, amount=None, reason=""):
    """Adds XP, returns an fx event list for the UI (xp gain / level up)."""
    amount = amount if amount is not None else XP[key]
    p = Profile.objects.get(user=user)
    before = p.level
    p.xp += amount
    p.save(update_fields=["xp"])
    fx = [{"type": "xp", "amount": amount, "reason": reason or key}]
    if p.level > before:
        fx.append({"type": "levelup", "level": p.level})
    return fx


def _has(user, code):
    return UserAchievement.objects.filter(user=user, achievement__code=code).exists()


def check_achievements(user):
    """Evaluate all achievements; unlock + award XP. Returns fx events."""
    fx = []
    done = WorkoutSession.objects.filter(user=user, status="done")
    n_workouts = done.count()
    s = streak(user)
    water_days = DailyLog.objects.filter(user=user, water_ml__gte=user.profile.water_target_ml).count()
    conds = {
        "first-workout": n_workouts >= 1,
        "first-week": WeeklyAssessment.objects.filter(user=user).exists() or done.filter(
            date__gte=timezone.localdate() - datetime.timedelta(days=7)).count() >= max(user.profile.days_per_week, 1),
        "streak-7": s >= 7 or longest_streak(user) >= 7,
        "personal-record": PersonalRecord.objects.filter(user=user, kind="weight").exists(),
        "hydration-hero": water_days >= 5,
        "consistency-champion": WeeklyAssessment.objects.filter(user=user, consistency_score__gte=80).count() >= 2,
        "goal-milestone": user.goals.filter(milestones__reached=True).exists(),
        "meal-logger": MealLog.objects.filter(user=user).values("date").distinct().count() >= 7,
        "ten-workouts": n_workouts >= 10,
        "step-master": DailyLog.objects.filter(user=user, steps__gte=user.profile.steps_target).count() >= 5,
    }
    for code, ok in conds.items():
        if ok and not _has(user, code):
            ach = Achievement.objects.filter(code=code).first()
            if ach:
                UserAchievement.objects.create(user=user, achievement=ach)
                fx.append({"type": "badge", "name": ach.name, "icon": ach.icon, "desc": ach.description})
                fx += award_xp(user, "x", ach.xp, f"Achievement: {ach.name}")
    return fx


def update_challenges(user):
    fx = []
    prof = user.profile
    for uc in UserChallenge.objects.filter(user=user, completed=False).select_related("challenge"):
        c = uc.challenge
        start, end = uc.start_date, uc.start_date + datetime.timedelta(days=c.days)
        if c.metric == "workouts":
            prog = WorkoutSession.objects.filter(user=user, status="done", date__gte=start, date__lt=end).count()
        elif c.metric == "water_days":
            prog = DailyLog.objects.filter(user=user, date__gte=start, date__lt=end, water_ml__gte=prof.water_target_ml).count()
        elif c.metric == "step_days":
            prog = DailyLog.objects.filter(user=user, date__gte=start, date__lt=end, steps__gte=prof.steps_target).count()
        else:
            prog = MealLog.objects.filter(user=user, date__gte=start, date__lt=end).values("date").distinct().count()
        uc.progress = min(prog, c.target)
        if prog >= c.target:
            uc.completed = True
            fx.append({"type": "badge", "name": c.name, "icon": "🎯", "desc": "Challenge complete!"})
            fx += award_xp(user, "x", c.xp, f"Challenge: {c.name}")
        uc.save()
    return fx


def record_prs(user, session):
    """Detect heaviest lift / most reps per exercise and longest workout."""
    fx = []
    best = {}
    for sl in session.sets.filter(skipped=False):
        b = best.setdefault(sl.exercise_id, {"w": 0, "r": 0})
        b["w"] = max(b["w"], sl.weight_kg)
        b["r"] = max(b["r"], sl.reps)
    for ex_id, b in best.items():
        for kind, val in (("weight", b["w"]), ("reps", b["r"])):
            if val <= 0:
                continue
            prev = PersonalRecord.objects.filter(user=user, kind=kind, exercise_id=ex_id).order_by("-value").first()
            if not prev:
                PersonalRecord.objects.create(user=user, kind=kind, exercise_id=ex_id, value=val)
                continue
            if val > prev.value:
                PersonalRecord.objects.create(user=user, kind=kind, exercise_id=ex_id, value=val)
                if kind == "weight":
                    from ..models import Exercise
                    fx.append({"type": "pr", "exercise": Exercise.objects.get(pk=ex_id).name, "value": f"{val:g} kg"})
                    fx += award_xp(user, "pr", reason="Personal record")
    prev = PersonalRecord.objects.filter(user=user, kind="duration").order_by("-value").first()
    if not prev or session.duration_sec > prev.value:
        PersonalRecord.objects.create(user=user, kind="duration", value=session.duration_sec)
    ls = longest_streak(user)
    prev = PersonalRecord.objects.filter(user=user, kind="streak").order_by("-value").first()
    if ls and (not prev or ls > prev.value):
        PersonalRecord.objects.create(user=user, kind="streak", value=ls)
    return fx


def check_milestones(user):
    from ..models import Milestone, BodyMeasurement
    fx = []
    goal = user.goals.filter(active=True).first()
    last = BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False).first()
    if not goal or not last:
        return fx
    for m in goal.milestones.filter(reached=False):
        if m.target_weight is None:
            continue
        losing = goal.target_weight < goal.start_weight if goal.target_weight and goal.start_weight else False
        if (losing and last.weight_kg <= m.target_weight) or (not losing and goal.target_weight and goal.target_weight != goal.start_weight and last.weight_kg >= m.target_weight):
            m.reached = True
            m.save()
            fx.append({"type": "milestone", "title": m.title})
            fx += award_xp(user, "x", 120, "Milestone reached")
    return fx
