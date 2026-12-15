"""Body metric estimates. All numbers are ESTIMATES, not medical diagnoses."""
import datetime

ACTIVITY_FACTORS = {"sedentary": 1.2, "light": 1.375, "moderate": 1.55, "very": 1.725, "extreme": 1.9}
DISCLAIMER = ("These figures are estimates from standard population formulas, not a medical diagnosis. "
              "Consult a doctor before starting a new exercise or nutrition programme, especially with a "
              "medical condition, injury, pregnancy, or if you are under 18.")


def bmi(weight_kg, height_cm):
    if not weight_kg or not height_cm:
        return None
    return round(weight_kg / ((height_cm / 100) ** 2), 1)


def bmi_category(value):
    if value is None: return "Unknown"
    if value < 18.5: return "Below typical range"
    if value < 25: return "Typical range"
    if value < 30: return "Above typical range"
    return "High range"


def bmr(weight_kg, height_cm, age, gender):
    """Mifflin-St Jeor."""
    if not (weight_kg and height_cm and age):
        return None
    base = 10 * weight_kg + 6.25 * height_cm - 5 * age
    return round(base + (5 if gender == "male" else -161 if gender == "female" else -78))


def tdee(bmr_value, activity):
    return round(bmr_value * ACTIVITY_FACTORS.get(activity, 1.375)) if bmr_value else None


def recommend_goal(p):
    """Rule-based goal recommendation from BMI, experience and the user's own wishes."""
    b = bmi(p.weight_kg, p.height_cm) or 22
    wanted = p.primary_goal
    if b >= 30:
        return "fat_loss"
    if b >= 25:
        return "recomp" if (p.experience != "beginner" or wanted in ("muscle_gain", "lean_bulk")) else "fat_loss"
    if b < 18.5:
        return "muscle_gain" if wanted != "strength" else "lean_bulk"
    if b < 21 and wanted in ("muscle_gain", "lean_bulk"):
        return "lean_bulk"
    return wanted or "general"


GOAL_CAL_ADJUST = {"fat_loss": -0.20, "recomp": -0.05, "maintenance": 0.0, "general": 0.0,
                   "strength": 0.05, "lean_bulk": 0.10, "muscle_gain": 0.15}
GOAL_PROTEIN_PER_KG = {"fat_loss": 2.0, "recomp": 2.0, "maintenance": 1.6, "general": 1.6,
                       "strength": 1.8, "lean_bulk": 1.8, "muscle_gain": 1.9}


def macro_targets(weight_kg, tdee_value, goal, calorie_adjust=0, gender="male"):
    cal = tdee_value * (1 + GOAL_CAL_ADJUST.get(goal, 0)) + calorie_adjust
    floor = 1500 if gender == "male" else 1200   # never prescribe extreme dieting
    cal = int(round(max(cal, floor) / 10) * 10)
    protein = int(round(weight_kg * GOAL_PROTEIN_PER_KG.get(goal, 1.6)))
    fat = int(round(max(weight_kg * 0.8, cal * 0.25 / 9)))
    carbs = max(int(round((cal - protein * 4 - fat * 9) / 4)), 80)
    return {"calories": cal, "protein_g": protein, "carbs_g": carbs, "fat_g": fat}


def milestones(p, goal):
    """Realistic milestones: ~0.25-0.5 kg/week loss, ~0.25 kg/week gain."""
    w = p.weight_kg
    target = p.target_weight_kg
    if not target:
        delta = {"fat_loss": -0.08, "recomp": -0.03, "lean_bulk": 0.05, "muscle_gain": 0.07}.get(goal, 0)
        target = round(w * (1 + delta), 1)
    diff = target - w
    rate = 0.45 if goal == "fat_loss" else 0.25 if diff > 0 else 0.3
    weeks = max(4, int(abs(diff) / rate)) if abs(diff) >= 0.5 else 8
    steps = 4
    out = []
    for i in range(1, steps + 1):
        out.append({"title": f"Milestone {i}: {round(w + diff * i / steps, 1)} kg",
                    "weight": round(w + diff * i / steps, 1),
                    "date": datetime.date.today() + datetime.timedelta(weeks=int(weeks * i / steps))})
    return target, weeks, out


def full_assessment(p):
    b = bmi(p.weight_kg, p.height_cm)
    r = bmr(p.weight_kg, p.height_cm, p.age, p.gender)
    t = tdee(r, p.activity_level)
    goal = recommend_goal(p)
    macros = macro_targets(p.weight_kg, t, goal, p.calorie_adjust, p.gender)
    target, weeks, ms = milestones(p, goal)
    return {"bmi": b, "bmi_category": bmi_category(b), "bmr": r, "tdee": t, "goal": goal,
            "macros": macros, "target_weight": target, "weeks": weeks, "milestones": ms}
