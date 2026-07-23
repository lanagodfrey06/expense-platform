# Ledgerly — Distributed Expense Analytics Platform

A full-stack Flask expense management application with SQLite persistence, interactive analytics, automated insights, CSV reporting, and Docker support.

## Run locally

```powershell
python -m venv .venv
\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open `http://localhost:5000`.

## Run with Docker

```powershell
docker compose up --build
```

The SQLite database is persisted in the `expense-data` Docker volume.

## REST API

- `GET /api/health` — service health check
- `GET /api/dashboard?month=YYYY-MM` — totals, trends, categories, budgets, and insights
- `GET /api/expenses?month=YYYY-MM` — list expenses
- `POST /api/expenses` — create an expense
- `PUT /api/expenses/<id>` — update an expense
- `DELETE /api/expenses/<id>` — delete an expense
- `GET /api/budgets?month=YYYY-MM` — list budgets
- `POST /api/budgets` — create or update a category budget
- `GET /api/reports.csv?month=YYYY-MM` — download a CSV report

Example expense payload:

```json
{
  "title": "Team lunch",
  "amount": 42.50,
  "category": "Food",
  "expense_date": "2026-07-23",
  "notes": "Quarterly planning"
}
```
