from django import forms

from accounts.forms import apply_bootstrap_classes

from .models import DailyMenu, Order


class DailyMenuForm(forms.ModelForm):
    """Form for cooks to publish or edit a daily menu (excludes boxes_left)."""

    date = forms.DateField(
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    cutoff_at = forms.DateTimeField(
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"},
            format="%Y-%m-%dT%H:%M",
        ),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
        help_text="Orders and cancellations close at this date and time (IST).",
    )

    class Meta:
        model = DailyMenu
        fields = ("date", "dish_name", "price", "cutoff_at", "box_limit")
        widgets = {
            "dish_name": forms.TextInput(attrs={"placeholder": "e.g. Dal Chawal & Sabzi"}),
            "price": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
            "box_limit": forms.NumberInput(attrs={"min": "1"}),
        }

    def __init__(self, *args, cook=None, **kwargs):
        self.cook = cook
        super().__init__(*args, **kwargs)
        self.has_orders = bool(
            self.instance and self.instance.pk and self.instance.orders.exists()
        )
        if self.has_orders:
            # Lock date and dish once any order exists so order history stays accurate.
            self.fields["date"].disabled = True
            self.fields["dish_name"].disabled = True
        apply_bootstrap_classes(self)

    def clean(self):
        cleaned_data = super().clean()
        menu_date = cleaned_data.get("date")
        if self.cook is not None and menu_date is not None:
            duplicate = DailyMenu.objects.filter(cook=self.cook, date=menu_date)
            if self.instance and self.instance.pk:
                duplicate = duplicate.exclude(pk=self.instance.pk)
            if duplicate.exists():
                self.add_error("date", "You already have a menu published for this date.")
        return cleaned_data


class OrderForm(forms.Form):
    """Form for customers to enter box quantity when placing an order."""

    quantity = forms.IntegerField(
        min_value=1,
        initial=1,
        widget=forms.NumberInput(attrs={"min": "1"}),
    )

    def __init__(self, *args, max_boxes=None, **kwargs):
        super().__init__(*args, **kwargs)
        if max_boxes is not None and max_boxes >= 1:
            self.fields["quantity"].widget.attrs["max"] = str(max_boxes)
        apply_bootstrap_classes(self)
