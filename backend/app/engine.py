import numpy as np
import pandas as pd

ATTACKS = ("scale", "daily_random", "peak_cut", "flat_cap")


class Engine:
    """Daily under-consumption detector built on a weather-aware baseline."""

    def __init__(self, hourly_path):
        df = pd.read_parquet(hourly_path)
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        start = df["timestamp"].min().normalize()
        end = df["timestamp"].max().normalize() + pd.Timedelta(hours=23)
        self.idx = pd.date_range(start, end, freq="h")
        self.n_days = len(self.idx) // 24
        self.houses = sorted(int(h) for h in df["house_id"].unique())
        self.nh = len(self.houses)

        def piv(col):
            return (df.pivot(index="timestamp", columns="house_id", values=col)
                      .reindex(self.idx)[self.houses].values)

        self.A = piv("usage_kw")
        self.E = piv("expected_kw")
        self.hod = self.idx.hour.values
        self.days = self.idx[::24]
        self.caps = np.nanmedian(self.A, axis=0)

        roll = self._roll(self.A)
        self.med = roll.median()
        self.mad = ((roll - self.med).abs().median() * 1.4826).clip(lower=0.05)
        self.z_honest = ((roll - self.med) / self.mad).values

    def _daily_logr(self, A_):
        valid = np.isfinite(A_) & np.isfinite(self.E)
        n, nh = self.n_days, self.nh
        a = np.where(valid, A_, 0.0).reshape(n, 24, nh).sum(axis=1)
        e = np.where(valid, self.E, 0.0).reshape(n, 24, nh).sum(axis=1)
        nv = valid.reshape(n, 24, nh).sum(axis=1)
        lr = np.log((a + 0.1) / (e + 0.1))
        lr[nv < 16] = np.nan
        return lr

    def _roll(self, A_):
        return pd.DataFrame(self._daily_logr(A_)).rolling(7, min_periods=4).mean()

    def score(self, A_):
        roll = self._roll(A_)
        return ((roll - self.med) / self.mad).values

    @staticmethod
    def _attack(kind, a, hod_seg, cap, strength, rng):
        keep = 1.0 - strength
        if kind == "scale":
            return a * keep
        if kind == "daily_random":
            d = np.arange(len(a)) // 24
            f = np.clip(rng.uniform(keep - 0.25, keep + 0.25, d.max() + 1), 0.05, 1.0)
            return a * f[d]
        if kind == "peak_cut":
            out = a.copy()
            out[(hod_seg >= 17) & (hod_seg <= 22)] *= keep
            return out
        if kind == "flat_cap":
            return np.minimum(a, cap)
        raise ValueError("unknown attack: " + str(kind))

    def inject(self, kind, house_cols, start_day, length, strength, rng):
        if start_day < 0 or start_day + length > self.n_days:
            raise ValueError("theft window is outside the data range")
        A2 = self.A.copy()
        seg = slice(start_day * 24, (start_day + length) * 24)
        for c in house_cols:
            a = self.A[seg, c].copy()
            A2[seg, c] = self._attack(kind, a, self.hod[seg], self.caps[c], strength, rng)
        return A2

    def queue(self, z, day, top_k=3):
        zd = z[day]
        cand = np.where(np.isfinite(zd))[0]
        order = cand[np.argsort(zd[cand])]
        return [{"house_id": self.houses[c], "col": int(c), "z": round(float(zd[c]), 2)}
                for c in order[:top_k]]

    def week_summary(self, A_, c, day):
        d0 = max(day - 6, 0)
        seg = slice(d0 * 24, (day + 1) * 24)
        valid = np.isfinite(A_[seg, c]) & np.isfinite(self.E[seg, c])
        act = float(A_[seg, c][valid].sum())
        exp = float(self.E[seg, c][valid].sum())
        return {
            "actual_kwh": round(act, 1),
            "expected_kwh": round(exp, 1),
            "diff_pct": round(100 * (act / exp - 1), 1) if exp > 0 else None,
            "valid_hours": int(valid.sum()),
        }