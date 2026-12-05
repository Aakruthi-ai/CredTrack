/* CredTrack: read electricity and water bills (photo or PDF) in the browser.
   Nothing is uploaded: the text is read on the person's own device with Tesseract (OCR) and pdf.js, both
   served from app/vendor/ocr. The result only fills in the boxes of the form, which the person can correct.
   parseBill() is plain text parsing, so it can be tested without a browser. */
const BillScan = (() => {
  const BASE = 'vendor/ocr/';
  const loaded = {};
  const loadScript = src => loaded[src] || (loaded[src] = new Promise((ok, bad) => {
    const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = () => bad(new Error('load ' + src));
    document.head.appendChild(s);
  }));

  /* ── text parsing ── */
  const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };
  const AMT = '(?:₹|rs\\.?|inr)?\\s*([0-9][0-9,]*(?:\\.[0-9]{1,2})?)';
  const toNum = s => { const n = parseFloat(String(s).replace(/,/g, '')); return isFinite(n) ? n : null; };
  function parseDate(s) {
    let m = s.match(/(\d{1,2})\s*[\/\-.]\s*(\d{1,2})\s*[\/\-.]\s*(\d{4}|\d{2})\b/);
    if (m) { let [, d, mo, y] = m.map(Number); if (y < 100) y += 2000; if (mo >= 1 && mo <= 12 && d >= 1 && d <= 31) return new Date(Date.UTC(y, mo - 1, d)); }
    m = s.match(/(\d{1,2})(?:st|nd|rd|th)?[\s\-,]+([A-Za-z]{3})[a-z]*\.?[\s\-,]+(\d{4}|\d{2})\b/);
    if (m && MONTHS[m[2].toLowerCase()]) { let y = Number(m[3]); if (y < 100) y += 2000; return new Date(Date.UTC(y, MONTHS[m[2].toLowerCase()] - 1, Number(m[1]))); }
    return null;
  }
  // text right after a label, up to the end of that line and the next one
  function after(text, labelRe, len = 70) {
    const re = new RegExp(labelRe.source, 'ig'); const out = []; let m;
    while ((m = re.exec(text))) out.push(text.slice(m.index + m[0].length, m.index + m[0].length + len));
    return out;
  }
  // notes printed on every bill ("a fee of Rs 50 will be charged after the due date") are not the person's own late fee
  const BOILERPLATE = /after\s*(?:the\s*)?due|if\s*paid|will\s*be|shall\s*be|levied|failing|failure|per\s*month|every/i;
  function firstAmount(chunks, strict = false) {
    for (const c of chunks) {
      if (strict && BOILERPLATE.test(c.slice(0, 45))) continue;
      const m = c.match(new RegExp(AMT + '(\\s*%)?', 'i'));
      if (m && !m[2]) { const n = toNum(m[1]); if (n !== null && n > 0) return n; }
    }
    return null;
  }
  function parseBill(raw) {
    const text = String(raw || '').replace(/[|_]/g, ' ').replace(/[ \t]+/g, ' ');
    const out = { amount: null, due: null, paid: null, lateFee: 0, arrears: 0, cut: false, lateWhy: null };
    for (const re of [/net\s*(?:amount\s*)?payable/, /amount\s*payable/, /total\s*(?:amount\s*)?(?:due|payable)/, /amount\s*due/,
                      /(?:net|total)\s*(?:bill\s*)?amount/, /bill\s*amount/, /payable\s*amount/, /current\s*(?:month\s*)?(?:bill|charges)/]) {
      const a = firstAmount(after(text, re)); if (a !== null) { out.amount = a; break; }
    }
    const due = after(text, /(?:due\s*date|pay(?:ment)?\s*(?:on\s*or\s*)?before|last\s*date(?:\s*of\s*payment)?)/, 40).map(parseDate).find(Boolean);
    if (due) out.due = due;
    const paid = after(text, /(?:paid\s*on|payment\s*date|date\s*of\s*payment|last\s*payment(?:\s*date)?|payment\s*received(?:\s*on)?)/, 40).map(parseDate).find(Boolean);
    if (paid) out.paid = paid;
    out.lateFee = firstAmount(after(text, /(?:late\s*(?:payment\s*)?(?:fee|fine|charge|charges|surcharge)|delayed\s*payment(?:\s*(?:charge|charges|surcharge))?|surcharge|lpsc|interest\s*on\s*(?:arrears|delay))/), true) || 0;
    out.arrears = firstAmount(after(text, /(?:arrears?|previous\s*(?:balance|dues?|outstanding)|unpaid\s*(?:amount|balance)|balance\s*brought\s*forward)/), true) || 0;
    out.cut = /(?:disconnection\s*notice|notice\s*of\s*disconnection|has\s*been\s*(?:temporarily\s*|permanently\s*)?disconnected|supply\s*disconnected)/i.test(text);
    out.delayDays = null;
    if (out.paid && out.due && out.paid > out.due) out.delayDays = Math.round((out.paid - out.due) / 86400000);
    if (out.delayDays) out.lateWhy = 'paid after due date';
    else if (out.lateFee > 0) out.lateWhy = 'late fee';
    else if (out.arrears > 0) out.lateWhy = 'unpaid earlier balance';
    out.late = !!out.lateWhy;
    return out;
  }
  const fmtDate = d => d ? d.toISOString().slice(0, 10) : null;

  /* ── reading a file ── */
  let workerP = null;
  function getWorker(onStatus) {
    if (!workerP) workerP = (async () => {
      onStatus && onStatus('loading');
      await loadScript(BASE + 'tesseract.min.js');
      const abs = p => new URL(BASE + p, location.href).href;
      // the language file is either eng.traineddata.gz (compressed) or eng.traineddata (plain); use whichever is there
      let gz = true;
      try { const r = await fetch(BASE + 'eng.traineddata.gz', { method: 'HEAD' }); gz = r.ok && !/html/i.test(r.headers.get('content-type') || ''); } catch (e) { gz = false; }
      return Tesseract.createWorker('eng', 1, { workerPath: abs('worker.min.js'), corePath: abs(''), langPath: abs('').replace(/\/$/, ''), gzip: gz });
    })().catch(e => { workerP = null; throw e; });
    workerP.catch(() => { workerP = null; });
    return workerP;
  }
  const withTimeout = (p, ms, msg) => Promise.race([p, new Promise((_, no) => setTimeout(() => no(new Error(msg)), ms))]);
  async function ocr(source, onStatus) {
    const w = await withTimeout(getWorker(onStatus), 90000, 'The bill reader did not start. Some reader files are missing on the server.');
    const { data } = await withTimeout(w.recognize(source), 120000, 'Reading took too long.');
    return data.text || '';
  }
  async function pdfText(file, onStatus) {
    await loadScript(BASE + 'pdf.min.js');
    pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(BASE + 'pdf.worker.min.js', location.href).href;
    const pdf = await pdfjsLib.getDocument({ data: await file.arrayBuffer() }).promise;
    let text = '';
    for (let p = 1; p <= Math.min(pdf.numPages, 3); p++) {
      const page = await pdf.getPage(p);
      const tc = await page.getTextContent();
      let t = '', lastY = null;
      for (const it of tc.items) { if (lastY !== null && Math.abs(it.transform[5] - lastY) > 2) t += '\n'; else if (t) t += ' '; t += it.str; lastY = it.transform[5]; }
      if (t.replace(/\s/g, '').length < 40) {            // a scanned PDF: draw the page, then read it
        const vp = page.getViewport({ scale: 2 });
        const cv = document.createElement('canvas'); cv.width = vp.width; cv.height = vp.height;
        await page.render({ canvasContext: cv.getContext('2d'), viewport: vp }).promise;
        t = await ocr(cv, onStatus);
      }
      text += '\n' + t;
    }
    return text;
  }
  async function readFile(file, onStatus) {
    if (file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) return pdfText(file, onStatus);
    return ocr(file, onStatus);
  }

  /* ── many bills of one kind -> the values for the form ── */
  function summarise(bills) {
    const ok = bills.filter(b => b.amount !== null);
    const amounts = ok.map(b => b.amount);
    const late = bills.filter(b => b.late);
    return {
      monthly_amount: amounts.length ? Math.round(amounts.reduce((a, b) => a + b, 0) / amounts.length) : null,
      late_of_12: Math.min(12, late.length),
      longest_delay_days: Math.max(0, ...bills.map(b => b.delayDays || 0)),
      cut: bills.some(b => b.cut),
    };
  }
  return { parseBill, readFile, summarise, fmtDate };
})();
if (typeof module !== 'undefined') module.exports = BillScan;
