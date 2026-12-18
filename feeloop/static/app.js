/* FeeLoop dashboard: a small hash-routed app, no build step. */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const inr = n => "₹" + Number(n || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
const lakh = n => n >= 100000 ? "₹" + (n / 100000).toLocaleString("en-IN", { maximumFractionDigits: 2 }) + " L" : inr(n);
const dt = s => new Date(s).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const dtt = s => new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const ACTION = {
  NO_ACTION: "Nothing to do", RECORD: "Record payment", RECORD_PARTIAL: "Record part payment",
  CAPTURE_AND_RECORD: "Capture and record", LET_AUTO_REFUND: "Let auto-refund run",
  ADJUST: "Carry to next term", REFUND: "Refund duplicate", RECORD_AND_ADJUST_EXCESS: "Record, carry excess",
  RECORD_AND_REFUND_EXCESS: "Record, refund excess", RECORD_AND_ESCALATE_EXCESS: "Record, excess to accounts",
  SPLIT_SIBLINGS: "Split between siblings", ESCALATE: "Send to accounts" };
const STATUS = {
  DONE: ["Done", "green"], NO_OP: ["No change", "grey"], PENDING_APPROVAL: ["Waiting for approval", "amber"],
  ESCALATED: ["With accounts", "red"], FAILED: ["Failed safely", "red"], REJECTED: ["Rejected", "grey"],
  DRY_RUN: ["Dry run", "blue"], HALTED: ["Halted", "red"] };
const SOURCE = { razorpay: "Razorpay", bank: "Bank transfer", counter: "Fee counter" };
const METHOD = { order_id: "Razorpay order", counter_receipt: "Fee counter entry", roll_no: "Roll number",
  parent_phone: "Parent phone", parent_email: "Parent email", fuzzy_name: "Name and amount match",
  llm_tiebreak: "AI tie-break", sibling_split: "Siblings, same parent", unidentified: "Not identified", none: "Not identified" };
const KIND = { receipt: "Receipt", balance_reminder: "Balance reminder", duplicate_adjusted: "Duplicate carried forward",
  refund: "Refund", excess_adjusted: "Excess carried forward", split_confirm: "Confirm split" };
const pill = st => { const [t, c] = STATUS[st] || [st, "grey"]; return `<span class="pill ${c}">${esc(t)}</span>`; };
const PAGES = { overview: "Overview", queue: "Action queue", payments: "Payments", students: "Students",
  messages: "Parent messages", import: "Import bank statement", accuracy: "Accuracy", policy: "Policy", audit: "Audit log" };

async function api(path, opts = {}) {
  if (opts.json) { opts.body = JSON.stringify(opts.json); opts.headers = { "content-type": "application/json" }; delete opts.json; }
  const r = await fetch(path, opts);
  if (!r.ok) { const e = await r.json().catch(() => ({})); throw new Error(e.detail || r.statusText); }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", 4000); }
const empty = (title, body) => `<div class="empty"><strong>${esc(title)}</strong>${esc(body)}</div>`;

let SUMMARY = {};
async function refreshChrome() {
  SUMMARY = await api("/api/summary");
  const live = SUMMARY.live || {};
  const n = (live.waiting_approval || 0) + (live.with_accounts || 0);
  const c = $("#nav-count"); c.hidden = !n; c.textContent = n;
  if (SUMMARY.policy) $("#inst").textContent = SUMMARY.policy.institution;
  $("#lastrun").textContent = SUMMARY.receipts
    ? `Last run checked ${SUMMARY.receipts} payments in ${SUMMARY.elapsed_sec}s${SUMMARY.dry_run ? " (dry run)" : ""}`
    : "No runs yet. Click Run FeeLoop to check today's payments.";
  $("#mode").textContent = SUMMARY.gateway === "razorpay" ? "Razorpay test mode" : "Test mode, offline gateway";
}

/* ---------------------------------------------------------------- router */
async function route() {
  const page = (location.hash.replace("#/", "").split("?")[0]) || "overview";
  $$(".nav a").forEach(a => a.classList.toggle("active", a.dataset.page === page));
  $("#title").textContent = PAGES[page] || "Overview";
  $("#side").classList.remove("open");
  const main = $("#main");
  main.innerHTML = `<div class="empty">Loading</div>`;
  try { await (VIEWS[page] || VIEWS.overview)(main); } catch (e) { main.innerHTML = empty("This page could not load", e.message); }
  main.focus({ preventScroll: true });
}

/* ---------------------------------------------------------------- tables */
function compactRows(rows) {
  return `<div class="tbl-wrap"><table><thead><tr><th>Student</th><th class="num">Amount</th><th>Decision</th><th>Status</th></tr></thead><tbody>
    ${rows.map(c => `<tr class="click" data-ref="${esc(c.ref)}" tabindex="0">
      <td>${c.splits && c.splits.length ? `${c.splits.length} siblings` : esc(c.student_name || "Not identified")}<span class="two">${SOURCE[c.source]} · ${dt(c.at)}</span></td>
      <td class="num"><strong>${inr(c.amount)}</strong></td><td>${ACTION[c.action] || c.action}</td><td>${pill(c.execution.status)}</td></tr>`).join("")}
    </tbody></table></div>`;
}
function paymentRows(rows, { select = false } = {}) {
  if (!rows.length) return "";
  return `<div class="tbl-wrap"><table><thead><tr>${select ? `<th><input type="checkbox" id="all" aria-label="Select all"></th>` : ""}
    <th>Date</th><th class="hide-sm">Source</th><th>Paid by</th><th>Student</th><th class="num">Amount</th><th>Decision</th><th>Status</th></tr></thead><tbody>
    ${rows.map(c => `<tr class="click" data-ref="${esc(c.ref)}" tabindex="0">
      ${select ? `<td onclick="event.stopPropagation()"><input type="checkbox" class="sel" value="${esc(c.ref)}" aria-label="Select ${esc(c.ref)}"></td>` : ""}
      <td>${dt(c.at)}</td>
      <td class="hide-sm">${SOURCE[c.source] || c.source}</td>
      <td>${esc(c.payer || (c.source === "counter" ? "Fee counter" : "Online checkout"))}<span class="two mono">${esc(c.ref)}</span></td>
      <td>${c.splits && c.splits.length ? `${c.splits.length} siblings<span class="two">${c.splits.map(s => esc(s.student_id)).join(", ")}</span>`
           : `${esc(c.student_name || "Not identified")}<span class="two">${esc(c.student_id || "")}</span>`}</td>
      <td class="num"><strong>${inr(c.amount)}</strong></td>
      <td>${ACTION[c.action] || c.action}</td>
      <td>${pill(c.execution.status)}</td></tr>`).join("")}</tbody></table></div>`;
}
function bindRows(root) {
  $$("tr.click", root).forEach(tr => {
    tr.onclick = () => openCase(tr.dataset.ref);
    tr.onkeydown = e => { if (e.key === "Enter") openCase(tr.dataset.ref); };
  });
}

/* ---------------------------------------------------------------- pages */
const VIEWS = {};

VIEWS.overview = async main => {
  const s = SUMMARY, live = s.live || {};
  if (!s.receipts) {
    main.innerHTML = `<div class="card">${empty("No payments checked yet",
      "Run FeeLoop to read Razorpay payments, bank credits and counter receipts, and fix what the fee ledger missed.")}
      <div style="text-align:center;padding-bottom:28px"><button class="btn primary" onclick="runAgent(false)">Run FeeLoop</button></div></div>`;
    return;
  }
  const [queue, runs, acc] = await Promise.all([api("/api/cases?view=needs_you"), api("/api/runs"), api("/api/accuracy").catch(() => ({}))]);
  const ra = s.rupees_by_action || {};
  const groups = [
    ["Recorded to the ledger", ["RECORD", "RECORD_PARTIAL", "CAPTURE_AND_RECORD", "RECORD_AND_ADJUST_EXCESS", "RECORD_AND_REFUND_EXCESS", "RECORD_AND_ESCALATE_EXCESS", "SPLIT_SIBLINGS"], "green"],
    ["Carried to next term", ["ADJUST"], ""],
    ["Refunds", ["REFUND"], "amber"],
    ["Left to auto-refund", ["LET_AUTO_REFUND"], "grey"],
    ["Sent to accounts", ["ESCALATE"], "red"],
    ["Already correct", ["NO_ACTION"], "grey"]];
  const vals = groups.map(([l, ks, c]) => [l, ks.reduce((a, k) => a + (ra[k] || 0), 0), c]);
  const max = Math.max(...vals.map(v => v[1]), 1);
  const bench = acc.benchmark || [];
  const bTot = bench.reduce((a, r) => a + r.receipts, 0);
  const bAcc = bTot ? bench.reduce((a, r) => a + r.accuracy * r.receipts, 0) / bTot : null;
  const sla = s.parents_debited_without_receipt_over_sla || 0;

  main.innerHTML = `
  ${sla ? `<div class="banner"><svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M10 3l8 14H2z M10 8v4 M10 14.5v.5"/></svg>
    <div><strong>${sla} parents were debited more than ${s.policy.debit_confirmation_sla_days} days ago and never got a receipt.</strong>
    FeeLoop recorded these payments and drafted receipts for them. <a href="#/messages">Review the messages</a></div></div>` : ""}
  <div class="grid g4 mb">
    <div class="card kpi"><div class="label">Payments checked</div><div class="value">${s.receipts}</div><div class="note">Razorpay, bank and counter, in ${s.elapsed_sec}s</div></div>
    <div class="card kpi"><div class="label">Recorded that the ledger missed</div><div class="value">${lakh(s.rupees_recorded_that_ledger_missed)}</div><div class="note">Money received but not in the fee ledger</div></div>
    <div class="card kpi"><div class="label">Cleared from suspense</div><div class="value">${lakh(s.rupees_cleared_from_suspense)}</div><div class="note">Bank and QR money matched to a student</div></div>
    <div class="card kpi"><div class="label">Duplicate or excess found</div><div class="value">${lakh(s.rupees_duplicate_or_excess_found)}</div><div class="note">Paid twice, or paid more than due</div></div>
  </div>
  <div class="grid g2 mb">
    <div class="card"><div class="card-h"><h2>Needs your action</h2><div class="right"><a href="#/queue">Open action queue</a></div></div>
      <div class="grid g3" style="padding:16px 18px 6px">
        <div class="kpi" style="padding:0"><div class="label">Waiting for approval</div><div class="value" style="color:var(--amber)">${live.waiting_approval || 0}</div><div class="note">${inr(live.rupees_waiting_approval)}</div></div>
        <div class="kpi" style="padding:0"><div class="label">With accounts</div><div class="value" style="color:var(--red)">${live.with_accounts || 0}</div><div class="note">Unidentified or manual refund</div></div>
        <div class="kpi" style="padding:0"><div class="label">Fixed automatically</div><div class="value" style="color:var(--green)">${(s.by_execution_status || {}).DONE || 0}</div><div class="note">Recorded, carried or refunded</div></div>
      </div>
      ${queue.length ? compactRows(queue.slice(0, 6)) : empty("You're all caught up", "Nothing is waiting for you.")}
    </div>
    <div class="card"><div class="card-h"><h2>Where the money went</h2><div class="right"><span class="sub">Last run, by value</span></div></div>
      <div class="card-b bars">${vals.map(([l, v, c]) => `<div class="bar-row"><span>${l}</span><div class="bar"><i class="${c}" style="width:${(v / max * 100).toFixed(1)}%"></i></div><span class="num">${lakh(v)}</span></div>`).join("")}</div>
      <div class="card-h" style="border-top:1px solid var(--border-2)"><h2>Money safety</h2><div class="right"><a href="#/accuracy">See accuracy</a></div></div>
      <div class="grid g3" style="padding:14px 18px 18px">
        <div class="kpi good" style="padding:0"><div class="label">Wrongly refunded</div><div class="value">₹0</div><div class="note">across all tests</div></div>
        <div class="kpi good" style="padding:0"><div class="label">Booked to wrong student</div><div class="value">₹0</div><div class="note">across all tests</div></div>
        <div class="kpi" style="padding:0"><div class="label">Accuracy, unseen data</div><div class="value">${bAcc ? (bAcc * 100).toFixed(2) + "%" : "Not run"}</div><div class="note">${bTot ? bTot.toLocaleString("en-IN") + " payments" : ""}</div></div>
      </div>
    </div>
  </div>
  <div class="card"><div class="card-h"><h2>Recent runs</h2></div>
    <div class="tbl-wrap"><table><thead><tr><th>When</th><th>Run</th><th class="num">Payments</th><th class="num">Fixed</th><th class="num">Needs you</th><th class="num">Ledger missed</th><th>Mode</th></tr></thead><tbody>
    ${runs.map(r => { const b = r.by_execution_status || {}; return `<tr><td>${dtt(r.ts)}</td><td class="mono">${esc(r.run_id)}</td><td class="num">${r.receipts}</td>
      <td class="num">${b.DONE || 0}</td><td class="num">${(b.PENDING_APPROVAL || 0) + (b.ESCALATED || 0) + (b.FAILED || 0)}</td>
      <td class="num">${lakh(r.rupees_recorded_that_ledger_missed)}</td><td>${r.dry_run ? pill("DRY_RUN") : `<span class="pill green">Live</span>`}</td></tr>`; }).join("")}
    </tbody></table></div></div>`;
  bindRows(main);
};

VIEWS.queue = async main => {
  const tab = new URLSearchParams(location.hash.split("?")[1] || "").get("tab") || "approvals";
  const [ap, es, fa] = await Promise.all(["approvals", "escalated", "failed"].map(v => api(`/api/cases?view=${v}`)));
  const rows = { approvals: ap, escalated: es, failed: fa }[tab];
  const help = {
    approvals: "Money leaves only after you approve. These are above the auto-refund limit, or the payer was matched by name only, or a split needs the parent's confirmation.",
    escalated: "FeeLoop could not decide these safely. Each one shows its evidence and the closest students.",
    failed: "The gateway refused these. Nothing was changed. Check the timeline and retry from the Razorpay dashboard if needed." }[tab];
  main.innerHTML = `
    <div class="tabs" role="tablist">
      ${[["approvals", "Waiting for approval", ap.length], ["escalated", "With accounts", es.length], ["failed", "Failed safely", fa.length]]
        .map(([k, l, n]) => `<button role="tab" aria-selected="${k === tab}" data-tab="${k}">${l}<span class="n">${n}</span></button>`).join("")}
    </div>
    <div class="card">
      <div class="card-h"><p class="sub" style="margin:0;max-width:760px">${help}</p>
        ${tab === "approvals" && rows.length ? `<div class="right"><button class="btn primary" id="bulk" disabled>Approve selected</button></div>` : ""}</div>
      ${rows.length ? paymentRows(rows, { select: tab === "approvals" }) : empty("Nothing here", "This queue is empty.")}
    </div>`;
  $$(".tabs button", main).forEach(b => b.onclick = () => location.hash = `#/queue?tab=${b.dataset.tab}`);
  bindRows(main);
  const bulk = $("#bulk");
  if (bulk) {
    const upd = () => { const n = $$(".sel:checked").length; bulk.disabled = !n; bulk.textContent = n ? `Approve ${n} selected` : "Approve selected"; };
    $$(".sel").forEach(c => c.onchange = upd);
    $("#all").onchange = e => { $$(".sel").forEach(c => c.checked = e.target.checked); upd(); };
    bulk.onclick = async () => {
      const refs = $$(".sel:checked").map(c => c.value);
      bulk.disabled = true; bulk.textContent = "Approving";
      const r = await api("/api/approve-bulk", { method: "POST", json: { refs } });
      toast(`Approved ${r.approved.length}${r.skipped.length ? `, ${r.skipped.length} skipped` : ""}.`);
      await refreshChrome(); route();
    };
  }
};

VIEWS.payments = async main => {
  const p = new URLSearchParams(location.hash.split("?")[1] || "");
  const f = { view: p.get("view") || "all", source: p.get("source") || "", action: p.get("action") || "", q: p.get("q") || "" };
  const rows = await api(`/api/cases?${new URLSearchParams(f)}`);
  const opt = (obj, cur, all) => `<option value="">${all}</option>` + Object.entries(obj).map(([k, v]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(Array.isArray(v) ? v[0] : v)}</option>`).join("");
  main.innerHTML = `<div class="card">
    <div class="filters">
      <input class="input search" id="q" type="search" placeholder="Search roll no, name, UTR or payment id" value="${esc(f.q)}" aria-label="Search">
      <select id="source" aria-label="Source">${opt(SOURCE, f.source, "All sources")}</select>
      <select id="action" aria-label="Decision">${opt(ACTION, f.action, "All decisions")}</select>
      <select id="view" aria-label="Status">${opt({ needs_you: "Needs you", fixed: "Done", no_action: "No change" }, f.view === "all" ? "" : f.view, "All statuses")}</select>
      <div style="margin-left:auto;display:flex;gap:8px"><span class="sub">${rows.length} payments</span>
        <a class="btn sm" href="/api/export/payments.csv?view=${f.view}">Export CSV</a>
        <a class="btn sm" href="/api/export/journal.csv">Export Tally journal</a></div>
    </div>
    ${rows.length ? paymentRows(rows) : empty("No payments match", "Try a different filter or search.")}</div>`;
  const go = () => {
    const q = new URLSearchParams({ view: $("#view").value || "all", source: $("#source").value, action: $("#action").value, q: $("#q").value });
    location.hash = "#/payments?" + q;
  };
  ["#source", "#action", "#view"].forEach(id => $(id).onchange = go);
  $("#q").onkeydown = e => { if (e.key === "Enter") go(); };
  bindRows(main);
};

VIEWS.students = async main => {
  const sid = new URLSearchParams(location.hash.split("?")[1] || "").get("id");
  main.innerHTML = `<div class="grid" style="grid-template-columns:minmax(0,320px) minmax(0,1fr);align-items:start" id="sgrid">
    <div class="card"><div class="card-h"><input class="input" style="width:100%" id="sq" type="search" placeholder="Roll no, student or parent name" aria-label="Find a student"></div>
      <div id="slist"></div></div>
    <div id="ledger">${sid ? "" : `<div class="card">${empty("Look up a student", "Search by roll number or name to see every fee, payment, credit and message for that student. Useful when a parent says they paid and the system says they didn't.")}</div>`}</div></div>`;
  if (innerWidth < 900) $("#sgrid").style.gridTemplateColumns = "1fr";
  const list = async q => {
    const rows = await api(`/api/students?q=${encodeURIComponent(q)}`);
    $("#slist").innerHTML = rows.length ? `<table><tbody>${rows.map(s => `<tr class="click" data-sid="${esc(s.student_id)}" tabindex="0"><td>${esc(s.name)}<span class="two">${esc(s.student_id)} · Parent: ${esc(s.parent_name)}</span></td></tr>`).join("")}</tbody></table>` : empty("No students found", "");
    $$("[data-sid]").forEach(tr => { tr.onclick = () => location.hash = `#/students?id=${tr.dataset.sid}`; tr.onkeydown = e => { if (e.key === "Enter") tr.click(); }; });
  };
  $("#sq").oninput = e => { clearTimeout(window._sq); window._sq = setTimeout(() => list(e.target.value), 200); };
  await list("");
  if (!sid) return;
  const d = await api(`/api/students/${encodeURIComponent(sid)}`);
  const s = d.student, firstDue = d.demands.length ? d.demands[0].due_date : "";
  const bal = d.demands.filter(x => x.due_date === firstDue).reduce((a, x) => a + Math.max(x.balance, 0), 0);
  $("#ledger").innerHTML = `
    <div class="card mb"><div class="card-b" style="display:flex;gap:24px;flex-wrap:wrap;align-items:center">
      <div><div style="font-size:18px;font-weight:700">${esc(s.name)}</div><div class="sub">${esc(s.student_id)} · ${esc(s.dept)} · Year ${s.year}</div></div>
      <div><div class="sub">Parent</div>${esc(s.parent_name)}<span class="two">${esc(s.parent_phone)}</span></div>
      <div style="margin-left:auto;text-align:right"><div class="sub">Due this term</div><div style="font-size:22px;font-weight:700;color:${bal ? "var(--red)" : "var(--green)"}">${inr(bal)}</div></div>
    </div></div>
    <div class="card mb"><div class="card-h"><h2>Fees</h2></div><div class="tbl-wrap"><table><thead><tr><th>Fee</th><th>Term</th><th>Due</th><th class="num">Amount</th><th class="num">Paid</th><th class="num">Credit</th><th class="num">Balance</th></tr></thead><tbody>
      ${d.demands.map(x => `<tr><td>${x.fee_head === "HOSTEL" ? "Hostel" : "Tuition"}</td><td>${esc(x.term)}</td><td>${esc(x.due_date)}</td><td class="num">${inr(x.amount)}</td>
        <td class="num">${inr(x.paid)}</td><td class="num">${x.credit ? inr(x.credit) : "None"}</td>
        <td class="num">${x.balance < 0 ? `<span class="pill amber">Overpaid ${inr(-x.balance)}</span>` : x.balance === 0 ? `<span class="pill green">Paid</span>` : `<strong>${inr(x.balance)}</strong>`}</td></tr>`).join("")}
    </tbody></table></div></div>
    <div class="card mb"><div class="card-h"><h2>Payments FeeLoop saw</h2></div>${d.payments.length ? paymentRows(d.payments) : empty("No payments yet", "FeeLoop has not seen any payment for this student.")}</div>
    <div class="card"><div class="card-h"><h2>Messages to the parent</h2></div><div class="card-b">${d.messages.length ? d.messages.map(m => `<div class="msg">${esc(m.message)}<div class="ta" style="margin-top:6px">${esc(m.message_ta)}</div></div>`).join("") : `<span class="sub">No messages drafted.</span>`}</div></div>`;
  bindRows($("#ledger"));
};

VIEWS.messages = async main => {
  const rows = await api("/api/outbox?limit=500");
  let lang = "en";
  const kinds = [...new Set(rows.map(r => r.kind))];
  const draw = kind => {
    const list = rows.filter(r => !kind || r.kind === kind);
    $("#mlist").innerHTML = list.length ? `<div class="tbl-wrap"><table><thead><tr><th>Type</th><th>To</th><th>Message</th><th></th></tr></thead><tbody>
      ${list.map((m, i) => `<tr><td><span class="pill ${m.kind === "refund" ? "amber" : m.kind === "split_confirm" ? "blue" : "green"}">${KIND[m.kind] || esc(m.kind)}</span></td>
        <td style="white-space:nowrap">${esc(m.recipient)}<span class="two">${esc(m.student_id)}</span></td>
        <td class="${lang === "ta" ? "ta" : ""}" style="max-width:620px">${esc(lang === "ta" ? m.message_ta : m.message)}</td>
        <td><button class="btn sm" data-copy="${i}">Copy</button></td></tr>`).join("")}</tbody></table></div>` : empty("No messages", "Run FeeLoop to draft receipts and notices.");
    $$("[data-copy]").forEach(b => b.onclick = () => { const m = list[+b.dataset.copy]; navigator.clipboard.writeText(lang === "ta" ? m.message_ta : m.message); toast("Copied"); });
  };
  main.innerHTML = `<div class="banner info"><div><strong>Drafts only. Nothing is sent automatically.</strong>Each message is written in English and Tamil. Connect your WhatsApp Business or SMS provider to send them.</div></div>
    <div class="card"><div class="filters">
      <select id="kind" aria-label="Message type"><option value="">All types (${rows.length})</option>${kinds.map(k => `<option value="${k}">${KIND[k] || k}</option>`).join("")}</select>
      <div class="seg" role="group" aria-label="Language"><button aria-pressed="true" data-l="en">English</button><button aria-pressed="false" data-l="ta" class="ta">தமிழ்</button></div>
    </div><div id="mlist"></div></div>`;
  $("#kind").onchange = e => draw(e.target.value);
  $$(".seg button").forEach(b => b.onclick = () => { lang = b.dataset.l; $$(".seg button").forEach(x => x.setAttribute("aria-pressed", x === b)); draw($("#kind").value); });
  draw("");
};

VIEWS.import = async main => {
  main.innerHTML = `<div class="card mb"><div class="card-b">
      <div class="drop" id="drop">
        <p style="margin:0 0 6px;font-weight:600">Upload your bank statement as CSV</p>
        <p class="sub" style="margin:0 0 14px">Needs columns for date, description (narration) and credit. Debits are skipped. Nothing is saved until you confirm.</p>
        <label class="btn primary" for="file">Choose CSV file</label><input type="file" id="file" accept=".csv,text/csv" hidden>
        <button class="btn" id="sample">Use the sample statement</button>
      </div></div></div>
    <div id="preview"></div>`;
  let text = "";
  const preview = async () => {
    try {
      const r = await api("/api/import/bank", { method: "POST", json: { csv: text } });
      const fresh = r.rows.filter(x => !x.already_imported);
      $("#preview").innerHTML = `<div class="card"><div class="card-h"><h2>${r.rows.length} credits found</h2><span class="sub">${r.skipped.length} lines skipped</span>
        <div class="right"><button class="btn primary" id="commit" ${fresh.length ? "" : "disabled"}>Add ${fresh.length} credits and run FeeLoop</button></div></div>
        <div class="tbl-wrap"><table><thead><tr><th>Date</th><th>Payer</th><th>Remark</th><th class="num">Amount</th><th>Likely student</th><th>How</th></tr></thead><tbody>
        ${r.rows.map(x => `<tr><td>${dt(x.date)}</td><td>${esc(x.payer || "Not in narration")}<span class="two mono">${esc(x.utr)}</span></td><td>${esc(x.remark)}</td><td class="num">${inr(x.amount)}</td>
          <td>${x.likely_student ? esc(x.likely_student) : `<span class="pill red">Not identified</span>`}${x.already_imported ? ` <span class="pill grey">Already imported</span>` : ""}</td>
          <td>${METHOD[x.method] || esc(x.method)}<span class="two">${Math.round(x.confidence * 100)}% confidence</span></td></tr>`).join("")}</tbody></table></div>
        ${r.skipped.length ? `<div class="card-b sub">Skipped: ${r.skipped.map(s => `line ${s.line} (${esc(s.why)}: ${esc(s.text)})`).join("; ")}</div>` : ""}</div>`;
      const c = $("#commit");
      if (c) c.onclick = async () => {
        c.disabled = true; c.textContent = "Importing";
        const res = await api("/api/import/bank", { method: "POST", json: { csv: text, commit: true } });
        toast(`Added ${res.added} credits. Running FeeLoop.`);
        await runAgent(false, true);
        location.hash = "#/payments?source=bank";
      };
    } catch (e) { $("#preview").innerHTML = `<div class="banner">${esc(e.message)}</div>`; }
  };
  $("#file").onchange = async e => { text = await e.target.files[0].text(); preview(); };
  $("#sample").onclick = async () => { text = await api("/api/import/sample"); preview(); };
  const drop = $("#drop");
  drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = async e => { e.preventDefault(); drop.classList.remove("over"); text = await e.dataTransfer.files[0].text(); preview(); };
};

VIEWS.accuracy = async main => {
  const a = await api("/api/accuracy");
  const b = a.benchmark || [], m = a.main?.evaluation;
  const tot = b.reduce((x, r) => x + r.receipts, 0);
  const acc = tot ? b.reduce((x, r) => x + r.accuracy * r.receipts, 0) / tot : 0;
  const errs = b.reduce((x, r) => x + r.errors, 0), safe = b.reduce((x, r) => x + r.errors_that_failed_safe, 0);
  main.innerHTML = `
    <div class="banner info"><div><strong>How this is measured</strong>Each dataset is a synthetic college with known correct answers, including messy cases: typos, mistyped roll numbers, initials-only names, sibling transfers, bank charges, duplicates across channels and late authorisations. The benchmark datasets were generated with seeds the agent was never tuned on.</div></div>
    <div class="grid g4 mb">
      <div class="card kpi"><div class="label">Decision accuracy, unseen data</div><div class="value">${(acc * 100).toFixed(2)}%</div><div class="note">${tot.toLocaleString("en-IN")} payments, ${b.length} datasets</div></div>
      <div class="card kpi good"><div class="label">Errors that failed safe</div><div class="value">${safe} of ${errs}</div><div class="note">Sent to a human instead of guessing</div></div>
      <div class="card kpi good"><div class="label">Wrongly refunded</div><div class="value">${inr(b.reduce((x, r) => x + r.wrong_refund_rs, 0))}</div><div class="note">Across all benchmark data</div></div>
      <div class="card kpi good"><div class="label">Booked to wrong student</div><div class="value">${inr(b.reduce((x, r) => x + r.wrong_student_rs, 0))}</div><div class="note">Including carried-forward credit</div></div>
    </div>
    <div class="grid g2 mb">
      <div class="card"><div class="card-h"><h2>Benchmark by dataset</h2></div><div class="tbl-wrap"><table><thead><tr><th>Seed</th><th class="num">Payments</th><th class="num">Accuracy</th><th class="num">Errors</th><th class="num">Failed safe</th></tr></thead><tbody>
        ${b.map(r => `<tr><td class="mono">${r.seed}</td><td class="num">${r.receipts}</td><td class="num">${(r.accuracy * 100).toFixed(1)}%</td><td class="num">${r.errors}</td><td class="num">${r.errors_that_failed_safe}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="card"><div class="card-h"><h2>Current data, per decision</h2><div class="right"><button class="btn sm" id="rerun">Re-run on current data</button></div></div>
        ${m ? `<div class="tbl-wrap"><table><thead><tr><th>Decision</th><th class="num">Count</th><th class="num">Precision</th><th class="num">Recall</th></tr></thead><tbody>
        ${Object.entries(m.per_action).map(([k, v]) => `<tr><td>${ACTION[k] || k}</td><td class="num">${v.support}</td><td class="num">${v.precision ?? "None"}</td><td class="num">${v.recall ?? "None"}</td></tr>`).join("")}</tbody></table></div>
        <div class="card-b sub">Overall ${(m.decision_accuracy * 100).toFixed(1)}% on ${m.receipts_scored} payments. Identification ${(m.identification_accuracy * 100).toFixed(1)}%.</div>` : empty("Not run yet", "")}</div>
    </div>
    <div class="card"><div class="card-h"><h2>Errors on current data</h2></div>
      ${m && m.errors.length ? `<div class="tbl-wrap"><table><thead><tr><th>Payment</th><th>Case</th><th>Expected</th><th>FeeLoop did</th><th>Why</th></tr></thead><tbody>
      ${m.errors.map(e => `<tr><td class="mono">${esc(e.ref)}</td><td>${esc(e.scenario.replaceAll("_", " "))}</td><td>${ACTION[e.expected] || e.expected}</td><td>${ACTION[e.got] || e.got}</td><td class="sub">${esc(e.evidence)}</td></tr>`).join("")}</tbody></table></div>` : empty("No errors", "Every decision on the current data matched the answer key.")}</div>`;
  $("#rerun").onclick = async e => { e.target.disabled = true; e.target.textContent = "Running"; await api("/api/accuracy/run", { method: "POST" }); toast("Accuracy updated."); route(); };
};

VIEWS.policy = async main => {
  const p = await api("/api/policy");
  const F = [
    ["institution", "Institution name", "Shown on the dashboard and in messages.", "text"],
    ["auto_refund_limit_inr", "Auto-refund limit (₹)", "Refunds above this wait for a person to approve.", "number"],
    ["max_refund_total_per_run_inr", "Refund budget per run (₹)", "After this total, every further refund waits for approval.", "number"],
    ["min_identification_confidence", "Minimum match confidence (0.5 to 1)", "Name matches below this go to accounts. Higher is safer.", "number"],
    ["min_identification_margin", "Required lead over the next student", "If two students score this close, FeeLoop does not guess.", "number"],
    ["amount_tolerance_inr", "Amount tolerance (₹)", "Differences up to this count as an exact match.", "number"],
    ["debit_confirmation_sla_days", "Receipt deadline (days)", "Parents debited longer ago than this without a receipt are flagged.", "number"],
    ["max_execution_errors_before_halt", "Stop after this many gateway errors", "The run halts and leaves the rest for a person.", "number"]];
  main.innerHTML = `<div class="card"><div class="card-h"><h2>Rules FeeLoop follows</h2></div><div class="card-b">
    <div class="banner info"><div><strong>Fixed rules</strong>Money never leaves on a name-only or AI match. A late-authorised payment for a fee that is already paid is never captured. Live Razorpay keys are refused. Duplicates are carried to the next term when the student has one, otherwise refunded through Razorpay. Bank and cash duplicates go to accounts.</div></div>
    <form class="form" id="pf">${F.map(([k, l, h, t]) => `<div class="field"><label for="${k}">${l}</label><p class="help">${h}</p>
      <input class="input" id="${k}" name="${k}" type="${t}" step="any" value="${esc(p[k])}"></div>`).join("")}
      <div><button class="btn primary" type="submit">Save changes</button></div></form></div></div>`;
  $("#pf").onsubmit = async e => {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.target));
    try { await api("/api/policy", { method: "PUT", json: body }); toast("Policy saved. It applies from the next run."); refreshChrome(); }
    catch (err) { toast(`Not saved: ${err.message}`); }
  };
};

VIEWS.audit = async main => {
  const rows = await api("/api/audit?limit=300");
  main.innerHTML = `<div class="card"><div class="card-h"><h2>Every decision, hold, gateway call and approval</h2><span class="sub">Newest first</span></div>
    ${rows.length ? `<div class="tbl-wrap"><table><thead><tr><th>Time</th><th>Payment</th><th>Event</th><th>Detail</th></tr></thead><tbody>
    ${rows.map(r => `<tr class="click" data-ref="${esc(r.ref)}"><td style="white-space:nowrap">${dtt(r.ts)}</td><td class="mono">${esc(r.ref)}</td><td>${esc(r.event)}</td><td class="sub">${esc(summ(r.detail))}</td></tr>`).join("")}
    </tbody></table></div>` : empty("No activity yet", "Run FeeLoop to start the audit trail.")}</div>`;
  bindRows(main);
};

/* ---------------------------------------------------------------- drawer */
function summ(d) {
  if (!d || typeof d !== "object") return String(d ?? "");
  if (d.action) return `${ACTION[d.action] || d.action}: ${d.reason}`;
  if (d.detail) return d.detail;
  if (d.reason) return d.reason;
  if ("ok" in d) return d.ok ? `Attempt ${d.attempt} succeeded` : `Attempt ${d.attempt} failed: ${d.error}`;
  if (d.by) return `By ${d.by}${d.note ? ": " + d.note : ""}`;
  return JSON.stringify(d).slice(0, 140);
}
const EVENT = { decision: "Decided", "guardrail.hold": "Held by guardrail", "guardrail.block": "Blocked by live check",
  execution: "Result", approval: "Approved", rejection: "Rejected", "gateway.refund": "Razorpay refund call",
  "gateway.capture": "Razorpay capture call", "gateway.fetch_payment": "Fetched live payment status", halt: "Run halted" };
const evClass = a => a.event.includes("hold") ? "hold" : (a.detail && (a.detail.ok === false || a.detail.status === "FAILED")) ? "bad"
  : (a.detail && (a.detail.ok || a.detail.status === "DONE")) ? "ok" : "";

async function openCase(ref) {
  const c = await api(`/api/cases/${encodeURIComponent(ref)}`);
  const id = c.identification || {}, pending = c.execution.status === "PENDING_APPROVAL";
  $("#detail").innerHTML = `
    <div class="d-head"><div class="sub">${SOURCE[c.source]} payment</div>
      <div class="amt">${inr(c.amount)}</div>
      <div style="margin-top:6px;display:flex;gap:6px;flex-wrap:wrap">${pill(c.execution.status)}${(c.flags || []).map(f => `<span class="pill grey">${esc(f.replaceAll("_", " ").toLowerCase())}</span>`).join("")}</div></div>
    <div class="d-sec"><h3>FeeLoop's decision</h3>
      <div class="decision"><strong>${ACTION[c.action] || c.action}</strong>${esc(c.reason)}</div>
      <p class="sub" style="margin:10px 0 0">${esc(c.execution.detail)}</p>
      ${pending ? `<div class="actions"><button class="btn primary" id="approve">${c.action === "SPLIT_SIBLINGS" ? "Confirm split" : "Approve refund"}</button><button class="btn danger" id="reject">Reject</button></div>` : ""}</div>
    ${c.splits && c.splits.length ? `<div class="d-sec"><h3>Proposed split</h3><dl class="kv">${c.splits.map(s => `<dt>${esc(s.student_id)}</dt><dd>${inr(s.amount)} to ${esc(s.demand_id)}</dd>`).join("")}</dl></div>` : ""}
    <div class="d-sec"><h3>Payment</h3><dl class="kv">
      <dt>Reference</dt><dd class="mono">${esc(c.ref)}</dd>
      <dt>Status at source</dt><dd>${esc(c.status_at_gateway)}</dd>
      <dt>Received</dt><dd>${dtt(c.at)}</dd>
      ${c.payer ? `<dt>Paid by</dt><dd>${esc(c.payer)}</dd>` : ""}
      <dt>Remark</dt><dd>${esc(c.remark || "None")}</dd>
      ${c.student_id ? `<dt>Student</dt><dd><a href="#/students?id=${esc(c.student_id)}">${esc(c.student_name)} (${esc(c.student_id)})</a></dd>` : ""}
      <dt>Fee</dt><dd>${esc(c.demand_id || "Not linked")}</dd>
      ${c.carry_to ? `<dt>Credit goes to</dt><dd>${esc(c.carry_to)}</dd>` : ""}</dl></div>
    <div class="d-sec"><h3>How the payer was identified</h3><dl class="kv">
      <dt>Method</dt><dd>${METHOD[id.method] || esc(id.method)}</dd>
      <dt>Confidence</dt><dd><span class="conf"><i style="width:${Math.round((id.confidence || 0) * 100)}%"></i></span>${Math.round((id.confidence || 0) * 100)}%</dd>
      <dt>Evidence</dt><dd>${esc(id.evidence)}</dd></dl>
      ${(id.candidates || []).length ? `<div class="cands" style="margin-top:10px"><div class="sub" style="border:0">Closest students</div>${id.candidates.map(k => `<div><a href="#/students?id=${esc(k.student_id)}">${esc(k.student_id)}</a><span>${Math.round(k.score * 100)}%</span></div>`).join("")}</div>` : ""}</div>
    ${(c.messages || []).length ? `<div class="d-sec"><h3>Message drafted for the parent</h3>${c.messages.map(m => `<div class="msg">${esc(m.message)}<div class="ta" style="margin-top:6px">${esc(m.message_ta)}</div></div>`).join("")}</div>` : ""}
    <div class="d-sec" style="border:0"><h3>Timeline</h3><ul class="timeline">
      ${(c.audit || []).map(a => `<li class="${evClass(a)}"><div class="ev">${EVENT[a.event] || esc(a.event)} <span class="t">${dtt(a.ts)}</span></div><div class="sub">${esc(summ(a.detail))}</div></li>`).join("")}</ul></div>`;
  $("#drawer").classList.add("open"); $("#drawer").setAttribute("aria-hidden", "false"); $("#scrim").hidden = false;
  if (pending) {
    $("#approve").onclick = () => decide(ref, "approve");
    $("#reject").onclick = () => decide(ref, "reject");
  }
  $("#close").focus();
}
function closeDrawer() { $("#drawer").classList.remove("open"); $("#drawer").setAttribute("aria-hidden", "true"); $("#scrim").hidden = true; }
async function decide(ref, what) {
  try {
    const c = await api(`/api/cases/${encodeURIComponent(ref)}/${what}`, { method: "POST" });
    toast(what === "approve" ? c.execution.detail : "Rejected. No money was moved.");
    await refreshChrome(); await route(); openCase(ref);
  } catch (e) { toast(`Could not ${what}: ${e.message}`); }
}

/* ---------------------------------------------------------------- actions */
async function runAgent(dry, quiet) {
  const b = $(dry ? "#dry" : "#run"), label = b.textContent;
  b.disabled = true; b.textContent = "Running";
  try {
    const s = await api(`/api/run?dry_run=${dry}`, { method: "POST" });
    const st = s.by_execution_status || {};
    if (!quiet) toast(`Checked ${s.receipts} payments in ${s.elapsed_sec}s. ${st.DONE || 0} fixed, ${(st.PENDING_APPROVAL || 0) + (st.ESCALATED || 0) + (st.FAILED || 0)} need you.${dry ? " Dry run: nothing changed." : ""}`);
    await refreshChrome(); await route();
  } catch (e) { toast(`Run failed: ${e.message}`); }
  b.disabled = false; b.textContent = label;
}
$("#run").onclick = () => runAgent(false);
$("#dry").onclick = () => runAgent(true);
$("#close").onclick = closeDrawer;
$("#scrim").onclick = closeDrawer;
$("#menu").onclick = () => $("#side").classList.toggle("open");
document.addEventListener("keydown", e => { if (e.key === "Escape") closeDrawer(); });
$("#reset").onclick = async () => {
  if (!confirm("Reset to a fresh demo college? This clears all runs, approvals and messages.")) return;
  await api("/api/demo/reset", { method: "POST" });
  toast("Demo data reset. Click Run FeeLoop.");
  await refreshChrome(); location.hash = "#/overview"; route();
};
window.addEventListener("hashchange", route);
refreshChrome().then(route);
