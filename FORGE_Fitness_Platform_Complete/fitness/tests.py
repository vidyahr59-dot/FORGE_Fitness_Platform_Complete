import datetime
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import *
from .services import assessment, calculations, coach, gamification, nutrition_engine, workout_engine


def make_user(name="alice", **prof):
    u = User.objects.create_user(name, f"{name}@x.com", "pass12345!", first_name=name.title())
    p = Profile.objects.create(user=u)
    defaults = dict(age=28, gender="male", height_cm=175, weight_kg=82, activity_level="light", experience="beginner", location="gym",
                    equipment="dumbbells,barbell,machines,bench,pullup_bar", days_per_week=4, session_minutes=60, diet="nonveg", primary_goal="fat_loss")
    defaults.update(prof)
    for k, v in defaults.items(): setattr(p, k, v)
    est = calculations.full_assessment(p)
    p.bmi, p.bmr, p.tdee, p.recommended_goal = est["bmi"], est["bmr"], est["tdee"], est["goal"]
    m = est["macros"]
    p.calorie_target, p.protein_g, p.carbs_g, p.fat_g = m["calories"], m["protein_g"], m["carbs_g"], m["fat_g"]
    p.onboarding_done = True
    p.save()
    return u


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_data", verbosity=0)


class CalculationTests(Base):
    def test_bmi_bmr_tdee(self):
        self.assertEqual(calculations.bmi(70, 175), 22.9)
        self.assertEqual(calculations.bmr(80, 180, 30, "male"), 1780)       # 800+1125-150+5
        self.assertEqual(calculations.bmr(60, 165, 25, "female"), 1345)     # 600+1031.25-125-161 -> 1345
        self.assertEqual(calculations.tdee(1780, "moderate"), round(1780 * 1.55))

    def test_goal_recommendation_and_floor(self):
        u = make_user(weight_kg=100, height_cm=170)
        self.assertEqual(u.profile.recommended_goal, "fat_loss")
        light = make_user("lean", weight_kg=50, height_cm=175, primary_goal="muscle_gain")
        self.assertIn(light.profile.recommended_goal, ("muscle_gain", "lean_bulk"))
        m = calculations.macro_targets(45, 1300, "fat_loss", -300, "female")
        self.assertGreaterEqual(m["calories"], 1200)  # never prescribes extreme dieting

    def test_milestones(self):
        u = make_user()
        target, weeks, ms = calculations.milestones(u.profile, "fat_loss")
        self.assertLess(target, u.profile.weight_kg)
        self.assertEqual(len(ms), 4)


class AuthTests(Base):
    def test_register_login_logout(self):
        r = self.client.post(reverse("register"), {"username": "bob", "first_name": "Bob", "email": "bob@x.com", "password1": "Str0ng!pass9", "password2": "Str0ng!pass9"})
        self.assertRedirects(r, reverse("onboarding"))
        self.assertTrue(Profile.objects.filter(user__username="bob").exists())
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)
        self.assertTrue(self.client.login(username="bob", password="Str0ng!pass9"))

    def test_duplicate_email_rejected(self):
        make_user()
        r = self.client.post(reverse("register"), {"username": "z", "first_name": "Z", "email": "alice@x.com", "password1": "Str0ng!pass9", "password2": "Str0ng!pass9"})
        self.assertContains(r, "already exists")

    def test_login_required_and_password_pages(self):
        for name in ("dashboard", "workout_today", "nutrition", "progress", "track", "photos", "calendar"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)
        self.assertEqual(self.client.get(reverse("password_reset")).status_code, 200)
        self.assertEqual(self.client.get(reverse("landing")).status_code, 200)
        self.assertEqual(self.client.get(reverse("education_list")).status_code, 200)

    def test_staff_only_trainer(self):
        u = make_user()
        self.client.force_login(u)
        self.assertEqual(self.client.get(reverse("trainer")).status_code, 302)
        u.is_staff = True; u.save()
        self.assertEqual(self.client.get(reverse("trainer")).status_code, 200)


class OnboardingTests(Base):
    def test_full_flow(self):
        u = User.objects.create_user("c", "c@x.com", "pass12345!")
        Profile.objects.create(user=u)
        self.client.force_login(u)
        steps = [
            {"name": "Cara", "age": 30, "gender": "female", "height_cm": 165, "weight_kg": 70, "target_weight_kg": 62},
            {"activity_level": "light", "sleep_hours": 7, "lifestyle": "", "fitness_history": "", "waist_cm": "", "chest_cm": "", "hips_cm": ""},
            {"experience": "beginner", "location": "home", "equipment": ["bodyweight", "bands"], "days_per_week": 3, "session_minutes": 40},
            {"diet": "veg", "dietary_notes": ""},
            {"primary_goal": "fat_loss", "secondary_goal": ""},
        ]
        for i, data in enumerate(steps, 1):
            r = self.client.post(reverse("onboarding_step", args=[i]), data)
            self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        u.profile.refresh_from_db()
        self.assertTrue(u.profile.onboarding_done)
        self.assertTrue(u.profile.calorie_target >= 1200)
        self.assertEqual(u.plans.filter(active=True).count(), 1)
        self.assertEqual(u.diet_plans.filter(active=True).count(), 1)
        self.assertTrue(u.goals.filter(active=True).exists())
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("assessment_result")).status_code, 200)

    def test_validation_and_resume(self):
        u = User.objects.create_user("d", "d@x.com", "pass12345!")
        Profile.objects.create(user=u)
        self.client.force_login(u)
        r = self.client.post(reverse("onboarding_step", args=[1]), {"name": "D", "age": 5, "gender": "male", "height_cm": 10, "weight_kg": 5})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "between")
        self.client.post(reverse("onboarding_step", args=[1]), {"name": "D", "age": 25, "gender": "male", "height_cm": 180, "weight_kg": 80})
        u.profile.refresh_from_db()
        self.assertEqual(u.profile.onboarding_step, 2)
        self.assertEqual(self.client.get(reverse("onboarding")).status_code, 200)  # resumes at step 2

    def test_incomplete_onboarding_redirects(self):
        u = User.objects.create_user("e", "e@x.com", "pass12345!")
        Profile.objects.create(user=u)
        self.client.force_login(u)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("onboarding"))


class EngineTests(Base):
    def test_workout_generation_respects_equipment_and_frequency(self):
        u = make_user("home", location="home", equipment="bodyweight", days_per_week=3, experience="beginner")
        plan = workout_engine.generate_plan(u, 1)
        self.assertEqual(plan.days.count(), 3)
        for d in plan.days.all():
            self.assertTrue(d.items.filter(is_warmup=False).count() >= 3)
            for we in d.items.all():
                self.assertEqual(we.exercise.equipment, "bodyweight") if not we.is_warmup and we.exercise.category.slug != "cardio" else None
                self.assertNotEqual(we.exercise.location, "gym")
        self.assertEqual(workout_engine.generate_plan(u, 2).week_number, 2)
        self.assertEqual(WorkoutPlan.objects.filter(user=u, active=True).count(), 1)

    def test_gym_plan_uses_split(self):
        u = make_user("gym", days_per_week=5, experience="intermediate")
        plan = workout_engine.generate_plan(u, 1)
        self.assertEqual(plan.days.count(), 5)
        self.assertIn("Push", plan.days.first().name)

    def test_progressive_overload(self):
        u = make_user()
        ex = Exercise.objects.get(name="Dumbbell Bench Press")
        s = WorkoutSession.objects.create(user=u, status="done")
        for n in (1, 2, 3):
            SetLog.objects.create(session=s, exercise=ex, set_number=n, reps=12, weight_kg=20, rpe=7)
        w, note = workout_engine.suggest_load(u, ex, "8-12")
        self.assertEqual(w, 22.5)
        self.assertIsNone(workout_engine.suggest_load(make_user("new"), ex, "8-12")[0])

    def test_diet_generation_respects_preference_and_targets(self):
        u = make_user("veg", diet="vegan")
        plan = nutrition_engine.generate_diet(u, 1)
        self.assertEqual(plan.items.values("day_index").distinct().count(), 7)
        self.assertEqual(set(plan.items.values_list("meal_type", flat=True)), {"breakfast", "pre_workout", "lunch", "snack", "post_workout", "dinner"})
        for i in plan.items.select_related("food"):
            self.assertEqual(i.food.diet, "vegan")
        tot = nutrition_engine.day_totals(list(plan.items.filter(day_index=0)))
        self.assertAlmostEqual(tot["calories"], u.profile.calorie_target, delta=u.profile.calorie_target * 0.3)
        nv = make_user("nv", diet="nonveg")
        self.assertTrue(nutrition_engine.generate_diet(nv, 1).items.exists())

    def test_dietary_exclusions(self):
        u = make_user("ex", diet="veg", dietary_notes="no paneer")
        names = set(nutrition_engine.generate_diet(u, 1).items.values_list("food__name", flat=True))
        self.assertFalse(any("Paneer" in n for n in names))


class FlowTests(Base):
    def setUp(self):
        self.u = make_user()
        workout_engine.generate_plan(self.u, 1)
        nutrition_engine.generate_diet(self.u, 1)
        self.client.force_login(self.u)

    def _do_workout(self, weight=20, reps=10):
        day = self.u.plans.first().days.first()
        r = self.client.post(reverse("workout_start", args=[day.pk]))
        s = WorkoutSession.objects.get(user=self.u, status="active")
        self.assertRedirects(r, reverse("workout_session", args=[s.pk]))
        self.assertEqual(self.client.get(reverse("workout_session", args=[s.pk])).status_code, 200)
        we = day.items.filter(is_warmup=False).first()
        for n in (1, 2):
            r = self.client.post(reverse("api_log_set", args=[s.pk]), {"we": we.pk, "set": n, "reps": reps, "weight": weight, "rpe": 8}, content_type="application/json")
            self.assertEqual(r.status_code, 200)
        r = self.client.post(reverse("api_finish", args=[s.pk]), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        return s, r.json(), we

    def test_workout_logging_xp_achievement_pr(self):
        s, data, we = self._do_workout()
        s.refresh_from_db()
        self.assertEqual(s.status, "done")
        self.assertEqual(s.sets.count(), 2)
        self.assertGreater(s.total_volume, 0)
        self.assertTrue(UserAchievement.objects.filter(user=self.u, achievement__code="first-workout").exists())
        self.u.profile.refresh_from_db()
        self.assertGreaterEqual(self.u.profile.xp, 150)
        self.assertEqual(gamification.streak(self.u), 1)
        types = [e["type"] for e in data["fx"]]
        self.assertIn("workout", types); self.assertIn("badge", types)
        # second workout with heavier weight -> PR
        day = self.u.plans.first().days.first()
        self.client.post(reverse("workout_start", args=[day.pk]))
        s2 = WorkoutSession.objects.get(user=self.u, status="active")
        self.client.post(reverse("api_log_set", args=[s2.pk]), {"we": we.pk, "set": 1, "reps": 8, "weight": 30}, content_type="application/json")
        r = self.client.post(reverse("api_finish", args=[s2.pk]), content_type="application/json")
        self.assertIn("pr", [e["type"] for e in r.json()["fx"]])
        self.assertTrue(PersonalRecord.objects.filter(user=self.u, kind="weight", value=30).exists())
        self.assertEqual(self.client.get(reverse("workout_history")).status_code, 200)
        self.assertEqual(self.client.get(reverse("session_detail", args=[s.pk])).status_code, 200)

    def test_skip_and_replace(self):
        day = self.u.plans.first().days.first()
        self.client.post(reverse("workout_start", args=[day.pk]))
        s = WorkoutSession.objects.get(user=self.u, status="active")
        we = day.items.filter(is_warmup=False).first()
        r = self.client.post(reverse("api_log_set", args=[s.pk]), {"we": we.pk, "set": 1, "reps": 0, "weight": 0, "skipped": True}, content_type="application/json")
        self.assertTrue(SetLog.objects.get(session=s).skipped)
        r = self.client.post(reverse("api_replace", args=[s.pk]), {"we": we.pk, "options": 1}, content_type="application/json")
        opts = r.json()["options"]
        self.assertTrue(opts)
        r = self.client.post(reverse("api_replace", args=[s.pk]), {"we": we.pk, "exercise": opts[0]["id"]}, content_type="application/json")
        we.refresh_from_db()
        self.assertEqual(we.exercise_id, opts[0]["id"])

    def test_invalid_set_data_rejected(self):
        day = self.u.plans.first().days.first()
        self.client.post(reverse("workout_start", args=[day.pk]))
        s = WorkoutSession.objects.get(user=self.u, status="active")
        r = self.client.post(reverse("api_log_set", args=[s.pk]), {"we": "x", "set": 1}, content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_meal_logging_and_swap(self):
        food = Food.objects.get(name="Paneer")
        r = self.client.post(reverse("log_meal"), {"food": food.pk, "meal_type": "lunch", "servings": 1.5})
        self.assertEqual(r.status_code, 302)
        log = MealLog.objects.get(user=self.u)
        self.assertEqual(log.calories, round(265 * 1.5))
        self.assertEqual(self.client.get(reverse("nutrition")).status_code, 200)
        self.client.post(reverse("delete_meal_log", args=[log.pk]))
        self.assertFalse(MealLog.objects.exists())
        item = self.u.diet_plans.first().items.first()
        alt = nutrition_engine.substitutes(item.food, self.u.profile)[0]
        self.client.post(reverse("swap_meal_item", args=[item.pk]), {"food": alt.pk})
        item.refresh_from_db()
        self.assertEqual(item.food_id, alt.pk)
        self.assertEqual(self.client.get(reverse("api_substitutes", args=[item.food.pk])).status_code, 200)

    def test_tracking_water_steps_sleep_weight(self):
        def t(kind, value, **kw): return self.client.post(reverse("api_track"), {"kind": kind, "value": value, **kw}, content_type="application/json")
        self.assertEqual(t("water", 500).json()["water"], 500)
        r = t("water", self.u.profile.water_target_ml)
        self.assertIn("xp", [e["type"] for e in r.json()["fx"]])
        self.assertEqual(t("steps", 4000).json()["steps"], 4000)
        self.assertEqual(t("steps", 9000, mode="set").json()["steps"], 9000)
        self.assertEqual(t("sleep", 7.5).json()["sleep"], 7.5)
        self.assertEqual(t("weight", 81.2).status_code, 200)
        self.assertEqual(t("weight", 5).status_code, 400)
        self.assertEqual(t("sleep", 40).status_code, 400)
        self.assertEqual(t("bogus", 1).status_code, 400)
        self.assertEqual(DailyLog.objects.filter(user=self.u).count(), 1)
        self.assertEqual(self.client.get(reverse("track")).status_code, 200)

    def test_streak_logic(self):
        for back in (0, 1, 2):
            WorkoutSession.objects.create(user=self.u, status="done", date=timezone.localdate() - datetime.timedelta(days=back))
        WorkoutSession.objects.create(user=self.u, status="done", date=timezone.localdate() - datetime.timedelta(days=5))
        self.assertEqual(gamification.streak(self.u), 3)
        self.assertEqual(gamification.longest_streak(self.u), 3)

    def test_hydration_hero_and_xp_levels(self):
        for back in range(5):
            DailyLog.objects.create(user=self.u, date=timezone.localdate() - datetime.timedelta(days=back), water_ml=self.u.profile.water_target_ml)
        gamification.check_achievements(self.u)
        self.assertTrue(UserAchievement.objects.filter(user=self.u, achievement__code="hydration-hero").exists())
        p = self.u.profile; p.xp = 0; p.save()
        fx = gamification.award_xp(self.u, "x", 450)
        self.assertIn("levelup", [e["type"] for e in fx])
        self.u.profile.refresh_from_db()
        self.assertEqual(self.u.profile.level, 3)

    def test_charts_calendar_pages(self):
        self._do_workout()
        for m in ("weight", "strength", "frequency", "duration", "calories", "protein", "water", "steps", "sleep", "score", "consistency", "waist"):
            r = self.client.get(reverse("api_chart", args=[m]) + "?range=30")
            self.assertEqual(r.status_code, 200, m)
            self.assertIn("values", r.json())
        for name in ("progress", "calendar", "achievements", "exercise_list", "food_list", "muscles", "notifications", "settings", "assessment_list", "dashboard", "workout_today"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("api_reminders")).status_code, 200)
        self.assertEqual(self.client.get(reverse("api_muscle", args=["chest"])).status_code, 200)
        self.assertContains(self.client.get(reverse("exercise_list") + "?muscle=chest&equipment=dumbbells&difficulty=beginner"), "Dumbbell Bench Press")
        self.assertContains(self.client.get(reverse("food_list") + "?diet=vegan&min_protein=15"), "Tofu")

    def test_coach_varied_and_contextual(self):
        msgs = coach.refresh(self.u)
        self.assertTrue(any(m.kind == "welcome" for m in msgs))
        WorkoutSession.objects.create(user=self.u, status="done", date=timezone.localdate() - datetime.timedelta(days=6))
        DailyLog.objects.create(user=self.u, sleep_hours=4.5)
        kinds = {m.kind for m in coach.refresh(self.u)}
        self.assertTrue({"missed", "sleep"} & kinds)
        self.assertEqual(CoachRecommendation.objects.filter(user=self.u, kind="missed").count(), 1)  # no same-day duplicates
        coach.refresh(self.u)
        self.assertEqual(CoachRecommendation.objects.filter(user=self.u, kind="missed").count(), 1)

    def test_empty_states_dont_break(self):
        u = make_user("fresh")
        self.client.force_login(u)
        for name in ("dashboard", "progress", "assessment_list", "calendar", "workout_history", "photos", "achievements", "nutrition", "workout_today"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("api_chart", args=["weight"])).json()["values"], [])


class AssessmentTests(Base):
    def setUp(self):
        self.u = make_user(days_per_week=3)
        workout_engine.generate_plan(self.u, 1)
        nutrition_engine.generate_diet(self.u, 1)

    def _good_week(self):
        t = timezone.localdate()
        plan = self.u.plans.first()
        for i, d in enumerate(plan.days.all()):
            s = WorkoutSession.objects.create(user=self.u, day=d, status="done", date=t - datetime.timedelta(days=i), duration_sec=2700, total_volume=3000)
            we = d.items.filter(is_warmup=False).first()
            SetLog.objects.create(session=s, exercise=we.exercise, set_number=1, reps=10, weight_kg=20, rpe=7)
        for back in range(7):
            day = t - datetime.timedelta(days=back)
            DailyLog.objects.create(user=self.u, date=day, water_ml=self.u.profile.water_target_ml, steps=9000, sleep_hours=8)
            for m in ("breakfast", "lunch", "dinner"):
                MealLog.objects.create(user=self.u, date=day, meal_type=m, food=Food.objects.get(name="Chicken breast (grilled)"), servings=3.0)

    def test_scores_and_adaptation_after_good_week(self):
        self._good_week()
        before = self.u.profile.volume_mod
        a, fx = assessment.run_weekly(self.u)
        self.u.profile.refresh_from_db()
        self.assertGreaterEqual(a.workout_score, 85)
        self.assertGreater(a.overall, 60)
        self.assertEqual(self.u.profile.volume_mod, before + 1)
        self.assertTrue(any("volume" in c.lower() for c in a.adaptations))
        self.assertEqual(WorkoutPlan.objects.filter(user=self.u, active=True).get().week_number, 2)
        self.assertEqual(DietPlan.objects.filter(user=self.u, active=True).get().week_number, 2)
        self.assertEqual(WorkoutPlan.objects.get(user=self.u, week_number=2).adaptation_notes, a.adaptations)
        self.assertTrue(UserAchievement.objects.filter(user=self.u, achievement__code="first-week").exists())
        sets_w1 = self.u.plans.get(week_number=1).days.first().items.filter(is_warmup=False).first().sets
        sets_w2 = self.u.plans.get(week_number=2).days.first().items.filter(is_warmup=False).first().sets
        self.assertGreaterEqual(sets_w2, sets_w1)

    def test_bad_week_reduces_load_and_frequency(self):
        a, _ = assessment.run_weekly(self.u)  # nothing logged
        self.u.profile.refresh_from_db()
        self.assertEqual(a.workout_score, 0)
        self.assertEqual(self.u.profile.volume_mod, -1)
        self.assertEqual(self.u.profile.days_per_week, 2)
        self.assertEqual(self.u.plans.get(week_number=2).days.count(), 2)
        self.assertTrue(any("sparse" in c for c in a.adaptations))

    def test_calorie_adaptation_for_stalled_fat_loss(self):
        self._good_week()
        t = timezone.localdate()
        BodyMeasurement.objects.create(user=self.u, date=t - datetime.timedelta(days=7), weight_kg=82)
        BodyMeasurement.objects.create(user=self.u, date=t, weight_kg=82)
        cal0 = self.u.profile.calorie_target
        a, _ = assessment.run_weekly(self.u)
        self.u.profile.refresh_from_db()
        self.assertEqual(self.u.profile.calorie_adjust, -100)
        self.assertEqual(self.u.profile.calorie_target, cal0 - 100)
        self.assertTrue(any("Calories -100" in c for c in a.adaptations))

    def test_history_and_views(self):
        self._good_week()
        self.client.force_login(self.u)
        r = self.client.post(reverse("assessment_run"))
        self.assertRedirects(r, reverse("assessment_detail", args=[1]))
        self.assertContains(self.client.get(reverse("assessment_detail", args=[1])), "How next week was adapted")
        self.assertEqual(self.client.get(reverse("assessment_list") + "?a=1&b=1").status_code, 200)
        self.assertTrue(PersonalRecord.objects.filter(user=self.u, kind="score").exists())
        self.assertEqual(self.client.get(reverse("workout_today")).status_code, 200)


class IsolationTests(Base):
    def setUp(self):
        self.a, self.b = make_user("ann"), make_user("ben")
        for u in (self.a, self.b):
            workout_engine.generate_plan(u, 1); nutrition_engine.generate_diet(u, 1)
        self.client.force_login(self.b)

    def test_cannot_touch_other_users_data(self):
        day = self.a.plans.first().days.first()
        self.assertEqual(self.client.get(reverse("workout_day", args=[day.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("workout_start", args=[day.pk])).status_code, 404)
        s = WorkoutSession.objects.create(user=self.a, day=day)
        we = day.items.first()
        for name in ("api_log_set", "api_finish", "api_replace"):
            self.assertEqual(self.client.post(reverse(name, args=[s.pk]), {"we": we.pk, "set": 1}, content_type="application/json").status_code, 404, name)
        self.assertEqual(self.client.get(reverse("workout_session", args=[s.pk])).status_code, 404)
        meal = MealLog.objects.create(user=self.a, meal_type="lunch", food=Food.objects.first())
        self.client.post(reverse("delete_meal_log", args=[meal.pk]))
        self.assertTrue(MealLog.objects.filter(pk=meal.pk).exists())
        item = self.a.diet_plans.first().items.first()
        self.assertEqual(self.client.post(reverse("swap_meal_item", args=[item.pk]), {"food": Food.objects.first().pk}).status_code, 404)
        WeeklyAssessment.objects.create(user=self.a, week_number=1, start_date=timezone.localdate(), end_date=timezone.localdate())
        self.assertEqual(self.client.get(reverse("assessment_detail", args=[1])).status_code, 404)

    def test_photos_are_private(self):
        import io, tempfile
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        buf = io.BytesIO(); Image.new("RGB", (20, 20), "red").save(buf, "PNG")
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            self.client.force_login(self.a)
            r = self.client.post(reverse("photos"), {"image": SimpleUploadedFile("p.png", buf.getvalue(), "image/png"), "date": timezone.localdate()})
            self.assertEqual(r.status_code, 302)
            ph = ProgressPhoto.objects.get(user=self.a)
            self.assertEqual(self.client.get(reverse("photo_file", args=[ph.pk])).status_code, 200)
            bad = self.client.post(reverse("photos"), {"image": SimpleUploadedFile("x.txt", b"nope", "text/plain"), "date": timezone.localdate()})
            self.assertEqual(bad.status_code, 200)
            self.client.force_login(self.b)
            self.assertEqual(self.client.get(reverse("photo_file", args=[ph.pk])).status_code, 404)
            self.client.post(reverse("photo_delete", args=[ph.pk]))
            self.assertTrue(ProgressPhoto.objects.filter(pk=ph.pk).exists())

    def test_chart_data_isolated(self):
        BodyMeasurement.objects.create(user=self.a, weight_kg=99)
        self.assertEqual(self.client.get(reverse("api_chart", args=["weight"]) + "?range=all").json()["values"], [])


class SeedTests(Base):
    def test_seed_idempotent_and_substantial(self):
        n = Exercise.objects.count()
        call_command("seed_data", verbosity=0)
        self.assertEqual(Exercise.objects.count(), n)
        self.assertGreaterEqual(n, 50)
        self.assertGreaterEqual(Food.objects.count(), 60)
        self.assertTrue({"first-workout", "streak-7", "personal-record", "hydration-hero", "consistency-champion", "goal-milestone", "first-week"} <= set(Achievement.objects.values_list("code", flat=True)))
        self.assertGreaterEqual(EducationalContent.objects.count(), 12)
        for diet in ("vegan", "veg", "nonveg"):
            self.assertTrue(Food.objects.filter(role="protein").exists())
