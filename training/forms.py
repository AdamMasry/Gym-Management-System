from django import forms
from django.forms import inlineformset_factory

from accounts.forms import BootstrapFormMixin
from accounts.models import User

from .models import (
    Exercise,
    ExerciseImage,
    GymClass,
    LiftLog,
    Message,
    PlanExercise,
    TrainerProfile,
    WeightLog,
    WorkoutPlan,
)


class UserChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        name = user.get_full_name()
        return f"{name} ({user.email})" if name else user.email


class TrainerProfileForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = TrainerProfile
        fields = ["specialty", "bio"]
        widgets = {"bio": forms.Textarea(attrs={"rows": 5})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["specialty"].help_text = "For example: strength training, yoga, weight loss."
        self._style_fields()


class AssignTrainerForm(BootstrapFormMixin, forms.Form):
    member = UserChoiceField(
        queryset=User.objects.filter(role=User.Role.MEMBER, is_active=True).order_by("first_name")
    )
    trainer = UserChoiceField(
        queryset=User.objects.filter(role=User.Role.TRAINER, is_active=True).order_by("first_name")
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()

class GymClassForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = GymClass
        fields = [
            "name",
            "day",
            "class_time",
            "duration_minutes",
            "capacity",
        ]

        widgets = {
            "class_time": forms.TimeInput(
                attrs={"type": "time"},
                format="%H:%M",
            ),
            "duration_minutes": forms.NumberInput(
                attrs={"min": 1}
            ),
            "capacity": forms.NumberInput(
                attrs={"min": 1}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["duration_minutes"].help_text = (
            "Duration in minutes."
        )
        self.fields["capacity"].help_text = (
            "Maximum number of members. Must be at least 1."
        )
        self._style_fields()


class WorkoutPlanForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = WorkoutPlan
        fields = ["title", "notes"]
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].help_text = "For example: Beginner strength, 3 days a week."
        self._style_fields()


class PlanExerciseForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PlanExercise
        fields = ["name", "day", "sets", "reps"]
        widgets = {
            "sets": forms.NumberInput(attrs={"min": 1}),
            "reps": forms.NumberInput(attrs={"min": 1}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
        self.fields["day"].widget.attrs["class"] = "form-select"


ExerciseFormSet = inlineformset_factory(
    WorkoutPlan,
    PlanExercise,
    form=PlanExerciseForm,
    extra=3,
    min_num=1,
    validate_min=True,
    can_delete=True,
)

class BookingForm(BootstrapFormMixin, forms.Form):
    class_date = forms.DateField(
        label="Class Date",
        widget=forms.DateInput(
            attrs={"type": "date"}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class WeightLogForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = WeightLog
        fields = ["weight_kg", "date"]
        labels = {"weight_kg": "Body Weight (kg)"}
        widgets = {
            "weight_kg": forms.NumberInput(attrs={"step": "0.1", "min": "20"}),
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class LiftLogForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = LiftLog
        fields = ["exercise", "weight_kg", "date"]
        labels = {"weight_kg": "Weight (kg)"}
        widgets = {
            "exercise": forms.TextInput(attrs={"placeholder": "Squat"}),
            "weight_kg": forms.NumberInput(attrs={"step": "0.5", "min": "0.5"}),
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["exercise"].help_text = "Pick one from the library or type your own name."
        self._style_fields()

    def clean_exercise(self):
        name = self.cleaned_data["exercise"].strip()
        match = Exercise.objects.filter(is_visible=True, name__iexact=name).first()
        self.instance.library_exercise = match
        return match.name if match else name.title()


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        return [super(MultipleImageField, self).clean(item, initial) for item in data]


class ExerciseForm(BootstrapFormMixin, forms.ModelForm):
    new_images = MultipleImageField(label="Add Images", required=False)

    class Meta:
        model = Exercise
        fields = ["name", "muscle_group", "equipment", "level", "steps", "is_visible"]
        labels = {"muscle_group": "Muscle Group", "is_visible": "Visible in the Library"}
        widgets = {"steps": forms.Textarea(attrs={"rows": 8})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["steps"].help_text = "Write one step on each line."
        self.fields["new_images"].help_text = "JPG or PNG, in the order of the movement. You can choose more than one."
        self._style_fields()
        for name in ("muscle_group", "equipment", "level"):
            self.fields[name].widget.attrs["class"] = "form-select"
        self.fields["is_visible"].widget.attrs["class"] = "form-check-input"

    def save_images(self, exercise, remove_ids):
        for image in exercise.images.filter(pk__in=remove_ids):
            if image.upload:
                image.upload.delete(save=False)
            image.delete()
        last = exercise.images.last()
        start = last.order + 1 if last else 0
        for order, upload in enumerate(self.cleaned_data["new_images"], start):
            ExerciseImage.objects.create(exercise=exercise, upload=upload, order=order)


class MessageForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Message
        fields = ["body"]
        labels = {"body": "Message"}
        widgets = {
            "body": forms.Textarea(attrs={"rows": 3, "maxlength": 1000, "placeholder": "Write a message..."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
