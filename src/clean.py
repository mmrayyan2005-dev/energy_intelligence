import hashlib
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(r"D:\energy-intelligence")
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
REP = ROOT / "reports"
HOUSE_DIR = RAW / "energy" / "rewdp_dataset" / "Peshawar"
WEATHER = RAW / "weather" / "weather_dataset" / "Peshawar.csv"
META = RAW / "metadata_ultimate.xlsx"

HOUSES = list(range(21, 31))
ZERO_RUN_MIN = 60   # minutes of exact 0.0 in a row => meter offline
MIN_VALID_MIN = 45  # valid minutes needed to keep an hour

OUT.mkdir(parents=True, exist_ok=True)
REP.mkdir(parents=True, exist_ok=True)


def md5(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


print("== duplicate file check ==")
for n in HOUSES:
    a = HOUSE_DIR / f"House{n}.csv"
    b = HOUSE_DIR / f"peshawar_House{n}.csv"
    if a.exists() and b.exists():
        print(n, "identical" if md5(a) == md5(b) else "DIFFERENT")
    else:
        print(n, "file missing:", a.exists(), b.exists())

print("\n== weather ==")
w = pd.read_csv(WEATHER)
w["datetime"] = pd.to_datetime(w["datetime"], format="ISO8601")
w = w.sort_values("datetime").drop_duplicates("datetime").set_index("datetime")
w.columns = [c.lower().replace(" ", "_") for c in w.columns]
w = w.asfreq("h")
print("hourly rows:", len(w), "| missing temperature:", int(w["temperature"].isna().sum()))
print("range:", w.index.min(), "->", w.index.max())

print("\n== houses ==")
report = []
frames = []
for n in HOUSES:
    df = pd.read_csv(HOUSE_DIR / f"House{n}.csv", usecols=["datetime", "Usage (kW)"])
    raw_rows = len(df)
    df["datetime"] = pd.to_datetime(df["datetime"], format="ISO8601")
    df = df.sort_values("datetime")
    dups = int(df["datetime"].duplicated().sum())
    df = df.drop_duplicates("datetime").set_index("datetime")
    u = df["Usage (kW)"].astype(float)

    full = pd.date_range(u.index.min(), u.index.max(), freq="min")
    u = u.reindex(full)
    gap_min = len(full) - len(df)
    nan_min = int(u.isna().sum())

    z = (u == 0).astype(int)
    grp = (z != z.shift()).cumsum()
    run_len = z.groupby(grp).transform("sum")
    zero_off = (z == 1) & (run_len >= ZERO_RUN_MIN)
    zero_off_min = int(zero_off.sum())

    valid = u.where(~zero_off)
    hourly = pd.DataFrame({
        "usage_kw": valid.resample("h").mean(),
        "valid_min": valid.resample("h").count(),
    })
    hourly.loc[hourly["valid_min"] < MIN_VALID_MIN, "usage_kw"] = np.nan
    hourly.index.name = "timestamp"
    hourly = hourly.join(w, how="left")
    hourly.insert(0, "house_id", n)
    frames.append(hourly.reset_index())

    report.append({
        "house_id": n,
        "start": u.index.min(),
        "end": u.index.max(),
        "raw_rows": raw_rows,
        "dup_timestamps": dups,
        "gap_minutes": gap_min,
        "other_nan_min": nan_min - gap_min,
        "zero_offline_min": zero_off_min,
        "hours": len(hourly),
        "hours_valid": int(hourly["usage_kw"].notna().sum()),
        "valid_pct": round(100 * hourly["usage_kw"].notna().mean(), 1),
        "mean_kw": round(hourly["usage_kw"].mean(), 3),
        "max_kw": round(hourly["usage_kw"].max(), 3),
    })
    print("done house", n)

rep = pd.DataFrame(report)
allh = pd.concat(frames, ignore_index=True)
allh.to_parquet(OUT / "hourly_usage.parquet", index=False)
rep.to_csv(REP / "cleaning_report.csv", index=False)

print("\n== cleaning report ==")
print(rep.to_string(index=False))
print("\nhourly_usage.parquet rows:", len(allh), "| columns:", list(allh.columns))

print("\n== metadata (Peshawar) ==")
m = pd.read_excel(META)
m.columns = [str(c).replace("\n", " ").strip() for c in m.columns]
m = m[m["City"].astype(str).str.strip().str.lower() == "peshawar"].copy()
m["house_id"] = m["House"].astype(str).str.extract(r"(\d+)")[0].astype(int)
m.to_csv(OUT / "house_metadata_peshawar.csv", index=False)
print("Peshawar houses in metadata:", sorted(m["house_id"].tolist()))