from django import forms

from accounts.forms import BootstrapFormMixin

from .models import HealthResult, TargetWeight, WeightEntry


class CalculatorForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = HealthResult
        fields = ["sex", "age", "height_cm", "weight_kg", "activity", "goal"]
        labels = {"height_cm": "Height (cm)", "weight_kg": "Weight (kg)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
        for name in ("sex", "activity", "goal"):
            self.fields[name].widget.attrs["class"] = "form-select"


class WeightEntryForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = WeightEntry
        fields = ["weight_kg", "date"]
        labels = {"weight_kg": "Weight (kg)"}
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class TargetWeightForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = TargetWeight
        fields = ["target_kg"]
        labels = {"target_kg": "Target Weight (kg)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["target_kg"].required = False
        self.fields["target_kg"].help_text = "Leave it empty to remove the target."
        self._style_fields()
