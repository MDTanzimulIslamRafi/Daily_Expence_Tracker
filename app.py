import os
import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, session, url_for

import database as db
from main import build_summary_text, calculate_tax, offline_tips

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)


@app.template_filter("money")
def money(x):
    return f"{Decimal(x or 0):,.2f}"


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if "uid" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapper


def parse_amount(text):
    try:
        value = Decimal(text.strip())
        if not value.is_finite() or value <= 0 or value >= Decimal("10000000000"):
            return None
    except (InvalidOperation, AttributeError):
        return None
    return value


def parse_date(text, default=None):
    try:
        return datetime.strptime(text.strip(), "%Y-%m-%d").strftime("%Y-%m-%d")
    except (ValueError, AttributeError):
        return default


def clamp_date(text, default=None):
    d = parse_date(text, default)
    return min(d, date.today().strftime("%Y-%m-%d")) if d else d


@app.context_processor
def inject_max_date():
    return {"max_date": date.today().strftime("%Y-%m-%d")}


def parse_month(text):
    try:
        return datetime.strptime(text.strip(), "%Y-%m").strftime("%Y-%m")
    except (ValueError, AttributeError):
        return date.today().strftime("%Y-%m")


def clamp_year(value, default):
    if value is None or value < 1990 or value > 2100:
        return default
    return value


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:50]
        password = request.form.get("password", "")
        if not username or len(password) < 4:
            flash("Enter a username and a password of at least 4 characters.", "error")
        else:
            uid = db.create_user(username, password)
            if uid is None:
                flash("This username already exists.", "error")
            else:
                for name in ("Food", "Transport", "Bills"):
                    db.add_category(uid, name, "Expense")
                db.add_category(uid, "Salary", "Income")
                session["uid"] = uid
                session["username"] = username
                return redirect(url_for("home"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = db.login_user(request.form.get("username", "").strip(), request.form.get("password", ""))
        if user:
            session["uid"] = user["user_id"]
            session["username"] = user["username"]
            return redirect(url_for("home"))
        flash("Wrong username or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def home():
    return render_template("home.html")


@app.route("/balance")
@login_required
def balance():
    return render_template("balance.html", b=db.get_balance(session["uid"]))


@app.route("/transactions")
@login_required
def transactions():
    uid = session["uid"]
    keys = ("keyword", "type", "date_from", "date_to", "min_amount", "max_amount")
    f = {k: request.args.get(k, "").strip() for k in keys}
    filtered = any(f.values())
    rows = db.search_transactions(
        uid,
        keyword=f["keyword"] or None,
        cat_type=f["type"] if f["type"] in ("Income", "Expense") else None,
        date_from=clamp_date(f["date_from"]),
        date_to=clamp_date(f["date_to"]),
        min_amount=parse_amount(f["min_amount"]),
        max_amount=parse_amount(f["max_amount"]),
        limit=None if filtered else 20,
    )
    return render_template("transactions.html", rows=rows, f=f, filtered=filtered)


@app.route("/transactions/add/<kind>", methods=["GET", "POST"])
@login_required
def add_transaction(kind):
    if kind not in ("Income", "Expense"):
        return redirect(url_for("transactions"))
    uid = session["uid"]
    today = date.today().strftime("%Y-%m-%d")
    if request.method == "POST":
        cid = request.form.get("category_id", type=int)
        cat = db.get_category(uid, cid) if cid else None
        amount = parse_amount(request.form.get("amount", ""))
        d = parse_date(request.form.get("date", ""), today)
        desc = request.form.get("description", "").strip()[:200]
        if not cat or cat["type"] != kind:
            flash("Choose a valid category.", "error")
        elif d > today:
            flash("Date cannot be in the future.", "error")
        elif amount is None:
            flash("Enter a valid positive amount.", "error")
        else:
            db.add_transaction(uid, cid, amount, d, desc)
            flash(f"{kind} saved.", "success")
            return redirect(url_for("transactions"))
    return render_template("transaction_form.html", kind=kind, cats=db.list_categories(uid, kind), today=today, tx=None)


@app.route("/transactions/<int:tid>/edit", methods=["GET", "POST"])
@login_required
def edit_transaction(tid):
    uid = session["uid"]
    today = date.today().strftime("%Y-%m-%d")
    tx = db.get_transaction(uid, tid)
    if not tx:
        flash("Record not found.", "error")
        return redirect(url_for("transactions"))
    if request.method == "POST":
        cid = request.form.get("category_id", type=int)
        cat = db.get_category(uid, cid) if cid else None
        amount = parse_amount(request.form.get("amount", ""))
        d = parse_date(request.form.get("date", ""), str(tx["trans_date"]))
        desc = request.form.get("description", "").strip()[:200]
        if not cat or cat["type"] != tx["type"]:
            flash("Choose a valid category.", "error")
        elif d > today:
            flash("Date cannot be in the future.", "error")
        elif amount is None:
            flash("Enter a valid positive amount.", "error")
        else:
            db.update_transaction(uid, tid, cid, amount, d, desc)
            flash("Record updated.", "success")
            return redirect(url_for("transactions"))
    return render_template("transaction_form.html", kind=tx["type"], cats=db.list_categories(uid, tx["type"]), today=None, tx=tx)


@app.route("/transactions/<int:tid>/delete", methods=["POST"])
@login_required
def delete_transaction(tid):
    ok = db.delete_transaction(session["uid"], tid)
    flash("Record deleted." if ok else "Record not found.", "success" if ok else "error")
    return redirect(url_for("transactions"))


@app.route("/categories", methods=["GET", "POST"])
@login_required
def categories():
    uid = session["uid"]
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:50]
        cat_type = request.form.get("type")
        if not name or cat_type not in ("Income", "Expense"):
            flash("Enter a name and choose a type.", "error")
        elif db.add_category(uid, name, cat_type) is None:
            flash("This category already exists.", "error")
        else:
            flash("Category added.", "success")
        return redirect(url_for("categories"))
    return render_template("categories.html", cats=db.list_categories(uid))


@app.route("/categories/<int:cid>/rename", methods=["POST"])
@login_required
def rename_category(cid):
    name = request.form.get("name", "").strip()[:50]
    if name and db.rename_category(session["uid"], cid, name):
        flash("Category renamed.", "success")
    else:
        flash("Rename failed.", "error")
    return redirect(url_for("categories"))


@app.route("/categories/<int:cid>/delete", methods=["POST"])
@login_required
def delete_category(cid):
    if db.delete_category(session["uid"], cid):
        flash("Category deleted.", "success")
    else:
        flash("Cannot delete: this category has records.", "error")
    return redirect(url_for("categories"))


@app.route("/report")
@login_required
def report():
    uid = session["uid"]
    month = parse_month(request.args.get("month", ""))
    start, end = db.month_range(month)
    return render_template("report.html", month=month, summary=db.monthly_summary(uid, month),
                           cats=db.category_totals(uid, "Expense", start, end),
                           budgets=db.budget_status(uid, month), expense_cats=db.list_categories(uid, "Expense"))


@app.route("/budget", methods=["POST"])
@login_required
def set_budget():
    uid = session["uid"]
    month = parse_month(request.form.get("month", ""))
    cid = request.form.get("category_id", type=int)
    cat = db.get_category(uid, cid) if cid else None
    amount = parse_amount(request.form.get("amount", ""))
    if not cat or cat["type"] != "Expense" or amount is None:
        flash("Choose an expense category and a valid amount.", "error")
    else:
        db.set_budget(uid, cid, month, amount)
        flash("Budget saved.", "success")
    return redirect(url_for("report", month=month))


@app.route("/charts")
@login_required
def charts():
    uid = session["uid"]
    month = parse_month(request.args.get("month", ""))
    year = clamp_year(request.args.get("year", type=int), date.today().year)
    start, end = db.month_range(month)
    pie = db.category_totals(uid, "Expense", start, end)
    monthly = {r["month"]: r for r in db.yearly_monthly_totals(uid, year)}
    income = [float(monthly[m]["income"]) if m in monthly else 0 for m in range(1, 13)]
    expense = [float(monthly[m]["expense"]) if m in monthly else 0 for m in range(1, 13)]
    return render_template("charts.html", month=month, year=year, pie_labels=[r["category"] for r in pie],
                           pie_values=[float(r["total"]) for r in pie], income=income, expense=expense)


@app.route("/accounting")
@login_required
def accounting():
    uid = session["uid"]
    today = date.today()
    d1 = clamp_date(request.args.get("date_from", ""), today.replace(day=1).strftime("%Y-%m-%d"))
    d2 = clamp_date(request.args.get("date_to", ""), today.strftime("%Y-%m-%d"))
    opening, rows = db.ledger(uid, d1, d2)
    return render_template("accounting.html", d1=d1, d2=d2, statement=db.income_statement(uid, d1, d2),
                           opening=opening, rows=rows, closing=rows[-1]["balance"] if rows else opening)


@app.route("/tax", methods=["GET", "POST"])
@login_required
def tax():
    uid = session["uid"]
    today = date.today()
    default_fy = today.year if today.month >= 7 else today.year - 1
    fy = default_fy
    result = None
    if request.method == "POST":
        fy = clamp_year(request.form.get("fy", type=int), default_fy)
        exempt = parse_amount(request.form.get("exempt", "")) or Decimal(0)
        d1, d2 = f"{fy}-07-01", f"{fy + 1}-06-30"
        income = Decimal(db.income_statement(uid, d1, d2)["total_income"])
        taxable = max(income - exempt, Decimal(0))
        payable, breakdown = calculate_tax(taxable)
        result = {"d1": d1, "d2": d2, "income": income, "taxable": taxable, "payable": payable, "breakdown": breakdown}
    return render_template("tax.html", fy=fy, result=result)


@app.route("/ai", methods=["GET", "POST"])
@login_required
def ai():
    uid = session["uid"]
    month = parse_month(request.values.get("month", ""))
    answer = tips = source = None
    key = os.environ.get("ANTHROPIC_API_KEY")
    if request.method == "POST":
        question = request.form.get("question", "").strip()[:300]
        if key:
            try:
                import anthropic
                prompt = ("You are a friendly personal finance assistant for a student in Bangladesh. "
                          "Currency is Taka (Tk). Here is the user's monthly data:\n\n"
                          f"{build_summary_text(uid, month)}\n\n"
                          + (f"User question: {question}\n\n" if question else "")
                          + "Give 3-5 short, practical tips to save money. Reply in Bengali mixed with English.")
                msg = anthropic.Anthropic(api_key=key).messages.create(
                    model="claude-sonnet-5-5", max_tokens=700, messages=[{"role": "user", "content": prompt}])
                answer, source = msg.content[0].text, "Claude AI"
            except Exception:
                flash("The AI call failed, so built-in tips are shown instead.", "error")
        if answer is None:
            tips, source = offline_tips(uid, month), "Built-in rules"
    return render_template("ai.html", month=month, answer=answer, tips=tips, source=source, has_key=bool(key))


if __name__ == "__main__":
    app.run(debug=True)
