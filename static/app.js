const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const pct = v => Math.round(v * 100) + "%";
const money = v => "$" + Math.round(v).toLocaleString();

const YN = ["Yes", "No"];
const ADDONS = ["OnlineSecurity", "OnlineBackup", "DeviceProtection", "TechSupport", "StreamingTV", "StreamingMovies"];
const FIELDS = {
  Contract: ["Contract", ["Month-to-month", "One year", "Two year"]],
  InternetService: ["Internet service", ["DSL", "Fiber optic", "No"]],
  OnlineSecurity: ["Online security", YN], OnlineBackup: ["Online backup", YN],
  DeviceProtection: ["Device protection", YN], TechSupport: ["Tech support", YN],
  StreamingTV: ["Streaming TV", YN], StreamingMovies: ["Streaming movies", YN],
  PhoneService: ["Phone service", YN], MultipleLines: ["Multiple lines", YN],
  PaymentMethod: ["Payment method", ["Electronic check", "Mailed check", "Bank transfer (automatic)", "Credit card (automatic)"]],
  PaperlessBilling: ["Paperless billing", YN], SeniorCitizen: ["Senior citizen", [1, 0]],
  Partner: ["Partner", YN], Dependents: ["Dependents", YN],
};
const NAMES = { tenure: "Tenure", MonthlyCharges: "Monthly charges", ...Object.fromEntries(Object.entries(FIELDS).map(([k, v]) => [k, v[0]])) };

const base = { SeniorCitizen: 0, Partner: "No", Dependents: "No", tenure: 2, PhoneService: "Yes", MultipleLines: "No", InternetService: "Fiber optic", OnlineSecurity: "No", OnlineBackup: "No", DeviceProtection: "No", TechSupport: "No", StreamingTV: "Yes", StreamingMovies: "Yes", Contract: "Month-to-month", PaperlessBilling: "Yes", PaymentMethod: "Electronic check", MonthlyCharges: 95 };
const PRESETS = {
  risky: base,
  loyal: { ...base, tenure: 60, Partner: "Yes", Dependents: "Yes", Contract: "Two year", InternetService: "DSL", OnlineSecurity: "Yes", OnlineBackup: "Yes", TechSupport: "Yes", DeviceProtection: "Yes", PaymentMethod: "Credit card (automatic)", PaperlessBilling: "No", MonthlyCharges: 75 },
  basic: { ...base, tenure: 24, InternetService: "No", StreamingTV: "No", StreamingMovies: "No", Contract: "One year", PaymentMethod: "Mailed check", PaperlessBilling: "No", MonthlyCharges: 20 },
};
let state = { ...base }, timer, seq = 0;

async function api(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request failed (" + res.status + ")");
  return data;
}
const post = (url, body) => api(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// services that depend on phone or internet get the value the dataset uses
function payload() {
  const p = { ...state };
  if (p.InternetService === "No") ADDONS.forEach(k => p[k] = "No internet service");
  if (p.PhoneService === "No") p.MultipleLines = "No phone service";
  return p;
}

function buildForm() {
  for (const [key, [label, options]] of Object.entries(FIELDS)) {
    const group = el("div", "group"); group.append(el("span", "", label));
    const pills = el("div", "pills");
    options.forEach(v => {
      const b = el("button", "", key === "SeniorCitizen" ? (v ? "Yes" : "No") : v);
      b.type = "button"; b.dataset.key = key; b.dataset.value = v;
      b.onclick = () => { state[key] = v; changed(); };
      pills.append(b);
    });
    group.append(pills); $("#fields").append(group);
  }
  $$("input[type=range]").forEach(i => i.oninput = () => { state[i.name] = Number(i.value); changed(); });
}

function syncForm() {
  $$("input[type=range]").forEach(i => i.value = state[i.name]);
  $("#o-tenure").textContent = state.tenure + " months";
  $("#o-MonthlyCharges").textContent = "$" + state.MonthlyCharges.toFixed(2);
  $$(".pills button").forEach(b => {
    const k = b.dataset.key;
    const off = (state.InternetService === "No" && ADDONS.includes(k)) || (state.PhoneService === "No" && k === "MultipleLines");
    b.disabled = off;
    b.classList.toggle("active", !off && String(state[k]) === b.dataset.value);
  });
}

function changed() {
  syncForm();
  $("#advice").textContent = ""; $("#source").textContent = "";
  seq++;
  clearTimeout(timer); timer = setTimeout(predict, 200);
}

async function predict() {
  const mine = seq;
  try {
    const r = await post("/api/predict", payload());
    if (mine === seq) render(r);
  } catch (e) { $("#verdict").textContent = e.message; }
}

function render(r) {
  const color = `var(--${r.risk.toLowerCase()})`;
  $("#arc").style.strokeDasharray = `${r.probability * 100} 100`;
  $("#arc").style.stroke = color;
  $("#pct").textContent = pct(r.probability);
  $("#badge").textContent = r.risk + " risk"; $("#badge").className = "badge " + r.risk;
  $("#verdict").textContent = r.will_churn ? "Likely to leave. Act now." : "Likely to stay.";

  const max = Math.max(...r.drivers.map(d => Math.abs(d.impact)), 0.01);
  $("#drivers").replaceChildren(...r.drivers.map(d => {
    const value = d.feature === "SeniorCitizen" ? (d.value ? "Yes" : "No") : d.value;
    const sign = d.impact > 0 ? "+" : "−";
    return bar(`${NAMES[d.feature]}: ${value}`, Math.abs(d.impact) / max,
      sign + Math.abs(d.impact * 100).toFixed(1), d.impact > 0 ? "var(--high)" : "var(--low)");
  }));

  $("#actions").replaceChildren(...(r.actions.length ? r.actions.map(a => {
    const b = el("button", "action");
    b.append(el("span", "", a.label), el("b", "", `${pct(a.probability)} (−${Math.abs(a.delta * 100).toFixed(1)} pts)`));
    b.onclick = () => { Object.assign(state, a.change); changed(); };
    return b;
  }) : [el("p", "muted", "No tested change lowers this risk further.")]));
  drawCurve(r.curve);
}

function bar(label, fraction, value, color) {
  const row = el("div", "bar"), rail = el("div", "rail"), fill = el("i");
  fill.style.width = fraction * 100 + "%"; if (color) fill.style.background = color;
  rail.append(fill); row.append(el("span", "", label), rail, el("b", "", value));
  return row;
}

function drawCurve(points) {
  const x = t => 35 + t / 72 * 345, y = p => 140 - p * 130;
  const line = points.map((p, i) => (i ? "L" : "M") + x(p.tenure) + " " + y(p.probability)).join(" ");
  const grid = [0, .5, 1].map(v => `<line x1="35" x2="390" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="4" y="${y(v) + 3}">${v * 100}%</text>`).join("");
  const ticks = [0, 24, 48, 72].map(t => `<text x="${x(t) - 8}" y="158">${t}m</text>`).join("");
  const now = points.reduce((a, b) => Math.abs(b.tenure - state.tenure) < Math.abs(a.tenure - state.tenure) ? b : a);
  $("#curve").innerHTML = `${grid}${ticks}<path d="${line} L380 140 L35 140 Z" fill="var(--accent)" opacity=".15"/><path d="${line}" fill="none" stroke="var(--accent)" stroke-width="2.5"/><circle id="dot" cx="${x(now.tenure)}" cy="${y(now.probability)}" r="5" fill="var(--accent2)"/>`;
  $("#curve").onpointermove = e => {
    const box = $("#curve").getBoundingClientRect();
    const t = ((e.clientX - box.left) / box.width * 400 - 35) / 345 * 72;
    const p = points.reduce((a, b) => Math.abs(b.tenure - t) < Math.abs(a.tenure - t) ? b : a);
    $("#dot").setAttribute("cx", x(p.tenure)); $("#dot").setAttribute("cy", y(p.probability));
    $("#tip").textContent = `At ${p.tenure} months: ${pct(p.probability)} risk`;
  };
}

$("#ask").onclick = async () => {
  const button = $("#ask"), mine = seq;
  button.disabled = true; button.textContent = "Thinking…";
  try {
    const r = await post("/api/advice", payload());
    if (mine === seq) {
      $("#source").textContent = "Source: " + (r.source === "claude" ? "Claude" : r.source);
      $("#advice").textContent = r.text;
    }
  } catch (e) { $("#advice").textContent = e.message; }
  button.disabled = false; button.textContent = "Generate retention plan";
};

// ---------- batch ----------
let batchRows = [];
const stat = (value, label, cls) => { const s = el("div", "stat"); s.append(el("strong", cls, value), el("span", "", label)); return s; };

async function upload(file) {
  if (!file) return;
  $("#batch-status").textContent = "Scoring " + file.name + "…"; $("#batch-out").hidden = true;
  try {
    const r = await api("/api/batch", { method: "POST", headers: { "Content-Type": "text/csv" }, body: file });
    batchRows = r.rows;
    $("#batch-status").textContent = `Scored ${r.total.toLocaleString()} customers` + (r.skipped ? `, skipped ${r.skipped} invalid rows` : "");
    $("#stats").replaceChildren(stat(r.counts.High, "High risk", "High"), stat(r.counts.Medium, "Medium risk", "Medium"), stat(r.counts.Low, "Low risk", "Low"), stat(money(r.revenue_at_risk), "Monthly revenue at risk"));
    $("#batch-out").hidden = false; table();
  } catch (e) { $("#batch-status").textContent = e.message; }
}
const filtered = () => batchRows.filter(r => (!$("#filter").value || r.risk === $("#filter").value) && r.id.toLowerCase().includes($("#search").value.toLowerCase()));
function table() {
  const rows = filtered();
  $("#rows").replaceChildren(...rows.slice(0, 200).map(r => {
    const tr = el("tr");
    tr.append(el("td", "", r.id), el("td", r.risk, r.risk), el("td", "", pct(r.probability)), el("td", "", r.contract), el("td", "", r.tenure), el("td", "", "$" + r.monthly.toFixed(2)));
    return tr;
  }));
  $("#shown").textContent = `Showing ${Math.min(rows.length, 200)} of ${rows.length}. The download includes all of them.`;
}
$("#file").onchange = e => { upload(e.target.files[0]); e.target.value = ""; };
const drop = $("#drop");
drop.ondragover = e => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = e => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files[0]); };
$("#search").oninput = $("#filter").onchange = table;
$("#download").onclick = () => {
  // prefix formula-like IDs so spreadsheets treat them as text
  const safe = s => '"' + String(s).replace(/^[=+\-@]/, "'$&").replace(/"/g, '""') + '"';
  const csv = ["customerID,risk,probability,contract,tenure,monthly", ...filtered().map(r => [safe(r.id), r.risk, r.probability.toFixed(4), safe(r.contract), r.tenure, r.monthly].join(","))].join("\n");
  const a = el("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" })); a.download = "churn_scores.csv"; a.click();
  URL.revokeObjectURL(a.href);
};

// ---------- insights ----------
async function loadMeta() {
  const { metrics: m, insights: d } = await api("/api/meta");
  $("#kpis").replaceChildren(stat(d.customers.toLocaleString(), "Customers"), stat(pct(d.churn_rate), "Churn rate", "High"), stat(money(d.revenue_lost), "Monthly revenue of churned customers"));
  $("#segments").replaceChildren(...Object.entries(d.segments).map(([name, rows]) => {
    const card = el("div", "card"); card.append(el("h3", "", "Churn by " + (NAMES[name] || name).toLowerCase()));
    rows.forEach(r => card.append(bar(`${r.label} (${r.count.toLocaleString()})`, r.rate, pct(r.rate))));
    return card;
  }));
  $("#model-name").textContent = `${m.model}, tested on ${m.test_rows.toLocaleString()} customers it never saw`;
  $("#metrics").replaceChildren(stat(m.roc_auc.toFixed(3), "ROC AUC"), stat(pct(m.accuracy), "Accuracy"), stat(pct(m.precision), "Precision"), stat(pct(m.recall), "Recall"), stat(m.f1.toFixed(3), "F1 score"));
}

$$(".tab").forEach(t => t.onclick = () => {
  $$(".tab").forEach(x => x.classList.toggle("active", x === t));
  $$(".view").forEach(v => v.classList.toggle("active", v.id === t.dataset.tab));
});
$$("[data-preset]").forEach(b => b.onclick = () => { state = { ...PRESETS[b.dataset.preset] }; changed(); });
$("#theme").onclick = () => document.documentElement.dataset.theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";

buildForm(); syncForm(); predict(); loadMeta();
