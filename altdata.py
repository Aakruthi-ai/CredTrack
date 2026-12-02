"""Alternative-data layer for CredTrack.

Alternative data = signals that are not a bureau score or a bank loan record: how a person pays everyday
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

# key, label, unit text, typical value, weight, max effect, kind
SPEC = {
    "bills_on_time_share": dict(
        label="Utility and mobile bills paid on time", typical=0.65, weight=1.0, cap=0.45, kind="share",
        help="Out of your last 12 electricity, water, gas, broadband or mobile bills, how many were paid by the due date?"),
    "upi_txn_per_month": dict(
        label="UPI / wallet payments per month", typical=8.7, weight=0.22, cap=0.30, kind="log_count",
        help="About how many UPI, wallet or app payments do you make in a month?"),
    "wallet_active_months": dict(
        label="Months active on UPI / wallet", typical=15.9 / 24, weight=0.6, cap=0.25, kind="months24",
        help="In the last 24 months, in how many months did you make at least one UPI or wallet payment?"),
    "recharges_per_month": dict(
        label="Mobile recharges per month", typical=3.7, weight=0.05, cap=0.15, kind="count",
        help="About how many times do you recharge or top up your phone or wallet in a month?"),
    "tracker_days_logged": dict(
        label="Daily expense logging in this app", typical=0.30, weight=0.8, cap=0.30, kind="share",
        help="Taken automatically from the Expenses page: on how many of the last 30 days did you log spending?"),
    "budget_adherence": dict(
        label="Spending within your monthly budget", typical=None, weight=None, cap=0.15, kind="budget",
        help="Taken automatically from the Expenses page: is your spending on track to stay within your monthly budget?"),
}


class AltData(BaseModel):
    bills_on_time_share: Optional[float] = Field(default=None, ge=0, le=1)
    upi_txn_per_month: Optional[float] = Field(default=None, ge=0, le=500)
    wallet_active_months: Optional[float] = Field(default=None, ge=0, le=24)
    recharges_per_month: Optional[float] = Field(default=None, ge=0, le=60)


def _clip(x, cap):
    return max(-cap, min(cap, x))


def effects(alt: Optional[AltData], tracker: Optional[dict]):
    """Returns (total_log_odds, items). items = one dict per signal that was provided."""
    items = []
    vals = alt.model_dump() if alt else {}

    def add(key, shown, eff):
        items.append({"key": key, "label": SPEC[key]["label"], "value": shown, "effect": round(eff, 3)})

    v = vals.get("bills_on_time_share")
    if v is not None:
        s = SPEC["bills_on_time_share"]
        add("bills_on_time_share", f"{round(v * 100)}%", _clip(-s["weight"] * (v - s["typical"]), s["cap"]))
    v = vals.get("upi_txn_per_month")
    if v is not None:
        s = SPEC["upi_txn_per_month"]
        add("upi_txn_per_month", f"{v:g}", _clip(-s["weight"] * (math.log1p(v) - math.log1p(s["typical"])), s["cap"]))
    v = vals.get("wallet_active_months")
    if v is not None:
        s = SPEC["wallet_active_months"]
        add("wallet_active_months", f"{v:g} / 24", _clip(-s["weight"] * (v / 24 - s["typical"]), s["cap"]))
    v = vals.get("recharges_per_month")
    if v is not None:
        s = SPEC["recharges_per_month"]
        add("recharges_per_month", f"{v:g}", _clip(-s["weight"] * (v - s["typical"]), s["cap"]))
    if tracker:
        if tracker.get("days_logged") is not None:
            s = SPEC["tracker_days_logged"]
            share = tracker["days_logged"] / 30.0
            add("tracker_days_logged", f"{tracker['days_logged']} / 30", _clip(-s["weight"] * (share - s["typical"]), s["cap"]))
        if tracker.get("budget_ratio") is not None:
            r = tracker["budget_ratio"]            # projected spending / budget
            eff = -0.10 if r <= 1.0 else (0.0 if r <= 1.2 else 0.15)
            add("budget_adherence", f"{round(r * 100)}% of budget", eff)
    total = _clip(sum(i["effect"] for i in items), TOTAL_LIMIT)
    return total, items


def public_spec():
    """What the page shows so anyone can see exactly how each signal is used."""
    out = []
    for k, s in SPEC.items():
        out.append({"key": k, "label": s["label"], "help": s["help"], "max_effect": s["cap"],
                    "automatic": k in ("tracker_days_logged", "budget_adherence")})
    return {"signals": out, "total_limit": TOTAL_LIMIT,
            "status": "Weights are demo assumptions, not learned from real repayment outcomes."}
