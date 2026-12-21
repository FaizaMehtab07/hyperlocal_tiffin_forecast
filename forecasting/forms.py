from decimal import Decimal

from django import forms

from accounts.forms import apply_bootstrap_classes


class ForecastForm(forms.Form):
    """Form for cooks to enter tomorrow's planned dish and price for forecasting."""

    target_date = forms.DateField(
        label="Plan date",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    dish_name = forms.CharField(
        max_length=120,
        label="Planned dish",
        widget=forms.TextInput(
            attrs={
                "placeholder": "e.g. Paneer Butter Masala Meal",
                "list": "cook-dish-suggestions",
            }
        ),
    )
    price = forms.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        label="Price per box (₹)",
        widget=forms.NumberInput(
            attrs={"step": "0.01", "min": "0.01", "placeholder": "e.g. 150.00"}
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        apply_bootstrap_classes(self)
