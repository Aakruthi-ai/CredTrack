# CredTrack: Explainable, Fair Credit-Risk Assessment with Alternative Data

CredTrack estimates the chance that a loan applicant will have repayment trouble, turns that into a **credit score (300 to 900)** and a decision, and **explains every decision in plain language**. It is built for people with little or no credit history, so it also reads everyday signals such as **electricity and water bill habits, previous loans, UPI/wallet use and phone recharges**, alongside a personal expense tracker.

**Live demo:** https://credtrack.onrender.com (free hosting: the first visit after idle takes up to a minute to wake)

> **Project status: academic demo.** CredTrack is a student project (K.S. School of Engineering and Management, Dept. of AI & Data Science). It is not a lender, not financial advice, and not a legal compliance product. See [Limitations](#limitations-and-honest-notes).

---

## Contents
1. [What it does](#what-it-does)
2. [Feature tour](#feature-tour)
3. [How the score and decision are calculated](#how-the-score-and-decision-are-calculated)
4. [Alternative data](#alternative-data)
5. [Explainability, advice and the decision letter](#explainability-advice-and-the-decision-letter)
6. [Stress test](#stress-test)
7. [Fairness audit](#fairness-audit)
8. [Data and model](#data-and-model)
9. [Tech stack and project structure](#tech-stack-and-project-structure)
10. [Run it locally](#run-it-locally)
11. [API](#api)
12. [Deploy](#deploy)
13. [Limitations and honest notes](#limitations-and-honest-notes)
14. [Project objectives](#project-objectives)
15. [Data source and credits](#data-source-and-credits)

---

## What it does

| You give it | You get back |
|---|---|
| Income, loan amount, monthly instalment, job, family details, phone history | A risk estimate, a credit score, and a decision: **Approved**, **Borderline** or **Rejected** |
| Optional: previous loans, electricity and water bills (typed or uploaded), UPI/wallet and recharge habits | A visible, itemised effect of each signal on your score |
| Nothing extra | The top factors that raised and lowered your risk, a stress test, realistic improvement steps, and a decision letter |

---

## Feature tour

### Accounts and personal finance
- Sign up and log in (JWT), with a profile for contact details and a monthly budget.
- **Expense tracker** with categories, budget progress, streaks and a month-by-month comparison. Amounts are shown in rupees (₹, Indian digit grouping).
- A **3D particle dashboard** (Three.js) showing your latest credit score, spending and credit history. If WebGL is off, the page falls back to a plain dark layout.
- The Profile page shows this month's and last month's spending, the expected total, your streak, budget progress, category bars and your five latest expenses.

### Credit check (four tabs)
1. **Application.** Plain-language questions. Counts and days are used instead of percentages.
2. **Result.** Decision, score gauge, top risk and protective factors, alternative-data effects, and an honesty check.
3. **Stress test.** The same applicant under inflation, recession, rate rise and recovery.
4. **Letter and advice.** An automatic decision letter and a "how to improve" plan.

### Smart form
- The questions change with **main source of income**. A student is not asked about a current job, children or family size. Unemployed and pensioner applicants are not asked the two employment questions.
- **Previous loans:** add each loan (type, instalments paid, how many late, how many part-paid, status, and delay days when something was late).
- A **10-minute time limit** starts on first input. When it ends, the form locks but your answers stay.
- Required **declaration** that the details are true.
- **Hindi and Kannada** alongside English, remembered per device.
- **FAQ** page with answers to common questions.

### Borderline handling
A borderline result (10% to 15% risk) is not final. The applicant confirms or changes their details and the app re-runs the model for a **final approved or rejected decision**. Improvement steps with a **Try this** button re-run the check with the change applied.

### Honesty check
The app cannot know whether answers are true, and it says so. It does run consistency checks and shows every mismatch with its reason, for example:
- spending logged in the tracker versus the income entered,
- income that jumps within a day of an earlier check,
- contradictory employment answers,
- repayment history that contradicts itself (for example late bills with 0 days of delay),
- placeholder phone numbers,
- an instalment that makes the loan unusually short or long.

---

## How the score and decision are calculated

1. The applicant's details go into an **XGBoost model** that outputs the chance of repayment trouble.
2. If alternative data is entered, each signal adds or subtracts a visible amount (total capped at ±0.7 in log-odds). Missing data has **no effect** and is never a penalty.
3. Risk becomes a **score from 300 to 900**: 700 points at a 10% risk, plus 50 points each time the odds of repaying double.
4. The decision:

| Estimated risk | Decision |
|---|---|
| below 10% | Approved |
| 10% to 15% | Borderline (confirm details for a final decision) |
| above 15% | Rejected |

5. **Two hard lending rules override the model:** an instalment above **60% of income**, or a loan above **15 times annual income**, is rejected and the score is capped at **650**. These use the real, uncapped amounts.

**New to credit.** Applicants with no repayment history are scored with a small **reference history**, calibrated so that the model's average risk for new borrowers matches what really happens to them (about 8% in the training data). This avoids the model treating "no history" as safer than a spotless record. Re-run `calibrate_new_to_credit.py` after any retraining.

**Phone-years smoothing.** The model was trained without a monotone rule on "years on the same phone number", so its raw output wobbles slightly as the years go up. `main.py` therefore uses the lowest risk the model gives for any phone value up to the one entered, tested exactly at the model's own split points. It never makes risk higher and changed 0.5% of decisions in a 3,000-applicant test. Retraining with a monotone constraint is the cleaner fix.

---

## Alternative data

The system accepts these signals and shows the effect of each one on the result page ("What your alternative data did": score without the data, score with it, and each signal's effect).

| Signal | What the user enters |
|---|---|
| **Electricity bills** | Late bills out of the last 12, days late on the longest, whether it was ever cut for non-payment, average monthly bill (₹), years at the same connection |
| **Water bills** | The same five fields |
| **Bill upload** | Photos or PDFs of up to 12 bills per utility. Amount, due date, payment date, late fee and unpaid balance are read **in the browser** (Tesseract.js and pdf.js), so the image is never uploaded or stored. Every filled box can be edited |
| **Previous loans** | A list of loans: type, instalments paid, late, part-paid, status (closed, running, overdue, written off) |
| **UPI / wallet and recharges** | Payments per month and mobile recharges per month |
| **Expense tracker (automatic)** | Days with spending logged in the last 30 days, and whether the monthly budget is on track. Fewer than 5 logged days is not penalised |

The app also uses signals from the Home Credit data itself: repayment behaviour (share paid late, days late, part-payments, recent lates) and phone-contact signals (how long the same number has been kept, contacts provided).

> **Important:** the bill, wallet and tracker effects use **demo weights chosen by the project team**. They were **not learned from real repayment outcomes**, because no public dataset links utility bills to loan outcomes. The result page labels them "Demo weights". The project shows that the pipeline accepts alternative data and scores with it. It does **not** prove that these signals improve accuracy.

---

## Explainability, advice and the decision letter

**Explanations.** Each decision lists the top factors that **raised** risk and the top that **lowered** it, from SHAP values on the same model that made the prediction. Technical column names are replaced with plain wording ("Share of past instalments paid late", "How long the same phone number has been kept"). The factors add up to the risk shown.

**Advice ("How to improve your financial position").** Built from the applicant's own numbers:
- **What-if changes with a checked result:** for example "Ask for a loan 40% smaller: estimated risk about 9.1%". The app re-runs the model for each change.
- **Habit tips** tied to the top risk factors (pay on time, keep the same phone number).
- **Spending tips** from the expense log.
- It **never** suggests changing age, gender, education or income, and never advice that cannot be acted on.

**Decision letter.** A rejected applicant gets an automatic notice that lists **only the factors that raised risk** (never something that helped), in plain language, plus what to do next. If a hard lending rule caused the rejection, the letter says so. It follows the spirit of explanation requirements in credit scoring (such as the EU AI Act, which treats credit scoring as high-risk) but is not a compliance certificate.

---

## Stress test

Answers "would this person still be safe if conditions got worse?" by **changing the applicant's inputs** and re-running the same model, so the effect depends on the person. The result shows score and decision before and after.

| Scenario | Change applied |
|---|---|
| Normal times | None |
| Prices rise a bit | Income −5%, 2 points more instalments paid late |
| Recession | Income −15%, 5 points more instalments paid late |
| Interest rates rise | Instalment +15% |
| Economy recovering | Income +5% |

These shock sizes are **assumptions**, not measured from real inflation or unemployment data.

---

## Fairness audit

`fairness_audit.py` trains the model twice, **without** and **with** age, gender, education and family columns, applies the app's decision rule, and compares groups on approval rate, the 80% rule, approval among people who actually repaid, and calibration.

Findings on the Home Credit data (307,511 applicants):

- Leaving out sensitive columns **helps for gender and education**. The male-to-female approval ratio is 0.91 without them and 0.74 with them.
- It **does not remove the age gap.** Under-30s are approved 53% of the time against 94% for those over 60, even though age is not an input (job length and income type carry similar information). Part of the gap reflects real default differences (11.0% versus 4.9%).
- Applicants with a **working** income type are approved less often than pensioners and fall below the 80% rule.
- **New-to-credit applicants are not penalised** (88% approved against 74% for applicants with history).
- Predicted and actual default rates match closely in every group.
- Leaving out sensitive columns costs about 0.02 AUC (0.675 versus 0.695 on the audit's own split).

Conclusion: **removing sensitive columns is necessary but not enough**, so the audit and the remaining gaps are reported openly.

Used as model inputs: income, loan, instalment, income type, employment, **family size and number of children**, phone and contact fields, repayment behaviour. **Not used:** gender, age, education, applicant ID, any credit-bureau score.

---

## Data and model

- **Dataset:** Home Credit Default Risk (Kaggle), with 307,511 applicants and about 13.6 million past instalment records. The label is `TARGET`, meaning payment difficulties, used as a stand-in for default. About 8.1% of applicants are positive.
- **Cleaning (4 steps):** combine the two tables into one row per applicant; remove duplicates; replace placeholder and impossible values with blanks (and merge part-paid instalments); engineer features (years instead of days, loan-to-income, instalment-to-income, share of late payments, days late, a "new to credit" flag).
- **Left out on purpose:** bureau-style `EXT_SOURCE` scores (they would hide the effect of everyday behaviour), and earlier **synthetic e-wallet columns** (they had almost no link to repayment and added nothing, so they were removed).
- **Model:** XGBoost with early stopping and **monotone constraints** on ten inputs (for example, more late payments can only raise risk). Split 70% train, 15% validation, 15% untouched test.
- **Deployed model:** 24 features, **test AUC 0.6676** (see `meta.json`). Earlier experiments with engineered ratio features and other settings reached about 0.70 AUC. Probabilities are well calibrated by risk decile, which matters because the score and stress test use them directly.
- **Why AUC and not plain accuracy:** only about 8% of applicants default, so a model that approved everyone would be "92% accurate" and useless. We report AUC, KS, PR-AUC and Brier score, plus calibration, thin-file results and a fairness audit.

---

## Tech stack and project structure

**Backend:** Python, FastAPI, XGBoost, SHAP, pandas / NumPy. **Database:** SQLite locally, PostgreSQL (for example Neon) in production. **Frontend:** vanilla JavaScript, Tailwind (CDN), Three.js (bundled), Tesseract.js and pdf.js (bundled for bill reading).

```
CredTrack/
├── main.py             # API: /predict, /reassess, /stress-test, /recourse, /notice, ...
├── altdata.py          # electricity, water, loan, wallet and tracker signal effects
├── insights.py         # honesty checks, improvement plan, spending insights, time limit
├── user_routes.py      # sign-up, login (JWT), profile, expenses, credit history
├── db.py               # SQLite / PostgreSQL (uses DATABASE_URL when set)
├── model.json          # trained XGBoost model
├── meta.json           # feature list, caps, thresholds, rules, reference history
├── requirements.txt
├── run_app.bat         # one-click start on Windows
└── app/
    ├── index.html
    ├── app.js          # pages, credit form, results
    ├── features.js     # alternative-data form, FAQ, timer, profile summary
    ├── bills.js        # electricity and water bill reading
    ├── dashboard3d.js  # particle dashboard
    ├── i18n.js, i18n_data.js   # English / Hindi / Kannada
    ├── styles.css
    └── vendor/         # three.min.js and ocr/ (Tesseract and pdf.js files, language data)
```

Training and analysis scripts (not needed to run the app): `clean_home_credit.py`, `train_credit_model.py`, `explain_credit_model.py`, `fairness_audit.py`, `counterfactuals.py`, `calibrate_new_to_credit.py`.

---

## Run it locally

Requires Python 3.10+.

```bash
git clone https://github.com/Aakruthi-ai/CredTrack.git
cd CredTrack
pip install -r requirements.txt
python main.py
```

Open http://localhost:8000. On Windows you can double-click `run_app.bat`. Interactive API docs are at http://localhost:8000/docs.

Optional environment variables:

| Variable | Purpose |
|---|---|
| `JWT_SECRET` | Long random text used to sign logins. Set it in production |
| `DATABASE_URL` | PostgreSQL link (starts with `postgresql://`). Without it the app uses a local SQLite file |
| `PORT` | Port to listen on. If set, the app listens on all addresses |
| `DATA_DIR` | Folder for the SQLite file |

---

## API

| Endpoint | What it does |
|---|---|
| `POST /predict` | Risk, score, decision, factors, alternative-data effects, honesty check, advice |
| `POST /reassess` | Final decision for a borderline application |
| `POST /stress-test` | The five scenarios with before and after |
| `POST /recourse` | What-if changes with checked risk |
| `POST /notice` | Decision letter |
| `GET /options`, `/alt-preview` | Form options and alternative-data spec |
| `GET /health`, `/healthz`, `/db-status`, `/ocr-status` | Health checks (no secrets shown) |

Example:

```bash
curl -X POST http://localhost:8000/predict -H "Content-Type: application/json" -d '{
  "annual_income": 450000, "loan_amount": 225000, "instalment_amount": 14000,
  "employed": true, "years_employed": 10, "family_members": 2, "children": 0,
  "income_type": "State servant", "years_since_phone_change": 6,
  "has_work_phone": true, "has_email": true
}'
```

Check `/docs` for the exact field names. Hard-rule rejections use the real amounts, so a loan of 40,000,000 on an income of 1,500,000 is rejected.

---

## Deploy

Tested on **Render** (free web service) with a free **Neon** PostgreSQL database.

1. Push the repo to GitHub (the `app/` folder must keep its structure).
2. Render: **New → Web Service**. Build command `pip install -r requirements.txt`, start command `python main.py`.
3. Environment variables: `JWT_SECRET` (long random text) and `DATABASE_URL` (the Neon connection string, pasted only into Render).
4. Open `/db-status`. It should show `"database": "postgresql"` and `"persistent": true`. If it says `sqlite`, accounts will be lost whenever the service restarts.
5. Open `/ocr-status`. It should show `"all_ok": true`.

Notes: `requirements.txt` pins FastAPI (0.115.14) and includes scikit-learn, which XGBoost needs. The free instance sleeps after about 15 minutes idle. A Dockerfile is also available for other hosts.

---

## Limitations and honest notes

- **Utility, wallet and tracker weights are demo assumptions**, not learned from real outcomes. No public data links bills to loan outcomes, and invented data would only teach the rule we wrote. Real lender or utility data is the next step.
- **No real utility or wallet data** is in the training set. The model learns from repayment behaviour and phone-contact signals in Home Credit data.
- **The label is "payment difficulties"**, a standard stand-in for default, and the dataset is not Indian. Results apply to the dataset used.
- **Accuracy is modest** (AUC about 0.67 to 0.70) because bureau scores were left out on purpose.
- **Fairness gaps remain**, mainly by age and income type. Mitigation (fairness-aware training or group-specific thresholds) is future work.
- **Stress-test shocks and decision cutoffs are assumptions.** SHAP shows what the model does, not what causes default, and advice shows patterns, not promises.
- **The time limit is enforced in the browser only.** Someone calling the API directly could skip it.
- **Bill reading** depends on photo quality and layout and only counts the bills uploaded. The app cannot prove a bill is genuine.
- **Hindi and Kannada text** was written by the team and needs a native-speaker review.
- **Self-reported values** such as years on the same phone number are easy to change. A lender would verify documents.
- **Not a regulated product.** It follows the spirit of explainability and fairness requirements but is not a compliance review.

---

## Project objectives

1. Collect and pre-process demographic and financial data to predict loan-default risk.
2. Provide explainable credit-risk predictions by identifying the key factors behind each decision.
3. Evaluate and audit the model for fairness across applicant groups.
4. Generate realistic counterfactual recommendations showing what could improve an applicant's assessment.

Extra features: macro-economic stress test, automated adverse-action decision letter, electricity and water bill upload, previous-loan history, multi-language support.

---

## Data source and credits

- **Home Credit Default Risk**, Home Credit Group, via Kaggle. Check the competition's licence terms before reusing the data.
- Built with FastAPI, XGBoost, SHAP, Three.js, Tesseract.js and pdf.js.
- Team: [ADD NAMES AND USNs]. Guide: [ADD GUIDE NAME]. K.S. School of Engineering and Management, Bengaluru, Dept. of Artificial Intelligence & Data Science (VTU).

**License:** [ADD, for example MIT, or "for academic use only"]
