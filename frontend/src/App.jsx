import { useEffect, useState } from "react";

const fmt = (n) => (n === null || n === undefined ? "-" : n);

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

export default function App() {
  const [meta, setMeta] = useState(null);
  const [day, setDay] = useState("2024-02-19");
  const [threshold, setThreshold] = useState(3.5);
  const [topK, setTopK] = useState(10);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetch("/api/meta")
      .then((r) => r.json())
      .then(setMeta)
      .catch(() => setError("Cannot reach the API. Is the backend running on port 8000?"));
  }, []);

  useEffect(() => {
    if (!day) return;
    const ctl = new AbortController();
    setLoading(true);
    setError("");
    fetch(`/api/queue?day=${day}&top_k=${topK}&threshold=${threshold}`, { signal: ctl.signal })
      .then(async (r) => {
        if (!r.ok) {
          const body = await r.json().catch(() => ({}));
          throw new Error(body.detail || "request failed");
        }
        return r.json();
      })
      .then((d) => {
        setRows(d.queue);
        setLoading(false);
      })
      .catch((e) => {
        if (e.name !== "AbortError") {
          setError(String(e.message || e));
          setLoading(false);
        }
      });
    return () => ctl.abort();
  }, [day, topK, threshold]);

  const flagged = rows.filter((r) => r.flagged).length;

  return (
    <div className="page">
      <header>
        <div>
          <p className="kicker">Energy Intelligence / Peshawar pilot</p>
          <h1>Inspection desk</h1>
          <p className="sub">
            Meters ranked by how far their use falls below what the weather says it should be.
          </p>
        </div>
        <span className="pill">Real data - no simulated theft</span>
      </header>

      <section className="controls">
        <label>
          Review date
          <input
            type="date"
            value={day}
            min={meta ? meta.first_day : undefined}
            max={meta ? meta.last_day : undefined}
            onChange={(e) => setDay(e.target.value)}
          />
        </label>
        <label>
          Alert threshold: {threshold}
          <input
            type="range"
            min="1.5"
            max="6"
            step="0.5"
            value={threshold}
            onChange={(e) => setThreshold(Number(e.target.value))}
          />
        </label>
        <label>
          Show
          <select value={topK} onChange={(e) => setTopK(Number(e.target.value))}>
            <option value={3}>top 3</option>
            <option value={5}>top 5</option>
            <option value={10}>all 10</option>
          </select>
        </label>
        <div className="summary">
          <strong>{flagged}</strong> flagged of {rows.length} shown
        </div>
      </section>

      {error && <p className="error">{error}</p>}

      <section className="table" aria-busy={loading}>
        {rows.map((r) => {
          const [label, cls] = statusOf(r, threshold);
          return (
            <article key={r.house_id} className={"row " + cls}>
              <div className="rank">{r.rank}</div>
              <div className="meter">
                <h3>House {r.house_id}</h3>
                <span className={"chip " + cls}>{label}</span>
              </div>
              <div className="score">
                <ScoreBar z={r.z} threshold={threshold} />
                <small>score {r.z}</small>
              </div>
              <div className="use">
                <b>{fmt(r.diff_pct)}%</b>
                <small>
                  {r.actual_kwh} of {r.expected_kwh} kWh, last 7 days
                </small>
              </div>
              <p className="why">{r.explanation}</p>
            </article>
          );
        })}
      </section>

      <footer>
        Data: REWD-P residential smart-meter dataset (LUMS), 10 homes in Peshawar. A meter's
        score compares its actual use with a weather-aware expectation; the tick marks the
        alert threshold.
      </footer>
    </div>
  );
}