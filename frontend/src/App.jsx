import { useEffect, useState } from "react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  ReferenceArea,
  Legend,
} from "recharts";

const C = {
  grid: "#1b2736",
  axis: "#2a3a4d",
  text: "#8aa0b4",
  actual: "#3ee6d0",
  expected: "#9fb3c8",
  score: "#ffb020",
  alert: "#ff4d4f",
  ink: "#e6edf3",
};

const tip = {
  contentStyle: {
    background: "#0f1620",
    border: "1px solid #223044",
    borderRadius: 6,
    color: "#e6edf3",
    fontSize: 12,
  },
  labelStyle: { color: "#9fb3c8" },
};

const ATTACKS = {
  scale: "Constant cut: every hour reduced by the chosen share",
  daily_random: "Different cut each day, around the chosen share",
  peak_cut: "Evening load (17:00-22:00) hidden from the meter",
  flat_cap: "Peaks clipped at the home's median use (share is ignored)",
};

const fmt = (n) => (n === null || n === undefined ? "-" : n);

function addDays(iso, n) {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

function clampDate(d, lo, hi) {
  if (d < lo) return lo;
  if (d > hi) return hi;
  return d;
}

function ScoreBar({ z, threshold }) {
  const max = 8;
  const w = Math.min(Math.abs(z) / max, 1) * 100;
  const t = Math.min(threshold / max, 1) * 100;
  return (
    <div className="track">
      <div className={"fill" + (-z >= threshold ? " hot" : "")} style={{ width: w + "%" }} />
      <div className="tick" style={{ left: t + "%" }} />
    </div>
  );
}

function statusOf(row, threshold) {
  if (row.flagged) return ["Inspect", "inspect"];
  if (-row.z >= 0.6 * threshold) return ["Watch", "watch"];
  return ["In range", "ok"];
}

function Kpi({ label, value, tone, sub }) {
  return (
    <div className={"kpi " + (tone || "")}>
      <span>{label}</span>
      <b>{value}</b>
      {sub && <small>{sub}</small>}
    </div>
  );
}

function MeterPanel({ houseId, day, threshold, meta, sim }) {
  const [data, setData] = useState([]);
  const [err, setErr] = useState("");
  const thief = sim ? sim.thieves.find((t) => t.house_id === houseId) : null;

  useEffect(() => {
    setErr("");
    if (thief) {
      setData(thief.series);
      return;
    }
    if (!meta) return;
    const from = clampDate(addDays(day, -45), meta.first_day, meta.last_day);
    const to = clampDate(addDays(day, 7), meta.first_day, meta.last_day);
    const ctl = new AbortController();
    fetch(`/api/meter/${houseId}/series?start=${from}&end=${to}`, { signal: ctl.signal })
      .then((r) => r.json())
      .then((d) => setData(d.days || []))
      .catch((e) => {
        if (e.name !== "AbortError") setErr("Could not load the chart data.");
      });
    return () => ctl.abort();
  }, [houseId, day, meta, thief]);

  const hasDate = (d) => data.some((r) => r.date === d);
  const showWindow = sim && thief && hasDate(sim._start) && hasDate(sim._end);
  const showDay = hasDate(day);
  const axis = { stroke: C.axis, tick: { fontSize: 11, fill: C.text } };

  return (
    <div className="panel">
      <h4>
        House {houseId} / daily use against the weather-based expectation
        {thief ? " / after simulated theft" : ""}
      </h4>
      {err && <p className="error">{err}</p>}
      {!err && data.length === 0 && <p className="note">No readings in this period.</p>}
      {data.length > 0 && (
        <div className="charts">
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid stroke={C.grid} vertical={false} />
                <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} minTickGap={28} {...axis} />
                <YAxis width={36} {...axis} />
                <Tooltip {...tip} />
                <Legend verticalAlign="top" height={26} wrapperStyle={{ color: C.text, fontSize: 12 }} />
                {showWindow && (
                  <ReferenceArea x1={sim._start} x2={sim._end} fill={C.alert} fillOpacity={0.12} />
                )}
                {showDay && <ReferenceLine x={day} stroke={C.ink} strokeDasharray="3 3" />}
                <Line
                  type="monotone"
                  dataKey="expected_kwh"
                  name="Expected (kWh/day)"
                  stroke={C.expected}
                  strokeDasharray="5 4"
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="actual_kwh"
                  name="Actual (kWh/day)"
                  stroke={C.actual}
                  strokeWidth={2.2}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="chart small">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data} margin={{ top: 4, right: 12, bottom: 0, left: 0 }}>
                <CartesianGrid stroke={C.grid} vertical={false} />
                <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} minTickGap={28} {...axis} />
                <YAxis
                  width={36}
                  domain={[(min) => Math.min(min, -threshold - 0.5), (max) => Math.max(max, 1)]}
                  {...axis}
                />
                <Tooltip {...tip} />
                {showWindow && (
                  <ReferenceArea x1={sim._start} x2={sim._end} fill={C.alert} fillOpacity={0.12} />
                )}
                <ReferenceLine y={0} stroke={C.axis} />
                <ReferenceLine y={-threshold} stroke={C.alert} strokeDasharray="4 3" />
                <Line
                  type="monotone"
                  dataKey="z"
                  name="Score (below the red line = alert)"
                  stroke={C.score}
                  strokeWidth={2}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}
    </div>
  );
}

export default function App() {
  const [meta, setMeta] = useState(null);
  const [mode, setMode] = useState("real");
  const [day, setDay] = useState("2024-02-19");
  const [threshold, setThreshold] = useState(3.5);
  const [topK, setTopK] = useState(10);
  const [realRows, setRealRows] = useState([]);
  const [sim, setSim] = useState(null);
  const [scenario, setScenario] = useState({
    attack: "scale",
    houses: [21, 24, 27],
    start: "2024-01-29",
    length: 45,
    strength: 0.5,
  });
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const setS = (patch) => setScenario((s) => ({ ...s, ...patch }));
  const toggleHouse = (h) =>
    setScenario((s) => ({
      ...s,
      houses: s.houses.includes(h) ? s.houses.filter((x) => x !== h) : [...s.houses, h],
    }));

  useEffect(() => {
    fetch("/api/meta")
      .then((r) => r.json())
      .then(setMeta)
      .catch(() => setError("Cannot reach the API. Is the backend running on port 8000?"));
  }, []);

  useEffect(() => {
    if (mode !== "real" || !day) return;
    const ctl = new AbortController();
    setLoading(true);
    setError("");
    fetch(`/api/queue?day=${day}&top_k=${topK}&threshold=${threshold}`, { signal: ctl.signal })
      .then(async (r) => {
        if (!r.ok) {
          const body = await r.json().catch(() => ({}));
          throw new Error(typeof body.detail === "string" ? body.detail : "request failed");
        }
        return r.json();
      })
      .then((d) => {
        setRealRows(d.queue);
        setLoading(false);
      })
      .catch((e) => {
        if (e.name !== "AbortError") {
          setError(String(e.message || e));
          setLoading(false);
        }
      });
    return () => ctl.abort();
  }, [mode, day, topK, threshold]);

  async function runSim() {
    if (scenario.houses.length === 0) {
      setError("Choose at least one house for the scenario.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const r = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          attack: scenario.attack,
          house_ids: scenario.houses,
          start_date: scenario.start,
          length_days: scenario.length,
          strength: scenario.strength,
          seed: 42,
          threshold,
          top_k: topK,
        }),
      });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) {
        throw new Error(
          typeof body.detail === "string"
            ? body.detail
            : "The scenario is not valid. Check the start date and the houses."
        );
      }
      setSim({ ...body, _start: scenario.start, _end: addDays(scenario.start, scenario.length - 1) });
    } catch (e) {
      setError(String(e.message || e));
    }
    setLoading(false);
  }

  useEffect(() => {
    if (mode === "sim" && sim) runSim();
    // eslint-disable-next-line
  }, [threshold, topK]);

  const rows = mode === "sim" ? (sim ? sim.queue : []) : realRows;
  const reviewDay = mode === "sim" && sim ? sim.review_day : day;

  useEffect(() => {
    if (rows.length === 0) {
      setSelected(null);
      return;
    }
    if (!rows.some((r) => r.house_id === selected)) {
      const pick = rows.find((r) => r.simulated_theft) || rows[0];
      setSelected(pick.house_id);
    }
    // eslint-disable-next-line
  }, [rows]);

  const flagged = rows.filter((r) => r.flagged).length;
  const watchCount = rows.filter((r) => !r.flagged && -r.z >= 0.6 * threshold).length;
  const lowest = rows.length ? rows[0].z : null;
  const shown = new Set(rows.map((r) => r.house_id));
  const missing = topK === 10 && meta ? meta.house_ids.filter((h) => !shown.has(h)) : [];

  return (
    <div className={"shell" + (mode === "sim" ? " sim" : "")}>
      <header className="topbar">
        <div className="brand">
          <h1>Energy Intelligence</h1>
          <small>Inspection desk / Peshawar pilot</small>
        </div>
        <div className="topright">
          <div className="seg">
            <button className={mode === "real" ? "on" : ""} onClick={() => setMode("real")}>
              Real data
            </button>
            <button className={mode === "sim" ? "on" : ""} onClick={() => setMode("sim")}>
              Simulate theft
            </button>
          </div>
          <div className="status">
            <span className={"lamp " + mode} />
            {mode === "sim" ? "SIMULATED THEFT - DEMONSTRATION ONLY" : "REAL DATA - NO SIMULATED THEFT"}
          </div>
        </div>
      </header>
      {mode === "sim" && <div className="hazard" />}

      <div className="body">
        <aside className="rail">
          <p className="label">Review</p>
          {mode === "real" && (
            <label className="ctl">
              <span>Date</span>
              <input
                type="date"
                value={day}
                min={meta ? meta.first_day : undefined}
                max={meta ? meta.last_day : undefined}
                onChange={(e) => setDay(e.target.value)}
              />
            </label>
          )}
          {mode === "sim" && (
            <div className="ctl">
              <span>Date</span>
              <b className="static">{sim ? sim.review_day : "after you run a scenario"}</b>
              <small>fixed at 3 weeks into the theft</small>
            </div>
          )}
          <label className="ctl">
            <span>
              Alert threshold <b className="val">{threshold}</b>
            </span>
            <input
              type="range"
              min="1.5"
              max="6"
              step="0.5"
              value={threshold}
              onChange={(e) => setThreshold(Number(e.target.value))}
            />
          </label>
          <label className="ctl">
            <span>Show</span>
            <select value={topK} onChange={(e) => setTopK(Number(e.target.value))}>
              <option value={3}>top 3</option>
              <option value={5}>top 5</option>
              <option value={10}>all 10</option>
            </select>
          </label>

          {mode === "sim" && (
            <>
              <p className="label spaced">Scenario</p>
              <label className="ctl">
                <span>Theft type</span>
                <select value={scenario.attack} onChange={(e) => setS({ attack: e.target.value })}>
                  {Object.keys(ATTACKS).map((k) => (
                    <option key={k} value={k}>
                      {k.replace("_", " ")}
                    </option>
                  ))}
                </select>
                <small>{ATTACKS[scenario.attack]}</small>
              </label>
              <div className="ctl">
                <span>Houses stealing</span>
                <div className="chips">
                  {(meta ? meta.house_ids : []).map((h) => (
                    <button
                      key={h}
                      className={"hchip" + (scenario.houses.includes(h) ? " on" : "")}
                      onClick={() => toggleHouse(h)}
                    >
                      {h}
                    </button>
                  ))}
                </div>
              </div>
              <label className="ctl">
                <span>Theft starts</span>
                <input type="date" value={scenario.start} onChange={(e) => setS({ start: e.target.value })} />
              </label>
              <label className="ctl">
                <span>
                  Share hidden <b className="val">{Math.round(scenario.strength * 100)}%</b>
                </span>
                <input
                  type="range"
                  min="0.1"
                  max="0.8"
                  step="0.05"
                  value={scenario.strength}
                  onChange={(e) => setS({ strength: Number(e.target.value) })}
                />
              </label>
              <label className="ctl">
                <span>Duration</span>
                <select value={scenario.length} onChange={(e) => setS({ length: Number(e.target.value) })}>
                  <option value={30}>30 days</option>
                  <option value={45}>45 days</option>
                  <option value={60}>60 days</option>
                </select>
              </label>
              <button className="run" onClick={runSim} disabled={loading}>
                {loading ? "Running..." : "Run scenario"}
              </button>
            </>
          )}

          <p className="legend">
            Score = how far a meter sits below its weather-adjusted expectation, in units of that
            meter's normal variation. The white tick on each bar marks the alert threshold.
          </p>
        </aside>

        <main className="main">
          <section className="kpis">
            <Kpi
              label="Meters scored"
              value={rows.length + " / " + (meta ? meta.house_ids.length : "-")}
              sub={mode === "sim" ? "on the review date" : "on " + reviewDay}
            />
            <Kpi label="Inspect" value={flagged} tone={flagged > 0 ? "red" : ""} sub="past the alert line" />
            <Kpi label="Watch" value={watchCount} tone={watchCount > 0 ? "amber" : ""} sub="approaching it" />
            <Kpi
              label="Lowest score"
              value={lowest === null ? "-" : lowest}
              sub={"alert at -" + threshold}
            />
          </section>

          {mode === "sim" && sim && (
            <section className="simsum">
              <p>
                <strong>
                  {sim.caught_in_top_k} of {sim.n_thieves}
                </strong>{" "}
                simulated thieves are inside the top {sim.top_k} of the queue on {sim.review_day}.
              </p>
              <ul>
                {sim.thieves.map((t) => (
                  <li key={t.house_id}>
                    House {t.house_id}: {fmt(t.share_stolen_pct)}% of its electricity hidden;{" "}
                    {t.first_alert_after_days === null
                      ? "no alert during the theft window"
                      : "first alert after " + t.first_alert_after_days + " day(s)"}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {mode === "sim" && !sim && (
            <p className="note">Set up a scenario in the left panel and press Run scenario.</p>
          )}

          {error && <p className="error">{error}</p>}

          <section className="table" aria-busy={loading}>
            {rows.map((r) => {
              const [label, cls] = statusOf(r, threshold);
              return (
                <div key={r.house_id}>
                  <article
                    className={"row " + cls + (selected === r.house_id ? " selected" : "")}
                    onClick={() => setSelected(selected === r.house_id ? null : r.house_id)}
                  >
                    <div className="rank">{String(r.rank).padStart(2, "0")}</div>
                    <div className="meter">
                      <h3>House {r.house_id}</h3>
                      <span className={"chip " + cls}>{label}</span>
                      {r.simulated_theft && <span className="chip thief">simulated thief</span>}
                    </div>
                    <div className="score">
                      <ScoreBar z={r.z} threshold={threshold} />
                      <small>score {r.z}</small>
                    </div>
                    <div className="use">
                      <b>{fmt(r.diff_pct)}%</b>
                      <small>
                        {r.actual_kwh} / {r.expected_kwh} kWh, 7 days
                      </small>
                    </div>
                    <p className="why">{r.explanation}</p>
                  </article>
                  {selected === r.house_id && (
                    <MeterPanel
                      houseId={r.house_id}
                      day={reviewDay}
                      threshold={threshold}
                      meta={meta}
                      sim={mode === "sim" ? sim : null}
                    />
                  )}
                </div>
              );
            })}
          </section>

          {missing.length > 0 && rows.length > 0 && (
            <p className="note">
              Not ranked on this date (too few valid readings, for example the meter was offline):
              House {missing.join(", House ")}.
            </p>
          )}

          <footer>
            Data: REWD-P residential smart-meter dataset (LUMS), 10 homes in Peshawar. Simulated
            theft modifies real readings; the detector never sees which houses were changed.
          </footer>
        </main>
      </div>
    </div>
  );
}