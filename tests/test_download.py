"""Tests of tools/download_raw_data.py (network calls are replaced by a fake response)."""

from __future__ import annotations

import io

import pytest

import download_raw_data as dl


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_urlopen(content: bytes, seen: list[str]):
    def _open(url, timeout=None):
        seen.append(url)
        return FakeResponse(content)

    return _open


def test_download_writes_the_workbook(tmp_path, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(dl.urllib.request, "urlopen", fake_urlopen(b"PK\x03\x04 fake xlsx", seen))
    monkeypatch.setattr(dl, "ROOT", tmp_path)
    dest = tmp_path / "data" / "raw.xlsx"
    assert dl.download("dev", dest) == dest
    assert dest.read_bytes().startswith(b"PK")
    assert seen == [f"https://raw.githubusercontent.com/{dl.REPO}/dev/{dl.PATH_IN_REPO}"]
    assert not dest.with_suffix(".tmp").exists()


def test_download_rejects_non_excel_content(tmp_path, monkeypatch):
    monkeypatch.setattr(dl.urllib.request, "urlopen", fake_urlopen(b"<html>404</html>", []))
    dest = tmp_path / "raw.xlsx"
    dest.write_bytes(b"PK old file")
    with pytest.raises(SystemExit, match="not an Excel workbook"):
        dl.download("main", dest)
    assert dest.read_bytes() == b"PK old file"  # existing file left untouched


def test_destination_is_the_raw_data_file():
    assert dl.DEST.name == "raw_data_NSBI_smart_building_mapping_web_app.xlsx"
    assert dl.DEST.parent.name == "data"
