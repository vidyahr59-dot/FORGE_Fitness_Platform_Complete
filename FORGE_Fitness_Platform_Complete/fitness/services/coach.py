"""Rule-based digital coach. Reads real behaviour, emits varied contextual messages (no AI API)."""
import datetime
import hashlib
from django.utils import timezone
from ..models import CoachRecommendation, WorkoutSession, DailyLog, MealLog, BodyMeasurement, PersonalRecord, WeeklyAssessment
from . import gamification, nutrition_engine

VARIANTS = {
    "welcome": ["Welcome, {n}. Your plan is ready - start with whichever session is up next and learn the movements first.",
                "Day one, {n}. Technique over weight this week; consistency is what compounds."],
    "missed": ["You've had {d} days without a session. No guilt - a short 20-minute workout today restarts the habit.",
               "It's been {d} days since your last workout. Pick the easiest session in your plan and just begin."],
    "hydration": ["You're at {w} ml of {t} ml water. Have a glass now and one with your next meal.",
                  "Hydration is behind today ({w}/{t} ml). Keep a bottle at your desk and sip regularly."],
    "sleep": ["You slept about {h} h last night. Keep today's effort moderate and aim for an earlier night.",
              "Short sleep ({h} h) slows recovery. Prioritise protein, water and a calm evening routine."],
    "streak": ["{s} workouts in a row! Remember a rest day is part of the plan, not a break in it.",
               "A {s}-day streak - great consistency. Protect it with good sleep and food."],
    "pr": ["New personal record recently - your strength is trending up. Keep the same form standards as loads climb.",
           "You just set a PR. Let it settle: repeat the weight next session before jumping again."],
    "protein": ["Protein is at {p} g of {t} g today. A paneer, egg, dal or whey-style serving would close the gap.",
                "You still need ~{r} g protein today. Add a high-protein snack or make dinner protein-forward."],
    "stagnation": ["Your weight has barely moved in 2+ weeks. Check logging accuracy and portion sizes before changing anything big.",
                   "Progress has plateaued - that's normal. Your next weekly assessment will adjust the plan using this data."],
    "workout_today": ["Today is {name}. Estimated {m} minutes - warm up properly and log each set.",
                      "{name} is on the menu. Aim to beat last time by one rep or a small load increase."],
    "log_meals": ["No meals logged yet today. Log your next meal - it takes 10 seconds and makes your weekly score accurate."],
    "weighin": ["It has been a while since your last weigh-in. Weigh at the same time (morning) for a clean trend."],
    "assessment": ["It's time for your weekly assessment - it turns this week's results into next week's plan."],
    "rest": ["Rest day. Light walking, mobility and good food are the work today."],
    "complete": ["Everything for today is done. Rest, eat well and sleep - that's when you adapt."],
}


def _pick(kind, **kw):
    v = VARIANTS[kind]
    idx = int(hashlib.md5(f"{kind}{timezone.localdate()}".encode()).hexdigest(), 16) % len(v)
    return v[idx].format(**kw)


def refresh(user):
    """Create today's recommendations from real data. A kind is not repeated twice on the same day."""
    today = timezone.localdate()
    p = user.profile
    cands = []  # (priority, kind, message, label, url)
    sessions = WorkoutSession.objects.filter(user=user, status="done")
    last = sessions.first()
    daily = DailyLog.objects.filter(user=user, date=today).first()
    if not sessions.exists():
        cands.append((3, "welcome", _pick("welcome", n=p.display_name), "Start workout", "workout_today"))
    elif last and (today - last.date).days >= 4:
        cands.append((1, "missed", _pick("missed", d=(today - last.date).days), "Restart now", "workout_today"))
    if daily and daily.sleep_hours and daily.sleep_hours < 6:
        cands.append((1, "sleep", _pick("sleep", h=daily.sleep_hours), "Log recovery", "track"))
    water = daily.water_ml if daily else 0
    if timezone.localtime().hour >= 14 and water < p.water_target_ml * 0.5:
        cands.append((2, "hydration", _pick("hydration", w=water, t=p.water_target_ml), "Log water", "track"))
    s = gamification.streak(user)
    if s >= 3:
        cands.append((4, "streak", _pick("streak", s=s), "View achievements", "achievements"))
    recent_pr = PersonalRecord.objects.filter(user=user, kind="weight", date__gte=today - datetime.timedelta(days=3)).exists()
    if recent_pr:
        cands.append((3, "pr", _pick("pr"), "See records", "progress"))
    t = nutrition_engine.logged_totals(user, today)
    if p.protein_g and t["count"] and timezone.localtime().hour >= 17 and t["protein"] < p.protein_g * 0.6:
        cands.append((2, "protein", _pick("protein", p=t["protein"], t=p.protein_g, r=p.protein_g - t["protein"]), "Log meal", "nutrition"))
    if not t["count"] and timezone.localtime().hour >= 12:
        cands.append((3, "log_meals", _pick("log_meals"), "Log meal", "nutrition"))
    ws = list(BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False)[:5])
    if ws and (today - ws[0].date).days >= 10:
        cands.append((4, "weighin", _pick("weighin"), "Log weight", "track"))
    old = [w for w in BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False, date__lte=today - datetime.timedelta(days=14))[:1]]
    if ws and old and abs(ws[0].weight_kg - old[0].weight_kg) < 0.3 and p.recommended_goal in ("fat_loss", "muscle_gain", "lean_bulk"):
        cands.append((2, "stagnation", _pick("stagnation"), "Weekly assessment", "assessment_run"))
    wa = WeeklyAssessment.objects.filter(user=user).first()
    if sessions.exists() and (not wa or (today - wa.end_date).days >= 7):
        cands.append((3, "assessment", _pick("assessment"), "Run assessment", "assessment_run"))
    from . import workout_engine
    plan = user.plans.filter(active=True).first()
    day = workout_engine.todays_day(plan)
    done_today = sessions.filter(date=today).exists()
    if day and not done_today:
        cands.append((2, "workout_today", _pick("workout_today", name=day.name, m=day.estimated_minutes), "Open workout", "workout_today"))
    elif done_today:
        cands.append((5, "complete", _pick("complete"), "", ""))
    elif plan:
        cands.append((6, "rest", _pick("rest"), "", ""))
    existing = set(CoachRecommendation.objects.filter(user=user, date=today).values_list("kind", flat=True))
    for pr, kind, msg, label, url in cands:
        if kind not in existing:
            CoachRecommendation.objects.create(user=user, kind=kind, message=msg, action_label=label, action_url=url, priority=pr)
    return list(CoachRecommendation.objects.filter(user=user, date=today).order_by("priority", "-created_at")[:4])
