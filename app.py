import csv
import io
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

from flask import Flask, jsonify, make_response, render_template, request


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", BASE_DIR / "data" / "expenses.db"))

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False

CATEGORIES = ["Housing", "Food", "Transport", "Shopping", "Health", "Entertainment", "Utilities", "Travel", "Other"]


def get_db():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            amount REAL NOT NULL CHECK(amount >= 0),
            category TEXT NOT NULL,
            expense_date TEXT NOT NULL,
            notes TEXT DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS budgets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT NOT NULL,
            amount REAL NOT NULL CHECK(amount >= 0),
            month TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(category, month)
        );
        """
    )
    if db.execute("SELECT COUNT(*) AS count FROM expenses").fetchone()["count"] == 0:
        seed_expenses = [
            ("Rent", 1450, "Housing", "2026-07-01", "Monthly rent"),
            ("Grocery run", 86.40, "Food", "2026-07-03", "Weekly groceries"),
            ("Train pass", 62, "Transport", "2026-07-04", "Commuting"),
            ("Dinner with friends", 74.50, "Food", "2026-07-07", ""),
            ("New headphones", 129, "Shopping", "2026-07-10", ""),
            ("Electricity bill", 91.22, "Utilities", "2026-07-12", ""),
            ("Gym membership", 39, "Health", "2026-07-14", ""),
            ("Weekend hotel", 235, "Travel", "2026-07-18", ""),
            ("Coffee", 4.80, "Food", "2026-06-28", ""),
            ("Pharmacy", 28.15, "Health", "2026-06-21", ""),
        ]
        db.executemany("INSERT INTO expenses (title, amount, category, expense_date, notes) VALUES (?, ?, ?, ?, ?)", seed_expenses)
    if db.execute("SELECT COUNT(*) AS count FROM budgets").fetchone()["count"] == 0:
        db.executemany(
            "INSERT INTO budgets (category, amount, month) VALUES (?, ?, ?)",
            [("Housing", 1500, "2026-07"), ("Food", 450, "2026-07"), ("Transport", 180, "2026-07"), ("Shopping", 250, "2026-07"), ("Health", 150, "2026-07"), ("Travel", 300, "2026-07"), ("Utilities", 160, "2026-07")],
        )
    db.commit()
    db.close()


def row_dict(row):
    return dict(row) if row else None


def validate_expense(payload):
    title = str(payload.get("title", "")).strip()
    category = str(payload.get("category", "Other")).strip()
    if not title:
        raise ValueError("A title is required")
    if category not in CATEGORIES:
        raise ValueError("Choose a valid category")
    try:
        amount = round(float(payload.get("amount")), 2)
    except (TypeError, ValueError):
        raise ValueError("Amount must be a number")
    if amount < 0:
        raise ValueError("Amount cannot be negative")
    expense_date = str(payload.get("expense_date", date.today().isoformat()))
    try:
        datetime.strptime(expense_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Date must use YYYY-MM-DD")
    return title, amount, category, expense_date, str(payload.get("notes", "")).strip()


def month_filter():
    return request.args.get("month", date.today().strftime("%Y-%m"))


def dashboard_data(month):
    db = get_db()
    total = db.execute("SELECT COALESCE(SUM(amount), 0) AS value FROM expenses WHERE substr(expense_date, 1, 7) = ?", (month,)).fetchone()["value"]
    count = db.execute("SELECT COUNT(*) AS value FROM expenses WHERE substr(expense_date, 1, 7) = ?", (month,)).fetchone()["value"]
    previous_month = db.execute("SELECT COALESCE(SUM(amount), 0) AS value FROM expenses WHERE substr(expense_date, 1, 7) = strftime('%Y-%m', date(? || '-01', '-1 month'))", (month,)).fetchone()["value"]
    by_category = db.execute("SELECT category, ROUND(SUM(amount), 2) AS total FROM expenses WHERE substr(expense_date, 1, 7) = ? GROUP BY category ORDER BY total DESC", (month,)).fetchall()
    daily = db.execute("SELECT expense_date AS day, ROUND(SUM(amount), 2) AS total FROM expenses WHERE substr(expense_date, 1, 7) = ? GROUP BY expense_date ORDER BY expense_date", (month,)).fetchall()
    budgets = db.execute("SELECT category, amount FROM budgets WHERE month = ? ORDER BY category", (month,)).fetchall()
    recent = db.execute("SELECT * FROM expenses ORDER BY expense_date DESC, id DESC LIMIT 8").fetchall()
    db.close()
    category_totals = [row_dict(row) for row in by_category]
    budget_rows = []
    for budget in budgets:
        spent = next((item["total"] for item in category_totals if item["category"] == budget["category"]), 0)
        budget_rows.append({"category": budget["category"], "budget": budget["amount"], "spent": spent, "remaining": round(budget["amount"] - spent, 2), "percent": round((spent / budget["amount"]) * 100) if budget["amount"] else 0})
    insights = []
    if total:
        change = ((total - previous_month) / previous_month * 100) if previous_month else 0
        insights.append({"type": "trend", "title": "Monthly trend", "text": f"Spending is {'up' if change >= 0 else 'down'} {abs(change):.0f}% from last month."})
    if category_totals:
        top = category_totals[0]
        insights.append({"type": "focus", "title": "Biggest category", "text": f"{top['category']} accounts for {top['total'] / total * 100:.0f}% of this month’s spending."})
    for budget in budget_rows:
        if budget["percent"] >= 80:
            insights.append({"type": "alert", "title": "Budget alert", "text": f"{budget['category']} is at {budget['percent']}% of its monthly budget."})
    if not insights:
        insights.append({"type": "positive", "title": "Ready to analyse", "text": "Add expenses to generate personalised spending insights."})
    return {"month": month, "total": round(total, 2), "previous_total": round(previous_month, 2), "transaction_count": count, "by_category": category_totals, "daily": [row_dict(row) for row in daily], "budgets": budget_rows, "recent": [row_dict(row) for row in recent], "insights": insights}


@app.route("/")
def index():
    return render_template("index.html", categories=CATEGORIES, current_month=date.today().strftime("%Y-%m"))


@app.route("/api/expenses", methods=["GET", "POST"])
def expenses():
    db = get_db()
    if request.method == "POST":
        try:
            values = validate_expense(request.get_json(silent=True) or {})
        except ValueError as error:
            db.close()
            return jsonify({"error": str(error)}), 400
        cursor = db.execute("INSERT INTO expenses (title, amount, category, expense_date, notes) VALUES (?, ?, ?, ?, ?)", values)
        db.commit()
        expense = db.execute("SELECT * FROM expenses WHERE id = ?", (cursor.lastrowid,)).fetchone()
        db.close()
        return jsonify(row_dict(expense)), 201
    month = request.args.get("month")
    query = "SELECT * FROM expenses"
    params = []
    if month:
        query += " WHERE substr(expense_date, 1, 7) = ?"
        params.append(month)
    query += " ORDER BY expense_date DESC, id DESC"
    rows = db.execute(query, params).fetchall()
    db.close()
    return jsonify([row_dict(row) for row in rows])


@app.route("/api/expenses/<int:expense_id>", methods=["PUT", "DELETE"])
def expense_detail(expense_id):
    db = get_db()
    if request.method == "DELETE":
        cursor = db.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        db.commit()
        db.close()
        return ("", 204) if cursor.rowcount else (jsonify({"error": "Expense not found"}), 404)
    existing = db.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
    if not existing:
        db.close()
        return jsonify({"error": "Expense not found"}), 404
    try:
        values = validate_expense(request.get_json(silent=True) or {})
    except ValueError as error:
        db.close()
        return jsonify({"error": str(error)}), 400
    db.execute("UPDATE expenses SET title = ?, amount = ?, category = ?, expense_date = ?, notes = ? WHERE id = ?", (*values, expense_id))
    db.commit()
    updated = db.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
    db.close()
    return jsonify(row_dict(updated))


@app.route("/api/budgets", methods=["GET", "POST"])
def budgets():
    db = get_db()
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        category = str(payload.get("category", "")).strip()
        month = str(payload.get("month", "")).strip()
        try:
            amount = round(float(payload.get("amount")), 2)
            datetime.strptime(month, "%Y-%m")
            if category not in CATEGORIES or amount < 0:
                raise ValueError
        except (TypeError, ValueError):
            db.close()
            return jsonify({"error": "Category, valid month, and positive amount are required"}), 400
        db.execute("INSERT INTO budgets (category, amount, month) VALUES (?, ?, ?) ON CONFLICT(category, month) DO UPDATE SET amount = excluded.amount", (category, amount, month))
        db.commit()
    month = request.args.get("month")
    query = "SELECT * FROM budgets" + (" WHERE month = ?" if month else "") + " ORDER BY month DESC, category"
    rows = db.execute(query, (month,) if month else ()).fetchall()
    db.close()
    return jsonify([row_dict(row) for row in rows])


@app.route("/api/dashboard")
def dashboard():
    return jsonify(dashboard_data(month_filter()))


@app.route("/api/reports.csv")
def report_csv():
    month = month_filter()
    db = get_db()
    rows = db.execute("SELECT expense_date, title, category, amount, notes FROM expenses WHERE substr(expense_date, 1, 7) = ? ORDER BY expense_date", (month,)).fetchall()
    db.close()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Description", "Category", "Amount", "Notes"])
    writer.writerows([[row["expense_date"], row["title"], row["category"], row["amount"], row["notes"]] for row in rows])
    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv"
    response.headers["Content-Disposition"] = f'attachment; filename="expense-report-{month}.csv"'
    return response


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "service": "expense-analytics"})


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=os.getenv("FLASK_DEBUG", "0") == "1")
