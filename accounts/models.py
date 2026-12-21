from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models

pincode_validator = RegexValidator(
    regex=r"^\d{6}$",
    message="Enter a valid 6-digit pincode.",
)

phone_validator = RegexValidator(
    regex=r"^\+?\d{10,15}$",
    message="Enter a valid phone number (10 to 15 digits, optional +).",
)


class User(AbstractUser):
    """Custom user supporting Cook and Customer roles with phone and pincode."""

    class Role(models.TextChoices):
        COOK = "cook", "Cook"
        CUSTOMER = "customer", "Customer"

    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        default=Role.CUSTOMER,
    )
    phone = models.CharField(
        max_length=15,
        default="",
        validators=[phone_validator],
    )
    pincode = models.CharField(
        max_length=6,
        default="",
        validators=[pincode_validator],
    )

    @property
    def is_cook(self):
        return self.role == self.Role.COOK

    @property
    def is_customer(self):
        return self.role == self.Role.CUSTOMER

    def __str__(self):
        return f"{self.username} ({self.get_role_display()} - {self.pincode})"
