"""Shared fixtures: small synthetic datasets that mimic the raw web-app database and the clean SRI dataset."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import convert_raw_data_to_sri_dataset as conv  # noqa: E402
import main as analysis  # noqa: E402

REAL_CLEAN = ROOT / "data" / "NSBI_SRI_open_dataset.xlsx"
REAL_RAW = ROOT / "data" / "raw_data_NSBI_smart_building_mapping_web_app.xlsx"


def make_building(i: int, **overrides: Any) -> dict[str, Any]:
    """One valid, existing European building with all columns of the web-app database used by the conversion."""
    score = 20.0 + i * 7 % 60
    row: dict[str, Any] = {c: None for c in conv.COLUMNS}
    row |= {
        "building_id": f"TST-{i:02d}",
        "building_name": f"Test building {i}",
        "city": "Oslo",
        "county": "Oslo",
        "country": ["Norway", "Denmark", "Spain", "Italy"][i % 4],
        "latitude": 59.9 - i * 0.5,
        "longitude": 10.7 + i * 0.3,
        "location_precision": "Address",
        "building_type": "Office building",
        "building_category": ["Office", "Residential", "Educational"][i % 3],
        "floor_area_category": "1 000–5 000 m²",
        "construction_period": "1961–1980",
        "reference_year": 1975,
        "assessed_state": "Current state",
        "ashrae_climate_zone": "6A (Cold – Humid)",
        "sri_total_pct": score,
        "sri_class": analysis.expected_class(score),
        "sri_kf1_building_pct": score + 10,
        "sri_kf2_user_pct": score + 5,
        "sri_kf3_grid_pct": max(score - 15, 0),
        "smartness_assessment_year": 2023,
        "sri_method": "Method B",
        "main_reference": f"Reference {i}",
        "validation_status": "Extracted by AI",
        "notes": "Synthetic test building.",
    }
    row |= {c: 50.0 for c in analysis.IMPACTS} | {c: 40.0 for c in analysis.DOMAINS}
    row |= overrides
    return row


@pytest.fixture
def raw_buildings() -> pd.DataFrame:
    """12 valid buildings + 1 extra web-app column not kept in the clean dataset."""
    df = pd.DataFrame([make_building(i) for i in range(12)])
    df["internal_column_not_exported"] = "x"
    return df


@pytest.fixture
def raw_with_unfit(raw_buildings: pd.DataFrame) -> pd.DataFrame:
    """Valid buildings + one building per exclusion rule."""
    unfit = [
        make_building(90, sri_total_pct=None, sri_class=None),
        make_building(91, country="United States", latitude=37.9, longitude=-122.3),
        make_building(92, assessed_state="Design (not yet built)"),
    ]
    extra = pd.DataFrame(unfit)
    extra["internal_column_not_exported"] = "x"
    return pd.concat([raw_buildings, extra], ignore_index=True)


@pytest.fixture
def raw_workbook(tmp_path: Path, raw_with_unfit: pd.DataFrame) -> Path:
    """Raw web-app workbook on disk with the sheets used by the conversion."""
    dd = pd.DataFrame(
        {
            "column": conv.COLUMNS,
            "label": conv.COLUMNS,
            "unit": None,
            "group": "g",
            "dtype": "t",
            "description": "d",
            "hover": "h",
        }
    )
    path = tmp_path / "raw.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        raw_with_unfit.to_excel(xw, sheet_name="buildings", index=False)
        dd.to_excel(xw, sheet_name="data_dictionary", index=False)
    return path


@pytest.fixture
def clean_workbook(tmp_path: Path, raw_workbook: Path) -> Path:
    """Clean dataset produced by the conversion script from the synthetic raw workbook."""
    dst = tmp_path / "clean.xlsx"
    conv.main(raw_workbook, dst)
    return dst


@pytest.fixture
def clean_df(clean_workbook: Path) -> pd.DataFrame:
    df, _ = analysis.load_dataset(clean_workbook)
    return df


@pytest.fixture
def out_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect the HTML outputs of main.py to a temporary folder."""
    d = tmp_path / "outputs"
    d.mkdir()
    monkeypatch.setattr(analysis, "OUT_DIR", d)
    return d
