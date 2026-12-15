import math
from django.conf import settings
from django.db import models
from django.utils import timezone

U = settings.AUTH_USER_MODEL

GENDERS = [("male", "Male"), ("female", "Female"), ("other", "Other / prefer not to say")]
ACTIVITY = [("sedentary", "Sedentary (desk job, little exercise)"), ("light", "Lightly active"),
            ("moderate", "Moderately active"), ("very", "Very active"), ("extreme", "Athlete / physical job")]
EXPERIENCE = [("beginner", "Beginner"), ("intermediate", "Intermediate"), ("advanced", "Advanced")]
LOCATIONS = [("home", "Home"), ("gym", "Gym"), ("both", "Both")]
DIETS = [("veg", "Vegetarian"), ("vegan", "Vegan"), ("nonveg", "Non-vegetarian")]
GOALS = [("fat_loss", "Fat loss / cut"), ("lean_bulk", "Lean bulk"), ("muscle_gain", "Muscle gain / bulk"),
         ("recomp", "Body recomposition"), ("maintenance", "Maintenance"), ("strength", "Strength"),
         ("general", "General fitness")]
EQUIPMENT = [("bodyweight", "Bodyweight only"), ("dumbbells", "Dumbbells"), ("barbell", "Barbell & rack"),
             ("machines", "Gym machines / cables"), ("bands", "Resistance bands"), ("kettlebell", "Kettlebell"),
             ("pullup_bar", "Pull-up bar"), ("bench", "Bench")]
MEALS = [("breakfast", "Breakfast"), ("pre_workout", "Pre-workout"), ("lunch", "Lunch"), ("snack", "Snack"),
         ("post_workout", "Post-workout"), ("dinner", "Dinner")]


class Profile(models.Model):
    user = models.OneToOneField(U, on_delete=models.CASCADE, related_name="profile")
    onboarding_step = models.PositiveSmallIntegerField(default=1)
    onboarding_done = models.BooleanField(default=False)
    age = models.PositiveSmallIntegerField(null=True, blank=True)
    gender = models.CharField(max_length=10, choices=GENDERS, default="male")
    height_cm = models.FloatField(null=True, blank=True)
    weight_kg = models.FloatField(null=True, blank=True)
    target_weight_kg = models.FloatField(null=True, blank=True)
    activity_level = models.CharField(max_length=10, choices=ACTIVITY, default="light")
    experience = models.CharField(max_length=14, choices=EXPERIENCE, default="beginner")
    location = models.CharField(max_length=5, choices=LOCATIONS, default="home")
    equipment = models.CharField(max_length=200, blank=True, default="bodyweight")
    days_per_week = models.PositiveSmallIntegerField(default=3)
    session_minutes = models.PositiveSmallIntegerField(default=45)
    diet = models.CharField(max_length=6, choices=DIETS, default="veg")
    dietary_notes = models.CharField(max_length=200, blank=True)
    lifestyle = models.CharField(max_length=200, blank=True)
    sleep_hours = models.FloatField(default=7)
    waist_cm = models.FloatField(null=True, blank=True)
    chest_cm = models.FloatField(null=True, blank=True)
    hips_cm = models.FloatField(null=True, blank=True)
    fitness_history = models.TextField(blank=True)
    primary_goal = models.CharField(max_length=12, choices=GOALS, default="general")
    secondary_goal = models.CharField(max_length=12, choices=GOALS, blank=True)
    # computed assessment (estimates, never medical advice)
    bmi = models.FloatField(null=True, blank=True)
    bmr = models.FloatField(null=True, blank=True)
    tdee = models.FloatField(null=True, blank=True)
    recommended_goal = models.CharField(max_length=12, choices=GOALS, blank=True)
    calorie_target = models.PositiveIntegerField(null=True, blank=True)
    protein_g = models.PositiveIntegerField(null=True, blank=True)
    carbs_g = models.PositiveIntegerField(null=True, blank=True)
    fat_g = models.PositiveIntegerField(null=True, blank=True)
    water_target_ml = models.PositiveIntegerField(default=2500)
    steps_target = models.PositiveIntegerField(default=8000)
    # adaptive state
    volume_mod = models.SmallIntegerField(default=0)       # -2..+2 extra sets per main exercise
    intensity_mod = models.SmallIntegerField(default=0)    # -1..+1
    calorie_adjust = models.SmallIntegerField(default=0)   # cumulative kcal adaptation
    # gamification
    xp = models.PositiveIntegerField(default=0)
    # reminders (local times, fired by the browser Notification API)
    remind_workout = models.TimeField(null=True, blank=True)
    remind_water = models.BooleanField(default=True)
    remind_meals = models.BooleanField(default=True)
    remind_sleep = models.TimeField(null=True, blank=True)
    remind_weighin = models.BooleanField(default=True)

    def __str__(self):
        return f"Profile<{self.user}>"

    @property
    def level(self):
        return 1 + int(math.sqrt(self.xp / 100))

    @property
    def level_floor(self):
        return 100 * (self.level - 1) ** 2

    @property
    def level_ceiling(self):
        return 100 * self.level ** 2

    @property
    def level_pct(self):
        span = self.level_ceiling - self.level_floor
        return int(100 * (self.xp - self.level_floor) / span) if span else 0

    @property
    def equipment_list(self):
        return [e for e in self.equipment.split(",") if e]

    @property
    def display_name(self):
        return self.user.first_name or self.user.username


class FitnessGoal(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="goals")
    kind = models.CharField(max_length=12, choices=GOALS)
    start_weight = models.FloatField(null=True, blank=True)
    target_weight = models.FloatField(null=True, blank=True)
    start_date = models.DateField(default=timezone.localdate)
    target_date = models.DateField(null=True, blank=True)
    active = models.BooleanField(default=True)
    notes = models.CharField(max_length=250, blank=True)

    def __str__(self):
        return f"{self.user} - {self.get_kind_display()}"


class Milestone(models.Model):
    goal = models.ForeignKey(FitnessGoal, on_delete=models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=120)
    target_weight = models.FloatField(null=True, blank=True)
    target_date = models.DateField(null=True, blank=True)
    reached = models.BooleanField(default=False)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order"]


class BodyMeasurement(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="measurements")
    date = models.DateField(default=timezone.localdate)
    weight_kg = models.FloatField(null=True, blank=True)
    waist_cm = models.FloatField(null=True, blank=True)
    chest_cm = models.FloatField(null=True, blank=True)
    hips_cm = models.FloatField(null=True, blank=True)
    arm_cm = models.FloatField(null=True, blank=True)

    class Meta:
        ordering = ["-date", "-id"]


class ExerciseCategory(models.Model):
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(unique=True)

    class Meta:
        verbose_name_plural = "exercise categories"

    def __str__(self):
        return self.name


class Exercise(models.Model):
    name = models.CharField(max_length=100, unique=True)
    category = models.ForeignKey(ExerciseCategory, on_delete=models.PROTECT, related_name="exercises")
    primary_muscle = models.CharField(max_length=20)
    secondary_muscles = models.CharField(max_length=120, blank=True)
    equipment = models.CharField(max_length=20, default="bodyweight")
    difficulty = models.CharField(max_length=14, choices=EXPERIENCE, default="beginner")
    location = models.CharField(max_length=5, choices=LOCATIONS, default="both")
    goals = models.CharField(max_length=120, blank=True, help_text="comma separated goal keys")
    is_compound = models.BooleanField(default=False)
    instructions = models.TextField()
    sets = models.PositiveSmallIntegerField(default=3)
    reps = models.CharField(max_length=12, default="8-12")
    duration_sec = models.PositiveSmallIntegerField(default=0, help_text="for timed exercises")
    rest_sec = models.PositiveSmallIntegerField(default=60)
    kcal_per_min = models.FloatField(default=5)
    common_mistakes = models.TextField(blank=True)
    safety = models.TextField(blank=True)
    alternatives = models.ManyToManyField("self", blank=True)
    progression = models.TextField(blank=True)
    media_url = models.URLField(blank=True, help_text="optional remote demo; app works without it")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def secondary_list(self):
        return [m.strip() for m in self.secondary_muscles.split(",") if m.strip()]

    @property
    def mistakes_list(self):
        return [m for m in self.common_mistakes.split("|") if m]

    @property
    def is_timed(self):
        return self.duration_sec > 0


class WorkoutPlan(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="plans")
    week_number = models.PositiveSmallIntegerField(default=1)
    start_date = models.DateField(default=timezone.localdate)
    active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    adaptation_notes = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-week_number"]


class WorkoutDay(models.Model):
    plan = models.ForeignKey(WorkoutPlan, on_delete=models.CASCADE, related_name="days")
    index = models.PositiveSmallIntegerField()
    name = models.CharField(max_length=60)
    focus = models.CharField(max_length=120)
    weekday = models.PositiveSmallIntegerField(default=0, help_text="0=Mon")
    difficulty = models.CharField(max_length=14, default="beginner")

    class Meta:
        ordering = ["index"]

    @property
    def estimated_minutes(self):
        total = 0
        for we in self.items.all():
            work = (we.exercise.duration_sec or 40) if we.is_warmup else (we.exercise.duration_sec or 40)
            total += we.sets * (work + we.rest_sec) / 60
        return int(round(total))

    @property
    def target_muscles(self):
        seen = []
        for we in self.items.all():
            if not we.is_warmup and we.exercise.primary_muscle not in seen:
                seen.append(we.exercise.primary_muscle)
        return seen


class WorkoutExercise(models.Model):
    day = models.ForeignKey(WorkoutDay, on_delete=models.CASCADE, related_name="items")
    exercise = models.ForeignKey(Exercise, on_delete=models.PROTECT)
    order = models.PositiveSmallIntegerField(default=0)
    sets = models.PositiveSmallIntegerField(default=3)
    reps = models.CharField(max_length=12, default="10")
    rest_sec = models.PositiveSmallIntegerField(default=60)
    target_weight = models.FloatField(null=True, blank=True)
    intensity_note = models.CharField(max_length=140, blank=True)
    is_warmup = models.BooleanField(default=False)

    class Meta:
        ordering = ["order"]


class WorkoutSession(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="sessions")
    day = models.ForeignKey(WorkoutDay, null=True, blank=True, on_delete=models.SET_NULL)
    date = models.DateField(default=timezone.localdate)
    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_sec = models.PositiveIntegerField(default=0)
    calories = models.PositiveIntegerField(default=0)
    total_volume = models.FloatField(default=0)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    notes = models.CharField(max_length=250, blank=True)
    status = models.CharField(max_length=10, default="active")  # active / done

    class Meta:
        ordering = ["-started_at"]


class SetLog(models.Model):
    session = models.ForeignKey(WorkoutSession, on_delete=models.CASCADE, related_name="sets")
    exercise = models.ForeignKey(Exercise, on_delete=models.PROTECT)
    workout_exercise = models.ForeignKey(WorkoutExercise, null=True, blank=True, on_delete=models.SET_NULL)
    set_number = models.PositiveSmallIntegerField(default=1)
    reps = models.PositiveSmallIntegerField(default=0)
    weight_kg = models.FloatField(default=0)
    duration_sec = models.PositiveSmallIntegerField(default=0)
    rpe = models.PositiveSmallIntegerField(null=True, blank=True)
    skipped = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]


class Food(models.Model):
    name = models.CharField(max_length=100, unique=True)
    category = models.CharField(max_length=30)
    diet = models.CharField(max_length=6, choices=DIETS, default="veg")  # least-restrictive diet that can eat it
    serving = models.CharField(max_length=50)
    calories = models.FloatField()
    protein = models.FloatField()
    carbs = models.FloatField()
    fat = models.FloatField()
    fiber = models.FloatField(default=0)
    micronutrients = models.CharField(max_length=140, blank=True)
    meal_types = models.CharField(max_length=120, default="lunch,dinner")
    role = models.CharField(max_length=10, default="carb")  # protein / carb / fat / veg / mixed
    allergens = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def allowed_for(self, diet):
        order = {"vegan": 0, "veg": 1, "nonveg": 2}
        return order[self.diet] <= order[diet]


class DietPlan(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="diet_plans")
    week_number = models.PositiveSmallIntegerField(default=1)
    active = models.BooleanField(default=True)
    calories = models.PositiveIntegerField()
    protein_g = models.PositiveIntegerField()
    carbs_g = models.PositiveIntegerField()
    fat_g = models.PositiveIntegerField()
    notes = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-week_number"]


class MealItem(models.Model):
    plan = models.ForeignKey(DietPlan, on_delete=models.CASCADE, related_name="items")
    day_index = models.PositiveSmallIntegerField()  # 0-6
    meal_type = models.CharField(max_length=14, choices=MEALS)
    food = models.ForeignKey(Food, on_delete=models.PROTECT)
    servings = models.FloatField(default=1)

    class Meta:
        ordering = ["day_index", "id"]

    @property
    def calories(self): return round(self.food.calories * self.servings)
    @property
    def protein(self): return round(self.food.protein * self.servings, 1)
    @property
    def carbs(self): return round(self.food.carbs * self.servings, 1)
    @property
    def fat(self): return round(self.food.fat * self.servings, 1)


class MealLog(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="meal_logs")
    date = models.DateField(default=timezone.localdate)
    meal_type = models.CharField(max_length=14, choices=MEALS)
    food = models.ForeignKey(Food, on_delete=models.PROTECT)
    servings = models.FloatField(default=1)
    from_plan = models.BooleanField(default=False)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def calories(self): return round(self.food.calories * self.servings)
    @property
    def protein(self): return round(self.food.protein * self.servings, 1)
    @property
    def carbs(self): return round(self.food.carbs * self.servings, 1)
    @property
    def fat(self): return round(self.food.fat * self.servings, 1)


class DailyLog(models.Model):
    """Water, steps and sleep for one day (one normalized row per user per day)."""
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="daily_logs")
    date = models.DateField(default=timezone.localdate)
    water_ml = models.PositiveIntegerField(default=0)
    steps = models.PositiveIntegerField(default=0)
    sleep_hours = models.FloatField(null=True, blank=True)
    xp_water = models.BooleanField(default=False)
    xp_steps = models.BooleanField(default=False)

    class Meta:
        unique_together = ("user", "date")
        ordering = ["-date"]


class ProgressPhoto(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="progress/%Y/%m/")
    date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-date", "-id"]


class PersonalRecord(models.Model):
    KINDS = [("weight", "Heaviest lift"), ("reps", "Most reps"), ("duration", "Longest workout"),
             ("streak", "Longest streak"), ("score", "Highest weekly score")]
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="records")
    kind = models.CharField(max_length=10, choices=KINDS)
    exercise = models.ForeignKey(Exercise, null=True, blank=True, on_delete=models.CASCADE)
    value = models.FloatField()
    date = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["-date"]


class Achievement(models.Model):
    code = models.SlugField(unique=True)
    name = models.CharField(max_length=60)
    description = models.CharField(max_length=200)
    icon = models.CharField(max_length=4, default="🏅")
    xp = models.PositiveIntegerField(default=50)

    def __str__(self):
        return self.name


class UserAchievement(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="achievements")
    achievement = models.ForeignKey(Achievement, on_delete=models.CASCADE)
    unlocked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("user", "achievement")
        ordering = ["-unlocked_at"]


class Challenge(models.Model):
    METRICS = [("workouts", "Workouts completed"), ("water_days", "Days hitting water goal"),
               ("step_days", "Days hitting step goal"), ("meal_days", "Days logging meals")]
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=200)
    metric = models.CharField(max_length=12, choices=METRICS)
    target = models.PositiveSmallIntegerField()
    days = models.PositiveSmallIntegerField(default=7)
    xp = models.PositiveIntegerField(default=100)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class UserChallenge(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="challenges")
    challenge = models.ForeignKey(Challenge, on_delete=models.CASCADE)
    start_date = models.DateField(default=timezone.localdate)
    progress = models.PositiveSmallIntegerField(default=0)
    completed = models.BooleanField(default=False)

    class Meta:
        unique_together = ("user", "challenge", "start_date")


class WeeklyAssessment(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="assessments")
    week_number = models.PositiveSmallIntegerField()
    start_date = models.DateField()
    end_date = models.DateField()
    overall = models.PositiveSmallIntegerField(default=0)
    workout_score = models.PositiveSmallIntegerField(default=0)
    strength_score = models.PositiveSmallIntegerField(default=0)
    nutrition_score = models.PositiveSmallIntegerField(default=0)
    recovery_score = models.PositiveSmallIntegerField(default=0)
    consistency_score = models.PositiveSmallIntegerField(default=0)
    metrics = models.JSONField(default=dict)
    did_well = models.JSONField(default=list)
    improve = models.JSONField(default=list)
    adaptations = models.JSONField(default=list)
    next_focus = models.CharField(max_length=250, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-week_number", "-created_at"]
        unique_together = ("user", "week_number")


class CoachRecommendation(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="coach_msgs")
    kind = models.CharField(max_length=30)
    message = models.TextField()
    action_label = models.CharField(max_length=40, blank=True)
    action_url = models.CharField(max_length=80, blank=True)
    priority = models.PositiveSmallIntegerField(default=5)
    created_at = models.DateTimeField(default=timezone.now)
    date = models.DateField(default=timezone.localdate)

    class Meta:
        ordering = ["priority", "-created_at"]


class Notification(models.Model):
    user = models.ForeignKey(U, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=80)
    body = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]


class EducationalContent(models.Model):
    slug = models.SlugField(unique=True)
    title = models.CharField(max_length=100)
    topic = models.CharField(max_length=40)
    summary = models.CharField(max_length=200)
    body = models.TextField()
    read_minutes = models.PositiveSmallIntegerField(default=3)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "title"]

    def __str__(self):
        return self.title
