from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.stats import spearmanr

ROOT = Path(r"D:\energy-intelligence")
FIG = ROOT / "reports" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

df = pd.read_parquet(ROOT / "data" / "processed" / "hourly_usage.parquet")
df["timestamp"] = pd.to_datetime(df["timestamp"])
df["hour"] = df["timestamp"].dt.hour
df["month_s"] = df["timestamp"].dt.strftime("%Y-%m")


def season(m):
    if m in (6, 7, 8):
        return "summer (Jun-Aug)"
    if m in (12, 1, 2):
        return "winter (Dec-Feb)"
    return "other months"


df["season"] = df["timestamp"].dt.month.map(season)
# usage relative to each house's own average, so big homes do not dominate
df["rel"] = df["usage_kw"] / df.groupby("house_id")["usage_kw"].transform("mean")

# 1) daily load profile by season
prof = (
    df.groupby(["season", "house_id", "hour"])["rel"].mean()
    .groupby(level=["season", "hour"]).mean()
    .unstack("season")
)
ax = prof.plot(figsize=(9, 5), marker="o")
ax.set_xlabel("Hour of day")
ax.set_ylabel("Usage relative to house average")
ax.set_title("Average daily load profile by season (10 Peshawar houses)")
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(FIG / "1_load_profile_by_season.png", dpi=130)
plt.close()

# 2) usage vs temperature
d2 = df.dropna(subset=["rel", "temperature"]).copy()
d2["tbin"] = (np.floor(d2["temperature"] / 2) * 2).astype(int)
agg = d2.groupby(["house_id", "tbin"])["rel"].agg(["mean", "count"])
agg = agg[agg["count"] >= 50]
resp = agg["mean"].groupby(level="tbin").mean()
nh = agg["mean"].groupby(level="tbin").count()
resp = resp[nh >= 3]
fig, ax = plt.subplots(figsize=(9, 5))
ax.plot(resp.index, resp.values, marker="o")
ax.set_xlabel("Temperature (C), 2-degree bins")
ax.set_ylabel("Usage relative to house average")
ax.set_title("How usage responds to temperature")
ax.grid(alpha=0.3)
plt.tight_layout()
plt.savefig(FIG / "2_usage_vs_temperature.png", dpi=130)
plt.close()

# 3) data validity heatmap
cov = df.groupby(["house_id", "month_s"])["usage_kw"].apply(
    lambda s: 100 * s.notna().mean()
).unstack()
fig, ax = plt.subplots(figsize=(11, 5))
im = ax.imshow(cov.values, aspect="auto", vmin=0, vmax=100, cmap="viridis")
ax.set_yticks(range(len(cov.index)))
ax.set_yticklabels(cov.index)
ax.set_xticks(range(len(cov.columns)))
ax.set_xticklabels(cov.columns, rotation=60, ha="right")
ax.set_ylabel("House")
ax.set_title("Valid data by house and month")
fig.colorbar(im, label="% of hours with a valid reading")
plt.tight_layout()
plt.savefig(FIG / "3_data_validity_heatmap.png", dpi=130)
plt.close()

# 4) monthly mean per house
mm = df.groupby(["month_s", "house_id"])["usage_kw"].mean().unstack()
ax = mm.plot(figsize=(11, 5), marker="o")
ax.set_xlabel("Month")
ax.set_ylabel("Mean usage (kW)")
ax.set_title("Monthly average usage per house")
ax.legend(ncol=5, fontsize=8, title="House")
ax.grid(alpha=0.3)
plt.xticks(rotation=60)
plt.tight_layout()
plt.savefig(FIG / "4_monthly_mean_per_house.png", dpi=130)
plt.close()

# per-house summary table
rows = []
for h, g in df.groupby("house_id"):
    v = g["usage_kw"].dropna()
    gg = g.dropna(subset=["usage_kw", "temperature"])
    rho, p = spearmanr(gg["temperature"], gg["usage_kw"])
    summer = g.loc[g["season"].str.startswith("summer"), "usage_kw"].mean()
    winter = g.loc[g["season"].str.startswith("winter"), "usage_kw"].mean()
    hr = g.groupby("hour")["usage_kw"].mean()
    rows.append({
        "house_id": h,
        "valid_hours": len(v),
        "mean_kw": round(v.mean(), 3),
        "p95_kw": round(v.quantile(0.95), 3),
        "max_kw": round(v.max(), 3),
        "load_factor": round(v.mean() / v.max(), 3),
        "peak_hour": int(hr.idxmax()),
        "summer_kw": round(summer, 3),
        "winter_kw": round(winter, 3),
        "rho_temp": round(rho, 3),
        "p_value": f"{p:.2g}",
    })
tab = pd.DataFrame(rows)
tab.to_csv(ROOT / "reports" / "eda_summary.csv", index=False)
print(tab.to_string(index=False))
print("\nfigures saved in:", FIG)