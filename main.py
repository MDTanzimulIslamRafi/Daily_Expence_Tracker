import os
from datetime import date, datetime
from decimal import Decimal

import database as db

def ask_text(prompt, allow_blank=False):
    while True:
        v = input(prompt).strip()
        if v or allow_blank:
            
            return v
        print("  ! This cannot be empty.")

def ask_amount(prompt, allow_blank=False):
    while True:
        v = input(prompt).strip()
        if allow_blank and not v:
            return None
        try:
            d = Decimal(v)
            if d <= 0:
                raise ValueError
            return d
        except Exception:
            print("  ! Enter a valid positive number (e.g. 250 or 99.50).")

def ask_date(prompt, allow_blank=False):
    while True:
        v = input(prompt).strip()
        if not v:
            return None if allow_blank else date.today().strftime("%Y-%m-%d")
        try:
            return datetime.strptime(v, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            print("  ! Format must be YYYY-MM-DD (e.g. 2026-11-14).")

def ask_month(prompt):
    while True:
        v = input(prompt).strip()
        if not v:
            return date.today().strftime("%Y-%m")
        try:
            return datetime.strptime(v, "%Y-%m").strftime("%Y-%m")
        except ValueError:
            print("  ! Format must be YYYY-MM (e.g. 2026-11).")

def ask_int(prompt):
    while True:
        try:
            return int(input(prompt).strip())
        except ValueError:
            print("  ! Enter a number.")

def money(x):
    return f"{Decimal(x):,.2f}"

def print_table(rows, columns):
    if not rows:
        print("  (no data)")
        return
    print("  " + " | ".join(h.ljust(w) for h, _, w in columns))
    print("  " + "-+-".join("-" * w for _, _, w in columns))
    for r in rows:
        cells = []
        for _, k, w in columns:
            val = k(r) if callable(k) else r[k]
            cells.append(str(val)[:w].ljust(w))
        print("  " + " | ".join(cells))

TX_COLUMNS = [
    ("ID", "transaction_id", 5),
    ("Date", "trans_date", 10),
    ("Type", "type", 7),
    ("Category", "category", 14),
    ("Amount", lambda r: money(r["amount"]), 12),
    ("Description", lambda r: r["description"] or "", 22),
]

def pick_category(user_id, cat_type=None):
    cats = db.list_categories(user_id, cat_type)
    if not cats:
        print("  ! Create a category first (Category Management).")
        return None
    print_table(cats, [("ID", "category_id", 5), ("Name", "name", 18), ("Type", "type", 8)])
    while True:
        cid = ask_int("Category ID: ")
        if any(c["category_id"] == cid for c in cats):
            return cid
        print("  ! Choose an ID from the list.")

def register():
    print("\n--- Register ---")
    username = ask_text("Username: ")
    password = ask_text("Password: ")
    uid = db.create_user(username, password)
    if uid is None:
        print("  ! This username already exists.")
        return None

    for name in ("Food", "Transport", "Bills"):
        db.add_category(uid, name, "Expense")
    db.add_category(uid, "Salary", "Income")
    print("  Account created. Default categories added.")
    return db.login_user(username, password)

def login():
    print("\n--- Login ---")
    username = ask_text("Username: ")
    password = ask_text("Password: ")
    user = db.login_user(username, password)
    if not user:
        print("  ! Wrong username or password.")
    return user

def category_menu(uid):
    while True:
        print("\n--- Category Management ---")
        print("1. Add  2. View  3. Rename  4. Delete  0. Back")
        ch = input("Choice: ").strip()
        if ch == "1":
            name = ask_text("Category name: ")
            t = ask_text("Type (1=Income, 2=Expense): ")
            cat_type = "Income" if t == "1" else "Expense"
            if db.add_category(uid, name, cat_type):
                print("  Added.")
            else:
                print("  ! This category already exists.")
        elif ch == "2":
            print_table(db.list_categories(uid),
                        [("ID", "category_id", 5), ("Name", "name", 18), ("Type", "type", 8)])
        elif ch == "3":
            cid = pick_category(uid)
            if cid:
                print("  Renamed." if db.rename_category(uid, cid, ask_text("New name: "))
                      else "  ! Rename failed.")
        elif ch == "4":
            cid = pick_category(uid)
            if cid:
                print("  Deleted." if db.delete_category(uid, cid)
                      else "  ! Cannot delete: this category has records.")
        elif ch == "0":
            return

def add_record(uid, cat_type):
    print(f"\n--- Add {cat_type} ---")
    cid = pick_category(uid, cat_type)
    if not cid:
        return
    amount = ask_amount("Amount: ")
    d = ask_date("Date YYYY-MM-DD (blank = today): ")
    desc = ask_text("Description (optional): ", allow_blank=True)
    tid = db.add_transaction(uid, cid, amount, d, desc)
    print(f"  Saved (ID {tid}).")

def edit_record(uid):
    tid = ask_int("Record ID to edit: ")
    old = db.get_transaction(uid, tid)
    if not old:
        print("  ! ID not found.")
        return
    print(f"  Current: {old['trans_date']} | {old['category']} | {money(old['amount'])} | {old['description']}")
    print("  (press Enter to keep the old value)")
    cid = old["category_id"]
    if input("Change category? (y/n): ").strip().lower() == "y":
        cid = pick_category(uid, old["type"]) or cid
    amount = ask_amount("New amount: ", allow_blank=True) or old["amount"]
    d = ask_date("New date: ", allow_blank=True) or old["trans_date"]
    desc = input("New description: ").strip() or old["description"]
    print("  Updated." if db.update_transaction(uid, tid, cid, amount, d, desc) else "  ! Update failed.")

def delete_record(uid):
    tid = ask_int("Record ID to delete: ")
    if input("Really delete? (y/n): ").strip().lower() == "y":
        print("  Deleted." if db.delete_transaction(uid, tid) else "  ! ID not found.")

def search_menu(uid):
    print("\n--- Search & Filter (press Enter to skip) ---")
    kw = input("Keyword: ").strip() or None
    t = input("Type (1=Income, 2=Expense): ").strip()
    cat_type = {"1": "Income", "2": "Expense"}.get(t)
    d1 = ask_date("From date: ", allow_blank=True)
    d2 = ask_date("To date: ", allow_blank=True)
    mn = ask_amount("Min amount: ", allow_blank=True)
    mx = ask_amount("Max amount: ", allow_blank=True)
    rows = db.search_transactions(uid, keyword=kw, cat_type=cat_type, date_from=d1,
                                  date_to=d2, min_amount=mn, max_amount=mx)
    print_table(rows, TX_COLUMNS)
    print(f"  Total {len(rows)} record(s)")

def transaction_menu(uid):
    while True:
        print("\n--- Income / Expense Records ---")
        print("1. Add Income  2. Add Expense  3. View last 20  4. Edit  5. Delete  6. Search/Filter  0. Back")
        ch = input("Choice: ").strip()
        if ch == "1":
            add_record(uid, "Income")
        elif ch == "2":
            add_record(uid, "Expense")
        elif ch == "3":
            print_table(db.search_transactions(uid, limit=20), TX_COLUMNS)
        elif ch == "4":
            edit_record(uid)
        elif ch == "5":
            delete_record(uid)
        elif ch == "6":
            search_menu(uid)
        elif ch == "0":
            return

def show_balance(uid):
    b = db.get_balance(uid)
    print("\n--- Balance ---")
    print(f"  Total Income  : {money(b['income'])}")
    print(f"  Total Expense : {money(b['expense'])}")
    print(f"  Balance       : {money(b['balance'])}")

def monthly_report(uid):
    month = ask_month("Month YYYY-MM (blank = this month): ")
    start, end = db.month_range(month)
    s = db.monthly_summary(uid, month)
    print(f"\n--- Monthly Report: {month} ---")
    print(f"  Income  : {money(s['income'])}")
    print(f"  Expense : {money(s['expense'])}")
    print(f"  Balance : {money(s['balance'])}")
    print("\n  Expense by category:")
    print_table(db.category_totals(uid, "Expense", start, end),
                [("Category", "category", 18), ("Total", lambda r: money(r["total"]), 14)])
    status = db.budget_status(uid, month)
    if status:
        print("\n  Budget status:")
        for r in status:
            left = r["budget"] - r["spent"]
            flag = "OVER BUDGET!" if left < 0 else "ok"
            print(f"  {r['category']:<14} budget {money(r['budget'])}  spent {money(r['spent'])}  left {money(left)}  [{flag}]")

def budget_menu(uid):
    print("\n--- Set Monthly Budget ---")
    cid = pick_category(uid, "Expense")
    if not cid:
        return
    month = ask_month("Month YYYY-MM (blank = this month): ")
    amount = ask_amount("Budget amount: ")
    db.set_budget(uid, cid, month, amount)
    print("  Budget saved.")

def charts_menu(uid):
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("  ! Run first:  pip install matplotlib")
        return
    print("\n--- Charts ---")
    print("1. Expense by category (Pie)  2. Monthly Income vs Expense (Bar)  0. Back")
    ch = input("Choice: ").strip()
    if ch == "1":
        month = ask_month("Month YYYY-MM (blank = this month): ")
        start, end = db.month_range(month)
        rows = db.category_totals(uid, "Expense", start, end)
        if not rows:
            print("  ! No expense in this month.")
            return
        plt.figure(figsize=(7, 7))
        plt.pie([float(r["total"]) for r in rows], labels=[r["category"] for r in rows],
                autopct="%1.1f%%", startangle=90)
        plt.title(f"Expense by Category - {month}")
        fname = f"chart_pie_{month}.png"
    elif ch == "2":
        year = ask_int("Year (e.g. 2026): ")
        rows = db.yearly_monthly_totals(uid, year)
        if not rows:
            print("  ! No data in this year.")
            return
        months = [r["month"] for r in rows]
        width = 0.4
        plt.figure(figsize=(9, 5))
        plt.bar([m - width / 2 for m in months], [float(r["income"]) for r in rows], width, label="Income")
        plt.bar([m + width / 2 for m in months], [float(r["expense"]) for r in rows], width, label="Expense")
        plt.xticks(range(1, 13))
        plt.xlabel("Month")
        plt.ylabel("Amount (Tk)")
        plt.title(f"Monthly Income vs Expense - {year}")
        plt.legend()
        fname = f"chart_bar_{year}.png"
    else:
        return
    plt.tight_layout()
    plt.savefig(fname)
    print(f"  Chart saved: {fname}")
    plt.show()

def accounting_menu(uid):
    print("\n--- Accounting ---")
    print("1. Income Statement (Profit & Loss)  2. Cash Ledger  0. Back")
    ch = input("Choice: ").strip()
    if ch not in ("1", "2"):
        return
    d1 = ask_date("From date (YYYY-MM-DD): ")
    d2 = ask_date("To date   (YYYY-MM-DD): ")
    if ch == "1":
        r = db.income_statement(uid, d1, d2)
        print(f"\n===== INCOME STATEMENT  {d1} to {d2} =====")
        print("INCOME")
        for x in r["income"]:
            print(f"  {x['category']:<20}{money(x['total']):>16}")
        print(f"  {'Total Income':<20}{money(r['total_income']):>16}")
        print("EXPENSES")
        for x in r["expense"]:
            print(f"  {x['category']:<20}{money(x['total']):>16}")
        print(f"  {'Total Expense':<20}{money(r['total_expense']):>16}")
        label = "NET PROFIT" if r["net_profit"] >= 0 else "NET LOSS"
        print(f"{label:<22}{money(abs(r['net_profit'])):>16}")
    else:
        opening, rows = db.ledger(uid, d1, d2)
        print(f"\n===== CASH LEDGER  {d1} to {d2} =====")
        print(f"  Opening balance: {money(opening)}")
        print_table(rows, [
            ("Date", "trans_date", 10), ("Category", "category", 14),
            ("Debit(In)", lambda r: money(r["debit"]) if r["debit"] else "", 12),
            ("Credit(Out)", lambda r: money(r["credit"]) if r["credit"] else "", 12),
            ("Balance", lambda r: money(r["balance"]), 14),
        ])
        closing = rows[-1]["balance"] if rows else opening
        print(f"  Closing balance: {money(closing)}")

SLABS = [
    (400000, 0),
    (300000, 10),
    (400000, 15),
    (500000, 20),
    (2000000, 25),
    (None, 30),
]
MIN_TAX = Decimal(5000)

def calculate_tax(taxable_income):
    taxable_income = Decimal(taxable_income)
    remaining = taxable_income
    total = Decimal(0)
    breakdown = []
    for limit, rate in SLABS:
        chunk = remaining if limit is None else min(remaining, Decimal(limit))
        if chunk <= 0:
            break
        tax = chunk * rate / 100
        breakdown.append((chunk, rate, tax))
        total += tax
        remaining -= chunk
    if taxable_income > SLABS[0][0] and total < MIN_TAX:
        total = MIN_TAX
    return total, breakdown

def tax_menu(uid):
    print("\n--- Tax Return Estimate (Optional) ---")
    print("  Fiscal year runs July to June. Enter 2025 for 2025-07-01 to 2026-06-30")
    fy = ask_int("Fiscal year start (e.g. 2025): ")
    d1, d2 = f"{fy}-07-01", f"{fy + 1}-06-30"
    r = db.income_statement(uid, d1, d2)
    total_income = r["total_income"]
    print(f"\n  Period       : {d1} to {d2}")
    print(f"  Total income : {money(total_income)}")
    ex = ask_amount("Exempt/deduction amount (Enter if none): ", allow_blank=True) or Decimal(0)
    taxable = max(total_income - ex, Decimal(0))
    tax, breakdown = calculate_tax(taxable)
    print(f"  Taxable      : {money(taxable)}\n")
    print_table(breakdown, [("Slab amount", lambda r: money(r[0]), 16),
                            ("Rate", lambda r: f"{r[1]}%", 6),
                            ("Tax", lambda r: money(r[2]), 14)])
    print(f"\n  Estimated tax payable: {money(tax)}")
    print("  (Estimate only. Verify with NBR rules before filing.)")

def build_summary_text(uid, month):
    start, end = db.month_range(month)
    s = db.monthly_summary(uid, month)
    exp = db.category_totals(uid, "Expense", start, end)
    lines = [f"Month: {month}",
             f"Income: {s['income']}  Expense: {s['expense']}  Balance: {s['balance']}",
             "Expense by category:"]
    lines += [f"- {r['category']}: {r['total']}" for r in exp] or ["- (none)"]
    for r in db.budget_status(uid, month):
        lines.append(f"Budget {r['category']}: {r['budget']} (spent {r['spent']})")
    return "\n".join(lines)

def offline_tips(uid, month):
    start, end = db.month_range(month)
    s = db.monthly_summary(uid, month)
    exp = db.category_totals(uid, "Expense", start, end)
    tips = []
    if s["income"] > 0:
        rate = (s["income"] - s["expense"]) / s["income"] * 100
        tips.append(f"You saved {rate:.0f}% of your income this month.")
        if rate < 20:
            tips.append("Savings are below 20%. Try to cut unnecessary spending.")
    if exp:
        top = exp[0]
        tips.append(f"Highest spending: '{top['category']}' ({money(top['total'])}).")
    for r in db.budget_status(uid, month):
        if r["spent"] > r["budget"]:
            tips.append(f"Budget exceeded for '{r['category']}'.")
    return tips or ["Not enough data to analyse."]

def ai_menu(uid):
    print("\n--- AI Insights ---")
    month = ask_month("Month YYYY-MM (blank = this month): ")
    question = input("Any question? (Enter to skip): ").strip()
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=key)
            prompt = (
                "You are a friendly personal finance assistant for a student in Bangladesh. "
                "Currency is Taka (Tk). Here is the user's monthly data:\n\n"
                f"{build_summary_text(uid, month)}\n\n"
                + (f"User question: {question}\n\n" if question else "")
                + "Give 3-5 short, practical tips to save money. Reply in Bengali mixed with English."
            )
            msg = client.messages.create(
                model="claude-sonnet-5-5",
                max_tokens=700,
                messages=[{"role": "user", "content": prompt}],
            )
            print("\n" + msg.content[0].text)
            return
        except Exception as e:
            print(f"  ! AI call failed ({e}). Showing offline tips:\n")
    else:
        print("  (ANTHROPIC_API_KEY not set, showing offline tips)\n")
    for t in offline_tips(uid, month):
        print("  -", t)

def user_menu(user):
    uid = user["user_id"]
    while True:
        print(f"\n===== DAILY EXPENSE TRACKER  (user: {user['username']}) =====")
        print("1. Income / Expense Records")
        print("2. Category Management")
        print("3. Balance")
        print("4. Monthly Report")
        print("5. Set Budget")
        print("6. Charts (Data Visualization)")
        print("7. Accounting")
        print("8. Tax Return Estimate (Optional)")
        print("9. AI Insights")
        print("0. Logout")
        ch = input("Choice: ").strip()
        actions = {
            "1": transaction_menu, "2": category_menu, "3": show_balance,
            "4": monthly_report, "5": budget_menu, "6": charts_menu,
            "7": accounting_menu, "8": tax_menu, "9": ai_menu,
        }
        if ch in actions:
            actions[ch](uid)
        elif ch == "0":
            return

def main():
    if not db.test_connection():
        print("Database connection failed. Check DB_CONFIG in database.py.")
        return
    print("Database connected.")
    while True:
        print("\n===== DAILY EXPENSE TRACKER SYSTEM =====")
        print("1. Login   2. Register   0. Exit")
        ch = input("Choice: ").strip()
        user = None
        if ch == "1":
            user = login()
        elif ch == "2":
            user = register()
        elif ch == "0":
            print("Bye!")
            return
        if user:
            user_menu(user)

if __name__ == "__main__":
    main()