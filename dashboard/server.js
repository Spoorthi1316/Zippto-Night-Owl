// Zippto Night Owl dashboard server (optional local/Node server)
// The dashboard also works 100% statically via dashboard/public/index.html
// (GitHub Pages or double-click file://).
import express from "express";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const app = express();
app.use(express.json());
app.use(express.static(path.join(__dirname, "public")));

const DATA = JSON.parse(
  fs.readFileSync(path.join(__dirname, "public/data/dashboard_data.json"), "utf8")
);
const CITIES = DATA.meta.cities;

function storePool(weekFrom, weekTo, city, band, group = "ALL") {
  if (band === "day") return 0;
  const weeks = Math.max(0, Math.min(16, weekTo) - Math.max(9, weekFrom) + 1);
  if (!weeks) return 0;
  const stores =
    city && city !== "ALL"
      ? DATA.meta.night_stores_by_city[city] || 0
      : Object.values(DATA.meta.night_stores_by_city).reduce((a, b) => a + b, 0);
  const fullPool = DATA.meta.night_store_cost_per_store_night * stores * 7 * weeks;
  if (group === "ALL") return fullPool;
  const grpUsers = DATA.experiment_meta.find((x) => x.experiment_group === group)?.users || 0;
  const totUsers = DATA.experiment_meta.reduce((a, x) => a + x.users, 0);
  return totUsers ? fullPool * (grpUsers / totUsers) : fullPool;
}

function parseQuestion(q) {
  const s = q.toLowerCase();
  const spec = { metric: null, city: null, band: null, group: "ALL", week_from: 9, week_to: 16 };
  if (/(forecast|predict|next 4)/.test(s)) spec.metric = "forecast";
  else if (/(experiment|lift|novelty|ab test)/.test(s)) spec.metric = "experiment";
  else if (/(net\s*gmv|net revenue)/.test(s)) spec.metric = "net_gmv";
  else if (/(repeat)/.test(s)) spec.metric = "repeat_rate";
  else if (/(refund)/.test(s)) spec.metric = "refund_rate";
  else if (/(on[-\s]?time)/.test(s)) spec.metric = "on_time";
  else if (/(margin|profit|contribution)/.test(s)) spec.metric = "margin";
  else if (/(aov|average order value|basket)/.test(s)) spec.metric = "aov";
  else if (/(night share|share.*night)/.test(s)) spec.metric = "night_share";
  else if (/(gmv|sales|revenue)/.test(s)) spec.metric = "gmv";
  else if (/(order)/.test(s)) spec.metric = "orders";

  for (const c of CITIES) if (s.includes(c.toLowerCase())) { spec.city = c; break; }
  if (!spec.city && /(bangalore|blr)/.test(s)) spec.city = "Bengaluru";
  if (!spec.city && /(bombay)/.test(s)) spec.city = "Mumbai";
  if (!spec.city && /(gurgaon)/.test(s)) spec.city = "Gurugram";
  if (!spec.city && /\bhyd\b/.test(s)) spec.city = "Hyderabad";
  if (/by city|each city|all cities/.test(s)) spec.city = "ALL";
  if (/night/.test(s)) spec.band = "night";
  else if (/day/.test(s)) spec.band = "day";
  if (/free[\s-]?delivery/.test(s)) spec.group = "free_delivery";
  else if (/control/.test(s)) spec.group = "control";

  const wkOne = s.match(/week\s*(\d{1,2})/);
  const lastN = s.match(/last\s*(\d{1,2})\s*week/);
  if (wkOne) spec.week_from = spec.week_to = Math.min(16, Math.max(1, parseInt(wkOne[1], 10)));
  else if (lastN) { spec.week_to = 16; spec.week_from = Math.max(1, 16 - parseInt(lastN[1], 10) + 1); }
  else if (/pre[- ]?launch/.test(s)) { spec.week_from = 1; spec.week_to = 8; }
  else if (/overall|all weeks|entire/.test(s)) { spec.week_from = 1; spec.week_to = 16; }
  return spec;
}

function computeAnswer(spec) {
  const { metric, city, band, group, week_from, week_to } = spec;
  if (!metric) return null;
  if (metric === "forecast") {
    const fc = DATA.forecast[city && city !== "ALL" ? city : "ALL"];
    return `4-week night demand forecast: ${Math.round(fc.total_28d).toLocaleString("en-IN")} orders (80% PI: ${Math.round(fc.total_80_lo).toLocaleString("en-IN")}–${Math.round(fc.total_80_hi).toLocaleString("en-IN")}).`;
  }
  if (metric === "experiment") {
    const e = DATA.experiment_stats.effects.night_orders_per_user;
    return `Free delivery: ${e.free_mean.toFixed(4)} vs Control: ${e.control_mean.toFixed(4)} night orders/user (+${(e.rel_lift * 100).toFixed(2)}% lift, p=${e.p.toExponential(2)}).`;
  }
  const rows = DATA.weekly.filter(
    (r) =>
      r.week >= week_from &&
      r.week <= week_to &&
      (!city || city === "ALL" || r.city === city) &&
      (!band || r.band === band) &&
      (group === "ALL" || r.group === group)
  );
  const sum = (fn) => rows.reduce((a, r) => a + fn(r), 0);
  const orders = sum((r) => r.orders);
  const gmv = sum((r) => r.gmv);
  const refunds = sum((r) => r.refund_amt);
  const vm = sum((r) => r.var_margin);
  const ot = sum((r) => r.on_time);
  const scope = `${city || "all cities"} | ${band || "day+night"} | ${group} | W${week_from}-${week_to}`;
  if (metric === "repeat_rate") {
    const p = week_from === 1 && week_to === 16 ? "all" : "post";
    const pair = DATA.repeat_cube[`${p}|${city || "ALL"}|${band || "night"}|${group}`];
    return pair ? `Repeat rate (${scope}): ${(100 * pair[1] / pair[0]).toFixed(2)}% (${pair[1]} / ${pair[0]}).` : "Repeat rate available for standard periods.";
  }
  if (metric === "margin") {
    const pool = storePool(week_from, week_to, city || "ALL", band || "ALL", group);
    return `Contribution margin (${scope}): Rs ${orders ? ((vm - pool) / orders).toFixed(2) : "n/a"}/order over ${orders.toLocaleString("en-IN")} orders.`;
  }
  if (metric === "on_time") return `On-time % (${scope}): ${orders ? (100 * ot / orders).toFixed(2) : 0}%.`;
  if (metric === "refund_rate") return `Refund rate (${scope}): ${gmv ? (100 * refunds / gmv).toFixed(2) : 0}%.`;
  if (metric === "aov") return `AOV (${scope}): Rs ${orders ? (gmv / orders).toFixed(2) : "n/a"}.`;
  if (metric === "net_gmv") return `Net GMV (${scope}): Rs ${Math.round(gmv - refunds).toLocaleString("en-IN")}.`;
  if (metric === "gmv") return `GMV (${scope}): Rs ${Math.round(gmv).toLocaleString("en-IN")}.`;
  if (metric === "night_share") {
    const allR = DATA.weekly.filter((r) => r.week >= week_from && r.week <= week_to && (!city || city === "ALL" || r.city === city) && (group === "ALL" || r.group === group));
    const nAll = allR.reduce((a, r) => a + r.orders, 0);
    const nN = allR.filter((r) => r.band === "night").reduce((a, r) => a + r.orders, 0);
    return `Night share (${scope}): ${nAll ? (100 * nN / nAll).toFixed(2) : 0}% (${nN} / ${nAll}).`;
  }
  return `Delivered orders (${scope}): ${orders.toLocaleString("en-IN")}.`;
}

app.get("/api/health", (_req, res) => res.json({ ok: true, delivered_clean: DATA.meta.delivered_clean }));
app.post("/api/ask", (req, res) => {
  const q = String(req.body?.question || "").slice(0, 300);
  const spec = parseQuestion(q);
  const answer = computeAnswer(spec) || "Try: 'net GMV by city since launch', 'night margin Hyderabad', 'experiment lift', or '4-week forecast'.";
  res.json({ answer, spec, source: "rules" });
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, "0.0.0.0", () => console.log(`Zippto Night Owl dashboard running at http://localhost:${PORT}`));
