"""Spending summary and information-consistency checks for CredTrack.

The app cannot prove that something a person typed is true. What it can do is check whether the answers
agree with each other, with what the person logged in the expense tracker, and with their earlier checks.
Every flag below says exactly what does not fit, so the person can fix a mistake or expect proof to be asked for.
"""
import re
from datetime import date, datetime, timedelta, timezone

from db import get_conn

TIME_LIMIT_SECONDS = 10 * 60        # how long a person has to fill in the credit application


def money(n):
    """Rupees with Indian digit grouping, for sentences built on the server."""
    n = int(round(float(n)))
    s, neg = str(abs(n)), n < 0
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if neg else "") + "₹" + s


# ---------------------------------------------------------------- what the person logged in the tracker
def spend_summary(user_id, today=None):
    """Totals from the expense tracker, or None if the person has not logged anything."""
    today = today or date.today()
    month_start = today.replace(day=1).isoformat()
    since30 = (today - timedelta(days=29)).isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT amount, category, expense_date FROM expenses WHERE user_id = ? AND expense_date >= ?",
            (user_id, min(month_start, since30))).fetchall()
        budget = conn.execute("SELECT monthly_budget FROM users WHERE id = ?", (user_id,)).fetchone()
    if not rows:
        return None
    rows = [dict(r) for r in rows]
    month = [r for r in rows if r["expense_date"] >= month_start]
    last30 = [r for r in rows if r["expense_date"] >= since30]
    cats = {}
    for r in month:
        cats[r["category"]] = cats.get(r["category"], 0.0) + r["amount"]
    top = max(cats.items(), key=lambda kv: kv[1]) if cats else None
    month_total = sum(r["amount"] for r in month)
    days_in_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - today.replace(day=1)
    elapsed = max(1, today.day)
    return {
        "month_total": month_total, "month_count": len(month),
        "last30_total": sum(r["amount"] for r in last30), "last30_days": len({r["expense_date"] for r in last30}),
        "top_category": top[0] if top else None, "top_amount": top[1] if top else 0.0,
        "projected": month_total / elapsed * days_in_month.days,
        "budget": (budget["monthly_budget"] if budget and budget["monthly_budget"] else None),
    }


def recent_applications(user_id, hours=24):
    """The person's own earlier checks in the last day (UTC timestamps are stored as 'YYYY-MM-DD HH:MM:SS')."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT annual_income, loan_amount, instalment_amount FROM applications "
            "WHERE user_id = ? AND created_at >= ? AND annual_income IS NOT NULL ORDER BY id DESC LIMIT 20",
            (user_id, cutoff)).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- consistency checks
FLAG_TEMPLATES = {
    "bill_late_no_days": "You said some {which} bills were paid late, but the longest delay is 0 days.",
    "bill_days_no_late": "You entered a delay of {days} days for {which} bills but said none were paid late.",
    "bill_over_income": "Your {which} bills add up to {bill} a month, which is more than your monthly income of {inc}.",
    "spend_over_income": "You logged {spent} of spending in the last 30 days, about {annual} a year. That is more than the yearly income of {income} you entered, so one of the two may be wrong.",
    "income_jump": "Your yearly income changed from {old} to {new} within a day of an earlier check. A lender would ask for proof of income.",
    "repay_too_short": "At this instalment the loan would be repaid in about {n} months, which is unusually short.",
    "repay_too_long": "At this instalment the loan would take about {y} years to repay, which is unusually long.",
    "employed_but_not_working_type": "You said you are employed, but your main source of income is '{type}'.",
    "working_type_not_employed": "You said you are not employed, but your main source of income is '{type}'.",
    "employed_zero_years": "You said you are employed but entered 0 years in your current job.",
    "late_but_zero_days": "You said some instalments were paid late, but the average and longest delay are both 0 days.",
    "days_but_no_late": "You entered days of delay but said none of the instalments were paid late.",
    "avg_over_max": "The average delay ({avg} days) is longer than the longest delay ({mx} days).",
    "partial_mismatch": "The share paid only in part and the share of each instalment you usually pay do not match.",
    "perfect_long_record": "A perfect record over {n} instalments is unusual, so a lender would check it with statements.",
    "phone_placeholder": "The {which} number looks like a placeholder: {num}.",
    "email_invalid": "The email address does not look valid.",
    "income_out_of_range": "Your income is above the range this model was trained on ({cap}), so the estimate is less reliable. This is not a sign that anything is false.",
}
SEVERITY = {
    "spend_over_income": "high", "income_jump": "high", "bill_over_income": "high",
    "bill_late_no_days": "medium", "bill_days_no_late": "medium",
    "repay_too_short": "medium", "repay_too_long": "medium", "employed_but_not_working_type": "medium",
    "working_type_not_employed": "medium", "late_but_zero_days": "medium", "days_but_no_late": "medium",
    "avg_over_max": "medium", "phone_placeholder": "medium",
    "employed_zero_years": "low", "partial_mismatch": "low", "perfect_long_record": "low",
    "email_invalid": "low", "income_out_of_range": "low",
}
STATUS_TEXT = {
    "consistent": "Your answers agree with each other and with what you logged here. A real lender would still check income and identity with documents.",
    "review": "A few answers do not fit together. Please double-check them. A real lender would ask for documents.",
    "verify": "Some answers conflict with each other or with your logged spending. A real lender would hold the decision until documents (salary slips, bank statements, ID) are checked.",
}
NOT_WORKING_TYPES = {"Unemployed"}
WORKING_TYPES = {"Working", "State servant"}


def _phone_problem(value):
    digits = re.sub(r"\D", "", value or "")
    if not digits:
        return None
    if len(set(digits)) == 1 or digits in ("1234567890", "0123456789", "9876543210", "123456789", "12345678"):
        return value.strip()
    if len(digits) < 7:
        return value.strip()
    return None


def information_check(a, spend=None, earlier=None, income_cap=None):
    """a: dict of what the person typed. Returns the flags, an overall status and a plain sentence."""
    flags = []

    def add(code, **params):
        flags.append({"code": code, "severity": SEVERITY[code], "params": params,
                      "text": FLAG_TEMPLATES[code].format(**params)})

    income, loan, inst = a["annual_income"], a["loan_amount"], a["instalment_amount"]

    # 1. spending logged here against the income typed here
    if spend and spend["last30_days"] >= 5 and spend["last30_total"] * 12 > income:
        add("spend_over_income", spent=money(spend["last30_total"]), annual=money(spend["last30_total"] * 12),
            income=money(income))
    # 2. income that changed a lot since an earlier check today
    for prev in (earlier or []):
        old = prev.get("annual_income") or 0
        if old > 0 and income >= old * 1.25 and income - old >= 10000:
            add("income_jump", old=money(old), new=money(income))
            break
    # 3. loan period implied by the instalment
    months = loan / inst if inst > 0 else 0
    if months < 3:
        add("repay_too_short", n=max(1, round(months, 1)) if months < 1 else round(months, 1))
    elif months > 360:
        add("repay_too_long", y=int(months // 12))
    # 4. employment answers that contradict each other
    if a["employed"] and a["income_type"] in NOT_WORKING_TYPES:
        add("employed_but_not_working_type", type=a["income_type"])
    if (not a["employed"]) and a["income_type"] in WORKING_TYPES:
        add("working_type_not_employed", type=a["income_type"])
    if a["employed"] and a["years_employed"] == 0 and a["income_type"] in WORKING_TYPES:
        add("employed_zero_years")
    # 5. repayment history that contradicts itself
    h = a.get("history")
    if h:
        if h["late_payment_share"] > 0 and h["avg_days_late"] == 0 and h["max_days_late"] == 0:
            add("late_but_zero_days")
        if h["late_payment_share"] == 0 and (h["avg_days_late"] > 0 or h["max_days_late"] > 0):
            add("days_but_no_late")
        if h["avg_days_late"] > h["max_days_late"] > 0 or (h["avg_days_late"] > 0 and h["max_days_late"] == 0 and h["late_payment_share"] > 0):
            add("avg_over_max", avg=round(h["avg_days_late"], 1), mx=round(h["max_days_late"], 1))
        under, ratio = h["underpaid_share"], h["avg_payment_ratio"]
        if (under > 0 and ratio >= 1) or (under == 0 and ratio < 0.98):
            add("partial_mismatch")
        if (h["n_installments"] >= 120 and h["late_payment_share"] == 0 and h["underpaid_share"] == 0
                and ratio >= 1 and h["avg_days_late"] == 0):
            add("perfect_long_record", n=h["n_installments"])
    # 5b. electricity / water answers that contradict each other
    alt = a.get("alt") or {}
    amounts = []
    for key, which in (("electricity", "electricity"), ("water", "water")):
        u = alt.get(key)
        if not u:
            continue
        if u["late_of_12"] > 0 and u["longest_delay_days"] == 0:
            add("bill_late_no_days", which=which)
        if u["late_of_12"] == 0 and u["longest_delay_days"] > 0:
            add("bill_days_no_late", which=which, days=u["longest_delay_days"])
        if u.get("monthly_amount"):
            amounts.append(u["monthly_amount"])
    if amounts and sum(amounts) > income / 12.0:
        add("bill_over_income", which="electricity and water" if len(amounts) > 1 else "utility",
            bill=money(sum(amounts)), inc=money(income / 12.0))
    # 6. contact details
    for which, key in (("work phone", "work_phone"), ("home phone", "home_phone")):
        bad = _phone_problem(a.get(key))
        if bad:
            add("phone_placeholder", which=which, num=bad)
    em = a.get("email_address")
    if em and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$", em.strip()):
        add("email_invalid")
    # 7. outside what the model has seen
    if income_cap and income > income_cap:
        add("income_out_of_range", cap=money(income_cap))

    sev = [f["severity"] for f in flags]
    if "high" in sev:
        status = "verify"
    elif "medium" in sev or sev.count("low") >= 2:
        status = "review"
    else:
        status = "consistent"
    return {"status": status, "message": STATUS_TEXT[status], "flags": flags,
            "checked_spending": bool(spend and spend["last30_days"] >= 5)}


# ---------------------------------------------------------------- ways to improve (approved, borderline, rejected)
FACTOR_TIPS = {
    "Share of past instalments paid late": "Set a reminder or an auto-debit so every instalment is paid on or before its due date. Late payments are the biggest thing a lender looks at.",
    "Average days late on past instalments": "Pay a few days before the due date rather than on it, so small delays stop adding up.",
    "Longest delay on a past instalment": "One very late payment stays visible for a long time. The fix is a run of on-time payments after it.",
    "Share of past instalments paid only in part": "Pay each instalment in full. Partly paid instalments count against you even when the rest is paid later.",
    "Share of each instalment actually paid": "Pay each instalment in full. Partly paid instalments count against you even when the rest is paid later.",
    "Late payments in the last 12 months": "Recent behaviour counts most. Twelve clean months in a row will help more than anything older.",
    "Length of payment history": "A longer record helps. Keep any existing loan or card running and paid on time.",
    "No payment history yet (scored as a typical new borrower)": "Build a record: a small loan or credit card, repaid in full and on time, gives the next application real evidence.",
    "Loan repayment compared with income": "Ask for a smaller instalment, or a longer repayment period, so less of your monthly income goes to the loan.",
    "Loan amount compared with income": "Borrow less, or wait until your income is higher. A smaller loan makes every other factor count for more.",
    "Income": "A higher or steadier income helps. If you have other regular income (a second job, rent), include it with proof.",
    "Loan amount": "A smaller loan lowers the risk. Ask only for what you need.",
    "Size of the repayment instalment": "A smaller instalment lowers the risk. A longer repayment period is the easiest way to get one.",
    "Time in current job": "Staying in the same job for longer shows steady income and lowers the risk over time.",
    "Employment status": "Regular, documented employment lowers the risk. If you have a steady income, say how you earn it.",
    "Utility and mobile bills paid on time": "Pay every bill by its due date, and set reminders or auto-pay. Twelve on-time bills in a row is strong evidence of reliability.",
    "UPI / wallet payments per month": "Use UPI or a wallet for your everyday payments so your regular spending leaves a record.",
    "Months active on UPI / wallet": "Keep using UPI or a wallet every month. A longer, steady record counts more than a burst of activity.",
    "Mobile recharges per month": "Regular, on-time mobile recharges show steady habits.",
    "Daily expense logging in this app": "Log your spending most days in the Expenses page. Steady tracking is a good sign.",
    "Spending within your monthly budget": "Stay under the monthly budget you set. It is the clearest sign that you can afford repayments.",
    "How long the same phone number has been kept": "Keeping the same phone number for longer shows stability. Avoid changing it unless you have to.",
}


def improvement_plan(decision, recs, up, spend, rule_hit, monthly_share, new_to_credit, final=False):
    """recs: list of what-if suggestions from the model (each has action, kind, new_risk_percent, reaches_approval).
    up: risk factors pushing the person's risk up, as (label, value). monthly_share: instalment / monthly income."""
    heads = {
        "approved": "You are approved. These steps keep your position strong and can lower your risk further.",
        "borderline": "You are close to approval. These steps are the ones the model says help most.",
        "rejected": "You were not approved this time. These are the steps that would help most before you apply again.",
    }
    steps = []
    for r in recs[:3]:
        steps.append({"kind": "whatif", "title": r["action"], "detail": None,
                      "risk_after": r["new_risk_percent"], "quick": r["kind"] == "offer", "apply": r.get("apply"),
                      "reaches_approval": bool(r["reaches_approval"])})
    seen = set()
    for label, _ in up[:4]:
        tip = FACTOR_TIPS.get(label)
        if tip and tip not in seen:
            seen.add(tip)
            steps.append({"kind": "habit", "title": label, "detail": tip})
    if rule_hit:
        steps.append({"kind": "habit", "title": "Stay inside the lending limits",
                      "detail": "Keep the instalment under 60% of your income and the loan under 15 times your yearly income."})
    if monthly_share is not None and monthly_share > 0.4 and not rule_hit:
        steps.append({"kind": "money", "title": "Lower the instalment",
                      "detail": f"The instalment is {round(monthly_share * 100)}% of your monthly income. The lower this share, the lower your risk and the easier it is to repay."})
    if spend:
        if spend["budget"] and spend["projected"] > spend["budget"]:
            steps.append({"kind": "money", "title": "Bring spending back under your budget",
                          "detail": f"At this pace you will spend about {money(spend['projected'])} this month against a budget of {money(spend['budget'])}. Money left over is what repays a loan."})
        if spend["top_category"] and spend["month_total"] > 0 and spend["top_amount"] / spend["month_total"] >= 0.4:
            steps.append({"kind": "money", "title": "Look at your biggest spending area",
                          "detail": f"{round(100 * spend['top_amount'] / spend['month_total'])}% of what you logged this month went on {spend['top_category']} ({money(spend['top_amount'])}). Trimming it frees money for repayments."})
    else:
        steps.append({"kind": "money", "title": "Log your spending",
                      "detail": "Add your expenses in the Expenses page for a few weeks. It shows what you can afford to repay each month and lets this app check your answers."})
    steps.append({"kind": "money", "title": "Build a small savings buffer",
                  "detail": "Aim to keep about three months of instalments aside. It protects you if your income drops."})
    return {"headline": heads["rejected" if final and decision != "approved" else decision], "steps": steps[:8]}


# ---------------------------------------------------------------- signals from the person's own expense log
def tracker_signals(user_id):
    """Alternative data the app collects itself. A signal needs at least 5 logged days to count,
    so a new user is never marked down for having just started."""
    sp = spend_summary(user_id)
    if not sp or sp["last30_days"] < 5:
        return None
    out = {"days_logged": sp["last30_days"], "budget_ratio": None}
    if sp["budget"] and sp["month_count"] >= 3:
        out["budget_ratio"] = sp["projected"] / sp["budget"]
    return out
