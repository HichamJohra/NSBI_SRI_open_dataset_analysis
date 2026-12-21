"""Transform the raw web-app database into the clean dataset used for the analysis.

Input : data/raw_data_NSBI_smart_building_mapping_web_app.xlsx  (full database, see tools/download_raw_data.py)
Output: data/NSBI_SRI_open_dataset.xlsx                         (parameters of interest for the SRI paper)

Keeps only the buildings fit for the analysis (exclusion rules in the SETTINGS below; removed buildings are listed with
the reason in the console), keeps only the parameters used in the SRI overview paper and adds two location columns:
- location_status: exact / estimated (missing information) / estimated (anonymisation)
- location_comment: plain-language explanation of how the map position was obtained

Usage (from the project root):
    uv run python tools/convert_raw_data_to_sri_dataset.py                 # default input and output files
    uv run python tools/convert_raw_data_to_sri_dataset.py <raw.xlsx> <clean.xlsx>
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_FILE = ROOT / "data" / "raw_data_NSBI_smart_building_mapping_web_app.xlsx"
CLEAN_FILE = ROOT / "data" / "NSBI_SRI_open_dataset.xlsx"

# ---------------------------------------------------------------------------------------------------------------------
# SETTINGS – exclusion rules (buildings not fit for the analysis are removed from the clean dataset)
# ---------------------------------------------------------------------------------------------------------------------
EXCLUDE_WITHOUT_TOTAL_SRI = True          # no total SRI score published
EXCLUDE_DESIGN_STAGE = True               # assessed_state starts with "Design" (planned state, not an existing building)
EUROPE_ONLY = True                        # remove buildings in the countries listed below
NON_EUROPEAN_COUNTRIES = {"United States"}
EXCLUDE_BUILDING_IDS: dict[str, str] = {  # manual exclusions: building_id -> reason
    # "XXX-01": "duplicate of YYY-01",
}

# Parameters of interest for the paper, in the order they appear in the exported sheet.
COLUMNS = [
    # identity and location
    "building_id", "building_name", "city", "county", "country", "latitude", "longitude", "location_precision",
    # building characteristics
    "building_type", "building_category", "floor_area_category", "floor_area_m2", "construction_period",
    "construction_year", "latest_renovation_year", "reference_year", "reference_year_estimated", "assessed_state",
    "ashrae_climate_zone", "epc_label",
    # SRI results
    "sri_total_pct", "sri_class",
    "sri_kf1_building_pct", "sri_kf2_user_pct", "sri_kf3_grid_pct",
    "sri_impact_energy_efficiency_pct", "sri_impact_maintenance_pct", "sri_impact_comfort_pct",
    "sri_impact_convenience_pct", "sri_impact_health_wellbeing_pct", "sri_impact_information_pct",
    "sri_impact_energy_flexibility_pct",
    "sri_domain_heating_pct", "sri_domain_dhw_pct", "sri_domain_cooling_pct", "sri_domain_ventilation_pct",
    "sri_domain_lighting_pct", "sri_domain_envelope_pct", "sri_domain_electricity_pct", "sri_domain_ev_charging_pct",
    "sri_domain_monitoring_control_pct", "sri_domains_not_assessed",
    # other smartness scheme
    "sbp_level",
    # method and provenance
    "smartness_assessment_year", "sri_method", "main_reference", "main_reference_url", "validation_status", "notes",
]

# (status, comment) per location precision of the web-app database
LOCATION_RULES = {
    "Address": ("exact", "Exact: geocoded street address of the building."),
    "Approximate (street)": ("estimated (missing information)",
                             "Approximate: street-level position; the exact address is not published in the source."),
    "Approximate (campus)": ("estimated (missing information)",
                             "Approximate: campus or site address; the building is not located individually on the site."),
    "Approximate (municipality)": ("estimated (missing information)",
                                   "Approximate: municipality centre; the address is not published in the source."),
    "Approximate (city centre)": ("estimated (missing information)",
                                  "Approximate: city centre; the address is not published in the source."),
    "Approximate (car park area)": ("estimated (missing information)",
                                    "Approximate: car park area of the site; the building footprint is not located."),
    "Anonymised (randomised position)": ("estimated (anonymisation)",
                                         "Anonymised: position shifted at random by about 1–2 km (private dwelling or "
                                         "building identity not disclosed)."),
    "Anonymised (spread around city centre)": ("estimated (anonymisation)",
                                               "Anonymised: placed around the city centre; the source does not disclose "
                                               "the individual buildings."),
    "Anonymised (region only)": ("estimated (missing information)",
                                 "Estimated: random position within the region; only the region is given in the source."),
    "Anonymised (country only)": ("estimated (missing information)",
                                  "Estimated: random position within the country; only the country is given in the "
                                  "source (no climate zone assigned)."),
}

NEW_COLUMNS = {
    "location_status": ("Location status", "Identity and location", "categorical",
                        "Whether the map position is exact, estimated because the source lacks location information, "
                        "or estimated because the building is anonymised."),
    "location_comment": ("Location comment", "Identity and location", "text",
                         "Plain-language explanation of how the map position was obtained."),
}


def apply_exclusion_rules(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split into kept and excluded buildings; the first matching rule gives the reason."""
    reason = pd.Series(pd.NA, index=df.index, dtype="object")
    rules: list[tuple[bool, pd.Series, str | None]] = [
        (EXCLUDE_WITHOUT_TOTAL_SRI, df["sri_total_pct"].isna(), "no total SRI score published"),
        (EUROPE_ONLY, df["country"].isin(NON_EUROPEAN_COUNTRIES), "outside Europe"),
        (EXCLUDE_DESIGN_STAGE, df["assessed_state"].astype("string").fillna("").str.startswith("Design").astype(bool), "design stage / planned state"),
        (bool(EXCLUDE_BUILDING_IDS), df["building_id"].isin(EXCLUDE_BUILDING_IDS), None),
    ]
    for active, mask, why in rules:
        if active:
            m = mask & reason.isna()
            reason[m] = why if why else df.loc[m, "building_id"].map(EXCLUDE_BUILDING_IDS)
    excluded = df.loc[reason.notna(), ["building_id", "building_name", "country", "assessed_state", "sri_total_pct"]].copy()
    excluded["reason"] = reason[reason.notna()]
    return df[reason.isna()].reset_index(drop=True), excluded.reset_index(drop=True)


def active_rules() -> str:
    r = [n for n, on in [("no total SRI score", EXCLUDE_WITHOUT_TOTAL_SRI), ("design stage", EXCLUDE_DESIGN_STAGE),
                         (f"outside Europe ({', '.join(sorted(NON_EUROPEAN_COUNTRIES))})", EUROPE_ONLY),
                         ("manual list", bool(EXCLUDE_BUILDING_IDS))] if on]
    return "; ".join(r) or "none"


def main(src: Path, dst: Path) -> None:
    b = pd.read_excel(src, sheet_name="buildings")
    dd = pd.read_excel(src, sheet_name="data_dictionary")
    missing = [c for c in COLUMNS if c not in b.columns]
    if missing:
        raise SystemExit(f"Columns missing in the source database: {missing}")
    out, excluded = apply_exclusion_rules(b[COLUMNS].copy())
    rules = out["location_precision"].map(LOCATION_RULES)
    unknown = out.loc[rules.isna(), "location_precision"].unique()
    if len(unknown):
        raise SystemExit(f"No location rule for: {unknown}")
    pos = out.columns.get_loc("location_precision") + 1
    out.insert(pos, "location_status", [r[0] for r in rules])
    out.insert(pos + 1, "location_comment", [r[1] for r in rules])

    dic = dd[dd["column"].isin(COLUMNS)].set_index("column").reindex(COLUMNS).reset_index()
    extra = pd.DataFrame([{"column": k, "label": v[0], "unit": None, "group": v[1], "dtype": v[2], "description": v[3]}
                          for k, v in NEW_COLUMNS.items()])
    i = dic.index[dic["column"] == "location_precision"][0] + 1
    dic = pd.concat([dic.iloc[:i], extra, dic.iloc[i:]], ignore_index=True)[["column", "label", "unit", "group", "dtype", "description"]]

    readme = pd.DataFrame({"item": ["Title", "Exported", "Source", "Buildings", "Exclusion rules", "Note"],
                           "value": ["NSBI_SRI_open_dataset – clean subset of the NSBI web-app database for the SRI overview paper",
                                     date.today().isoformat(),
                                     f"NSBI Smart Building Mapping web-app database ({src.name}), github.com/HichamJohra/NSBI_smart_building_mapping_web_app",
                                     len(out),
                                     active_rules(),
                                     "Values are extracted from public sources and are being validated; see validation_status, "
                                     "location_status and notes for limitations."]})
    dst.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(dst, engine="openpyxl") as xw:
        out.to_excel(xw, sheet_name="buildings", index=False)
        dic.to_excel(xw, sheet_name="data_dictionary", index=False)
        readme.to_excel(xw, sheet_name="readme", index=False)
    print(f"Wrote {dst} ({len(out)} buildings, {out.shape[1]} columns)")
    print(f"Excluded {len(excluded)} buildings: " + ", ".join(f"{k} = {v}" for k, v in excluded["reason"].value_counts().items()))
    if len(excluded):
        print(excluded.to_string(index=False, max_colwidth=60))
    print(out["location_status"].value_counts().to_string())


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else RAW_FILE
    if not src.exists():
        raise SystemExit(f"Raw database not found: {src}\nDownload it first: uv run python tools/download_raw_data.py")
    main(src, Path(sys.argv[2]) if len(sys.argv) > 2 else CLEAN_FILE)
