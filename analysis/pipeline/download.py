"""Downloads the treadmill exercise test dataset from PhysioNet into analysis/data/raw/.

    python analysis/pipeline/download.py

Skips any file that is already there with the right checksum. The raw files are not in git
(see .gitignore): everyone downloads them from PhysioNet and accepts its terms.

Dataset: Mongin D, García Romero J, Alvero Cruz JR. Treadmill Maximal Exercise Tests from the
Exercise Physiology and Human Performance Lab of the University of Malaga (version 1.0.1).
PhysioNet, 2021. https://doi.org/10.13026/7ezk-j442
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path

BASE_URL = "https://physionet.org/files/treadmill-exercise-cardioresp/1.0.1/"
RAW = Path(__file__).resolve().parents[1] / "data" / "raw"

# From the dataset's SHA256SUMS.txt, so a broken or changed download is noticed.
FILES = {
    "LICENSE.txt": "92905d58fa4b1d55f2ad00ece3a8282073565d228ce888a18274ca6e556e7361",
    "subject-info.csv": "e9ca5ba20eb1272df56c11d3e584ec3997d5484454812bd94966e58082415f16",
    "test_measure.csv": "3b5ed5586dc7412ccdfb26f804e29c06482a2a1df2060399c2731ebc68d4613d",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(name: str, expected: str) -> None:
    target = RAW / name
    if target.exists() and sha256(target) == expected:
        print(f"  {name}: already there")
        return
    print(f"  {name}: downloading")
    partial = target.with_suffix(target.suffix + ".part")
    request = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "medaid-analysis"})
    with urllib.request.urlopen(request, timeout=60) as response, partial.open("wb") as out:
        shutil.copyfileobj(response, out)
    actual = sha256(partial)
    if actual != expected:
        partial.unlink()
        sys.exit(f"{name}: checksum doesn't match PhysioNet's ({actual}). Nothing was saved.")
    partial.replace(target)


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    print(f"Dataset files in {RAW}")
    for name, expected in FILES.items():
        download(name, expected)


if __name__ == "__main__":
    main()
