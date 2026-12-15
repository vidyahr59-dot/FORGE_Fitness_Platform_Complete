"""Personalised workout generation + rule-based progressive overload."""
import datetime
import random
from django.db.models import Max
from ..models import Exercise, WorkoutPlan, WorkoutDay, WorkoutExercise, SetLog

LEVEL = {"beginner": 0, "intermediate": 1, "advanced": 2}
TEMPLATES = {
    "push": ("Push", ["chest", "chest", "shoulders", "triceps", "core"]),
    "pull": ("Pull", ["back", "back", "biceps", "shoulders", "core"]),
    "legs": ("Legs", ["quads", "hamstrings", "glutes", "quads", "calves"]),
    "upper": ("Upper Body", ["chest", "back", "shoulders", "biceps", "triceps"]),
    "lower": ("Lower Body", ["quads", "hamstrings", "glutes", "calves", "core"]),
    "full": ("Full Body", ["quads", "chest", "back", "hamstrings", "shoulders", "core"]),
}
SPLITS = {1: ["full"], 2: ["full", "full"], 3: ["full", "full", "full"], 4: ["upper", "lower", "upper", "lower"],
          5: ["push", "pull", "legs", "upper", "lower"], 6: ["push", "pull", "legs", "push", "pull", "legs"],
          7: ["push", "pull", "legs", "upper", "lower", "full"]}
WEEKDAYS = {1: [0], 2: [0, 3], 3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 4, 5], 6: [0, 1, 2, 3, 4, 5], 7: [0, 1, 2, 3, 4, 5]}
SCHEME = {  # sets, reps, rest, note
    "strength": (4, "5", 150, "Heavy: leave 1-2 reps in reserve"),
    "muscle_gain": (3, "8-12", 90, "Controlled tempo, RPE 7-9"),
    "lean_bulk": (3, "8-12", 90, "Controlled tempo, RPE 7-9"),
    "fat_loss": (3, "12-15", 45, "Keep rests short, RPE 7-8"),
    "recomp": (3, "10-12", 75, "Quality reps, RPE 7-8"),
    "maintenance": (3, "10-12", 60, "Moderate effort, RPE 7"),
    "general": (3, "10-12", 60, "Moderate effort, RPE 7"),
}


def available_exercises(profile):
    eq = set(profile.equipment_list) | {"bodyweight"}
    if profile.location == "gym":
        eq |= {"dumbbells", "barbell", "machines", "bands", "kettlebell", "pullup_bar", "bench"}
    qs = Exercise.objects.filter(equipment__in=eq).exclude(category__slug__in=["cardio", "warmup", "cooldown", "mobility", "flexibility"])
    if profile.location == "home":
        qs = qs.exclude(location="gym")
    elif profile.location == "gym":
        qs = qs.exclude(location="home") if qs.filter(location="gym").exists() else qs
    return qs.filter(difficulty__in=[k for k, v in LEVEL.items() if v <= LEVEL[profile.experience]])


def suggest_load(user, exercise, rep_str):
    """Rule-based progressive overload from the last logged performance.
    returns (weight, note). If every set reached the top of the rep range at RPE<=8 -> +2.5 kg (or +1 rep for bodyweight)."""
    last = (SetLog.objects.filter(session__user=user, exercise=exercise, skipped=False, session__status="done")
            .order_by("-session__started_at", "-id")[:12])
    if not last:
        return None, "First time: pick a weight you could lift ~3 reps more than the target."
    sess = last[0].session_id
    sets = [s for s in last if s.session_id == sess]
    top = int(rep_str.split("-")[-1]) if rep_str.replace("-", "").isdigit() else 10
    w = max(s.weight_kg for s in sets)
    rpes = [s.rpe for s in sets if s.rpe]
    easy = (sum(rpes) / len(rpes) <= 8) if rpes else True
    hit = all(s.reps >= top for s in sets)
    if w == 0:
        best = max(s.reps for s in sets)
        if hit and easy:
            return None, "You hit the top reps easily last time - add reps, slow the tempo or use a harder variation."
        return None, f"Last time: {best} reps. Aim for +1 rep per set."
    if hit and easy:
        return w + 2.5, f"Progress! You hit {top} reps at {w:g} kg last time - try {w + 2.5:g} kg."
    if rpes and sum(rpes) / len(rpes) >= 9.5:
        return max(w - 2.5, 0), "Last session felt very hard - back off slightly and rebuild."
    return w, f"Repeat {w:g} kg and aim for {top} reps on every set."


def _pick(pool, muscle, used, rng, diff_cap):
    cands = [e for e in pool if e.primary_muscle == muscle and e.pk not in used]
    if not cands:
        return None
    cands.sort(key=lambda e: (not e.is_compound, rng.random()))
    return cands[0] if rng.random() > 0.35 or len(cands) == 1 else rng.choice(cands[:3])


def generate_plan(user, week_number=1, start_date=None):
    p = user.profile
    goal = p.recommended_goal or p.primary_goal
    sets, reps, rest, note = SCHEME.get(goal, SCHEME["general"])
    days_n = max(1, min(p.days_per_week, 7))
    sets = max(2, min(sets + p.volume_mod, 6))
    rest = max(30, rest - 10 * p.intensity_mod if p.intensity_mod < 0 else rest)
    pool = list(available_exercises(p))
    rng = random.Random(user.pk * 1000 + week_number)
    eq = set(p.equipment_list) | {"bodyweight"}
    if p.location == "gym":
        eq |= {"machines", "dumbbells", "barbell", "bands", "kettlebell", "pullup_bar", "bench"}

    def usable(slugs):
        qs = Exercise.objects.filter(category__slug__in=slugs, equipment__in=eq)
        return list(qs.exclude(location="gym") if p.location == "home" else qs)
    warm, cool, cardio = usable(["warmup", "mobility"]), usable(["cooldown", "flexibility"]), usable(["cardio"])
    WorkoutPlan.objects.filter(user=user, active=True).update(active=False)
    plan = WorkoutPlan.objects.create(user=user, week_number=week_number, start_date=start_date or datetime.date.today(),
                                      notes=f"Week {week_number}: {sets} sets x {reps} reps. {note}.")
    max_ex = max(3, min(7, int(p.session_minutes / (sets * 2.4 + 1.2)) + 1 - (1 if goal == "fat_loss" else 0)))
    for i, key in enumerate(SPLITS[days_n]):
        title, muscles = TEMPLATES[key]
        day = WorkoutDay.objects.create(plan=plan, index=i, name=f"Day {i + 1}: {title}", focus=", ".join(dict.fromkeys(muscles)).title(),
                                        weekday=WEEKDAYS[days_n][i], difficulty=p.experience)
        order, used = 0, set()
        for w in rng.sample(warm, min(2, len(warm))):
            WorkoutExercise.objects.create(day=day, exercise=w, order=order, sets=1, reps="30s" if w.duration_sec else "10",
                                           rest_sec=15, is_warmup=True, intensity_note="Easy warm-up pace")
            order += 1
        for m in muscles[:max_ex]:
            ex = _pick(pool, m, used, rng, p.experience)
            if not ex:
                continue
            used.add(ex.pk)
            s = sets + (1 if ex.is_compound and p.experience != "beginner" and goal in ("strength", "muscle_gain") else 0)
            s = max(2, min(s, 6))
            r = "5" if goal == "strength" and ex.is_compound else (ex.reps if ex.is_timed else reps)
            w, wnote = suggest_load(user, ex, r)
            WorkoutExercise.objects.create(day=day, exercise=ex, order=order, sets=s, reps=r, rest_sec=rest if ex.is_compound else max(30, rest - 20),
                                           target_weight=w, intensity_note=wnote if ex.equipment != "bodyweight" or w is None else wnote)
            order += 1
        if goal in ("fat_loss", "recomp", "general", "maintenance") and cardio:
            c = rng.choice(cardio)
            WorkoutExercise.objects.create(day=day, exercise=c, order=order, sets=1, reps="10 min" if not c.duration_sec else "%ss" % c.duration_sec,
                                           rest_sec=30, intensity_note="Finisher: steady, conversational pace")
            order += 1
        if cool:
            c = rng.choice(cool)
            WorkoutExercise.objects.create(day=day, exercise=c, order=order, sets=1, reps="30s", rest_sec=10, is_warmup=True,
                                           intensity_note="Cool-down: breathe slowly")
    return plan


def refresh_loads(day, user):
    """Re-evaluate progressive-overload suggestions right before a session starts."""
    for we in day.items.filter(is_warmup=False):
        if we.exercise.category.slug in ("cardio",):
            continue
        w, note = suggest_load(user, we.exercise, we.reps)
        we.target_weight, we.intensity_note = w, note
        we.save(update_fields=["target_weight", "intensity_note"])


def replacement_options(we, user):
    ex = we.exercise
    alts = list(ex.alternatives.all())
    same = available_exercises(user.profile).filter(primary_muscle=ex.primary_muscle).exclude(pk=ex.pk)
    return alts + [e for e in same if e not in alts][:6]


def todays_day(plan):
    if not plan:
        return None
    wd = datetime.date.today().weekday()
    days = list(plan.days.all())
    for d in days:
        if d.weekday == wd:
            return d
    return None


def next_day(plan):
    if not plan:
        return None
    from ..models import WorkoutSession
    done = set(WorkoutSession.objects.filter(user=plan.user, day__plan=plan, status="done").values_list("day_id", flat=True))
    for d in plan.days.all():
        if d.pk not in done:
            return d
    return None
