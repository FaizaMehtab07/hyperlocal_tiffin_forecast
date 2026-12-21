from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User


def _apply_bootstrap_classes(form):
    """Add Bootstrap classes consistently to all visible form widgets."""
    for field in form.fields.values():
        widget = field.widget
        if isinstance(widget, forms.Select):
            widget.attrs.setdefault("class", "form-select")
        else:
            widget.attrs.setdefault("class", "form-control")


class UserRegistrationForm(UserCreationForm):
    """Registration form capturing role, phone, and 6-digit pincode."""

    class Meta:
        model = User
        fields = ("username", "role", "phone", "pincode")
        widgets = {
            "phone": forms.TextInput(
                attrs={"inputmode": "tel", "placeholder": "e.g. 9876543210"}
            ),
            "pincode": forms.TextInput(
                attrs={
                    "inputmode": "numeric",
                    "maxlength": "6",
                    "placeholder": "e.g. 560001",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)


class StyledAuthenticationForm(AuthenticationForm):
    """Login form styled with Bootstrap classes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)
