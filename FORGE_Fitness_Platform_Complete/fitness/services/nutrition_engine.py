"""Weekly diet generation from calorie/macro targets, goal and diet preference."""
import random
from ..models import DietPlan, MealItem, Food, MealLog

SPLIT = {"breakfast": .22, "pre_workout": .08, "lunch": .30, "snack": .10, "post_workout": .10, "dinner": .20}


def foods_for(profile, meal_type=None):
    qs = [f for f in Food.objects.all() if f.allowed_for(profile.diet)]
    notes = [n.strip().lower() for n in profile.dietary_notes.split(',') if n.strip()]
    for n in notes:  # "no peanuts" / "avoid dairy" style exclusions
        word = n.replace("no ", "").replace("avoid ", "").strip()
        if n.startswith(("no ", "avoid ")) and word:
            qs = [f for f in qs if word not in (f.name + " " + f.allergens + " " + f.category).lower()]
    if meal_type:
        qs = [f for f in qs if meal_type in f.meal_types.split(",")]
    return qs


def generate_diet(user, week_number=1):
    p = user.profile
    DietPlan.objects.filter(user=user, active=True).update(active=False)
    plan = DietPlan.objects.create(user=user, week_number=week_number, calories=p.calorie_target, protein_g=p.protein_g,
                                   carbs_g=p.carbs_g, fat_g=p.fat_g,
                                   notes=[f"Targets: {p.calorie_target} kcal, {p.protein_g} g protein, {p.carbs_g} g carbs, {p.fat_g} g fat (estimates)."])
    for day in range(7):
        rng = random.Random(user.pk * 77 + week_number * 11 + day)
        for meal, share in SPLIT.items():
            pool = foods_for(p, meal)
            if not pool:
                continue
            target_cal = p.calorie_target * share
            prots = [f for f in pool if f.role in ("protein", "mixed")] or pool
            carbs = [f for f in pool if f.role in ("carb", "mixed", "veg", "fat")] or pool
            chosen = [rng.choice(prots)]
            second = rng.choice([f for f in carbs if f != chosen[0]] or carbs)
            if second != chosen[0]:
                chosen.append(second)
            if meal in ("lunch", "dinner"):
                veg = [f for f in pool if f.role == "veg" and f not in chosen]
                if veg:
                    chosen.append(rng.choice(veg))
            base = sum(f.calories for f in chosen) or 1
            scale = max(0.5, min(target_cal / base, 3.0))
            for f in chosen:
                MealItem.objects.create(plan=plan, day_index=day, meal_type=meal, food=f, servings=round(scale * 2) / 2 or 0.5)
    return plan


def day_totals(items):
    return {"calories": round(sum(i.calories for i in items)), "protein": round(sum(i.protein for i in items)),
            "carbs": round(sum(i.carbs for i in items)), "fat": round(sum(i.fat for i in items))}


def logged_totals(user, date):
    logs = list(MealLog.objects.filter(user=user, date=date).select_related("food"))
    t = day_totals(logs)
    t["count"] = len(logs)
    return t


def substitutes(food, profile, limit=6):
    """Foods of the same role/category near the same calories that fit the diet."""
    cands = [f for f in Food.objects.exclude(pk=food.pk) if f.allowed_for(profile.diet) and (f.role == food.role or f.category == food.category)]
    cands.sort(key=lambda f: abs(f.calories - food.calories) + abs(f.protein - food.protein) * 3)
    return cands[:limit]
