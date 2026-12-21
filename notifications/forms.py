from django import forms

from accounts.forms import BootstrapFormMixin

from .models import WinbackMessage


class WinbackMessageForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = WinbackMessage
        fields = ["kind", "subject", "body", "is_active", "order"]
        labels = {"kind": "Type", "body": "Message", "is_active": "On", "order": "Order"}
        widgets = {"body": forms.Textarea(attrs={"rows": 8})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
        self.fields["kind"].widget.attrs["class"] = "form-select"
        self.fields["is_active"].widget.attrs["class"] = "form-check-input"
        self.fields["order"].help_text = "Messages are sent in this order, one after another."

    def clean_body(self):
        body = self.cleaned_data["body"]
        kind = self.cleaned_data.get("kind")
        if kind == WinbackMessage.Kind.MOTIVATIONAL and "{code}" in body:
            raise forms.ValidationError("Motivational messages have no promo code. Remove {code}.")
        if kind == WinbackMessage.Kind.RENEWAL and "{code}" not in body:
            raise forms.ValidationError("A renewal message must show the code. Add {code}.")
        return body