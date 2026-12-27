/* Zippto Night Owl Dashboard — fully interactive, zero-backend-required */
const NIGHT = "#4F46E5", DAY = "#94A3B8", NEG = "#DC2626", POS = "#059669",
      WARN = "#D97706", INK = "#0F172A", MUTED = "#64748B", GRID = "#F1F5F9";

const charts = {};
let D = null;
let drillCity = null;
let activeTab = "overview";
const F = { city: "ALL", band: "ALL", weekFrom: 9, weekTo: 16, group: "ALL", marginMode: "headline" };

/* ---------- formatting helpers ---------- */
function fmtINR(v, compact) {
  const s = v < 0 ? "-" : "";
  const a = Math.abs(v);
  if (compact && a >= 1e6) return s + "Rs " + (a / 1e6).toFixed(2) + "M";
  if (compact && a >= 1e3) return s + "Rs " + (a / 1e3).toFixed(1) + "k";
  return s + "Rs " + Math.round(a).toLocaleString("en-IN");
}
const fmtSignedRs = (v) => (v < 0 ? "-Rs " : "Rs ") + Math.abs(v).toFixed(2);
const fmtN = (v) => Math.round(v).toLocaleString("en-IN");
const fmtPct = (v, d = 2) => v.toFixed(d) + "%";
const fmtP = (p) => p < 0.0001 ? p.toExponential(2) : p.toFixed(4);

function varMarginOf(r) {
  if (F.marginMode === "literal") return r.var_margin_literal;
  if (F.marginMode === "strict") return r.var_margin_strict;
  return r.var_margin;
}

function storePool(weekFrom, weekTo, city, band, group) {
  if (band === "day") return 0;
  // Store pool is a fixed cost; when viewing one experiment arm, scale transparently by 0.5 note or full when ALL
  // Standard rule: full pool for ALL users; half-user-share (exact user share) when sliced to free_delivery / control
  const weeks = Math.max(0, Math.min(16, weekTo) - Math.max(9, weekFrom) + 1);
  if (weeks === 0) return 0;
  let stores = 0;
  if (city && city !== "ALL") stores = D.meta.night_stores_by_city[city] || 0;
  else stores = Object.values(D.meta.night_stores_by_city).reduce((a, b) => a + b, 0);
  const fullPool = D.meta.night_store_cost_per_store_night * stores * 7 * weeks;
  if (group === "ALL") return fullPool;
  const grpUsers = D.experiment_meta.find(x => x.experiment_group === group)?.users || 0;
  const totUsers = D.experiment_meta.reduce((a, x) => a + x.users, 0);
  return totUsers ? fullPool * (grpUsers / totUsers) : fullPool;
}

function filteredWeekly(override = {}) {
  const city = override.city ?? F.city;
  const band = override.band ?? F.band;
  const wf = override.weekFrom ?? F.weekFrom;
  const wt = override.weekTo ?? F.weekTo;
  const grp = override.group ?? F.group;
  return D.weekly.filter(r => {
    if (r.week < wf || r.week > wt) return false;
    if (city !== "ALL" && r.city !== city) return false;
    if (band !== "ALL" && r.band !== band) return false;
    if (grp !== "ALL" && r.group !== grp) return false;
    return true;
  });
}

function sumRows(rows) {
  const acc = {
    orders: 0, gmv: 0, discount: 0, fee: 0, refund_amt: 0,
    on_time: 0, rider_cost: 0, packaging_cost: 0, var_margin: 0,
  };
  for (const r of rows) {
    acc.orders += r.orders;
    acc.gmv += r.gmv;
    acc.discount += r.discount;
    acc.fee += r.fee;
    acc.refund_amt += r.refund_amt;
    acc.on_time += r.on_time;
    acc.rider_cost += r.rider_cost;
    acc.packaging_cost += r.packaging_cost;
    acc.var_margin += varMarginOf(r);
  }
  return acc;
}

function lookupRepeat() {
  let period = null;
  if (F.weekFrom === 9 && F.weekTo === 16) period = "post";
  else if (F.weekFrom === 1 && F.weekTo === 16) period = "all";
  else if (F.weekFrom === 1 && F.weekTo === 8) period = "pre";
  if (!period) return null;
  const key = `${period}|${F.city}|${F.band}|${F.group}`;
  const pair = D.repeat_cube[key];
  if (!pair || !pair[0]) return null;
  return { customers: pair[0], repeat: pair[1], pct: (100 * pair[1]) / pair[0], period };
}

/* ---------- ECharts helper ---------- */
function mk(id) {
  const el = document.getElementById(id);
  if (!el) return null;
  if (charts[id]) charts[id].dispose();
  charts[id] = echarts.init(el);
  return charts[id];
}
const baseAxis = {
  axisLine: { lineStyle: { color: "#CBD5E1" } },
  axisTick: { show: false },
  axisLabel: { color: MUTED, fontSize: 11 },
};

/* ---------- Tabs ---------- */
function switchTab(name) {
  activeTab = name;
  document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + name));
  // Hide global filter bar on tab 2/3/4? Keep visible on Overview; dimmed note on others
  document.getElementById("filterBar").style.display = (name === "overview") ? "flex" : "none";
  setTimeout(() => {
    renderActiveTab();
    Object.values(charts).forEach(ch => ch && ch.resize());
  }, 30);
}

/* ---------- KPIs ---------- */
function renderKpis() {
  const s = sumRows(filteredWeekly());
  const pool = storePool(F.weekFrom, F.weekTo, F.city, F.band, F.group);
  const margin = s.orders ? (s.var_margin - pool) / s.orders : 0;
  const aov = s.orders ? s.gmv / s.orders : 0;
  const ontime = s.orders ? (100 * s.on_time) / s.orders : 0;
  const refundRate = s.gmv ? (100 * s.refund_amt) / s.gmv : 0;
  const rep = lookupRepeat();

  const set = (id, v) => { document.getElementById(id).textContent = v; };
  set("kOrders", fmtN(s.orders));
  set("kOrdersNote", `${F.city === "ALL" ? "All cities" : F.city} · W${F.weekFrom}–${F.weekTo}${F.group !== "ALL" ? " · " + F.group.replace("_", " ") : ""}`);
  set("kGmv", fmtINR(s.gmv - s.refund_amt, true));
  set("kGmvNote", `Refund rate ${refundRate.toFixed(2)}% (${fmtINR(s.refund_amt, true)})`);
  set("kAov", fmtINR(aov));
  set("kAovNote", F.band === "ALL" ? "Day + night blended" : `${F.band[0].toUpperCase() + F.band.slice(1)} orders`);

  const mEl = document.getElementById("kMargin");
  mEl.textContent = fmtSignedRs(margin);
  mEl.className = "value " + (margin < 0 ? "neg" : "pos");
  const modeLbl = { headline: "Refund reversal", literal: "No reversal", strict: "Strict cash" }[F.marginMode];
  set("kMarginNote", F.band === "day" ? `${modeLbl} (no store cost)` : `${modeLbl} · pool ${fmtINR(pool, true)}`);

  set("kOntime", fmtPct(ontime));
  set("kOntimeNote", `${fmtN(s.on_time)} of ${fmtN(s.orders)} orders`);

  const rEl = document.getElementById("kRepeat");
  if (rep) {
    rEl.textContent = fmtPct(rep.pct);
    set("kRepeatNote", `${fmtN(rep.repeat)} / ${fmtN(rep.customers)} buyers`);
  } else {
    rEl.textContent = "Preset req.";
    set("kRepeatNote", "Use W9–16, W1–16 or W1–8");
  }

  document.getElementById("scopeLabel").textContent =
    `Scope: ${F.city === "ALL" ? "All Cities" : F.city} · ${F.band === "ALL" ? "Day + Night" : F.band} · W${F.weekFrom}–W${F.weekTo} · ${F.group === "ALL" ? "All Users" : F.group}`;
}

/* ---------- TAB 1 CHARTS ---------- */
function renderWeekly() {
  const weeks = D.meta.weeks.filter(w => w >= F.weekFrom && w <= F.weekTo);
  const byWeekDay = {}, byWeekNight = {};
  filteredWeekly({ band: F.band }).forEach(r => {
    if (r.band === "night") byWeekNight[r.week] = (byWeekNight[r.week] || 0) + r.orders;
    else byWeekDay[r.week] = (byWeekDay[r.week] || 0) + r.orders;
  });
  const series = [];
  if (F.band !== "night") series.push({ name: "Day", type: "bar", stack: "o", data: weeks.map(w => byWeekDay[w] || 0), itemStyle: { color: DAY }, barMaxWidth: 28 });
  if (F.band !== "day") series.push({ name: "Night", type: "bar", stack: "o", data: weeks.map(w => byWeekNight[w] || 0), itemStyle: { color: NIGHT }, barMaxWidth: 28 });
  const c = mk("cWeekly");
  c.setOption({
    grid: { left: 56, right: 20, top: 32, bottom: 30 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 } },
    xAxis: { type: "category", data: weeks.map(w => "W" + w), ...baseAxis },
    yAxis: { type: "value", name: "orders", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
    series,
  });
  c.on("click", p => {
    if (p.componentType === "series") {
      F.weekFrom = F.weekTo = weeks[p.dataIndex];
      syncWeekSelects();
      renderOverview();
    }
  });
}

function renderGmv() {
  const rows = filteredWeekly({ city: "ALL" });
  const items = D.meta.cities.map(city => {
    const s = sumRows(rows.filter(r => r.city === city));
    return { city, val: Math.round(s.gmv - s.refund_amt) };
  }).sort((a, b) => b.val - a.val);

  const c = mk("cGmv");
  c.setOption({
    grid: { left: 62, right: 24, top: 28, bottom: 28 },
    tooltip: { formatter: p => `${p.name}<br>Net GMV: <b>${fmtINR(p.value)}</b>` },
    xAxis: { type: "category", data: items.map(i => i.city), ...baseAxis },
    yAxis: { type: "value", axisLabel: { ...baseAxis.axisLabel, formatter: v => (v / 1e6).toFixed(0) + "M" }, splitLine: { lineStyle: { color: GRID } } },
    series: [{
      type: "bar", barMaxWidth: 38,
      data: items.map((i, idx) => ({
        value: i.val,
        itemStyle: { color: F.city === i.city ? NIGHT : (idx === 0 && F.city === "ALL" ? NIGHT : "#CBD5E1"), borderRadius: [4, 4, 0, 0] },
      })),
      label: { show: true, position: "top", formatter: p => fmtINR(p.value, true), color: INK, fontSize: 11, fontWeight: 600 },
    }],
  });
  c.on("click", p => openDrill(items[p.dataIndex].city));
}

function renderMarginCity() {
  const cities = D.meta.cities;
  const dayM = cities.map(city => {
    const s = sumRows(filteredWeekly({ city, band: "day" }));
    return s.orders ? +(s.var_margin / s.orders).toFixed(2) : 0;
  });
  const nightM = cities.map(city => {
    const s = sumRows(filteredWeekly({ city, band: "night" }));
    const pool = storePool(F.weekFrom, F.weekTo, city, "night", F.group);
    return s.orders ? +((s.var_margin - pool) / s.orders).toFixed(2) : null;
  });

  const series = [];
  if (F.band !== "night") {
    series.push({
      name: "Day / order", type: "bar", barMaxWidth: 26, color: DAY,
      data: dayM.map(v => ({ value: v, itemStyle: { color: DAY, borderRadius: [4, 4, 0, 0] } })),
      label: { show: true, position: "top", fontSize: 10.5, color: MUTED, formatter: p => p.value.toFixed(1) },
    });
  }
  if (F.band !== "day") {
    series.push({
      name: "Night / order", type: "bar", barMaxWidth: 26, color: NEG,
      data: nightM.map(v => v === null ? null : ({
        value: v,
        itemStyle: { color: v < 0 ? NEG : POS, borderRadius: v < 0 ? [0, 0, 4, 4] : [4, 4, 0, 0] },
      })),
      label: {
        show: true, fontSize: 10.5, fontWeight: 600,
        position: "outside",
        formatter: p => p.value === null ? "" : (p.value < 0 ? p.value.toFixed(1) : "+" + p.value.toFixed(1)),
      },
    });
  }

  const c = mk("cMargin");
  c.setOption({
    grid: { left: 50, right: 20, top: 32, bottom: 28 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, valueFormatter: v => v == null ? "n/a" : fmtSignedRs(v) },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 } },
    xAxis: { type: "category", data: cities, ...baseAxis },
    yAxis: { type: "value", name: "Rs/order", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
    series,
  });
  c.on("click", p => openDrill(cities[p.dataIndex]));
}

function renderWaterfall() {
  const mode = document.getElementById("fWfBand").value;
  const band = mode === "active" ? F.band : mode;
  const wf = mode === "active" ? F.weekFrom : 9;
  const wt = mode === "active" ? F.weekTo : 16;
  const rows = filteredWeekly({ band, weekFrom: wf, weekTo: wt });
  const s = sumRows(rows);
  if (!s.orders) {
    mk("cWaterfall").setOption({ title: { text: "No orders in selected slice", left: "center", top: "center", textStyle: { color: MUTED, fontSize: 13 } } });
    return;
  }
  const pool = band === "day" ? 0 : storePool(wf, wt, F.city, band, F.group);
  const GM = D.meta.gross_margin_on_goods;
  const goodsGross = (GM * s.gmv) / s.orders;
  const discImpact = -(GM * s.discount) / s.orders;
  const refImpact = F.marginMode === "headline" ? -(GM * s.refund_amt) / s.orders : (F.marginMode === "strict" ? -s.refund_amt / s.orders : 0);
  const fee = s.fee / s.orders;
  const rider = -s.rider_cost / s.orders;
  const pack = -s.packaging_cost / s.orders;
  const store = -pool / s.orders;
  const finalCm = goodsGross + discImpact + refImpact + fee + rider + pack + store;

  const steps = [
    { name: "22% GMV", val: goodsGross, isTotal: false },
    { name: "Discounts", val: discImpact, isTotal: false },
    { name: "Refunds", val: refImpact, isTotal: false },
    { name: "Deliv. Fee", val: fee, isTotal: false },
    { name: "Rider", val: rider, isTotal: false },
    { name: "Packaging", val: pack, isTotal: false },
    { name: "Night Store", val: store, isTotal: false },
    { name: "CM / Order", val: finalCm, isTotal: true },
  ];

  const base = [], barData = [];
  let running = 0;
  steps.forEach(st => {
    if (st.isTotal) {
      base.push(st.val >= 0 ? 0 : st.val);
      barData.push({ value: Math.abs(st.val), raw: st.val, itemStyle: { color: st.val >= 0 ? POS : NEG, borderRadius: 3 } });
    } else {
      const next = running + st.val;
      base.push(Math.min(running, next));
      barData.push({ value: Math.abs(st.val), raw: st.val, itemStyle: { color: st.val >= 0 ? "#10B981" : "#F87171", borderRadius: 3 } });
      running = next;
    }
  });

  document.getElementById("wfHint").textContent =
    `${band === "ALL" ? "Blended" : band[0].toUpperCase() + band.slice(1)} (W${wf}–${wt}, AOV ${fmtINR(s.gmv / s.orders)}) → ${fmtSignedRs(finalCm)}/order [${F.marginMode}]`;

  const c = mk("cWaterfall");
  c.setOption({
    grid: { left: 48, right: 16, top: 28, bottom: 38 },
    tooltip: {
      trigger: "axis", axisPointer: { type: "shadow" },
      formatter: ps => {
        const p = ps[1];
        return `<b>${p.name}</b>: ${fmtSignedRs(p.data.raw)}`;
      },
    },
    xAxis: { type: "category", data: steps.map(x => x.name), ...baseAxis, axisLabel: { ...baseAxis.axisLabel, interval: 0, rotate: 18 } },
    yAxis: { type: "value", name: "Rs/order", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
    series: [
      { type: "bar", stack: "w", silent: true, itemStyle: { color: "transparent" }, data: base },
      {
        type: "bar", stack: "w", barMaxWidth: 34, data: barData,
        label: {
          show: true, position: "top", fontSize: 10, fontWeight: 600, color: INK,
          formatter: p => { const r = p.data.raw; return (r >= 0 ? "+" : "") + r.toFixed(1); },
        },
      },
    ],
  });
}

function renderHourly() {
  const byH = Array.from({ length: 24 }, (_, h) => ({ h, orders: 0, vm: 0 }));
  D.hourly_cube.forEach(r => {
    if (F.city !== "ALL" && r.city !== F.city) return;
    if (F.band !== "ALL" && r.band !== F.band) return;
    if (F.group !== "ALL" && r.group !== F.group) return;
    byH[r.hour].orders += r.orders;
    byH[r.hour].vm += varMarginOf(r);
  });

  const c = mk("cHourly");
  c.setOption({
    grid: { left: 50, right: 50, top: 44, bottom: 28 },
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 } },
    xAxis: { type: "category", data: byH.map(x => String(x.h).padStart(2, "0")), ...baseAxis },
    yAxis: [
      { type: "value", name: "orders", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
      { type: "value", name: "margin Rs", nameTextStyle: { color: MUTED }, splitLine: { show: false }, axisLabel: baseAxis.axisLabel },
    ],
    series: [
      {
        name: "Orders", type: "bar", barMaxWidth: 14, color: NIGHT,
        data: byH.map(x => ({ value: x.orders, itemStyle: { color: x.h < 4 ? NIGHT : DAY, borderRadius: [2, 2, 0, 0] } })),
      },
      {
        name: "Var. margin/ord", type: "line", yAxisIndex: 1, connectNulls: false,
        data: byH.map(x => x.orders ? +(x.vm / x.orders).toFixed(1) : null),
        itemStyle: { color: INK }, lineStyle: { width: 2 }, symbolSize: 4,
      },
    ],
  });
}

function renderUnitEconTable() {
  const rows = [];
  D.meta.cities.forEach(city => {
    ["night", "day"].forEach(band => {
      const s = sumRows(filteredWeekly({ city, band, weekFrom: 9, weekTo: 16 }));
      const pool = band === "night" ? storePool(9, 16, city, "night", F.group) : 0;
      const vmPo = s.orders ? s.var_margin / s.orders : 0;
      const scPo = s.orders ? pool / s.orders : 0;
      const cmPo = s.orders ? (s.var_margin - pool) / s.orders : 0;
      rows.push({
        city, band, orders: s.orders, aov: s.orders ? s.gmv / s.orders : 0,
        ontime: s.orders ? 100 * s.on_time / s.orders : 0,
        refundPct: s.gmv ? 100 * s.refund_amt / s.gmv : 0,
        vmPo, scPo, cmPo, totalCm: s.var_margin - pool,
      });
    });
  });

  // Sort night first ascending margin, then day
  rows.sort((a, b) => (a.band === b.band ? a.cmPo - b.cmPo : (a.band === "night" ? -1 : 1)));

  let html = `<thead><tr>
    <th>City</th><th>Band</th><th class="num">Orders</th><th class="num">AOV</th>
    <th class="num">On-time %</th><th class="num">Refund %</th>
    <th class="num">Var. Margin / Ord</th><th class="num">Store Cost / Ord</th>
    <th class="num">CM / Order</th><th class="num">Total CM</th>
  </tr></thead><tbody>`;
  rows.forEach(r => {
    const badge = r.band === "night" ? '<span class="badge info">Night</span>' : '<span class="badge">Day</span>';
    html += `<tr style="cursor:pointer" onclick="openDrill('${r.city}')">
      <td><strong>${r.city}</strong></td><td>${badge}</td>
      <td class="num">${fmtN(r.orders)}</td>
      <td class="num">${fmtINR(r.aov)}</td>
      <td class="num">${r.ontime.toFixed(1)}%</td>
      <td class="num">${r.refundPct.toFixed(2)}%</td>
      <td class="num">${fmtSignedRs(r.vmPo)}</td>
      <td class="num">${r.scPo ? fmtSignedRs(-r.scPo) : "—"}</td>
      <td class="num ${r.cmPo < 0 ? "neg" : "pos"}">${fmtSignedRs(r.cmPo)}</td>
      <td class="num ${r.totalCm < 0 ? "neg" : "pos"}">${fmtINR(r.totalCm, true)}</td>
    </tr>`;
  });
  html += "</tbody>";
  document.getElementById("unitEconTable").innerHTML = html;
}

/* ---------- CITY DRILL-DOWN ---------- */
function openDrill(city) {
  drillCity = city;
  document.getElementById("drillCard").style.display = "block";
  document.getElementById("drillTitle").textContent = `${city} — weekly trend & store-level breakdown (${F.group === "ALL" ? "all users" : F.group})`;
  const weeks = D.meta.weeks;
  const day = weeks.map(w => sumRows(filteredWeekly({ city, band: "day", weekFrom: w, weekTo: w })).orders);
  const night = weeks.map(w => sumRows(filteredWeekly({ city, band: "night", weekFrom: w, weekTo: w })).orders);
  const marg = weeks.map(w => {
    const s = sumRows(filteredWeekly({ city, band: "ALL", weekFrom: w, weekTo: w }));
    if (!s.orders) return null;
    const pool = w >= 9 ? storePool(w, w, city, "night", F.group) : 0;
    return +((s.var_margin - pool) / s.orders).toFixed(1);
  });

  const c = mk("cDrill");
  c.setOption({
    grid: { left: 52, right: 56, top: 32, bottom: 26 },
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 } },
    xAxis: { type: "category", data: weeks.map(w => "W" + w), ...baseAxis },
    yAxis: [
      { type: "value", name: "orders", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
      { type: "value", name: "CM Rs/ord", nameTextStyle: { color: MUTED }, splitLine: { show: false }, axisLabel: baseAxis.axisLabel },
    ],
    series: [
      { name: "Day", type: "bar", stack: "o", data: day, itemStyle: { color: DAY }, barMaxWidth: 22 },
      { name: "Night", type: "bar", stack: "o", data: night, itemStyle: { color: NIGHT }, barMaxWidth: 22 },
      { name: "Blended CM/order", type: "line", yAxisIndex: 1, data: marg, itemStyle: { color: INK }, lineStyle: { width: 2 }, symbolSize: 4 },
    ],
  });

  // Store-level table (post-launch)
  const stores = D.store_summary
    .filter(s => s.city === city && (F.band === "ALL" || s.band === F.band))
    .sort((a, b) => (a.band === b.band ? a.store_id.localeCompare(b.store_id) : (a.band === "night" ? -1 : 1)));
  let html = `<thead><tr>
    <th>Store ID</th><th>Night Enabled</th><th>Band</th><th class="num">Orders</th>
    <th class="num">GMV</th><th class="num">On-time %</th><th class="num">Refund %</th>
    <th class="num">Store Pool</th><th class="num">CM / Order</th>
  </tr></thead><tbody>`;
  stores.forEach(st => {
    const vm = varMarginOf(st);
    const cmPo = st.orders ? (vm - st.store_cost) / st.orders : 0;
    html += `<tr>
      <td><code class="sql">${st.store_id}</code></td>
      <td>${st.night_enabled ? '<span class="badge info">Yes</span>' : "No"}</td>
      <td>${st.band}</td>
      <td class="num">${fmtN(st.orders)}</td>
      <td class="num">${fmtINR(st.gmv, true)}</td>
      <td class="num">${(100 * st.on_time / st.orders).toFixed(1)}%</td>
      <td class="num">${(100 * st.refund_amt / st.gmv).toFixed(2)}%</td>
      <td class="num">${st.store_cost ? fmtINR(st.store_cost) : "—"}</td>
      <td class="num ${cmPo < 0 ? "neg" : "pos"}">${fmtSignedRs(cmPo)}</td>
    </tr>`;
  });
  html += "</tbody>";
  document.getElementById("drillStoreTable").innerHTML = html;
  document.getElementById("drillCard").scrollIntoView({ behavior: "smooth", block: "nearest" });
}
function closeDrill() { drillCity = null; document.getElementById("drillCard").style.display = "none"; }

/* ---------- TAB 2: EXPERIMENT CHARTS ---------- */
function renderExpTab() {
  // 1. Novelty decay with 95% CI band
  const nov = D.experiment_stats.novelty_by_week;
  const wks = nov.map(r => "W" + r.week);
  const lo = nov.map(r => r.lift_ci_lo);
  const bandW = nov.map(r => +(r.lift_ci_hi - r.lift_ci_lo).toFixed(2));
  const cNov = mk("cExpNovelty");
  cNov.setOption({
    grid: { left: 50, right: 24, top: 32, bottom: 30 },
    tooltip: {
      trigger: "axis",
      formatter: ps => {
        const idx = ps[0].dataIndex;
        const r = nov[idx];
        return `<b>Week ${r.week}</b><br>Lift: <b>${r.lift_pct > 0 ? "+" : ""}${r.lift_pct.toFixed(1)}%</b><br>95% CI: [${r.lift_ci_lo.toFixed(1)}%, ${r.lift_ci_hi.toFixed(1)}%]<br>p = ${fmtP(r.p)}`;
      },
    },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 }, data: ["Lift %", "95% CI band"] },
    xAxis: { type: "category", data: wks, ...baseAxis },
    yAxis: { type: "value", name: "lift %", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
    series: [
      { name: "CI base", type: "line", stack: "ci", data: lo, lineStyle: { opacity: 0 }, symbol: "none", silent: true },
      { name: "95% CI band", type: "line", stack: "ci", data: bandW, lineStyle: { opacity: 0 }, symbol: "none", areaStyle: { color: "rgba(79,70,229,0.16)" }, silent: true },
      {
        name: "Lift %", type: "line", data: nov.map(r => r.lift_pct),
        itemStyle: { color: NIGHT }, lineStyle: { width: 2.5 }, symbolSize: 7,
        label: { show: true, position: "top", fontSize: 10.5, fontWeight: 600, color: INK, formatter: p => { const v = Math.abs(p.value) < 0.05 ? 0 : p.value; return (v > 0 ? "+" : "") + v.toFixed(1) + "%"; } },
        markLine: { silent: true, symbol: "none", data: [{ yAxis: 0 }], lineStyle: { color: NEG, type: "dashed", width: 1.5 }, label: { show: false } },
      },
    ],
  });

  // 2. Forest plot with REAL 95% CI whiskers
  const eff = D.experiment_stats.effects;
  const items = [
    { name: "Var. margin / user", est: eff.night_var_margin_per_user.rel_lift * 100, lo: eff.night_var_margin_per_user.rel_lift_ci95[0] * 100, hi: eff.night_var_margin_per_user.rel_lift_ci95[1] * 100, p: eff.night_var_margin_per_user.p },
    { name: "Night AOV", est: eff.night_aov.rel_lift * 100, lo: eff.night_aov.rel_lift_ci95[0] * 100, hi: eff.night_aov.rel_lift_ci95[1] * 100, p: eff.night_aov.p },
    { name: "Day orders/user (placebo)", est: eff.day_orders_per_user.rel_lift * 100, lo: eff.day_orders_per_user.rel_lift_ci95[0] * 100, hi: eff.day_orders_per_user.rel_lift_ci95[1] * 100, p: eff.day_orders_per_user.p },
    { name: "Night conversion", est: eff.night_conversion.rel_lift * 100, lo: eff.night_conversion.rel_lift_ci95[0] * 100, hi: eff.night_conversion.rel_lift_ci95[1] * 100, p: eff.night_conversion.p },
    { name: "Night repeat 2+ / user", est: eff.night_repeat_per_user.rel_lift * 100, lo: eff.night_repeat_per_user.rel_lift_ci95[0] * 100, hi: eff.night_repeat_per_user.rel_lift_ci95[1] * 100, p: eff.night_repeat_per_user.p },
    { name: "Night orders / user", est: eff.night_orders_per_user.rel_lift * 100, lo: eff.night_orders_per_user.rel_lift_ci95[0] * 100, hi: eff.night_orders_per_user.rel_lift_ci95[1] * 100, p: eff.night_orders_per_user.p },
  ];

  const cFor = mk("cExpForest");
  cFor.setOption({
    grid: { left: 160, right: 34, top: 20, bottom: 32 },
    tooltip: {
      formatter: p => {
        const it = items[p.dataIndex];
        return `<b>${it.name}</b><br>Lift: <b>${it.est >= 0 ? "+" : ""}${it.est.toFixed(2)}%</b><br>95% CI: [${it.lo.toFixed(2)}%, ${it.hi.toFixed(2)}%]<br>p = ${fmtP(it.p)}`;
      },
    },
    xAxis: { type: "value", name: "lift vs control (%)", nameLocation: "middle", nameGap: 20, nameTextStyle: { color: MUTED, fontSize: 11 }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel, min: -42, max: 24 },
    yAxis: { type: "category", data: items.map(i => i.name), axisLabel: { color: INK, fontSize: 11 }, axisTick: { show: false }, axisLine: { lineStyle: { color: "#CBD5E1" } } },
    series: [
      {
        type: "custom",
        renderItem: (params, api) => {
          const y = api.coord([0, api.value(0)])[1];
          const xLo = api.coord([api.value(1), api.value(0)])[0];
          const xHi = api.coord([api.value(2), api.value(0)])[0];
          const xEst = api.coord([api.value(3), api.value(0)])[0];
          const it = items[api.value(0)];
          const color = it.p < 0.05 ? (it.est >= 0 ? POS : NEG) : "#64748B";
          return {
            type: "group",
            children: [
              { type: "line", shape: { x1: xLo, y1: y, x2: xHi, y2: y }, style: { stroke: color, lineWidth: 2.5 } },
              { type: "line", shape: { x1: xLo, y1: y - 5, x2: xLo, y2: y + 5 }, style: { stroke: color, lineWidth: 2 } },
              { type: "line", shape: { x1: xHi, y1: y - 5, x2: xHi, y2: y + 5 }, style: { stroke: color, lineWidth: 2 } },
              { type: "circle", shape: { cx: xEst, cy: y, r: 5.5 }, style: { fill: color, stroke: "#fff", lineWidth: 1.5 } },
            ],
          };
        },
        data: items.map((it, i) => [i, it.lo, it.hi, it.est]),
        markLine: { silent: true, symbol: "none", data: [{ xAxis: 0 }], lineStyle: { color: "#94A3B8", type: "dashed" }, label: { show: false } },
      },
    ],
  });

  // 3. Weekly orders / user lines
  const cExp = mk("cExp");
  cExp.setOption({
    grid: { left: 54, right: 20, top: 32, bottom: 28 },
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 } },
    xAxis: { type: "category", data: wks, ...baseAxis },
    yAxis: { type: "value", name: "orders/user", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel, min: 0.06 },
    series: [
      { name: "Free delivery", type: "line", data: nov.map(r => +r.free.toFixed(4)), itemStyle: { color: NIGHT }, lineStyle: { width: 2.5 }, symbolSize: 6 },
      { name: "Control", type: "line", data: nov.map(r => +r.control.toFixed(4)), itemStyle: { color: DAY }, lineStyle: { width: 2, type: "dashed" }, symbolSize: 6 },
    ],
  });

  // 4. Lift by city
  const bc = D.experiment_stats.by_city;
  const cCity = mk("cExpCity");
  cCity.setOption({
    grid: { left: 48, right: 20, top: 30, bottom: 28 },
    tooltip: {
      formatter: p => {
        const r = bc[p.dataIndex];
        return `<b>${r.city}</b><br>Lift: <b>+${r.lift_pct}%</b> [${r.lift_ci_lo}%, ${r.lift_ci_hi}%]<br>p = ${fmtP(r.p)}<br>Var. margin diff/user: ${fmtSignedRs(r.var_margin_diff_pu)}`;
      },
    },
    xAxis: { type: "category", data: bc.map(r => r.city), ...baseAxis },
    yAxis: { type: "value", name: "lift %", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
    series: [{
      type: "bar", barMaxWidth: 38,
      data: bc.map(r => ({ value: r.lift_pct, itemStyle: { color: r.p < 0.05 ? NIGHT : DAY, borderRadius: [4, 4, 0, 0] } })),
      label: { show: true, position: "top", fontSize: 11, fontWeight: 600, formatter: p => `+${p.value.toFixed(1)}%` },
    }],
  });

  // Randomisation balance table
  const rd = D.experiment_stats.randomisation;
  const adj = D.experiment_stats.adjusted;
  document.getElementById("expBalanceTable").innerHTML = `<thead><tr>
    <th>Check</th><th>Free Delivery</th><th>Control</th><th class="num">Stat</th><th class="num">p-value</th><th>Status</th>
  </tr></thead><tbody>
    <tr><td><strong>Sample Ratio (SRM)</strong></td><td>21,098 users</td><td>20,902 users</td><td class="num">&chi;&sup2; = ${rd.srm_chi2}</td><td class="num">${rd.srm_p}</td><td><span class="badge pos">PASS</span></td></tr>
    <tr><td>City distribution</td><td>Balanced across 4</td><td>Balanced across 4</td><td class="num">&chi;&sup2; = ${rd.city_chi2}</td><td class="num">${rd.city_p}</td><td><span class="badge pos">PASS</span></td></tr>
    <tr><td>Pre-launch orders / user</td><td>${rd.pre_orders.free}</td><td>${rd.pre_orders.control}</td><td class="num">t = ${rd.pre_orders.t}</td><td class="num">${rd.pre_orders.p}</td><td><span class="badge pos">PASS</span></td></tr>
    <tr><td>Pre-launch GMV / user</td><td>Rs ${rd.pre_gmv.free}</td><td>Rs ${rd.pre_gmv.control}</td><td class="num">t = ${rd.pre_gmv.t}</td><td class="num">${rd.pre_gmv.p}</td><td><span class="badge pos">PASS</span></td></tr>
    <tr><td>Pre-launch active %</td><td>${rd.pre_active.free_pct}%</td><td>${rd.pre_active.control_pct}%</td><td class="num">z = ${rd.pre_active.z}</td><td class="num">${rd.pre_active.p}</td><td><span class="badge warn">WATCH</span></td></tr>
    <tr><td>Signup date balance</td><td colspan="2">Free arm ~${rd.signup_date_days_diff.diff_days} days newer</td><td class="num">t = ${rd.signup_date_days_diff.t}</td><td class="num">${rd.signup_date_days_diff.p}</td><td><span class="badge warn">ADJUSTED</span></td></tr>
    <tr><td>Fee compliance (night / day)</td><td>100% Rs 0 night</td><td>100% Rs 25 night</td><td class="num">${rd.fee_compliance.day_fee15_pct}% day Rs 15</td><td class="num">—</td><td><span class="badge pos">CLEAN</span></td></tr>
    <tr><td><strong>OLS Adjusted Effect</strong></td><td colspan="2">${adj.note}</td><td class="num">+${adj.effect_per_user.toFixed(4)} / user</td><td class="num">${fmtP(adj.p)}</td><td><span class="badge info">ROBUST</span></td></tr>
  </tbody>`;

  // Effects table
  const rows = [
    ["Night orders / assigned user", eff.night_orders_per_user.free_mean.toFixed(4), eff.night_orders_per_user.control_mean.toFixed(4), `${(eff.night_orders_per_user.rel_lift*100).toFixed(2)}%`, `[${(eff.night_orders_per_user.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.night_orders_per_user.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.night_orders_per_user.p)],
    ["Night conversion (1+ order)", `${(eff.night_conversion.free_rate*100).toFixed(2)}%`, `${(eff.night_conversion.control_rate*100).toFixed(2)}%`, `+${(eff.night_conversion.rel_lift*100).toFixed(2)}%`, `[${(eff.night_conversion.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.night_conversion.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.night_conversion.p)],
    ["Night repeat 2+ (per assigned user)", `${(eff.night_repeat_per_user.free_rate*100).toFixed(2)}%`, `${(eff.night_repeat_per_user.control_rate*100).toFixed(2)}%`, `+${(eff.night_repeat_per_user.rel_lift*100).toFixed(2)}%`, `[${(eff.night_repeat_per_user.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.night_repeat_per_user.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.night_repeat_per_user.p)],
    ["Night AOV (Rs)", fmtINR(eff.night_aov.free_mean), fmtINR(eff.night_aov.control_mean), `+${(eff.night_aov.rel_lift*100).toFixed(2)}%`, `[${(eff.night_aov.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.night_aov.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.night_aov.p)],
    ["Day orders / user (placebo)", eff.day_orders_per_user.free_mean.toFixed(4), eff.day_orders_per_user.control_mean.toFixed(4), `+${(eff.day_orders_per_user.rel_lift*100).toFixed(2)}%`, `[${(eff.day_orders_per_user.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.day_orders_per_user.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.day_orders_per_user.p)],
    ["Night var. margin / order (Rs)", fmtSignedRs(eff.night_var_margin_per_order.free_mean), fmtSignedRs(eff.night_var_margin_per_order.control_mean), `${(eff.night_var_margin_per_order.rel_lift*100).toFixed(2)}%`, `[${(eff.night_var_margin_per_order.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.night_var_margin_per_order.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.night_var_margin_per_order.p)],
    ["Night var. margin / user (Rs)", fmtSignedRs(eff.night_var_margin_per_user.free_mean), fmtSignedRs(eff.night_var_margin_per_user.control_mean), `${(eff.night_var_margin_per_user.rel_lift*100).toFixed(2)}%`, `[${(eff.night_var_margin_per_user.rel_lift_ci95[0]*100).toFixed(1)}%, ${(eff.night_var_margin_per_user.rel_lift_ci95[1]*100).toFixed(1)}%]`, fmtP(eff.night_var_margin_per_user.p)],
  ];
  document.getElementById("expEffectsTable").innerHTML = `<thead><tr>
    <th>Metric (since launch)</th><th class="num">Free Delivery</th><th class="num">Control</th>
    <th class="num">Rel. Lift</th><th class="num">95% CI</th><th class="num">p-value</th>
  </tr></thead><tbody>${rows.map(r => `<tr>
    <td><strong>${r[0]}</strong></td><td class="num">${r[1]}</td><td class="num">${r[2]}</td>
    <td class="num ${r[3].startsWith("-") ? "neg" : "pos"}">${r[3]}</td><td class="num">${r[4]}</td><td class="num">${r[5]}</td>
  </tr>`).join("")}</tbody>`;
}

/* ---------- TAB 3: QUESTIONS & DQ ---------- */
function renderQuestionsTable() {
  const q = (document.getElementById("qSearch")?.value || "").toLowerCase();
  const rows = D.questions.filter(r => !q || (r.q + " " + r.question + " " + r.answer + " " + r.detail).toLowerCase().includes(q));
  document.getElementById("questionsTable").innerHTML = `<thead><tr>
    <th>#</th><th>Question</th><th>Verified Answer</th><th>Details / Basis</th><th>SQL Query</th>
  </tr></thead><tbody>${rows.map(r => `<tr>
    <td><span class="badge info">${r.q}</span></td>
    <td><strong>${r.question}</strong></td>
    <td><strong>${r.answer}</strong></td>
    <td style="color:var(--muted);font-size:12px">${r.detail}</td>
    <td><code class="sql">${r.sql}</code></td>
  </tr>`).join("")}</tbody>`;
}

function renderDqTable() {
  document.getElementById("dqTable").innerHTML = `<thead><tr>
    <th>Step</th><th>Issue</th><th class="num">Rows Affected</th><th>Fix Applied</th><th class="num">Before</th><th class="num">After</th>
  </tr></thead><tbody>${D.dq_log.map(r => `<tr>
    <td><code class="sql">${r.step}</code></td>
    <td><strong>${r.issue}</strong></td>
    <td class="num">${typeof r.rows === "number" ? fmtN(r.rows) : r.rows}</td>
    <td>${r.action}</td>
    <td class="num">${typeof r.before === "number" ? fmtN(r.before) : r.before}</td>
    <td class="num">${typeof r.after === "number" ? fmtN(r.after) : r.after}</td>
  </tr>`).join("")}</tbody>`;
}

/* ---------- TAB 4: FORECAST, DAY HABIT & CHAT ---------- */
function renderForecast() {
  const city = document.getElementById("fFcCity").value || "ALL";
  const f = D.forecast[city];
  const histX = f.history.map(d => d[0]);
  const predX = f.pred.map(d => d[0]);
  const allX = histX.concat(predX);
  const lastHist = f.history[f.history.length - 1][1];

  const histSeries = f.history.map(d => d[1]).concat(predX.map(() => null));
  const predLine = histX.slice(0, -1).map(() => null).concat([lastHist]).concat(f.pred.map(d => d[1]));
  const loBase = histX.map(() => null).concat(f.pred.map(d => d[2]));
  const bandW = histX.map(() => null).concat(f.pred.map(d => +(d[3] - d[2]).toFixed(1)));

  document.getElementById("fcHint").textContent =
    `${city === "ALL" ? "All cities" : city}: next 28 days forecast = ${fmtN(f.total_28d)} night orders (80% PI: ${fmtN(f.total_80_lo)} – ${fmtN(f.total_80_hi)}) · daily trend ${f.trend_per_day >= 0 ? "+" : ""}${f.trend_per_day}/day`;

  const c = mk("cForecast");
  c.setOption({
    grid: { left: 54, right: 24, top: 34, bottom: 30 },
    tooltip: { trigger: "axis" },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 }, data: ["Actual (since launch)", "Forecast (next 28d)", "80% prediction interval"] },
    xAxis: { type: "category", data: allX, ...baseAxis, axisLabel: { ...baseAxis.axisLabel, interval: 6, formatter: v => v.slice(5) } },
    yAxis: { type: "value", name: "night orders / day", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel },
    series: [
      { name: "Actual (since launch)", type: "line", data: histSeries, itemStyle: { color: NIGHT }, lineStyle: { width: 2 }, symbolSize: 0, areaStyle: { opacity: 0.06, color: NIGHT } },
      { name: "PI base", type: "line", stack: "pi", data: loBase, lineStyle: { opacity: 0 }, symbol: "none", silent: true, tooltip: { show: false } },
      { name: "80% prediction interval", type: "line", stack: "pi", data: bandW, lineStyle: { opacity: 0 }, symbol: "none", areaStyle: { color: "rgba(220,38,38,0.16)" }, tooltip: { show: false } },
      { name: "Forecast (next 28d)", type: "line", data: predLine, itemStyle: { color: NEG }, lineStyle: { width: 2.2, type: "dashed" }, symbolSize: 0 },
    ],
  });
}

function renderDayHabit() {
  const h = D.bonus_day_habit;
  const c = mk("cDayHabit");
  c.setOption({
    grid: { left: 52, right: 20, top: 34, bottom: 28 },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { top: 0, right: 0, textStyle: { color: MUTED, fontSize: 11 } },
    xAxis: { type: "category", data: ["Non-adopters\n(n=" + fmtN(h.n_non_adopters) + ")", "Night adopters\n(n=" + fmtN(h.n_adopters) + ")"], ...baseAxis },
    yAxis: { type: "value", name: "day orders/user", nameTextStyle: { color: MUTED }, splitLine: { lineStyle: { color: GRID } }, axisLabel: baseAxis.axisLabel, min: 3.2 },
    series: [
      { name: "Pre-launch (W1–8)", type: "bar", barMaxWidth: 42, data: [h.non_adopter_pre_day, h.adopter_pre_day], itemStyle: { color: DAY, borderRadius: [4, 4, 0, 0] }, label: { show: true, position: "top", fontSize: 11 } },
      { name: "Post-launch (W9–16)", type: "bar", barMaxWidth: 42, data: [h.non_adopter_post_day, h.adopter_post_day], itemStyle: { color: NIGHT, borderRadius: [4, 4, 0, 0] }, label: { show: true, position: "top", fontSize: 11 } },
    ],
  });
  document.getElementById("dayHabitNote").innerHTML =
    `<strong>No day-order halo found.</strong> DiD = <strong>${h.did_diff}</strong> orders/user (t = ${h.did_t}, p = ${h.did_p}). Within-adopter &plusmn;4 weeks: ${h.within_before_wk} &rarr; ${h.within_after_wk} day orders/wk (t = ${h.within_t}, p = ${fmtP(h.within_p)}).`;
}

/* ---------- CLIENT-SIDE ASK-THE-DATA ENGINE ---------- */
function parseQuestion(q) {
  const s = q.toLowerCase();
  const spec = { metric: null, city: null, band: null, group: "ALL", week_from: null, week_to: null };
  if (/(forecast|predict|next 4)/.test(s)) spec.metric = "forecast";
  else if (/(experiment|ab test|a\/b|lift|novelty)/.test(s)) spec.metric = "experiment";
  else if (/(net\s*gmv|net revenue)/.test(s)) spec.metric = "net_gmv";
  else if (/(repeat)/.test(s)) spec.metric = "repeat_rate";
  else if (/(refund)/.test(s)) spec.metric = "refund_rate";
  else if (/(on[-\s]?time|delivery.*time)/.test(s)) spec.metric = "on_time";
  else if (/(margin|profit|unit econom|contribution)/.test(s)) spec.metric = "margin";
  else if (/(aov|average order value|avg order|basket)/.test(s)) spec.metric = "aov";
  else if (/(night share|share of orders|share.*night|%.*night)/.test(s)) spec.metric = "night_share";
  else if (/(gmv|revenue|sales)/.test(s)) spec.metric = "gmv";
  else if (/(order)/.test(s)) spec.metric = "orders";

  for (const c of D.meta.cities) { if (s.includes(c.toLowerCase())) { spec.city = c; break; } }
  if (!spec.city && /(bangalore|blr)/.test(s)) spec.city = "Bengaluru";
  if (!spec.city && /(bombay)/.test(s)) spec.city = "Mumbai";
  if (!spec.city && /(gurgaon)/.test(s)) spec.city = "Gurugram";
  if (!spec.city && /\bhyd\b/.test(s)) spec.city = "Hyderabad";
  if (/by city|each city|per city|all cities/.test(s)) spec.city = "ALL";

  if (/night/.test(s)) spec.band = "night";
  else if (/day|daytime/.test(s)) spec.band = "day";

  if (/free[\s-]?delivery/.test(s)) spec.group = "free_delivery";
  else if (/control/.test(s)) spec.group = "control";

  const wkRange = s.match(/week\s*(\d{1,2})\s*[-–to]+\s*(\d{1,2})/);
  const wkOne = s.match(/week\s*(\d{1,2})/);
  const lastN = s.match(/last\s*(\d{1,2})\s*week/);
  if (wkRange) { spec.week_from = Math.max(1, +wkRange[1]); spec.week_to = Math.min(16, +wkRange[2]); }
  else if (wkOne) { spec.week_from = spec.week_to = Math.min(16, Math.max(1, +wkOne[1])); }
  else if (lastN) { spec.week_to = 16; spec.week_from = Math.max(1, 16 - +lastN[1] + 1); }
  else if (/since launch|post[- ]launch|after launch/.test(s)) { spec.week_from = 9; spec.week_to = 16; }
  else if (/pre[- ]?launch|before launch/.test(s)) { spec.week_from = 1; spec.week_to = 8; }
  else { spec.week_from = 9; spec.week_to = 16; }
  return spec;
}

function answerLocally(q) {
  const sp = parseQuestion(q);
  if (!sp.metric) {
    return "I compute exact numbers from the cleaned dataset. Try:\n• net GMV by city since launch\n• contribution margin per night order in Hyderabad\n• margin for free delivery night orders\n• on-time % for night since launch\n• refund rate last 4 weeks\n• experiment lift\n• forecast next 4 weeks";
  }
  if (sp.metric === "forecast") {
    const fc = D.forecast[sp.city && sp.city !== "ALL" ? sp.city : "ALL"];
    return `4-week night demand forecast (${sp.city && sp.city !== "ALL" ? sp.city : "all cities"}): ${fmtN(fc.total_28d)} orders (80% PI: ${fmtN(fc.total_80_lo)} – ${fmtN(fc.total_80_hi)}, trend ${fc.trend_per_day}/day).`;
  }
  if (sp.metric === "experiment") {
    const e = D.experiment_stats.effects;
    return `Experiment readout (since launch):\n• Night orders/user: ${e.night_orders_per_user.free_mean.toFixed(4)} (free) vs ${e.night_orders_per_user.control_mean.toFixed(4)} (control) → +${(e.night_orders_per_user.rel_lift*100).toFixed(2)}% lift (p = ${fmtP(e.night_orders_per_user.p)})\n• Week 16 lift: ${D.experiment_stats.novelty_by_week[7].lift_pct.toFixed(1)}% (decayed from +36.6% in W9)\n• Night variable margin/user: ${fmtSignedRs(e.night_var_margin_per_user.free_mean)} vs ${fmtSignedRs(e.night_var_margin_per_user.control_mean)} (${fmtSignedRs(e.night_var_margin_per_user.diff)}/user)`;
  }
  const rows = filteredWeekly({
    city: sp.city || "ALL", band: sp.band || "ALL",
    weekFrom: sp.week_from, weekTo: sp.week_to, group: sp.group,
  });
  const s = sumRows(rows);
  const scope = `${sp.city || "all cities"} | ${sp.band || "day+night"} | ${sp.group} | W${sp.week_from}–${sp.week_to}`;
  if (sp.metric === "repeat_rate") {
    const period = (sp.week_from === 9 && sp.week_to === 16) ? "post" : (sp.week_from === 1 && sp.week_to === 16 ? "all" : "post");
    const key = `${period}|${sp.city || "ALL"}|${sp.band || "night"}|${sp.group}`;
    const p = D.repeat_cube[key];
    return p ? `Repeat rate (2+ orders, ${key}): ${(100*p[1]/p[0]).toFixed(2)}% (${fmtN(p[1])} of ${fmtN(p[0])} buyers).` : "Repeat rate available for W9–16, W1–16, or W1–8.";
  }
  if (sp.metric === "night_share") {
    const allR = filteredWeekly({ city: sp.city || "ALL", band: "ALL", weekFrom: sp.week_from, weekTo: sp.week_to, group: sp.group });
    const nAll = sumRows(allR).orders;
    const nNight = sumRows(allR.filter(r => r.band === "night")).orders;
    return `Night share (${scope}): ${nAll ? (100*nNight/nAll).toFixed(2) : 0}% (${fmtN(nNight)} / ${fmtN(nAll)} orders).`;
  }
  if (sp.metric === "margin") {
    const pool = storePool(sp.week_from, sp.week_to, sp.city || "ALL", sp.band || "ALL", sp.group);
    const cm = s.orders ? (s.var_margin - pool) / s.orders : 0;
    return `Contribution margin (${scope}, ${F.marginMode}): ${fmtSignedRs(cm)}/order over ${fmtN(s.orders)} orders (store pool: ${fmtINR(pool)}).`;
  }
  if (sp.metric === "on_time") return `On-time % (${scope}): ${s.orders ? (100*s.on_time/s.orders).toFixed(2) : 0}% (${fmtN(s.on_time)} / ${fmtN(s.orders)}).`;
  if (sp.metric === "refund_rate") return `Refund rate (${scope}): ${s.gmv ? (100*s.refund_amt/s.gmv).toFixed(2) : 0}% (${fmtINR(s.refund_amt)} of ${fmtINR(s.gmv)}).`;
  if (sp.metric === "aov") return `AOV (${scope}): ${s.orders ? fmtSignedRs(s.gmv / s.orders) : "n/a"} over ${fmtN(s.orders)} orders.`;
  if (sp.metric === "net_gmv") {
    if (!sp.city || sp.city === "ALL") {
      const byC = D.meta.cities.map(c => {
        const sc = sumRows(rows.filter(r => r.city === c));
        return { c, v: sc.gmv - sc.refund_amt };
      }).sort((a, b) => b.v - a.v).map(x => `  ${x.c}: ${fmtINR(x.v)}`).join("\n");
      return `Net GMV (${scope}): ${fmtINR(s.gmv - s.refund_amt)}\n${byC}`;
    }
    return `Net GMV (${scope}): ${fmtINR(s.gmv - s.refund_amt)} (GMV ${fmtINR(s.gmv)} − refunds ${fmtINR(s.refund_amt)}).`;
  }
  if (sp.metric === "gmv") return `Gross GMV (${scope}): ${fmtINR(s.gmv)} over ${fmtN(s.orders)} orders.`;
  return `Delivered orders (${scope}): ${fmtN(s.orders)}.`;
}

function addMsg(cls, text) {
  const log = document.getElementById("chatLog");
  const div = document.createElement("div");
  div.className = "msg " + cls;
  div.textContent = text;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}
function ask(q) { document.getElementById("chatIn").value = q; sendChat(); }
async function sendChat() {
  const inp = document.getElementById("chatIn");
  const q = inp.value.trim();
  if (!q) return;
  inp.value = "";
  addMsg("user", q);
  addMsg("bot", answerLocally(q));
}

/* ---------- RENDER ORCHESTRATION ---------- */
function renderOverview() {
  renderKpis();
  renderWeekly();
  renderGmv();
  renderMarginCity();
  renderWaterfall();
  renderHourly();
  renderUnitEconTable();
  if (drillCity) openDrill(drillCity);
}
function renderActiveTab() {
  if (activeTab === "overview") renderOverview();
  else if (activeTab === "experiment") renderExpTab();
  else if (activeTab === "questions") { renderQuestionsTable(); renderDqTable(); }
  else if (activeTab === "bonus") { renderForecast(); renderDayHabit(); }
}

function syncWeekSelects() {
  document.getElementById("fWeekFrom").value = F.weekFrom;
  document.getElementById("fWeekTo").value = F.weekTo;
}
function syncFilterSelects() {
  document.getElementById("fCity").value = F.city;
  document.getElementById("fBand").value = F.band;
  document.getElementById("fGroup").value = F.group;
  document.getElementById("fMarginMode").value = F.marginMode;
  syncWeekSelects();
}
function applyPreset(name) {
  if (name === "launch") { F.city = "ALL"; F.band = "ALL"; F.weekFrom = 9; F.weekTo = 16; F.group = "ALL"; }
  else if (name === "night_launch") { F.city = "ALL"; F.band = "night"; F.weekFrom = 9; F.weekTo = 16; F.group = "ALL"; }
  else if (name === "last4") { F.city = "ALL"; F.band = "ALL"; F.weekFrom = 13; F.weekTo = 16; F.group = "ALL"; }
  else { F.city = "ALL"; F.band = "ALL"; F.weekFrom = 1; F.weekTo = 16; F.group = "ALL"; F.marginMode = "headline"; }
  syncFilterSelects();
  renderOverview();
}

function initDashboard() {
  D.meta.cities.forEach(c => {
    const o = document.createElement("option"); o.value = c; o.textContent = c;
    document.getElementById("fCity").appendChild(o);
    const o2 = document.createElement("option"); o2.value = c; o2.textContent = c;
    document.getElementById("fFcCity").appendChild(o2);
  });
  D.meta.weeks.forEach(w => {
    const lbl = D.meta.week_labels[String(w)] || ("W" + w);
    const o1 = document.createElement("option"); o1.value = w; o1.textContent = lbl;
    const o2 = document.createElement("option"); o2.value = w; o2.textContent = lbl;
    document.getElementById("fWeekFrom").appendChild(o1);
    document.getElementById("fWeekTo").appendChild(o2);
  });
  ["fCity", "fBand", "fGroup", "fWeekFrom", "fWeekTo", "fMarginMode"].forEach(id => {
    document.getElementById(id).addEventListener("change", () => {
      F.city = document.getElementById("fCity").value;
      F.band = document.getElementById("fBand").value;
      F.group = document.getElementById("fGroup").value;
      F.marginMode = document.getElementById("fMarginMode").value;
      F.weekFrom = +document.getElementById("fWeekFrom").value;
      F.weekTo = Math.max(+document.getElementById("fWeekTo").value, F.weekFrom);
      syncWeekSelects();
      renderOverview();
    });
  });
  document.querySelectorAll(".tab").forEach(btn => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  syncFilterSelects();
  addMsg("bot", "Hi! Ask anything about orders, GMV, margins, on-time %, refunds, repeat rates, the experiment, or the 4-week forecast.");
  renderOverview();
  window.addEventListener("resize", () => Object.values(charts).forEach(ch => ch && ch.resize()));
}

/* ---------- bootstrap (runs after all consts & helpers are initialized) ---------- */
if (window.ZIPPTO_DATA) {
  D = window.ZIPPTO_DATA;
  initDashboard();
} else {
  fetch("./data/dashboard_data.json")
    .then(r => r.json())
    .then(json => { D = json; initDashboard(); })
    .catch(() => {
      document.body.insertAdjacentHTML("afterbegin",
        '<div style="background:#FEE2E2;color:#991B1B;padding:12px 24px;font-size:13px;">Could not load dashboard data. Please keep dashboard_data.js next to index.html or run a local server.</div>');
    });
}
