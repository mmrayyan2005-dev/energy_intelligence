from pathlib import Path
import numpy as np
from app.engine import Engine

eng = Engine(Path(__file__).parent / "data" / "hourly.parquet")

valid = np.isfinite(eng.z_honest)
print("honest house-days with a score:", int(valid.sum()), "(Stage 6 printed 3284)")
for Z in (2.5, 3.5, 4.5):
    fa = ((eng.z_honest <= -Z) & valid).sum() / valid.sum() * 30
    print("z =", Z, "-> false alert days per house-month:", round(fa, 2))
print("(Stage 6 printed 1.10, 0.58, 0.37)")

rng = np.random.default_rng(1)
thieves = [0, 3, 6]
start, length = 120, 45
A2 = eng.inject("scale", thieves, start, length, 0.5, rng)
z = eng.score(A2)
print("\nscenario: 50% theft in houses", [eng.houses[c] for c in thieves],
      "starting", eng.days[start].date())
for c in thieves:
    zc = z[start:start + length, c]
    hit = np.isfinite(zc) & (zc <= -3.5)
    print("house", eng.houses[c], "first alert after (days):",
          int(hit.argmax()) if hit.any() else None)
day = start + 21
print("queue on", eng.days[day].date(), ":", eng.queue(z, day, 3))
print("week summary for first thief:", eng.week_summary(A2, thieves[0], day))