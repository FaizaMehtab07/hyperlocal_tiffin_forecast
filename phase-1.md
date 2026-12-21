# Phase 1: Setup and Accounts

## Goal
Set up the Django 5.2 LTS project with environment-based secrets, `Asia/Kolkata` timezone, Bootstrap 5 templates, and a custom `User` model supporting Cook, Customer, and Admin roles with registration, login, logout, and role-restricted pages.

## Plan Decisions Locked In (Before Coding)
- **Safe `boxes_left` updates on menu edit (Phase 2/3):** Never overwrite `boxes_left` with a stale value; adjust `boxes_left` atomically inside `transaction.atomic()` when `box_limit` changes.
- **3-way chronological ML split (Phase 5):** Train on older months, select the best model on a validation month, and report its unbiased MAE on a separate final test month.
- **Missing menu days are not zero sales (Phase 5/6):** Days where a cook published no menu are treated as missing data (`NaN`), not `0` sales, in both lag features (`prev_7d_avg`, `same_weekday_last_week`) and the baseline fallback.
- **Model artifact excluded from Git:** Saved `.joblib` model files live under `artifacts/` and are gitignored.

## Files Created / Changed
- `.gitignore` — Excludes `.venv/`, `.env`, `db.sqlite3`, `__pycache__/`, and `*.joblib` model artifacts.
- `.env.example` / `.env` — Template and local environment variables (`DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`).
- `requirements.txt` — Project dependencies (`Django>=5.2.8,<5.3`, `python-dotenv`, `pandas`, `scikit-learn`, `joblib`).
- `manage.py`, `config/settings.py`, `config/urls.py`, `config/wsgi.py`, `config/asgi.py` — Project settings loading `.env`, `AUTH_USER_MODEL = "accounts.User"`, `TIME_ZONE = "Asia/Kolkata"`, template directory, and root routing.
- `accounts/models.py` — Custom `User(AbstractUser)` with `role` (`cook`/`customer`), `phone` (validated), and `pincode` (6-digit regex validator).
- `accounts/migrations/0001_initial.py` — Initial user migration created before running `migrate`.
- `accounts/admin.py` — `CustomUserAdmin` exposing `role`, `phone`, and `pincode` in Django Admin.
- `accounts/forms.py` — `UserRegistrationForm` and `StyledAuthenticationForm` with Bootstrap styling.
- `accounts/decorators.py` — `role_required(allowed_role)` decorator enforcing authentication and role checks (returning HTTP `403` on mismatch).
- `accounts/views.py` & `accounts/urls.py` — Home role-router, register, login, POST-only logout, `cook_home_view`, and `customer_home_view`.
- `templates/base.html`, `templates/403.html`, `accounts/templates/accounts/*.html` — Mobile-friendly Bootstrap 5 templates.
- `accounts/tests.py` — Automated tests for validation, registration, role-based routing, role isolation (`403` / `302`), POST logout, and Django Admin.

## Request Flow
1. **Register (`POST /accounts/register/`)**: `UserRegistrationForm` validates username, password rules, role, phone, and 6-digit pincode, creates the user with `is_staff=False`, logs them into the session, and redirects to `/`.
2. **Home Router (`GET /`)**: `home_view` checks `request.user.is_authenticated`. Staff go to `/admin/`, Cooks go to `/cook/`, Customers go to `/customer/`, and guests see the welcome page.
3. **Role Guard (`GET /cook/` or `/customer/`)**: `@role_required(...)` verifies login first (via `@login_required`) and then compares `request.user.role` against the allowed role, rendering `403.html` with status `403` if mismatched.
4. **Logout (`POST /accounts/logout/`)**: Submits a CSRF-protected POST form from the navbar, clears the session, and redirects to `/accounts/login/`.

## Run Commands
```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py test -v 2
.\.venv\Scripts\python.exe manage.py runserver
```

## Interview Self-Check Questions
1. Why must `AUTH_USER_MODEL` and the custom `User` model be created **before** the very first `migrate` command?
2. Why did we inherit from `AbstractUser` instead of `AbstractBaseUser` or adding a separate `Profile` model?
3. Why does the Logout button in `base.html` use a `<form method="post">` with `{% csrf_token %}` instead of a regular `<a href="...">` link?
