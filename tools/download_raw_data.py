"""Download the raw database of the NSBI Smart Building Mapping web app from its public GitHub repository.

The file is saved as data/raw_data_NSBI_smart_building_mapping_web_app.xlsx (an existing file is replaced).

Usage (from the project root):
    uv run python tools/download_raw_data.py            # main branch
    uv run python tools/download_raw_data.py dev        # another branch or tag
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

REPO = "HichamJohra/NSBI_smart_building_mapping_web_app"
PATH_IN_REPO = "data/smart_buildings_dataset.xlsx"
ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "raw_data_NSBI_smart_building_mapping_web_app.xlsx"


def download(branch: str = "main", dest: Path = DEST) -> Path:
    url = f"https://raw.githubusercontent.com/{REPO}/{branch}/{PATH_IN_REPO}"
    print(f"Downloading {url}")
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    if not data.startswith(b"PK"):  # .xlsx files are ZIP archives
        raise SystemExit("The downloaded file is not an Excel workbook (check the branch name and the repository path).")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(dest)
    print(f"Saved {dest.relative_to(ROOT)} ({len(data) / 1024:.0f} kB)")
    return dest


if __name__ == "__main__":
    download(sys.argv[1] if len(sys.argv) > 1 else "main")
