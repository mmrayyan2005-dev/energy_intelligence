from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.model_selection import GroupKFold
from sklearn.metrics import mean_absolute_error, r2_score

ROOT = Path(r"D:\energy-intelligence")
OUT = ROOT / "data" / "processed"
REP = ROOT / "reports"

WCOLS = ["temperature", "humidity", "dew", "precipitation",
         "wind_speed", "pressure", "solar_radiation", "uv_index"]
CAL = ["hour", "dow"]
WX = CAL + WCOLS + ["temp_24h", "temp_72h", "temp_max_24h"]

df = pd.read_parquet(OUT / "hourly_usage.parquet")
df["timestamp"] = pd.to_datetime(df["timestamp"])

# weather features built once on the hourly weather series
w = (df.drop_duplicates("timestamp").set_index("timestamp")
       .sort_index()[WCOLS].asfreq("h"))
fw = pd.DataFrame(index=w.index)
fw["temp_24h"] = w["temperature"].rolling(24, min_periods=12).mean()
fw["temp_72h"] = w["temperature"].rolling(72, min_periods=24).mean()
fw["temp_max_24h"] = w["temperature"].rolling(24, min_periods=12).max()
df = df.merge(fw.reset_index(), on="timestamp", how="left")

df["hour"] = df["timestamp"].dt.hour
df["dow"] = df["timestamp"].dt.dayofweek
df = df.dropna(subset=["usage_kw", "temperature"]).copy()
t0 = df["timestamp"].min()
df["week_id"] = (df["timestamp"] - t0).dt.days // 7


def make_model():
    return lgb.LGBMRegressor(
        n_estimators=300, learning_rate=0.05, num_leaves=15,
        min_child_samples=40, subsample=0.8, subsample_freq=1,
        colsample_bytree=0.8, n_jobs=2, verbose=-1, random_state=42,
    )


rows, store, imps = [], [], []
for h, g in df.groupby("house_id"):
    g = g.sort_values("timestamp").reset_index(drop=True)
    y = g["usage_kw"].values
    oof = {k: np.full(len(g), np.nan) for k in ("mean", "hour", "cal", "wx")}

    for tr, te in GroupKFold(n_splits=5).split(g, y, groups=g["week_id"]):
        gtr, gte = g.iloc[tr], g.iloc[te]
        oof["mean"][te] = y[tr].mean()
        hp = gtr.groupby("hour")["usage_kw"].mean()
        oof["hour"][te] = gte["hour"].map(hp).values
        for key, cols in (("cal", CAL), ("wx", WX)):
            m = make_model()
            m.fit(gtr[cols], y[tr])
            oof[key][te] = m.predict(gte[cols])

    mae = {k: mean_absolute_error(y, v) for k, v in oof.items()}
    rows.append({
        "house_id": h,
        "hours": len(g),
        "mean_kw": round(y.mean(), 3),
        "mae_mean": round(mae["mean"], 3),
        "mae_hour": round(mae["hour"], 3),
        "mae_cal": round(mae["cal"], 3),
        "mae_wx": round(mae["wx"], 3),
        "gain_vs_hour_%": round(100 * (mae["hour"] - mae["wx"]) / mae["hour"], 1),
        "gain_vs_cal_%": round(100 * (mae["cal"] - mae["wx"]) / mae["cal"], 1),
        "r2_wx": round(r2_score(y, oof["wx"]), 3),
    })
    store.append(pd.DataFrame({
        "timestamp": g["timestamp"], "house_id": h, "usage_kw": y,
        "expected_kw": oof["wx"], "residual_kw": y - oof["wx"],
    }))

    m = make_model()
    m.fit(g[WX], y)
    imp = pd.Series(m.booster_.feature_importance("gain"), index=WX)
    imps.append(imp / imp.sum())
    print("done house", h)

tab = pd.DataFrame(rows)
tab.to_csv(REP / "baseline_results.csv", index=False)
pd.concat(store, ignore_index=True).to_parquet(
    OUT / "expected_usage_oof.parquet", index=False)

print("\n== out-of-fold results (MAE in kW; lower is better) ==")
print(tab.to_string(index=False))
print("\n== average feature importance (share of gain) ==")
print(pd.concat(imps, axis=1).mean(axis=1).sort_values(ascending=False).round(3).head(8))