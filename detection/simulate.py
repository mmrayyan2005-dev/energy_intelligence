from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import roc_auc_score

ROOT = Path(r"D:\energy-intelligence")
OUT = ROOT / "data" / "processed"
REP = ROOT / "reports"
EXP = OUT / "expected_usage_final.parquet"

CORE = ["hour", "dow", "temperature", "humidity", "solar_radiation",
        "temp_24h", "temp_72h", "temp_max_24h"]
L = 45                    # theft window length in days
N_SIMS = 400
ZS = [2.5, 3.5, 4.5]      # alert thresholds
TYPES = ["scale", "daily_random", "peak_cut", "flat_cap"]


def make_model():
    return lgb.LGBMRegressor(
        n_estimators=300, learning_rate=0.05, num_leaves=15,
        min_child_samples=40, subsample=0.8, subsample_freq=1,
        colsample_bytree=0.8, n_jobs=2, verbose=-1, random_state=42,
    )


def build_expected():
    df = pd.read_parquet(OUT / "hourly_usage.parquet")
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    wc = ["temperature", "humidity", "solar_radiation"]
    w = (df.drop_duplicates("timestamp").set_index("timestamp")
           .sort_index()[wc].asfreq("h"))
    fw = pd.DataFrame(index=w.index)
    fw["temp_24h"] = w["temperature"].rolling(24, min_periods=12).mean()
    fw["temp_72h"] = w["temperature"].rolling(72, min_periods=24).mean()
    fw["temp_max_24h"] = w["temperature"].rolling(24, min_periods=12).max()
    df = df.merge(fw.reset_index(), on="timestamp", how="left")
    df["hour"] = df["timestamp"].dt.hour
    df["dow"] = df["timestamp"].dt.dayofweek
    df = df.dropna(subset=["usage_kw", "temperature"]).copy()
    df["month_id"] = df["timestamp"].dt.strftime("%Y-%m")
    parts = []
    for h, g in df.groupby("house_id"):
        g = g.sort_values("timestamp").reset_index(drop=True)
        y = g["usage_kw"].values
        pred = np.full(len(g), np.nan)
        for tr, te in LeaveOneGroupOut().split(g, y, groups=g["month_id"]):
            m = make_model()
            m.fit(g.iloc[tr][CORE], y[tr])
            pred[te] = m.predict(g.iloc[te][CORE])
        parts.append(pd.DataFrame({
            "timestamp": g["timestamp"], "house_id": h, "usage_kw": y,
            "expected_kw": np.clip(pred, 0.0, None),
        }))
        print("baseline done house", h)
    out = pd.concat(parts, ignore_index=True)
    out.to_parquet(EXP, index=False)
    return out


df = pd.read_parquet(EXP) if EXP.exists() else build_expected()
df["timestamp"] = pd.to_datetime(df["timestamp"])

# ---- hourly arrays on a complete grid: rows = hours, columns = houses
start = df["timestamp"].min().normalize()
end = df["timestamp"].max().normalize() + pd.Timedelta(hours=23)
idx = pd.date_range(start, end, freq="h")
n_days = len(idx) // 24
houses = sorted(df["house_id"].unique())
nh = len(houses)
A = df.pivot(index="timestamp", columns="house_id",
             values="usage_kw").reindex(idx)[houses].values
E = df.pivot(index="timestamp", columns="house_id",
             values="expected_kw").reindex(idx)[houses].values
hod = idx.hour.values
caps = np.nanmedian(A, axis=0)


def daily_logr(A_, E_):
    valid = np.isfinite(A_) & np.isfinite(E_)
    a = np.where(valid, A_, 0.0).reshape(n_days, 24, nh).sum(axis=1)
    e = np.where(valid, E_, 0.0).reshape(n_days, 24, nh).sum(axis=1)
    nv = valid.reshape(n_days, 24, nh).sum(axis=1)
    lr = np.log((a + 0.1) / (e + 0.1))
    lr[nv < 16] = np.nan
    return lr


def attack(kind, a, hod_seg, cap, rng):
    if kind == "scale":
        return a * rng.uniform(0.3, 0.8)
    if kind == "daily_random":
        d = np.arange(len(a)) // 24
        f = rng.uniform(0.2, 0.9, d.max() + 1)
        return a * f[d]
    if kind == "peak_cut":
        out = a.copy()
        out[(hod_seg >= 17) & (hod_seg <= 22)] *= 0.2
        return out
    return np.minimum(a, cap)   # flat_cap


# ---- honest reference: each house's normal range of the 7-day log-ratio
roll_h = pd.DataFrame(daily_logr(A, E)).rolling(7, min_periods=4).mean()
med = roll_h.median()
mad = ((roll_h - med).abs().median() * 1.4826).clip(lower=0.05)
z_h = ((roll_h - med) / mad).values
print("honest house-days with a score:", int(np.isfinite(z_h).sum()))

# ---- simulations
rng = np.random.default_rng(42)
recs, p3 = [], []
sc = {t: [] for t in TYPES}
lb = {t: [] for t in TYPES}

for s in range(N_SIMS):
    kind = TYPES[s % len(TYPES)]
    S = int(rng.integers(30, n_days - L - 8))
    thieves = rng.choice(nh, size=3, replace=False)
    seg = slice(S * 24, (S + L) * 24)

    A2 = A.copy()
    for c in thieves:
        A2[seg, c] = attack(kind, A[seg, c].copy(), hod[seg], caps[c], rng)

    roll_s = pd.DataFrame(daily_logr(A2, E)).rolling(7, min_periods=4).mean()
    z_s = ((roll_s - med) / mad).values

    lab = np.zeros((n_days, nh), dtype=bool)
    lab[S:S + L, thieves] = True
    keep = np.isfinite(z_s)
    keep[S + L:S + L + 6, thieves] = False   # days still tainted by the window
    sc[kind].append(-z_s[keep])
    lb[kind].append(lab[keep])

    for c in thieves:
        before = np.nansum(A[seg, c])
        after = np.nansum(A2[seg, c])
        stolen = 1 - after / before if before > 0 else np.nan
        zc = z_s[S:S + L, c]
        for Z in ZS:
            hit = np.isfinite(zc) & (zc <= -Z)
            recs.append({
                "kind": kind, "Z": Z, "stolen": stolen,
                "valid_window": bool(np.isfinite(zc).any()),
                "detected": bool(hit.any()),
                "delay": int(hit.argmax()) if hit.any() else np.nan,
            })

    # inspection queue 3 weeks into the window: visit the 3 most suspicious
    zd = z_s[S + 21]
    cand = np.where(np.isfinite(zd))[0]
    if len(cand) >= 5:
        top = cand[np.argsort(zd[cand])][:3]
        p3.append({"kind": kind,
                   "p3": np.isin(top, thieves).sum() / 3,
                   "rand": np.isin(cand, thieves).mean()})

rec = pd.DataFrame(recs)
rec = rec[rec["valid_window"]]
pp = pd.DataFrame(p3)

# ---- Table A: per attack type at Z = 3.5
r35 = rec[rec["Z"] == 3.5]
rows = []
for t in TYPES:
    r = r35[r35["kind"] == t]
    auc = roc_auc_score(np.concatenate(lb[t]), np.concatenate(sc[t]))
    p = pp[pp["kind"] == t]
    rows.append({
        "attack": t,
        "stolen_%": round(100 * r["stolen"].mean(), 1),
        "AUC": round(auc, 3),
        "detected_%": round(100 * r["detected"].mean(), 1),
        "median_delay_days": r.loc[r["detected"], "delay"].median(),
        "precision_at_3": round(p["p3"].mean(), 2),
        "random_at_3": round(p["rand"].mean(), 2),
    })
tab_a = pd.DataFrame(rows)

# ---- Table B: alert threshold trade-off
valid = np.isfinite(z_h)
rows = []
for Z in ZS:
    r = rec[rec["Z"] == Z]
    fa = ((z_h <= -Z) & valid).sum() / valid.sum() * 30
    rows.append({
        "threshold_z": Z,
        "false_alert_days_per_house_month": round(fa, 2),
        "detected_%": round(100 * r["detected"].mean(), 1),
        "median_delay_days": r.loc[r["detected"], "delay"].median(),
    })
tab_b = pd.DataFrame(rows)

# ---- Table C: detection by how much was stolen (Z = 3.5)
r = r35.dropna(subset=["stolen"]).copy()
r["stolen_bucket"] = pd.cut(
    r["stolen"], [-1, 0.1, 0.2, 0.3, 0.5, 1.0],
    labels=["<10%", "10-20%", "20-30%", "30-50%", ">50%"])
tab_c = r.groupby("stolen_bucket", observed=True).agg(
    detected_pct=("detected", lambda x: round(100 * x.mean(), 1)),
    episodes=("detected", "size"),
).reset_index()

tab_a.to_csv(REP / "detection_by_attack.csv", index=False)
tab_b.to_csv(REP / "detection_by_threshold.csv", index=False)
tab_c.to_csv(REP / "detection_by_stolen_share.csv", index=False)

print("\n== A) by attack type (alert threshold z = 3.5, SIMULATED theft) ==")
print(tab_a.to_string(index=False))
print("\n== B) alert threshold trade-off ==")
print(tab_b.to_string(index=False))
print("\n== C) detection by share of electricity stolen (z = 3.5) ==")
print(tab_c.to_string(index=False))