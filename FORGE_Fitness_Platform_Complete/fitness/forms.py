from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import Profile, EQUIPMENT, MEALS, BodyMeasurement, ProgressPhoto, MealLog, Food

ONBOARDING_STEPS = [
    ("about", "About you", ["age", "gender", "height_cm", "weight_kg", "target_weight_kg"]),
    ("lifestyle", "Lifestyle", ["activity_level", "sleep_hours", "lifestyle", "fitness_history", "waist_cm", "chest_cm", "hips_cm"]),
    ("training", "Training", ["experience", "location", "equipment", "days_per_week", "session_minutes"]),
    ("nutrition", "Nutrition", ["diet", "dietary_notes"]),
    ("goals", "Goals", ["primary_goal", "secondary_goal"]),
]


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(max_length=40, label="Your name")
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "first_name", "email", "password1", "password2")

    def clean_email(self):
        e = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=e).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return e

    def save(self, commit=True):
        u = super().save(commit=False)
        u.email, u.first_name = self.cleaned_data["email"], self.cleaned_data["first_name"]
        if commit:
            u.save()
        return u


class OnboardingForm(forms.ModelForm):
    equipment = forms.MultipleChoiceField(choices=EQUIPMENT, widget=forms.CheckboxSelectMultiple, required=False)
    name = forms.CharField(max_length=40, required=False, label="What should we call you?")

    class Meta:
        model = Profile
        fields = sum([s[2] for s in ONBOARDING_STEPS], [])
        widgets = {"sleep_hours": forms.NumberInput(attrs={"type": "range", "min": 4, "max": 11, "step": 0.5}),
                   "days_per_week": forms.NumberInput(attrs={"type": "range", "min": 1, "max": 7}),
                   "session_minutes": forms.NumberInput(attrs={"type": "range", "min": 20, "max": 120, "step": 5}),
                   "fitness_history": forms.Textarea(attrs={"rows": 3}), "lifestyle": forms.TextInput(attrs={"placeholder": "e.g. desk job, travel often"}),
                   "dietary_notes": forms.TextInput(attrs={"placeholder": "e.g. no peanuts, avoid dairy"})}

    def __init__(self, *a, step=1, **kw):
        super().__init__(*a, **kw)
        keep = ONBOARDING_STEPS[step - 1][2]
        for f in list(self.fields):
            if f not in keep and f != "name":
                del self.fields[f]
        if step != 1:
            del self.fields["name"]
        for f in ("target_weight_kg", "waist_cm", "chest_cm", "hips_cm", "lifestyle", "fitness_history", "dietary_notes", "secondary_goal", "age", "height_cm", "weight_kg"):
            if f in self.fields:
                self.fields[f].required = f in ("age", "height_cm", "weight_kg")
        if "equipment" in self.fields and self.instance.pk:
            self.initial["equipment"] = self.instance.equipment_list

    def clean_age(self):
        v = self.cleaned_data["age"]
        if not 14 <= v <= 90: raise forms.ValidationError("Please enter an age between 14 and 90.")
        return v

    def clean_height_cm(self):
        v = self.cleaned_data["height_cm"]
        if not 120 <= v <= 230: raise forms.ValidationError("Height should be between 120 and 230 cm.")
        return v

    def clean_weight_kg(self):
        v = self.cleaned_data["weight_kg"]
        if not 30 <= v <= 300: raise forms.ValidationError("Weight should be between 30 and 300 kg.")
        return v

    def clean_target_weight_kg(self):
        v = self.cleaned_data.get("target_weight_kg")
        if v and not 30 <= v <= 300: raise forms.ValidationError("Target weight should be between 30 and 300 kg.")
        return v

    def clean_days_per_week(self):
        v = self.cleaned_data["days_per_week"]
        if not 1 <= v <= 7: raise forms.ValidationError("Choose 1-7 days.")
        return v

    def clean_equipment(self):
        return ",".join(self.cleaned_data["equipment"]) or "bodyweight"

    def save(self, commit=True):
        obj = super().save(commit=False)
        if "equipment" in self.fields:
            obj.equipment = self.cleaned_data["equipment"]
        if commit:
            obj.save()
        return obj


class SettingsForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["weight_kg", "height_cm", "days_per_week", "session_minutes", "location", "diet", "water_target_ml", "steps_target",
                  "remind_workout", "remind_water", "remind_meals", "remind_sleep", "remind_weighin"]
        widgets = {"remind_workout": forms.TimeInput(attrs={"type": "time"}), "remind_sleep": forms.TimeInput(attrs={"type": "time"})}


class MeasurementForm(forms.ModelForm):
    class Meta:
        model = BodyMeasurement
        fields = ["date", "weight_kg", "waist_cm", "chest_cm", "hips_cm", "arm_cm"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}

    def clean(self):
        c = super().clean()
        if not any(c.get(k) for k in ("weight_kg", "waist_cm", "chest_cm", "hips_cm", "arm_cm")):
            raise forms.ValidationError("Enter at least one measurement.")
        w = c.get("weight_kg")
        if w and not 30 <= w <= 300:
            self.add_error("weight_kg", "Weight should be between 30 and 300 kg.")
        return c


class PhotoForm(forms.ModelForm):
    class Meta:
        model = ProgressPhoto
        fields = ["image", "date", "note"]
        widgets = {"date": forms.DateInput(attrs={"type": "date"})}

    def clean_image(self):
        img = self.cleaned_data["image"]
        if img.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Image must be under 5 MB.")
        if getattr(img, "content_type", "image/jpeg") not in ("image/jpeg", "image/png", "image/webp"):
            raise forms.ValidationError("Only JPEG, PNG or WebP images are allowed.")
        return img


class MealLogForm(forms.Form):
    food = forms.ModelChoiceField(Food.objects.all())
    meal_type = forms.ChoiceField(choices=MEALS)
    servings = forms.FloatField(min_value=0.25, max_value=10, initial=1)
