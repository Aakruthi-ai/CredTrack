"""Alternative-data layer for CredTrack.

Alternative data = signals that are not a bureau score or a bank loan record: how a person pays electricity and water
bills, how they use UPI / wallets and mobile recharges, and how steadily they track their own spending in
this app.

HOW IT AFFECTS THE SCORE
The main XGBoost model gives a base risk. Each alternative signal then moves the risk in log-odds, exactly
like one more row in a scorecard:  final_logit = base_logit + sum(effect_i).
Every effect is  -weight * (value - typical_value), limited to a maximum size. A value better than typical
lowers the risk, a worse one raises it, and a signal the person does not provide has NO effect (no penalty).

HONEST STATUS
The weights below are fixed assumptions chosen for this demo. They were NOT learned from real repayment
outcomes (the Home Credit data has no utility or wallet columns; the simulated e-wallet columns we tried
had no link to default, so a trained model gave them zero weight). Anyone can read the full table
in /options -> alt_data, and the result page shows each effect separately.
"""
import math
from typing import Optional

from pydantic import BaseModel, Field

TOTAL_LIMIT = 0.7          # the alternative data can move the risk by at most this much (log-odds)

LABELS = {
    "elec_on_time": "Electricity bills paid on time", "elec_delay": "Electricity: how late the late bills were",
    "elec_cut": "Electricity connection cut for non-payment", "elec_burden": "Electricity bill compared with income",
    "elec_tenure": "Years at the same electricity connection",
    "water_on_time": "Water bills paid on time", "water_delay": "Water: how late the late bills were",
    "water_cut": "Water connection cut for non-payment", "water_burden": "Water bill compared with income",
    "water_tenure": "Years at the same water connection",
    "bills_burden": "Electricity and water bills compared with income",
    "bills_tenure": "Years at the same utility connection",
    "upi_txn_per_month": "UPI / wallet payments per month",
    "recharges_per_month": "Mobile recharges per month",
    "tracker_days_logged": "Daily expense logging in this app",
    "budget_adherence": "Spending within your monthly budget",
    "loan_overdue": "A previous loan is overdue now",
    "loan_written_off": "A previous loan was written off",
}

# what the page shows so anyone can see how each signal is used: key, label, help, max effect
SPEC = [
    ("elec_on_time", "How many of your last 12 electricity bills were paid after the due date?", 0.30),
    ("elec_delay", "How many days late was your longest late electricity bill?", 0.20),
    ("elec_cut", "Was your electricity ever cut for non-payment?", 0.25),
    ("water_on_time", "How many of your last 12 water bills were paid after the due date?", 0.30),
    ("water_delay", "How many days late was your longest late water bill?", 0.20),
    ("water_cut", "Was your water ever cut for non-payment?", 0.25),
    ("bills_burden", "Average monthly electricity and water bill, compared with your monthly income", 0.15),
    ("bills_tenure", "Years at the same connection (a longer stay is steadier)", 0.10),
    ("upi_txn_per_month", "About how many UPI, wallet or app payments do you make in a month?", 0.30),
    ("recharges_per_month", "About how many phone recharges or top-ups do you make in a month?", 0.15),
    ("tracker_days_logged", "Taken automatically from the Expenses page: days you logged spending", 0.30),
    ("budget_adherence", "Taken automatically from the Expenses page: spending against your budget", 0.15),
    ("loan_overdue", "Added when a previous loan you list is overdue now", 0.30),
    ("loan_written_off", "Added when a previous loan you list was written off", 0.60),
]


class Utility(BaseModel):
    """One utility connection. Everything is a count, a number of days or an amount, never a percentage."""
    late_of_12: int = Field(ge=0, le=12, description="Of the last 12 bills, how many were paid after the due date")
    longest_delay_days: int = Field(default=0, ge=0, le=365)
    disconnected: bool = False
    monthly_amount: Optional[float] = Field(default=None, ge=0, le=1e8)
    years_at_connection: Optional[float] = Field(default=None, ge=0, le=80)


class AltData(BaseModel):
    electricity: Optional[Utility] = None
    water: Optional[Utility] = None
    upi_txn_per_month: Optional[float] = Field(default=None, ge=0, le=500)
    recharges_per_month: Optional[float] = Field(default=None, ge=0, le=60)


def _clip(x, cap):
    return max(-cap, min(cap, x))


def effects(alt: Optional[AltData], tracker: Optional[dict], income: Optional[float] = None, loans=None):
    """Returns (total_log_odds, items). items = one dict per signal that was provided."""
    items = []

    def add(key, shown, eff):
        items.append({"key": key, "label": LABELS[key], "value": shown, "effect": round(eff, 3)})

    utils = []
    if alt:
        for name, u in (("elec", alt.electricity), ("water", alt.water)):
            if u is None:
                continue
            utils.append(u)
            on_time = 12 - u.late_of_12
            add(f"{name}_on_time", f"{on_time} of 12 on time", _clip(-1.0 * (on_time / 12 - 0.75), 0.30))
            if u.late_of_12 > 0:
                add(f"{name}_delay", f"{u.longest_delay_days} days", _clip(0.012 * min(u.longest_delay_days, 30), 0.20))
            if u.disconnected:
                add(f"{name}_cut", "Yes", 0.25)
        amounts = [u.monthly_amount for u in utils if u.monthly_amount is not None]
        if amounts and income and income > 0:
            total_bill = sum(amounts)
            burden = total_bill / (income / 12.0)
            add("bills_burden", f"₹{round(total_bill):,} a month", _clip(0.4 * (burden - 0.04), 0.15))
        years = [u.years_at_connection for u in utils if u.years_at_connection is not None]
        if years:
            y = max(years)
            add("bills_tenure", f"{y:g} year" + ("" if y == 1 else "s"), _clip(-0.03 * (y - 3), 0.10))
        if alt.upi_txn_per_month is not None:
            v = alt.upi_txn_per_month
            add("upi_txn_per_month", f"{v:g}", _clip(-0.22 * (math.log1p(v) - math.log1p(8.7)), 0.30))
        if alt.recharges_per_month is not None:
            v = alt.recharges_per_month
            add("recharges_per_month", f"{v:g}", _clip(-0.05 * (v - 3.7), 0.15))
    if tracker:
        if tracker.get("days_logged") is not None:
            share = tracker["days_logged"] / 30.0
            add("tracker_days_logged", f"{tracker['days_logged']} of 30 days", _clip(-0.8 * (share - 0.30), 0.30))
        if tracker.get("budget_ratio") is not None:
            r = tracker["budget_ratio"]            # projected spending / budget
            eff = -0.10 if r <= 1.0 else (0.0 if r <= 1.2 else 0.15)
            add("budget_adherence", "within budget" if r <= 1.0 else ("slightly over" if r <= 1.2 else "well over budget"), eff)
    n_over = sum(1 for l in (loans or []) if l.status == "overdue")
    n_off = sum(1 for l in (loans or []) if l.status == "written_off")
    if n_off:
        add("loan_written_off", f"{n_off} loan" + ("s" if n_off > 1 else ""), 0.60)
    if n_over:
        add("loan_overdue", f"{n_over} loan" + ("s" if n_over > 1 else ""), 0.30)
    total = _clip(sum(i["effect"] for i in items), TOTAL_LIMIT)
    return total, items


def public_spec():
    """What the page shows so anyone can see exactly how each signal is used."""
    sig = [{"key": k, "label": LABELS[k], "help": h, "max_effect": c,
            "automatic": k in ("tracker_days_logged", "budget_adherence")} for k, h, c in SPEC]
    return {"signals": sig, "total_limit": TOTAL_LIMIT,
            "status": "Weights are demo assumptions, not learned from real repayment outcomes."}
