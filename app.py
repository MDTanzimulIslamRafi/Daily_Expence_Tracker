import secrets
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps

from flask import Flask, flash, redirect, render_template, request, session, url_for

import database as db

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
        date_from=parse_date(f["date_from"]),
        date_to=parse_date(f["date_to"]),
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


if __name__ == "__main__":
    app.run(debug=True)
