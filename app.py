import csv
import io
import os
import sqlite3
from functools import wraps
from datetime import date, datetime
from pathlib import Path

from flask import Flask, jsonify, make_response, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", BASE_DIR / "data" / "expenses.db"))

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-this-secret")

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
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    # Keep local databases created by earlier versions compatible with accounts.
    expense_columns = {row["name"] for row in db.execute("PRAGMA table_info(expenses)")}
    if "user_id" not in expense_columns:
        db.execute("ALTER TABLE expenses ADD COLUMN user_id INTEGER REFERENCES users(id)")
    budget_columns = {row["name"] for row in db.execute("PRAGMA table_info(budgets)")}
    if "user_id" not in budget_columns:
        db.execute("ALTER TABLE budgets ADD COLUMN user_id INTEGER REFERENCES users(id)")
    # Older databases used a global (category, month) uniqueness rule. Rebuild
    # that table once so two accounts can budget the same category independently.
    budget_index = db.execute("PRAGMA index_list(budgets)").fetchall()
    legacy_unique = any(
        index[1] and [column[2] for column in db.execute(f"PRAGMA index_info('{index[1]}')").fetchall()] == ["category", "month"]
        for index in budget_index
    )
    if legacy_unique:
        db.execute("ALTER TABLE budgets RENAME TO budgets_legacy")
        db.execute(
            """CREATE TABLE budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount >= 0),
                month TEXT NOT NULL,
                user_id INTEGER REFERENCES users(id),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(category, month, user_id)
            )"""
        )
        db.execute("INSERT INTO budgets (id, category, amount, month, user_id, created_at) SELECT id, category, amount, month, user_id, created_at FROM budgets_legacy")
        db.execute("DROP TABLE budgets_legacy")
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


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required"}), 401
            return redirect(url_for("auth", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    db = get_db()
    user = db.execute("SELECT id, name, email, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    db.close()
    return row_dict(user)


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


def dashboard_data(month, user_id):
    db = get_db()
    scope = ("user_id = ?", user_id)
    total = db.execute(f"SELECT COALESCE(SUM(amount), 0) AS value FROM expenses WHERE {scope[0]} AND substr(expense_date, 1, 7) = ?", (user_id, month)).fetchone()["value"]
    count = db.execute(f"SELECT COUNT(*) AS value FROM expenses WHERE {scope[0]} AND substr(expense_date, 1, 7) = ?", (user_id, month)).fetchone()["value"]
    previous_month = db.execute(f"SELECT COALESCE(SUM(amount), 0) AS value FROM expenses WHERE {scope[0]} AND substr(expense_date, 1, 7) = strftime('%Y-%m', date(? || '-01', '-1 month'))", (user_id, month)).fetchone()["value"]
    by_category = db.execute(f"SELECT category, ROUND(SUM(amount), 2) AS total FROM expenses WHERE {scope[0]} AND substr(expense_date, 1, 7) = ? GROUP BY category ORDER BY total DESC", (user_id, month)).fetchall()
    daily = db.execute(f"SELECT expense_date AS day, ROUND(SUM(amount), 2) AS total FROM expenses WHERE {scope[0]} AND substr(expense_date, 1, 7) = ? GROUP BY expense_date ORDER BY expense_date", (user_id, month)).fetchall()
    budgets = db.execute("SELECT category, amount FROM budgets WHERE user_id = ? AND month = ? ORDER BY category", (user_id, month)).fetchall()
    recent = db.execute("SELECT * FROM expenses WHERE user_id = ? ORDER BY expense_date DESC, id DESC LIMIT 8", (user_id,)).fetchall()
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
@login_required
def index():
    return render_template("index.html", categories=CATEGORIES, current_month=date.today().strftime("%Y-%m"), user=current_user())


@app.route("/auth", methods=["GET", "POST"])
def auth():
    if session.get("user_id"):
        return redirect(url_for("index"))
    error = None
    mode = request.args.get("mode", "login")
    if request.method == "POST":
        mode = request.form.get("mode", "login")
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        if mode == "register":
            name = request.form.get("name", "").strip()
            if not name or not email or len(password) < 8:
                error = "Enter your name and email, and use a password of at least 8 characters."
            elif db.execute("SELECT id FROM users WHERE email = ? COLLATE NOCASE", (email,)).fetchone():
                error = "An account with that email already exists."
            else:
                cursor = db.execute("INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)", (name, email, generate_password_hash(password)))
                db.commit()
                session.clear()
                session["user_id"] = cursor.lastrowid
                db.close()
                return redirect(url_for("index"))
        else:
            user = db.execute("SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)).fetchone()
            if not user or not check_password_hash(user["password_hash"], password):
                error = "Email or password is incorrect."
            else:
                session.clear()
                session["user_id"] = user["id"]
                db.close()
                return redirect(request.args.get("next") or url_for("index"))
        db.close()
    return render_template("auth.html", mode=mode, error=error)


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth"))


@app.get("/profile")
@login_required
def profile():
    return render_template("profile.html", user=current_user())


@app.route("/api/expenses", methods=["GET", "POST"])
@login_required
def expenses():
    db = get_db()
    user_id = session["user_id"]
    if request.method == "POST":
        try:
            values = validate_expense(request.get_json(silent=True) or {})
        except ValueError as error:
            db.close()
            return jsonify({"error": str(error)}), 400
        cursor = db.execute("INSERT INTO expenses (title, amount, category, expense_date, notes, user_id) VALUES (?, ?, ?, ?, ?, ?)", (*values, user_id))
        db.commit()
        expense = db.execute("SELECT * FROM expenses WHERE id = ?", (cursor.lastrowid,)).fetchone()
        db.close()
        return jsonify(row_dict(expense)), 201
    month = request.args.get("month")
    query = "SELECT * FROM expenses WHERE user_id = ?"
    params = [user_id]
    if month:
        query += " AND substr(expense_date, 1, 7) = ?"
        params.append(month)
    query += " ORDER BY expense_date DESC, id DESC"
    rows = db.execute(query, params).fetchall()
    db.close()
    return jsonify([row_dict(row) for row in rows])


@app.route("/api/expenses/<int:expense_id>", methods=["PUT", "DELETE"])
@login_required
def expense_detail(expense_id):
    db = get_db()
    user_id = session["user_id"]
    if request.method == "DELETE":
        cursor = db.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id))
        db.commit()
        db.close()
        return ("", 204) if cursor.rowcount else (jsonify({"error": "Expense not found"}), 404)
    existing = db.execute("SELECT * FROM expenses WHERE id = ? AND user_id = ?", (expense_id, user_id)).fetchone()
    if not existing:
        db.close()
        return jsonify({"error": "Expense not found"}), 404
    try:
        values = validate_expense(request.get_json(silent=True) or {})
    except ValueError as error:
        db.close()
        return jsonify({"error": str(error)}), 400
    db.execute("UPDATE expenses SET title = ?, amount = ?, category = ?, expense_date = ?, notes = ? WHERE id = ? AND user_id = ?", (*values, expense_id, user_id))
    db.commit()
    updated = db.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
    db.close()
    return jsonify(row_dict(updated))


@app.route("/api/budgets", methods=["GET", "POST"])
@login_required
def budgets():
    db = get_db()
    user_id = session["user_id"]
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
        existing = db.execute("SELECT id FROM budgets WHERE user_id = ? AND category = ? AND month = ?", (user_id, category, month)).fetchone()
        if existing:
            db.execute("UPDATE budgets SET amount = ? WHERE id = ?", (amount, existing["id"]))
        else:
            db.execute("INSERT INTO budgets (category, amount, month, user_id) VALUES (?, ?, ?, ?)", (category, amount, month, user_id))
        db.commit()
    month = request.args.get("month")
    query = "SELECT * FROM budgets WHERE user_id = ?" + (" AND month = ?" if month else "") + " ORDER BY month DESC, category"
    rows = db.execute(query, (user_id, month) if month else (user_id,)).fetchall()
    db.close()
    return jsonify([row_dict(row) for row in rows])


@app.route("/api/dashboard")
@login_required
def dashboard():
    return jsonify(dashboard_data(month_filter(), session["user_id"]))


@app.route("/api/reports.csv")
@login_required
def report_csv():
    month = month_filter()
    db = get_db()
    rows = db.execute("SELECT expense_date, title, category, amount, notes FROM expenses WHERE user_id = ? AND substr(expense_date, 1, 7) = ? ORDER BY expense_date", (session["user_id"], month)).fetchall()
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
