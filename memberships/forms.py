
from django import forms
from django.core.exceptions import ValidationError
from django.conf import settings
from PIL import Image

from accounts.forms import BootstrapFormMixin

from .models import Membership, MembershipPlan, Payment, PromoCode


class PaymentMethodMixin:
    METHOD_GROUPS = (
        ("gym", "At the Gym", (
            Payment.PaymentMethod.CASH,
            Payment.PaymentMethod.CARD,
            Payment.PaymentMethod.BANK_TRANSFER,
        )),
        ("online", "Online", (
            Payment.PaymentMethod.INSTAPAY,
            Payment.PaymentMethod.EWALLET,
            Payment.PaymentMethod.ONLINE,
        )),
    )

    @property
    def method_groups(self):
        available = set(self.fields["payment_method"].choices)
        available = {value for value, label in available}
        groups = []
        for key, label, methods in self.METHOD_GROUPS:
            shown = [method for method in methods if method in available]
            if shown:
                groups.append((key, label, shown))
        return groups


class MembershipPlanForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = MembershipPlan
        fields = ["name", "duration_days", "price", "is_active"]
        labels = {"duration_days": "Duration (days)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].help_text = (
            "For example: Monthly, 3 Months, Annual."
        )
        self._style_fields()
        self.fields["is_active"].widget.attrs["class"] = "form-check-input"


class SubscribeForm(PaymentMethodMixin, BootstrapFormMixin, forms.Form):
    plan = forms.ModelChoiceField(
        queryset=MembershipPlan.objects.none(),
        empty_label="Choose a Plan",
        label="Membership Plan",
    )

    payment_method = forms.ChoiceField(
        choices=Payment.PaymentMethod.choices,
        label="Payment Method",
    )

    promo_code = forms.CharField(
        required=False,
        max_length=40,
        label="Promo Code",
        help_text="Optional. Enter a valid promo code to receive a discount.",
        widget=forms.TextInput(
            attrs={
                "placeholder": "Enter promo code",
                "autocomplete": "off",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        methods = kwargs.pop("methods", None)
        super().__init__(*args, **kwargs)
        if methods is not None:
            self.fields["payment_method"].choices = [
                choice for choice in Payment.PaymentMethod.choices
                if choice[0] in methods
            ]
        self.fields["plan"].queryset = MembershipPlan.objects.filter(
            is_active=True
        )
        self.fields["plan"].label_from_instance = (
            lambda plan: (
                f"{plan.name} - {plan.duration_days} days - {plan.price}"
            )
        )
        self._style_fields()

    def clean_promo_code(self):
        return self.cleaned_data.get("promo_code", "").strip().upper()

    def clean(self):
        cleaned_data = super().clean()
        code = cleaned_data.get("promo_code")
        plan = cleaned_data.get("plan")

        if not code or not plan:
            return cleaned_data

        try:
            promo = PromoCode.objects.get(code=code)
            promo.calculate_discount(plan.price)
        except PromoCode.DoesNotExist:
            self.add_error("promo_code", "This promo code does not exist.")
        except ValidationError as error:
            self.add_error("promo_code", error)

        return cleaned_data


class PaymentMethodForm(PaymentMethodMixin, BootstrapFormMixin, forms.Form):
    payment_method = forms.ChoiceField(
        choices=Payment.PaymentMethod.choices,
        label="Payment Method",
    )

    def __init__(self, *args, **kwargs):
        methods = kwargs.pop("methods", None)
        super().__init__(*args, **kwargs)
        if methods is not None:
            self.fields["payment_method"].choices = [
                choice for choice in Payment.PaymentMethod.choices
                if choice[0] in methods
            ]
        self._style_fields()


class FreezeForm(BootstrapFormMixin, forms.Form):
    days = forms.IntegerField(
        label="Freeze for (days)",
        min_value=1,
        max_value=Membership.MAX_FREEZE_DAYS,
        help_text=(
            f"Between 1 and {Membership.MAX_FREEZE_DAYS} days. "
            "Your end date moves forward by the same number of days."
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()


class ScreenshotForm(forms.Form):
    image = forms.ImageField(
        widget=forms.ClearableFileInput(
            attrs={"accept": "image/png,image/jpeg"}
        )
    )

    def clean_image(self):
        image = self.cleaned_data["image"]
        if image.size > 2 * 1024 * 1024:
            raise ValidationError("The image is larger than 2 MB.")
        try:
            with Image.open(image) as opened:
                image_format = opened.format
        except (OSError, ValueError):
            raise ValidationError("Use a JPG or PNG image.")
        if image_format not in ("JPEG", "PNG"):
            raise ValidationError("Use a JPG or PNG image.")
        image.seek(0)
        return image


class PromoCodeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PromoCode
        fields = [
            "code",
            "discount_type",
            "discount_value",
            "expiry_date",
            "max_uses",
            "is_active",
        ]
        widgets = {
            "expiry_date": forms.DateInput(attrs={"type": "date"}),
        }
        labels = {
            "discount_type": "Discount type",
            "discount_value": "Discount value",
            "expiry_date": "Expiry date",
            "max_uses": "Maximum uses",
            "is_active": "Active",
        }
        help_texts = {
            "discount_value": (
                "Enter a percentage from 0.01 to 100, or a fixed amount."
            ),
            "max_uses": "The total number of times this code can be used.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style_fields()
        self.fields["is_active"].widget.attrs["class"] = "form-check-input"

    def clean_code(self):
        return self.cleaned_data["code"].strip().upper()
