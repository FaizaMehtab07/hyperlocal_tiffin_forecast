from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class DailyMenu(models.Model):
    """Daily dish published by a home cook for a specific date."""

    cook = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="daily_menus",
    )
    date = models.DateField()
    dish_name = models.CharField(max_length=120)
    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    cutoff_at = models.DateTimeField()
    box_limit = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    boxes_left = models.PositiveIntegerField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_sample = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["cook", "date"],
                name="unique_cook_menu_per_date",
            )
        ]
        ordering = ["-date", "cook"]

    def clean(self):
        if self._state.adding and self.boxes_left is None and self.box_limit is not None:
            self.boxes_left = self.box_limit
        if (
            self._state.adding
            and self.boxes_left is not None
            and self.box_limit is not None
            and self.boxes_left > self.box_limit
        ):
            raise ValidationError({"boxes_left": "Boxes left cannot exceed box limit."})

    def save(self, *args, **kwargs):
        if self._state.adding and self.boxes_left is None:
            self.boxes_left = self.box_limit
        super().save(*args, **kwargs)

    @property
    def sold_boxes(self):
        return max(self.box_limit - self.boxes_left, 0)

    @property
    def is_sold_out(self):
        return self.boxes_left == 0

    def is_open(self, now=None):
        current_time = now or timezone.now()
        return self.boxes_left > 0 and self.cutoff_at > current_time

    @property
    def status_label(self):
        if self.boxes_left <= 0:
            return "Sold Out"
        if self.cutoff_at <= timezone.now():
            return "Closed"
        return "Open"

    def __str__(self):
        return f"{self.date} - {self.dish_name} ({self.cook.username})"


class Order(models.Model):
    """Customer order against a cook's DailyMenu."""

    class Status(models.TextChoices):
        PLACED = "placed", "Placed"
        CANCELLED = "cancelled", "Cancelled"

    menu = models.ForeignKey(
        DailyMenu,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="orders",
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PLACED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    is_sample = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    @property
    def total_price(self):
        return self.menu.price * self.quantity

    def can_cancel(self, now=None):
        current_time = now or timezone.now()
        return self.status == self.Status.PLACED and self.menu.cutoff_at > current_time

    def __str__(self):
        return f"Order #{self.pk} - {self.customer.username} x{self.quantity} ({self.status})"


class Holiday(models.Model):
    """Calendar holiday that can shift daily tiffin demand."""

    date = models.DateField(unique=True)
    name = models.CharField(max_length=120)
    is_sample = models.BooleanField(default=False)

    class Meta:
        ordering = ["date"]

    def __str__(self):
        return f"{self.date} - {self.name}"
