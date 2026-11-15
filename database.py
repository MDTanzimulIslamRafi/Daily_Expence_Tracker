import hashlib
import hmac
import os

import mysql.connector
from mysql.connector import Error

from config import DB_PASSWORD

DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": DB_PASSWORD,
    "database": "expense_tracker",
}

def get_connection():
    return mysql.connector.connect(**DB_CONFIG)

def test_connection():
    try:
        conn = get_connection()
        ok = conn.is_connected()
        conn.close()
        return ok
    except Error as e:
        print("Database error:", e)
        return False

def query(sql, params=()):
    conn = get_connection()
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        conn.close()

def query_one(sql, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None

def execute(sql, params=()):
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid, cur.rowcount
    finally:
        conn.close()

def _hash_password(password, salt=None):
    salt = salt or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 100_000).hex()
    return f"{salt}${digest}"

def _check_password(password, stored):
    salt, _ = stored.split("$")
    return hmac.compare_digest(_hash_password(password, salt), stored)

def create_user(username, password):
    if query_one("SELECT user_id FROM users WHERE username = %s", (username,)):
        return None
    uid, _ = execute(
        "INSERT INTO users (username, password_hash) VALUES (%s, %s)",
        (username, _hash_password(password)),
    )
    return uid

def login_user(username, password):
    user = query_one("SELECT * FROM users WHERE username = %s", (username,))
    if user and _check_password(password, user["password_hash"]):
        return user
    return None

def add_category(user_id, name, cat_type):
    exists = query_one(
        "SELECT category_id FROM categories WHERE user_id=%s AND name=%s AND type=%s",
        (user_id, name, cat_type),
    )
    if exists:
        return None
    cid, _ = execute(
        "INSERT INTO categories (user_id, name, type) VALUES (%s, %s, %s)",
        (user_id, name, cat_type),
    )
    return cid

def list_categories(user_id, cat_type=None):
    if cat_type:
        return query(
            "SELECT * FROM categories WHERE user_id=%s AND type=%s ORDER BY category_id",
            (user_id, cat_type),
        )
    return query("SELECT * FROM categories WHERE user_id=%s ORDER BY type, category_id", (user_id,))

def get_category(user_id, category_id):
    return query_one(
        "SELECT * FROM categories WHERE user_id=%s AND category_id=%s", (user_id, category_id)
    )

def rename_category(user_id, category_id, new_name):
    _, n = execute(
        "UPDATE categories SET name=%s WHERE user_id=%s AND category_id=%s",
        (new_name, user_id, category_id),
    )
    return n > 0

def delete_category(user_id, category_id):
    used = query_one(
        "SELECT COUNT(*) AS c FROM transactions WHERE user_id=%s AND category_id=%s",
        (user_id, category_id),
    )
    if used["c"] > 0:
        return False
    execute("DELETE FROM budgets WHERE user_id=%s AND category_id=%s", (user_id, category_id))
    _, n = execute(
        "DELETE FROM categories WHERE user_id=%s AND category_id=%s", (user_id, category_id)
    )
    return n > 0

def add_transaction(user_id, category_id, amount, trans_date, description=""):
    tid, _ = execute(
        """INSERT INTO transactions (user_id, category_id, amount, trans_date, description)
           VALUES (%s, %s, %s, %s, %s)""",
        (user_id, category_id, amount, trans_date, description),
    )
    return tid

def update_transaction(user_id, transaction_id, category_id, amount, trans_date, description):
    _, n = execute(
        """UPDATE transactions
           SET category_id=%s, amount=%s, trans_date=%s, description=%s
           WHERE user_id=%s AND transaction_id=%s""",
        (category_id, amount, trans_date, description, user_id, transaction_id),
    )
    return n > 0

def delete_transaction(user_id, transaction_id):
    _, n = execute(
        "DELETE FROM transactions WHERE user_id=%s AND transaction_id=%s",
        (user_id, transaction_id),
    )
    return n > 0

def get_transaction(user_id, transaction_id):
    return query_one(
        """SELECT t.*, c.name AS category, c.type
           FROM transactions t JOIN categories c ON t.category_id = c.category_id
           WHERE t.user_id=%s AND t.transaction_id=%s""",
        (user_id, transaction_id),
    )

def search_transactions(user_id, keyword=None, cat_type=None, category_id=None,
                        date_from=None, date_to=None, min_amount=None, max_amount=None,
                        limit=None):
    sql = """SELECT t.transaction_id, t.trans_date, c.name AS category, c.type,
                    t.amount, t.description
             FROM transactions t JOIN categories c ON t.category_id = c.category_id
             WHERE t.user_id = %s"""
    params = [user_id]
    if keyword:
        sql += " AND (t.description LIKE %s OR c.name LIKE %s)"
        params += [f"%{keyword}%", f"%{keyword}%"]
    if cat_type:
        sql += " AND c.type = %s"
        params.append(cat_type)
    if category_id:
        sql += " AND t.category_id = %s"
        params.append(category_id)
    if date_from:
        sql += " AND t.trans_date >= %s"
        params.append(date_from)
    if date_to:
        sql += " AND t.trans_date <= %s"
        params.append(date_to)
    if min_amount is not None:
        sql += " AND t.amount >= %s"
        params.append(min_amount)
    if max_amount is not None:
        sql += " AND t.amount <= %s"
        params.append(max_amount)
    sql += " ORDER BY t.trans_date DESC, t.transaction_id DESC"
    if limit:
        sql += " LIMIT %s"
        params.append(int(limit))
    return query(sql, tuple(params))

def get_balance(user_id, date_from=None, date_to=None):
    sql = """SELECT
                COALESCE(SUM(CASE WHEN c.type='Income'  THEN t.amount END), 0) AS income,
                COALESCE(SUM(CASE WHEN c.type='Expense' THEN t.amount END), 0) AS expense
             FROM transactions t JOIN categories c ON t.category_id = c.category_id
             WHERE t.user_id = %s"""
    params = [user_id]
    if date_from:
        sql += " AND t.trans_date >= %s"
        params.append(date_from)
    if date_to:
        sql += " AND t.trans_date <= %s"
        params.append(date_to)
    row = query_one(sql, tuple(params))
    row["balance"] = row["income"] - row["expense"]
    return row

def month_range(month):
    import calendar
    y, m = int(month[:4]), int(month[5:7])
    last = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last:02d}"

def monthly_summary(user_id, month):
    start, end = month_range(month)
    return get_balance(user_id, start, end)

def category_totals(user_id, cat_type, date_from, date_to):
    return query(
        """SELECT c.name AS category, SUM(t.amount) AS total
           FROM transactions t JOIN categories c ON t.category_id = c.category_id
           WHERE t.user_id=%s AND c.type=%s AND t.trans_date BETWEEN %s AND %s
           GROUP BY c.category_id, c.name
           ORDER BY total DESC""",
        (user_id, cat_type, date_from, date_to),
    )

def yearly_monthly_totals(user_id, year):
    return query(
        """SELECT MONTH(t.trans_date) AS month,
                  COALESCE(SUM(CASE WHEN c.type='Income'  THEN t.amount END), 0) AS income,
                  COALESCE(SUM(CASE WHEN c.type='Expense' THEN t.amount END), 0) AS expense
           FROM transactions t JOIN categories c ON t.category_id = c.category_id
           WHERE t.user_id=%s AND YEAR(t.trans_date)=%s
           GROUP BY MONTH(t.trans_date)
           ORDER BY month""",
        (user_id, year),
    )

def set_budget(user_id, category_id, month, amount):
    execute(
        """INSERT INTO budgets (user_id, category_id, month_year, amount)
           VALUES (%s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE amount = VALUES(amount)""",
        (user_id, category_id, month, amount),
    )

def budget_status(user_id, month):
    return query(
        """SELECT c.name AS category, b.amount AS budget,
                  COALESCE((SELECT SUM(t.amount) FROM transactions t
                            WHERE t.user_id = b.user_id AND t.category_id = b.category_id
                                 AND LEFT(t.trans_date, 7) = b.month_year), 0) AS spent
           FROM budgets b JOIN categories c ON b.category_id = c.category_id
           WHERE b.user_id=%s AND b.month_year=%s
           ORDER BY c.name""",
        (user_id, month),
    )

def income_statement(user_id, date_from, date_to):
    income = category_totals(user_id, "Income", date_from, date_to)
    expense = category_totals(user_id, "Expense", date_from, date_to)
    total_income = sum(r["total"] for r in income)
    total_expense = sum(r["total"] for r in expense)
    return {
        "income": income,
        "expense": expense,
        "total_income": total_income,
        "total_expense": total_expense,
        "net_profit": total_income - total_expense,
    }

def ledger(user_id, date_from, date_to):
    opening = get_balance(user_id, None, _day_before(date_from))["balance"]
    rows = query(
        """SELECT t.trans_date, c.name AS category, c.type, t.amount, t.description
           FROM transactions t JOIN categories c ON t.category_id = c.category_id
           WHERE t.user_id=%s AND t.trans_date BETWEEN %s AND %s
           ORDER BY t.trans_date, t.transaction_id""",
        (user_id, date_from, date_to),
    )
    running = opening
    for r in rows:
        r["debit"] = r["amount"] if r["type"] == "Income" else 0
        r["credit"] = r["amount"] if r["type"] == "Expense" else 0
        running += r["debit"] - r["credit"]
        r["balance"] = running
    return opening, rows

def _day_before(date_str):
    from datetime import datetime, timedelta
    d = datetime.strptime(str(date_str), "%Y-%m-%d") - timedelta(days=1)
    return d.strftime("%Y-%m-%d")