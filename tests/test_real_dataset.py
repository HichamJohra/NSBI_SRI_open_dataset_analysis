"""Tests on the real data files in data/ (skipped when the files are missing).

They check that the clean dataset is fit for the analysis and consistent with the raw web-app database.
"""

from __future__ import annotations

import pandas as pd
import pytest

import convert_raw_data_to_sri_dataset as conv
import main as analysis
from conftest import REAL_CLEAN, REAL_RAW

needs_clean = pytest.mark.skipif(not REAL_CLEAN.exists(), reason="clean dataset not built")
needs_raw = pytest.mark.skipif(not REAL_RAW.exists(), reason="raw database not downloaded")


@pytest.fixture(scope="module")
def real_df() -> pd.DataFrame:
    return analysis.load_dataset(REAL_CLEAN)[0]


@needs_clean
def test_real_dataset_has_no_validity_errors(real_df):
    errors = [c for c in analysis.check_validity(real_df) if c.level == "ERROR"]
    assert errors == [], [f"{c.name}: {c.detail}" for c in errors]


@needs_clean
def test_real_dataset_respects_the_exclusion_rules(real_df):
    assert real_df["sri_total_pct"].notna().all()
    assert not real_df["assessed_state"].astype("string").fillna("").str.startswith("Design").any()
    assert not real_df["country"].isin(conv.NON_EUROPEAN_COUNTRIES).any()
    assert not real_df["building_id"].isin(conv.EXCLUDE_BUILDING_IDS).any()


@needs_clean
def test_real_dataset_scores_and_classes(real_df):
    assert real_df["sri_total_pct"].between(0, 100).all()
    assert (real_df["sri_total_pct"].map(analysis.expected_class) == real_df["sri_class"]).all()


@needs_clean
def test_real_dataset_contains_no_personal_contact_data(real_df):
    text = real_df.apply(lambda r: " ".join(str(v) for v in r), axis=1)
    assert not text.str.contains(r"[\w.+-]+@[\w-]+\.[\w.]+", regex=True).any(), "e-mail address found"
    assert not text.str.contains(r"\+\d{2}[\s\d]{8,}", regex=True).any(), "phone number found"


@needs_clean
def test_real_dataset_location_columns(real_df):
    assert set(real_df["location_status"]) <= {s for s, _ in conv.LOCATION_RULES.values()}
    assert real_df["location_comment"].notna().all()


@needs_clean
@needs_raw
def test_clean_dataset_is_up_to_date_with_the_raw_database(real_df, tmp_path):
    """Re-running the conversion on the raw file gives the same buildings and values as the committed clean file."""
    fresh = tmp_path / "fresh.xlsx"
    conv.main(REAL_RAW, fresh)
    new = pd.read_excel(fresh, sheet_name="buildings")
    old = pd.read_excel(REAL_CLEAN, sheet_name="buildings")
    pd.testing.assert_frame_equal(new, old, check_dtype=False)


@needs_raw
def test_raw_database_has_every_exported_column():
    raw_cols = pd.read_excel(REAL_RAW, sheet_name="buildings", nrows=0).columns
    assert set(conv.COLUMNS) <= set(raw_cols)


@needs_raw
def test_every_raw_location_precision_has_a_rule():
    raw = pd.read_excel(REAL_RAW, sheet_name="buildings", usecols=["location_precision"])
    assert set(raw["location_precision"].dropna()) <= set(conv.LOCATION_RULES)
