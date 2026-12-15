# FORGE – Personal Fitness Operating System (Django)

A complete, database-driven fitness platform: **Assess → Understand → Set goal → Personalise → Train → Eat → Track → Motivate → Analyze → Adapt → Transform.**
Stack: **Django + Python + SQLite + Django Templates + HTML/CSS/JS**. No paid API, no cloud, no API key. Everything (coaching, plans, assessments, adaptation) is local rule-based logic.

## What's inside
- Auth: register, login, logout, password change, password reset (email prints to the console), profile/settings
- 5-step animated onboarding with save/resume + validation
- Assessment engine: BMI, BMR (Mifflin-St Jeor), TDEE, calorie & macro targets, goal recommendation, milestones, disclaimers
- 58 exercises (strength, hypertrophy, cardio, mobility, flexibility, warm-up, cool-down, home, gym) with instructions, mistakes, safety, alternatives, progression
- Workout generator (split by frequency, equipment, location, experience), live workout page with set logging, RPE, skip/replace, rest timer (start/pause/resume/reset/skip), PR detection, rule-based progressive overload
- 68 foods (Indian-first; veg/vegan/non-veg), weekly diet generator (6 meals/day), food search/filter/compare, substitutions, meal logging
- Tracking: weight, measurements, water, steps, sleep, meals, workouts
- Dashboard, rule-based coach, XP/levels/streaks/badges/challenges/milestones with animations
- Weekly assessment (overall/workout/strength/nutrition/recovery/consistency scores) that **adapts next week's plan** (volume, intensity, frequency, calories/macros, meals) with readable reasons
- Charts (canvas, 7/30/90/all), calendar, private progress photos + before/after, education library, muscle explorer (SVG), browser reminders, trainer analytics (`/trainer/`, staff only), customised Django admin
- 33 automated tests

## Setup (Windows CMD)
Open **Command Prompt** inside the extracted `myproject` folder (the one containing `manage.py`).

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python manage.py makemigrations fitness
python manage.py migrate
python manage.py seed_data
python manage.py createsuperuser
python manage.py runserver
```
Then open http://127.0.0.1:8000/

What each step does:
1. `python -m venv .venv` creates an isolated Python environment.
2. `.venv\Scripts\activate` turns it on (you'll see `(.venv)` in the prompt).
3. `pip install -r requirements.txt` installs Django and Pillow (both free).
4. `makemigrations` / `migrate` create the SQLite database tables (`db.sqlite3`). Migrations are already included, so `makemigrations` will report "No changes".
5. `seed_data` loads exercises, foods, achievements, challenges and articles (safe to re-run).
6. `createsuperuser` makes your admin login for `/admin/` and `/trainer/`.
7. `runserver` starts the site.

Run the tests: `python manage.py test`

macOS/Linux: use `python3 -m venv .venv` and `source .venv/bin/activate`.

## First-time walkthrough
Register → complete onboarding → read your assessment → dashboard → **Workouts → Start** → log sets → **Finish** (XP, badges, PRs) → log meals/water/steps/sleep → **Weekly → Run assessment** to generate next week's adapted plan.

## Animations & optional libraries
`static/js/animations.js` is a native-JS animation system (IntersectionObserver, requestAnimationFrame, canvas confetti, parallax, magnetic buttons, scroll story). The landing page *optionally* loads GSAP and Lenis from public CDNs; if they fail to load (offline), everything still works. `prefers-reduced-motion` and low-power devices reduce effects automatically.

## Reminders
Go to **Notifications → Enable browser notifications**, then pick times in **Settings**. Reminders use the free browser Notification API and fire while the site is open (no push server).

## Safety
All calculations are **estimates, not medical advice**. Calorie targets never drop below 1,500 (male) / 1,200 (female) kcal, adaptations are gradual and capped, and the coach never encourages extreme dieting.

## Troubleshooting
- `python` not found → install Python 3.10+ from python.org and tick "Add to PATH"; try `py -m venv .venv`.
- PowerShell blocks activation → use CMD, or run `Set-ExecutionPolicy -Scope Process Bypass`.
- `No module named django` → activate the venv, re-run `pip install -r requirements.txt`.
- Empty exercise/food lists → run `python manage.py seed_data`.
- Port busy → `python manage.py runserver 8080`.
- Photos fail to upload → Pillow must be installed (it is in requirements.txt).
- Reset DB: delete `db.sqlite3`, then `migrate` and `seed_data` again.
- Password-reset email: the link prints in the terminal running `runserver`.
- Production: set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, and serve static files via `collectstatic`.
