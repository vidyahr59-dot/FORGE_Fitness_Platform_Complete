"""Weekly assessment + adaptive planning. Every adaptation is rule-based and recorded as readable text."""
import datetime
from django.utils import timezone
from ..models import (WeeklyAssessment, WorkoutSession, SetLog, DailyLog, MealLog, BodyMeasurement, PersonalRecord)
from . import calculations, gamification, workout_engine, nutrition_engine


def _clamp(x, lo=0, hi=100):
    return int(max(lo, min(hi, round(x))))


def compute(user, end=None):
    p = user.profile
    end = end or timezone.localdate()
    start = end - datetime.timedelta(days=6)
    plan = user.plans.filter(active=True).first()
    planned = plan.days.count() if plan else p.days_per_week
    sessions = list(WorkoutSession.objects.filter(user=user, status="done", date__range=(start, end)))
    workout_score = _clamp(100 * len(sessions) / max(planned, 1))
    prs = PersonalRecord.objects.filter(user=user, kind__in=["weight", "reps"], date__range=(start, end)).count()
    sets = SetLog.objects.filter(session__in=sessions, skipped=False)
    rpes = [s.rpe for s in sets if s.rpe]
    avg_rpe = round(sum(rpes) / len(rpes), 1) if rpes else None
    strength_score = _clamp(55 + 15 * prs + (10 if avg_rpe and 7 <= avg_rpe <= 9 else 0)) if sessions else 0
    days = [start + datetime.timedelta(days=i) for i in range(7)]
    meals = MealLog.objects.filter(user=user, date__range=(start, end))
    logged_days, ok_days, prot_days = 0, 0, 0
    cals = []
    for d in days:
        t = nutrition_engine.logged_totals(user, d)
        if t["count"]:
            logged_days += 1
            cals.append(t["calories"])
            if p.calorie_target and abs(t["calories"] - p.calorie_target) <= p.calorie_target * 0.15:
                ok_days += 1
            if p.protein_g and t["protein"] >= p.protein_g * 0.85:
                prot_days += 1
    nutrition_score = _clamp(50 * logged_days / 7 + 30 * (ok_days / logged_days if logged_days else 0) + 20 * (prot_days / logged_days if logged_days else 0)) if logged_days else 0
    logs = list(DailyLog.objects.filter(user=user, date__range=(start, end)))
    sleeps = [l.sleep_hours for l in logs if l.sleep_hours]
    avg_sleep = round(sum(sleeps) / len(sleeps), 1) if sleeps else None
    avg_water = round(sum(l.water_ml for l in logs) / max(len(logs), 1)) if logs else 0
    avg_steps = round(sum(l.steps for l in logs) / max(len(logs), 1)) if logs else 0
    parts = []
    if sleeps: parts.append(min(avg_sleep / 7.5, 1) * 100)
    if logs: parts.append(min(avg_water / p.water_target_ml, 1) * 100)
    if logs: parts.append(min(avg_steps / p.steps_target, 1) * 100)
    recovery_score = _clamp(sum(parts) / len(parts)) if parts else 0
    active_days = set(s.date for s in sessions) | set(m.date for m in meals) | set(l.date for l in logs if l.water_ml or l.steps)
    consistency_score = _clamp(100 * len(active_days) / 7)
    overall = _clamp(.30 * workout_score + .15 * strength_score + .25 * nutrition_score + .15 * recovery_score + .15 * consistency_score)
    w = list(BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False, date__lte=end)[:20])
    weight_change = None
    if len(w) >= 2:
        recent = w[0]
        older = [m for m in w if (recent.date - m.date).days >= 5]
        if older:
            weight_change = round(recent.weight_kg - older[0].weight_kg, 2)
    return {"start": start, "end": end, "planned": planned, "done": len(sessions), "prs": prs, "avg_rpe": avg_rpe, "scores": {
        "workout": workout_score, "strength": strength_score, "nutrition": nutrition_score, "recovery": recovery_score,
        "consistency": consistency_score, "overall": overall}, "metrics": {
        "workouts_done": len(sessions), "workouts_planned": planned, "meal_days": logged_days, "calorie_ok_days": ok_days,
        "avg_calories": round(sum(cals) / len(cals)) if cals else None, "avg_sleep": avg_sleep, "avg_water_ml": avg_water,
        "avg_steps": avg_steps, "weight_change_kg": weight_change, "prs": prs, "avg_rpe": avg_rpe,
        "total_minutes": round(sum(s.duration_sec for s in sessions) / 60), "total_volume": round(sum(s.total_volume for s in sessions))}}


def feedback(user, r):
    p, m, sc = user.profile, r["metrics"], r["scores"]
    well, improve = [], []
    if sc["workout"] >= 80: well.append(f"You completed {m['workouts_done']} of {m['workouts_planned']} planned workouts.")
    elif sc["workout"] < 60: improve.append(f"Only {m['workouts_done']} of {m['workouts_planned']} planned workouts were completed.")
    if m["prs"]: well.append(f"{m['prs']} new personal record(s) - strength is progressing.")
    if sc["nutrition"] >= 70: well.append("Nutrition tracking and calorie adherence were solid.")
    elif m["meal_days"] < 4: improve.append(f"Meals were logged on only {m['meal_days']} day(s); log more so targets can be tuned.")
    elif m["calorie_ok_days"] < m["meal_days"] / 2: improve.append("Calories were often outside ±15% of your target.")
    if m["avg_sleep"] and m["avg_sleep"] >= 7: well.append(f"Good sleep average ({m['avg_sleep']} h).")
    elif m["avg_sleep"]: improve.append(f"Sleep averaged {m['avg_sleep']} h - recovery limits progress.")
    if m["avg_water_ml"] >= p.water_target_ml * 0.9: well.append("Hydration target mostly met.")
    elif m["avg_water_ml"]: improve.append(f"Water averaged {m['avg_water_ml']} ml vs {p.water_target_ml} ml target.")
    if m["avg_steps"] >= p.steps_target * 0.9: well.append("Daily steps on target.")
    elif m["avg_steps"]: improve.append(f"Steps averaged {m['avg_steps']} vs {p.steps_target} target.")
    if sc["consistency"] >= 80: well.append("Excellent day-to-day consistency.")
    if not well: well.append("You showed up for the assessment - tracking is the first step.")
    if not improve: improve.append("Nothing urgent - keep the same habits and progress gradually.")
    return well, improve


def adapt(user, r):
    """Transparent rules turning last week's real results into next week's plan. Returns readable change list."""
    p, m, sc = user.profile, r["metrics"], r["scores"]
    changes = []
    goal = p.recommended_goal or p.primary_goal
    # --- training volume / intensity ---
    if sc["workout"] >= 85 and (m["avg_rpe"] or 7) <= 8.5 and (m["avg_sleep"] or 7) >= 6.5 and p.volume_mod < 2:
        p.volume_mod += 1
        changes.append("Training volume +1 set on main lifts: you completed nearly every session with manageable effort.")
    elif sc["workout"] < 50 and p.volume_mod > -2:
        p.volume_mod -= 1
        changes.append("Training volume -1 set: you completed under half your sessions, so we lower the barrier to rebuild consistency.")
    if sc["workout"] < 40 and p.days_per_week > 2:
        p.days_per_week -= 1
        changes.append(f"Training frequency reduced to {p.days_per_week} days/week to make the plan realistic.")
    elif sc["workout"] >= 100 and sc["consistency"] >= 85 and p.days_per_week < 5 and p.experience != "beginner":
        p.days_per_week += 1
        changes.append(f"Training frequency increased to {p.days_per_week} days/week: you have been fully consistent.")
    if m["avg_rpe"] and m["avg_rpe"] >= 9.3 and p.intensity_mod > -1:
        p.intensity_mod -= 1
        changes.append("Intensity lowered (longer rests/lighter loads): reported effort was very high (RPE >= 9.3).")
    elif m["avg_rpe"] and m["avg_rpe"] <= 6.5 and m["workouts_done"] and p.intensity_mod < 1:
        p.intensity_mod += 1
        changes.append("Intensity increased: sessions felt easy (RPE <= 6.5). Loads will progress faster.")
    if m["avg_sleep"] and m["avg_sleep"] < 6 and p.volume_mod > -1:
        p.volume_mod -= 1
        changes.append("Volume trimmed because sleep averaged under 6 h - recovery comes first.")
    # --- calories / macros ---
    wc = m["weight_change_kg"]
    if wc is not None and sc["nutrition"] >= 50:
        floor = 1500 if p.gender == "male" else 1200
        if goal == "fat_loss":
            if wc > -0.1 and p.calorie_adjust > -300 and (p.calorie_target - 100) >= floor:
                p.calorie_adjust -= 100
                changes.append("Calories -100 kcal/day: weight is not trending down despite good tracking.")
            elif wc < -1.0 and p.calorie_adjust < 300:
                p.calorie_adjust += 150
                changes.append("Calories +150 kcal/day: weight is dropping faster than the safe ~0.5-1 kg/week pace.")
        elif goal in ("muscle_gain", "lean_bulk"):
            if wc < 0.1 and p.calorie_adjust < 300:
                p.calorie_adjust += 100
                changes.append("Calories +100 kcal/day: weight is not rising enough for your gain goal.")
            elif wc > 0.7 and p.calorie_adjust > -300:
                p.calorie_adjust -= 100
                changes.append("Calories -100 kcal/day: weight is rising faster than lean gain typically allows.")
    elif sc["nutrition"] < 50:
        changes.append("Calories kept unchanged: nutrition logging was too sparse to adjust safely. Log more meals.")
    if sc["nutrition"] >= 75 and m["calorie_ok_days"] >= 5:
        changes.append("Meal plan rotated for variety while keeping your successful calorie/macro structure.")
    if not changes:
        changes.append("No major changes needed. Same structure next week with new exercise variations and load progression.")
    return changes


def run_weekly(user):
    """Compute -> store -> adapt -> generate next-week workout and diet plans. Returns (assessment, fx)."""
    p = user.profile
    r = compute(user)
    plan = user.plans.filter(active=True).first()
    week = plan.week_number if plan else 1
    well, improve = feedback(user, r)
    changes = adapt(user, r)
    # recompute targets with the new calorie adjustment
    est = calculations.full_assessment(p)
    p.calorie_target, p.protein_g, p.carbs_g, p.fat_g = (est["macros"][k] for k in ("calories", "protein_g", "carbs_g", "fat_g"))
    p.save()
    sc = r["scores"]
    focus = ("Rebuild consistency: show up for every planned session, even if shorter." if sc["workout"] < 60 else
             "Nutrition accuracy: log every meal and hit protein." if sc["nutrition"] < 60 else
             "Recovery: prioritise sleep and hydration." if sc["recovery"] < 60 else
             "Progressive overload: add a rep or small weight to your main lifts.")
    a, _ = WeeklyAssessment.objects.update_or_create(user=user, week_number=week, defaults=dict(
        start_date=r["start"], end_date=r["end"], overall=sc["overall"], workout_score=sc["workout"], strength_score=sc["strength"],
        nutrition_score=sc["nutrition"], recovery_score=sc["recovery"], consistency_score=sc["consistency"], metrics=r["metrics"],
        did_well=well, improve=improve, adaptations=changes, next_focus=focus, created_at=timezone.now()))
    new_plan = workout_engine.generate_plan(user, week + 1)
    new_plan.adaptation_notes = changes
    new_plan.save()
    nutrition_engine.generate_diet(user, week + 1)
    fx = gamification.award_xp(user, "assessment", reason="Weekly assessment")
    prev = PersonalRecord.objects.filter(user=user, kind="score").order_by("-value").first()
    if not prev or sc["overall"] > prev.value:
        PersonalRecord.objects.create(user=user, kind="score", value=sc["overall"])
    fx += gamification.check_achievements(user) + gamification.update_challenges(user)
    return a, fx
