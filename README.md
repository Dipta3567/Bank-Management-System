# AB Bank — Django Bank Management System

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white) ![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white) ![MySQL](https://img.shields.io/badge/MySQL-8-4479A1?logo=mysql&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-supported-003B57?logo=sqlite&logoColor=white) ![Tests](https://img.shields.io/badge/tests-33%20passing-brightgreen) ![License](https://img.shields.io/badge/license-MIT-blue)

A practice banking web app built with **Django 5.2** and **MySQL** (SQLite also supported). It started as a Python console program and was rebuilt as a server-rendered website, with fixes for 24 bugs in the original along the way.

Customers can open accounts, deposit, withdraw, transfer money, take and repay loans, and view their full transaction history. Admins manage customer accounts, see bank-wide totals, and turn loans and withdrawals on or off for the whole bank or for one customer.

> **Educational project.** No real money is involved. The default settings are for local development only (see [Deployment notes](#deployment-notes)).

## Screenshots

> This app is not hosted online. You can run it on your own computer in a few minutes with the [Quick start](#quick-start-sqlite) below; the demo data used in these screenshots comes with it.

| Home page with the demo accounts | Customer dashboard: balance, loans and transaction history |
| --- | --- |
| <img src="docs/screenshots/home.png" alt="Home page with the demo accounts"> | <img src="docs/screenshots/customer-dashboard.png" alt="Customer dashboard: balance, loans and transaction history"> |

| Sending money to another account | Admin panel: bank totals and the customer list |
| --- | --- |
| <img src="docs/screenshots/customer-transfer.png" alt="Sending money to another account"> | <img src="docs/screenshots/admin-customers.png" alt="Admin panel: bank totals and the customer list"> |

| Admin panel: loans per customer | Admin panel: bank-wide loan and withdrawal switches |
| --- | --- |
| <img src="docs/screenshots/admin-loans.png" alt="Admin panel: loans per customer"> | <img src="docs/screenshots/admin-switches.png" alt="Admin panel: bank-wide loan and withdrawal switches"> |

## Quick start (SQLite)

The fastest way to try the app, without installing MySQL. For the full MySQL setup, see [Getting started](#getting-started).

```bash
git clone https://github.com/Dipta3567/Bank-Management-System.git bank-management-django
cd bank-management-django
python -m venv venv
venv\Scripts\activate            # macOS / Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # macOS / Linux: cp .env.example .env
```

Open `.env` and uncomment the line `DB_ENGINE=sqlite`. Then:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open <http://127.0.0.1:8000>. Sign in as admin `admin@example.com` / `admin123`, or as a customer such as `arif@example.com` / `demo1234`.

---

## Features

**Customers**
- Sign up with name, email, phone, address and account type (Savings / Current). The 10-digit account number is shown right away.
- Dashboard with balance, loan owed, loans left, and how much can be borrowed now.
- Deposit, withdraw, and transfer. Transfers show the receiver's name and ask for confirmation first.
- Loans: up to 2 loans per cycle. All loans together are capped at twice the customer's own money (balance minus what they owe).
- Repay loans in cash at the counter (any extra is deposited) or from the account balance.
- Full transaction history, newest first, filterable by type and printable as a statement.

**Admins**
- Bank totals: number of customers, total deposits, total loans, and the state of the bank's switches.
- Search, list and print customers. Open and delete accounts (deleting asks for confirmation and warns if money or a loan is left).
- Loans overview per customer.
- Bank-wide switches for loans and withdrawals, plus a per-customer loan switch.
- Add more admins. The first admin is created on a one-time setup page.

**Under the hood**
- Passwords stored as salted PBKDF2 hashes (Django auth).
- CSRF protection on every form, and HTML escaping in all templates.
- Database transactions with row locks (`select_for_update`), so two requests at the same time can't spend the same money twice.
- Sign-in throttling: 3 wrong tries on one email lock it for 30 seconds.
- Sessions end when the browser closes or after 30 minutes idle.
- Works without JavaScript (JS is used only for the Print buttons).

## Tech stack

| | |
| --- | --- |
| Backend | Python 3.10+, Django 5.2 |
| Database | MySQL 8.0+ (via PyMySQL) or SQLite |
| Frontend | Django templates, plain CSS |
| Config | `python-dotenv` (`.env` file) |

---

## Getting started

### 1. Clone and install

```bash
git clone https://github.com/Dipta3567/Bank-Management-System.git bank-management-django
cd bank-management-django
python -m venv venv
```

Activate the virtual environment:

```bash
# Windows (PowerShell)
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate
```

Install the dependencies:

```bash
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env        # Windows: copy .env.example .env
```

Then edit `.env`:

| Variable | Description | Default |
| --- | --- | --- |
| `DJANGO_DEBUG` | `1` for local development (shows error pages, serves static files) | `0` |
| `DJANGO_SECRET_KEY` | Long random string. Required when `DEBUG` is off. Make one with `python -c "import secrets; print(secrets.token_urlsafe(50))"` | — |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names | `localhost,127.0.0.1` |
| `DB_ENGINE` | Set to `sqlite` to use a local `db.sqlite3` file instead of MySQL | `mysql` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | MySQL connection details | `ab_bank`, `ab_bank_user`, —, `127.0.0.1`, `3306` |
| `DJANGO_TIME_ZONE` | Time zone used for dates | `Asia/Dhaka` |
| `BANK_NAME` | Bank name shown in the UI | `AB` |

**Quick start without MySQL:** set `DB_ENGINE=sqlite` and skip step 3.

### 3. Create the MySQL database

```sql
CREATE DATABASE ab_bank CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'ab_bank_user'@'localhost' IDENTIFIED BY 'choose-a-password';
GRANT ALL PRIVILEGES ON ab_bank.* TO 'ab_bank_user'@'localhost';
-- Lets Django create the temporary test database when running tests:
GRANT ALL PRIVILEGES ON test_ab_bank.* TO 'ab_bank_user'@'localhost';
```

Put the same password in `DB_PASSWORD` in `.env`. MariaDB users need version 10.5 or newer (a Django 5.2 requirement).

### 4. Migrate, seed and run

```bash
python manage.py migrate
python manage.py seed_demo      # optional demo data
python manage.py runserver
```

Open <http://127.0.0.1:8000>.

### Demo accounts

`seed_demo` creates fictional accounts:

| Role | Email | Password |
| --- | --- | --- |
| Admin | `admin@example.com` | `admin123` |
| Customers | `arif@`, `farhana@`, `tanvir@`, `sadia@`, `rakib@example.com` | `demo1234` |

```bash
python manage.py seed_demo --reset   # wipe the bank and re-create the demo
python manage.py seed_demo --empty   # wipe the bank and leave it empty
```

Both ask for confirmation (add `--yes` to skip it). Django superusers are never deleted. Without demo data, the home page offers to create the first admin.

To browse the raw tables, create a superuser with `python manage.py createsuperuser` and open `/django-admin/`. This is separate from the bank's own admin panel at `/bank-admin/`.

---

## Running the tests

```bash
python manage.py test
```

33 tests. Django creates a temporary `test_ab_bank` database (or an in-memory SQLite database), so your real data is never touched. They cover:

- **Parity with the original program:** the original console classes were run on 9 scenarios, and their state after each step is recorded in `bank/test_data/original-python-outputs.json`. The Django models must reach the same state at every step, except where the original was buggy, where they must refuse.
- **Business rules:** amount parsing, bank and customer switches, transfers, the loan limit, loan repayment, history order and filters.
- **Auth:** sign-up validation, password hashing, case-insensitive email sign-in, role checks, sign-in throttling.
- **Pages:** every page and tab, the transfer confirmation, admin actions, delete confirmation, access control, CSRF enforcement, and HTML escaping.
- **Management command:** `seed_demo`, including `--reset` and `--empty`.

---

## Project structure

```
├── manage.py
├── config/
│   ├── settings.py          # reads secrets and the database from .env
│   └── urls.py              # /django-admin/ and the bank app
└── bank/
    ├── models.py            # Bank, Customer, BankAdmin, Transaction, and all money rules
    ├── services.py          # opening accounts, sign-in with throttling, deletion
    ├── forms.py             # input parsing and validation
    ├── views.py             # one function per page
    ├── urls.py
    ├── context_processors.py
    ├── templatetags/        # |tk filter (Bangladeshi number grouping)
    ├── templates/bank/      # HTML templates
    ├── static/bank/         # styles.css
    ├── management/commands/seed_demo.py
    ├── migrations/
    ├── tests.py
    └── test_data/           # recorded output of the original program
```

### Data model

| Model | Table | Notes |
| --- | --- | --- |
| `Bank` | `bank` | A single row: the bank's name and its loan and withdrawal switches |
| `Customer` | `customer` | One-to-one with Django's `User`. Holds the account number, type, balance, loan, loans left, and the loan switch |
| `BankAdmin` | `bank_admin` | One-to-one with Django's `User` |
| `Transaction` | `bank_transaction` | `kind` is one of `deposit`, `withdraw`, `transfer_out`, `transfer_in`, `loan`, `loan_payment`. Also stores `balance_after` |

Every money operation (`deposit`, `withdraw`, `transfer`, `take_loan`, `pay_loan`) is a method on `Customer`. Each returns a `Result(ok, message)`, so the rules apply the same way no matter which view calls them.

### Business rules

- Amounts are whole Taka, from 1 to 10,000,000 per transaction. Commas are allowed when typing.
- Account numbers are 10 digits, never start with 0, and are unique.
- Customers get 2 loans per cycle and must repay in full to get 2 more.
- All loans together are capped at `2 × (balance − loan owed)`.
- One email can have only one account (customer or admin). Emails are matched without regard to case or extra spaces.
- Passwords follow Django's validators: at least 8 characters, not only numbers, not a common password, and not too similar to the user's details.

---

## Improvements over the original console app

The original was a menu-driven Python script that kept its data in memory. This rewrite fixes these problems:

- **Stability and storage:** invalid input (letters, `1,000`, `12.5`) no longer crashes the app, and data is saved in a database.
- **Money logic:** loans could be taken on top of borrowed money; turning loans off for a customer didn't actually block the loan; some checks lived only in the menus. All rules now live in the models.
- **Accounts:** duplicate emails were possible; about 1 in 10 account numbers lost a leading zero; account numbers could collide; new customers were never told their number.
- **Security:** anyone could make themselves an admin; passwords were stored in plain text; there was no limit on wrong passwords; email and phone weren't checked.
- **UX:** confusing messages (for example "BANKRUPT" when withdrawals were paused), a typo in an account type ("Cuurent"), menus that couldn't be left, and deletions that didn't ask first.

---

## Troubleshooting

| Error | Fix |
| --- | --- |
| `Access denied for user 'ab_bank_user'` | `DB_PASSWORD` in `.env` doesn't match the MySQL user |
| `Can't connect to MySQL server` | Start the MySQL service (on Windows, the `MySQL80` service) |
| `Unknown database 'ab_bank'` | Run the `CREATE DATABASE` statement above |
| `Set DJANGO_SECRET_KEY in your .env file` | Add `DJANGO_SECRET_KEY`, or set `DJANGO_DEBUG=1` for local use |
| `'cryptography' package is required` | Run `pip install -r requirements.txt` inside the virtual environment |
| Page has no styling | `runserver` serves static files only when `DJANGO_DEBUG=1` |

## Deployment notes

This project is set up for local use. Before putting it online you would need to:

- set `DJANGO_DEBUG=0`, a strong `DJANGO_SECRET_KEY`, and real `DJANGO_ALLOWED_HOSTS`;
- serve it over HTTPS and turn on the secure-cookie settings;
- run `collectstatic` and serve static files from a web server or WhiteNoise;
- use a shared cache such as Redis or Memcached. The sign-in throttle uses Django's in-memory cache, which is per process and resets on restart.

## License

This project is licensed under the [MIT License](LICENSE).
