"""NSBI open SRI dataset – analysis script for the SRI overview paper.

Run from the project root:
    uv run main.py               # full run, opens the HTML pages in the default browser
    uv run main.py --no-browser  # same, without opening the browser

Sections:
    0. Settings
    1. Import dataset
    2. Check validity of the dataset
    3. Statistics summary of the dataset
    4. Verbose print in the terminal
    5. HTML summary page (dataset, variables, validity, missing information)
    6. HTML data table
    7. HTML map
"""

from __future__ import annotations

import argparse
import html
import webbrowser
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

# =====================================================================================================================
# 0. SETTINGS
# =====================================================================================================================
ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "NSBI_SRI_open_dataset.xlsx"
OUT_DIR = ROOT / "outputs"

# The exclusion rules are applied in tools/convert_raw_data_to_sri_dataset.py: every building of the clean dataset is analysed.
MIN_GROUP_SIZE = 10  # groups below this size are reported but not interpreted

KF = {
    "sri_kf1_building_pct": "Energy performance and operation",
    "sri_kf2_user_pct": "Response to user needs",
    "sri_kf3_grid_pct": "Response to the grid",
}
IMPACTS = {
    "sri_impact_energy_efficiency_pct": "Energy efficiency",
    "sri_impact_maintenance_pct": "Maintenance and fault prediction",
    "sri_impact_comfort_pct": "Comfort",
    "sri_impact_convenience_pct": "Convenience",
    "sri_impact_health_wellbeing_pct": "Health, well-being and accessibility",
    "sri_impact_information_pct": "Information to occupants",
    "sri_impact_energy_flexibility_pct": "Energy flexibility and storage",
}
DOMAINS = {
    "sri_domain_heating_pct": "Heating",
    "sri_domain_dhw_pct": "Domestic hot water",
    "sri_domain_cooling_pct": "Cooling",
    "sri_domain_ventilation_pct": "Ventilation",
    "sri_domain_lighting_pct": "Lighting",
    "sri_domain_envelope_pct": "Dynamic envelope",
    "sri_domain_electricity_pct": "Electricity",
    "sri_domain_ev_charging_pct": "EV charging",
    "sri_domain_monitoring_control_pct": "Monitoring and control",
}
SRI_CLASSES = [
    (90, "Class 1 (90–100%)"),
    (80, "Class 2 (80–90%)"),
    (65, "Class 3 (65–80%)"),
    (50, "Class 4 (50–65%)"),
    (35, "Class 5 (35–50%)"),
    (20, "Class 6 (20–35%)"),
    (-1e9, "Class 7 (<20%)"),
]
REQUIRED = [
    "building_id",
    "building_name",
    "country",
    "latitude",
    "longitude",
    "location_precision",
    "location_status",
    "location_comment",
    "building_category",
    "assessed_state",
    "sri_total_pct",
    "sri_class",
    "validation_status",
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-browser", action="store_true", help="do not open the generated HTML pages")
    p.add_argument("--data", type=Path, default=DATA_FILE, help="dataset (Excel)")
    return p.parse_args()


def open_page(path: Path, enabled: bool) -> None:
    print(f"  -> {path.relative_to(ROOT)}")
    if enabled:
        webbrowser.open(path.as_uri())


# =====================================================================================================================
# 1. IMPORT DATASET
# =====================================================================================================================
def load_dataset(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not path.exists():
        raise SystemExit(
            f"Dataset not found: {path}\nCreate it with: uv run python tools/download_raw_data.py, then uv run python tools/convert_raw_data_to_sri_dataset.py (see README)."
        )
    df = pd.read_excel(path, sheet_name="buildings")
    dic = pd.read_excel(path, sheet_name="data_dictionary")
    df["state"] = df["assessed_state"].astype("string").fillna("Not reported").astype(object).str.split(" (", regex=False).str[0]
    df["use_type"] = df["building_category"].eq("Residential").map({True: "Residential", False: "Non-residential"})
    return df, dic


# =====================================================================================================================
# 2. CHECK VALIDITY OF THE DATASET
# =====================================================================================================================
@dataclass
class Check:
    name: str
    level: str  # "OK", "WARNING" or "ERROR"
    n: int
    detail: str = ""


def expected_class(score: float) -> str:
    return next(lab for lim, lab in SRI_CLASSES if score >= lim)


def check_validity(df: pd.DataFrame) -> list[Check]:
    out: list[Check] = []

    def add(name: str, mask: pd.Series | None = None, level: str = "ERROR", detail: str = "", n: int | None = None) -> None:
        if mask is not None:
            n = int(mask.sum())
            ids = df.loc[mask, "building_id"].astype(str).tolist()
            detail = detail or (", ".join(ids[:8]) + (" …" if len(ids) > 8 else ""))
        out.append(Check(name, "OK" if n == 0 else level, n or 0, detail if n else ""))

    miss_cols = [c for c in REQUIRED if c not in df.columns]
    add("Required columns present", n=len(miss_cols), detail=", ".join(miss_cols))
    if miss_cols:
        return out
    add("Unique building IDs", df["building_id"].duplicated(keep=False))
    add("Total SRI score available", df["sri_total_pct"].isna(), level="WARNING")
    add("Total SRI score within 0–100 %", ~df["sri_total_pct"].between(0, 100) & df["sri_total_pct"].notna())
    s = df.dropna(subset=["sri_total_pct", "sri_class"])
    add(
        "SRI class consistent with total score",
        df.index.isin(s.index[s["sri_total_pct"].map(expected_class) != s["sri_class"]]),
        level="WARNING",
    )
    v = df[list(KF)]
    add("Key functionality scores within 0–100 %", ((v < 0) | (v > 100)).any(axis=1))
    flex = "sri_impact_energy_flexibility_pct"  # may be negative (uncontrolled EV charging)
    v = df[[c for c in IMPACTS if c != flex]]
    add(
        "Impact scores within 0–100 % (energy flexibility may be negative)",
        ((v < 0) | (v > 100)).any(axis=1) | ~df[flex].between(-100, 100) & df[flex].notna(),
    )
    v = df[list(DOMAINS)]
    add("Domain scores within −100–100 % (EV charging may be negative)", ((v < -100) | (v > 100)).any(axis=1))
    k = df[list(KF)]
    add("Key functionalities all reported or all missing", k.notna().any(axis=1) & k.isna().any(axis=1), level="WARNING")
    add("Coordinates available", df[["latitude", "longitude"]].isna().any(axis=1))
    add(
        "Coordinates within Europe (lat 34–72, lon −25–45)",
        ~(df["latitude"].between(34, 72) & df["longitude"].between(-25, 45)) & df["latitude"].notna(),
        level="WARNING",
    )
    add("Location status documented", df["location_status"].isna() | df["location_comment"].isna())
    cc = df["location_precision"].eq("Anonymised (country only)")
    whole = (
        df["notes"].astype("string").fillna("").astype(object).str.contains("applies to the whole country")
    )  # e.g. Denmark = 5A everywhere
    add(
        "No climate zone for country-level positions (unless one zone covers the country)",
        cc & df["ashrae_climate_zone"].notna() & ~whole,
        level="WARNING",
    )
    add("Reference year plausible (1800–2030)", ~df["reference_year"].between(1800, 2030) & df["reference_year"].notna())
    add("Building category reported", df["building_category"].isna(), level="WARNING")
    add("Source reference available", df["main_reference"].isna())
    add("Not yet validated by a human", ~df["validation_status"].astype(str).str.startswith("Validated by"), level="WARNING")
    return out


# =====================================================================================================================
# 3. STATISTICS SUMMARY OF THE DATASET
# =====================================================================================================================
def describe(x: pd.Series) -> dict:
    x = x.dropna()
    if x.empty:
        return {"n": 0}
    return {
        "n": len(x),
        "median": x.median(),
        "q1": x.quantile(0.25),
        "q3": x.quantile(0.75),
        "mean": x.mean(),
        "min": x.min(),
        "max": x.max(),
        "share_le_0": (x <= 0).mean() * 100,
    }


def group_table(s: pd.DataFrame, col: str) -> pd.DataFrame:
    g = s.groupby(col, dropna=False)["sri_total_pct"]
    t = pd.DataFrame({"n": g.size(), "median": g.median(), "q1": g.quantile(0.25), "q3": g.quantile(0.75), "mean": g.mean()})
    t["interpreted"] = t["n"] >= MIN_GROUP_SIZE
    return t.sort_values("n", ascending=False).round(1)


def summarise(df: pd.DataFrame) -> dict:
    scores = {"Total SRI score": describe(df["sri_total_pct"])}
    scores |= {f"KF – {v}": describe(df[k]) for k, v in KF.items()}
    scores |= {f"Impact – {v}": describe(df[k]) for k, v in IMPACTS.items()}
    scores |= {f"Domain – {v}": describe(df[k]) for k, v in DOMAINS.items()}
    missing = pd.DataFrame({"missing": df.isna().sum(), "missing_pct": (df.isna().mean() * 100).round(1)})
    k = df.dropna(subset=list(KF))
    return {
        "n_buildings": len(df),
        "n_countries": df["country"].nunique(),
        "kf_n": len(k),
        "scores": pd.DataFrame(scores).T.round(1),
        "classes": df["sri_class"].value_counts().sort_index(),
        "grid_lowest_share": (k[list(KF)].idxmin(axis=1) == "sri_kf3_grid_pct").mean() * 100 if len(k) else float("nan"),
        "groups": {
            c: group_table(df, c)
            for c in [
                "country",
                "building_category",
                "use_type",
                "construction_period",
                "state",
                "floor_area_category",
                "ashrae_climate_zone",
            ]
        },
        "location": df["location_status"].value_counts(),
        "validation": df["validation_status"].value_counts(),
        "missing": missing,
    }


# =====================================================================================================================
# 4. VERBOSE PRINT IN THE TERMINAL
# =====================================================================================================================
def print_report(checks: list[Check], st: dict) -> None:
    line = "=" * 100
    print(f"\n{line}\nNSBI OPEN SRI DATASET – SUMMARY ({datetime.now():%Y-%m-%d %H:%M})\n{line}")
    print(f"Buildings analysed        : {st['n_buildings']} in {st['n_countries']} countries")
    print(f"\n--- Validity checks {'-' * 80}")
    for c in checks:
        print(f"  [{c.level:7}] {c.name:<80} n = {c.n:<4} {c.detail[:60]}")
    print(f"\n--- Scores (missing values excluded) {'-' * 62}")
    print(st["scores"][["n", "median", "q1", "q3", "mean", "min", "max"]].to_string())
    print(
        f"\nResponse to the grid is the lowest key functionality in {st['grid_lowest_share']:.1f} % of the buildings "
        "with key functionality scores."
    )
    print(f"\n--- SRI classes {'-' * 84}\n{st['classes'].to_string()}")
    for col in ["country", "building_category", "construction_period"]:
        t = st["groups"][col]
        print(f"\n--- Total SRI per {col} (groups with n < {MIN_GROUP_SIZE} not interpreted) {'-' * 30}")
        print(t.to_string())
    print(f"\n--- Location status {'-' * 80}\n{st['location'].to_string()}")
    print(f"\n--- Validation status (database) {'-' * 67}\n{st['validation'].to_string()}")
    print(line)


# =====================================================================================================================
# 5. HTML SUMMARY PAGE
# =====================================================================================================================
CSS = """
body{font-family:Segoe UI,Arial,sans-serif;margin:24px auto;max-width:1200px;color:#222;padding:0 16px}
h1{color:#2c3e50}h2{color:#34495e;border-bottom:2px solid #ddd;padding-bottom:4px;margin-top:32px}
table{border-collapse:collapse;font-size:13px;margin:8px 0}th,td{border:1px solid #ddd;padding:4px 8px;text-align:left}
th{background:#f0f3f5;position:sticky;top:0;cursor:pointer}tr:nth-child(even){background:#fafafa}
.OK{color:#1e8449;font-weight:bold}.WARNING{color:#b9770e;font-weight:bold}.ERROR{color:#c0392b;font-weight:bold}
.cards{display:flex;gap:12px;flex-wrap:wrap}.card{background:#f0f3f5;border-radius:8px;padding:12px 18px}
.card b{font-size:22px;display:block}.small{color:#666;font-size:12px}.muted{color:#999}
input{padding:6px;width:320px;margin:8px 0}
"""
SORT_JS = """
<script>
document.querySelectorAll('table.sortable th').forEach((th,i)=>th.addEventListener('click',()=>{
 const t=th.closest('table'),b=t.tBodies[0],r=[...b.rows],asc=th.dataset.asc!=='1';th.dataset.asc=asc?'1':'0';
 r.sort((a,c)=>{let x=a.cells[i].innerText,y=c.cells[i].innerText,nx=parseFloat(x),ny=parseFloat(y);
  if(!isNaN(nx)&&!isNaN(ny))return asc?nx-ny:ny-nx;return asc?x.localeCompare(y):y.localeCompare(x)});
 r.forEach(e=>b.appendChild(e))}));
function filterTable(q){q=q.toLowerCase();document.querySelectorAll('table.filterable tbody tr').forEach(
 r=>r.style.display=r.innerText.toLowerCase().includes(q)?'':'none')}
</script>"""


def page(title: str, body: str) -> str:
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
        f"<style>{CSS}</style></head><body><h1>{html.escape(title)}</h1>"
        f"<p class='small'>Generated {datetime.now():%Y-%m-%d %H:%M} from {DATA_FILE.name}</p>{body}{SORT_JS}</body></html>"
    )


def df_html(t: pd.DataFrame, cls: str = "sortable", index: bool = True) -> str:
    return t.to_html(classes=cls, index=index, na_rep="–", float_format=lambda v: f"{v:.1f}", border=0)


def write_summary_page(df: pd.DataFrame, dic: pd.DataFrame, checks: list[Check], st: dict) -> Path:
    cards = "".join(
        f"<div class='card'><b>{v}</b>{k}</div>"
        for k, v in [
            ("buildings analysed", st["n_buildings"]),
            ("countries", st["n_countries"]),
            ("median total SRI [%]", f"{st['scores'].loc['Total SRI score', 'median']:.1f}"),
            (
                "median KF energy performance and operation [%]",
                f"{st['scores'].loc['KF – Energy performance and operation', 'median']:.1f}",
            ),
            ("median KF response to user needs [%]", f"{st['scores'].loc['KF – Response to user needs', 'median']:.1f}"),
            ("median KF response to the grid [%]", f"{st['scores'].loc['KF – Response to the grid', 'median']:.1f}"),
        ]
    )
    kf_note = f"<p class='small'>Key functionality medians: buildings with all three key functionalities reported (n = {st['kf_n']}).</p>"
    chk = pd.DataFrame(
        [
            {"check": c.name, "result": f"<span class='{c.level}'>{c.level}</span>", "n": c.n, "buildings": c.detail}
            for c in checks
        ]
    )
    var = dic.merge(st["missing"], left_on="column", right_index=True, how="left")[
        ["column", "label", "unit", "group", "dtype", "missing", "missing_pct", "description"]
    ]
    grp = "".join(f"<h3>Total SRI per {c.replace('_', ' ')}</h3>{df_html(t)}" for c, t in st["groups"].items())
    body = (
        f"<div class='cards'>{cards}</div>{kf_note}<p class='small'>Groups with n &lt; {MIN_GROUP_SIZE} are shown but not interpreted.</p>"
        f"<h2>1. Validity checks</h2>{chk.to_html(escape=False, index=False, classes='sortable', border=0)}"
        f"<h2>2. Score statistics (missing values excluded)</h2>{df_html(st['scores'])}"
        f"<h2>3. SRI classes</h2>{df_html(st['classes'].to_frame('buildings'))}"
        f"<h2>4. Groups</h2>{grp}"
        f"<h2>5. Location and validation status</h2>{df_html(st['location'].to_frame('buildings'))}"
        f"{df_html(st['validation'].to_frame('buildings'))}"
        f"<h2>6. Variables and missing information </h2>"
        f"<input placeholder='Filter variables…' oninput='filterTable(this.value)'>{df_html(var, 'sortable filterable', False)}"
    )
    path = OUT_DIR / "01_dataset_summary.html"
    path.write_text(page("NSBI open SRI dataset – summary", body), encoding="utf-8")
    return path


# =====================================================================================================================
# 6. HTML DATA TABLE
# =====================================================================================================================
TABLE_COLUMNS = [
    "building_id",
    "building_name",
    "city",
    "country",
    "location_status",
    "building_category",
    "construction_period",
    "reference_year",
    "assessed_state",
    "ashrae_climate_zone",
    "sri_total_pct",
    "sri_class",
    *KF,
    "sri_method",
    "validation_status",
    "main_reference",
]


def write_data_table(df: pd.DataFrame) -> Path:
    t = df[TABLE_COLUMNS].copy()
    t = t.rename(columns={k: f"KF {v}" for k, v in KF.items()})
    body = (
        f"<p class='small'>{len(t)} buildings; click a column header to sort, type to filter.</p>"
        f"<input placeholder='Filter rows…' oninput='filterTable(this.value)'>{df_html(t, 'sortable filterable', False)}"
    )
    path = OUT_DIR / "02_data_table.html"
    path.write_text(page("NSBI open SRI dataset – data table", body), encoding="utf-8")
    return path


# =====================================================================================================================
# 7. HTML MAP
# =====================================================================================================================
def write_map(s: pd.DataFrame) -> Path:
    import plotly.express as px

    m = s.dropna(subset=["latitude", "longitude"]).copy()
    m["location"] = m["location_status"].str.capitalize()
    fig = px.scatter_map(
        m,
        lat="latitude",
        lon="longitude",
        color="sri_total_pct",
        size=m["sri_total_pct"].clip(lower=3),
        size_max=14,
        color_continuous_scale="Viridis",
        range_color=(0, 100),
        zoom=3,
        center={"lat": 54, "lon": 15},
        hover_name="building_name",
        hover_data={
            "country": True,
            "building_category": True,
            "sri_total_pct": ":.1f",
            "sri_class": True,
            "location": True,
            "location_comment": True,
            "latitude": False,
            "longitude": False,
        },
        labels={"sri_total_pct": "Total SRI [%]"},
        map_style="carto-positron",
        height=820,
        title=f"SRI-assessed buildings (n = {len(m)}); many positions are estimated or anonymised",
    )
    fig.update_layout(margin={"l": 0, "r": 0, "t": 50, "b": 0})
    path = OUT_DIR / "03_map.html"
    fig.write_html(path, include_plotlyjs="cdn")
    return path


# =====================================================================================================================
# MAIN
# =====================================================================================================================
def main() -> None:
    args = parse_args()
    OUT_DIR.mkdir(exist_ok=True)

    print("1. Importing dataset …")
    df, dic = load_dataset(args.data)

    print("2. Checking validity …")
    checks = check_validity(df)

    print("3. Computing statistics …")
    stats = summarise(df)

    print_report(checks, stats)  # 4. verbose print

    print("5. Writing HTML summary page …")
    open_page(write_summary_page(df, dic, checks, stats), not args.no_browser)

    print("6. Writing HTML data table …")
    open_page(write_data_table(df), not args.no_browser)

    print("7. Writing HTML map …")
    open_page(write_map(df), not args.no_browser)


if __name__ == "__main__":
    main()
