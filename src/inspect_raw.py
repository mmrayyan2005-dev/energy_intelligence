from pathlib import Path
import pandas as pd

RAW = Path(r"D:\energy-intelligence\data\raw")
HOUSE_DIR = RAW / "energy" / "rewdp_dataset" / "Peshawar"
WEATHER = RAW / "weather" / "weather_dataset" / "Peshawar.csv"
META = RAW / "metadata_ultimate.xlsx"

pd.set_option("display.width", 200)
pd.set_option("display.max_columns", 60)


def find_time_col(df):
    for c in df.columns:
        if any(k in str(c).lower() for k in ("time", "date", "stamp")):
            return c
    return None


def describe(path, show_stats=True):
    df = pd.read_csv(path)
    print("=" * 70)
    print(path.name, "| shape:", df.shape)
    print("columns:", list(df.columns))
    print(df.head(3).to_string())
    print(df.tail(2).to_string())

    miss = df.isna().sum()
    if miss.sum() == 0:
        print("missing values: none")
    else:
        print("missing values per column:")
        print(miss[miss > 0].to_string())

    tc = find_time_col(df)
    if tc is None:
        print("time column: not found by name")
    else:
        t = pd.to_datetime(df[tc], errors="coerce")
        print("time column:", tc, "| unparsed:", int(t.isna().sum()))
        print("range:", t.min(), "->", t.max())
        step = t.dropna().sort_values().diff().dropna()
        if len(step):
            print("median step:", step.median())
            print("most common steps:")
            print(step.value_counts().head(3).to_string())
        print("duplicate timestamps:", int(t.duplicated().sum()))

    if show_stats:
        print("numeric summary:")
        print(df.describe().T.to_string())
    return df


print("##### HOUSES #####")
for f in sorted(HOUSE_DIR.glob("*.csv")):
    describe(f)

print("\n##### WEATHER #####")
describe(WEATHER)

print("\n##### METADATA #####")
sheets = pd.read_excel(META, sheet_name=None)
for name, sdf in sheets.items():
    print("=" * 70)
    print("sheet:", name, "| shape:", sdf.shape)
    print(sdf.head(10).to_string())