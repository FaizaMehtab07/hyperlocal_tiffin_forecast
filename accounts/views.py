from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render

from .forms import StyledAuthenticationForm, UserRegistrationForm


def home_view(request):
    """Route authenticated users by role or show the welcome page."""
    if request.user.is_authenticated:
        if request.user.is_staff:
            return redirect("admin:index")
        if request.user.is_cook:
            return redirect("tiffin:cook_dashboard")
        return redirect("tiffin:customer_menus")
    return render(request, "accounts/home.html")


def register_view(request):
    """Register a new cook or customer and log them in."""
    if request.user.is_authenticated:
        return redirect("accounts:home")

    if request.method == "POST":
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome, {user.username}! Your account is ready.")
            return redirect("accounts:home")
    else:
        form = UserRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


class CustomLoginView(LoginView):
    """Render and process login using Bootstrap-styled form."""

    template_name = "accounts/login.html"
    authentication_form = StyledAuthenticationForm
    redirect_authenticated_user = True


class CustomLogoutView(LogoutView):
    """Log out via POST request (Django 5 CSRF-safe default)."""
