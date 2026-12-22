# Hyperlocal Tiffin Platform with Demand Forecasting

A Django web application where home cooks publish daily tiffin menus for their neighbourhood pincode, customers in the same pincode order and cancel before a cut-off time, and cooks get a demand forecast for tomorrow's planned dish and price so they can buy ingredients the evening before.

## Features

- **Role-based accounts (`accounts`)**: Custom `User` model (`cook` or `customer`), phone number, and 6-digit pincode. Server-side role checks return `403 Forbidden` on unauthorized pages.
- **Daily menus (`tiffin`)**: Cooks publish one menu per date with dish name, price (`DecimalField`), cut-off date/time (`Asia/Kolkata`), and box limit. Customers only see open menus (`boxes_left > 0` and before cut-off) from cooks in their own pincode.
- **Safe ordering & cancelling (`tiffin`)**:
  - Atomic stock decrement inside `transaction.atomic()` using `F("boxes_left") - quantity` with `boxes_left__gte=quantity` and `cutoff_at__gt=now` so the last box can never be sold twice.
  - Atomic cancellation flipping `status` from `placed` to `cancelled` inside `transaction.atomic()` and returning stock only if one row changed (double-cancel safe).
  - Menu `date` and `dish_name` are locked once any order exists (including cancelled orders) so order history stays accurate. `box_limit` cannot drop below active boxes sold, and edits adjust `boxes_left` safely without overwriting live stock.
- **Sample history generator**: Management command (`seed_sample_data`) creating 6 past months (ending yesterday) of reproducible menus, orders, and holidays with weekday, dish, and holiday effects, noise, missing-menu days, and sold-out days. Generated rows are marked `is_sample=True`.
- **Demand forecasting (`forecasting`)**:
  - Offline training command (`train_forecast_model`) compares a same-weekday-last-week baseline, Linear Regression, and Random Forest using Mean Absolute Error (MAE).
  - Uses strictly evening-before features (`weekday`, `dish_name`, `price`, `holiday_flag`, `same_weekday_last_week`, `prev_7d_avg`) with zero future leakage.
  - Missing menu days are treated as missing data (`NaN`), not zero sales.
  - Saves the winning model with `joblib` outside Git. Web requests only load the saved model and never train.
  - Cook forecast page (`/cook/forecast/`) supports new/unseen dishes with a `"New dish"` note and displays `"Not enough data yet"` when a cook has fewer than 5 prior menu days (or 0 in the last 7 days).

## Tech Stack

- Python 3.14 & Django 5.2 LTS
- Bootstrap 5 (CDN) with Django Templates (mobile-friendly)
- SQLite (development)
- pandas, scikit-learn, joblib
- python-dotenv
- Django's built-in test framework
- Time zone: `Asia/Kolkata`

## Local Setup (Windows PowerShell)

1. **Clone the repository and enter the folder:**
   ```powershell
   git clone https://github.com/FaizaMehtab07/hyperlocal_tiffin_forecast.git
   cd hyperlocal_tiffin_forecast
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   Copy `.env.example` to `.env` and set a strong `DJANGO_SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```
   Paste the generated key into `DJANGO_SECRET_KEY` inside `.env`.

5. **Run database migrations:**
   ```powershell
   python manage.py migrate
   ```

6. **Seed 6 months of sample history (optional, recommended for forecasting):**
   ```powershell
   python manage.py seed_sample_data
   ```

7. **Train and save the forecasting model:**
   ```powershell
   python manage.py train_forecast_model
   ```
   This saves `artifacts/forecast_model.joblib` locally (ignored by Git).

8. **Create an admin user (optional):**
   ```powershell
   python manage.py createsuperuser
   ```

9. **Run the test suite:**
   ```powershell
   python manage.py test -v 2
   ```

10. **Start the development server:**
    ```powershell
    python manage.py runserver
    ```
    Open `http://127.0.0.1:8000/`.

## Demo Accounts (after `seed_sample_data`)

These are sample accounts for local use only, and the passwords must be changed for any real deployment.

| Role | Usernames | Pincode | Password |
| :--- | :--- | :--- | :--- |
| Cook | `sample_cook_1`, `sample_cook_2` | `560001` | `SamplePass123!` |
| Cook | `sample_cook_3`, `sample_cook_4` | `400001` | `SamplePass123!` |
| Customer | `sample_cust_1` – `sample_cust_6` | `560001` | `SamplePass123!` |
| Customer | `sample_cust_7` – `sample_cust_12` | `400001` | `SamplePass123!` |

## Forecasting Results

Evaluated on the seeded 6-month dataset (`seed=42`, 631 rows after the minimum history filter across 4 cooks, `2026-06-30` to `2026-12-21`):

- **Average boxes sold per cook per day:** `19.02` boxes
- **Train:** `< 2026-10-23` (411 rows)
- **Validation Month:** `2026-10-23` to `2026-11-21` (111 rows) — used to select the best model
- **Final Test Month:** `>= 2026-11-22` (109 rows) — held out to report unbiased error

| Model | Validation MAE (boxes) | Selected |
| :--- | ---: | :--- |
| Baseline (Same Weekday Last Week) | 3.423 | |
| Linear Regression | 1.650 | Best |
| Random Forest | 1.838 | |

| Model | Final Test Month MAE (boxes) |
| :--- | ---: |
| Baseline (Same Weekday Last Week) | 4.043 |
| Linear Regression (Best Model) | 1.676 |

*(Lower MAE is better. If you run on a different dataset where the baseline wins, the command prints that honestly and saves the baseline.)*

## Tests

The project uses Django's built-in test framework covering accounts/role checks, menus and pincode filtering, atomic ordering/cancelling/edit locks, sample data patterns, feature leakage/missing days, chronological splits, and the forecast page.

```powershell
python manage.py test -v 2
```

Latest result: **41 passing tests** (`Ran 41 tests ... OK`).

## Key URLs

| URL | Role | Description |
| :--- | :--- | :--- |
| `/` | Public | Welcome page / role-based redirect |
| `/accounts/register/`, `/accounts/login/`, `/accounts/logout/` | Public / Auth | Registration, login, POST-only logout |
| `/cook/` | Cook | Cook dashboard showing published menus |
| `/cook/menus/new/`, `/cook/menus/<id>/edit/` | Cook | Create or edit own daily menu |
| `/cook/orders/` | Cook | Orders for a selected date |
| `/cook/forecast/` | Cook | Tomorrow's demand forecast |
| `/menus/` | Customer | Open menus in customer's pincode |
| `/menus/<id>/order/` | Customer | Place an order |
| `/orders/` | Customer | My orders & cancel before cut-off |
| `/admin/` | Admin | Django Admin |

## Screenshots

### Customer Open Menus (`/menus/`)
![Customer Open Menus](docs/screenshots/customer_menus.png)

### Customer Order History (`/orders/`)
![Customer Order History](docs/screenshots/customer_orders.png)

### Cook Dashboard (`/cook/`)
![Cook Dashboard](docs/screenshots/cook_dashboard.png)

### Cook Orders for Date (`/cook/orders/`)
![Cook Orders for Date](docs/screenshots/cook_orders.png)

### Demand Forecast (`/cook/forecast/`)
![Cook Demand Forecast](docs/screenshots/cook_forecast.png)

## Known Limitations

- **Sold-out demand censoring:** When `boxes_left == 0` (`134 / 651` sample menus), recorded sales equal `box_limit`, not true customer demand. Models trained on capped sales may underestimate peak demand on popular dishes. The app flags these days on the dashboard and forecast page.
- **Synthetic sample data:** Forecasting accuracy above reflects seeded 6-month history with structured weekday/dish/holiday signals, not live customer traffic.
- **Cold-start cooks:** New cooks with fewer than 5 prior menu days (or 0 menus in the previous 7 days) see `"Not enough data yet"` instead of a guess.
- **Free-text dish names:** Minor spelling variations (e.g., `Rajma Chawal` vs. `rajma rice`) are treated as separate dishes during encoding.
- **Missing menu days:** Days without a published menu are treated as missing (`NaN`), not zero sales, so cooks with many skipped days have sparser lag features.
- **Database concurrency:** SQLite is suitable for development and demos; production deployments with high concurrent ordering should use PostgreSQL.

## Out of Scope

Online payments, maps/GPS, live delivery tracking, chat, chatbot/RAG, mobile apps, and a separate React frontend.
