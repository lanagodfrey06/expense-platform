# Ledgerly

## Expense analytics platform

Ledgerly is a full-stack expense management platform for recording transactions, setting monthly budgets, and turning spending history into useful financial insights.

It is designed as a small but realistic production-style system: users authenticate with JWTs, every personal record is scoped to its owner, analytics and report generation can run asynchronously, and the application can be run locally with SQLite or as a multi-service Docker deployment with PostgreSQL and Redis.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.0-000000?logo=flask&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest-2ea44f)
![CI](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)

## Why this project

Ledgerly demonstrates how a user-facing product can be backed by a well-structured API and a deployment setup that scales beyond a single development process. The project focuses on practical engineering concerns employers look for in an application:

- Secure authentication and password hashing
- Per-user authorization and data isolation
- Relational data modelling with ownership and integrity constraints
- Input validation and useful API error responses
- Responsive dashboard UX with charts and automatic insights
- Background processing with Celery and Redis
- Local development, containerization, and continuous integration

## Core features

### Product features

- Create an account and sign in
- Add, edit, delete, and browse expenses
- Categorise spending across nine supported categories
- Filter transactions by month, date range, category, and amount range
- Set or update category budgets for individual months
- View total spending, transaction counts, category breakdowns, daily activity, and budget health
- Compare monthly spending with the previous month
- Receive automatically generated trend, focus, and budget-alert insights
- Export a month of transactions as CSV

### Engineering features

- JWT bearer-token authentication for protected API routes
- Passwords stored as Werkzeug password hashes rather than plain text
- User ownership enforced in expense, budget, dashboard, and job queries
- SQLite support for fast local development and PostgreSQL support for Docker
- Celery task support for analytics and CSV report generation
- Eager Celery mode by default locally; Redis-backed jobs in Docker
- Health endpoint for service checks: `GET /api/health`
- Automated pytest and Flake8 checks on pushes and pull requests

## Architecture

```text
Browser dashboard
        |
        v
Flask application  ---->  SQLite (local) / PostgreSQL (Docker)
        |
        +------------->  Celery  ---->  Redis
                              |
                              +---- analytics and CSV report jobs
```

The frontend is served by Flask and uses vanilla JavaScript, Chart.js, and the JSON API. The backend is organised around SQLAlchemy models for users, expenses, budgets, and tracked background jobs.

## Technology stack

| Area | Technology |
| --- | --- |
| Backend | Python, Flask, Flask-SQLAlchemy |
| Authentication | Flask-JWT-Extended, Werkzeug password hashing |
| Database | SQLite for local development, PostgreSQL 16 for Docker |
| Background work | Celery with Redis broker/result backend |
| Frontend | HTML, CSS, vanilla JavaScript, Chart.js |
| Application server | Gunicorn |
| Quality | pytest, Flake8, GitHub Actions |
| Runtime | Python 3.12, Docker Compose |

## Getting started

### Option 1: Run locally

The local setup uses SQLite and Celery eager mode, so Redis and PostgreSQL are not required.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:JWT_SECRET_KEY = "replace-with-a-local-secret"
python app.py
```

Open [http://localhost:5000](http://localhost:5000), create an account, and add a transaction.

By default, the SQLite database is created at `data/expenses.db`. Useful local configuration options include:

```powershell
$env:DATABASE_URL = "postgresql+psycopg://user:password@localhost:5432/expenses"
$env:CELERY_TASK_ALWAYS_EAGER = "0"
$env:CELERY_BROKER_URL = "redis://localhost:6379/0"
$env:CELERY_RESULT_BACKEND = "redis://localhost:6379/1"
```

### Option 2: Run the full stack with Docker

```powershell
docker compose up --build
```

This starts:

- `expense-platform`: Gunicorn application server on port `5000`
- `worker`: Celery worker for asynchronous jobs
- `postgres`: PostgreSQL 16 database
- `redis`: broker and result backend

For any real deployment, replace the example database password and `JWT_SECRET_KEY` in `docker-compose.yml` with secrets managed outside source control.

## API overview

Register or sign in to receive an access token:

```http
POST /api/auth/register
POST /api/auth/login
```

Use the token on protected requests:

```http
Authorization: Bearer <access_token>
```

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | Public service health check |
| `GET, POST /api/expenses` | List or create expenses |
| `PUT, DELETE /api/expenses/<id>` | Update or remove an owned expense |
| `GET, POST /api/budgets` | List or set monthly category budgets |
| `GET /api/dashboard?month=YYYY-MM` | Return dashboard metrics and insights |
| `POST /api/jobs/analytics` | Queue analytics generation |
| `GET /api/jobs/<job_id>` | Check an owned background job |
| `GET /api/reports.csv?month=YYYY-MM` | Generate or queue a CSV report |

## Testing and code quality

Run the checks locally:

```powershell
pytest -q
flake8 app.py tests
```

The test suite covers public versus protected routes, registration and login, expense CRUD, query filters, cross-user isolation, budgets, dashboard calculations, CSV reporting, and model persistence. GitHub Actions runs the same test and lint commands for pushes and pull requests.

## Project structure

```text
.
├── app.py                    # Flask app, models, routes, and Celery tasks
├── templates/index.html      # Responsive dashboard and client-side interactions
├── tests/                    # API and persistence tests
├── Dockerfile                # Gunicorn application image
├── docker-compose.yml        # App, worker, PostgreSQL, and Redis services
├── requirements.txt          # Pinned Python dependencies
└── .github/workflows/ci.yml  # Automated test and lint workflow
```

## Security and production considerations

The application includes the core controls needed for a portfolio implementation, including hashed passwords, JWT-protected routes, owner-scoped queries, validation, and database constraints. Before production use, the deployment would still need environment-managed secrets, HTTPS, secure cookie/token policy review, database migrations, rate limiting, observability, and a formal backup strategy.

## Possible next steps

- Add database migrations with Alembic/Flask-Migrate
- Add recurring expenses and receipt uploads
- Add pagination and API documentation with OpenAPI
- Add role-based access for shared household or team budgets
- Add application logging, metrics, and a production deployment pipeline

## License

No license has been specified yet. Add one before distributing the project publicly.


