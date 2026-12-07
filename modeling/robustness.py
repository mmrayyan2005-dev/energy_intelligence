from pathlib import Path
import numpy as np
import pandas as pd
import lightgbm as lgb
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut
from sklearn.metrics import mean_absolute_error

ROOT = Path(r"D:\energy-intelligence")
OUT = ROOT / "data" / "processed"
REP = ROOT / "reports"

WCOLS = ["temperature", "humidity", "dew", "precipitation",
         "wind_speed", "pressure", "solar_radiation", "uv_index"]
CAL = ["hour", "dow"]
FULL = CAL + WCOLS + ["temp_24h", "temp_72h", "temp_max_24h"]
CORE = CAL + ["temperature", "humidity", "solar_radiation",
              "temp_24h", "temp_72h", "temp_max_24h"]

df = pd.read_parquet(OUT / "hourly_usage.parquet")
df["timestamp"] = pd.to_datetime(df["timestamp"])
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
df["month_id"] = df["timestamp"].dt.strftime("%Y-%m")


def make_model():
    return lgb.LGBMRegressor(
        n_estimators=300, learning_rate=0.05, num_leaves=15,
        min_child_samples=40, subsample=0.8, subsample_freq=1,
        colsample_bytree=0.8, n_jobs=2, verbose=-1, random_state=42,
    )


def cv_mae(g, y, splits):
    p_hour = np.full(len(g), np.nan)
    p_full = np.full(len(g), np.nan)
    p_core = np.full(len(g), np.nan)
    for tr, te in splits:
        gtr, gte = g.iloc[tr], g.iloc[te]
        hp = gtr.groupby("hour")["usage_kw"].mean()
        p_hour[te] = gte["hour"].map(hp).values
        for arr, cols in ((p_full, FULL), (p_core, CORE)):
            m = make_model()
            m.fit(gtr[cols], y[tr])
            arr[te] = m.predict(gte[cols])
    return [mean_absolute_error(y, p) for p in (p_hour, p_full, p_core)]


def gain(base, x):
    return round(100 * (base - x) / base, 1)


rows = []
for h, g in df.groupby("house_id"):
    g = g.sort_values("timestamp").reset_index(drop=True)
    y = g["usage_kw"].values
    wk = list(GroupKFold(n_splits=5).split(g, y, groups=g["week_id"]))
    mo = list(LeaveOneGroupOut().split(g, y, groups=g["month_id"]))
    hw, fw_, cw = cv_mae(g, y, wk)
    hm, fm, cm = cv_mae(g, y, mo)
    rows.append({
        "house_id": h,
        "full_week_%": gain(hw, fw_),
        "core_week_%": gain(hw, cw),
        "full_month_%": gain(hm, fm),
        "core_month_%": gain(hm, cm),
    })
    print("done house", h)

tab = pd.DataFrame(rows)
tab.to_csv(REP / "robustness_results.csv", index=False)
print("\n== MAE gain vs hour-profile baseline (%), same test for both ==")
print(tab.to_string(index=False))
print("\nmedian across houses:")
print(tab.drop(columns="house_id").median().round(1).to_string())