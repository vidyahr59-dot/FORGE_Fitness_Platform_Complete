from django.contrib import admin
from .models import *


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "primary_goal", "recommended_goal", "experience", "diet", "days_per_week", "xp", "onboarding_done")
    list_filter = ("primary_goal", "experience", "diet", "location", "onboarding_done")
    search_fields = ("user__username", "user__email", "user__first_name")
    fieldsets = (("User", {"fields": ("user", "onboarding_done", "onboarding_step")}),
                 ("Body", {"fields": ("age", "gender", "height_cm", "weight_kg", "target_weight_kg", "waist_cm", "chest_cm", "hips_cm")}),
                 ("Training", {"fields": ("activity_level", "experience", "location", "equipment", "days_per_week", "session_minutes", "primary_goal", "secondary_goal")}),
                 ("Nutrition", {"fields": ("diet", "dietary_notes", "bmi", "bmr", "tdee", "recommended_goal", "calorie_target", "protein_g", "carbs_g", "fat_g")}),
                 ("Adaptive state", {"fields": ("volume_mod", "intensity_mod", "calorie_adjust", "xp")}))


class MilestoneInline(admin.TabularInline):
    model = Milestone
    extra = 0


@admin.register(FitnessGoal)
class GoalAdmin(admin.ModelAdmin):
    list_display = ("user", "kind", "start_weight", "target_weight", "target_date", "active")
    list_filter = ("kind", "active")
    inlines = [MilestoneInline]


@admin.register(ExerciseCategory)
class CatAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "primary_muscle", "equipment", "difficulty", "location", "is_compound")
    list_filter = ("category", "primary_muscle", "equipment", "difficulty", "location")
    search_fields = ("name", "primary_muscle", "instructions")
    filter_horizontal = ("alternatives",)
    fieldsets = (("Basics", {"fields": ("name", "category", "primary_muscle", "secondary_muscles", "equipment", "difficulty", "location", "goals", "is_compound")}),
                 ("Prescription", {"fields": ("sets", "reps", "duration_sec", "rest_sec", "kcal_per_min")}),
                 ("Coaching", {"fields": ("instructions", "common_mistakes", "safety", "progression", "alternatives", "media_url")}))


class WEInline(admin.TabularInline):
    model = WorkoutExercise
    extra = 0


@admin.register(WorkoutDay)
class DayAdmin(admin.ModelAdmin):
    list_display = ("name", "plan", "weekday", "difficulty")
    inlines = [WEInline]


@admin.register(WorkoutPlan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ("user", "week_number", "start_date", "active")
    list_filter = ("active",)
    search_fields = ("user__username",)


class MealItemInline(admin.TabularInline):
    model = MealItem
    extra = 0


@admin.register(DietPlan)
class DietPlanAdmin(admin.ModelAdmin):
    list_display = ("user", "week_number", "calories", "protein_g", "active")
    list_filter = ("active",)
    inlines = [MealItemInline]


@admin.register(Food)
class FoodAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "diet", "serving", "calories", "protein", "carbs", "fat")
    list_filter = ("category", "diet", "role")
    search_fields = ("name", "category")


@admin.register(Achievement)
class AchAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "xp", "icon")


@admin.register(Challenge)
class ChAdmin(admin.ModelAdmin):
    list_display = ("name", "metric", "target", "days", "xp", "active")
    list_filter = ("metric", "active")


@admin.register(EducationalContent)
class EduAdmin(admin.ModelAdmin):
    list_display = ("title", "topic", "read_minutes", "order")
    list_filter = ("topic",)
    search_fields = ("title", "body")
    prepopulated_fields = {"slug": ("title",)}


@admin.register(WeeklyAssessment)
class WAAdmin(admin.ModelAdmin):
    list_display = ("user", "week_number", "overall", "workout_score", "nutrition_score", "recovery_score", "consistency_score")
    list_filter = ("week_number",)
    search_fields = ("user__username",)


@admin.register(WorkoutSession)
class SessAdmin(admin.ModelAdmin):
    list_display = ("user", "date", "status", "duration_sec", "calories")
    list_filter = ("status", "date")


for m in (BodyMeasurement, MealLog, DailyLog, PersonalRecord, UserAchievement, UserChallenge, CoachRecommendation, Notification, SetLog, ProgressPhoto):
    admin.site.register(m)
