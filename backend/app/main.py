from datetime import date
from pathlib import Path
from typing import List, Literal, Optional

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .engine import ATTACKS, Engine

HERE = Path(__file__).resolve().parent
CANDIDATES = [HERE / "data" / "hourly.parquet",
              HERE.parent / "data" / "hourly.parquet"]
DATA = next((p for p in CANDIDATES if p.exists()), CANDIDATES[0])
eng = Engine(DATA)
COL = {h: i for i, h in enumerate(eng.houses)}
DEFAULT_Z = 3.5

app = FastAPI(
    title="Energy Intelligence API",
    version="0.1.0",
    description=("Weather-aware under-consumption detection and inspection queue. "
                 "Theft scenarios are SIMULATED. Data: REWD-P dataset (LUMS)."),
)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])


# ---------------- helpers ----------------
def day_index(d: date) -> int:
    i = (pd.Timestamp(d) - eng.days[0]).days
    if i < 0 or i >= eng.n_days:
        raise HTTPException(
            400, "date must be between %s and %s"
            % (eng.days[0].date(), eng.days[-1].date()))
    return i


def daily_series(A_, c):
    valid = np.isfinite(A_[:, c]) & np.isfinite(eng.E[:, c])
    a = np.where(valid, A_[:, c], 0.0).reshape(-1, 24).sum(axis=1)
    e = np.where(valid, eng.E[:, c], 0.0).reshape(-1, 24).sum(axis=1)
    nv = valid.reshape(-1, 24).sum(axis=1)
    f = np.where(nv > 0, 24.0 / np.maximum(nv, 1), np.nan)
    return a * f, e * f, nv


def series_rows(A_, z_, c, i0, i1):
    a, e, nv = daily_series(A_, c)
    rows = []
    for i in range(i0, i1 + 1):
        ok = nv[i] >= 16
        zi = z_[i, c]
        rows.append({
            "date": str(eng.days[i].date()),
            "actual_kwh": round(float(a[i]), 2) if ok else None,
            "expected_kwh": round(float(e[i]), 2) if ok else None,
            "z": round(float(zi), 2) if np.isfinite(zi) else None,
        })
    return rows


def explain(ws, z):
    if ws["diff_pct"] is None or ws["valid_hours"] < 72:
        return "Not enough valid readings in the last 7 days to judge this meter."
    d = ws["diff_pct"]
    way = "below" if d < 0 else "above"
    side = "under" if z < 0 else "over"
    return ("Over the last 7 days this meter used %s kWh, %s%% %s the %s kWh "
            "expected for the weather and time of day. That is %.1f standard "
            "deviations %s this meter's normal range."
            % (ws["actual_kwh"], abs(d), way, ws["expected_kwh"], abs(z), side))


def queue_entries(A_, z, day, top_k, threshold, thief_cols=()):
    zd = z[day]
    cand = np.where(np.isfinite(zd))[0]
    order = cand[np.argsort(zd[cand])][:top_k]
    thief_set = set(thief_cols)
    out = []
    for rank, c in enumerate(order, start=1):
        c = int(c)
        ws = eng.week_summary(A_, c, day)
        out.append({
            "rank": rank,
            "house_id": eng.houses[c],
            "z": round(float(zd[c]), 2),
            "flagged": bool(zd[c] <= -threshold),
            "actual_kwh": ws["actual_kwh"],
            "expected_kwh": ws["expected_kwh"],
            "diff_pct": ws["diff_pct"],
            "valid_hours": ws["valid_hours"],
            "explanation": explain(ws, float(zd[c])),
            "simulated_theft": c in thief_set,
        })
    return out


# ---------------- endpoints ----------------
@app.get("/")
def root():
    return {"service": "energy-intelligence-api", "docs": "/docs", "health": "/api/health"}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/meta")
def meta():
    return {
        "first_day": str(eng.days[0].date()),
        "last_day": str(eng.days[-1].date()),
        "n_days": eng.n_days,
        "house_ids": eng.houses,
        "default_threshold": DEFAULT_Z,
        "attacks": list(ATTACKS),
        "note": "Real smart-meter data from 10 Peshawar homes. "
                "Theft scenarios are simulated.",
    }


@app.get("/api/meters")
def meters():
    out = []
    for h, c in COL.items():
        a, e, nv = daily_series(eng.A, c)
        ok = nv >= 16
        out.append({
            "house_id": h,
            "valid_days": int(ok.sum()),
            "mean_daily_kwh": round(float(np.nanmean(np.where(ok, a, np.nan))), 2),
        })
    return out


@app.get("/api/queue")
def queue(day: date,
          top_k: int = Query(10, ge=1, le=10),
          threshold: float = Query(DEFAULT_Z, ge=1.0, le=8.0)):
    d = day_index(day)
    return {
        "day": str(day),
        "mode": "real data, no simulated theft",
        "threshold": threshold,
        "queue": queue_entries(eng.A, eng.z_honest, d, top_k, threshold),
    }


@app.get("/api/meter/{house_id}/series")
def meter_series(house_id: int, start: Optional[date] = None,
                 end: Optional[date] = None):
    c = COL.get(house_id)
    if c is None:
        raise HTTPException(404, "unknown house_id")
    i0 = day_index(start) if start else 0
    i1 = day_index(end) if end else eng.n_days - 1
    return {
        "house_id": house_id,
        "unit": "kWh per day (scaled to 24 h if a few hours are missing)",
        "days": series_rows(eng.A, eng.z_honest, c, i0, i1),
    }


class SimRequest(BaseModel):
    attack: Literal["scale", "daily_random", "peak_cut", "flat_cap"] = "scale"
    house_ids: List[int]
    start_date: date
    length_days: int = Field(45, ge=7, le=120)
    strength: float = Field(0.4, ge=0.05, le=0.9)
    seed: int = 42
    review_day_offset: int = Field(21, ge=1, le=120)
    threshold: float = Field(DEFAULT_Z, ge=1.0, le=8.0)
    top_k: int = Field(3, ge=1, le=10)


@app.post("/api/simulate")
def simulate(req: SimRequest):
    ids = list(dict.fromkeys(req.house_ids))
    if not ids:
        raise HTTPException(400, "choose at least one house")
    for h in ids:
        if h not in COL:
            raise HTTPException(400, "unknown house_id %s" % h)
    cols = [COL[h] for h in ids]
    s = day_index(req.start_date)
    L = req.length_days
    if s + L > eng.n_days:
        raise HTTPException(400, "theft window runs past the end of the data")

    rng = np.random.default_rng(req.seed)
    A2 = eng.inject(req.attack, cols, s, L, req.strength, rng)
    z = eng.score(A2)
    review = min(s + req.review_day_offset, eng.n_days - 1)
    entries = queue_entries(A2, z, review, req.top_k, req.threshold, cols)

    seg = slice(s * 24, (s + L) * 24)
    thieves = []
    for c in cols:
        zc = z[s:s + L, c]
        hit = np.isfinite(zc) & (zc <= -req.threshold)
        before = float(np.nansum(eng.A[seg, c]))
        after = float(np.nansum(A2[seg, c]))
        thieves.append({
            "house_id": eng.houses[c],
            "share_stolen_pct": round(100 * (1 - after / before), 1) if before > 0 else None,
            "first_alert_after_days": int(hit.argmax()) if hit.any() else None,
            "series": series_rows(A2, z, c, max(s - 14, 0),
                                  min(s + L + 7, eng.n_days - 1)),
        })

    return {
        "mode": "SIMULATED THEFT - for demonstration only",
        "attack": req.attack,
        "review_day": str(eng.days[review].date()),
        "threshold": req.threshold,
        "queue": entries,
        "caught_in_top_k": sum(1 for e in entries if e["simulated_theft"]),
        "top_k": req.top_k,
        "n_thieves": len(cols),
        "thieves": thieves,
    }