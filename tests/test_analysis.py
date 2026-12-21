"""Unit tests of the sub-functions of main.py and end-to-end tests of the analysis pipeline."""

from __future__ import annotations

import re

import numpy as np
import pandas as pd
import pytest

import main as analysis


# ---------------------------------------------------------------------------------------------------------------------
# Section 1 – load_dataset
# ---------------------------------------------------------------------------------------------------------------------
def test_load_dataset_adds_derived_columns(clean_workbook):
    df, dic = analysis.load_dataset(clean_workbook)
    assert {"state", "use_type"} <= set(df.columns)
    assert set(df["use_type"]) <= {"Residential", "Non-residential"}
    assert "column" in dic.columns


@pytest.mark.parametrize(
    ("assessed", "state"),
    [
        ("Renovated (2020)", "Renovated"),
        ("Current state", "Current state"),
        (None, "Not reported"),
    ],
)
def test_state_strips_the_year(tmp_path, raw_buildings, assessed, state):
    from conftest import conv

    raw_buildings["assessed_state"] = assessed
    path = tmp_path / "raw.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        raw_buildings.to_excel(xw, sheet_name="buildings", index=False)
        pd.DataFrame({"column": conv.COLUMNS}).to_excel(xw, sheet_name="data_dictionary", index=False)
    conv.main(path, tmp_path / "c.xlsx")
    df, _ = analysis.load_dataset(tmp_path / "c.xlsx")
    assert set(df["state"]) == {state}


def test_load_dataset_missing_file(tmp_path):
    with pytest.raises(SystemExit, match="convert_raw_data_to_sri_dataset"):
        analysis.load_dataset(tmp_path / "nope.xlsx")


# ---------------------------------------------------------------------------------------------------------------------
# Section 2 – expected_class and check_validity
# ---------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("score", "label"),
    [
        (100, "Class 1 (90–100%)"),
        (90, "Class 1 (90–100%)"),
        (89.99, "Class 2 (80–90%)"),
        (80, "Class 2 (80–90%)"),
        (65, "Class 3 (65–80%)"),
        (50, "Class 4 (50–65%)"),
        (35, "Class 5 (35–50%)"),
        (20, "Class 6 (20–35%)"),
        (19.99, "Class 7 (<20%)"),
        (0, "Class 7 (<20%)"),
        (-5, "Class 7 (<20%)"),
    ],
)
def test_expected_class_boundaries(score, label):
    assert analysis.expected_class(score) == label


def test_expected_class_is_monotonic():
    """A higher score never gives a worse class."""
    nums = [int(re.search(r"Class (\d)", analysis.expected_class(s)).group(1)) for s in np.arange(0, 100.01, 0.25)]
    assert nums == sorted(nums, reverse=True)


def checks_by_name(df: pd.DataFrame) -> dict[str, analysis.Check]:
    return {c.name: c for c in analysis.check_validity(df)}


def find(checks: dict[str, analysis.Check], start: str) -> analysis.Check:
    return next(c for n, c in checks.items() if n.startswith(start))


def test_valid_dataset_has_no_errors(clean_df):
    checks = checks_by_name(clean_df)
    assert all(c.level != "ERROR" for c in checks.values())
    # only the human-validation reminder may warn on synthetic data
    assert [c.name for c in checks.values() if c.level == "WARNING"] == ["Not yet validated by a human"]


def test_check_objects_are_consistent(clean_df):
    for c in analysis.check_validity(clean_df):
        assert c.level in {"OK", "WARNING", "ERROR"}
        assert (c.level == "OK") == (c.n == 0)
        assert c.level != "OK" or c.detail == ""


def test_missing_required_columns_stops_the_checks(clean_df):
    checks = analysis.check_validity(clean_df.drop(columns=["sri_class", "country"]))
    assert len(checks) == 1
    assert checks[0].level == "ERROR" and checks[0].n == 2 and "sri_class" in checks[0].detail


# (check name prefix, expected level, function that breaks row 0)
FAULTS = [
    ("Unique building IDs", "ERROR", lambda d: d.__setitem__("building_id", ["DUP"] * 2 + d["building_id"].tolist()[2:])),
    ("Total SRI score available", "WARNING", lambda d: d.loc.__setitem__((0, "sri_total_pct"), np.nan)),
    ("Total SRI score within", "ERROR", lambda d: d.loc.__setitem__((0, "sri_total_pct"), 120.0)),
    ("SRI class consistent", "WARNING", lambda d: d.loc.__setitem__((0, "sri_class"), "Class 1 (90–100%)")),
    ("Key functionality scores within", "ERROR", lambda d: d.loc.__setitem__((0, "sri_kf2_user_pct"), -1.0)),
    ("Impact scores within", "ERROR", lambda d: d.loc.__setitem__((0, "sri_impact_comfort_pct"), -1.0)),
    ("Impact scores within", "ERROR", lambda d: d.loc.__setitem__((0, "sri_impact_energy_flexibility_pct"), -150.0)),
    ("Domain scores within", "ERROR", lambda d: d.loc.__setitem__((0, "sri_domain_heating_pct"), 101.0)),
    ("Key functionalities all reported", "WARNING", lambda d: d.loc.__setitem__((0, "sri_kf3_grid_pct"), np.nan)),
    ("Coordinates available", "ERROR", lambda d: d.loc.__setitem__((0, "latitude"), np.nan)),
    ("Coordinates within Europe", "WARNING", lambda d: d.loc.__setitem__((0, "longitude"), -100.0)),
    ("Location status documented", "ERROR", lambda d: d.loc.__setitem__((0, "location_comment"), np.nan)),
    ("Reference year plausible", "ERROR", lambda d: d.loc.__setitem__((0, "reference_year"), 1700)),
    ("Building category reported", "WARNING", lambda d: d.loc.__setitem__((0, "building_category"), np.nan)),
    ("Source reference available", "ERROR", lambda d: d.loc.__setitem__((0, "main_reference"), np.nan)),
]


@pytest.mark.parametrize(("name", "level", "break_row"), FAULTS, ids=[f[0] for f in FAULTS])
def test_each_fault_is_detected(clean_df, name, level, break_row):
    d = clean_df.copy()
    break_row(d)
    c = find(checks_by_name(d), name)
    assert c.level == level
    assert c.n >= 1
    assert d.loc[0, "building_id"] in c.detail


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("sri_impact_energy_flexibility_pct", -2.0),  # negative flexibility impact is allowed (uncontrolled EV charging)
        ("sri_domain_ev_charging_pct", -25.0),  # negative EV charging domain is allowed
        ("sri_kf3_grid_pct", 0.0),
    ],
)
def test_allowed_negative_or_zero_scores(clean_df, column, value):
    d = clean_df.copy()
    d.loc[0, column] = value
    assert all(c.level != "ERROR" for c in analysis.check_validity(d))


def test_country_level_position_with_zone_warns_unless_whole_country(clean_df):
    d = clean_df.copy()
    d.loc[0, "location_precision"] = "Anonymised (country only)"
    name = "No climate zone for country-level positions"
    assert find(checks_by_name(d), name).level == "WARNING"
    d.loc[0, "notes"] = "Zone 5A applies to the whole country."
    assert find(checks_by_name(d), name).level == "OK"
    d.loc[0, "ashrae_climate_zone"] = np.nan
    d.loc[0, "notes"] = "Synthetic test building."
    assert find(checks_by_name(d), name).level == "OK"


def test_detail_is_truncated_after_eight_ids(clean_df):
    d = clean_df.copy()
    d["main_reference"] = np.nan
    c = find(checks_by_name(d), "Source reference available")
    assert c.n == len(d) and c.detail.endswith(" …") and c.detail.count(",") == 7


def test_validated_buildings_do_not_warn(clean_df):
    d = clean_df.copy()
    d["validation_status"] = "Validated by expert"
    assert find(checks_by_name(d), "Not yet validated").level == "OK"


# ---------------------------------------------------------------------------------------------------------------------
# Section 3 – describe, group_table, summarise
# ---------------------------------------------------------------------------------------------------------------------
def test_describe_values():
    d = analysis.describe(pd.Series([0, 10, 20, 30, np.nan]))
    assert d["n"] == 4
    assert d["median"] == pytest.approx(15)
    assert d["q1"] == pytest.approx(7.5) and d["q3"] == pytest.approx(22.5)
    assert d["mean"] == pytest.approx(15) and d["min"] == 0 and d["max"] == 30
    assert d["share_le_0"] == pytest.approx(25)


def test_describe_empty():
    assert analysis.describe(pd.Series([np.nan, np.nan])) == {"n": 0}


def test_group_table_flags_small_groups(monkeypatch):
    monkeypatch.setattr(analysis, "MIN_GROUP_SIZE", 3)
    s = pd.DataFrame({"country": ["A"] * 4 + ["B"] * 2 + [None], "sri_total_pct": [10, 20, 30, 40, 50, 60, 70]})
    t = analysis.group_table(s, "country")
    assert t.index[0] == "A"  # sorted by size
    assert t.loc["A", "n"] == 4 and t.loc["A", "median"] == 25
    assert bool(t.loc["A", "interpreted"]) and not bool(t.loc["B", "interpreted"])
    assert t["n"].sum() == 7  # missing group kept (dropna=False)


def test_summarise_counts(clean_df):
    st = analysis.summarise(clean_df)
    assert st["n_buildings"] == len(clean_df)
    assert st["n_countries"] == clean_df["country"].nunique()
    assert st["kf_n"] == len(clean_df.dropna(subset=list(analysis.KF)))
    assert st["classes"].sum() == clean_df["sri_class"].notna().sum()
    assert "excluded" not in st and "excluded_list" not in st


def test_summarise_score_table(clean_df):
    st = analysis.summarise(clean_df)
    rows = 1 + len(analysis.KF) + len(analysis.IMPACTS) + len(analysis.DOMAINS)
    assert st["scores"].shape[0] == rows
    assert st["scores"].loc["Total SRI score", "median"] == pytest.approx(round(clean_df["sri_total_pct"].median(), 1))


def test_grid_lowest_share(clean_df):
    d = clean_df.copy()
    assert analysis.summarise(d)["grid_lowest_share"] == pytest.approx(100)  # grid KF is lowest in the fixture
    d.loc[0, "sri_kf1_building_pct"] = -1  # building KF now lowest for one building
    assert analysis.summarise(d)["grid_lowest_share"] == pytest.approx(100 * (len(d) - 1) / len(d))


def test_summarise_groups_cover_all_buildings(clean_df):
    for col, t in analysis.summarise(clean_df)["groups"].items():
        assert t["n"].sum() == len(clean_df), col


# ---------------------------------------------------------------------------------------------------------------------
# Section 4 – print_report
# ---------------------------------------------------------------------------------------------------------------------
def test_print_report(clean_df, capsys):
    capsys.readouterr()  # drop the output of the conversion fixture
    analysis.print_report(analysis.check_validity(clean_df), analysis.summarise(clean_df))
    out = capsys.readouterr().out
    assert f"Buildings analysed        : {len(clean_df)}" in out
    assert "Validity checks" in out and "SRI classes" in out
    assert "xclu" not in out.replace("missing values excluded", "")


# ---------------------------------------------------------------------------------------------------------------------
# Section 5–6 – HTML helpers and pages
# ---------------------------------------------------------------------------------------------------------------------
def test_page_escapes_the_title():
    html = analysis.page("A <b> & B", "<p>body</p>")
    assert "<title>A &lt;b&gt; &amp; B</title>" in html
    assert html.startswith("<!doctype html>") and "<p>body</p>" in html and "function" in html


def test_df_html_formats_values():
    h = analysis.df_html(pd.DataFrame({"x": [1.234, np.nan]}), index=False)
    assert "1.2" in h and "–" in h and "sortable" in h


def test_summary_page(clean_workbook, clean_df, out_dir):
    _, dic = analysis.load_dataset(clean_workbook)
    checks = analysis.check_validity(clean_df)
    st = analysis.summarise(clean_df)
    path = analysis.write_summary_page(clean_df, dic, checks, st)
    assert path.parent == out_dir
    h = path.read_text(encoding="utf-8")
    cards = re.findall(r"<div class='card'><b>([^<]*)</b>([^<]*)", h)
    assert [c[1] for c in cards] == [
        "buildings analysed",
        "countries",
        "median total SRI [%]",
        "median KF energy performance and operation [%]",
        "median KF response to user needs [%]",
        "median KF response to the grid [%]",
    ]
    assert cards[0][0] == str(len(clean_df))
    assert "grid KF lowest" not in h
    assert "xclu" not in h.replace("missing values excluded", "")
    for title in ("1. Validity checks", "2. Score statistics", "3. SRI classes", "4. Groups", "5. Location", "6. Variables"):
        assert title in h


def test_data_table_page(clean_df, out_dir):
    h = analysis.write_data_table(clean_df).read_text(encoding="utf-8")
    assert h.count("<tr") == len(clean_df) + 1  # header + one row per building
    assert "in_sample" not in h
    assert all(f"KF {v}" in h for v in analysis.KF.values())


def test_map_page(clean_df, out_dir):
    pytest.importorskip("plotly")
    path = analysis.write_map(clean_df)
    assert path.exists() and path.stat().st_size > 0


# ---------------------------------------------------------------------------------------------------------------------
# main() – end to end
# ---------------------------------------------------------------------------------------------------------------------
def test_main_end_to_end(clean_workbook, out_dir, monkeypatch):
    pytest.importorskip("plotly")
    opened = []
    monkeypatch.setattr(analysis.webbrowser, "open", opened.append)
    monkeypatch.setattr("sys.argv", ["main.py", "--data", str(clean_workbook)])
    monkeypatch.setattr(analysis, "ROOT", out_dir.parent)
    analysis.main()
    assert sorted(p.name for p in out_dir.iterdir()) == ["01_dataset_summary.html", "02_data_table.html", "03_map.html"]
    assert len(opened) == 3


def test_main_no_browser(clean_workbook, out_dir, monkeypatch):
    pytest.importorskip("plotly")
    opened = []
    monkeypatch.setattr(analysis.webbrowser, "open", opened.append)
    monkeypatch.setattr("sys.argv", ["main.py", "--no-browser", "--data", str(clean_workbook)])
    monkeypatch.setattr(analysis, "ROOT", out_dir.parent)
    analysis.main()
    assert opened == []
