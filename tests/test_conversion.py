"""Unit and integration tests of tools/convert_raw_data_to_sri_dataset.py."""

from __future__ import annotations

import pandas as pd
import pytest

import convert_raw_data_to_sri_dataset as conv
from conftest import make_building


# ---------------------------------------------------------------------------------------------------------------------
# Settings and rule tables
# ---------------------------------------------------------------------------------------------------------------------
def test_columns_are_unique():
    assert len(conv.COLUMNS) == len(set(conv.COLUMNS))


def test_location_rules_use_the_three_documented_statuses():
    statuses = {s for s, _ in conv.LOCATION_RULES.values()}
    assert statuses == {"exact", "estimated (missing information)", "estimated (anonymisation)"}
    assert all(comment.strip() for _, comment in conv.LOCATION_RULES.values())


def test_new_columns_are_not_already_in_the_raw_columns():
    assert not set(conv.NEW_COLUMNS) & set(conv.COLUMNS)


# ---------------------------------------------------------------------------------------------------------------------
# apply_exclusion_rules
# ---------------------------------------------------------------------------------------------------------------------
def test_valid_buildings_are_all_kept(raw_buildings):
    kept, excluded = conv.apply_exclusion_rules(raw_buildings[conv.COLUMNS])
    assert len(kept) == len(raw_buildings)
    assert excluded.empty


def test_each_rule_removes_its_building_with_the_right_reason(raw_with_unfit):
    kept, excluded = conv.apply_exclusion_rules(raw_with_unfit[conv.COLUMNS])
    reasons = dict(zip(excluded["building_id"], excluded["reason"], strict=True))
    assert reasons == {
        "TST-90": "no total SRI score published",
        "TST-91": "outside Europe",
        "TST-92": "design stage / planned state",
    }
    assert not set(reasons) & set(kept["building_id"])
    assert len(kept) + len(excluded) == len(raw_with_unfit)


def test_first_matching_rule_gives_the_reason():
    df = pd.DataFrame([make_building(1, sri_total_pct=None, country="United States", assessed_state="Design")])
    _, excluded = conv.apply_exclusion_rules(df)
    assert excluded["reason"].tolist() == ["no total SRI score published"]


@pytest.mark.parametrize(
    ("setting", "building_id"),
    [
        ("EXCLUDE_WITHOUT_TOTAL_SRI", "TST-90"),
        ("EUROPE_ONLY", "TST-91"),
        ("EXCLUDE_DESIGN_STAGE", "TST-92"),
    ],
)
def test_switching_a_rule_off_keeps_the_building(monkeypatch, raw_with_unfit, setting, building_id):
    monkeypatch.setattr(conv, setting, False)
    kept, excluded = conv.apply_exclusion_rules(raw_with_unfit[conv.COLUMNS])
    assert building_id in kept["building_id"].tolist()
    assert len(excluded) == 2


def test_manual_exclusion_uses_the_given_reason(monkeypatch, raw_buildings):
    monkeypatch.setattr(conv, "EXCLUDE_BUILDING_IDS", {"TST-03": "duplicate of TST-04"})
    kept, excluded = conv.apply_exclusion_rules(raw_buildings[conv.COLUMNS])
    assert excluded[["building_id", "reason"]].values.tolist() == [["TST-03", "duplicate of TST-04"]]
    assert "TST-03" not in kept["building_id"].tolist()


def test_design_rule_matches_the_prefix_only():
    df = pd.DataFrame([make_building(1, assessed_state="Renovated (design of 1990)"), make_building(2, assessed_state=None)])
    kept, excluded = conv.apply_exclusion_rules(df)
    assert len(kept) == 2 and excluded.empty


def test_exclusion_does_not_modify_the_input(raw_with_unfit):
    before = raw_with_unfit.copy()
    conv.apply_exclusion_rules(raw_with_unfit[conv.COLUMNS])
    pd.testing.assert_frame_equal(raw_with_unfit, before)


def test_kept_index_is_reset(raw_with_unfit):
    kept, _ = conv.apply_exclusion_rules(raw_with_unfit[conv.COLUMNS])
    assert kept.index.tolist() == list(range(len(kept)))


# ---------------------------------------------------------------------------------------------------------------------
# active_rules
# ---------------------------------------------------------------------------------------------------------------------
def test_active_rules_lists_the_default_rules():
    text = conv.active_rules()
    assert "no total SRI score" in text and "design stage" in text and "United States" in text
    assert "manual list" not in text


def test_active_rules_none(monkeypatch):
    for s in ("EXCLUDE_WITHOUT_TOTAL_SRI", "EXCLUDE_DESIGN_STAGE", "EUROPE_ONLY"):
        monkeypatch.setattr(conv, s, False)
    assert conv.active_rules() == "none"


# ---------------------------------------------------------------------------------------------------------------------
# main (integration: raw workbook -> clean workbook)
# ---------------------------------------------------------------------------------------------------------------------
def test_clean_workbook_sheets_and_rows(clean_workbook):
    xl = pd.ExcelFile(clean_workbook)
    assert xl.sheet_names == ["buildings", "data_dictionary", "readme"]  # no 'excluded' sheet
    b = pd.read_excel(clean_workbook, sheet_name="buildings")
    assert len(b) == 12
    assert not {"TST-90", "TST-91", "TST-92"} & set(b["building_id"])


def test_clean_workbook_column_order(clean_workbook):
    b = pd.read_excel(clean_workbook, sheet_name="buildings")
    i = conv.COLUMNS.index("location_precision") + 1
    assert b.columns.tolist() == conv.COLUMNS[:i] + list(conv.NEW_COLUMNS) + conv.COLUMNS[i:]
    assert "internal_column_not_exported" not in b.columns


def test_location_columns_follow_the_rules(clean_workbook):
    b = pd.read_excel(clean_workbook, sheet_name="buildings")
    for _, r in b.iterrows():
        assert (r["location_status"], r["location_comment"]) == conv.LOCATION_RULES[r["location_precision"]]


def test_data_dictionary_documents_every_column(clean_workbook):
    b = pd.read_excel(clean_workbook, sheet_name="buildings")
    dd = pd.read_excel(clean_workbook, sheet_name="data_dictionary")
    assert dd["column"].tolist() == b.columns.tolist()
    assert dd.columns.tolist() == ["column", "label", "unit", "group", "dtype", "description"]


def test_readme_reports_count_and_rules(clean_workbook):
    r = pd.read_excel(clean_workbook, sheet_name="readme").set_index("item")["value"]
    assert int(r["Buildings"]) == 12
    assert r["Exclusion rules"] == conv.active_rules()


def test_excluded_buildings_are_printed(raw_workbook, tmp_path, capsys):
    conv.main(raw_workbook, tmp_path / "c.xlsx")
    out = capsys.readouterr().out
    assert "Excluded 3 buildings" in out
    for bid in ("TST-90", "TST-91", "TST-92"):
        assert bid in out


def test_missing_raw_column_stops_the_conversion(tmp_path, raw_buildings):
    path = tmp_path / "raw.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        raw_buildings.drop(columns="sri_class").to_excel(xw, sheet_name="buildings", index=False)
        pd.DataFrame({"column": ["building_id"]}).to_excel(xw, sheet_name="data_dictionary", index=False)
    with pytest.raises(SystemExit, match="sri_class"):
        conv.main(path, tmp_path / "c.xlsx")


def test_unknown_location_precision_stops_the_conversion(tmp_path, raw_buildings):
    raw_buildings.loc[0, "location_precision"] = "Somewhere"
    path = tmp_path / "raw.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        raw_buildings.to_excel(xw, sheet_name="buildings", index=False)
        pd.DataFrame({"column": conv.COLUMNS}).to_excel(xw, sheet_name="data_dictionary", index=False)
    with pytest.raises(SystemExit, match="Somewhere"):
        conv.main(path, tmp_path / "c.xlsx")


def test_conversion_is_reproducible(raw_workbook, tmp_path):
    a, b = tmp_path / "a.xlsx", tmp_path / "b.xlsx"
    conv.main(raw_workbook, a)
    conv.main(raw_workbook, b)
    pd.testing.assert_frame_equal(pd.read_excel(a), pd.read_excel(b))
