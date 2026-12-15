from django.core.management.base import BaseCommand
from fitness.models import *
from fitness.seed_content import CATEGORIES, EXERCISES, FOODS, ACHIEVEMENTS, CHALLENGES, ARTICLES
from django.utils.text import slugify


class Command(BaseCommand):
    help = "Populate exercises, foods, achievements, challenges and articles (safe to re-run)."

    def handle(self, *a, **kw):
        cats = {}
        for name in CATEGORIES:
            cats[slugify(name)], _ = ExerciseCategory.objects.get_or_create(slug=slugify(name), defaults={"name": name})
        for row in EXERCISES:
            (name, cat, prim, sec, eq, diff, loc, comp, sets, reps, dur, rest, kcal, ins, mist, safe) = row
            goals = "strength,muscle_gain,lean_bulk,recomp,fat_loss,general,maintenance" if comp else "muscle_gain,lean_bulk,recomp,fat_loss,general,maintenance"
            prog = {"beginner": "Add 1-2 reps per set each week, then increase load or move to a harder variation.",
                    "intermediate": "Use double progression: reach the top of the rep range on all sets, then add the smallest load jump.",
                    "advanced": "Cycle intensity across weeks; add load, pauses or tempo work once top reps are mastered."}[diff]
            Exercise.objects.update_or_create(name=name, defaults=dict(
                category=cats[slugify(cat)], primary_muscle=prim, secondary_muscles=sec, equipment=eq, difficulty=diff, location=loc, goals=goals,
                is_compound=bool(comp), sets=sets, reps=reps, duration_sec=dur, rest_sec=rest, kcal_per_min=kcal, instructions=ins,
                common_mistakes=mist, safety=safe, progression=prog))
        for ex in Exercise.objects.all():  # alternatives: same muscle, easy-to-find swaps
            same = Exercise.objects.filter(primary_muscle=ex.primary_muscle, category=ex.category).exclude(pk=ex.pk)[:4]
            ex.alternatives.set(same)
        for f in FOODS:
            n, cat, diet, serv, cal, p, c, fat, fib, micro, meals, role = f
            Food.objects.update_or_create(name=n, defaults=dict(category=cat, diet=diet, serving=serv, calories=cal, protein=p, carbs=c, fat=fat,
                                                                 fiber=fib, micronutrients=micro, meal_types=meals, role=role))
        for code, name, desc, icon, xp in ACHIEVEMENTS:
            Achievement.objects.update_or_create(code=code, defaults=dict(name=name, description=desc, icon=icon, xp=xp))
        for name, desc, metric, target, days, xp in CHALLENGES:
            Challenge.objects.update_or_create(name=name, defaults=dict(description=desc, metric=metric, target=target, days=days, xp=xp))
        for i, (slug, title, topic, summary, body) in enumerate(ARTICLES):
            EducationalContent.objects.update_or_create(slug=slug, defaults=dict(title=title, topic=topic, summary=summary, body=body, order=i,
                                                                                 read_minutes=max(2, len(body.split()) // 180 + 1)))
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {Exercise.objects.count()} exercises, {Food.objects.count()} foods, {Achievement.objects.count()} achievements, "
            f"{Challenge.objects.count()} challenges, {EducationalContent.objects.count()} articles."))
