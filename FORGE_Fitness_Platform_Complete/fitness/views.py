import calendar
import datetime
import json
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import forms as F
from .models import *
from .services import assessment as assess_svc, calculations, coach, gamification, nutrition_engine, workout_engine


def push_fx(request, events):
    if events:
        request.session["fx"] = request.session.get("fx", []) + events


def onboarded(view):
    @wraps(view)
    @login_required
    def wrapper(request, *a, **kw):
        prof, _ = Profile.objects.get_or_create(user=request.user)
        if not prof.onboarding_done:
            messages.info(request, "Let's finish setting up your profile first.")
            return redirect("onboarding")
        return view(request, *a, **kw)
    return wrapper


def today():
    return timezone.localdate()


# ------------------------------------------------------------------ public / auth
def landing(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    return render(request, "fitness/landing.html", {"stats": {"exercises": Exercise.objects.count(), "foods": Food.objects.count(),
                                                              "articles": EducationalContent.objects.count()}})


def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = F.RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        Profile.objects.create(user=user)
        login(request, user)
        return redirect("onboarding")
    return render(request, "registration/register.html", {"form": form})


def education_list(request):
    return render(request, "fitness/education_list.html", {"articles": EducationalContent.objects.all()})


def education_detail(request, slug):
    return render(request, "fitness/education_detail.html", {"a": get_object_or_404(EducationalContent, slug=slug)})


# ------------------------------------------------------------------ onboarding & assessment
@login_required
def onboarding(request, step=None):
    prof, _ = Profile.objects.get_or_create(user=request.user)
    total = len(F.ONBOARDING_STEPS)
    step = step or prof.onboarding_step
    step = max(1, min(step, total))
    form = F.OnboardingForm(request.POST or None, instance=prof, step=step)
    if step == 1 and request.method == "GET":
        form.initial["name"] = request.user.first_name
    if request.method == "POST" and form.is_valid():
        form.save()
        if step == 1 and form.cleaned_data.get("name"):
            request.user.first_name = form.cleaned_data["name"]
            request.user.save(update_fields=["first_name"])
        if step < total:
            prof.refresh_from_db()
            prof.onboarding_step = step + 1
            prof.save(update_fields=["onboarding_step"])
            return redirect("onboarding_step", step=step + 1)
        return finalize_onboarding(request)
    return render(request, "fitness/onboarding.html", {"form": form, "step": step, "total": total, "steps": F.ONBOARDING_STEPS,
                                                         "title": F.ONBOARDING_STEPS[step - 1][1], "pct": int(100 * (step - 1) / total)})


def finalize_onboarding(request):
    user = request.user
    p = user.profile
    p.refresh_from_db()
    est = calculations.full_assessment(p)
    p.bmi, p.bmr, p.tdee, p.recommended_goal = est["bmi"], est["bmr"], est["tdee"], est["goal"]
    m = est["macros"]
    p.calorie_target, p.protein_g, p.carbs_g, p.fat_g = m["calories"], m["protein_g"], m["carbs_g"], m["fat_g"]
    p.target_weight_kg = est["target_weight"]
    p.water_target_ml = int(round(p.weight_kg * 35 / 100) * 100)
    p.onboarding_done = True
    p.onboarding_step = 5
    p.save()
    user.goals.filter(active=True).update(active=False)
    goal = FitnessGoal.objects.create(user=user, kind=est["goal"], start_weight=p.weight_kg, target_weight=est["target_weight"],
                                      target_date=today() + datetime.timedelta(weeks=est["weeks"]))
    for i, ms in enumerate(est["milestones"]):
        Milestone.objects.create(goal=goal, title=ms["title"], target_weight=ms["weight"], target_date=ms["date"], order=i)
    BodyMeasurement.objects.create(user=user, weight_kg=p.weight_kg, waist_cm=p.waist_cm, chest_cm=p.chest_cm, hips_cm=p.hips_cm)
    user.plans.all().delete()
    user.diet_plans.all().delete()
    workout_engine.generate_plan(user, 1)
    nutrition_engine.generate_diet(user, 1)
    for ch in Challenge.objects.filter(active=True)[:1]:
        UserChallenge.objects.get_or_create(user=user, challenge=ch, start_date=today())
    Notification.objects.create(user=user, title="Your plan is ready", body="Workout and nutrition plans were generated from your assessment.")
    push_fx(request, gamification.award_xp(user, "x", 50, "Onboarding complete"))
    return redirect("assessment_result")


@onboarded
def assessment_result(request):
    p = request.user.profile
    est = calculations.full_assessment(p)
    return render(request, "fitness/assessment_result.html", {"p": p, "est": est, "disclaimer": calculations.DISCLAIMER,
                                                                "goal_label": dict(GOALS)[est["goal"]]})


@onboarded
def settings_view(request):
    p = request.user.profile
    form = F.SettingsForm(request.POST or None, instance=p)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        if "regenerate" in request.POST:
            est = calculations.full_assessment(p)
            m = est["macros"]
            p.bmi, p.bmr, p.tdee = est["bmi"], est["bmr"], est["tdee"]
            p.calorie_target, p.protein_g, p.carbs_g, p.fat_g = m["calories"], m["protein_g"], m["carbs_g"], m["fat_g"]
            p.save()
            plan = request.user.plans.first()
            workout_engine.generate_plan(request.user, plan.week_number if plan else 1)
            nutrition_engine.generate_diet(request.user, plan.week_number if plan else 1)
            messages.success(request, "Targets and plans regenerated.")
        return redirect("settings")
    return render(request, "fitness/settings.html", {"form": form})


# ------------------------------------------------------------------ dashboard
def week_bounds():
    t = today()
    return t - datetime.timedelta(days=t.weekday()), t


@onboarded
def dashboard(request):
    user, p, t = request.user, request.user.profile, today()
    msgs = coach.refresh(user)
    done_today = WorkoutSession.objects.filter(user=user, date=t, status="done").exists()
    if done_today:
        msgs = [m for m in msgs if m.kind not in ("workout_today", "welcome", "missed")]
    plan = user.plans.filter(active=True).first()
    day = workout_engine.todays_day(plan)
    nxt = workout_engine.next_day(plan)
    active = WorkoutSession.objects.filter(user=user, status="active", date=t).first()
    daily = DailyLog.objects.filter(user=user, date=t).first()
    totals = nutrition_engine.logged_totals(user, t)
    ws = BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False)
    cur_w = ws.first().weight_kg if ws else p.weight_kg
    goal = user.goals.filter(active=True).first()
    gp = None
    if goal and goal.start_weight and goal.target_weight and goal.start_weight != goal.target_weight:
        gp = max(0, min(100, int(100 * (cur_w - goal.start_weight) / (goal.target_weight - goal.start_weight))))
    wstart, _ = week_bounds()
    week_sessions = WorkoutSession.objects.filter(user=user, status="done", date__gte=wstart)
    planned = plan.days.count() if plan else 0
    week_pct = min(100, int(100 * week_sessions.count() / planned)) if planned else 0
    ctx = {"p": p, "msgs": msgs, "plan": plan, "day": day, "next_day": nxt, "active_session": active, "done_today": done_today,
           "daily": daily, "water": daily.water_ml if daily else 0, "steps": daily.steps if daily else 0,
           "sleep": daily.sleep_hours if daily else None, "totals": totals, "streak": gamification.streak(user),
           "achievements": UserAchievement.objects.filter(user=user).select_related("achievement")[:6],
           "records": PersonalRecord.objects.filter(user=user, kind="weight").select_related("exercise")[:4], "goal": goal,
           "goal_pct": gp, "cur_w": cur_w, "milestones": goal.milestones.filter(reached=False)[:3] if goal else [],
           "week_done": week_sessions.count(), "week_planned": planned, "week_pct": week_pct,
           "last_assessment": WeeklyAssessment.objects.filter(user=user).first(), "hour": timezone.localtime().hour,
           "water_pct": min(100, int(100 * (daily.water_ml if daily else 0) / p.water_target_ml)),
           "steps_pct": min(100, int(100 * (daily.steps if daily else 0) / p.steps_target)),
           "cal_pct": min(100, int(100 * totals["calories"] / p.calorie_target)) if p.calorie_target else 0,
           "prot_pct": min(100, int(100 * totals["protein"] / p.protein_g)) if p.protein_g else 0,
           "challenges": UserChallenge.objects.filter(user=user, completed=False).select_related("challenge")[:3],
           "unread": Notification.objects.filter(user=user, read=False).count()}
    return render(request, "fitness/dashboard.html", ctx)


# ------------------------------------------------------------------ workouts
@onboarded
def workout_today(request):
    plan = request.user.plans.filter(active=True).first()
    return render(request, "fitness/workout_week.html", {"plan": plan, "today_day": workout_engine.todays_day(plan),
                                                          "next_day": workout_engine.next_day(plan),
                                                          "done_ids": set(WorkoutSession.objects.filter(user=request.user, day__plan=plan, status="done").values_list("day_id", flat=True)) if plan else set(),
                                                          "dow": today().weekday(), "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]})


@onboarded
def workout_day(request, pk):
    day = get_object_or_404(WorkoutDay.objects.select_related("plan"), pk=pk, plan__user=request.user)
    return render(request, "fitness/workout_day.html", {"day": day, "items": day.items.select_related("exercise__category")})


@onboarded
@require_POST
def workout_start(request, pk):
    day = get_object_or_404(WorkoutDay, pk=pk, plan__user=request.user)
    s = WorkoutSession.objects.filter(user=request.user, day=day, status="active").first()
    if not s:
        workout_engine.refresh_loads(day, request.user)
        s = WorkoutSession.objects.create(user=request.user, day=day)
    return redirect("workout_session", pk=s.pk)


@onboarded
def workout_session(request, pk):
    s = get_object_or_404(WorkoutSession, pk=pk, user=request.user)
    if s.status == "done":
        return redirect("session_detail", pk=s.pk)
    items = []
    done_sets = {}
    for sl in s.sets.all():
        done_sets.setdefault(sl.workout_exercise_id, []).append({"n": sl.set_number, "reps": sl.reps, "w": sl.weight_kg, "skipped": sl.skipped})
    for we in s.day.items.select_related("exercise__category"):
        e = we.exercise
        items.append({"id": we.pk, "ex_id": e.pk, "name": e.name, "muscle": e.primary_muscle, "sets": we.sets, "reps": we.reps, "rest": we.rest_sec,
                      "weight": we.target_weight, "note": we.intensity_note, "warmup": we.is_warmup, "timed": e.is_timed or "s" in we.reps or "min" in we.reps,
                      "duration": e.duration_sec or 30, "instructions": e.instructions, "mistakes": e.mistakes_list, "safety": e.safety,
                      "done": done_sets.get(we.pk, [])})
    return render(request, "fitness/workout_session.html", {"s": s, "items_json": items, "elapsed": int((timezone.now() - s.started_at).total_seconds())})


def _own_session(request, pk):
    return get_object_or_404(WorkoutSession, pk=pk, user=request.user, status="active")


@onboarded
@require_POST
def api_log_set(request, pk):
    s = _own_session(request, pk)
    try:
        d = json.loads(request.body)
        we = get_object_or_404(WorkoutExercise, pk=int(d["we"]), day=s.day)
        reps = max(0, min(int(d.get("reps") or 0), 500))
        weight = max(0.0, min(float(d.get("weight") or 0), 1000))
        rpe = d.get("rpe")
        rpe = max(1, min(int(rpe), 10)) if rpe not in (None, "") else None
    except (KeyError, ValueError, TypeError):
        return JsonResponse({"error": "Invalid data"}, status=400)
    sl, _ = SetLog.objects.update_or_create(session=s, workout_exercise=we, set_number=int(d.get("set", 1)),
                                            defaults=dict(exercise=we.exercise, reps=reps, weight_kg=weight, rpe=rpe, skipped=bool(d.get("skipped")),
                                                          duration_sec=int(d.get("duration") or 0)))
    return JsonResponse({"ok": True, "id": sl.pk})


@onboarded
@require_POST
def api_replace(request, pk):
    s = _own_session(request, pk)
    d = json.loads(request.body or "{}")
    we = get_object_or_404(WorkoutExercise, pk=d.get("we"), day=s.day)
    if "options" in d:
        opts = workout_engine.replacement_options(we, request.user)
        return JsonResponse({"options": [{"id": e.pk, "name": e.name, "equipment": e.equipment} for e in opts]})
    new = get_object_or_404(Exercise, pk=d.get("exercise"))
    s.sets.filter(workout_exercise=we).delete()
    we.exercise = new
    we.target_weight, we.intensity_note = workout_engine.suggest_load(request.user, new, we.reps)
    we.save()
    return JsonResponse({"ok": True, "name": new.name, "instructions": new.instructions, "weight": we.target_weight, "note": we.intensity_note,
                         "muscle": new.primary_muscle})


@onboarded
@require_POST
def api_finish(request, pk):
    s = _own_session(request, pk)
    now = timezone.now()
    s.finished_at, s.status = now, "done"
    s.duration_sec = max(int((now - s.started_at).total_seconds()), 1)
    sets = list(s.sets.filter(skipped=False).select_related("exercise"))
    s.total_volume = sum(x.reps * x.weight_kg for x in sets)
    kg = request.user.profile.weight_kg or 70
    per_ex = {}
    for x in sets:
        per_ex.setdefault(x.exercise, 0)
        per_ex[x.exercise] += 1
    s.calories = int(sum(e.kcal_per_min * n * 1.2 for e, n in per_ex.items()) * kg / 70)
    s.date = timezone.localdate(s.started_at)
    s.save()
    fx = [{"type": "workout", "minutes": round(s.duration_sec / 60), "calories": s.calories, "sets": len(sets), "volume": round(s.total_volume)}]
    fx += gamification.award_xp(request.user, "workout", reason="Workout complete")
    fx += gamification.record_prs(request.user, s)
    fx += gamification.check_achievements(request.user) + gamification.update_challenges(request.user)
    streak_n = gamification.streak(request.user)
    if streak_n >= 3:
        fx.append({"type": "streak", "days": streak_n})
    return JsonResponse({"ok": True, "fx": fx, "redirect": f"/workouts/session/{s.pk}/"})


@onboarded
def session_detail(request, pk):
    s = get_object_or_404(WorkoutSession, pk=pk, user=request.user)
    groups = {}
    for sl in s.sets.select_related("exercise"):
        groups.setdefault(sl.exercise.name, []).append(sl)
    return render(request, "fitness/session_detail.html", {"s": s, "groups": groups})


@onboarded
def workout_history(request):
    return render(request, "fitness/workout_history.html", {"sessions": WorkoutSession.objects.filter(user=request.user, status="done")[:60],
                                                              "records": PersonalRecord.objects.filter(user=request.user).select_related("exercise")[:30]})


# ------------------------------------------------------------------ exercises
@login_required
def exercise_list(request):
    qs = Exercise.objects.select_related("category")
    g = request.GET
    if g.get("q"): qs = qs.filter(Q(name__icontains=g["q"]) | Q(primary_muscle__icontains=g["q"]))
    for key, field in (("muscle", "primary_muscle"), ("equipment", "equipment"), ("difficulty", "difficulty"), ("category", "category__slug")):
        if g.get(key): qs = qs.filter(**{field: g[key]})
    if g.get("goal"): qs = qs.filter(goals__icontains=g["goal"])
    if g.get("location"): qs = qs.filter(Q(location=g["location"]) | Q(location="both"))
    return render(request, "fitness/exercise_list.html", {
        "exercises": qs[:120], "count": qs.count(), "g": g, "categories": ExerciseCategory.objects.all(),
        "muscles": Exercise.objects.values_list("primary_muscle", flat=True).distinct().order_by("primary_muscle"),
        "equipment": EQUIPMENT, "levels": EXPERIENCE, "goals": GOALS})


@login_required
def exercise_detail(request, pk):
    e = get_object_or_404(Exercise.objects.select_related("category"), pk=pk)
    best = SetLog.objects.filter(session__user=request.user, exercise=e, skipped=False).order_by("-weight_kg", "-reps").first()
    return render(request, "fitness/exercise_detail.html", {"e": e, "alts": e.alternatives.all(), "best": best})


@login_required
def muscle_explorer(request):
    return render(request, "fitness/muscles.html", {"muscles": list(Exercise.objects.values_list("primary_muscle", flat=True).distinct())})


@login_required
def api_muscle(request, muscle):
    qs = Exercise.objects.filter(Q(primary_muscle=muscle) | Q(secondary_muscles__icontains=muscle)).select_related("category")[:12]
    return JsonResponse({"muscle": muscle, "exercises": [{"id": e.pk, "name": e.name, "equipment": e.equipment, "difficulty": e.difficulty,
                                                           "sets": e.sets, "reps": e.reps, "tip": e.instructions[:140]} for e in qs]})


# ------------------------------------------------------------------ nutrition
@onboarded
def nutrition(request):
    user, t = request.user, today()
    plan = user.diet_plans.filter(active=True).first()
    day_index = int(request.GET.get("day", t.weekday()))
    items = plan.items.filter(day_index=day_index).select_related("food") if plan else []
    by_meal = {k: [i for i in items if i.meal_type == k] for k, _ in MEALS}
    logs = MealLog.objects.filter(user=user, date=t).select_related("food")
    totals = nutrition_engine.logged_totals(user, t)
    return render(request, "fitness/nutrition.html", {
        "plan": plan, "meals": [(k, v, by_meal[k]) for k, v in MEALS], "day_index": day_index, "plan_totals": nutrition_engine.day_totals(items) if plan else None,
        "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], "logs": logs, "totals": totals, "p": user.profile,
        "all_foods": [f for f in Food.objects.all() if f.allowed_for(user.profile.diet)], "meal_choices": MEALS,
        "cal_pct": min(100, int(100 * totals["calories"] / user.profile.calorie_target)) if user.profile.calorie_target else 0})


@onboarded
@require_POST
def log_meal(request):
    f = F.MealLogForm(request.POST)
    if f.is_valid():
        MealLog.objects.create(user=request.user, date=today(), meal_type=f.cleaned_data["meal_type"], food=f.cleaned_data["food"], servings=f.cleaned_data["servings"],
                               from_plan=bool(request.POST.get("from_plan")))
        fx = gamification.award_xp(request.user, "meal", reason="Meal logged")
        fx += gamification.check_achievements(request.user) + gamification.update_challenges(request.user)
        push_fx(request, fx)
        messages.success(request, "Meal logged.")
    else:
        messages.error(request, "Could not log that meal - check the form.")
    return redirect(request.POST.get("next") or "nutrition")


@onboarded
@require_POST
def delete_meal_log(request, pk):
    get_object_or_404(MealLog, pk=pk, user=request.user).delete()
    return redirect("nutrition")


@onboarded
@require_POST
def swap_meal_item(request, pk):
    item = get_object_or_404(MealItem, pk=pk, plan__user=request.user)
    new = get_object_or_404(Food, pk=request.POST.get("food"))
    if not new.allowed_for(request.user.profile.diet):
        messages.error(request, "That food doesn't match your diet preference.")
    else:
        old_cal = item.calories
        item.food = new
        item.servings = max(0.5, min(round(old_cal / max(new.calories, 1) * 2) / 2, 4))  # keep calories ~equal
        item.save()
        messages.success(request, f"Swapped to {new.name}.")
    return redirect(f"/nutrition/?day={item.day_index}")


@login_required
def food_list(request):
    p = request.user.profile
    qs = Food.objects.all()
    g = request.GET
    if g.get("q"): qs = qs.filter(name__icontains=g["q"])
    if g.get("category"): qs = qs.filter(category=g["category"])
    if g.get("diet") in ("veg", "vegan", "nonveg"):
        qs = [f for f in qs if f.allowed_for(g["diet"])]
    else:
        qs = list(qs)
    if g.get("max_cal"):
        try: qs = [f for f in qs if f.calories <= float(g["max_cal"])]
        except ValueError: pass
    if g.get("min_protein"):
        try: qs = [f for f in qs if f.protein >= float(g["min_protein"])]
        except ValueError: pass
    comp = [get_object_or_404(Food, pk=i) for i in g.getlist("compare")[:3] if i.isdigit()]
    return render(request, "fitness/food_list.html", {"foods": qs[:150], "g": g, "categories": Food.objects.values_list("category", flat=True).distinct().order_by("category"),
                                                        "compare": comp, "meal_choices": MEALS})


@login_required
def api_substitutes(request, pk):
    f = get_object_or_404(Food, pk=pk)
    return JsonResponse({"foods": [{"id": s.pk, "name": s.name, "serving": s.serving, "calories": s.calories, "protein": s.protein}
                                   for s in nutrition_engine.substitutes(f, request.user.profile)]})


# ------------------------------------------------------------------ tracking
@onboarded
def track(request):
    t = today()
    daily = DailyLog.objects.filter(user=request.user, date=t).first()
    form = F.MeasurementForm(initial={"date": t})
    recent = BodyMeasurement.objects.filter(user=request.user)[:8]
    return render(request, "fitness/track.html", {"daily": daily, "form": form, "recent": recent, "p": request.user.profile})


@onboarded
@require_POST
def api_track(request):
    try:
        d = json.loads(request.body) if request.content_type == "application/json" else request.POST
        kind = d.get("kind")
        val = float(d.get("value"))
    except (ValueError, TypeError):
        return JsonResponse({"error": "Invalid value"}, status=400)
    user, p, fx = request.user, request.user.profile, []
    log, _ = DailyLog.objects.get_or_create(user=user, date=today())
    if kind == "water":
        if not -5000 <= val <= 5000: return JsonResponse({"error": "Out of range"}, status=400)
        log.water_ml = max(0, int(log.water_ml + val))
        if log.water_ml >= p.water_target_ml and not log.xp_water:
            log.xp_water = True
            fx += gamification.award_xp(user, "water", reason="Hydration goal reached")
    elif kind == "steps":
        if not 0 <= val <= 100000: return JsonResponse({"error": "Out of range"}, status=400)
        log.steps = int(val) if d.get("mode") == "set" else log.steps + int(val)
        if log.steps >= p.steps_target and not log.xp_steps:
            log.xp_steps = True
            fx += gamification.award_xp(user, "steps", reason="Step goal reached")
    elif kind == "sleep":
        if not 0 < val <= 16: return JsonResponse({"error": "Sleep should be 0-16 hours"}, status=400)
        first = log.sleep_hours is None
        log.sleep_hours = val
        if first: fx += gamification.award_xp(user, "sleep", reason="Sleep logged")
    elif kind == "weight":
        if not 30 <= val <= 300: return JsonResponse({"error": "Weight should be 30-300 kg"}, status=400)
        BodyMeasurement.objects.update_or_create(user=user, date=today(), defaults={"weight_kg": val})
        fx += gamification.award_xp(user, "weigh_in", reason="Weigh-in logged") + gamification.check_milestones(user)
    else:
        return JsonResponse({"error": "Unknown kind"}, status=400)
    log.save()
    fx += gamification.check_achievements(user) + gamification.update_challenges(user)
    return JsonResponse({"ok": True, "water": log.water_ml, "steps": log.steps, "sleep": log.sleep_hours, "fx": fx})


@onboarded
@require_POST
def add_measurement(request):
    f = F.MeasurementForm(request.POST)
    if f.is_valid():
        m = f.save(commit=False)
        m.user = request.user
        m.save()
        fx = gamification.award_xp(request.user, "weigh_in", reason="Measurements logged") + gamification.check_milestones(request.user)
        push_fx(request, fx)
        messages.success(request, "Measurements saved.")
    else:
        messages.error(request, "; ".join(sum([e for e in f.errors.values()], [])))
    return redirect("track")


# ------------------------------------------------------------------ progress & charts
RANGES = {"7": 7, "30": 30, "90": 90, "all": 3650}


def series(user, metric, days):
    since = today() - datetime.timedelta(days=days)
    p = user.profile
    if metric == "weight":
        rows = BodyMeasurement.objects.filter(user=user, weight_kg__isnull=False, date__gte=since).order_by("date")
        return [(r.date, r.weight_kg) for r in rows], "kg"
    if metric in ("waist", "chest", "hips", "arm"):
        rows = BodyMeasurement.objects.filter(user=user, date__gte=since, **{f"{metric}_cm__isnull": False}).order_by("date")
        return [(r.date, getattr(r, f"{metric}_cm")) for r in rows], "cm"
    if metric in ("water", "steps", "sleep"):
        f = {"water": "water_ml", "steps": "steps", "sleep": "sleep_hours"}[metric]
        rows = DailyLog.objects.filter(user=user, date__gte=since).order_by("date")
        return [(r.date, getattr(r, f)) for r in rows if getattr(r, f) is not None], {"water": "ml", "steps": "", "sleep": "h"}[metric]
    if metric in ("calories", "protein"):
        out = {}
        for m in MealLog.objects.filter(user=user, date__gte=since).select_related("food"):
            out[m.date] = out.get(m.date, 0) + (m.calories if metric == "calories" else m.protein)
        return sorted(out.items()), "kcal" if metric == "calories" else "g"
    sess = WorkoutSession.objects.filter(user=user, status="done", date__gte=since).order_by("date")
    if metric == "duration":
        return [(s.date, round(s.duration_sec / 60)) for s in sess], "min"
    if metric == "frequency":
        out = {}
        for s in sess:
            wk = s.date - datetime.timedelta(days=s.date.weekday())
            out[wk] = out.get(wk, 0) + 1
        return sorted(out.items()), "sessions"
    if metric == "strength":
        return [(s.date, round(s.total_volume)) for s in sess], "kg volume"
    if metric == "score":
        return [(a.end_date, a.overall) for a in WeeklyAssessment.objects.filter(user=user, end_date__gte=since).order_by("end_date")], "/100"
    if metric == "consistency":
        return [(a.end_date, a.consistency_score) for a in WeeklyAssessment.objects.filter(user=user, end_date__gte=since).order_by("end_date")], "/100"
    return [], ""


@onboarded
def api_chart(request, metric):
    days = RANGES.get(request.GET.get("range", "30"), 30)
    pts, unit = series(request.user, metric, days)
    p = request.user.profile
    target = {"water": p.water_target_ml, "steps": p.steps_target, "calories": p.calorie_target, "protein": p.protein_g, "sleep": 7.5}.get(metric)
    return JsonResponse({"metric": metric, "unit": unit, "target": target, "labels": [d.strftime("%d %b") for d, _ in pts], "values": [v for _, v in pts]})


@onboarded
def progress(request):
    u = request.user
    metrics = [("weight", "Weight"), ("waist", "Waist"), ("strength", "Strength volume"), ("frequency", "Workouts / week"), ("duration", "Workout minutes"),
               ("calories", "Calories"), ("protein", "Protein"), ("water", "Water"), ("steps", "Steps"), ("sleep", "Sleep"), ("score", "Weekly score"), ("consistency", "Consistency")]
    recs = {"lift": PersonalRecord.objects.filter(user=u, kind="weight").select_related("exercise").order_by("-value")[:5],
            "reps": PersonalRecord.objects.filter(user=u, kind="reps").select_related("exercise").order_by("-value")[:5],
            "duration": PersonalRecord.objects.filter(user=u, kind="duration").order_by("-value").first(),
            "streak": PersonalRecord.objects.filter(user=u, kind="streak").order_by("-value").first(),
            "score": PersonalRecord.objects.filter(user=u, kind="score").order_by("-value").first()}
    return render(request, "fitness/progress.html", {"metrics": metrics, "recs": recs, "goal": u.goals.filter(active=True).first()})


# ------------------------------------------------------------------ weekly assessment
@onboarded
def assessment_list(request):
    items = WeeklyAssessment.objects.filter(user=request.user).order_by("week_number")
    a, b = request.GET.get("a"), request.GET.get("b")
    cmp_ = None
    if a and b and a.isdigit() and b.isdigit():
        cmp_ = (items.filter(week_number=a).first(), items.filter(week_number=b).first())
    preview = assess_svc.compute(request.user)
    return render(request, "fitness/assessment_list.html", {"items": items, "cmp": cmp_, "preview": preview})


@onboarded
def assessment_detail(request, week):
    a = get_object_or_404(WeeklyAssessment, user=request.user, week_number=week)
    scores = [("Workout", a.workout_score), ("Strength", a.strength_score), ("Nutrition", a.nutrition_score),
              ("Recovery", a.recovery_score), ("Consistency", a.consistency_score)]
    return render(request, "fitness/assessment_detail.html", {"a": a, "scores": scores})


@onboarded
@require_POST
def assessment_run(request):
    a, fx = assess_svc.run_weekly(request.user)
    push_fx(request, fx)
    messages.success(request, f"Week {a.week_number} assessed. Week {a.week_number + 1} plans were generated from your results.")
    return redirect("assessment_detail", week=a.week_number)


# ------------------------------------------------------------------ gamification, calendar, photos, misc
@onboarded
def achievements(request):
    u = request.user
    owned = {ua.achievement_id: ua for ua in UserAchievement.objects.filter(user=u)}
    allach = [(a, owned.get(a.pk)) for a in Achievement.objects.all()]
    avail = Challenge.objects.filter(active=True).exclude(pk__in=UserChallenge.objects.filter(user=u, completed=False).values("challenge_id"))
    return render(request, "fitness/achievements.html", {"ach": allach, "p": u.profile, "streak": gamification.streak(u),
                                                           "longest": gamification.longest_streak(u),
                                                           "mine": UserChallenge.objects.filter(user=u).select_related("challenge").order_by("completed", "-start_date"), "avail": avail})


@onboarded
@require_POST
def join_challenge(request, pk):
    UserChallenge.objects.get_or_create(user=request.user, challenge=get_object_or_404(Challenge, pk=pk, active=True), start_date=today())
    messages.success(request, "Challenge joined!")
    return redirect("achievements")


@onboarded
def calendar_view(request):
    t = today()
    try:
        y, m = int(request.GET.get("y", t.year)), int(request.GET.get("m", t.month))
        datetime.date(y, m, 1)
    except ValueError:
        y, m = t.year, t.month
    u = request.user
    first = datetime.date(y, m, 1)
    last = datetime.date(y, m, calendar.monthrange(y, m)[1])
    data = {}
    def put(d, k, v=1): data.setdefault(d, {}).setdefault(k, 0); data[d][k] += v
    for s in WorkoutSession.objects.filter(user=u, status="done", date__range=(first, last)): put(s.date, "workout")
    for s in MealLog.objects.filter(user=u, date__range=(first, last)): put(s.date, "meal")
    for s in BodyMeasurement.objects.filter(user=u, date__range=(first, last)): put(s.date, "weight")
    for s in DailyLog.objects.filter(user=u, date__range=(first, last)):
        if s.water_ml: put(s.date, "water")
        if s.steps: put(s.date, "steps")
    for s in WeeklyAssessment.objects.filter(user=u, end_date__range=(first, last)): put(s.end_date, "assessment")
    for s in UserAchievement.objects.filter(user=u, unlocked_at__date__range=(first, last)): put(s.unlocked_at.date(), "badge")
    weeks = [[{"d": d, "in": d.month == m, "data": data.get(d, {}), "today": d == t} for d in w] for w in calendar.Calendar(0).monthdatescalendar(y, m)]
    prev, nxt = (first - datetime.timedelta(days=1)), last + datetime.timedelta(days=1)
    return render(request, "fitness/calendar.html", {"weeks": weeks, "title": first.strftime("%B %Y"), "prev": prev, "next": nxt})


@onboarded
def photos(request):
    form = F.PhotoForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        ph = form.save(commit=False)
        ph.user = request.user
        ph.save()
        messages.success(request, "Photo saved privately.")
        return redirect("photos")
    items = ProgressPhoto.objects.filter(user=request.user)
    a, b = request.GET.get("a"), request.GET.get("b")
    return render(request, "fitness/photos.html", {"form": form, "photos": items, "a": items.filter(pk=a).first() if a and a.isdigit() else None,
                                                     "b": items.filter(pk=b).first() if b and b.isdigit() else None})


@onboarded
def photo_file(request, pk):
    ph = get_object_or_404(ProgressPhoto, pk=pk, user=request.user)  # strict ownership
    try:
        return FileResponse(ph.image.open("rb"))
    except FileNotFoundError:
        raise Http404


@onboarded
@require_POST
def photo_delete(request, pk):
    ph = get_object_or_404(ProgressPhoto, pk=pk, user=request.user)
    ph.image.delete(save=False)
    ph.delete()
    return redirect("photos")


@onboarded
def notifications(request):
    qs = Notification.objects.filter(user=request.user)
    items = list(qs[:30])
    qs.filter(read=False).update(read=True)
    return render(request, "fitness/notifications.html", {"items": items})


@onboarded
def api_reminders(request):
    """Settings the browser uses to schedule local Notification API reminders (no push server, no cost)."""
    p = request.user.profile
    t = today()
    daily = DailyLog.objects.filter(user=request.user, date=t).first()
    out = []
    if p.remind_workout: out.append({"id": "workout", "time": p.remind_workout.strftime("%H:%M"), "title": "Workout time", "body": "Your session is waiting."})
    if p.remind_sleep: out.append({"id": "sleep", "time": p.remind_sleep.strftime("%H:%M"), "title": "Wind down", "body": "Aim for a full night's sleep."})
    if p.remind_water:
        for hh in ("11:00", "15:00", "18:00"):
            out.append({"id": "water" + hh, "time": hh, "title": "Hydrate", "body": f"{(daily.water_ml if daily else 0)} / {p.water_target_ml} ml so far."})
    if p.remind_meals:
        for hh, nm in (("08:30", "breakfast"), ("13:00", "lunch"), ("20:00", "dinner")):
            out.append({"id": nm, "time": hh, "title": f"Log {nm}", "body": "Keep your nutrition data accurate."})
    if p.remind_weighin: out.append({"id": "weigh", "time": "07:30", "title": "Weigh-in", "body": "Morning weigh-ins give the cleanest trend.", "weekday": 0})
    out.append({"id": "assessment", "time": "19:00", "title": "Weekly assessment", "body": "Turn this week into next week's plan.", "weekday": 6})
    return JsonResponse({"reminders": out})


# ------------------------------------------------------------------ staff analytics
@user_passes_test(lambda u: u.is_staff, login_url="login")
def trainer_dashboard(request):
    t = today()
    week_ago = t - datetime.timedelta(days=7)
    total_users = Profile.objects.count()
    active = WorkoutSession.objects.filter(date__gte=week_ago).values("user").distinct().count()
    done_week = WorkoutSession.objects.filter(date__gte=week_ago, status="done").count()
    planned = sum(p.days.count() for p in WorkoutPlan.objects.filter(active=True)) or 1
    goals = FitnessGoal.objects.filter(active=True).values("kind").annotate(n=Count("id"))
    popular = SetLog.objects.values("exercise__name").annotate(n=Count("id")).order_by("-n")[:8]
    avg_scores = WeeklyAssessment.objects.aggregate(s=Sum("overall"), c=Count("id"))
    return render(request, "fitness/trainer.html", {
        "total_users": total_users, "active": active, "done_week": done_week, "completion": min(100, int(100 * done_week / planned)),
        "goals": [(dict(GOALS).get(g["kind"], g["kind"]), g["n"]) for g in goals], "popular": popular,
        "avg_score": round(avg_scores["s"] / avg_scores["c"]) if avg_scores["c"] else None,
        "onboarded": Profile.objects.filter(onboarding_done=True).count(), "meal_logs": MealLog.objects.filter(date__gte=week_ago).count()})
