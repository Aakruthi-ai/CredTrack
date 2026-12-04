/* CredTrack — added features: improvement steps, information check, FAQ, application timer, profile spending.
   Loaded before app.js; everything here is called from app.js at run time. */

/* ────────────── Result page: information check + improvement steps ────────────── */
const CHECK_STYLE = {
  consistent: { tone: 'emerald', icon: '✅', title: 'Your answers look consistent' },
  review:     { tone: 'amber',   icon: '⚠️', title: 'Please double-check a few answers' },
  verify:     { tone: 'rose',    icon: '🔎', title: 'Some answers need to be verified' },
};
const SEV_LABEL = { high: 'Important', medium: 'Check', low: 'Note' };

function renderInfoCheck(res) {
  const c = res.information_check;
  if (!c) return '';
  const st = CHECK_STYLE[c.status] || CHECK_STYLE.consistent;
  return `
  <section class="bg-white rounded-2xl border border-${st.tone}-200 p-6" id="info-check">
    <h3 class="font-bold text-slate-900 mb-1">${st.icon} <span>${st.title}</span></h3>
    <p class="text-sm text-slate-600 mb-3">${escapeHtml(c.message)}</p>
    ${c.flags.length ? `<ul class="space-y-2 mb-3">${c.flags.map(f => `
      <li class="flex gap-3 items-start text-sm p-3 rounded-xl bg-${st.tone}-50 border border-${st.tone}-200">
        <span class="shrink-0 text-[10px] font-bold uppercase tracking-wide px-2 py-0.5 rounded-full bg-white border border-slate-200 text-slate-600">${SEV_LABEL[f.severity] || 'Note'}</span>
        <span class="text-slate-700">${escapeHtml(f.text)}</span></li>`).join('')}</ul>` : ''}
    <p class="text-[11px] text-slate-400">${c.checked_spending
      ? 'Checked against the expenses you logged here, your earlier checks and the answers themselves.'
      : 'Checked against your earlier checks and the answers themselves. Log your expenses to let us compare them with your income too.'}
      This app cannot confirm that what you typed is true.</p>
  </section>`;
}

function renderImprovement(res) {
  const imp = res.improvement;
  if (!imp || !imp.steps.length) return '';
  const canApply = res.decision !== 'borderline';
  const icon = { whatif: '🎯', habit: '🌱', money: '💰' };
  return `
  <section class="bg-white rounded-2xl border border-slate-200 p-6" id="improve">
    <h3 class="font-bold text-slate-900 mb-1">How to improve your financial position</h3>
    <p class="text-sm text-slate-600 mb-4">${escapeHtml(imp.headline)}</p>
    <ol class="space-y-2">${imp.steps.map((s, i) => `
      <li class="flex gap-3 p-3 rounded-xl border border-slate-200">
        <span class="text-xl leading-none pt-0.5" aria-hidden="true">${icon[s.kind] || '•'}</span>
        <div class="min-w-0 flex-1">
          <div class="font-semibold text-sm text-slate-800">${escapeHtml(s.title)}</div>
          ${s.detail ? `<div class="text-sm text-slate-600 mt-0.5">${escapeHtml(s.detail)}</div>` : ''}
          ${s.kind === 'whatif' ? `<div class="text-xs text-slate-500 mt-0.5">Estimated risk would be about ${s.risk_after}%${s.reaches_approval ? ' (approval range)' : ''}.</div>` : ''}
        </div>
        ${canApply && s.apply ? `<button type="button" data-imp="${i}" class="apply-imp self-center shrink-0 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold">Try this</button>` : ''}
      </li>`).join('')}</ol>
    <p class="text-[11px] text-slate-400 mt-3">These are estimates from the model, not promises. Only things you can actually change are shown.</p>
  </section>`;
}

function bindImprovement(res) {
  $$('.apply-imp').forEach(b => b.addEventListener('click', e =>
    applySuggestion(res.improvement.steps[Number(e.currentTarget.dataset.imp)].apply)));
}

/* ────────────── Application time limit ────────────── */
const timer = { id: null, endsAt: 0, running: false, expired: false, total: 600 };

function fmtClock(sec) {
  sec = Math.max(0, Math.ceil(sec));
  return `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(sec % 60).padStart(2, '0')}`;
}

function stopFormTimer() {
  if (timer.id) clearInterval(timer.id);
  timer.id = null; timer.running = false;
}

function resetFormTimer() {
  stopFormTimer();
  timer.expired = false;
  paintTimer();
}

function startFormTimer() {
  if (timer.running || timer.expired) return;
  timer.total = (state.options && state.options.time_limit_seconds) || 600;
  timer.endsAt = Date.now() + timer.total * 1000;
  timer.running = true;
  timer.id = setInterval(tickTimer, 500);
  tickTimer();
}

function tickTimer() {
  const left = (timer.endsAt - Date.now()) / 1000;
  if (left <= 0) {
    stopFormTimer(); timer.expired = true;
    paintTimer(); lockForm(true);
    return;
  }
  paintTimer(left);
}

function paintTimer(left) {
  const box = $('#form-timer');
  if (!box) return;
  const bar = $('#form-timer-bar'), clock = $('#form-timer-clock'), msg = $('#form-timer-msg');
  if (timer.expired) {
    box.dataset.state = 'expired';
    clock.textContent = '00:00'; bar.style.width = '0%';
    msg.textContent = 'Time is up. For your safety the application has closed. Your answers are still here.';
    return;
  }
  if (!timer.running) {
    box.dataset.state = 'idle';
    clock.textContent = fmtClock((state.options && state.options.time_limit_seconds) || 600);
    bar.style.width = '100%';
    msg.textContent = 'You have 10 minutes once you start typing.';
    return;
  }
  const pct = Math.max(0, Math.min(100, left / timer.total * 100));
  bar.style.width = pct + '%';
  clock.textContent = fmtClock(left);
  box.dataset.state = left <= 60 ? 'urgent' : left <= 180 ? 'warn' : 'run';
  msg.textContent = left <= 60 ? 'Less than a minute left. Finish and press Check My Credit Score.'
                  : 'Time left to complete this application.';
}

function lockForm(on) {
  const form = $('#credit-form');
  if (!form) return;
  $$('input, select, button[type=submit]', form).forEach(el => { el.disabled = on; });
  $('#timer-restart')?.classList.toggle('hidden', !on);
  if (!on) { // re-apply the "employed" rule after unlocking
    const empl = form.elements['employed'], yrs = form.elements['years_employed'];
    if (empl && yrs) yrs.disabled = empl.value !== 'yes';
  }
}

function renderTimerBox() {
  return `
  <div id="form-timer" data-state="idle" class="ftimer" role="timer" aria-live="off">
    <div class="ftimer-row">
      <span class="ftimer-clock" id="form-timer-clock">10:00</span>
      <span class="ftimer-msg" id="form-timer-msg">You have 10 minutes once you start typing.</span>
      <button type="button" id="timer-restart" class="ftimer-btn hidden">Start again</button>
    </div>
    <div class="ftimer-track"><div class="ftimer-bar" id="form-timer-bar" style="width:100%"></div></div>
  </div>`;
}

function bindTimer(form) {
  paintTimer();
  const begin = () => startFormTimer();
  form.addEventListener('input', begin);
  form.addEventListener('change', begin);
  $('#timer-restart')?.addEventListener('click', () => { resetFormTimer(); lockForm(false); startFormTimer(); toast('New 10 minutes started.', 'success'); });
}

/* ────────────── Declaration ────────────── */
function renderDeclaration() {
  return `
  <label class="decl flex gap-3 items-start p-4 rounded-xl border border-slate-200 bg-white cursor-pointer">
    <input type="checkbox" id="declaration" class="mt-1 h-4 w-4 shrink-0" />
    <span class="text-sm text-slate-700">I confirm that the details I entered are true and complete. I understand that a lender would check them with documents, and that false information can lead to rejection.</span>
  </label>`;
}

/* ────────────── Profile: spending summary ────────────── */
function renderProfileSpend() {
  const s = dashboardStats();
  const recent = [...state.expenses].sort((a, b) => String(b.expense_date).localeCompare(String(a.expense_date)) || b.id - a.id).slice(0, 5);
  const maxCat = Math.max(1, ...s.catList.map(c => c[1]));
  const over = s.budget > 0 && s.total > s.budget;
  const stat = (label, value, sub = '') => `<div class="p-4 rounded-xl border border-slate-200 bg-white">
      <div class="text-xs font-semibold text-slate-500">${label}</div>
      <div class="text-xl font-extrabold text-slate-900 mt-1">${value}</div>${sub ? `<div class="text-[11px] text-slate-400 mt-0.5">${sub}</div>` : ''}</div>`;
  return `
  <section class="bg-white rounded-2xl border border-slate-200 p-6 space-y-5" id="profile-spend">
    <div class="flex items-center justify-between gap-2">
      <h2 class="font-bold text-slate-900 text-lg">Your spending</h2>
      <a href="#expenses" class="text-sm font-semibold text-brand-600 hover:underline">Add or edit expenses →</a>
    </div>
    ${state.expenses.length === 0 ? `<p class="text-sm text-slate-500">You have not logged any expenses yet. Add your first one on the Expenses page and it will show up here.</p>` : `
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
      ${stat('Spent this month', fmtMoney(s.total), plural(s.monthly.length, 'expense', 'expenses'))}
      ${stat('Last month', fmtMoney(s.lastTotal))}
      ${stat('Expected this month', fmtMoney(s.projected), 'At your current pace')}
      ${stat('Daily streak', plural(state.streak.current_streak || 0, 'day', 'days'), 'Longest: ' + plural(state.streak.longest_streak || 0, 'day', 'days'))}
    </div>
    ${s.budget > 0 ? `<div>
      <div class="flex justify-between text-sm mb-1"><span class="font-semibold text-slate-700">Monthly budget</span>
        <span class="${over ? 'text-rose-600' : 'text-slate-600'} font-semibold">${fmtMoney(s.total)} of ${fmtMoney(s.budget)} (${s.pct}%)</span></div>
      <div class="h-2 rounded-full bg-slate-100 overflow-hidden"><div class="h-2 rounded-full ${over ? 'bg-rose-500' : s.pct > 80 ? 'bg-amber-500' : 'bg-emerald-500'}" style="width:${Math.min(100, s.pct)}%"></div></div>
      ${over ? `<p class="text-xs text-rose-600 mt-1">You are over your budget by ${fmtMoney(s.total - s.budget)}.</p>` : ''}
    </div>` : `<p class="text-sm text-slate-500">Set a monthly budget below to see how much of it you have used.</p>`}
    ${s.catList.length ? `<div>
      <h3 class="font-semibold text-sm text-slate-700 mb-2">Where it went this month</h3>
      <div class="space-y-2">${s.catList.slice(0, 5).map(([c, v]) => `
        <div><div class="flex justify-between text-sm"><span class="text-slate-600">${escapeHtml(c)}</span><span class="font-semibold text-slate-800">${fmtMoney(v)}</span></div>
        <div class="h-1.5 rounded-full bg-slate-100 mt-1"><div class="h-1.5 rounded-full" style="width:${Math.round(v / maxCat * 100)}%;background:${CATEGORY_COLORS[c] || '#64748b'}"></div></div></div>`).join('')}</div>
    </div>` : ''}
    <div>
      <h3 class="font-semibold text-sm text-slate-700 mb-2">Recent expenses</h3>
      <ul class="divide-y divide-slate-100">${recent.map(e => `
        <li class="flex justify-between items-center py-2 text-sm">
          <span class="min-w-0"><span class="font-medium text-slate-800">${escapeHtml(e.description || e.category)}</span>
            <span class="text-slate-400"> · ${escapeHtml(e.category)} · ${fmtDate(e.expense_date)}</span></span>
          <span class="font-semibold text-slate-900 pl-3">${fmtMoney(e.amount)}</span></li>`).join('')}</ul>
    </div>`}
  </section>`;
}

/* ────────────── FAQ ────────────── */
const FAQ = [
  ['What is CredTrack?',
   'CredTrack estimates how likely a loan applicant is to run into repayment trouble, and explains why in plain words. It is built for people with a thin credit file. It also has an expense tracker and daily streaks to help you build good money habits.'],
  ['How is my score calculated?',
   'A machine-learning model looks at your income, the loan and instalment you ask for, your job, your payment history (if any) and a few stability signals. It gives a risk percentage. The score from 300 to 900 is that risk on a standard scale: 700 means about a 10% chance of trouble, and every 50 points double the odds of repaying.'],
  ['What do Approved, Borderline and Rejected mean?',
   'Approved: the estimated risk is below 10%. Borderline: between 10% and 15%. You can confirm or change your details once for a final answer. Rejected: above 15%, or a lending limit was reached (instalment over 60% of income, or loan over 15 times yearly income).'],
  ['What happens if I enter false information? How does the app know?',
   'The app cannot know for sure what is true. What it does is check whether your answers fit together: your spending logged here against the income you entered, your answers against each other (for example "employed" with an income type of "Unemployed"), your repayment history against itself, an income that jumps within a day, and placeholder phone numbers. Anything that does not fit is shown on your result with the reason. A real lender goes further and checks documents such as salary slips, bank statements and ID. You also confirm a declaration before every check, because false information can lead to rejection.'],
  ['Why was I rejected when my risk looks low?',
   'Two lending limits apply whatever the model says: the instalment may not be more than 60% of your income, and the loan not more than 15 times your yearly income. When one is reached, your score is capped at 650 and the result tells you which limit it was.'],
  ['I am new to credit. Am I penalised?',
   'No. With no history you are scored like a typical new borrower, with no reward and no penalty. If you have had loans or a credit card before, add each one under Previous loans, with how many instalments you paid, how many were late and for how many days. A good record helps you, and an overdue or written-off loan is shown as its own effect.'],
  ['How can I improve my result?',
   'After every check, the result page shows ways to improve using your own numbers: asking for a smaller loan or instalment, paying on time, staying in the same job, keeping your phone number, and spending habits from your expense log. Try a suggestion with one click and see the new estimate.'],
  ['What is the stress test?',
   'It shows how your score and decision would change if things go wrong, for example if your income falls or your instalment rises. The size of each shock is an assumption, not a forecast.'],
  ['Why is there a time limit on the application?',
   'You have 10 minutes from the moment you start typing. It keeps an application fresh and stops an open form from sitting unattended. If time runs out, your answers stay on the page and you can start again.'],
  ['What do you use, and not use?',
   'We use financial and stability details only. We do not use gender, age, education or any bureau credit score. The decision letter lists the main reasons for a rejection.'],
  ['How do streaks work?',
   'Logging at least one expense on a day adds one day to your streak. Missing a day starts it over. Your current and longest streaks show on your dashboard and profile.'],
  ['Is this a real loan?',
   'No. CredTrack is a risk-assessment tool. Scores are estimates, not financial advice, and no money is lent here.'],
  ['What is alternative data, and how does it change my score?',
   'Alternative data means everyday signals that are not a bureau score: whether you pay your electricity and water bills on time, how late any late bill was, whether a connection was ever cut, how long you have stayed at the same connection, UPI or wallet use, mobile recharges, and how steadily you track your spending in this app. The main model gives a base score, then each signal you provide adds or subtracts a small, visible amount. A signal you leave out has no effect. The weights are demo assumptions, not learned from real repayment outcomes, and the result page shows every effect separately.'],
  ['Can I use the app in Hindi or Kannada?',
   'Yes. Use the language buttons at the top of any page to switch between English, हिन्दी and ಕನ್ನಡ. Your choice is remembered on this device.'],
];

function renderFaq() {
  return `
  <div class="max-w-3xl mx-auto space-y-6 animate-fadeIn">
    <header>
      <h1 class="text-3xl font-extrabold text-slate-900">Frequently asked questions</h1>
      <p class="text-slate-500 mt-1">Short answers about scores, decisions, honesty checks and your data.</p>
    </header>
    <div class="space-y-3" id="faq-list">
      ${FAQ.map(([q, a], i) => `
      <details class="faq bg-white rounded-2xl border border-slate-200 px-5 py-4" ${i === 0 ? 'open' : ''}>
        <summary class="font-semibold text-slate-800 cursor-pointer">${escapeHtml(q)}</summary>
        <p class="text-sm text-slate-600 mt-3 leading-relaxed">${escapeHtml(a)}</p>
      </details>`).join('')}
    </div>
    <div class="text-center"><a href="#credit" class="inline-block px-5 py-2.5 rounded-xl bg-brand-600 hover:bg-brand-700 text-white font-semibold">Check my credit</a></div>
  </div>`;
}

/* ────────────── Alternative data: form card + result section ────────────── */
const ALT_SAMPLES = {
  strong: { el_late: 0, el_delay: 0, el_cut: 'no', el_amt: 1200, el_years: 8, wa_late: 0, wa_delay: 0, wa_cut: 'no', wa_amt: 300, wa_years: 8, upi: 30, recharge: 8 },
  weak:   { el_late: 6, el_delay: 35, el_cut: 'yes', el_amt: 2500, el_years: 1, wa_late: 4, wa_delay: 20, wa_cut: 'no', wa_amt: 600, wa_years: 1, upi: 1, recharge: 0 },
};

function utilityFields(p, name) {
  return `
    <div class="p-4 border border-slate-200 rounded-xl space-y-3">
      <h3 class="text-sm font-bold text-slate-800">${name === 'Electricity' ? '💡' : '🚰'} ${name} bill</h3>
      <div class="bill-scan p-3 rounded-xl border border-dashed border-brand-300 bg-slate-50 space-y-2">
        <label class="block">
          <span class="text-xs font-semibold text-slate-700">${name === 'Electricity' ? 'Upload your electricity bills (photo or PDF)' : 'Upload your water bills (photo or PDF)'}</span>
          <input type="file" multiple accept="image/*,application/pdf" data-bill-kind="${p}" class="bill-file block w-full text-xs mt-1" />
        </label>
        <p class="text-[11px] text-slate-500">Choose up to 12 recent bills. We read the amount, due date, any late fee or unpaid balance and the payment date, and fill in the boxes below. Please check them. The bill is read on your own device and is not uploaded or saved.</p>
        <div class="bill-out text-xs space-y-1" data-bill-out="${p}"></div>
      </div>
      <div class="grid sm:grid-cols-2 gap-3">
        ${numField(p + '_late', 'Of your last 12 bills, how many were paid after the due date?', 'min="0" max="12" step="1" placeholder="Leave empty to skip"', 'Enter 0 if all were on time')}
        ${numField(p + '_delay', 'How many days late was your longest late bill?', 'min="0" max="365" step="1" placeholder="0"', 'Leave empty or 0 if none were late')}
        ${selField(p + '_cut', 'Was it ever cut for non-payment?', [['no', 'No'], ['yes', 'Yes']])}
        ${numField(p + '_amt', 'Average bill per month (₹)', 'min="0" step="1" placeholder="Optional"')}
        ${numField(p + '_years', 'Years at the same connection', 'min="0" max="80" step="0.5" placeholder="Optional"')}
      </div>
    </div>`;
}

function renderAltForm() {
  return `
  <section class="bg-white rounded-2xl border border-slate-200 p-6 space-y-4" id="alt-card">
    <div class="flex flex-wrap items-start justify-between gap-2">
      <h2 class="font-bold text-slate-900 text-lg">📡 Alternative data: your bills and payments (optional)</h2>
      <span class="text-[10px] font-bold uppercase tracking-wide px-2 py-1 rounded-full bg-amber-100 text-amber-800 border border-amber-200">Demo weights</span>
    </div>
    <p class="text-xs text-slate-500">Many people have no credit score but pay their electricity and water bills every month. Tell us how you pay them and your score changes with it. The result page shows each effect. Anything you leave empty has no effect, and is never a penalty.</p>
    <label class="flex items-center gap-3 cursor-pointer">
      <input type="checkbox" id="alt-on" name="alt_on" class="w-4 h-4 accent-brand-600" />
      <span class="text-sm font-medium">I want to add my bills and payments</span>
    </label>
    <div id="alt-fields" class="hidden space-y-4">
      <div class="flex flex-wrap gap-2 items-center text-xs">
        <span class="text-slate-500">Try an example:</span>
        <button type="button" class="alt-sample px-3 py-1.5 rounded-lg border border-slate-200 font-semibold" data-sample="strong">Always pays on time</button>
        <button type="button" class="alt-sample px-3 py-1.5 rounded-lg border border-slate-200 font-semibold" data-sample="weak">Often pays late</button>
      </div>
      ${utilityFields('el', 'Electricity')}
      ${utilityFields('wa', 'Water')}
      <div class="grid sm:grid-cols-2 gap-4">
        ${numField('alt_upi', 'UPI / wallet payments per month', 'min="0" max="500" step="1" placeholder="Optional"', 'Roughly, UPI, wallet or app payments')}
        ${numField('alt_recharge', 'Mobile recharges per month', 'min="0" max="60" step="1" placeholder="Optional"', 'Phone or wallet top-ups')}
      </div>
    </div>
    <div id="alt-auto" class="text-xs text-slate-500 p-3 rounded-xl bg-slate-50 border border-slate-200">Checking your Expenses page…</div>
  </section>`;
}

function bindAltForm(form) {
  const on = $('#alt-on');
  if (!on) return;
  on.addEventListener('change', () => $('#alt-fields').classList.toggle('hidden', !on.checked));
  $$('.alt-sample').forEach(b => b.addEventListener('click', () => {
    const s = ALT_SAMPLES[b.dataset.sample];
    for (const p of ['el', 'wa']) for (const k of ['late', 'delay', 'cut', 'amt', 'years']) form.elements[`${p}_${k}`].value = s[`${p}_${k}`];
    form.elements['alt_upi'].value = s.upi; form.elements['alt_recharge'].value = s.recharge;
    form.dispatchEvent(new Event('input', { bubbles: true }));
  }));
  $$('.bill-file').forEach(inp => inp.addEventListener('change', () => scanBills(form, inp)));
  api('/alt-preview').then(r => {
    const box = $('#alt-auto');
    if (!box) return;
    box.innerHTML = r.items.length
      ? `<b class="text-slate-700">Taken automatically from your Expenses page:</b> ` + r.items.map(i => `<span>${escapeHtml(i.label)}</span> <span data-noi18n>(${escapeHtml(i.value)})</span>`).join(' · ')
      : '<span>Log your spending on at least 5 different days in the Expenses page and your tracking habits are added here automatically.</span>';
  }).catch(() => { const box = $('#alt-auto'); if (box) box.remove(); });
}

async function scanBills(form, inp) {
  const p = inp.dataset.billKind, out = $(`[data-bill-out="${p}"]`);
  const files = [...inp.files];
  if (!files.length) { out.innerHTML = ''; return; }
  if (files.length > 12 || files.some(f => !(f.type.startsWith('image/') || f.type === 'application/pdf'))) {
    out.innerHTML = '<div class="text-rose-600">Allowed: photos (JPG, PNG) and PDF files, up to 12 bills.</div>'; return;
  }
  const bills = [], rows = [];
  for (const [i, f] of files.entries()) {
    out.innerHTML = `<div class="text-slate-500">Reading bill ${i + 1} of ${files.length}…</div>` + rows.join('');
    try {
      const b = BillScan.parseBill(await BillScan.readFile(f, st => { if (st === 'loading') out.innerHTML = '<div class="text-slate-500">Loading the reader (first time only)…</div>'; }));
      bills.push(b);
      const bad = b.amount === null;
      rows.push(`<div class="p-2 rounded-lg border border-slate-200 bg-white flex flex-wrap gap-x-3 gap-y-0.5">
        <b class="text-slate-700" data-noi18n>${escapeHtml(f.name)}</b>
        ${bad ? '<span class="text-rose-600">Could not find a bill amount in this file. Enter it below.</span>' : `
        <span><span class="text-slate-500">Amount</span> <b data-noi18n>₹${b.amount.toLocaleString('en-IN')}</b></span>
        ${b.due ? `<span><span class="text-slate-500">Due date</span> <b data-noi18n>${BillScan.fmtDate(b.due)}</b></span>` : ''}
        ${b.paid ? `<span><span class="text-slate-500">Paid on</span> <b data-noi18n>${BillScan.fmtDate(b.paid)}</b></span>` : ''}
        <span class="${b.late ? 'text-rose-600' : 'text-emerald-600'} font-semibold">${b.late ? ({ 'paid after due date': 'Late (paid after due date)', 'late fee': 'Late (late fee)', 'unpaid earlier balance': 'Late (unpaid earlier balance)' })[b.lateWhy] : 'No late sign'}</span>`}
      </div>`);
    } catch (e) {
      bills.push({ amount: null, late: false });
      rows.push(`<div class="p-2 rounded-lg border border-slate-200 bg-white"><b data-noi18n>${escapeHtml(f.name)}</b> <span class="text-rose-600">Could not read this file.</span></div>`);
    }
  }
  const sum = BillScan.summarise(bills);
  const set = (k, v) => { if (v !== null && v !== undefined) form.elements[`${p}_${k}`].value = v; };
  if (bills.some(b => b.amount !== null)) {
    set('late', sum.late_of_12); set('delay', sum.longest_delay_days); set('amt', sum.monthly_amount);
    if (sum.cut) form.elements[`${p}_cut`].value = 'yes';
    const on = $('#alt-on'); if (!on.checked) { on.checked = true; $('#alt-fields').classList.remove('hidden'); }
    form.dispatchEvent(new Event('input', { bubbles: true }));
  }
  out.innerHTML = rows.join('') + `<div class="text-slate-600 pt-1">Read ${bills.filter(b => b.amount !== null).length} of ${files.length} bills. The boxes below are filled in. Please check them and correct anything that is wrong.</div>`
    + (sum.cut ? '<div class="text-amber-700">This bill says the connection was disconnected. "Ever cut" is set to Yes. Change it if that is wrong.</div>' : '');
}

// A blank number means "not provided". Returns { alt } or { error }.
function readAltData(form) {
  if (!$('#alt-on') || !$('#alt-on').checked) return null;
  const val = k => { const v = form.elements[k].value; return v === '' ? null : Number(v); };
  const out = {};
  for (const [p, key, nm] of [['el', 'electricity', 'electricity'], ['wa', 'water', 'water']]) {
    const late = val(p + '_late');
    if (late === null) continue;
    const delay = val(p + '_delay') || 0;
    if (late < 0 || late > 12) return { error: `Your ${nm} bills paid late must be between 0 and 12.` };
    const u = { late_of_12: Math.round(late), longest_delay_days: Math.max(0, Math.round(delay)), disconnected: form.elements[p + '_cut'].value === 'yes' };
    if (val(p + '_amt') !== null) u.monthly_amount = Math.max(0, val(p + '_amt'));
    if (val(p + '_years') !== null) u.years_at_connection = Math.max(0, val(p + '_years'));
    out[key] = u;
  }
  if (val('alt_upi') !== null) out.upi_txn_per_month = Math.max(0, val('alt_upi'));
  if (val('alt_recharge') !== null) out.recharges_per_month = Math.max(0, val('alt_recharge'));
  return Object.keys(out).length ? out : null;
}

function renderAltResult(res) {
  const a = res.alternative_data;
  if (!a) return '';
  if (!a.used) return `
  <section class="bg-white rounded-2xl border border-slate-200 p-6" id="alt-result">
    <h3 class="font-bold text-slate-900 mb-1">📡 Alternative data</h3>
    <p class="text-sm text-slate-600">No alternative data was used for this check. Add your electricity and water bill habits on the Application tab to see how they change your score.</p>
  </section>`;
  const delta = a.score_with - a.score_without;
  const max = Math.max(0.3, ...a.items.map(i => Math.abs(i.effect)));
  return `
  <section class="bg-white rounded-2xl border border-slate-200 p-6" id="alt-result">
    <div class="flex flex-wrap items-start justify-between gap-2 mb-1">
      <h3 class="font-bold text-slate-900">📡 What your alternative data did</h3>
      <span class="text-[10px] font-bold uppercase tracking-wide px-2 py-1 rounded-full bg-amber-100 text-amber-800 border border-amber-200">Demo weights</span>
    </div>
    <div class="grid sm:grid-cols-3 gap-3 my-4 text-center">
      <div class="p-3 rounded-xl border border-slate-200"><div class="text-xs text-slate-500">Score without it</div><div class="text-2xl font-extrabold text-slate-900">${a.score_without}</div><div class="text-[11px] text-slate-400">Risk ${a.risk_without_percent}%</div></div>
      <div class="p-3 rounded-xl border border-slate-200 flex flex-col justify-center"><div class="text-2xl font-extrabold ${delta >= 0 ? 'text-emerald-600' : 'text-rose-600'}">${delta >= 0 ? '+' : ''}${delta} points</div><div class="text-[11px] text-slate-400">from alternative data</div></div>
      <div class="p-3 rounded-xl border border-slate-200"><div class="text-xs text-slate-500">Score with it</div><div class="text-2xl font-extrabold text-slate-900">${a.score_with}</div><div class="text-[11px] text-slate-400">Risk ${a.risk_with_percent}%</div></div>
    </div>
    <div class="space-y-3">${a.items.map(i => `
      <div>
        <div class="flex justify-between text-sm gap-3"><span class="text-slate-700">${escapeHtml(i.label)}</span>
          <span class="font-semibold text-slate-800 shrink-0">${escapeHtml(i.value)}</span></div>
        <div class="flex items-center gap-2 mt-1">
          <div class="flex-1 h-1.5 rounded-full bg-slate-100 relative"><div class="absolute top-0 h-1.5 rounded-full ${i.effect > 0 ? 'bg-rose-500' : 'bg-emerald-500'}" style="width:${Math.round(Math.abs(i.effect) / max * 50)}%;${i.effect > 0 ? 'left:50%' : 'right:50%'}"></div></div>
          <span class="text-xs font-semibold ${i.effect > 0 ? 'text-rose-600' : 'text-emerald-600'} w-14 text-right">${i.effect > 0 ? '+' : ''}${i.effect.toFixed(2)}</span>
        </div>
      </div>`).join('')}</div>
    <p class="text-[11px] text-slate-400 mt-3">Green lowers your risk and red raises it (in log-odds, like the factors above). The XGBoost model gives the base score; each signal then adds or subtracts its effect, and together they can move the risk by at most ${a.spec.total_limit}. ${escapeHtml(a.spec.status)}</p>
  </section>`;
}
